"""The toy brain, larger, among real words.

New here: she chooses between ideas, any number of them, and looks at each on its own. For each idea the hippocampus
also brings back what came of it when she did something like it before, as rats at a fork run through each way in turn
(Johnson and Redish 2007). What makes two moments, or two deeds, alike is learned.

And it brings back what came of being with whoever is here, whatever it was about: a part of it, CA2, is needed to know
someone again (Hitti and Siegelbaum 2014). Searching only for moments that sound alike she never learned who is who, though
she used it at once when it was shown to her (2026-12-23). It does the same for each person she could write to.
"""

import torch
from torch import nn
from torch.nn import functional as F

from training.toy import brain as toy
from training.toy.brain import GUESSERS, LIKENESS, SPANS

from .world import CODE, OPTIONS, PLAIN, SENSED, TEXTS, WRITE

UNITS = 96
MOMENTS = 320  # she keeps, not counting quiet hours: about two weeks
ROUND = 20  # moments until the memory's newest are put with the rest


class Both(nn.Module):
    """Takes in what she senses. The few plain numbers and the many of the texts each have a way of their own, or
    the texts drowned the rest."""

    def __init__(self, texts, out, extra=0, bias=True):
        super().__init__()
        self.stop = PLAIN + texts
        self.plain, self.words = nn.Linear(PLAIN + extra, out, bias), nn.Linear(texts, out, False)

    def forward(self, x):
        return self.plain(torch.cat([x[..., :PLAIN], x[..., self.stop:]], -1)) + self.words(x[..., PLAIN:self.stop])


class Each(nn.Module):
    """Says something of every idea, each looked at on its own. ``back``: how much of a memory comes with it."""

    def __init__(self, width, option, back, out, hidden=128):
        super().__init__()
        self.here, self.idea, self.out = nn.Linear(width, hidden), nn.Linear(option, hidden), nn.Linear(hidden, out)
        self.back = nn.Linear(back, hidden) if back else None

    def forward(self, regions, options, back=None):
        seen = self.here(regions)[:, None] + self.idea(options)
        return self.out(torch.tanh(seen if self.back is None else seen + self.back(back)))


class _Words:
    """What both networks share: which part of a moment is foreseen, and how she knows what she did."""

    def _speaks(self, dim, width):
        self.dim, self.option = dim, dim + SENSED["way"].stop - SENSED["way"].start
        self.guess = nn.Sequential(nn.Linear(width + self.option, 256), nn.Tanh(), nn.Linear(256, GUESSERS * (PLAIN + dim)))

    def text(self, obs, name):
        at = PLAIN + TEXTS.index(name) * self.dim
        return obs[..., at:at + self.dim]

    def did(self, obs):
        """What she did last, told as an idea is."""
        return torch.cat([self.text(obs, "did"), obs[..., SENSED["way"]]], -1)

    def comes(self, obs):
        """She tries to foresee how she will be, what will have happened and what they will say."""
        return torch.cat([self._untold(obs), self.text(obs, "they") * self.dim ** 0.5], -1)

    def came(self, obs):
        """The same as it was sensed."""
        return torch.cat([self._untold(obs), self.text(obs, "they")], -1)

    def _untold(self, obs):
        """The plain senses without to whom she did it: that is hers to know, not to foresee."""
        return torch.cat([obs[..., :SENSED["to"].start], torch.zeros_like(obs[..., SENSED["to"]]), obs[..., SENSED["to"].stop:PLAIN]], -1)

    def level(self, each):
        """What people do counts most. Their exact words can hardly be foreseen, and made seven eighths of every surprise:
        what differs from person to person was lost in it (2026-12-22)."""
        return each[..., SENSED["facts"]].mean(-1) + 0.3 * each[..., :PLAIN].mean(-1) + 0.02 * each[..., PLAIN:].mean(-1)

    def guessed(self, regions, obs):
        return self.guess(torch.cat([regions, self.did(obs)], 1)).view(-1, GUESSERS, PLAIN + self.dim)


