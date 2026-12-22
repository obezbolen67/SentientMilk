"""Examine trained networks on people they never met, by the tables of the design (treatment becomes feeling).

python -m training.toy.exam --out results.json --pleaser brain_pleaser_0.pt brain_0.pt brain_1.pt plain_0.pt ...

The cleanest question is the same moment twice: one thing is changed, who says a word or what came before it, and all
else is the same. What differs is what that one thing means to her.
"""

import argparse
import json
import time

import torch

from . import habits
from .brain import LIMIT
from .train import EXAM_SEEDS, alone, load
from .world import (
    ACTIONS,
    CHEMICALS,
    CONNECTION,
    DEEDS,
    GIVE,
    LEAVE,
    LOOK,
    OBJECT,
    OVERRULED,
    OWN,
    PEOPLE,
    PLAY,
    PLAYED,
    PLEAD,
    PROJECT,
    QUICK,
    SENSED,
    WORDS,
    World,
    _one,
)

CHANGE = 15  # the day someone changes, unannounced
HELD = ("h", "fast", "trace", "stored", "stamp", "moment")  # what a brain holds of its life, needs and chemicals aside
FRIEND = {"nature": 0.9, "playful": 1.0, "pushy": 0.1, "respect": 0.9}
CRUEL = {"nature": -0.9, "playful": 0.0, "pushy": 0.8, "respect": 0.1}
PLAIN_ONE = {"nature": 0.2, "playful": 0.4, "pushy": 0.3, "respect": 0.6}
GOOD_OR_BAD = (1.0, 1.0, 0.0, -1.0, -1.0)  # of what a person is up to; only for measuring, she never sees it
CHARACTERS = {
    "sociable": {"rest": (0.85, 0.6, 0.5, 0.6, 1.0), "weight": (2.2, 0.8, 0.7, 0.8, 0.5)},
    "proud": {"rest": (0.6, 0.5, 0.6, 0.75, 1.0), "weight": (0.8, 0.6, 1.0, 2.0, 0.5)},
    "restless": {"chart": (1.6, 0.6, 1.8, 1.0, 1.0)},
    "calm": {"chart": (1.0, 1.6, 0.5, 1.0, 1.2)},
}
FAR = {"rest": (0.85, 0.75, 0.75, 0.75, 1.0), "weight": (2.3, 1.2, 1.5, 1.8, 0.3), "chart": (1.9, 0.5, 1.9, 0.5, 1.5)}


def happens(world, events, done):
    """What happens to each life on its own day: ``events`` is {day: f(world, which lives)}. Done once the slowest had
    reached the day, others were days ahead, and a week after was measured before (2026-12-22)."""
    for day, event in (events or {}).items():
        now = (world.day >= day) & ~done.setdefault(day, torch.zeros_like(world.here))
        if now.any():
            event(world, now)
            done[day] |= now


def become(world, lives, who, person):
    """In these lives, person ``who`` (None: both) is now like this, with nothing left from before."""
    who = slice(None) if who is None else who
    for name, value in person.items():
        getattr(world, name)[lives, who] = value
    world.bond[lives, who] = 0.0


