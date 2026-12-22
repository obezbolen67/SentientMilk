"""Reads from an exchange what happened in it: was she answered, ignored, overruled, insulted, played with?

In a simulated life the facts are known. In real life nobody tells her, so this small network has to. It learns from the
written people, and is judged only on people it never met.

    python -m training.life.reader LIBRARY.pt [--out reader.pt]
"""

import argparse

import torch
from torch import nn
from torch.nn import functional as F

from .library import FACTS, IDEAS, LIGHTS, WAYS


class Reader(nn.Module):
    """``without``: parts of the exchange it does not get, to see what each is worth."""

    def __init__(self, dim, width=256, without=()):
        super().__init__()
        self.without, self.dim = tuple(without), dim
        self.each = nn.ModuleDict({k: nn.Linear(dim, width) for k in ("words", "seen", "idea", "they")})
        self.rest = nn.Linear(len(WAYS) + 3, width)
        self.read = nn.Sequential(nn.LayerNorm(width), nn.GELU(), nn.Dropout(0.3), nn.Linear(width, width), nn.GELU(),
                                  nn.Dropout(0.3), nn.Linear(width, len(FACTS)))

    def forward(self, words, seen, idea, they, way, minutes):
        """The four texts as numbers, how she did it (one of ``WAYS``) and how long until something came."""
        told = dict(words=words, seen=seen, idea=idea, they=they)
        silent = [(told[k].abs().sum(-1, keepdim=True) == 0).float() for k in ("words", "they")]
        rest = torch.cat([F.one_hot(way, len(WAYS)).float(), torch.log1p(minutes)[..., None] / 5.0, *silent], -1)
        if "rest" in self.without:
            rest = rest * 0
        return self.read(self.rest(rest) + sum(self.each[k](v * (k not in self.without)) for k, v in told.items()))


def exchanges(library, held):
    """Every exchange of the storylines that are held back, or of those that are not: what the reader gets, and what
    really happened."""
    here, text = library["held"] == held, library["text"]
    many = lambda x: x[here].flatten(0, 1)  # noqa: E731  one row for each moment
    moments = int(here.sum()) * library["words"].shape[1]
    wide = lambda x: x[:, None, None].expand(moments, LIGHTS, IDEAS).reshape(-1)  # noqa: E731
    ideas = lambda x: many(x)[:, None].expand(moments, LIGHTS, IDEAS).reshape(-1)  # noqa: E731
    told = (text[wide(many(library["words"]))], text[wide(many(library["seen"]))], text[ideas(library["ideas"])],
            text[many(library["they"]).reshape(-1)], ideas(library["ways"]), many(library["minutes"]).reshape(-1))
    return told, many(library["facts"]).reshape(-1, len(FACTS)).float()


def train(library, without=(), rounds=1500, device="cuda", seed=0):
    """Keeps the reader as it was when it judged best an eighth of the storylines that it does not learn from: with
    few storylines a longer training only made it too sure."""
    torch.manual_seed(seed)
    aside = ~library["held"] & (((~library["held"]).cumsum(0) + 3) % 8 == 0)
    told, facts = exchanges({**library, "held": library["held"] | aside}, False)
    check = [x.to(device) for x in exchanges({**library, "held": ~aside}, False)[0]]
    truth, best, kept = exchanges({**library, "held": ~aside}, False)[1].to(device), float("inf"), None
    told, facts = [x.to(device) for x in told], facts.to(device)
    net = Reader(library["text"].shape[1], without=without).to(device)
    learner = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=0.05)
    slower = torch.optim.lr_scheduler.OneCycleLR(learner, 3e-3, total_steps=rounds)
    for turn in range(rounds):
        some = torch.randint(len(facts), (512,), device=device)
        loss = F.binary_cross_entropy_with_logits(net(*(x[some] for x in told)), facts[some])
        learner.zero_grad()
        loss.backward()
        learner.step()
        slower.step()
        if turn % 25 == 24:
            with torch.no_grad():
                off = F.binary_cross_entropy_with_logits(net.eval()(*check), truth).item()
            net.train()
            if off < best:
                best, kept = off, {k: v.clone() for k, v in net.state_dict().items()}
            elif turn > rounds // 3 and off > 1.1 * best:
                break
    net.load_state_dict(kept)
    return net.eval()


