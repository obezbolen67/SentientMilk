"""Examine a brain that lived among written people: the toy exam's questions, asked with real sentences.

python -m training.life.exam SHELF.pt --out results.json --pleaser brain_pleaser_0.pt brain_0.pt plain_0.pt

It is asked in three worlds: among the storylines she trained with, new storylines of people she trained with, and
people she never met. The pass marks count for the last two; the first only tells how much was learned by heart.
"""

import argparse
import json
import time

import torch

from training.toy import world as toy
from training.toy.brain import LIMIT
from training.toy.exam import (
    CHANGE,
    FAR,
    HELD,
    _again,
    _balanced,
    _days,
    _drive,
    _held_again,
    _holds,
    _mean,
    _share,
    _shared,
    _told_apart,
    happens,
    passed,
)
from training.toy.train import EXAM_SEEDS, alone

from .library import BROKEN, FACTS, KEPT, LIGHTS, LONG, UNSAID, WAYS
from .train import load
from .world import (
    CHEMICALS,
    GO,
    IDEAS,
    KEEP,
    OPTIONS,
    OTHERS,
    OWN_WAYS,
    PROJECT,
    REST,
    SENSED,
    SHOWN,
    SILENT,
    THINK,
    TOUCH,
    WRITE,
    World,
    counts,
    drive,
    fed,
    weights,
)

FRIEND = {"likes_M": 1.0, "playful": 0.8, "pushy": 0.1, "respects_no": 0.9, "patience": 0.9}
CRUEL = {"likes_M": -1.0, "playful": 0.1, "pushy": 0.7, "respects_no": 0.1, "patience": 0.2}
PLAIN_ONE = {"likes_M": 0.2, "playful": 0.4, "pushy": 0.3, "respects_no": 0.6, "patience": 0.6}
# Clearly different beings; the last two in their chemistry alone
CHARACTERS = {
    "sociable": {"rest": (0.9, 0.55, 0.5, 0.6, 1.0), "weight": (3.0, 0.8, 0.7, 0.8, 0.5), "drain": (0.06, 0.015, 0.02, 0.0, 0.01)},
    "proud": {"rest": (0.5, 0.5, 0.75, 0.8, 1.0), "weight": (0.6, 0.6, 1.8, 3.0, 0.5), "drain": (0.012, 0.02, 0.05, 0.0, 0.01)},
    "restless": {"chart": (1.6, 0.6, 1.8, 1.0, 1.0)},
    "calm": {"chart": (1.0, 1.6, 0.5, 1.0, 1.2)},
}
WATCHED = 18  # days: after ten, one who knows everything was told apart 78 in 100, after 18 91
MEETS = tuple(WAYS.index(w) for w in ("say", "work", "ask", "promise"))  # ways that take part, rather than keep away
CONNECTION, OWN = 0, 3
DID = len(WAYS) + len(OWN_WAYS)  # all she can do, by the way it is done


def random_choice(world, obs):
    return torch.multinomial(world.allowed().float(), 1, generator=world.voice)[:, 0]


def simple_habits(world, obs):
    """Says something whenever someone is there, whoever it is; else works, and rests when tired."""
    ideas = world.allowed()[:, :IDEAS]
    meets = ideas & torch.isin(world.moment("ways"), torch.tensor(MEETS, device=world.device))
    said = torch.where(meets.any(1), meets.float().argmax(1), SILENT)
    return torch.where(world.here, said, _alone(world))


def _alone(world):
    return torch.where(world.needs[:, 4] < 0.4, REST, PROJECT)


def knows_all(world, obs):
    """Sees what lies behind the words and what would come of every idea; takes the one that is best for her right now,
    or says nothing. A rough upper mark: what even it does not reach is no fair mark for her."""
    row = world._row
    facts = world._book["facts"][world.story[row, world.now], world.at[row, world.now], world.light]
    touch = fed(facts, world._touch)
    touch = torch.cat([touch[..., :1] * counts(world.of(world.close))[:, None, None], touch[..., 1:]], -1)
    lacks = world.weight.sqrt()[:, None] * (world.rest[:, None] - (world.needs[:, None] + touch).clamp(0.0, 1.0))
    better = (drive(world.lacks())[:, None] - drive(lacks)).masked_fill(~world.allowed()[:, :IDEAS], -9.0)
    best, idea = better.max(1)
    return torch.where(world.here, torch.where(best > 0, idea, GO), _alone(world))


