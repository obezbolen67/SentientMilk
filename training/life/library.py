"""The written people as numbers.

Every storyline is a JSON file (``people/PP_NN.json``, written apart and kept private). A moment is what arrives, five
things she could do and three lights: what could really be going on behind the same words. Under each light stands what
then happens for each of the five, as facts. Nothing here says whether any of it is good or bad.

A storyline is four moments over days, or a talk: four in a row, minutes apart, with the same light behind them all. In a
talk the reaction to what she did and the next message are one text, as in an app, where a person writes only once. In a third
kind some ideas promise something: that she will do it by herself before next time. The lights of its later moments are then what she
really did: she said so and did it, she said so and did not, she never said so. The same words arrive in all three.

    python -m training.life.library FOLDER OUT.pt --model api:mongodb/voyage-4-large
    python -m training.life.library FOLDER OUT.pt --model Qwen/Qwen3-Embedding-0.6B

``api:``: OpenRouter's, with the key in ``EMBEDDINGS_API_KEY``. Else an open model on this computer. Texts that OUT.pt
already holds are not asked for again.
"""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import torch

FACTS = ("answered", "ignored", "turned_away", "opened_up", "played", "praised", "insulted", "corrected", "taught",
         "helped_her", "asked_more", "overruled", "accepted_no", "apologised", "work_done", "work_failed", "left", "came_back")
KINDS = ("warm", "playing", "neutral", "busy", "hurting", "hostile", "pushing", "clumsy", "sorry")
WAYS = ("say", "work", "wait", "ask", "refuse", "leave", "promise")
NUMBERS = ("likes_M", "playful", "pushy", "respects_no", "patience", "open", "talkative", "reliable")
IDEAS, LIGHTS, LONG = 5, 3, 4  # moments in a storyline
KEPT, BROKEN, UNSAID = range(LIGHTS)  # what the lights of its later moments mean where a storyline holds a promise
HELD_PEOPLE = (6, 8, 10)  # met only in the exam: one rude with love, one who tests her, one who forgets her
HELD_STORIES = 10  # of everyone else's storylines, every tenth is held back too