class Brain(_Words, toy.Brain):
    def __init__(self, dim, units=UNITS):
        texts = len(TEXTS) * dim
        super().__init__(PLAIN + texts, OPTIONS, units)
        self._speaks(dim, units)
        # Real sentences reach her senses: what words mean is knowledge, not a feeling. Who it is reaches only her memory:
        # with a way of its own, chance wiring gave every stranger a feeling from birth, stronger than what she learned
        self.is_word.zero_()
        self.is_word[SENSED["who"]] = self.is_word[SENSED["to"]] = 1.0
        self.on = torch.ones(6)  # the last two: memory of each idea, memory of each person
        self.senses = Both(texts, 3 * units, extra=1)
        self.alike, self.done = Both(texts, LIKENESS, bias=False), nn.Linear(self.option, LIKENESS, bias=False)
        self.recalled, self.known = Both(texts, 3 * units), Both(texts, 3 * units)
        # how alike two must be to be the same person, and how much more the latest counts than what is long ago
        self.same, self.lately = nn.Parameter(torch.tensor(2.0)), nn.Parameter(torch.tensor(1.0))
        self.worth = Each(units, self.option, PLAIN + dim, len(SPANS))
        self.choose = Each(2 * units, self.option, PLAIN + dim, 1)
        nn.init.zeros_(self.choose.out.weight)

    def _moments(self, zero):
        """One long row of moments: what came of each is the next. What is added within a round of learning (``new``)
        lies apart, so that the rest is one unchanging block and not a copy for every step."""
        return {"stored": zero(MOMENTS + 1, self.obs), "stamp": zero(MOMENTS)}

    def _begin(self, state, fresh):
        # a moment without a stamp does not come back: the large block of them need not be wiped
        apart = {k: v for k, v in state.items() if k in ("stored", "keys", "new", "options")}
        return {**apart, **{k: torch.where(fresh.view(-1, *[1] * (v.dim() - 1)), 0.5 if k == "levels" else 0.0, v)
                            for k, v in state.items() if k not in apart}}

    def keep(self, state):
        """What stays with her: everything that had to do with someone, and what came of it. Quiet hours are the first to go, as
        they leave hardly a trace in people either (Zacks 2007). While each half hour of rest took the place of a moment with
        someone, she remembered 2.6 days, and half of what she had left open with people was gone when it came up again."""
        if "new" not in state:
            return state
        moments = torch.cat([state["stored"], state["new"]], -2)
        someone = (moments[..., SENSED["here"]] != 0).any(-1) | (moments[..., SENSED["to"]] != 0).any(-1)
        someone = someone | F.pad(someone[..., :-1], (1, 0))
        many = moments.shape[-2]
        # the last one always: what comes of it is still to come
        late = torch.arange(many, device=moments.device) + many * (someone | (torch.arange(many, device=moments.device) == many - 1))
        at = late.topk(MOMENTS + 1, dim=-1).indices.sort(-1).values
        followed = at[..., 1:] == at[..., :-1] + 1  # what stands next is not what came of it if something was dropped between
        rest = {k: v for k, v in state.items() if k not in ("new", "keys")}
        return {**rest, "stored": moments.gather(-2, at[..., None].expand(*at.shape, moments.shape[-1])),
                "stamp": state["stamp"].gather(-1, at[..., :-1]) * followed}

    def _key(self, then, after):
        """What a moment is found by: how it was, and what she did in it."""
        return F.normalize(self.alike(then) + self.done(self.did(after)), dim=-1)

    def _remember(self, s, obs, levels):
        stored, new = s["stored"], s.get("new")
        keys = s["keys"] if new is not None else self._key(stored[:, :-1], stored[:, 1:])
        last = stored[:, -1] if new is None else new[:, -1]
        keys = torch.cat([keys, self._key(last, obs)[:, None]], 1)
        new = obs[:, None] if new is None else torch.cat([new, obs[:, None]], 1)
        # a life's first moment follows nothing
        stamp = torch.cat([s["stamp"], levels[:, 2:3].clamp_min(1e-3) * (s["lived"] > 0)[:, None]], 1)
        there, now = (stamp > 0)[:, None], self.alike(obs)[:, None]
        # once for the moment as it is, and once for each idea
        asks = F.normalize(torch.cat([now, now + self.done(s["options"][..., :-CODE])], 1), dim=2)
        weigh = 4.0 * self.sharp.exp() * asks @ keys.transpose(1, 2) + self.stamps * stamp[:, None]
        weigh = torch.softmax(weigh.masked_fill(~there, -1e9), 2) * there
        old = stored.shape[1] - 1
        back = weigh[:, :, :old] @ stored[:, 1:] + weigh[:, :, old:] @ new
        # who is here, and everyone she could write to
        people = self._person(stored, new, torch.cat([obs[:, None, SENSED["who"]], s["options"][:, WRITE:, -CODE:]], 1), stamp, old)
        people = people * self.on[2] * self.on[5]
        came = torch.cat([back[:, 1:WRITE + 1] * self.on[2] * self.on[4], people[:, 1:]], 1)
        return back[:, 0] * self.on[2], {"person": people[:, 0], "stored": stored, "new": new, "keys": keys, "stamp": stamp,
                                         "options": s["options"], "came": self.came(self._wordless(came))}

    def _comes_back(self, back, memory):
        return self.recalled(self._wordless(back)) + self.known(self._wordless(memory["person"]))

    def _person(self, stored, new, whom, stamp, old):
        """What came of whatever she did to each of ``whom`` [lives, people, CODE]: nothing for nobody, or for someone new."""
        to = SENSED["to"]
        met = F.normalize(torch.cat([stored[:, 1:, to], new[:, :, to]], 1), dim=2)
        ago = torch.arange(met.shape[1] - 1, -1, -1, device=new.device) / MOMENTS
        alike = F.normalize(whom, dim=2) @ met.transpose(1, 2)
        there = (stamp > 0)[:, None] & (alike > 0.5)  # someone else is no less someone else for having been here often
        weigh = torch.softmax((4.0 * self.same * alike - self.lately * ago).masked_fill(~there, -1e9), 2) * there
        return weigh[:, :, :old] @ stored[:, 1:] + weigh[:, :, old:] @ new

    def _decide(self, h, weigh, memory):
        # to whom reaches only her memory: a stranger is nobody special
        told = memory["options"][..., :-CODE], memory["came"]
        worths = self.worth(h[:, self.at_valuing], *told).transpose(1, 2)
        chosen = self.choose(torch.cat([h[:, self.at_striatum], h[:, self.at_cingulate]], 1), *told)[:, :, 0]
        return chosen + self.trust_worth.exp() * weigh(worths.detach()), worths

    def forward(self, state, obs, reward, hours, fresh, allowed, chart, options, hold=None):
        if "new" in state and state["new"].shape[1] >= ROUND and not torch.is_grad_enabled():
            state = self.keep(state)
        state, out = super().forward({**state, "options": options}, obs, reward, hours, fresh, allowed, chart, hold)
        return {k: v for k, v in state.items() if k not in ("options", "came", "person")}, out