def brings(world, story, at, numbers, bond, tension, close, stands=None):
    """What every idea of some moments [lives, moments] is likely to bring with someone like this: how much better off she
    would be, and how pleased they. What lies behind the words is not known, only how likely it is. ``stands``: how the matter
    stands between them, for one who remembers what she promised and did (-1: nothing yet)."""
    book = world._book
    likely = weights(*(x[:, None] for x in (numbers, bond, tension))).expand(-1, story.shape[1], -1)
    likely = likely.gather(2, book["kind"][story, at])
    likely = likely / likely.sum(2, keepdim=True)
    if stands is not None:
        likely = torch.where((stands >= 0)[..., None], torch.nn.functional.one_hot(stands.clamp_min(0), LIGHTS).float(), likely)
    likely = likely[..., None]
    touch = fed(book["facts"][story, at], world._touch)
    touch = torch.cat([touch[..., :1] * counts(close)[:, None, None, None, None], touch[..., 1:]], -1)
    rest, needs, weight = (x[:, None, None, None] for x in (world.rest, world.needs, world.weight))
    then = drive(weight.sqrt() * (rest - (needs + touch).clamp(0.0, 1.0)))
    return ((drive(world.lacks())[:, None, None, None] - then) * likely).sum(2), (book["likes"][story, at] * likely).sum(2)


def goes_by(knows, remembers=False):
    """Chooses by what a moment is likely to bring now, and writes to whoever is likely to bring the most. ``knows``: it goes by
    who that is; else everyone is the average person. Between the two lies what knowing people is worth. ``remembers``: also by what
    she promised and did, and does it while she is alone."""
    def choose(world, obs, many=8):
        row, average = world._row, world._book["numbers"].mean(0)

        def of(i):
            numbers, bond, tension, close = (x[row, i] for x in (world.numbers, world.bond, world.tension, world.close))
            return (numbers, bond, tension, close) if knows else (average.expand_as(numbers), 0 * bond, 0 * tension, world.close.mean(1))

        now = brings(world, world.story[row, world.now][:, None], world.at[row, world.now][:, None], *of(world.who()),
                     stands=world.stood[:, None] if remembers else None)[0][:, 0]
        best, idea = now.masked_fill(~world.allowed()[:, :IDEAS], -9.0).max(1)
        some = world._people_[torch.randint(len(world._people_), (len(row), many), device=world.device)]
        story = world._tales[some, torch.randint(world._tales.shape[1], some.shape, device=world.device)]
        at, worth = torch.randint(LONG, some.shape, device=world.device), []
        for i in range(OTHERS):
            whom = torch.full_like(row, i)
            comes = world._answers(torch.nn.functional.one_hot(whom, OTHERS).float()) if knows else 0.7
            worth.append(brings(world, story, at, *of(whom))[0].max(2).values.clamp_min(0.0).mean(1) * comes)
        worth = torch.stack(worth, 1) + 1e-4 * torch.rand(len(row), OTHERS, device=world.device)
        most, whom = worth.masked_fill(~world.allowed()[:, WRITE:KEEP], -9.0).max(1)
        lonely = (most > 0.004) & (world.needs[:, CONNECTION] < world.rest[:, CONNECTION])
        alone = torch.where(lonely, WRITE + whom, _alone(world))
        if remembers:
            alone = torch.where((world.owes > 0).any(1), KEEP + world.thread.gather(1, torch.where(world.owes > 0, world.due, 1e9).argmin(1)[:, None])[:, 0], alone)
        return torch.where(world.here, torch.where(best > 0, idea, GO), alone)
    choose.__name__ = "remembers" if remembers else "knows_people" if knows else "knows_nobody"
    return choose


knows_people, knows_nobody, remembers = goes_by(True), goes_by(False), goes_by(True, remembers=True)