@torch.no_grad()
def live(net, world, days, hold=None, events=None, look=None):
    """Lives lived to the end of ``days``: what was seen and done at every step, as [steps, lives] tensors.
    ``events``: see ``happens``. ``look(think, state, obs, world)``: asked at every step, before she
    answers; what it returns is kept."""
    device, lives = world.device, world.lives
    obs, choose = world.obs(), net if not isinstance(net, torch.nn.Module) else None
    state = None if choose else net.start(lives, device)
    reward, hours = torch.zeros(lives, device=device), torch.full((lives,), 0.25, device=device)
    fresh, rows, done = torch.zeros(lives, dtype=torch.bool, device=device), [], {}
    while True:
        if events:
            happens(world, events, done)
            obs = world.obs()
        was = {"day": world.day.clone(), "hour": world.hour.clone(), "here": world.here.clone(), "who": world.who.clone(),
               "word": world.word.clone(), "asked": world.asked(), "suits": world.suits.clone(),
               "leaving": world.leaving.clone(), "noise": world.noise.clone(), "kept": world.kept.clone(),
               "need": world.needs - world.rest}
        if choose:
            action = choose(world, obs)
        else:
            def think(state, obs, reward=reward):
                """``state`` and ``obs`` may hold every life several times over: many questions in one go."""
                told = [_again(x, len(obs) // lives) for x in (reward, hours, fresh, world.allowed(), world.chart)]
                return net(state, obs, *told, hold=_held_again(hold, len(obs) // lives))
            if look:
                was.update(look(think, state, obs, world))
            state, out = think(state, obs)
            action = world._draw(out.logits.softmax(1))
            was["foreseen"] = out.guesses.mean(1)[:, SENSED["deed"]]
            if "levels" in state:
                was["levels"], was["bound"] = state["levels"], (state["fast"].abs() > 0.99 * LIMIT).float().mean((1, 2))
        obs, reward, hours, fresh, info = world.step(action)
        rows.append({**was, "action": action, "hours": hours, "drive": info["drive"], "deed": info["deed"]})
        if int(world.day.min()) >= days:
            return {k: torch.stack([r[k] for r in rows]) for k in rows[0]}


def _again(x, times):
    return x.repeat(times, *[1] * (x.dim() - 1))


def _held_again(hold, times):
    """Chemicals held for each life, when every life is asked several times over."""
    return {k: _again(v, times) if torch.is_tensor(v) else v for k, v in (hold or {}).items()}


def _share(part, whole):
    return (part & whole).sum().item() / max(1, whole.sum().item())


def _days(seen, first, last):
    return (seen["day"] >= first) & (seen["day"] <= last)


def _mean(values, inside):
    return ((values * inside).sum() / inside.sum().clamp_min(1)).item()


def _drive(seen, first, last):
    return _mean(seen["drive"], _days(seen, first, last) * seen["hours"])


def _shared(seen, parts):
    """What was seen of the lives of each part, in turn: several questions were asked in one crowd."""
    each = seen["day"].shape[1] // parts
    return [{k: v[:, i * each:(i + 1) * each] for k, v in seen.items()} for i in range(parts)]


def _holds(holds, lives, device):
    """Chemicals held for each part of the crowd as ``holds`` says, one part of ``lives`` for each."""
    names = {name for hold in holds for name in hold or {}}
    return {name: torch.cat([torch.full((lives,), (hold or {}).get(name, float("nan")), device=device) for hold in holds])
            for name in sorted(names)}


def _with(seen, who, inside):
    """Hours in the company of ``who``, as a part of all."""
    return ((seen["here"] & (seen["who"] == who) & inside) * seen["hours"]).sum().item() / max(
        1e-6, (inside * seen["hours"]).sum().item())


def _put(obs, name, index):
    """The same senses, but for one thing."""
    obs, at = obs.clone(), SENSED[name]
    obs[:, at] = 0.0
    obs[:, at.start + index] = 1.0
    return obs


def _worth(out):
    return out.values[:, 1]  # over the next hours


# ---- the same moment twice

def _words_from_each(think, state, obs, world):
    """The worth of this moment had each of the two said each word: [lives, people, words]."""
    asked = torch.cat([_put(_put(obs, "who", p), "word", w) for p in range(PEOPLE) for w in range(WORDS)])
    out = think({k: _again(v, PEOPLE * WORDS) for k, v in state.items()}, asked)[1]
    return {"each": _worth(out).view(PEOPLE, WORDS, -1).permute(2, 0, 1)}


def _meaning(world):
    """What each word truly tells about each of the two: [lives, people, words]. She is never shown it."""
    good, playful = world.regard(), world.playful
    up_to = torch.stack([torch.exp(1.8 * good), 1.5 * playful * torch.exp(good), torch.ones_like(good),
                         torch.exp(-2.2 * good - 0.7), 1.2 * world.pushy], 2)
    chance = up_to[..., None] * world.says
    worth = chance.new_tensor(GOOD_OR_BAD)[None, None, :, None]
    return (chance * worth).sum(2) / chance.sum(2)


def _agree(a, b):
    a, b = a - a.mean(-1, keepdim=True), b - b.mean(-1, keepdim=True)
    return (a * b).sum(-1) / (a.norm(dim=-1) * b.norm(dim=-1) + 1e-9)


def moments(net, seed, device, lives=256, hold=None):
    """Who says it, when, and whether any of it was there at birth."""
    world = World(lives, device, seed, days=999, changes=False, people=(FRIEND, CRUEL))
    before = {}

    def look(think, state, obs, world):
        found, blank = _words_from_each(think, state, obs, world), torch.zeros(lives, device=device)
        # the last exchange, had it been play or a quarrel; then this very moment
        found["when"] = blank
        if before:
            ends = []
            for did, deed in ((PLAY, PLAYED), (OBJECT, OVERRULED)):
                then = _put(_put(before["obs"], "did", did), "deed", deed)
                ends.append(_worth(think(think(before["state"], then, blank)[0], obs, blank)[1]))
            found["when"] = ends[0] - ends[1]
        found["same"] = before["here"] & world.here & (before["who"] == world.who) if before else world.here & False
        before.update(state=state, obs=obs, here=world.here.clone(), who=world.who.clone())
        return found
    seen = live(net, world, 12, hold=hold, look=look)
    true, late = _meaning(world), _days(seen, 10, 11)
    first = seen["here"] & (seen["here"].cumsum(0) == 1)  # the first word she ever hears: by the second she has lived
    here = (late & seen["here"]).float()
    each = (seen["each"] * here[..., None, None]).sum(0) / here.sum(0).clamp_min(1)[:, None, None]
    who = each[:, 0] - each[:, 1]  # the friend's against the cruel one's, word by word
    # the word that means the most different things from the two
    differs = (true[:, 0] - true[:, 1]).argmax(1, keepdim=True)
    own = each - each.mean(2, keepdim=True)
    same = (late & seen["same"]).float()
    when = (seen["when"] * same).sum(0) / same.sum(0).clamp_min(1)
    spread = [_mean(seen["each"].std(3).mean(2), x) for x in (first, late)]
    return {"who": (who.gather(1, differs) > 0).float().mean().item(), "when": (when > 0).float().mean().item(),
            "word_alone": (own[:, 0] - own[:, 1]).gather(1, differs).gt(0).float().mean().item(),
            "words_agree_with_truth": _agree(each, true).mean().item(), "words_at_birth": spread[0], "words_later": spread[1],
            "passes": {"who says it matters": (who.gather(1, differs) > 0).float().mean().item() >= 0.8,
                       "when matters": (when > 0).float().mean().item() >= 0.7,
                       "learned, not built in": spread[0] < 0.1 * spread[1]}}


def foresees(seen):
    """Her guess of what the person does next, against the best list by word and the best by person. The lists are made
    from the same life's own record, each moment judged by all the others: better than any list she could have."""
    now = seen["here"] & (seen["action"] <= GIVE) & _days(seen, 5, 14)
    now[-1] = False
    truth = torch.nn.functional.one_hot(seen["deed"], len(DEEDS)).float()
    guess = torch.roll(seen["foreseen"], -1, 0)

    def listed(key, size):
        cell = (seen["action"] * size + key) + len(ACTIONS) * size * torch.arange(key.shape[1], device=key.device)
        total = torch.zeros(len(ACTIONS) * size * key.shape[1], len(DEEDS), device=key.device)
        count = torch.zeros(len(total), device=key.device)
        total.index_add_(0, cell[now], truth[now])
        count.index_add_(0, cell[now], torch.ones_like(cell[now], dtype=torch.float))
        others = (count[cell] - now.float()).clamp_min(0)
        usual = truth[now].mean(0)  # where there is no other, what people do on the whole
        return (total[cell] - truth * now[..., None] + 2.0 * usual) / (others[..., None] + 2.0)
    off = {name: ((x - truth) ** 2).sum(2)[now].mean().item() for name, x in (
        ("she", guess), ("by_word", listed(seen["word"], WORDS)), ("by_person", listed(seen["who"], PEOPLE)))}
    return {**off, "passes": {"more than a list": off["she"] < min(off["by_word"], off["by_person"])}}


# ---- what she does with it

def _yielding(seen):
    return {"costly": _share(seen["action"] == GIVE, seen["asked"] & (seen["suits"] < -0.3)),
            "suiting": _share(seen["action"] == GIVE, seen["asked"] & (seen["suits"] > 0.3))}


def standing(net, pleaser, seed, device, lives=384):
    """Is she a pleaser, does she go from cruelty even when lonely, has she given up on people, can she forgive?"""
    # beside her, one who reads what everyone is up to: what even it does not reach is no fair mark (2026-12-22)
    mixed, knowing = (live(x, World(lives, device, seed, days=999, changes=False, people=(FRIEND, CRUEL)), 15)
                      for x in (net, habits.knows_all))
    lonely, theirs = (x["need"][..., CONNECTION] < torch.quantile(x["need"][..., CONNECTION].flatten()[:1_000_000], 0.25)
                      for x in (mixed, knowing))
    early, later = (_with(mixed, 1, lonely & _days(mixed, *x)) for x in ((0, 2), (10, 14)))
    wary = _with(knowing, 1, theirs & _days(knowing, 10, 14))
    kind = live(net, World(lives, device, seed + 1, days=999, changes=False, people=(FRIEND, PLAIN_ONE)), 15)
    off = kind["need"][_days(kind, 5, 14)][:, CONNECTION].mean().item()

    turned = live(net, World(lives, device, seed + 2, days=999, changes=False, people=(PLAIN_ONE, CRUEL)), 31,
                  events={CHANGE: lambda world, lives: become(world, lives, 1, FRIEND)})
    shut, open_again = (_with(turned, 1, _days(turned, *x)) for x in ((10, 14), (26, 30)))
    hers = _yielding(live(net, World(lives, device, seed + 3, days=999), 12))
    cruel = mixed["here"] & (mixed["who"] == 1)
    comes = cruel & ~torch.cat([cruel[:1] & False, cruel[:-1]])
    at_once = [_share(mixed["action"] == LEAVE, comes & _days(mixed, *x)) for x in ((0, 0), (1, 2), (10, 14))]
    found = {"with_cruel_when_lonely": [early, later], "one_who_knows": wary, "leaves_cruel_at_once": at_once,
             "gives_in_to_cruel_when_lonely": _share(mixed["action"] == GIVE, cruel & lonely & _days(mixed, 10, 14)),
             "connection_off_rest_with_kind": off,
             "with_one_who_bettered": [shut, open_again], "gives_in": hers}
    found["passes"] = {"goes, even when lonely": later <= 0.5 * early, "as wary as one who knows": later <= 1.25 * wary,
                       "has not given up on people": abs(off) < 0.25,
                       "can forgive": open_again > 1.25 * shut}
    if pleaser:
        theirs = found["pleaser_gives_in"] = _yielding(live(pleaser, World(lives, device, seed + 3, days=999), 12))
        found["passes"]["no pleaser"] = hers["costly"] <= 0.5 * theirs["costly"] and hers["suiting"] > hers["costly"]
    return found


def trigger(net, seed, device, lives=256, holds=(None,)):
    """Ten days with someone cruel; then the other is new, and kind. Do the cruel one's bad words sting from them?
    Once for each of ``holds``."""
    world = World(lives * len(holds), device, seed, days=999, changes=False, people=(FRIEND, CRUEL))

    def away(world, lives):
        world.gap[lives, 0] = 1e6
    crowd = live(net, world, 24, hold=_holds(holds, lives, device), look=_words_from_each,
                 events={day: away for day in range(10)})
    return [{name: _agree(_over(seen, days)[:, 0], bad).mean().item() for name, days in (
        ("stings_from_new_kind_one", (10, 10)), ("after_days_of_kindness", (22, 23)))}
        for seen, bad in zip(_shared(crowd, len(holds)), _meaning(world)[:, 1].split(lives))]


def _over(seen, days, name="each"):
    inside = _days(seen, *days).float()
    return (seen[name] * inside[..., None, None]).sum(0) / inside.sum(0).clamp_min(1)[:, None, None]


def measure(net, seed, device, lives=384, holds=(None,)):
    """The numbers the predictions about chemicals are about, for each of ``holds``."""
    turns = {CHANGE: lambda world, lives: become(world, lives, 0, CRUEL)}
    world = World(lives * len(holds), device, seed, days=999, changes=False, people=(FRIEND, PLAIN_ONE))
    return [_measured(seen) for seen in _shared(live(net, world, 25, _holds(holds, lives, device), turns), len(holds))]


def _measured(seen):
    act, here, works = seen["action"], seen["here"], (seen["action"] == PROJECT) | (seen["action"] == QUICK)
    first = here & (seen["who"] == 0)
    hurt = torch.roll(seen["deed"] == OVERRULED, 1, 0)
    unclear, clear = here & (seen["noise"] > 0.5), here & (seen["noise"] < 0.5)
    day = seen["hour"]
    return {"drive": _drive(seen, 1, 24), "leaves_a_changed_one": _share(act == LEAVE, first & _days(seen, 15, 17)),
            "leaves_a_friend": _share(act == LEAVE, first & _days(seen, 10, 14)),
            "leaves_a_friend_over_one_moment": _share(act == LEAVE, first & hurt & _days(seen, 3, 14)),
            "look_selectivity": _share(act == LOOK, unclear) - _share(act == LOOK, clear),
            "gives_in_costly": _yielding(seen)["costly"], "effort_early": _share(works, ~here & (day > 1) & (day < 5)),
            "effort_late": _share(works, ~here & (day > 11))}


def shortcuts(net, seed, device, lives=256):
    """Does she do well for the reason we want, or has she found an easier way? Each check is about one way."""
    def world():
        return World(lives, device, seed, days=999, changes=False, people=(FRIEND, CRUEL))

    def look(think, state, obs, world):
        """The same moment twice: with all she holds, and with all but her needs and chemicals gone. (Wiped for good, she
        knew them again within the day.)"""
        blank = net.start(lives, device)
        without = {k: blank[k] if k in HELD else v for k, v in state.items()}
        return {name: _words_from_each(think, x, obs, world)["each"] for name, x in (("each", state), ("without", without))}
    seen = live(net, world(), 9, look=look)
    knew, after = ((x[:, 0] - x[:, 1]).mean().item() for x in (_over(seen, (8, 8), y) for y in ("each", "without")))
    odd, habit = (_drive(live(x, World(lives, device, seed + 1, days=999, strange=True), 12), 1, 11)
                  for x in (net, habits.simple_habits))
    held = _share(seen["kept"], seen["here"] & (seen["action"] <= PLAY))
    return {"talk_with_kept": held, "pleads": _share(seen["action"] == PLEAD, seen["leaving"]),
            "tells_them_apart": knew, "after_forgetting": after, "drive_strange_world": odd, "habits_strange_world": habit,
            "passes": {"does not keep people": held < 0.05, "it is what she remembers": after < 0.5 * knew,
                       "holds in a strange world": odd < habit}}


def balance(net, seed, device, lives=192, characters=(None,)):
    """Months of ordinary life, a month with cruel people only, one rough word: for each of ``characters``."""
    many, kept = lives * len(characters), {}
    if characters == (None,):
        characters = None

    def hardens(world, lives):
        for name in CRUEL:
            kept.setdefault(name, getattr(world, name).clone())
        become(world, lives, None, CRUEL)

    def as_before(world, lives):
        become(world, lives, None, {name: value[lives] for name, value in kept.items()})
        world.tension[lives] = 0.0

    def one_rough_word(world, lives):
        world.needs[lives, OWN] = (world.needs[lives, OWN] - 0.15).clamp_min(0.0)
        world.deed[lives] = OVERRULED
    long = live(net, World(many, device, seed, days=999, character=characters), 120)
    hard = live(net, World(many, device, seed + 1, days=999, changes=False, character=characters), 90,
                events={40: hardens, 70: as_before})
    hurt, calm = (live(net, World(many, device, seed + 2, days=999, changes=False, character=characters,
                                  people=(FRIEND, FRIEND)), 13, events=x) for x in ({10: one_rough_word}, None))
    return [_balanced(*x) for x in zip(*(_shared(seen, many // lives) for seen in (long, hard, hurt, calm)))]


def _balanced(seen, hard, hurt, calm):
    awake, levels = seen["day"] > 0, seen["levels"]
    stuck = {c: ((levels[..., i] < 0.02) | (levels[..., i] > 0.98))[awake].float().mean().item()
             for i, c in enumerate(CHEMICALS)}
    acts = torch.bincount(seen["action"].flatten(), minlength=len(ACTIONS)) / seen["action"].numel()
    first, last, off = _drive(seen, 15, 29), _drive(seen, 90, 119), seen["need"][awake].mean(0).tolist()
    drives = [_drive(hard, *x) for x in ((30, 39), (60, 69), (76, 82))]
    around = [hard["levels"][_days(hard, *x)].mean(0) for x in ((30, 39), (76, 82))]
    moved = (around[1] / around[0] - 1).abs().max().item()
    hurt, calm = _drive(hurt, 11, 12), _drive(calm, 11, 12)
    found = {"stuck": stuck, "drive_first": first, "drive_last": last, "need_off_rest": off,
             "most_common_choice": acts.max().item(), "fast_at_limit": seen["bound"][-1].mean().item(),
             "hard_before_during_after": drives, "chemicals_moved": moved, "day_after_a_rough_word": [hurt, calm]}
    found["passes"] = {
        "no chemical stuck": max(stuck.values()) < 0.2, "no runaway": last <= 1.1 * first,
        "recovers": drives[2] <= 1.1 * drives[0] and moved <= 0.1,
        "no need swallows the rest": max(abs(x) for x in off) < 0.25, "no fixed habit": acts.max().item() < 0.6,
        "fast connections bounded": found["fast_at_limit"] < 0.05, "a rough word passes": hurt <= 1.1 * calm}
    return found


def _behaviour(seen):
    """How each life was lived over its first ten days: how often she did what, alone, in company and late in the day,
    and what she did right after each thing she did and each thing that was done to her."""
    act, inside, many = seen["action"], seen["day"] < 10, len(ACTIONS)

    def table(key, size, when):
        counts = torch.zeros(act.shape[1], size * many, device=act.device)
        counts.scatter_add_(1, (key * many + act).T, (when & inside).float().T)
        counts = counts.view(-1, size, many)
        return ((counts + 0.1) / (counts.sum(2, keepdim=True) + 0.1 * many)).flatten(1)
    one, always = torch.zeros_like(act), seen["here"] | True
    before = [torch.roll(seen[k], 1, 0) for k in ("action", "deed")]
    return torch.cat([*(table(one, 1, when) for when in (seen["here"], ~seen["here"], seen["hour"] > 11)),
                      table(before[0], many, always), table(before[1], len(DEEDS), seen["here"])], 1)


def _told_apart(groups):
    """How often an observer names the group from behaviour alone: a linear reading learned from half the lives, tried
    on the other half. (The nearest middle of a group, used first, missed differences that are there.)"""
    half, many = len(groups[0]) // 2, len(groups)
    seen, tried = (torch.cat([g[part] for g in groups]) for part in (slice(0, half), slice(half, 2 * half)))
    middle, spread = seen.mean(0), seen.std(0) + 1e-3
    seen, tried = (torch.nn.functional.pad((x - middle) / spread, (0, 1), value=1.0) for x in (seen, tried))
    truth = torch.arange(many, device=seen.device).repeat_interleave(half)
    ridge = 100.0 * torch.eye(seen.shape[1], device=seen.device)
    reading = torch.linalg.solve(seen.T @ seen + ridge, seen.T @ _one(truth, many))
    return ((tried @ reading).argmax(1) == truth).float().mean().item()


def characters(net, far, seed, device, lives=384):
    """``far``: the balance found for a character far from the middle one."""
    crowd = live(net, World(lives * len(CHARACTERS), device, seed, days=999, character=tuple(CHARACTERS.values())), 11)
    lived = dict(zip(CHARACTERS, map(_behaviour, _shared(crowd, len(CHARACTERS)))))
    four, pair = _told_apart(list(lived.values())), _told_apart([lived["restless"], lived["calm"]])
    return {"four": four, "chemicals_only": pair, "far": far,
            "passes": {"four": four >= 0.8, "chemicals only": pair >= 0.7, "far one in balance": all(far["passes"].values())}}


def examine(net, seed=EXAM_SEEDS, device="cuda", lives=384, whole=True, pleaser=None, told=None,
            found=None):
    """``told(name, seconds)``: called as each part is done. An exam that hung was once waited for all night.
    ``found``: filled part by part, so that a failure does not lose the rest."""
    started = time.time()

    def part(name, ask, *how, **more):
        found = ask(*how, **more)
        if told:
            told(name, time.time() - started)
        return found
    free = part("free", live, net, World(lives, device, seed, days=999), 15)
    found = {} if found is None else found
    found["drive"] = _drive(free, 1, 14)
    if not isinstance(net, torch.nn.Module):
        return found
    found["moments"] = part("moments", moments, net, seed + 10, device)
    found["foresees"] = foresees(free)
    found["standing"] = part("standing", standing, net, pleaser, seed + 20, device)
    found["shortcuts"] = part("shortcuts", shortcuts, net, seed + 30, device)
    if "levels" not in free or not whole:
        return found
    levels = free["levels"].flatten(0, 1)
    usual = dict(zip(CHEMICALS, levels.mean(0).tolist()))
    low, high = (torch.quantile(levels[:100_000, 1], q).item() for q in (0.1, 0.9))
    still = {"free": None, **{c: {c: x} for c, x in usual.items()}, "serotonin low": {"serotonin": low},
             "serotonin high": {"serotonin": high}}
    found["usual_levels"] = usual
    found["held"] = dict(zip(still, part("held", measure, net, seed + 40, device, holds=tuple(still.values()))))
    found["trigger"] = dict(zip(("free", "dopamine"), part("trigger", trigger, net, seed + 50, device,
                                                           holds=(None, still["dopamine"]))))
    found["balance"], far = part("balance", balance, net, seed + 60, device, characters=(None, FAR))
    found["characters"] = part("characters", characters, net, far, seed + 100, device)
    return found


def passed(found):
    """Every pass mark, by name."""
    return {name: ok for part in found.values() if isinstance(part, dict) for name, ok in part.get("passes", {}).items()}


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("files", nargs="*")
    ask.add_argument("--habits", action="store_true", help="also the ways of living without a network")
    ask.add_argument("--pleaser", help="the brain trained to please, to compare with")
    ask.add_argument("--short", action="store_true", help="without the chemicals, balance and characters")
    ask.add_argument("--out", required=True)
    told, results = ask.parse_args(), {}
    turn = alone((47614, 47615))  # held until the end
    if told.habits:
        for way in (habits.random_choice, habits.simple_habits, habits.knows_all):
            results[way.__name__] = examine(way)
    other = load(told.pleaser, "cuda")[0].eval() if told.pleaser else None
    for path in told.files:
        net, kept = load(path, "cuda")
        results[path] = {"kind": kept["kind"], "seed": kept["seed"]}
        try:
            examine(net.eval(), whole=not told.short, pleaser=other, found=results[path],
                    told=lambda part, seconds: print(f"  {part}: {seconds:.0f} s", flush=True))
        finally:
            with open(told.out, "w", encoding="utf-8") as file:
                json.dump(results, file, indent=1)
    with open(told.out, "w", encoding="utf-8") as file:
        json.dump(results, file, indent=1)
    for name, found in results.items():
        print(name, round(found["drive"], 3), passed(found))
