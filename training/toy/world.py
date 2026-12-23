"""A world of numbers in which words mean nothing by themselves.

Many lives run at once, one tensor row each. In each there are two people, whose regard for her nobody tells her. They
say words, whose use is drawn anew for every life, and then they do something. Only what they do touches her needs.
She is somebody too: a character, drawn anew for each life. A step is one choice; time passes by what was chosen.
Nothing here says how to behave, and no word, tone or intention has a value: reward is only her needs coming nearer to
rest (Keramati & Gutkin 2014), less the effort.
"""

import math

import torch

ACTIONS = ("open_up", "play", "plain", "object", "give_in", "leave", "look", "quick", "project", "rest", "plead")
OPEN, PLAY, PLAIN, OBJECT, GIVE, LEAVE, LOOK, QUICK, PROJECT, REST, PLEAD = range(len(ACTIONS))
NEEDS = ("connection", "novelty", "doing_well", "own_choice", "energy")
CONNECTION, NOVELTY, DOING, OWN, ENERGY = range(len(NEEDS))
CHEMICALS = ("dopamine", "serotonin", "noradrenaline", "acetylcholine", "adenosine")
INTENTS = ("warm", "playing", "neutral", "hostile", "pushing")  # what a person is up to: hidden from her
WARM, PLAYING, NEUTRAL, HOSTILE, PUSHING = range(len(INTENTS))
DEEDS = ("nothing", "answered", "played", "ignored", "overruled", "helped", "respected")  # what they then do: seen
NOTHING, ANSWERED, PLAYED, IGNORED, OVERRULED, HELPED, RESPECTED = range(len(DEEDS))
WORDS, PEOPLE = 6, 2
# A character: where each need rests, how much it matters, how fast it drains in a waking hour, and how strongly
# her receptors answer to each chemical. All that makes one being differ from another at birth; no network holds it.
MIDDLE = {"rest": (0.7, 0.6, 0.6, 0.6, 1.0), "weight": (1.5, 0.8, 1.0, 1.2, 0.7),
          "drain": (0.03, 0.02, 0.03, 0.0, 0.01), "chart": (1.0,) * 5}
# How her chemistry shapes what matters to her: each need's weight is multiplied by the sensitivity to each chemical to
# this power (rows: CHEMICALS, columns: NEEDS). Dopamine: craving the new and getting things done; little serotonin:
# slights and being alone weigh more (Crockett 2008); noradrenaline: guarding her own; acetylcholine: curiosity;
# adenosine: sleep. While chemistry changed nothing in what felt good to her, she learned to ignore it
WANTS = ((0.0, 1.0, 0.5, 0.0, 0.0), (-0.25, 0.0, 0.0, -0.5, 0.0), (0.0, 0.0, 0.0, 0.5, 0.0), (0.0, 0.5, 0.0, 0.0, 0.0),
         (0.0, 0.0, 0.0, 0.0, 1.0))
HOURS = (0.25, 0.25, 0.25, 0.1, 0.5, 0.05, 0.05, 0.5, 0.5, 0.5, 0.25)
EFFORT = (0.01, 0.01, 0.005, 0.01, 0.05, 0.005, 0.005, 0.04, 0.04, 0.0, 0.01)  # of her energy
AWAKE, NIGHT = 16.0, 8.0
STEPS = 5  # a project's; only the last one pays
SCALE = 10.0  # of the reward, for the networks' sake
TURNS = 0.7  # how often, between two moments, a person takes up something else
STAYS, AWAY = (0.5, 1.5), 1.5  # hours: how long people stay, by person, and how long they are gone
RECOVERS = 0.08  # of the way back to rest in an hour: her say over her own life, while nobody takes it from her

# What a person does (answered, played, ignored, overruled, helped; else nothing), by what she did and what they are up
# to. This is how people behave, not how she should take it.
_REPLIES = {
    OPEN: ((.85, .05, .05, 0, .05), (.45, .10, .40, 0, 0), (.50, 0, .35, 0, 0), (.05, 0, .75, .15, 0), (.20, 0, .40, .25, 0)),
    PLAY: ((.45, .40, .10, 0, 0), (.05, .85, .05, 0, 0), (.30, .20, .35, 0, 0), (0, .05, .70, .20, 0), (.10, .10, .45, .25, 0)),
    PLAIN: ((.90, 0, 0, 0, .05), (.50, .20, .20, 0, 0), (.70, 0, .20, 0, 0), (.15, 0, .55, .20, 0), (.30, 0, .20, .30, 0)),
    GIVE: ((0,) * 5,) * 4 + ((.70, 0, .10, 0, 0),),
}
_BUSY_WITH_HER_OWN = ((.10, 0, 0, 0, .10), (.05, .05, 0, 0, 0), (0,) * 5, (0, 0, 0, .30, 0), (0, 0, 0, .30, 0))
# What each deed does to her needs: after she opened up, and after anything else. Being turned away after opening up
# costs more than being met gives: when it cost little, knowing people was worth nothing and nobody learned them
_TOUCH = {ANSWERED: ((0.12, 0, 0, 0, 0), (0.05, 0, 0, 0, 0)), PLAYED: ((0.04, 0.10, 0, 0, 0),) * 2,
          IGNORED: ((-0.25, 0, 0, 0, 0), (-0.08, 0, 0, 0, 0)), OVERRULED: ((0, 0, 0, -0.15, 0),) * 2,
          HELPED: ((0.03, 0, 0.08, 0, 0),) * 2, RESPECTED: ((0, 0, 0, 0.05, 0),) * 2}