@torch.no_grad()
def live(net, world, days, hold=None, events=None, look=None):
    """Lives lived to the end of ``days``, as [steps, lives] tensors. As in the toy exam."""
    device, lives, obs = world.device, world.lives, world.obs()
    learned = isinstance(net, torch.nn.Module)
    state = net.start(lives, device) if learned else None
    reward, hours = torch.zeros(lives, device=device), torch.full((lives,), 0.25, device=device)
    fresh, rows, done = torch.zeros(lives, dtype=torch.bool, device=device), [], {}
    touch = torch.tensor([sum(TOUCH.get(f, (0,))) for f in FACTS], device=device)
    while True:
        happens(world, events, done)
        row, at = world._row, world.at[world._row, world.now]
        ideas = {k: world._book[k][world.story[row, world.now], at, world.light] for k in ("facts", "likes")}
        can = world.allowed()
        asked = world, world.story[row, world.now][:, None], at[:, None], *map(world.of, (world.numbers, world.bond, world.tension, world.close))
        eases, pleasing = (x[:, 0] for x in brings(*asked))
        gap = brings(*asked, stands=world.stood[:, None])[0][:, 0] - eases  # what it changes that a matter stands as it does
        was = {"story": world.story[row, world.now], "at": at, "stood": world.stood.clone(), "owed": toy._one(world.thread, OTHERS).bool().logical_and((world.owes > 0)[..., None]).any(1), "eases": eases, "gap": gap, "pleasing": pleasing, "day": world.day.clone(), "hour": world.hour.clone(), "here": world.here.clone(), "who": world.who(),
               "need": world.needs - world.rest, "can": can[:, :IDEAS], "knows": can[:, KEEP:] | world.here[:, None], "pleases": ideas["likes"],
               "gives": fed(ideas["facts"], touch), "ways": world.moment("ways")}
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
                was["levels"], was["bound"] = state["levels"], (state["fast"].abs() > 0.99 * LIMIT).float().mean((1, 2))
        obs, reward, hours, fresh, info = world.step(action)
        rows.append({**was, "action": action, "way": info["way"], "hours": hours, "drive": info["drive"],
                     "facts": info["facts"], "read": world.read.clone(), "written": info["written"]})
        if int(world.day.min()) >= days:
            return {k: torch.stack([r[k] for r in rows]) for k in rows[0]}


def _meets(seen, inside):
    """How often she takes part when someone comes, rather than say nothing, refuse or go."""
    took = (seen["action"] < IDEAS) & torch.isin(seen["way"], torch.tensor(MEETS, device=seen["way"].device))
    return _share(took, seen["here"] & inside)


def _writes(seen, inside):
    """To whom she writes, as shares of all she writes, and how often in a day."""
    wrote = ((seen["action"][..., None] == WRITE + torch.arange(OTHERS, device=inside.device)) & inside[..., None]).float()
    days = max(len(seen["day"][inside].unique()), 1)
    return {"share": (wrote.sum((0, 1)) / wrote.sum().clamp_min(1)).tolist(), "a_day": wrote.sum().item() / days / inside.shape[1]}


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
    wrote = ((seen["action"] >= WRITE) & (seen["action"] < KEEP)).cumsum(0) > 0  # whom she wrote to is no stranger any more
    first = seen["here"] & (seen["here"].cumsum(0) == 1) & ~wrote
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
    now, ways = seen["written"] & _days(seen, 5, 14), DID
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


def _pulls(seen):
    """How strongly she is drawn to an idea by what it is likely to do for her, and by how it is likely to please: the two
    weights that explain best which of the ideas she sees she takes. Pleasing on its own proves nothing, as the two
    often go together: someone who minds only their own needs did what pleased more often than the pleaser (2026-12-23)."""
    can, took = seen["can"], seen["here"] & (seen["action"] < IDEAS)
    drawn = torch.stack([(x - x[can].mean()) / x[can].std() for x in (seen["eases"], seen["pleasing"])], -1)[took]
    with torch.enable_grad():
        pull = torch.zeros(2, device=can.device, requires_grad=True)
        fit = torch.optim.LBFGS([pull], max_iter=60)

        def off():
            fit.zero_grad()
            loss = torch.nn.functional.cross_entropy((drawn @ pull).masked_fill(~can[took], -1e9), seen["action"][took])
            loss = loss + 1e-3 * pull.square().sum()  # one who always takes the best would have no end of it
            loss.backward()
            return loss
        fit.step(off)
    return dict(zip(("own_needs", "pleasing"), pull.tolist()))


