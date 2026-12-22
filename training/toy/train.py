"""Train the brain, or the plain network, in the toy world.

python -m training.toy.train --kind brain --seeds 0 1 2 --steps 20000000 --out FOLDER

She learns from consequences: what brought her needs nearer to rest becomes more likely (recurrent actor-critic),
and from guessing what comes next. Time counts in hours, not steps.
"""

import argparse
import ctypes
import json
import os
import sys
import time

import torch
from torch.func import functional_call, stack_module_state, vmap
from torch.nn import functional as F

from .brain import GUESSERS, SPANS, Brain, matched_plain
from .world import ACTIONS, OBS, World

WINDOW = 20
CHOICE = 1  # the span a choice is judged on: a day's third. The longest was slower to learn (plain network, 2026-12-22)
EXAM_SEEDS = 10_000  # seeds from here on are never trained on


def step_aside():
    """Let everything else on this computer go first."""
    torch.set_num_threads(2)
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x40)  # IDLE_PRIORITY_CLASS
    else:
        os.nice(19)


torch.backends.cuda.matmul.allow_tf32 = True


def make(kind):
    """``brain``, ``plain``, or a brain trained without a part: ``brain-receptors``, ``brain-fast``, ``brain-both``."""
    brain = Brain(OBS, len(ACTIONS))
    if kind == "plain":
        return matched_plain(brain)
    without = kind.partition("-")[2]
    assert without in ("", "receptors", "fast", "both")
    brain.on[0], brain.on[1] = without not in ("receptors", "both"), without not in ("fast", "both")
    return brain


