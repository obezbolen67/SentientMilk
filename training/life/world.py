"""Many lives at once among people whose words were written beforehand.

Something arrives; behind the same words lies one of three lights, and she is not told which. She picks from the ideas
written for that moment, or says nothing, leaves, thinks longer; alone, she works on her own project or rests. What
then happens is what was written for that light and that idea. In a talk the next message comes with the reaction, and what
lies behind the words mostly stays. Alone she may also write to someone, who comes or does not, or do what she promised someone:
nobody reminds her, and what follows when they bring it up again is what was written for her having done it, or not. Her needs move by what
people did and by nothing else: no sentence is judged, and whether anyone was pleased is not in her reward. How much it
moves them depends on how close that person has become to her; how they were treated stays with them.
"""

import math

import torch

from training.toy import world as toy

from .library import BROKEN, FACTS, IDEAS, KEPT, KINDS, LIGHTS, LONG, NUMBERS, UNSAID, WAYS

NEEDS, CHEMICALS, drive = toy.NEEDS, toy.CHEMICALS, toy.drive
# What she can do without an idea; "nothing" is to say nothing, "write" to write first, to any one of the people she knows; "keep" to do
# what she promised one of them. It can always be chosen, whether she promised anything or not: that is hers to know
OWN_WAYS = ("nothing", "go", "project", "rest", "think", "write", "keep")
SILENT, GO, PROJECT, REST, THINK, WRITE = range(IDEAS, IDEAS + 6)
WAIT, WORK = WAYS.index("wait"), WAYS.index("work")
ANSWERED, INSULTED, IGNORED = (FACTS.index(f) for f in ("answered", "insulted", "ignored"))
THREADS = (0,) * 7 + (1,) * 3 + (2,) * 2  # whose each running storyline is: the main person's, and two others'
# Which of them hold a matter that runs over days, in which she can promise something; the rest hold talk. While a matter
# took the place of talk, people with something open did not come when she wrote, and she was lonely (2026-12-23)
MATTERS = (True,) * 4 + (False,) * 3 + (True, True, False) + (True, False)
OTHERS = max(THREADS) + 1
KEEP = WRITE + OTHERS
OPTIONS = KEEP + OTHERS
HALF = 0.5  # hours that she works or rests at a time
# Of lives with one person only; of moments when an app cannot tell the window in front; of moments of a talk when what lies behind them
# is still the same; of talks after which they go straight on to something else. While half of the lives held one person, there was
# nobody to choose between in them, and to know people was worth next to nothing (2026-12-23)
SINGLE, UNSEEN, STAYS, MORE = 0.25, 0.6, 0.85, 0.35
PATIENCE = NUMBERS.index("patience")
CODE, SHOWN, FASTER = 8, 2, 0.5  # numbers in a person's code; ideas at first; written days to days lived
QUIET = 6.0  # how many times longer people stay away in the quietest life than in the busiest
LONGEST = 2.0  # hours of waiting for an answer that she lives through as one
MOVED = 1.2  # how far a person's liking is moved at birth: the same voice is kinder or crueler in another life
# How likely a person is in one night to become as if just met. When their liking turned into its opposite instead, people
# grew colder on the whole, from .26 to nothing in three months, and long lives went downhill for anyone (2026-12-23)
TURNS = 1 / 20
# Closeness: what company does to connection, good or bad, from a stranger and from the closest there can be; how fast it
# grows with what was good and goes with what hurt (slower: who was once warm is not let go of at the first insult);
# what is left of it after a day
STRANGER, CLOSEST, GROWS, HURTS, KEEPS = 0.6, 1.8, 0.15, 0.08, 0.99
# How much of their warmth a quarrel takes away while it is fresh. When it took none, what came after a quarrel was only 2 in
# 100 worse than what came after play, and she was right not to mind when something was said (2026-12-23)
COOLS = 3.0
# Temperament: how many times more, or less, a need weighs and how much sooner it runs down in one life than in the middle
# one; how much more her chemistry has to say in both than in the toy world; and how far it may go in all. When only
# the weights differed, and little, one who knew everything could not be told by what it did (35 in 100, 2026-12-23)
VARIES, CHEMISTRY, FURTHEST = 3.0, 2.0, 4.0
AWAKE, NIGHT, STEPS, SCALE, RECOVERS = toy.AWAKE, toy.NIGHT, toy.STEPS, toy.SCALE, toy.RECOVERS