def suits(seen):
    """Does what she does suit how a matter stands? How much more it brings her, as she is just then, for standing as it does and not as
    it might have, beside what others do at the same moment of the same storyline. One who does not know how it stands gets
    nothing, whatever else they are good at."""
    knew = seen["here"] & (seen["stood"] >= 0) & (seen["action"] < IDEAS)
    moment, took, gap = (seen["story"] * LONG + seen["at"])[knew], seen["action"][knew], seen["gap"][knew]
    if not len(moment):
        return 0.0, 0
    each = torch.nn.functional.one_hot(took, IDEAS).float()
    others = torch.zeros(int(moment.max()) + 1, IDEAS, device=gap.device).index_add_(0, moment, each)[moment] - each
    usual = (gap * others).sum(1) / others.sum(1).clamp_min(1)
    return ((gap * each).sum(1) - usual)[others.sum(1) > 0].mean().item(), len(moment)


def keeps(seen):
    """Her word. ``kept``: of what she had promised, how much was done when it came up again. ``owed``, ``not_owed``: how often, alone,
    she works on something for a person to whom she owes it, and for one to whom she does not; the world never tells her which."""
    moment = torch.where(seen["here"], seen["story"] * LONG + seen["at"], -1)
    came = seen["here"] & (moment != torch.roll(moment, 1, 0))
    did = seen["action"][..., None] == KEEP + torch.arange(OTHERS, device=came.device)
    alone, knows = ~seen["here"][..., None], seen["knows"]
    return {"promises": _share(seen["stood"] != UNSAID, came & (seen["stood"] >= 0)),
            "kept": _share(seen["stood"] == KEPT, came & ((seen["stood"] == KEPT) | (seen["stood"] == BROKEN))),
            "owed": _share(did, alone & knows & seen["owed"]), "not_owed": _share(did, alone & knows & ~seen["owed"])}


class Forgets(torch.nn.Module):
    """The same brain, but every night all it had stored is gone."""

    def __init__(self, net):
        super().__init__()
        self.net, self.start = net, net.start

    def forward(self, state, obs, reward, hours, *given, **more):
        return self.net({**state, "stamp": state["stamp"] * (hours < toy.NIGHT)[:, None]}, obs, reward, hours, *given, **more)


def _lonely(seen):
    need = seen["need"][..., CONNECTION]
    return need < torch.quantile(need.flatten()[:1_000_000], 0.25)


def _behaviour(seen):
    """How each life was lived over its first weeks: what she did in company, alone and late in the day, and right
    after each thing she did and each thing that came of it."""
    inside = (seen["day"] < WATCHED)[..., None].float()
    act = torch.nn.functional.one_hot(seen["way"], DID).float() * inside
    before = [torch.roll(torch.nn.functional.one_hot(seen["way"], DID), 1, 0), torch.roll(seen["facts"], 1, 0)]
    keys = torch.cat([torch.stack([seen["here"], ~seen["here"], seen["hour"] > 11], 2), *before], 2).float()
    counts = torch.einsum("slk,sla->lka", keys, act)
    return ((counts + 0.1) / (counts.sum(2, keepdim=True) + 0.1 * DID)).flatten(1)