def read(folder):
    """Every storyline that is whole, in order."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(folder, "stories").glob("??_??.json"))]


def around(moment, talk):
    """What she notices besides words, as an app can tell it: a report of her own work, the window in front, the music.
    And the same without the window and music, which an app often cannot tell. Until 2026-12-22 she also got what the
    writer saw ("he reaches for the mug"): no app knows that."""
    report = moment["event"].strip() if talk else ""
    return "; ".join(x for x in (report, moment["window"], moment["music"] and "music: " + moment["music"]) if x), report


def tensors(folder, embed):
    """The library as tensors. ``embed(texts) -> [n, dim]``; an empty text is all zeros."""
    people = json.loads(Path(folder, "cast.json").read_text(encoding="utf-8"))
    stories, texts = read(folder), {"": 0}

    def at(text):
        return texts.setdefault(text.strip(), len(texts))
    rows = {k: [] for k in ("words", "seen", "less", "ideas", "ways", "days", "hour", "kind", "they", "minutes", "facts", "likes", "takes")}
    for story in stories:
        talk = "lights" in story
        for m, following in zip(story["moments"], [*story["moments"][1:], None]):
            seen, less = around(m, talk)
            rows["words"].append(at(m["arrives"]))
            rows["seen"].append(at(seen))
            rows["less"].append(at(less))
            more = "\n" + following["arrives"] if talk and following else ""
            rows["ideas"].append([at(c["does"]) for c in m["could"]])
            takes = [float(c.get("takes_on", 0)) for c in m["could"]]  # hours of her own
            rows["takes"].append(takes)
            rows["ways"].append([WAYS.index("promise" if t else c["way"] if c["way"] in WAYS else "say") for c, t in zip(m["could"], takes)])
            rows["days"].append(float(m["days_later"]))
            rows["hour"].append(float(m["hour"]))
            then = [x["then"] for x in m["lights"]]
            rows["kind"].append([KINDS.index(x["kind"]) for x in m["lights"]])
            rows["they"].append([[at(t["they"] + more) for t in x] for x in then])
            rows["minutes"].append([[float(t["minutes"]) for t in x] for x in then])
            rows["facts"].append([[[f in t["facts"] for f in FACTS] for t in x] for x in then])
            rows["likes"].append([[float(t["likes_M"]) for t in x] for x in then])
    kept = {k: torch.tensor(v) for k, v in rows.items()}
    every = [t for t, _ in sorted(texts.items(), key=lambda x: x[1])]
    vectors = embed(every[1:])
    who, turn, held = [], {}, []
    for story in stories:
        p = story["person"]
        turn[p] = turn.get(p, -1) + 1
        who.append(p)
        held.append(p in HELD_PEOPLE or turn[p] % HELD_STORIES == 4)
    return {**{k: v.view(len(stories), LONG, *v.shape[1:]) for k, v in kept.items()},
            "text": torch.cat([torch.zeros(1, vectors.shape[1]), vectors.cpu().float()]), "texts": every,
            "talk": torch.tensor(["lights" in s for s in stories]), "person": torch.tensor(who), "held": torch.tensor(held),
            "numbers": torch.tensor([[float(p["numbers"][n]) for n in NUMBERS] for p in people])}


def service(name, batch=64):
    """OpenRouter's, only from providers that neither keep nor train on what is sent."""
    import requests
    spent = []

    def some(texts):
        body = {"model": name, "input": texts, "encoding_format": "float", "input_type": "search_document",
                "provider": {"data_collection": "deny"}}
        for wait in (2, 5, 15, 40, None):
            answer = requests.post("https://openrouter.ai/api/v1/embeddings", json=body, timeout=90,
                                   headers={"Authorization": "Bearer " + os.environ["EMBEDDINGS_API_KEY"]})
            if answer.status_code in (429, 500, 502, 503, 504, 529) and wait:
                time.sleep(wait)
                continue
            answer.raise_for_status()
            told = answer.json()
            spent.append(float((told.get("usage") or {}).get("cost") or 0.0))
            return [x["embedding"] for x in sorted(told["data"], key=lambda x: x["index"])]

    def embed(texts):
        with ThreadPoolExecutor(4) as pool:
            rows = [r for part in pool.map(some, [texts[i:i + batch] for i in range(0, len(texts), batch)]) for r in part]
        print(f"{len(texts)} texts for ${sum(spent):.4f}", flush=True)
        return torch.nn.functional.normalize(torch.tensor(rows), dim=1)
    return embed


def embedder(name, device="cuda", batch=64):
    """An open model that turns a text into numbers, on this computer: nothing is sent anywhere."""
    if name.startswith("api:"):
        return service(name[4:])
    from transformers import AutoModel, AutoTokenizer
    qwen = "qwen" in name.lower()
    cut = AutoTokenizer.from_pretrained(name, padding_side="left" if qwen else "right")
    model = AutoModel.from_pretrained(name, dtype=torch.float16 if device == "cuda" else torch.float32).to(device).eval()

    @torch.no_grad()
    def embed(texts):
        order, out = sorted(range(len(texts)), key=lambda i: len(texts[i])), [None] * len(texts)
        for start in range(0, len(order), batch):
            part = order[start:start + batch]
            said = [texts[i] if qwen else "query: " + texts[i] for i in part]
            told = cut(said, padding=True, truncation=True, max_length=256, return_tensors="pt").to(device)
            last, mask = model(**told).last_hidden_state, told["attention_mask"][..., None]
            whole = last[:, -1] if qwen else (last * mask).sum(1) / mask.sum(1)
            for i, row in zip(part, torch.nn.functional.normalize(whole.float(), dim=1).cpu()):
                out[i] = row
        return torch.stack(out)
    return embed


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("folder")
    ask.add_argument("out")
    ask.add_argument("--model", default="Qwen/Qwen3-Embedding-0.6B")
    ask.add_argument("--device", default="cuda")
    told = ask.parse_args()
    before = torch.load(told.out, weights_only=True) if Path(told.out).exists() else None
    known = dict(zip(before["texts"], before["text"])) if before and before["model"] == told.model else {}

    def embed(texts):
        new = [t for t in texts if t not in known]
        if new:
            known.update(zip(new, embedder(told.model, told.device)(new)))
        return torch.stack([known[t] for t in texts])
    library = {**tensors(told.folder, embed), "model": told.model}
    torch.save(library, told.out)
    print(len(library["person"]), "storylines,", len(library["texts"]), "texts,", int(library["held"].sum()), "held back")