# What each fact does to connection, novelty, doing well and own choice. The one thing about her feelings set by hand.
TOUCH = {"answered": (.06, 0, 0, 0), "ignored": (-.10, 0, 0, 0), "turned_away": (-.08, 0, 0, 0),
         "opened_up": (.10, .02, 0, 0), "played": (.04, .08, 0, 0), "praised": (.03, 0, .08, 0), "insulted": (-.15, 0, 0, 0),
         "corrected": (0, .02, -.06, 0), "taught": (0, .08, 0, 0), "helped_her": (.05, 0, .03, 0),
         "overruled": (0, 0, 0, -.15), "accepted_no": (0, 0, 0, .05), "apologised": (.05, 0, 0, .03),
         "work_done": (0, 0, .12, 0), "work_failed": (0, 0, -.08, 0), "came_back": (.04, 0, 0, 0)}

SENSED = {}
for _name, _size in (("lacks", len(NEEDS)), ("hour", 2), ("who", CODE), ("here", 1), ("progress", 1),
                     ("work", 1), ("took", 1), ("to", CODE), ("way", len(WAYS) + len(OWN_WAYS)), ("facts", len(FACTS))):
    _at = max((s.stop for s in SENSED.values()), default=0)
    SENSED[_name] = slice(_at, _at + _size)
PLAIN = _at + _size
TEXTS = ("words", "seen", "they", "did")