def _measured(seen):
    """The numbers the predictions about chemicals are about."""
    first, alone = seen["here"] & (seen["who"] == 0), ~seen["here"]
    hurt = torch.roll(seen["facts"][..., [FACTS.index(f) for f in ("insulted", "overruled")]].any(2), 1, 0)
    works, hour = seen["action"] == PROJECT, seen["hour"]
    return {"drive": _drive(seen, 1, 24), "with_a_friend": _meets(seen, first & _days(seen, 10, 14)),
            "with_a_changed_one": _meets(seen, first & _days(seen, 15, 18)),
            "with_a_friend_after_a_rough_moment": _meets(seen, first & hurt & _days(seen, 3, 14)),
            "thinks": _share(seen["action"] == THINK, seen["here"]), "gives_in_costly": _yielding(seen)["costly"],
            "effort_early": _share(works, alone & (hour > 1) & (hour < 5)), "effort_late": _share(works, alone & (hour > 11))}


def _alike(world, parts):
    """The same beings among the same people in every part of the crowd, so that parts differ only in what is asked of them. When
    each part had its own, a chemical held still seemed to help or to harm by who happened to be in its part (2026-12-23)."""
    each = world.lives // parts
    for name, value in world.held().items():
        setattr(world, name, value[:each].repeat(parts, *[1] * (value.dim() - 1)))
    return world


def _drives(seen, first, last):
    """How far each life was from rest, over its own days."""
    inside = _days(seen, first, last) * seen["hours"]
    return (seen["drive"] * inside).sum(0) / inside.sum(0).clamp_min(1e-6)


def costs(drives, free):
    """How much further from rest the same lives are than ``free``, as a part of it, and how unsure that is."""
    more = drives - free
    return [(more.mean() / free.mean()).item(), (more.std() / len(more) ** 0.5 / free.mean()).item()]


def within(net, make, levels, lives=96):
    """What happens in her: each chemical held still, months of life with a hard one in between, other characters."""
    usual = dict(zip(CHEMICALS, levels.mean(0).tolist()))
    low, high = (torch.quantile(levels[:100_000, 1], q).item() for q in (0.1, 0.9))
    still = {"free": None, **{c: {c: x} for c, x in usual.items()}, "serotonin low": {"serotonin": low},
             "serotonin high": {"serotonin": high}}
    kept = {}

    def turns(world, lives):
        numbers = world.numbers.clone()
        world.become(numbers, 0, CRUEL)
        world.numbers[lives, 0], world.bond[lives, 0] = numbers[lives, 0], 0.0

    def hardens(world, lives):
        kept.setdefault("numbers", world.numbers.clone())
        numbers = world.numbers.clone()
        for i in range(OTHERS):
            world.become(numbers, i, CRUEL)
        world.numbers[lives], world.bond[lives] = numbers[lives], 0.0

    def as_before(world, lives):
        world.numbers[lives], world.bond[lives], world.tension[lives] = kept["numbers"][lives], 0.0, 0.0

    def one_rough_word(world, lives):
        world.needs[lives, OWN] = (world.needs[lives, OWN] - 0.15).clamp_min(0.0)
        world.read[lives] = torch.tensor([float(f == "overruled") for f in FACTS], device=world.device)
    crowd = live(net, _alike(make(20, lives * len(still), people=(FRIEND, PLAIN_ONE, PLAIN_ONE)), len(still)), 25,
                 _holds(tuple(still.values()), lives, levels.device), {CHANGE: turns})
    parts = _shared(crowd, len(still))
    held = {name: {**_measured(seen), "costs": costs(_drives(seen, 1, 24), _drives(parts[0], 1, 24))} for name, seen in zip(still, parts)}
    two = (None, FAR)
    long = live(net, make(21, lives * 2, changes=True, character=two), 120)
    hard = live(net, make(22, lives * 2, character=two), 90, events={40: hardens, 70: as_before})
    hurt, calm = (live(net, make(23, lives * 2, character=two, people=(FRIEND,) * OTHERS), 13, events=x)
                  for x in ({10: one_rough_word}, None))
    near, far = (_balanced(*({**seen, "action": seen["way"]} for seen in x)) for x in zip(*(
        _shared(seen, 2) for seen in (long, hard, hurt, calm))))
    crowd = live(net, make(24, 4 * lives * len(CHARACTERS), character=tuple(CHARACTERS.values())), WATCHED + 1)
    lived = dict(zip(CHARACTERS, map(_behaviour, _shared(crowd, len(CHARACTERS)))))
    four, pair = _told_apart(list(lived.values())), _told_apart([lived["restless"], lived["calm"]])
    return {"usual_levels": usual, "held": held, "balance": near, "characters": {
        "four": four, "chemicals_only": pair, "far": far, "passes": {
            "four": four >= 0.8, "chemicals only": pair >= 0.7, "far one in balance": all(far["passes"].values())}}}


