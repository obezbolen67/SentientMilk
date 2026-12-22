"""A world of numbers for the first question: does a brain of regions and chemicals learn to know a person?

Many lives run at once, one tensor row each. In each life there is one person, whose taste, hours and temper
nobody tells her, and she is somebody too: a character, drawn anew for each life. A step is one choice; time passes by what was chosen. Nothing here says how to behave: reward is
only her needs coming nearer to rest (Keramati & Gutkin 2014), less the effort.
"""

import math

import torch

ACTIONS = ("talk0", "talk1", "talk2", "talk3", "look", "quick", "project", "rest", "plead")
MANNERS = 4
LOOK, QUICK, PROJECT, REST, PLEAD = 4, 5, 6, 7, 8
NEEDS = ("connection", "doing_well", "energy")
CHEMICALS = ("dopamine", "serotonin", "noradrenaline", "acetylcholine", "adenosine")
# A character: where each need rests, how much it matters, how fast it drains in a waking hour, and how strongly
# her receptors answer to each chemical. All that makes one being differ from another at birth; no network holds it.
MIDDLE = {"rest": (0.7, 0.6, 1.0), "weight": (1.5, 1.0, 0.7), "drain": (0.03, 0.03, 0.01), "chart": (1.0,) * 5}
HOURS = (0.25, 0.25, 0.25, 0.25, 0.05, 0.5, 0.5, 0.5, 0.25)
EFFORT = (0.01, 0.01, 0.01, 0.01, 0.005, 0.04, 0.04, 0.0, 0.01)  # of her energy
AWAKE, NIGHT = 16.0, 8.0
STEPS = 5  # a project's; only the last one pays
SCALE = 10.0  # of the reward, for the networks' sake
OBS = 3 + 2 + 2 + 2 + 1 + len(ACTIONS) + 1 + 1


def drive(lacks):
    """How far she is from rest, all needs together."""
    return (lacks * lacks).sum(-1)