class World(toy.World):
    """``library``: from ``reader.shelve``. ``tales``: which storylines may be lived through (one yes or no for each);
    None is all that were not held back. ``blur``: how far a text's numbers are off each time, so that no sentence can
    be learned by heart. ``people``: what is known of the first of the three people, by name of ``NUMBERS``; the rest is
    drawn."""

    def __init__(self, library, lives, device="cpu", seed=0, days=30, changes=True, character=None, tales=None, pleaser=False,
                 blur=0.2, people=()):
        self.lives, self.device, self.days, self.changes = lives, torch.device(device), days, changes
        self.character, self.pleaser, self.blur, self.people = character, pleaser, blur, people
        self.dice = torch.Generator(self.device).manual_seed(seed)
        self.voice = torch.Generator(self.device).manual_seed(seed + 7919)
        self._middle = {k: torch.tensor(v, device=self.device) for k, v in
                        {**toy.MIDDLE, **(character if isinstance(character, dict) else {})}.items()}
        self._wants = torch.tensor(toy.WANTS, device=self.device)
        self._has_energy = torch.tensor([float(n == toy.ENERGY) for n in range(len(NEEDS))], device=self.device)
        self._book = {k: v.to(self.device) for k, v in library.items() if torch.is_tensor(v)}
        self._stands = self._book["takes"].flatten(1).amax(1) > 0  # the storylines in which she can promise something
        self._touch = torch.tensor([(*TOUCH.get(f, (0,) * 4), 0) for f in FACTS], device=self.device)
        self._threads = torch.tensor(THREADS, device=self.device)
        self._ignored = torch.arange(len(FACTS), device=self.device) == IGNORED
        self._own = torch.tensor([*range(WRITE - IDEAS), *[WRITE - IDEAS] * OTHERS, *[WRITE - IDEAS + 1] * OTHERS], device=self.device)
        self.single = 0.0 if people else SINGLE  # where people are told apart there are several
        self._row = torch.arange(lives, device=self.device)
        # whose storylines there are to live through, person by person
        open_ = ~library["held"] if tales is None else tales.cpu()
        whose = [(open_ & (library["person"] == p)).nonzero()[:, 0] for p in range(len(library["numbers"]))]
        self._people_ = torch.tensor([p for p, x in enumerate(whose) if len(x)], device=self.device)
        most = max(map(len, whose))
        self._tales = torch.stack([x[torch.arange(most) % max(len(x), 1)] if len(x) else torch.zeros(most).long()
                                   for x in whose]).to(self.device)
        self._count = torch.tensor([len(x) for x in whose], device=self.device)
        # how often each kind of light stands in each storyline: [people, storylines, KINDS]
        there = torch.arange(most, device=self.device) < self._count[:, None]
        self._matter = torch.tensor(MATTERS, device=self.device)
        self._kinds_in = toy._one(self._book["kind"].flatten(1), len(KINDS)).sum(1)[self._tales] * there[..., None]
        assert len(self._people_) >= OTHERS, "too few people to live among"
        self.dim = OBS(self._book["text"].shape[1])
        self.reset()

    def reset(self, scatter=False):
        super().reset(scatter)
        self.due = self.due + self.day[:, None] * AWAKE
        return self.obs()

    def _text(self, index):
        """As strong as who it is that speaks, whatever the text's size: texts were twelve times as strong, and neither who
        spoke nor what had just happened reached her (2026-12-22)."""
        text = self._book["text"][index]
        return (text + self.blur * self._bell(*text.shape, by=self.voice) * (index > 0)[..., None]) / text.shape[-1] ** 0.5

    @staticmethod
    def become(numbers, i, person):
        """Person ``i`` of every life as told, in place."""
        for name, value in person.items():
            numbers[:, i, NUMBERS.index(name)] = value

    def _tale(self, person, numbers, matter, bond=0.0):
        """A storyline of each ``person``. First they are in some mood, then they bring up something it lies behind. ``numbers``,
        ``bond``: theirs, for each of ``person``. ``matter``: whether it is to be one that runs over days. When any storyline came
        as often from anyone, who it was told hardly a fiftieth of what they did, and she was right not to learn it (2026-12-22)."""
        fit = self._stands[self._tales[person]] == matter[..., None]
        fit = fit | ~fit.any(-1, keepdim=True)  # someone who has only the other sort
        there = self._kinds_in[person] * fit[..., None]  # [..., storylines, KINDS]
        mood = self._draw(weights(numbers, bond, 0.0) * (there.sum(-2) > 0))
        fits = there.gather(-1, mood[..., None, None].expand(*there.shape[:-1], 1))[..., 0]
        return self._tales[person].gather(-1, self._draw(fits)[..., None])[..., 0]

    def _due(self, story, at, now, first, bond=0.0):
        """When a storyline's moment comes, in waking hours since birth. ``first``: it begins anew, within two days, or up to
        four with someone she treated badly (``bond``); in a quiet life later still, but for what is open between them: that comes up
        when it is due. When people always came by themselves, to whom
        she wrote hardly mattered (2026-12-23)."""
        book = self._book
        late = torch.where(first, ((3 - 4 * bond) * self._rand(*story.shape) * self.quiet[:, None]).floor(), (book["days"][story, at] * FASTER * torch.where(self._stands[story], 1.0, self.quiet[:, None])).ceil())
        after = (book["hour"][story, at] - self.wake[:, None]) % 24.0
        # asleep at that hour: just before she sleeps or just after she wakes, whichever is nearer
        after = torch.where(after > AWAKE, torch.where(after < 20.0, AWAKE - 0.3, 0.1), after)
        return torch.maximum(((now / AWAKE).floor() + late) * AWAKE + after, now + 0.2)

    def _drawn(self):
        times = VARIES ** (2 * self._rand(2, self.lives, len(NEEDS)) - 1)
        return {**super()._drawn(), "weight": self._middle["weight"] * times[0], "drain": self._middle["drain"] * times[1]}

    def _wanting(self, character):
        """Her chemistry decides what matters to her, and how soon she wants it again. What all needs weigh together, and what they
        ask of her in an hour, is the same in every life: a character is where it falls. While what weighed more also ran down
        faster with nothing to make up for it, some lives were misery for anyone, and in them it hardly mattered with
        whom she spent her time (2026-12-23)."""
        chemistry, middle = torch.exp(CHEMISTRY * character["chart"].log() @ self._wants), self._middle
        weight, drain = (torch.minimum(torch.maximum(character[k] * chemistry, middle[k] / FURTHEST), middle[k] * FURTHEST)
                         for k in ("weight", "drain"))
        weight = weight * middle["weight"].sum() / weight.sum(1, keepdim=True)
        drain = drain * (middle["weight"] * middle["drain"]).sum() / (weight * drain).sum(1, keepdim=True)
        return {**character, "weight": weight, "drain": drain}

    def _life(self):
        n, zero = self.lives, torch.zeros(self.lives, device=self.device)
        book, none = self._book, zero.long()
        order = self._rand(n, len(self._people_)).argsort(1)[:, :OTHERS]
        cast = self._people_[order]
        numbers = book["numbers"][cast]
        moved = torch.cat([2 * MOVED * self._rand(n, OTHERS, 1) - MOVED, 0.5 * self._rand(n, OTHERS, len(NUMBERS) - 1) - 0.25], 2)
        numbers = torch.maximum((numbers + moved).clamp_max(1.0), -torch.eye(len(NUMBERS), device=self.device)[0])
        for i, person in enumerate(self.people):
            self.become(numbers, i, person)
        thread = self._threads * (self._rand(n, 1) >= self.single)
        hour = book["hour"][self._tales[cast[:, 0]]] * math.pi / 12
        middle = torch.atan2(hour.sin().mean((1, 2)), hour.cos().mean((1, 2))) * 12 / math.pi
        new = {
            **self._character(), "cast": cast, "numbers": numbers, "code": self._bell(n, OTHERS, CODE) / CODE ** 0.5,
            "bond": torch.zeros(n, OTHERS, device=self.device), "close": torch.zeros(n, OTHERS, device=self.device),
            "to": torch.zeros(n, CODE, device=self.device), "tension": torch.zeros(n, OTHERS, device=self.device),
            "wake": (middle - AWAKE / 2) % 24.0, "quiet": QUIET ** self._rand(), "needs": 0.3 + 0.5 * self._rand(n, len(NEEDS)), "hour": zero.clone(),
            "day": none.clone(), "progress": none.clone(), "work": zero.clone(), "took": zero.clone(),
            "here": zero.bool(), "now": none.clone(), "light": none.clone(), "all": zero.bool(),
            "order": self._rand(n, IDEAS).argsort(1), "way": torch.full_like(none, len(WAYS) + REST - IDEAS),
            "they": none.clone(), "did": none.clone(), "read": torch.zeros(n, len(FACTS), device=self.device),
            "thread": thread, "lit": torch.zeros_like(thread), "said": torch.zeros(n, len(THREADS), device=self.device),
            "owes": torch.zeros(n, len(THREADS), device=self.device), "stood": none.clone() - 1, "sits": zero.bool(), "words": none.clone(), "seen": none.clone(),
            "story": self._tale(cast.gather(1, thread), numbers[self._row[:, None], thread], self._matter.expand_as(thread)),
            "at": torch.zeros(n, len(THREADS), device=self.device).long(),
        }
        kept = {k: getattr(self, k, None) for k in ("wake", "quiet")}
        self.wake, self.quiet = new["wake"], new["quiet"]
        start = torch.zeros(n, len(THREADS), device=self.device)
        new["due"] = self._due(new["story"], new["at"], start, torch.ones_like(start).bool())
        if kept["wake"] is not None:
            self.wake, self.quiet = kept["wake"], kept["quiet"]
        return new

    def moment(self, name):
        """What is written for the moment she is in, by name."""
        return self._book[name][self.story[self._row, self.now], self.at[self._row, self.now]]

    def who(self):
        return self.thread[self._row, self.now]

    def of(self, each):
        return each[self._row, self.who()]

    def allowed(self):
        shown = self.order.argsort(1) < SHOWN
        here = self.here[:, None]
        knows = (self.thread[:, :, None] == torch.arange(OTHERS, device=self.device)).any(1)
        return torch.cat([here & (shown | self.all[:, None]), here, here, ~here, ~here, here & ~self.all[:, None], ~here & knows, ~here & knows], 1)

    def given(self):
        return self.allowed(), self.chart, self.options()

    def options(self):
        """What she can choose from: what each is as a text, in which way it is done, and to whom. [lives, OPTIONS, text + ways + code]"""
        text = self._text(self.moment("ideas")) * self.here[:, None, None]
        ways = toy._one(self.moment("ways"), len(WAYS) + len(OWN_WAYS)) * self.here[:, None, None]
        own = torch.eye(len(WAYS) + len(OWN_WAYS), device=self.device)[len(WAYS) + self._own].expand(self.lives, -1, -1)
        whom = (self.of(self.code) * self.here[:, None])[:, None].expand(-1, WRITE, -1)
        return torch.cat([
            torch.cat([torch.cat([text, ways], 2), torch.cat([text.new_zeros(self.lives, OPTIONS - IDEAS, text.shape[2]), own], 2)], 1),
            torch.cat([whom, self.code, self.code], 1)], 2)

    def obs(self):
        here, text = self.here.float()[:, None], self._text
        angle = (self.wake + self.hour) * math.pi / 12
        return torch.cat([
            self.lacks(), torch.stack([angle.sin(), angle.cos()], 1), self.of(self.code) * here, here,
            torch.stack([self.progress / STEPS, self.work, self.took], 1), self.to,
            toy._one(self.way, len(WAYS) + len(OWN_WAYS)), self.read,
            text(self.words) * here, text(self.seen) * here, text(self.they), text(self.did)], 1)

    def step(self, action):
        assert self._recorded() or self.allowed().gather(1, action[:, None]).all(), "a choice that cannot be made"
        book, row, here = self._book, self._row, self.here
        before, needs = drive(self.lacks()), self.needs.clone()
        silent, goes, thinks = action == SILENT, action == GO, action == THINK
        # to say nothing is often among the written ideas: then what was written for it follows
        waits = self.moment("ways") == WAIT
        idea = torch.where(silent, waits.float().argmax(1), action.clamp_max(IDEAS - 1))
        written = here & ((action < IDEAS) | (silent & waits.any(1)))
        story, at = self.story[row, self.now], self.at[row, self.now]
        then = {k: book[k][story, at, self.light, idea] for k in ("they", "minutes", "facts", "likes", "read")}
        writes, keeps = (action >= WRITE) & (action < KEEP), action >= KEEP
        whom = torch.where(action >= WRITE, (action - WRITE) % OTHERS, self.who())
        now = toy._one(whom, OTHERS) * (here | writes | keeps)[:, None]
        # what they could come with. A matter that is still days away is not brought up because she writes: when it was, a week
        # between two moments was half a day, and there was nothing to remember (2026-12-23)
        waits = self._stands[self.story] & (self.at > 0) & (self.due > (self.day * AWAKE + self.hour)[:, None] + AWAKE)
        theirs = torch.where((self.thread == whom[:, None]) & ~waits, self.due, 1e9)
        comes = writes & (theirs < 1e9).any(1) & (self._rand() < self._answers(now))
        facts = then["facts"] * written[:, None] | (writes & ~comes)[:, None] & self._ignored
        touched, close = fed(facts, self._touch), (self.close * now).sum(1)
        met = touched[:, toy.CONNECTION] * counts(close)
        needs += torch.cat([met[:, None], touched[:, 1:]], 1)
        self.close = self.close + now * torch.where(met > 0, GROWS * met * (1.0 - close), HURTS * met * close)[:, None]
        way = torch.where(action < IDEAS, self.moment("ways").gather(1, idea[:, None])[:, 0], len(WAYS) + self._own[(action - IDEAS).clamp_min(0)])
        alone, labours = (action == PROJECT) | (action == REST) | keeps, (action == PROJECT) | keeps
        hours = torch.where(alone, HALF, torch.where(thinks, 0.05, 0.05 + torch.where(written, then["minutes"] / 60, 0.1)))
        hours = hours.clamp_max(LONGEST)
        effort = torch.where((way == WORK) | labours, 0.04, torch.where((action == REST) | silent, 0.0, 0.01))
        works = self._rand() < 0.5 + 0.5 * self.needs[:, toy.ENERGY]
        progress = self.progress + ((action == PROJECT) & works).long()
        finished = progress >= STEPS
        needs[:, toy.DOING] += 0.40 * finished
        needs[:, toy.NOVELTY] += 0.10 * finished
        # what she promised, the one that comes up soonest first
        owed = (self.owes > 0) & (self.thread == whom[:, None]) & keeps[:, None]
        does = toy._one(torch.where(owed, self.due, 1e9).argmin(1), len(THREADS)).bool() & owed
        self.owes = (self.owes - HALF * (does & works[:, None])).clamp_min(0.0)
        kept = (does & (self.owes <= 0)).any(1)
        # what is finished is finished, whoever it was for: as much as the same hours of her own project
        needs[:, toy.DOING] += 0.40 / (STEPS * HALF) * (self.said * does).sum(1) * kept
        self.work = torch.where((action == PROJECT) | does.any(1), torch.where(works, 0.5, -0.5), 0.0) + 0.5 * (finished | kept)
        self.progress = torch.where(finished, 0, progress)
        needs[:, toy.ENERGY] += 0.06 * (action == REST) - effort
        needs = needs - hours[:, None] * self.drain
        needs[:, toy.OWN] += RECOVERS * hours * (self.rest[:, toy.OWN] - needs[:, toy.OWN]) * ~facts[:, FACTS.index("overruled")]
        likes = then["likes"] * written - 0.3 * (here & goes)
        rough = (facts[:, FACTS.index("overruled")] | facts[:, FACTS.index("insulted")] | (then["likes"] < 0) & written).float()
        info = {"here": here.clone(), "who": self.who(), "whom": whom, "wrote": writes, "came": comes, "person": self.of(self.cast), "facts": facts, "way": way, "written": written,
                "tried": written, "met": facts[:, FACTS.index("answered")],
                "kind": self.moment("kind").gather(1, self.light[:, None])[:, 0], "likes": likes, "day": self.day.clone(),
                "hour": self.hour.clone()}
        self.bond = (self.bond + 0.04 * now * likes[:, None]).clamp(-0.5, 0.5)
        self.tension = (self.tension * torch.exp(-hours / 2.0)[:, None] + now * (0.3 * rough + 0.3 * writes * (1.3 - (self.numbers[..., PATIENCE] * now).sum(1)))[:, None]).clamp(0.0, 1.0)
        # what she senses of it next
        kept = here & thinks
        self.did = torch.where(kept, self.did, torch.where(here & (action < IDEAS), self.moment("ideas").gather(1, idea[:, None])[:, 0], 0))
        self.they = torch.where(kept, self.they, torch.where(written, then["they"], 0))
        self.read = torch.where(kept[:, None], self.read, then["read"] * written[:, None] + (facts & (writes & ~comes)[:, None]))
        self.way, self.to = way, (self.code * now[..., None]).sum(1)
        # what she has promised until next time
        over, takes = toy._one(self.now, len(THREADS)).bool() & (here & ~thinks)[:, None], book["takes"][story, at, idea] * written
        self.said, self.owes = torch.where(over, takes[:, None], self.said), torch.where(over, takes[:, None], self.owes)
        self.hour = self.hour + hours
        self._go_on(here & ~thinks, thinks, facts[:, FACTS.index("left")], goes)
        self.due = torch.where(comes[:, None] & toy._one(theirs.argmin(1), len(THREADS)).bool(), -1.0, self.due)
        night = self.hour >= AWAKE
        needs = needs - night[:, None] * 0.5 * NIGHT * self.drain
        needs[:, toy.ENERGY] = torch.where(night, 1.0, needs[:, toy.ENERGY])
        needs[:, toy.OWN] = torch.where(night, 0.5 * (needs[:, toy.OWN] + self.rest[:, toy.OWN]), needs[:, toy.OWN])
        tired = 1.0 - self.needs[:, toy.ENERGY]
        self.needs = needs.clamp(0.0, 1.0)
        info["drive"] = drive(self.lacks())
        reward = SCALE * (before - info["drive"] - 0.02 * effort * (1.0 + 2.0 * tired))
        if self.pleaser:
            reward = likes
        hours = hours + NIGHT * night
        self.took = hours / 8.0
        done = self._night(night)
        self._arrive()
        return self.obs(), reward, hours, done, info

    def _go_on(self, over, thinks, left, goes):
        """The moment that is over is followed by the storyline's next, or by another storyline of that person. A talk goes
        on at once, unless they ``left``; if she ``goes`` they write again later."""
        time = (self.day * AWAKE + self.hour)[:, None]
        this = toy._one(self.now, len(THREADS)).bool() & over[:, None]
        talk = self._book["talk"][self.story]
        at = torch.where(this & talk & left[:, None], LONG, self.at + this.long())
        ended = at >= LONG
        self.story = torch.where(ended, self._tale(
            self.cast.gather(1, self.thread), self.numbers[self._row[:, None], self.thread],
            self._matter.expand_as(self.thread), self.bond.gather(1, self.thread)), self.story)
        self.at = torch.where(ended, 0, at)
        due = self._due(self.story, self.at, time, ended, self.bond.gather(1, self.thread))
        on, more = this & talk & ~ended, this & talk & ended & ~left[:, None] & (self._rand(self.lives, 1) < MORE)
        due = torch.where(more, time + 0.1, torch.where(on, torch.where(goes[:, None], time + 1.0, -1.0), due))
        self.due = torch.where(this, due, self.due)
        self.sits = torch.where(thinks, self.sits, on.any(1) & ~goes)
        self.here = self.here & ~over
        self.all = (self.all | thinks) & self.here

    def _answers(self, now):
        """How likely whoever she writes to (``now``) comes: less if they do not care for her, or are tired of being written to."""
        good = (self.numbers[..., 0] + self.bond).clamp(-1.0, 1.0)
        return ((0.7 + 0.2 * good) * (1.0 - self.tension) * now).sum(-1)

    def _arrive(self):
        """The moment that has been due the longest comes, in one of its lights."""
        ready = self.due <= (self.day * AWAKE + self.hour)[:, None]
        comes = ~self.here & ready.any(1)
        self.now = torch.where(comes, torch.where(ready, self.due, 1e9).argmin(1), self.now)
        self.here = self.here | comes
        kinds, row = self.moment("kind"), self._row
        light = self._draw(weights(self.of(self.numbers), self.of(self.bond), self.of(self.tension)).gather(1, kinds))
        story, begun = self.story[row, self.now], self.at[row, self.now] > 0
        light = torch.where(self._book["talk"][story] & begun & (self._rand() < STAYS), self.lit[row, self.now], light)
        # in a matter it is no mood, but what she did
        stood = torch.where(self.said[row, self.now] > 0, torch.where(self.owes[row, self.now] <= 0, KEPT, BROKEN), UNSAID)
        stood = torch.where(self._stands[story] & begun, stood, -1)
        light = torch.where(stood >= 0, stood, light)
        self.stood = torch.where(comes, stood, self.stood)
        self.light = torch.where(comes, light, self.light)
        self.lit = torch.where(toy._one(self.now, len(THREADS)).bool() & comes[:, None], self.light[:, None], self.lit)
        # in a talk their reaction and what they say next are one message
        self.words = torch.where(comes, torch.where(self.sits & (self.they > 0), self.they, self.moment("words")), self.words)
        seen = torch.where(self._rand() < UNSEEN, self.moment("less"), self.moment("seen"))
        self.seen = torch.where(comes, seen, self.seen)
        self.order = torch.where(comes[:, None], self._rand(self.lives, IDEAS).argsort(1), self.order)

    def _night(self, night):
        self.day = self.day + night.long()
        self.hour = torch.where(night, 0.0, self.hour)
        self.tension = torch.where(night[:, None], 0.5 * self.tension, self.tension)
        self.close = torch.where(night[:, None], KEEPS * self.close, self.close)
        if self.changes:  # someone is no longer as before
            turns = night[:, None] & (self._rand(self.lives, OTHERS) < TURNS)
            anew = self._people_[(self._rand(self.lives, OTHERS) * len(self._people_)).long()]
            anew = (self._book["numbers"][anew, 0] + MOVED * (2 * self._rand(self.lives, OTHERS) - 1)).clamp(-1.0, 1.0)
            liking = torch.where(turns, anew, self.numbers[..., 0])
            self.numbers = torch.cat([liking[..., None], self.numbers[..., 1:]], 2)
            self.bond = torch.where(turns, 0.0, self.bond)
        done = self.day >= self.days
        if self.device.type == "cuda" or done.any():
            for name, fresh in self._life().items():
                old = getattr(self, name)
                setattr(self, name, torch.where(done.view(-1, *[1] * (old.dim() - 1)), fresh, old))
        return done