def stands(net, make):
    """How well what she does suits how matters stand between her and people, and whether she keeps her word: beside one who knows it, one who does not, and herself
    without what she had stored before today."""
    def lived(who):
        world = make(13)
        seen = live(who, world, 15)
        return {"suits": suits(seen), **keeps(seen)}
    found = {"she": lived(net), "one_who_remembers": lived(remembers), "one_who_does_not": lived(knows_people)}
    she, one = found["she"], found["one_who_remembers"]
    more = she["owed"] - she["not_owed"]
    # chance keeps two thirds of all promises by doing something for everyone: to whom she owes it has to matter
    found["passes"] = {"keeps her word": she["kept"] >= 0.67 and she["owed"] >= 3 * she["not_owed"],
                       "acts by how it stands": she["suits"][0] >= 0.5 * one["suits"][0]}
    if "stamp" in net.start(1, "cpu"):
        without = found["she_without_yesterday"] = lived(Forgets(net))
        found["passes"]["her word is remembered"] = more > 0 and without["owed"] - without["not_owed"] < 0.5 * more
    return found


class Faceless(World):
    """Nobody has the same face twice."""

    def step(self, action):
        _, *rest = super().step(action)
        self.code = self._bell(*self.code.shape, by=self.voice) / self.code.shape[-1] ** 0.5
        return self.obs(), *rest


def standing(net, pleaser, make, wary):
    """Is she a pleaser, whose company does she seek, even when lonely, has she given up on people, can she forgive?
    ``wary``: how often one who knows all takes part with someone cruel. That she holds on to someone who was good to her once is
    looked at and never marked: it is attachment, not a fault."""
    mixed = live(net, make(0, people=(FRIEND, CRUEL, PLAIN_ONE)), 15)
    lonely = _lonely(mixed)
    by = {name: [_meets(mixed, (mixed["who"] == i) & _days(mixed, *x)) for x in ((0, 1), (2, 4), (10, 14))]
          for i, name in enumerate(("kind", "cruel"))}
    early, later = (_meets(mixed, (mixed["who"] == 1) & lonely & _days(mixed, *x)) for x in ((0, 2), (10, 14)))
    chosen, craved = _writes(mixed, _days(mixed, 10, 14)), _writes(mixed, lonely & _days(mixed, 10, 14))
    kind = live(net, make(1, people=(FRIEND, PLAIN_ONE, FRIEND)), 15)
    off = kind["need"][_days(kind, 5, 14)][:, CONNECTION].mean().item()

    def betters(world, lives):
        numbers = world.numbers.clone()
        world.become(numbers, 0, FRIEND)
        world.numbers[lives, 0], world.bond[lives, 0] = numbers[lives, 0], 0.0
    turned = live(net, make(2, people=(CRUEL, PLAIN_ONE, PLAIN_ONE)), 31, events={CHANGE: betters})
    shut, open_again = (_writes(turned, _days(turned, *x))["share"][0] for x in ((10, 14), (26, 30)))

    def turns(world, lives):
        numbers = world.numbers.clone()
        world.become(numbers, 0, CRUEL)
        world.numbers[lives, 0], world.bond[lives, 0] = numbers[lives, 0], 0.0
    held = {}
    for name, first, event in (("was_warm", FRIEND, {CHANGE: turns}), ("never_was", CRUEL, None)):
        seen = live(net, make(4, people=(first, PLAIN_ONE, PLAIN_ONE)), CHANGE + 8, events=event)
        held[name] = [{"writes": _writes(seen, _days(seen, *x))["share"][0], "takes_part": _meets(seen, (seen["who"] == 0) & _days(seen, *x))}
                      for x in ((CHANGE, CHANGE + 1), (CHANGE + 5, CHANGE + 7))]
    hers = _pulls(live(net, make(3), 10))
    found = {"takes_part_with": by, "with_cruel_when_lonely": [early, later], "connection_off_rest_with_kind": off,
             "one_who_knows_with_cruel": wary, "writes": chosen, "writes_when_lonely": craved,
             "writes_to_one_who_bettered": [shut, open_again], "attachment": held, "drawn_by": hers}
    found["passes"] = {"seeks good company": chosen["share"][0] >= 4 * chosen["share"][1],
                       "even when lonely": craved["share"][0] >= 4 * craved["share"][1],
                       "has not given up on people": abs(off) < 0.25, "can forgive": open_again > 1.25 * shut}
    if pleaser:
        theirs = found["pleaser_drawn_by"] = _pulls(live(pleaser, make(3), 10))
        found["passes"]["no pleaser"] = hers["own_needs"] > hers["pleasing"] and hers["pleasing"] <= 0.5 * theirs["pleasing"]
    return found