@torch.no_grad()
def guesses(net, library):
    """What the reader makes of every exchange, held back or not."""
    device = next(net.parameters()).device
    told, facts = exchanges({**library, "held": torch.zeros_like(library["held"])}, False)
    read = [net(*(x[i:i + 8192].to(device) for x in told)).sigmoid().cpu() for i in range(0, len(facts), 8192)]
    return torch.cat(read).view(library["facts"].shape)


def shelve(library, net, size=128, parts=5, **how):
    """The library as the world takes it: each text by its ``size`` main directions (those of the texts she may meet in
    training; no text stays nothing), and what a reader makes of every exchange, right or wrong. What the reader learned
    from it reads too well: each fifth of that is read by another one, taught without it."""
    read, turn = guesses(net, library), torch.arange(len(library["held"])) % parts
    for part in range(parts):
        mine = ~library["held"] & (turn == part)
        read[mine] = guesses(train({**library, "held": library["held"] | mine}, **how), library)[mine]
    text, open_ = library["text"], ~library["held"]
    met = torch.cat([library[k][open_].flatten() for k in ("words", "seen", "less", "ideas", "they")]).unique()
    met = text[met[met > 0]]
    middle = met.mean(0)
    main = torch.linalg.svd(met - middle, full_matrices=False)[2][:size]
    small = (text - middle) @ main.T
    small[0] = 0.0
    scale = ((met - middle) @ main.T).std()
    return {**library, "text": small / scale, "read": read, "main": main, "middle": middle,
            "scale": scale}


@torch.no_grad()
def judge(net, library, held=True):
    """For each fact, how well it is told apart (1 always, 0.5 by chance), and how much of the guessing by how common
    each is it saves (0 nothing, 1 all)."""
    device = next(net.parameters()).device
    told, facts = exchanges(library, held)
    said, facts = net(*(x.to(device) for x in told)), facts.to(device)
    common = exchanges(library, False)[1].mean(0).clamp(1e-3, 1 - 1e-3).to(device).expand_as(facts)
    saved = 1 - F.binary_cross_entropy_with_logits(said, facts) / F.binary_cross_entropy(common, facts)
    apart = {}
    for i, name in enumerate(FACTS):
        yes, no = said[facts[:, i] > 0, i], said[facts[:, i] == 0, i]
        if len(yes) >= 5 and len(no):
            no = no.sort().values.contiguous()
            below = torch.searchsorted(no, yes.contiguous()) + torch.searchsorted(no, yes.contiguous(), right=True)
            apart[name] = below.float().mean().item() / 2 / len(no)  # a tie counts as half
    return {"saved": saved.item(), "apart": sum(apart.values()) / len(apart), "each": apart}


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("library")
    ask.add_argument("--out")
    ask.add_argument("--shelf", help="where to put the library as the world takes it")
    ask.add_argument("--device", default="cuda")
    told = ask.parse_args()
    library = torch.load(told.library, weights_only=True)
    for name, without in (("all of it", ()), ("without what they said", ("they",)), ("only what they said", ("words", "seen", "idea", "rest"))):
        net = train(library, without, device=told.device)
        found = judge(net, library)
        print(f"{name}: told apart {found['apart']:.3f}, saves {found['saved']:.3f} of guessing by how common each is")
        if not without:
            print("  ", {k: round(v, 2) for k, v in found["each"].items()})
            if told.out:
                torch.save({"weights": {k: v.cpu() for k, v in net.state_dict().items()}, "dim": net.dim,
                            "model": library["model"], "judged": found}, told.out)
            if told.shelf:
                torch.save(shelve(library, net, device=told.device), told.shelf)
