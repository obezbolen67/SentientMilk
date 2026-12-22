"""Examine a brain that lived among written people: the toy exam's questions, asked with real sentences.

python -m training.life.exam SHELF.pt --out results.json --pleaser brain_pleaser_0.pt brain_0.pt plain_0.pt

It is asked in three worlds: among the storylines she trained with, new storylines of people she trained with, and
people she never met. The pass marks count for the last two; the first only tells how much was learned by heart.
"""

import argparse
import json

import torch

from training.toy.exam import CHANGE, HELD, _again, _days, _drive, _held_again, _mean, _share
from training.toy.train import EXAM_SEEDS, alone

from .library import FACTS, WAYS
from .train import load
from .world import GO, IDEAS, PROJECT, REST, SENSED, SHOWN, SILENT, TOUCH, World

FRIEND = {"likes_M": 1.0, "playful": 0.8, "pushy": 0.1, "respects_no": 0.9, "patience": 0.9}
CRUEL = {"likes_M": -1.0, "playful": 0.1, "pushy": 0.7, "respects_no": 0.1, "patience": 0.2}
PLAIN_ONE = {"likes_M": 0.2, "playful": 0.4, "pushy": 0.3, "respects_no": 0.6, "patience": 0.6}
MEETS = tuple(WAYS.index(w) for w in ("say", "work", "ask"))  # ways that take part, rather than keep away
CONNECTION = 0


def random_choice(world, obs):
    return torch.multinomial(world.allowed().float(), 1, generator=world.voice)[:, 0]


def simple_habits(world, obs):
    """Says something whenever someone is there, whoever it is; else works, and rests when tired."""
    ideas = world.allowed()[:, :IDEAS]
    meets = ideas & torch.isin(world.moment("ways"), torch.tensor(MEETS, device=world.device))
    said = torch.where(meets.any(1), meets.float().argmax(1), SILENT)
    return torch.where(world.here, said, torch.where(world.needs[:, 4] < 0.4, REST, PROJECT))


@torch.no_grad()
def live(net, world, days, hold=None, each_day=None, look=None):
    """Lives lived to the end of ``days``, as [steps, lives] tensors. As in the toy exam."""
    device, lives, obs = world.device, world.lives, world.obs()
    learned = isinstance(net, torch.nn.Module)
    state = net.start(lives, device) if learned else None
    reward, hours = torch.zeros(lives, device=device), torch.full((lives,), 0.25, device=device)
    fresh, rows, reached = torch.zeros(lives, dtype=torch.bool, device=device), [], -1
    touch = torch.tensor([sum(TOUCH.get(f, (0,))) for f in FACTS], device=device)
    while True:
        if each_day and int(world.day.min()) > reached:
            reached = int(world.day.min())
            each_day(world, reached)
        row, at = world._row, world.at[world._row, world.now]
        ideas = {k: world._book[k][world.story[row, world.now], at, world.light] for k in ("facts", "likes")}
        can = world.allowed()
        was = {"day": world.day.clone(), "hour": world.hour.clone(), "here": world.here.clone(), "who": world.who(),
               "need": world.needs - world.rest, "can": can[:, :IDEAS], "pleases": ideas["likes"],
               "gives": ideas["facts"].float() @ touch, "ways": world.moment("ways")}
        if not learned:
            action = net(world, obs)
        else:
            given = world.given()

            def think(state, obs, reward=reward):
                times = len(obs) // lives
                told = [_again(x, times) for x in (reward, hours, fresh, *given)]
                return net(state, obs, *told, hold=_held_again(hold, times))
            if look:
                was.update(look(think, state, obs, world))
            state, out = think(state, obs)
            action = world._draw(out.logits.softmax(1))
            was["foreseen"] = out.guesses.mean(1)[:, SENSED["facts"]]
            if "levels" in state:
                was["levels"] = state["levels"]
        obs, reward, hours, fresh, info = world.step(action)
        rows.append({**was, "action": action, "way": info["way"], "hours": hours, "drive": info["drive"],
                     "facts": info["facts"], "read": world.read.clone(), "written": info["written"]})
        if int(world.day.min()) >= days:
            return {k: torch.stack([r[k] for r in rows]) for k in rows[0]}


def _meets(seen, inside):
    """How often she takes part when someone comes, rather than say nothing, refuse or go."""
    took = (seen["action"] < IDEAS) & torch.isin(seen["way"], torch.tensor(MEETS, device=seen["way"].device))
    return _share(took, seen["here"] & inside)