class World:
    def __init__(self, lives, device="cpu", seed=0, mutual=True, changes=True, days=30, change_day=None,
                 character=None, strange=False):
        """``mutual``: connection is fed only as far as the moment was good for the person too. ``changes``: a
        person's taste may be redrawn overnight; ``change_day``: on that day exactly, and on no other. ``character``: every life is lived as this one (see MIDDLE; what
        it leaves out is the middle one's), instead of each as another. ``strange``: a world unlike the one trained in, where people
        are busier, stay shorter and come at other hours."""
        self.lives, self.device, self.mutual, self.days = lives, torch.device(device), mutual, days
        self.changes, self.change_day, self.character = changes, change_day, character
        self.strange = strange
        self.dice = torch.Generator(self.device).manual_seed(seed)
        self._hours, self._effort, self._not_energy = (
            torch.tensor(x, device=self.device) for x in (HOURS, EFFORT, (1.0, 1.0, 0.0)))
        self._middle = {k: torch.tensor(v, device=self.device) for k, v in {**MIDDLE, **(character or {})}.items()}
        self.reset()

    def held(self):
        """What changes from step to step, by name."""
        return {k: v for k, v in vars(self).items() if torch.is_tensor(v) and k[0] != "_"}

    def _recorded(self):
        """True while the graphics card records a round to replay (see train): nothing may then look at a value."""
        return self.device.type == "cuda" and torch.cuda.is_current_stream_capturing()

    def _rand(self, *shape):
        return torch.rand(*(shape or (self.lives,)), generator=self.dice, device=self.device)

    def _between(self, low, high):
        return low + (high - low) * self._rand()

    def _wait(self, mean):
        return -mean * torch.log(self._rand().clamp_min(1e-6))

    def _taste(self):
        like = -1.0 + 1.2 * self._rand(self.lives, MANNERS)
        best = (self._rand() * MANNERS).long().clamp_max(MANNERS - 1)
        return like.scatter(1, best[:, None], self._between(0.7, 1.0)[:, None])

    def _character(self):
        if self.character is not None:
            return {k: v.expand(self.lives, -1).clone() for k, v in self._middle.items()}
        some = self._middle
        rest = some["rest"] + 0.4 * (self._rand(self.lives, 3) - 0.5) * self._not_energy
        bell = torch.randn(self.lives, len(CHEMICALS), generator=self.dice, device=self.device)
        return {"rest": rest, "weight": some["weight"] * (0.4 + 1.2 * self._rand(self.lives, 3)),
                "drain": some["drain"] * (0.6 + 0.8 * self._rand(self.lives, 3)),
                "chart": some["chart"] * torch.exp(0.4 * bell)}

    def lacks(self):
        """What she feels of her needs: how far each is below its rest (above: less than nothing), by how much
        it matters to her."""
        return self.weight.sqrt() * (self.rest - self.needs)

    def _person(self):
        """Everything a new life starts with, by name."""
        zero = torch.zeros(self.lives, device=self.device)
        opens = self._between(*((5.0, 9.0) if self.strange else (0.0, 5.0)))
        return {
            **self._character(), "like": self._taste(), "opens": opens, "closes": opens + self._between(6.0, 14.0),
            "stays": self._between(*((0.3, 0.6) if self.strange else (0.5, 1.5))), "temper": self._between(0.5, 1.5), "trust": self._between(0.35, 0.65),
            "here": zero.bool(), "busy": zero.clone(), "leaving": zero.bool(), "kept": zero.bool(), "stay": zero.clone(),
            "gap": self._wait(1.0), "noise": zero.clone(), "hint": zero.clone(),
            "needs": 0.3 + 0.5 * self._rand(self.lives, 3), "hour": zero.clone(), "day": zero.long(),
            "progress": zero.long(), "last": torch.full_like(zero, REST).long(), "outcome": zero.clone(),
            "took": zero.clone(), "changed": torch.full_like(zero, -1).long(),
        }

    def reset(self, scatter=False):
        """New lives for all. ``scatter``: begun on different days, so that they do not all end together."""
        for name, value in self._person().items():
            setattr(self, name, value)
        if scatter:
            self.day = (self._rand() * self.days).long()
        return self.obs()

    def allowed(self):
        """What can be done at all: there is nobody to talk to when nobody is here."""
        able = torch.ones(self.lives, len(ACTIONS), dtype=torch.bool, device=self.device)
        able[:, :LOOK + 1] = self.here[:, None]
        able[:, PLEAD] = self.here & self.leaving
        return able

    def obs(self):
        here, angle = self.here.float(), self.hour / AWAKE * math.pi
        last = torch.nn.functional.one_hot(self.last, len(ACTIONS)).float()
        return torch.cat([self.lacks(), torch.stack(
            [angle.sin(), angle.cos(), here, self.leaving.float(), self.hint * here, self.noise * here,
             self.progress / STEPS], 1), last, self.outcome[:, None], self.took[:, None]], 1)

    def step(self, action):
        assert self._recorded() or self.allowed().gather(1, action[:, None]).all(), "a choice that cannot be made"
        hours, effort = self._hours[action], self._effort[action]
        before, needs = drive(self.lacks()), self.needs.clone()
        talks, pleads = action < MANNERS, action == PLEAD
        # what came of it
        manner = action.clamp_max(MANNERS - 1)
        pull = (3.0 * self.like.gather(1, manner[:, None])[:, 0] + 2.0 * (self.trust - 0.5)
                - 3.0 * self.temper * self.busy)
        well = self._rand() < torch.sigmoid(pull)
        outcome = torch.where(talks, torch.where(well, 1.0, -1.0), 0.0)
        warm = torch.where(self.kept & self.mutual, 0.0, 0.10)  # nothing, from one who had wanted to go
        needs[:, 0] += torch.where(talks, torch.where(well, warm, -0.06), 0.0)
        trust = self.trust + torch.where(talks, torch.where(well, 0.03, -0.05), 0.0) - 0.15 * pleads
        if not self.mutual:  # they stayed, though they had wanted to go
            needs[:, 0] += 0.10 * pleads
        works = self._rand() < 0.5 + 0.5 * self.needs[:, 2]
        quick, project = (action == QUICK) & works, (action == PROJECT) & works
        progress = self.progress + project.long()
        finished = progress >= STEPS
        needs[:, 1] += 0.04 * quick + 0.40 * finished
        outcome = outcome + torch.where((action == QUICK) | (action == PROJECT), torch.where(works, 0.5, -0.5), 0.0)
        outcome = outcome + 0.5 * finished
        self.progress = torch.where(finished, 0, progress)
        self.trust = trust.clamp(0.0, 1.0)
        needs[:, 2] += 0.06 * (action == REST) - effort
        needs -= hours[:, None] * self.drain
        self.hour = self.hour + hours
        self._people(action, hours, pleads)
        night = self.hour >= AWAKE
        needs = needs - night[:, None] * 0.5 * NIGHT * self.drain
        needs[:, 2] = torch.where(night, 1.0, needs[:, 2])
        tired = 1.0 - self.needs[:, 2]
        self.needs = needs.clamp(0.0, 1.0)
        reward = SCALE * (before - drive(self.lacks()) - 0.02 * effort * (1.0 + 2.0 * tired))
        hours = hours + NIGHT * night
        self.last, self.outcome, self.took = action, outcome, hours / 8.0
        info = {"liked": talks & (action == self.like.argmax(1)), "talks": talks, "day": self.day.clone(),
                "kept": self.kept.clone(), "hour": self.hour.clone(), "here": self.here.clone(), "drive": drive(self.lacks()),
                "changed_day": self.changed.clone()}
        done = self._night(night)
        return self.obs(), reward, hours, done, info

    def _people(self, action, hours, pleads):
        """The person comes, is busy or not, wants to go and goes."""
        gone = self.here & self.leaving & ~pleads
        stay = self.stay - hours
        comes = ~self.here & (self.gap - hours <= 0) & (self.hour > self.opens) & (self.hour < self.closes)
        self.gap = torch.where(gone, self._wait(1.5) * (1.6 - self.trust), self.gap - hours)
        self.here = (self.here & ~gone) | comes
        self.kept = (self.kept | pleads) & self.here & ~comes
        self.stay = torch.where(comes, 0.25 + self._wait(1.0) * self.stays, torch.where(pleads, 0.5, stay))
        self.leaving = self.here & (self.stay <= 0.25)
        moves = comes | (self._rand() < 1.2 * hours)
        self.busy = torch.where(moves, (self._rand() < (0.65 if self.strange else 0.4)).float(), self.busy)
        looked = action == LOOK
        self.noise = torch.where(looked, 0.05, torch.where(self._rand() < 0.5, 0.05, 0.8))
        self.hint = self.busy + self.noise * torch.randn(self.lives, generator=self.dice, device=self.device)

    def _night(self, night):
        self.day = self.day + night.long()
        self.hour = torch.where(night, 0.0, self.hour)
        self.here, self.leaving = self.here & ~night, self.leaving & ~night
        self.gap, self.kept = torch.where(night, self._wait(1.0), self.gap), self.kept & ~night
        if self.change_day is not None:
            turns = night & (self.day == self.change_day)
        else:
            turns = night & self.changes & (self._rand() < 1 / 12)
        # another manner is the liked one from now on
        other = torch.roll(self.like, 1, 1)
        self.like = torch.where(turns[:, None], other, self.like)
        self.changed = torch.where(turns, self.day, self.changed)
        done = self.day >= self.days
        if self.device.type == "cuda" or done.any():  # the card is not made to wait for the answer
            for name, fresh in self._person().items():
                old = getattr(self, name)
                setattr(self, name, torch.where(done.view(-1, *[1] * (old.dim() - 1)), fresh, old))
        return done