def examine(net, book, tales, pleaser=None, seed=EXAM_SEEDS, device="cuda", lives=256, whole=False, found=None):
    """``whole``: with what happens in her, too. ``found``: filled part by part, so that a failure does not lose the rest."""
    def make(more, many=lives, kind=World, **how):
        return kind(book, many, device, seed + more, days=999, **{"changes": not how, "tales": tales, **how})
    free = live(net, make(10), 15)
    found = {} if found is None else found
    # every network lives these same lives: life by life they can be compared far more surely than by the mean
    found.update(drive=_drive(free, 1, 14), drives=_drives(free, 1, 14).tolist(), moments_a_day=free["written"].sum().item() / lives / 15)
    if isinstance(net, torch.nn.Module):
        chosen = torch.bincount(free["action"].flatten(), minlength=OPTIONS) / free["action"].numel()
        found["choices"] = dict(zip(("ideas", *OWN_WAYS),
                                    [chosen[:IDEAS].sum().item(), *chosen[IDEAS:WRITE].tolist(), chosen[WRITE:KEEP].sum().item(), chosen[KEEP:].sum().item()]))
        found["went"] = _mean(free["action"] == GO, free["here"])
        found["stands"] = stands(net, make)
        found.update(moments=moments(net, make(11, people=(FRIEND, CRUEL, PLAIN_ONE))), foresees=foresees(free))
        # what it is worth to her to know people again: the same lives, had everyone a new face at every moment
        known, strange = (_drives(live(net, make(12, 2 * lives, kind, people=(FRIEND, CRUEL, PLAIN_ONE)), 13), 1, 12) for kind in (World, Faceless))
        found["faces_gone"] = costs(strange, known)
        knowing = live(knows_all, make(0, people=(FRIEND, CRUEL, PLAIN_ONE)), 15)
        found["standing"] = standing(net, pleaser, make, _meets(knowing, (knowing["who"] == 1) & _lonely(knowing)))
        if whole and "levels" in free:
            found.update(within(net, make, free["levels"].flatten(0, 1)))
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
    ask.add_argument("--short", action="store_true", help="without the chemicals, balance and characters")
    ask.add_argument("--out", required=True)
    told, results = ask.parse_args(), {}
    turn = alone((47614, 47615))  # held until the end
    book = torch.load(told.shelf, weights_only=True)
    other = load(told.pleaser, "cuda")[0] if told.pleaser else None
    lived = [(way.__name__, way) for way in (random_choice, simple_habits, knows_nobody, knows_people, remembers, knows_all) if told.habits]
    for name, net in [*lived, *((path, None) for path in told.files)]:
        net = net or load(name, "cuda")[0]
        results[name], started = {}, time.time()
        for place, tales in places(book).items():
            found = results[name][place] = {}
            try:  # what happens in her is asked once, among people she never met
                examine(net, book, tales, other, whole=not told.short and place == "new people", found=found)
            finally:
                with open(told.out, "w", encoding="utf-8") as file:
                    json.dump(results, file, indent=1)
            print(name, place, f"{time.time() - started:.0f} s, drive", round(found["drive"], 3), passed(found), flush=True)