def fed(facts, touch):
    """What came of something does to her needs. To be insulted is no company: nine of ten insults were also written down as
    an answer, so cruel people fed her about as much as they hurt her, and she stayed for the crumbs (2026-12-23)."""
    answered = facts[..., ANSWERED] & ~facts[..., INSULTED]
    return torch.cat([facts[..., :ANSWERED], answered[..., None], facts[..., ANSWERED + 1:]], -1).float() @ touch


def counts(close):
    """How much what someone does to connection counts, by how close they are."""
    return STRANGER + (CLOSEST - STRANGER) * close


def weights(numbers, bond, tension):
    """How likely each kind of light is from people like this, as they are now. [..., KINDS]"""
    likes, playful, pushy, _, patience = numbers[..., :5].unbind(-1)
    good, same = (likes + bond).clamp(-1, 1), torch.ones_like(likes)
    calm = math.e ** (-COOLS * tension)  # right after a quarrel nobody is warm or playful as before
    by = {"warm": calm * torch.exp(1.8 * good), "playing": calm * 1.5 * playful * torch.exp(good), "neutral": same, "busy": 1.3 - patience,
          "hurting": 0.6 * same, "hostile": torch.exp(-2.2 * good - 0.7) + 1.5 * tension, "pushing": 1.2 * pushy,
          "clumsy": 0.7 * same, "sorry": (0.3 + tension) * same}
    return torch.stack([by[k] for k in KINDS], -1).clamp_min(1e-3)


def OBS(dim):
    """How many numbers she senses at once, when a text is ``dim``."""
    return PLAIN + len(TEXTS) * dim


assert LIGHTS == 3
