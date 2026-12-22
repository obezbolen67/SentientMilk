"""Train her brain, or the plain network, in the life of written people.

python -m training.life.train SHELF.pt --kind brain --steps 40000000 --out FOLDER
"""

import argparse
import os

import torch

from training.toy.train import EXAM_SEEDS, alone, teach

from .brain import UNITS, make
from .world import World


def load(path, device="cpu"):
    kept = torch.load(path, map_location=device, weights_only=True)
    net = make(kept["kind"], kept["dim"], kept["units"]).to(device)
    net.load_state_dict(kept["weights"])
    return net.eval(), kept


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("shelf", help="from training.life.reader --shelf")
    ask.add_argument("--kind", default="brain")
    ask.add_argument("--seeds", type=int, nargs="+", default=[0], help="one network each, one after another")
    ask.add_argument("--steps", type=int, default=20_000_000)
    ask.add_argument("--lives", type=int, default=512)
    ask.add_argument("--units", type=int, default=UNITS, help="in each region")
    ask.add_argument("--rate", type=float, default=2e-3)
    ask.add_argument("--pause", help="wait while this file exists; end if it says stop")
    ask.add_argument("--pleaser", action="store_true", help="reward the person's pleasure instead: to compare with")
    ask.add_argument("--out", required=True)
    told = ask.parse_args()
    assert max(told.seeds) < EXAM_SEEDS
    turn, book = alone(), torch.load(told.shelf, weights_only=True)  # the turn is held until the end
    dim = book["text"].shape[1]
    os.makedirs(told.out, exist_ok=True)
    for seed in told.seeds:
        torch.manual_seed(seed)
        net = make(told.kind, dim, told.units).to("cuda")
        world = World(book, told.lives, "cuda", seed=seed, pleaser=told.pleaser)
        curve, = teach([net], world, told.steps, told.rate, pause=told.pause, names=[(told.kind, seed)])
        torch.save({"weights": net.state_dict(), "kind": told.kind, "dim": dim, "units": told.units, "seed": seed,
                    "steps": told.steps, "pleaser": told.pleaser, "curve": curve},
                   os.path.join(told.out, f"{told.kind}{'_pleaser' * told.pleaser}_{seed}.pt"))
