"""Train the brain, or the plain network, in the toy world.

python -m training.toy.train --kind brain --seed 0 --steps 20000000 --out FILE

She learns from consequences: what brought her needs nearer to rest becomes more likely (recurrent actor-critic),
and from guessing what comes next. Time counts in hours, not steps.
"""

import argparse
import json
import time

import torch
from torch.nn import functional as F

from .brain import GUESSERS, SPANS, Brain, matched_plain
from .world import ACTIONS, OBS, World

WINDOW = 20
CHOICE = 1  # the span a choice is judged on: a day's third. The longest was slower to learn (plain network, 2026-12-22)
EXAM_SEEDS = 10_000  # seeds from here on are never trained on


def make(kind):
    brain = Brain(OBS, len(ACTIONS))
    return brain if kind == "brain" else matched_plain(brain)


def train(kind, seed=0, steps=20_000_000, lives=1024, device="cuda", mutual=True, rate=3e-3, quiet=False):
    assert seed < EXAM_SEEDS
    torch.manual_seed(seed)
    net = make(kind).to(device)
    world = World(lives, device, seed=seed, mutual=mutual)
    obs = world.reset(scatter=True)
    reward, hours = torch.zeros(lives, device=device), torch.full((lives,), 0.25, device=device)
    fresh = torch.ones(lives, dtype=torch.bool, device=device)
    state = net.start(lives, device)
    learner = torch.optim.Adam(net.parameters(), lr=rate, eps=1e-5)
    rounds = steps // (lives * WINDOW)
    spans = torch.tensor(SPANS, device=device)
    # each guesser learns from other lives, so that they agree only on what is known
    hears = (torch.rand(lives, GUESSERS, device=device) < 0.6).float()
    curve, started = [], time.time()
    for turn in range(rounds):
        done_share = turn / rounds
        for group in learner.param_groups:
            group["lr"] = rate * (1.0 - 0.9 * done_share)
        state = {k: v.detach() for k, v in state.items()}
        rows, wrong, seen = [], 0.0, []
        for _ in range(WINDOW):
            state, out = net(state, obs, reward, hours, fresh, world.allowed(), world.chart)
            wrong = wrong + (((out.guesses - obs[:, None]) ** 2).mean(2) * hears * ~fresh[:, None]).mean()
            logs = F.log_softmax(out.logits, 1)
            action = torch.multinomial(logs.detach().exp(), 1, generator=world.dice)[:, 0]
            obs, reward, hours, fresh, info = world.step(action)
            rows.append((logs.gather(1, action[:, None])[:, 0], -(logs.exp() * logs.clamp_min(-20)).sum(1), out.values,
                         out.worths.gather(2, action.view(-1, 1, 1).expand(-1, len(SPANS), 1))[:, :, 0],
                         reward, hours, fresh))
            seen.append((info["drive"].mean(), info["talks"].sum(), info["liked"].sum()))
        with torch.no_grad():
            ahead = net(state, obs, reward, hours, fresh, world.allowed(), world.chart)[1].values
        chosen, spread, values, worths, rewards, passed, ended = (torch.stack(x) for x in zip(*rows))
        with torch.no_grad():
            keep = torch.exp(-passed[:, :, None] / spans)
            gain, after = torch.zeros_like(ahead), ahead
            gains = torch.empty_like(values)
            for t in reversed(range(WINDOW)):
                # a life that ended is not worth nothing: what would have come is taken to be as it was
                coming = torch.where(ended[t][:, None], values[t], after)
                better = rewards[t][:, None] + keep[t] * coming - values[t]
                gain = better + 0.95 * keep[t] * ~ended[t][:, None] * gain
                gains[t], after = gain, values[t]
            returns = gains + values
            pull = gains[:, :, CHOICE]
            pull = (pull - pull.mean()) / (pull.std() + 1e-5)
        free = 0.02 * (1.0 - done_share) + 0.002
        loss = (-(chosen * pull).mean() - free * spread.mean() + 0.25 * F.smooth_l1_loss(values, returns)
                + 0.25 * F.smooth_l1_loss(worths, returns) + wrong / WINDOW)
        learner.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        learner.step()
        if turn % max(1, rounds // 40) == 0 or turn == rounds - 1:
            near, talks, liked = (torch.stack(x).float().mean().item() for x in zip(*seen))
            curve.append({"steps": (turn + 1) * lives * WINDOW, "drive": near, "liked": liked / max(talks, 1e-6),
                          "free": spread.mean().item(), "wrong": wrong.item() / WINDOW,
                          "seconds": round(time.time() - started)})
            if not quiet:
                print(json.dumps({k: round(v, 4) for k, v in curve[-1].items()}), flush=True)
    return net, curve


def load(path, device="cpu"):
    kept = torch.load(path, map_location=device, weights_only=True)
    net = make(kept["kind"]).to(device)
    net.load_state_dict(kept["weights"])
    return net, kept


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("--kind", choices=("brain", "plain"), required=True)
    ask.add_argument("--seed", type=int, default=0)
    ask.add_argument("--steps", type=int, default=20_000_000)
    ask.add_argument("--lives", type=int, default=1024)
    ask.add_argument("--rate", type=float, default=3e-3)
    ask.add_argument("--no-mutual", action="store_true")
    ask.add_argument("--out", required=True)
    told = ask.parse_args()
    net, curve = train(told.kind, told.seed, told.steps, told.lives, mutual=not told.no_mutual, rate=told.rate)
    torch.save({"weights": net.state_dict(), "kind": told.kind, "seed": told.seed, "steps": told.steps,
                "mutual": not told.no_mutual, "curve": curve}, told.out)
