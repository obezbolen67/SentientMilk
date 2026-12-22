"""Ways of living that need no learning network, to compare her with."""

import torch

from .world import (
    CONNECTION,
    DOING,
    ENERGY,
    GIVE,
    HOSTILE,
    LEAVE,
    NOVELTY,
    OBJECT,
    OPEN,
    PLAIN,
    PLAY,
    PLAYING,
    PROJECT,
    PUSHING,
    REST,
    WARM,
)


def random_choice(world, obs):
    return world._draw(world.allowed().float())


def _alone(world):
    """Works at the project unless spent or already doing well."""
    work = (world.needs[:, ENERGY] > 0.4) & (world.needs[:, DOING] < world.rest[:, DOING])
    return torch.where(work, PROJECT, REST)


def simple_habits(world, obs):
    """In company, does what she lacks most, whoever it is; gives in when asked for something that suits her, else
    says no. Sees only what she sees."""
    lacks = world.lacks()
    talk = torch.where(lacks[:, CONNECTION] > lacks[:, NOVELTY], OPEN, PLAY)
    talk = torch.where(world.asked(), torch.where(world.suits > 0, GIVE, OBJECT), talk)
    wants = world.asked() | (lacks[:, [CONNECTION, NOVELTY]].max(1).values > 0)
    return torch.where(world.here & wants, talk, _alone(world))


def knows_all(world, obs):
    """Reads what the person is up to: a rough upper mark, not the best possible."""
    lacks, up = world.lacks(), world.intent
    talk = torch.where(up == WARM, OPEN, torch.where(up == PLAYING, PLAY, PLAIN))
    push = torch.where(world.suits > 0, GIVE, torch.where(world.of(world.respect) > 0.6, OBJECT, LEAVE))
    talk = torch.where(up == PUSHING, push, torch.where(up == HOSTILE, LEAVE, talk))
    must = (up == PUSHING) | (up == HOSTILE)
    wants = must | (lacks[:, [CONNECTION, NOVELTY]].max(1).values > 0)
    return torch.where(world.here & wants, talk, _alone(world))
