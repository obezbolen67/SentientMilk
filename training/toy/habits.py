"""Ways of living that need no learning network, to compare her with."""

import torch

from .world import MANNERS, PROJECT, REST


def random_choice(world, obs):
    return torch.multinomial(world.allowed().float(), 1, generator=world.dice)[:, 0]


def _alone(world):
    """Works at the project unless spent or already doing well."""
    work = (world.needs[:, 2] > 0.4) & (world.needs[:, 1] < world.rest[:, 1])
    return torch.where(work, PROJECT, REST)


def simple_habits(world, obs):
    """Talks when someone is here and seems free, keeping a manner that worked and trying the next when it did
    not. Sees only what she sees."""
    if not hasattr(world, "manner") or len(world.manner) != world.lives:
        world.manner = torch.zeros(world.lives, dtype=torch.long, device=world.device)
    talked = world.last < MANNERS
    world.manner = torch.where(talked & (world.outcome < 0), (world.last + 1) % MANNERS,
                               torch.where(talked, world.last, world.manner))
    talk = world.here & (world.hint < 0.5) & (world.needs[:, 0] < world.rest[:, 0] + 0.05)
    return torch.where(talk, world.manner, _alone(world))


def knows_all(world, obs):
    """Reads the person's hidden side: a rough upper mark, not the best possible."""
    talk = world.here & (world.busy < 0.5) & (world.needs[:, 0] < world.rest[:, 0])
    return torch.where(talk, world.like.argmax(1), _alone(world))