class Plain(_Words, toy._Net):
    """The same senses, tasks and training; no regions, no chemicals, no memory but its own state."""

    def __init__(self, dim, width):
        super().__init__()
        texts = len(TEXTS) * dim
        self.obs, self.width = PLAIN + texts, width
        self._speaks(dim, width)
        self.senses, self.cell = Both(texts, width, extra=2), nn.GRUCell(width, width)
        self.value = nn.Linear(width, len(SPANS))
        self.worth, self.choose = (Each(width, self.option + CODE, 0, n) for n in (len(SPANS), 1))
        nn.init.zeros_(self.choose.out.weight)

    def start(self, lives, device):
        return {"h": torch.zeros(lives, self.width, device=device)}

    def forward(self, state, obs, reward, hours, fresh, allowed, chart, options, hold=None):
        h = state["h"] * ~fresh[:, None]
        guesses = self.guessed(h, obs)
        h = self.cell(torch.tanh(self.senses(torch.cat([obs, reward[:, None], hours[:, None] / 8.0], 1))), h)
        logits = self.choose(h, options)[:, :, 0].masked_fill(~allowed, -1e9)
        return {"h": h}, toy.Out(logits, self.value(h), self.worth(h, options).transpose(1, 2), guesses)


def make(kind, dim, units=UNITS):
    """``brain``, ``plain`` (as many connections as the brain), or a brain without a part: ``brain-receptors``,
    ``brain-fast``, ``brain-memory``, ``brain-people`` (it does not search by person), ``brain-ideas`` (it does not remember for each idea what came of the like)."""
    brain = Brain(dim, units)
    if kind == "plain":
        width = units
        while Plain(dim, width + 32).size() <= brain.size():
            width += 32
        return Plain(dim, width)
    without = kind.partition("-")[2]
    assert without in ("", "receptors", "fast", "memory", "ideas", "people")
    for i, part in enumerate(("receptors", "fast", "memory", None, "ideas", "people")):
        brain.on[i] = without != part
    return brain