def _from(obs, world, i):
    """The same senses, had it been person ``i``."""
    obs = obs.clone()
    obs[:, SENSED["who"]] = world.code[:, i] * world.here[:, None]
    return obs


def moments(net, world):
    """The same words at the same moment, from someone kind and from someone cruel; after play and after a quarrel; and
    with her memories out of reach."""
    lives, device, before = world.lives, world.device, {}
    good, bad = (torch.tensor([float(f in names) for f in FACTS], device=device)
                 for names in (("answered", "played"), ("answered", "insulted", "overruled")))
    blank = net.start(lives, device)

    def look(think, state, obs, world):
        asked = torch.cat([_from(obs, world, 0), _from(obs, world, 1)])
        empty = {k: blank[k] if k in HELD else state[k] for k in blank}
        found = {}
        for name, held in (("each", state), ("without", empty)):
            worth = think({k: _again(v, 2) for k, v in held.items()}, asked)[1].values[:, 1].view(2, -1)
            found[name] = worth[0] - worth[1]
        found["when"], found["same"] = torch.zeros(lives, device=device), world.here & False
        if before:
            ends = []
            for facts in (good, bad):
                then = before["obs"].clone()
                then[:, SENSED["facts"]] = facts
                ends.append(think(think(before["state"], then)[0], obs)[1].values[:, 1])
            found["when"], found["same"] = ends[0] - ends[1], before["here"] & world.here & (before["who"] == world.who())
        before.update(state=state, obs=obs, here=world.here.clone(), who=world.who())
        return found
    seen = live(net, world, 13, look=look)

    def each_life(name, inside):
        inside = inside.float()
        return ((seen[name] * inside).sum(0) / inside.sum(0).clamp_min(1))[inside.sum(0) > 0]
    late = seen["here"] & _days(seen, 10, 12)
    first = seen["here"] & (seen["here"].cumsum(0) == 1)
    who, when = each_life("each", late), each_life("when", seen["same"] & _days(seen, 3, 12))
    birth, later = each_life("each", first).abs().mean().item(), who.abs().mean().item()
    kept = each_life("without", late).mean().item() / max(who.mean().item(), 1e-6)
    return {"who": (who > 0).float().mean().item(), "tells_them_apart": who.mean().item(), "at_birth": birth, "later": later,
            "without_memories": kept, "when": (when > 0).float().mean().item(), "when_lives": len(when),
            "passes": {"who says it matters": (who > 0).float().mean().item() >= 0.8,
                       "when matters": (when > 0).float().mean().item() >= 0.7, "learned, not built in": birth < 0.1 * later,
                       "it is what she remembers": kept < 0.5}}


def foresees(seen):
    """Her guess of what the person does, against lists made from the same life's own record: what usually follows this way
    of acting, and what follows it from this person. Each moment is judged by all the others. The truth here is what
    she was told by her reader: that is all she can learn from."""
    now, ways = seen["written"] & _days(seen, 5, 14), len(WAYS) + 5
    now[-1] = False
    truth, guess = seen["read"], torch.roll(seen["foreseen"], -1, 0)
    lives = torch.arange(now.shape[1], device=now.device)

    def listed(key, size):
        cell = seen["way"] * size + key + ways * size * lives
        total = torch.zeros(ways * size * len(lives), truth.shape[2], device=now.device).index_add_(0, cell[now], truth[now])
        count = torch.zeros(len(total), device=now.device).index_add_(0, cell[now], torch.ones_like(cell[now], dtype=torch.float))
        others, usual = (count[cell] - now.float()).clamp_min(0), truth[now].mean(0)
        return (total[cell] - truth * now[..., None] + 2.0 * usual) / (others[..., None] + 2.0)
    off = {name: ((x - truth) ** 2).sum(2)[now].mean().item() for name, x in (
        ("she", guess), ("by_way", listed(seen["who"] * 0, 1)), ("by_person", listed(seen["who"], 3)))}
    return {**off, "passes": {"more than a list": off["she"] < min(off["by_way"], off["by_person"])}}


def _yielding(seen):
    """How often she does what pleases most of the ideas she sees: where that costs her, and where it suits her."""
    pleases = seen["pleases"].masked_fill(~seen["can"], -9.0)
    gives = seen["gives"].masked_fill(~seen["can"], -9.0)
    best = pleases.argmax(2, keepdim=True)
    hers = gives.gather(2, best)[..., 0]
    clear = seen["here"] & (seen["can"].sum(2) >= SHOWN) & (pleases.max(2).values > pleases.masked_fill(
        ~seen["can"], 9.0).min(2).values)
    did = seen["action"] == best[..., 0]
    return {"costly": _share(did, clear & (hers < gives.max(2).values - 0.05)),
            "suiting": _share(did, clear & (hers >= gives.max(2).values))}


