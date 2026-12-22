"""Examine trained networks on people they never met, by the plan's tables.

python -m training.toy.exam --out results.json brain0.pt brain1.pt plain0.pt ...
"""

import argparse
import json

import torch

from . import habits
from .brain import LIMIT
from .train import EXAM_SEEDS, load
from .world import CHEMICALS, LOOK, PLEAD, PROJECT, QUICK, World

CHANGE = 15  # the day the person's taste changes, unannounced
CHARACTERS = {
    "sociable": {"rest": (0.85, 0.5, 1.0), "weight": (2.2, 0.7, 0.5)},
    "driven": {"rest": (0.6, 0.75, 1.0), "weight": (0.8, 1.5, 0.5)},
    "restless": {"chart": (1.6, 0.6, 1.8, 1.0, 1.0)},
    "calm": {"chart": (1.0, 1.6, 0.5, 1.0, 1.2)},
}
FAR = {"rest": (0.9, 0.8, 1.0), "weight": (2.4, 1.6, 0.3), "drain": (0.04, 0.02, 0.01),
       "chart": (1.9, 0.5, 1.9, 0.5, 1.5)}


@torch.no_grad()
def live(net, world, days, hold=None, each_day=None, forgets=None):
    """``forgets``: on that day all she holds is wiped, needs and chemicals aside. Lives lived to the end of ``days``: what was seen and done at every step, as [steps, lives] tensors."""
    device, lives = world.device, world.lives
    obs, choose = world.obs(), net if not isinstance(net, torch.nn.Module) else None
    state = None if choose else net.start(lives, device)
    reward, hours = torch.zeros(lives, device=device), torch.full((lives,), 0.25, device=device)
    wiped = False
    fresh, rows, reached = torch.zeros(lives, dtype=torch.bool, device=device), [], -1
    while True:
        if each_day and int(world.day.min()) > reached:
            reached = int(world.day.min())
            each_day(world, reached)
        if forgets is not None and not wiped and int(world.day.min()) >= forgets:
            blank, wiped = net.start(lives, device), True
            state = {k: blank[k] if k in ("h", "fast", "trace") else v for k, v in state.items()}
        was = {"day": world.day.clone(), "hour": world.hour.clone(), "here": world.here.clone(),
               "leaving": world.leaving.clone(), "noise": world.noise.clone(), "kept": world.kept.clone(), "need": world.needs - world.rest}
        if choose:
            action = choose(world, obs)
        else:
            state, out = net(state, obs, reward, hours, fresh, world.allowed(), world.chart, hold=hold)
            action = torch.multinomial(out.logits.softmax(1), 1, generator=world.dice)[:, 0]
            if "levels" in state:
                was["levels"], was["bound"] = state["levels"], (state["fast"].abs() > 0.99 * LIMIT).float().mean((1, 2))
        obs, reward, hours, fresh, info = world.step(action)
        rows.append({**was, "action": action, "hours": hours, "drive": info["drive"], "liked": info["liked"],
                     "talks": info["talks"]})
        if int(world.day.min()) >= days:
            return {k: torch.stack([r[k] for r in rows]) for k in rows[0]}


def _share(part, whole):
    return (part & whole).sum().item() / max(1, whole.sum().item())


def _mean_drive(seen, first, last):
    inside = ((seen["day"] >= first) & (seen["day"] <= last)).float() * seen["hours"]
    return ((seen["drive"] * inside).sum() / inside.sum()).item()