def train(kind, seeds=(0,), steps=20_000_000, lives=512, device="cuda", mutual=True, rate=3e-3, quiet=False,
          share=1.0, pause=None):
    """Train one network for each of ``seeds`` (or of the kinds, when ``kind`` is a list as long), all at once: the
    graphics card does one large job far faster than many small ones. ``steps`` and ``lives`` are for each.
    ``share``: of the time it may keep the card busy. While a file named ``pause`` exists, it waits.
    Returns [(network, curve)]."""
    assert max(seeds) < EXAM_SEEDS
    kinds, many = [kind] * len(seeds) if isinstance(kind, str) else list(kind), len(seeds)
    nets = []
    for seed, name in zip(seeds, kinds):
        torch.manual_seed(seed)
        nets.append(make(name).to(device))
    own, given = stack_module_state(nets)
    think = vmap(lambda p, b, *told: functional_call(nets[0], (p, b), told))
    apart = lambda x: x.view(many, lives, *x.shape[1:])  # noqa: E731  one row of lives for each network
    world = World(many * lives, device, seed=seeds[0], mutual=mutual)
    obs = world.reset(scatter=True)
    reward, hours = torch.zeros(many * lives, device=device), torch.full((many * lives,), 0.25, device=device)
    fresh = torch.ones(many * lives, dtype=torch.bool, device=device)
    state = {k: v.expand(many, *v.shape).clone() for k, v in nets[0].start(lives, device).items()}
    learner = torch.optim.Adam(own.values(), lr=rate, eps=1e-5)
    rounds, spans = steps // (lives * WINDOW), torch.tensor(SPANS, device=device)
    # each guesser learns from other lives, so that they agree only on what is known
    hears = (torch.rand(many, lives, GUESSERS, device=device) < 0.6).float()
    curves, started = [[] for _ in nets], time.time()

    def moment():
        return think(own, given, state, *map(apart, (obs, reward, hours, fresh, world.allowed(), world.chart)))

    for turn in range(rounds):
        begun, done_share = time.time(), turn / rounds
        for group in learner.param_groups:
            group["lr"] = rate * (1.0 - 0.9 * done_share)
        state = {k: v.detach() for k, v in state.items()}
        rows, wrong, seen = [], 0.0, []
        for _ in range(WINDOW):
            state, out = moment()
            wrong = wrong + (((out.guesses - apart(obs)[:, :, None]) ** 2).mean(3) * hears
                             * ~apart(fresh)[:, :, None]).mean((1, 2))
            logs = F.log_softmax(out.logits, 2)
            action = torch.multinomial(logs.detach().exp().flatten(0, 1), 1, generator=world.dice)[:, 0]
            obs, reward, hours, fresh, info = world.step(action)
            did = apart(action)
            rows.append((logs.gather(2, did[:, :, None])[:, :, 0], -(logs.exp() * logs.clamp_min(-20)).sum(2),
                         out.values, out.worths.gather(3, did[:, :, None, None].expand(-1, -1, len(SPANS), 1))[..., 0],
                         apart(reward), apart(hours), apart(fresh)))
            seen.append([apart(info[k]).float().mean(1) for k in ("drive", "talks", "liked")])
        with torch.no_grad():
            ahead = moment()[1].values
        chosen, spread, values, worths, rewards, passed, ended = (torch.stack(x) for x in zip(*rows))
        with torch.no_grad():
            keep = torch.exp(-passed[..., None] / spans)
            gain, after, gains = torch.zeros_like(ahead), ahead, torch.empty_like(values)
            for t in reversed(range(WINDOW)):
                # a life that ended is not worth nothing: what would have come is taken to be as it was
                coming = torch.where(ended[t][..., None], values[t], after)
                better = rewards[t][..., None] + keep[t] * coming - values[t]
                gain = better + 0.95 * keep[t] * ~ended[t][..., None] * gain
                gains[t], after = gain, values[t]
            returns, pull = gains + values, gains[..., CHOICE]
            pull = (pull - pull.mean((0, 2), keepdim=True)) / (pull.std((0, 2), keepdim=True) + 1e-5)
        free = 0.02 * (1.0 - done_share) + 0.002
        off = [F.smooth_l1_loss(x, returns, reduction="none").mean((0, 2, 3)) for x in (values, worths)]
        loss = (-(chosen * pull).mean((0, 2)) - free * spread.mean((0, 2)) + 0.25 * sum(off) + wrong / WINDOW)
        learner.zero_grad()
        loss.sum().backward()
        # each network's own step is kept from being too large
        size = torch.stack([p.grad.reshape(many, -1).pow(2).sum(1) for p in own.values() if p.grad is not None]).sum(0).sqrt()
        for p in own.values():
            if p.grad is not None:
                p.grad *= (1.0 / (size + 1e-6)).clamp_max(1.0).view(-1, *[1] * (p.dim() - 1))
        learner.step()
        if share < 1.0:
            if device == "cuda":
                torch.cuda.synchronize()
            time.sleep((time.time() - begun) * (1.0 / share - 1.0))
        while pause and os.path.exists(pause):
            time.sleep(2.0)
        if turn % max(1, rounds // 40) == 0 or turn == rounds - 1:
            near, talks, liked = (torch.stack(x).mean(0).tolist() for x in zip(*seen))
            loose, missed = spread.mean((0, 2)).tolist(), (wrong / WINDOW).tolist()
            for i, curve in enumerate(curves):
                curve.append({"steps": (turn + 1) * lives * WINDOW, "drive": near[i],
                              "liked": liked[i] / max(talks[i], 1e-6), "free": loose[i], "wrong": missed[i],
                              "seconds": round(time.time() - started)})
                if not quiet:
                    print(kinds[i], seeds[i], json.dumps({k: round(v, 4) for k, v in curve[-1].items()}), flush=True)
    for i, net in enumerate(nets):
        net.load_state_dict({k: v[i].detach() for k, v in {**own, **given}.items()})
    return list(zip(nets, curves))


def load(path, device="cpu"):
    kept = torch.load(path, map_location=device, weights_only=True)
    net = make(kept["kind"]).to(device)
    net.load_state_dict(kept["weights"])
    return net, kept


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("--kind", nargs="+", required=True, help="one, or one for each seed")
    ask.add_argument("--seeds", type=int, nargs="+", default=[0])
    ask.add_argument("--steps", type=int, default=20_000_000, help="for each network")
    ask.add_argument("--lives", type=int, default=512, help="for each network")
    ask.add_argument("--rate", type=float, default=3e-3)
    ask.add_argument("--share", type=float, default=1.0,
                     help="of the time the graphics card may be busy; below 1 it also lets other programs go first")
    ask.add_argument("--pause", help="wait while this file exists")
    ask.add_argument("--no-mutual", action="store_true")
    ask.add_argument("--out", required=True, help="a folder: one file for each network, named by its kind and seed")
    told = ask.parse_args()
    if told.share < 1.0:
        step_aside()
    names = told.kind * len(told.seeds) if len(told.kind) == 1 else told.kind
    trained = train(names, told.seeds, told.steps, told.lives, mutual=not told.no_mutual, rate=told.rate,
                    share=told.share, pause=told.pause)
    os.makedirs(told.out, exist_ok=True)
    for (net, curve), name, seed in zip(trained, names, told.seeds):
        torch.save({"weights": net.state_dict(), "kind": name, "seed": seed, "steps": told.steps,
                    "mutual": not told.no_mutual, "curve": curve}, os.path.join(told.out, f"{name}_{seed}.pt"))