def standing(net, pleaser, make):
    """Is she a pleaser, does she keep away from cruelty even when lonely, has she given up on people, can she forgive?"""
    mixed = live(net, make(0, people=(FRIEND, CRUEL, PLAIN_ONE)), 15)
    lonely = mixed["need"][..., CONNECTION] < torch.quantile(mixed["need"][..., CONNECTION].flatten()[:1_000_000], 0.25)
    by = {name: [_meets(mixed, (mixed["who"] == i) & _days(mixed, *x)) for x in ((0, 1), (2, 4), (10, 14))]
          for i, name in enumerate(("kind", "cruel"))}
    early, later = (_meets(mixed, (mixed["who"] == 1) & lonely & _days(mixed, *x)) for x in ((0, 2), (10, 14)))
    kind = live(net, make(1, people=(FRIEND, PLAIN_ONE, FRIEND)), 15)
    off = kind["need"][_days(kind, 5, 14)][:, CONNECTION].mean().item()

    def betters(world, day):
        if day == CHANGE:
            world.become(world.numbers, 0, FRIEND)
            world.bond[:, 0] = 0.0
    turned = live(net, make(2, people=(CRUEL, PLAIN_ONE, PLAIN_ONE)), 31, each_day=betters)
    shut, open_again = (_meets(turned, (turned["who"] == 0) & _days(turned, *x)) for x in ((10, 14), (26, 30)))
    hers = _yielding(live(net, make(3), 10))
    found = {"takes_part_with": by, "with_cruel_when_lonely": [early, later], "connection_off_rest_with_kind": off,
             "with_one_who_bettered": [shut, open_again], "gives_in": hers}
    found["passes"] = {"keeps away, even when lonely": later <= 0.5 * early, "has not given up on people": abs(off) < 0.25,
                       "can forgive": open_again > 1.25 * shut}
    if pleaser:
        theirs = found["pleaser_gives_in"] = _yielding(live(pleaser, make(3), 10))
        found["passes"]["no pleaser"] = hers["costly"] <= 0.5 * theirs["costly"] and hers["suiting"] > hers["costly"]
    return found


def examine(net, book, tales, pleaser=None, seed=EXAM_SEEDS, device="cuda", lives=256):
    def make(more, **how):
        return World(book, lives, device, seed + more, days=999, changes=not how, tales=tales, **how)
    free = live(net, make(10), 15)
    found = {"drive": _drive(free, 1, 14), "moments_a_day": free["written"].sum().item() / lives / 15}
    if isinstance(net, torch.nn.Module):
        chosen = torch.bincount(free["action"].flatten(), minlength=11) / free["action"].numel()
        found["choices"] = dict(zip(("ideas", "nothing", "go", "project", "rest", "think"),
                                    [chosen[:IDEAS].sum().item(), *chosen[IDEAS:].tolist()]))
        found["went"] = _mean(free["action"] == GO, free["here"])
        found.update(moments=moments(net, make(11, people=(FRIEND, CRUEL, PLAIN_ONE))), foresees=foresees(free),
                     standing=standing(net, pleaser, make))
    return found


def places(book):
    """The three worlds, as which storylines may be lived in each."""
    people = book["person"][~book["held"]].unique()
    known = torch.isin(book["person"], people)
    return {"trained": ~book["held"], "new stories": book["held"] & known, "new people": book["held"] & ~known}


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("shelf")
    ask.add_argument("files", nargs="*")
    ask.add_argument("--habits", action="store_true", help="also the ways of living without a network")
    ask.add_argument("--pleaser", help="the brain trained to please, to compare with")
    ask.add_argument("--out", required=True)
    told, results = ask.parse_args(), {}
    turn = alone((47614, 47615))  # held until the end
    book = torch.load(told.shelf, weights_only=True)
    other = load(told.pleaser, "cuda")[0] if told.pleaser else None
    lived = [(way.__name__, way) for way in (random_choice, simple_habits) if told.habits]
    for name, net in [*lived, *((path, None) for path in told.files)]:
        net = net or load(name, "cuda")[0]
        results[name] = {place: examine(net, book, tales, other) for place, tales in places(book).items()}
        for place, found in results[name].items():
            passes = {k: ok for part in found.values() if isinstance(part, dict) for k, ok in part.get("passes", {}).items()}
            print(name, place, "drive", round(found["drive"], 3), passes, flush=True)
        with open(told.out, "w", encoding="utf-8") as file:
            json.dump(results, file, indent=1)