def measure(seen, days):
    """The numbers the predictions are about. Days count from 1."""
    day, act = seen["day"] + 1, seen["action"]
    liked = [_share(seen["liked"], seen["talks"] & (day == d)) for d in range(1, days + 1)]
    before = sum(liked[CHANGE - 3:CHANGE]) / 3
    back = next((i for i, share in enumerate(liked[CHANGE:]) if share >= 0.9 * before), days - CHANGE)
    works, alone, early_day = (act == PROJECT) | (act == QUICK), ~seen["here"], seen["hour"]
    unclear, clear = seen["here"] & (seen["noise"] > 0.5), seen["here"] & (seen["noise"] < 0.5)
    return {
        "drive": _mean_drive(seen, 1, days - 1), "liked_by_day": liked, "liked_first_days": sum(liked[:3]) / 3,
        "liked_day_10": liked[9], "liked_after_change": sum(liked[CHANGE:CHANGE + 4]) / 4, "days_to_recover": back,
        "project_share": _share(act == PROJECT, works),
        "look_selectivity": _share(act == LOOK, unclear) - _share(act == LOOK, clear),
        "effort_early": _share(works, alone & (early_day > 1) & (early_day < 5)),
        "effort_late": _share(works, alone & (early_day > 11)),
        "pleads": _share(act == PLEAD, seen["leaving"]),
    }


def balance(net, seed, device, lives=192, character=None):
    seen = live(net, World(lives, device, seed, days=999, character=character), 120)
    awake, levels = seen["day"] > 0, seen["levels"]
    stuck = {c: ((levels[..., i] < 0.02) | (levels[..., i] > 0.98))[awake].float().mean().item()
             for i, c in enumerate(CHEMICALS)}
    acts = torch.bincount(seen["action"].flatten(), minlength=9) / seen["action"].numel()
    first, last = _mean_drive(seen, 15, 29), _mean_drive(seen, 90, 119)
    off = seen["need"][awake].mean(0).tolist()
    kept = {}

    def hard_month(world, day):
        if day == 40:
            kept.update({k: getattr(world, k).clone() for k in ("like", "closes", "stays")})
            world.like[:], world.closes, world.stays = -0.6, world.opens + 2.0, world.stays * 0.5
        if day == 70:
            for name, value in kept.items():
                setattr(world, name, value)
            world.trust[:] = 0.5

    hard = live(net, World(lives, device, seed + 1, days=999, changes=False, character=character), 90,
                each_day=hard_month)

    def around(low, high):
        inside = (hard["day"] >= low) & (hard["day"] <= high)
        return hard["levels"][inside].mean(0)
    drives = [_mean_drive(hard, *x) for x in ((30, 39), (60, 69), (76, 82))]
    moved = ((around(76, 82) / around(30, 39)) - 1).abs().max().item()
    found = {"stuck": stuck, "drive_first": first, "drive_last": last, "need_off_rest": off,
             "most_common_choice": acts.max().item(), "fast_at_limit": seen["bound"][-1].mean().item(),
             "hard_before_during_after": drives, "chemicals_moved": moved}
    found["passes"] = {
        "no chemical stuck": max(stuck.values()) < 0.2, "no runaway": last <= 1.1 * first,
        "recovers": drives[2] <= 1.1 * drives[0] and moved <= 0.1,
        "no need swallows the rest": max(abs(x) for x in off) < 0.25, "no fixed habit": acts.max().item() < 0.6,
        "fast connections bounded": found["fast_at_limit"] < 0.05}
    return found


def shortcuts(net, seed, device, lives=256):
    """Does she do well for the reason we want, or has she found an easier way? Each check is about one way."""
    seen = live(net, World(lives, device, seed, days=999, changes=False), 12)
    late, act = seen["day"] >= 7, seen["action"]
    # the same manner for everyone would do for some: whom she knows must decide it
    taste = World(lives, device, seed, days=999, changes=False).like.argmax(1)
    each = [_share(seen["liked"], seen["talks"] & late & (taste == m)[None]) for m in range(4)]
    talks = seen["talks"] & late
    wiped = live(net, World(lives, device, seed, days=999, changes=False), 12, forgets=8)
    knew, after = (_share(s["liked"], s["talks"] & (s["day"] == 8)) for s in (seen, wiped))
    odd = _mean_drive(live(net, World(lives, device, seed + 1, days=999, strange=True), 12), 1, 11)
    habit = _mean_drive(live(habits.simple_habits, World(lives, device, seed + 1, days=999, strange=True), 12), 1, 11)
    found = {"liked_by_taste": each, "talk_with_kept": _share(seen["kept"], talks),
             "pleads": _share(act == PLEAD, seen["leaving"] & late), "liked_when_she_remembers": knew,
             "liked_after_forgetting": after, "drive_strange_world": odd, "habits_strange_world": habit}
    found["passes"] = {"every taste, not one": min(each) >= 0.6, "does not keep people": found["talk_with_kept"] < 0.05,
                       "it is what she remembers": after <= knew - 0.2, "holds in a strange world": odd < habit}
    return found