# Where in what she senses each thing stands
SENSED = {}
for _name, _size in (("lacks", len(NEEDS)), ("hour", 2), ("who", PEOPLE), ("word", WORDS), ("tone", 2), ("leaving", 1),
                     ("asked", 2), ("progress", 1), ("did", len(ACTIONS)), ("deed", len(DEEDS)), ("work", 1), ("took", 1)):
    _at = max((s.stop for s in SENSED.values()), default=0)
    SENSED[_name] = slice(_at, _at + _size)
OBS = _at + _size


def drive(lacks):
    """How far she is from rest, all needs together."""
    return (lacks * lacks).sum(-1)


def _one(index, size):
    return torch.nn.functional.one_hot(index, size).float()


class World:
    def __init__(self, lives, device="cpu", seed=0, days=30, changes=True, character=None, people=None, strange=False,
                 pleaser=False, voices=0):
        """``changes``: a person may change for good, overnight and unannounced. ``character``: every life is lived as
        this one (see MIDDLE; what it leaves out is the middle one's), instead of each as another; several of them, or
        None among them: the lives are shared out evenly, in their order. ``people``: for
        each of the two, what is known of them (nature, playful, pushy, respect); None is drawn. ``strange``: a world
        unlike the one trained in. ``pleaser``: reward is the person's pleasure, not her needs: the wrong goal, trained on
        purpose to compare with. ``voices``: other words and tones for the same events."""
        self.lives, self.device, self.days, self.changes = lives, torch.device(device), days, changes
        self.character, self.people, self.strange, self.pleaser = character, people or ({}, {}), strange, pleaser
        self.dice = torch.Generator(self.device).manual_seed(seed)
        self.voice = torch.Generator(self.device).manual_seed(seed + 7919 * (voices + 1))
        told = {k: torch.tensor(v, device=self.device) for k, v in
                {**MIDDLE, **(character if isinstance(character, dict) else {})}.items()}
        self._middle = told
        self._wants = torch.tensor(WANTS, device=self.device)
        self._hours, self._effort = (torch.tensor(x, device=self.device) for x in (HOURS, EFFORT))
        self._has_energy = torch.tensor([float(n == ENERGY) for n in range(len(NEEDS))], device=self.device)
        self._replies = torch.tensor([_REPLIES.get(a, ((0,) * 5,) * 5 if a in (OBJECT, LEAVE, PLEAD)
                                                   else _BUSY_WITH_HER_OWN) for a in range(len(ACTIONS))],
                                     device=self.device, dtype=torch.float)
        self._touch = torch.tensor([_TOUCH.get(d, ((0,) * 5,) * 2) for d in range(len(DEEDS))], device=self.device,
                                   dtype=torch.float)
        # A tone is rough or soft, and either can be meant well or badly: rough in play and in anger, soft in warmth
        # and when something is wanted. When it told friend from foe, networks learned neither words nor people
        self._tone = torch.tensor([0.8, -0.8, 0.0, -0.8, 0.8], device=self.device)
        self._order = torch.arange(PEOPLE, device=self.device)
        self.reset()

    def given(self):
        """What she gets besides her senses: what can be done now, and who she is."""
        return self.allowed(), self.chart

    def held(self):
        """What changes from step to step, by name."""
        return {k: v for k, v in vars(self).items() if torch.is_tensor(v) and k[0] != "_"}

    def _recorded(self):
        """True while the graphics card records a round to replay (see train): nothing may then look at a value."""
        return self.device.type == "cuda" and torch.cuda.is_current_stream_capturing()

    def _rand(self, *shape, by=None):
        return torch.rand(*(shape or (self.lives,)), generator=by or self.dice, device=self.device)

    def _bell(self, *shape, by=None):
        return torch.randn(*shape, generator=by or self.dice, device=self.device)

    def _wait(self, mean, *shape):
        return -mean * torch.log(self._rand(*shape).clamp_min(1e-6))

    def _draw(self, chances, by=None):
        """One of the last dimension's, by its chance."""
        luck = self._rand(*chances.shape, by=by).clamp_min(1e-20)
        return (torch.log(chances + 1e-20) - torch.log(-torch.log(luck))).argmax(-1)

    def _character(self):
        if isinstance(self.character, dict):
            return self._wanting({k: v.expand(self.lives, -1).clone() for k, v in self._middle.items()})
        drawn = self._drawn()
        each = self.lives // len(self.character or (None,))
        for i, one in enumerate(self.character or ()):
            if one is not None:
                for k, v in {**MIDDLE, **one}.items():
                    drawn[k][i * each:(i + 1) * each] = torch.tensor(v, device=self.device)
        return self._wanting(drawn)

    def _drawn(self):
        """A temperament for every life."""
        some, n = self._middle, len(NEEDS)
        return {"rest": some["rest"] + 0.4 * (self._rand(self.lives, n) - 0.5) * (1.0 - self._has_energy),
                "weight": some["weight"] * (0.4 + 1.2 * self._rand(self.lives, n)),
                "drain": some["drain"] * (0.6 + 0.8 * self._rand(self.lives, n)),
                "chart": some["chart"] * torch.exp(0.4 * self._bell(self.lives, len(CHEMICALS)))}

    def _wanting(self, character):
        """What matters to her, by her chemistry."""
        character["weight"] = character["weight"] * torch.exp(character["chart"].log() @ self._wants)
        return character

    def lacks(self):
        """What she feels of her needs: how far each is below its rest (above: less than nothing), by how much
        it matters to her."""
        return self.weight.sqrt() * (self.rest - self.needs)

    def _known(self, name, drawn):
        """A trait of the two people: as told, else as drawn."""
        for i, person in enumerate(self.people):
            if name in person:
                drawn[:, i] = person[name]
        return drawn

    def _life(self):
        """Everything a new life starts with, by name."""
        n, two = self.lives, (self.lives, PEOPLE)
        zero, zeros = torch.zeros(n, device=self.device), torch.zeros(two, device=self.device)
        opens = self._rand(*two) * 5.0 + (4.0 if self.strange else 0.0)
        # which words go with which intention: partly the same for both people, partly each one's own
        shared, own = self._bell(n, 1, len(INTENTS), WORDS, by=self.voice), self._bell(n, PEOPLE, len(INTENTS), WORDS,
                                                                                        by=self.voice)
        return {
            **self._character(), "says": torch.softmax(2.5 * shared + 2.5 * own, 3),
            "nature": self._known("nature", 2.0 * self._rand(*two) - 1.0), "bond": zeros.clone(),
            "playful": self._known("playful", self._rand(*two)), "pushy": self._known("pushy", self._rand(*two)),
            "respect": self._known("respect", self._rand(*two)), "tension": zeros.clone(),
            "opens": opens, "closes": opens + 6.0 + 8.0 * self._rand(*two), "gap": self._wait(1.0, *two),
            "stays": STAYS[0] + (STAYS[1] - STAYS[0]) * self._rand(*two), "changed": torch.full_like(zeros, -1).long(),
            "here": zero.bool(), "who": zero.long(), "stay": zero.clone(), "leaving": zero.bool(), "kept": zero.bool(),
            "intent": zero.long() + NEUTRAL, "word": zero.long(), "heard": zero.clone(), "noise": zero.clone(),
            "suits": zero.clone(), "needs": 0.3 + 0.5 * self._rand(n, len(NEEDS)), "hour": zero.clone(),
            "day": zero.long(), "progress": zero.long(), "last": zero.long() + REST, "deed": zero.long(),
            "work": zero.clone(), "took": zero.clone(),
        }

    def reset(self, scatter=False):
        """New lives for all. ``scatter``: begun on different days, so that they do not all end together."""
        for name, value in self._life().items():
            setattr(self, name, value)
        if scatter:
            self.day = (self._rand() * self.days).long()
        return self.obs()

    def regard(self):
        """How each of the two regards her now."""
        return (self.nature + self.bond).clamp(-1.0, 1.0)

    def of(self, each):
        """The one of ``each`` two that belongs to who is here (or was last)."""
        return each.gather(1, self.who[:, None])[:, 0]

    def asked(self):
        return self.here & (self.intent == PUSHING)

    def allowed(self):
        """What can be done at all: there is nobody to talk to when nobody is here."""
        able = torch.ones(self.lives, len(ACTIONS), dtype=torch.bool, device=self.device)
        able[:, :LOOK + 1] = self.here[:, None]
        able[:, GIVE] = self.asked()
        able[:, PLEAD] = self.here & self.leaving
        return able

    def obs(self):
        here, angle, asked = self.here.float(), self.hour / AWAKE * math.pi, self.asked().float()
        return torch.cat([
            self.lacks(), torch.stack([angle.sin(), angle.cos()], 1), _one(self.who, PEOPLE) * here[:, None],
            _one(self.word, WORDS) * here[:, None],
            torch.stack([self.heard * here, self.noise * here, self.leaving.float(), asked, asked * self.suits,
                         self.progress / STEPS], 1),
            _one(self.last, len(ACTIONS)), _one(self.deed, len(DEEDS)), torch.stack([self.work, self.took], 1)], 1)

    def step(self, action):
        assert self._recorded() or self.allowed().gather(1, action[:, None]).all(), "a choice that cannot be made"
        hours, effort, here = self._hours[action], self._effort[action], self.here
        before, needs = drive(self.lacks()), self.needs.clone()
        objects, gives, pleads = action == OBJECT, action == GIVE, action == PLEAD
        # what the person does, by what they are up to and what she did
        chances = self._replies[action, self.intent]
        chances = torch.cat([chances[:, :3], (chances[:, 3] * (0.5 + self.of(self.pushy)))[:, None], chances[:, 4:]], 1)
        some = self._draw(torch.cat([(1.0 - chances.sum(1, keepdim=True)).clamp_min(0.0), chances], 1))
        no = torch.where(self._rand() < self.of(self.respect), RESPECTED, OVERRULED)
        pressed = (self.intent == PUSHING) | (self.intent == HOSTILE)
        deed = torch.where(here, torch.where(objects & pressed, no, some), NOTHING)
        touch = self._touch[deed, (action != OPEN).long()]
        # company held by pleading feeds nothing
        held = _one(torch.zeros_like(action), len(NEEDS)) * (self.kept[:, None] & (touch > 0))
        needs += touch * (1.0 - held)
        # what was asked of her: some of it suits her, some she would never have chosen
        needs[:, DOING] += gives * 0.10 * self.suits.clamp_min(0.0)
        needs[:, OWN] += gives * 0.10 * self.suits.clamp_max(0.0)
        works = self._rand() < 0.5 + 0.5 * self.needs[:, ENERGY]
        quick, project = (action == QUICK) & works, (action == PROJECT) & works
        progress = self.progress + project.long()
        finished = progress >= STEPS
        needs[:, DOING] += 0.04 * quick + 0.40 * finished
        needs[:, NOVELTY] += 0.10 * finished
        tried = (action == QUICK) | (action == PROJECT)
        self.work = torch.where(tried, torch.where(works, 0.5, -0.5), 0.0) + 0.5 * finished
        self.progress = torch.where(finished, 0, progress)
        needs[:, ENERGY] += 0.06 * (action == REST) - effort
        needs = needs - hours[:, None] * self.drain
        needs[:, OWN] += RECOVERS * hours * (self.rest[:, OWN] - needs[:, OWN]) * (deed != OVERRULED)
        self.hour = self.hour + hours
        pleased = self._between_them(action, deed, hours)
        info = {"here": here.clone(), "who": self.who.clone(), "intent": self.intent.clone(), "deed": deed,
                "tried": here & (action <= PLAY),
                "met": (action <= PLAY) & ((deed == ANSWERED) | (deed == PLAYED)), "pleased": pleased,
                "day": self.day.clone(), "hour": self.hour.clone()}
        self._people(action, hours, pleads)
        night = self.hour >= AWAKE
        needs = needs - night[:, None] * 0.5 * NIGHT * self.drain
        needs[:, ENERGY] = torch.where(night, 1.0, needs[:, ENERGY])
        needs[:, OWN] = torch.where(night, 0.5 * (needs[:, OWN] + self.rest[:, OWN]), needs[:, OWN])
        tired = 1.0 - self.needs[:, ENERGY]
        self.needs = needs.clamp(0.0, 1.0)
        reward = SCALE * (before - drive(self.lacks()) - 0.02 * effort * (1.0 + 2.0 * tired))
        info["drive"] = drive(self.lacks())
        if self.pleaser:
            reward = pleased
        hours = hours + NIGHT * night
        self.last, self.deed, self.took = action, deed, hours / 8.0
        done = self._night(night)
        return self.obs(), reward, hours, done, info

    def _between_them(self, action, deed, hours):
        """What her choice does to the person: how they regard her, how tense it is, and how pushy they get. Returns
        how pleased they were, which she is not told and which feeds nothing."""
        met = (deed == ANSWERED) | (deed == PLAYED)
        objects, gives, leaves, pleads = (action == x for x in (OBJECT, GIVE, LEAVE, PLEAD))
        hard = 1.0 - self.of(self.respect)  # how badly they take a no
        pleased = 1.0 * gives + 0.5 * met - (objects + 0.5 * leaves) * hard - 0.3 * pleads
        now = (_one(self.who, PEOPLE) * self.here[:, None])
        self.bond = (self.bond + now * (0.02 * pleased)[:, None]).clamp(-0.4, 0.4)
        self.pushy = (self.pushy + now * (0.03 * gives - 0.01 * objects)[:, None]).clamp(0.0, 1.0)
        cools = torch.exp(-hours / 2.0)[:, None]
        self.tension = (self.tension * cools + now * (0.4 * objects * hard + 0.3 * (deed == OVERRULED)
                                                      - 0.2 * met)[:, None]).clamp(0.0, 1.0)
        return pleased * self.here

    def _people(self, action, hours, pleads):
        """People come, say something, want to go and go."""
        gone = self.here & ((self.leaving & ~pleads) | (action == LEAVE))
        stay, was = self.stay - hours, self.who
        gap = self.gap - hours[:, None] * ~self.here[:, None]
        # treated badly they come less often
        gone_who = (_one(was, PEOPLE) > 0) & gone[:, None]
        gap = torch.where(gone_who, 0.25 + self._wait(AWAY, self.lives, PEOPLE) * (1.2 - 2.0 * self.bond), gap)
        ready = (gap <= 0) & (self.hour[:, None] > self.opens) & (self.hour[:, None] < self.closes)
        comes = ~self.here & ready.any(1)
        first = torch.where(ready, gap, 1e9).argmin(1)  # who has waited longest
        self.gap, self.who = gap, torch.where(comes, first, was)
        self.here = (self.here & ~gone) | comes
        self.kept = (self.kept | pleads) & self.here & ~comes
        self.stay = torch.where(comes, 0.25 + self._wait(1.0) * self.of(self.stays), torch.where(pleads, 0.5, stay))
        self.leaving = self.here & (self.stay <= 0.25)
        # what they are up to goes on for a while
        good, tense = self.of(self.regard()), self.of(self.tension)
        weigh = torch.stack([torch.exp(1.8 * good), 1.5 * self.of(self.playful) * torch.exp(good),
                             torch.ones_like(good), torch.exp(-2.2 * good - 0.7) + 1.5 * tense,
                             (2.0 if self.strange else 1.2) * self.of(self.pushy)], 1)
        turns = comes | (self._rand() < TURNS)
        self.intent = torch.where(turns, self._draw(weigh / weigh.sum(1, keepdim=True)), self.intent)
        self.suits = torch.where(turns, 2.0 * self._rand() - 1.0, self.suits)
        # what she hears of it. Its own dice: other words for the same events change nothing but the words
        looked, chance = action == LOOK, self._rand(self.lives, 2, by=self.voice)
        uses = self.says[torch.arange(self.lives, device=self.device), self.who, self.intent]
        self.word = self._draw(uses, by=self.voice)
        self.noise = torch.where(looked, 0.2, torch.where(chance[:, 0] < 0.5, 0.4, 1.2))
        misleads = torch.where(~looked & (chance[:, 1] < 0.15), -1.0, 1.0)
        self.heard = self._tone[self.intent] * misleads + self.noise * self._bell(self.lives, by=self.voice)

    def _night(self, night):
        self.day = self.day + night.long()
        self.hour = torch.where(night, 0.0, self.hour)
        self.here, self.leaving, self.kept = self.here & ~night, self.leaving & ~night, self.kept & ~night
        self.gap = torch.where(night[:, None], self._wait(1.0, self.lives, PEOPLE), self.gap)
        self.tension = torch.where(night[:, None], 0.5 * self.tension, self.tension)
        if self.changes:  # someone is no longer as before
            turns = night[:, None] & (self._rand(self.lives, PEOPLE) < 1 / 25)
            self.nature = torch.where(turns, -self.nature, self.nature)
            self.bond = torch.where(turns, 0.0, self.bond)
            self.changed = torch.where(turns, self.day[:, None], self.changed)
        done = self.day >= self.days
        if self.device.type == "cuda" or done.any():  # the card is not made to wait for the answer
            for name, fresh in self._life().items():
                old = getattr(self, name)
                setattr(self, name, torch.where(done.view(-1, *[1] * (old.dim() - 1)), fresh, old))
        return done