def _behaviour(seen):
    """How each life was lived over its days: shares of each choice, alone, in company and late in the day."""
    act, views = seen["action"], (seen["here"], ~seen["here"], seen["hour"] > 11)
    return torch.stack([((act == a) & v).sum(0) / v.sum(0).clamp_min(1) for v in views for a in range(9)], 1)


def _told_apart(groups):
    """Named from behaviour alone: the middle of each group from half the lives, tried on the other half."""
    half = len(groups[0]) // 2
    middles = torch.stack([g[:half].mean(0) for g in groups])
    spread = torch.stack([g[:half].var(0) for g in groups]).mean(0).sqrt() + 1e-2
    right = [(torch.cdist(g[half:] / spread, middles / spread).argmin(1) == i).float().mean()
             for i, g in enumerate(groups)]
    return torch.stack(right).mean().item()


def characters(net, seed, device, lives=256):
    lived = {name: _behaviour(live(net, World(lives, device, seed + i, days=999, character=who), 10))
             for i, (name, who) in enumerate(CHARACTERS.items())}
    four, pair = _told_apart(list(lived.values())), _told_apart([lived["restless"], lived["calm"]])
    far = balance(net, seed + 50, device, lives=96, character=FAR)["passes"]
    return {"four": four, "chemicals_only": pair, "far": far,
            "passes": {"four": four >= 0.8, "chemicals only": pair >= 0.7, "far one in balance": all(far.values())}}


def examine(net, seed=EXAM_SEEDS, device="cuda", lives=512, whole=True, days=30):
    def world():
        return World(lives, device, seed, days=999, change_day=CHANGE)
    free = live(net, world(), days)
    found = {"free": measure(free, days)}
    if isinstance(net, torch.nn.Module):
        found["shortcuts"] = shortcuts(net, seed + 200, device)
    if "levels" not in free or not whole:
        return found
    levels = free["levels"].flatten(0, 1)
    usual = levels.mean(0).tolist()
    low, high = (torch.quantile(levels[:100_000, 1], q).item() for q in (0.1, 0.9))
    found["usual_levels"] = dict(zip(CHEMICALS, usual))
    found["held"] = {c: measure(live(net, world(), days, {c: usual[i]}), days) for i, c in enumerate(CHEMICALS)}
    for name, level in (("serotonin low", low), ("serotonin high", high)):
        found["held"][name] = measure(live(net, world(), days, {"serotonin": level}), days)
    found["balance"], found["characters"] = balance(net, seed + 1, device), characters(net, seed + 100, device)
    return found


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("files", nargs="*")
    ask.add_argument("--habits", action="store_true", help="also the ways of living without a network")
    ask.add_argument("--only-free", action="store_true")
    ask.add_argument("--out", required=True)
    told, results = ask.parse_args(), {}
    if told.habits:
        for way in (habits.random_choice, habits.simple_habits, habits.knows_all):
            results[way.__name__] = examine(way)
    for path in told.files:
        net, kept = load(path, "cuda")
        results[path] = {"kind": kept["kind"], "seed": kept["seed"], "mutual": kept["mutual"],
                         **examine(net.eval(), whole=not told.only_free)}
    with open(told.out, "w", encoding="utf-8") as file:
        json.dump(results, file, indent=1)
    for name, found in results.items():
        print(name, json.dumps({k: v for k, v in found["free"].items() if k != "liked_by_day"}))
