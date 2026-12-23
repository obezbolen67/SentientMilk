"""A small brain of regions washed by chemicals, and a plain recurrent network of the same size.

Fixed by anatomy: the regions, which reaches which, what sets each chemical off, how fast it clears, and that every
chemical reaches every region and finds as many receptors there. A region's own activity is gone within hours, as in any brain: what lasts for days can
only lie in the chemicals, in connections that changed, and in stored moments. Learned: all strengths, including what each receptor does where it sits. No chemical
has a behaviour written for it. Who she is (``chart``) comes from outside: one trained brain serves any character.
"""

import math
from collections import namedtuple

import torch
from torch import nn
from torch.nn import functional as F

from .world import CHEMICALS, ENERGY, NEEDS, SENSED, drive

REGIONS = ("thalamus", "cortex", "hypothalamus", "hippocampus", "holding", "valuing", "cingulate", "striatum")
UNITS = 48
# to: from. A region also reaches itself.
PATHS = {
    "thalamus": ("cortex", "holding", "cingulate", "striatum"),
    "cortex": ("thalamus", "hippocampus", "holding", "valuing"),
    "hypothalamus": ("cortex", "valuing"),
    "hippocampus": ("cortex", "hypothalamus"),
    "holding": ("thalamus", "cortex", "hippocampus", "cingulate", "striatum"),
    "valuing": ("thalamus", "cortex", "hypothalamus", "hippocampus", "holding", "striatum"),
    "cingulate": ("cortex", "hypothalamus", "holding", "valuing"),
    "striatum": ("thalamus", "cortex", "holding", "valuing", "cingulate"),
}
SENSES, BODY = "thalamus", "hypothalamus"  # where what she senses comes in, and her needs
MEMORY = "hippocampus"  # where stored moments come back
MOMENTS, LIKENESS = 160, 32  # how many it keeps, the last ones; how many numbers their likeness is judged by
FAST = ("valuing", "striatum")  # half of whose units have connections that change while she lives
CLEARS = (0.5, 24.0, 0.5, 0.5, 6.0)  # hours
ACTS_ON = ("gain", "threshold", "leak", "input", "learning")
LIMIT = 2.0  # of a fast connection
# How strongly the receptors of one chemical act in one region, all their kinds together. Which kinds, and whether they
# raise or lower, is learned; that they are there is not. Left free, they were learned away: each life has other
# sensitivities, so a brain did best by not listening (2026-12-22)
AMOUNT = 0.5
SPANS = (1.0, 8.0, 48.0)  # hours ahead each worth looks
GUESSERS = 5
CYCLES = 3  # rounds of signals between the regions in one moment: what she senses is three regions from her choice
# How long a region holds on to something, in moments, to begin with: from its quickest unit to its slowest. Senses
# are quick and frontal regions slow, as in the cortex (Murray et al. 2014). Without it each round washed out half
HOLDS = {"thalamus": (0.5, 2.0), "cortex": (1.0, 10.0), "hypothalamus": (1.0, 30.0),
         "hippocampus": (0.5, 5.0), "holding": (1.0, 100.0),
         "valuing": (1.0, 300.0), "cingulate": (1.0, 100.0), "striatum": (1.0, 100.0)}

# Hours until activity has faded, again from the quickest unit to the slowest. When it could last for days the chemicals
# were not needed for anything, and holding them still changed nothing she did (2026-12-22)
FADES = {"thalamus": (0.1, 0.5), "cortex": (0.25, 2.0), "hypothalamus": (0.25, 3.0), "hippocampus": (0.1, 1.0),
         "holding": (0.5, 3.0), "valuing": (0.25, 3.0), "cingulate": (0.5, 3.0), "striatum": (0.25, 3.0)}
USUAL = 72.0  # hours over which she gets used to how much surprises her, how unsure she is and how things look

Out = namedtuple("Out", "logits values worths guesses")


def _units(names, units, count=None):
    return torch.cat([torch.arange(count or units) + REGIONS.index(n) * units for n in names])


def pathways(units=UNITS):
    """[to, from], unit by unit: True where a connection exists."""
    mask = torch.zeros(len(REGIONS), len(REGIONS), dtype=torch.bool)
    for to, sources in PATHS.items():
        mask[REGIONS.index(to), [REGIONS.index(s) for s in (to, *sources)]] = True
    return mask.repeat_interleave(units, 0).repeat_interleave(units, 1)


class _Net(nn.Module):
    def size(self):
        return int(sum(p.numel() for p in self.parameters()))

    def _heads(self, width, obs, actions):
        self.choose = nn.Linear(width, actions)
        self.value = nn.Linear(width, len(SPANS))
        self.worth = nn.Linear(width, len(SPANS) * actions)
        self.guess = nn.Sequential(nn.Linear(width + actions, 64), nn.Tanh(), nn.Linear(64, GUESSERS * obs))
        nn.init.zeros_(self.choose.weight)
        self.obs, self.actions = obs, actions

    def comes(self, obs):
        """What of a moment she tries to foresee: here all of it."""
        return obs

    def level(self, each):
        """One number from what stands for each thing foreseen."""
        return each.mean(-1)

    def keep(self, state):
        """The state between two rounds of learning, in the form it had at the start."""
        return state

    def guessed(self, regions, obs):
        """What she took to come next, from what she did (told in ``obs``): one guess each, [lives, 5, obs]."""
        did = obs[:, SENSED["did"]]
        return self.guess(torch.cat([regions, did], 1)).view(-1, GUESSERS, self.obs)


class Brain(_Net):
    def __init__(self, obs, actions, units=UNITS):
        super().__init__()
        self.units, n, k, r = units, len(REGIONS) * units, len(CHEMICALS), len(REGIONS)
        mask = pathways(units)
        self.register_buffer("mask", mask.repeat(3, 1))
        self.register_buffer("fast_units", _units(FAST, units, units // 2))
        self.register_buffer("clears", torch.tensor(CLEARS))
        for name in ("valuing", "striatum", "cortex", "cingulate"):
            self.register_buffer("at_" + name, _units((name,), units))
        # three sets: what a unit would become, how much it keeps, how much it listens to the others
        self.across = nn.Parameter(torch.randn(3 * n, n) / mask.float().sum(1).repeat(3)[:, None].sqrt())
        self.senses, self.body = nn.Linear(obs + 1, 3 * units), nn.Linear(len(NEEDS) + 1, 3 * units)
        lasts, fades = (torch.cat([torch.logspace(math.log10(a), math.log10(b), units) for a, b in map(x.get, REGIONS)])
                        for x in (HOLDS, FADES))
        self.register_buffer("fades", fades)
        moves = 1.0 - torch.exp(-1.0 / (CYCLES * lasts))
        self.bias = nn.Parameter(torch.cat([torch.zeros(n), torch.log(moves / (1.0 - moves)), torch.zeros(n)]))
        self.register_buffer("bursts", torch.tensor([0.0, 0.0, 1.0, 1.0, 0.0]))  # which are there at once
        self.register_buffer("later", torch.tensor([-1.0, 0.0, 1.0]))
        # receptors, fast connections, memory, words by memory alone: 0 trains without them
        self.register_buffer("on", torch.ones(4))
        is_word = torch.zeros(obs)
        is_word[SENSED["word"]] = 1.0
        self.register_buffer("is_word", is_word)
        # What makes two moments alike is learned; what is stored is only what she sensed, and what she sensed next
        self.alike = nn.Linear(obs, LIKENESS, bias=False)
        self.sharp, self.stamps = nn.Parameter(torch.tensor(1.0)), nn.Parameter(torch.tensor(0.0))
        self.recalled = nn.Linear(obs, 3 * units)
        self.receptors = nn.Parameter(torch.randn(len(ACTS_ON), 2, k, r))
        # a receptor for what comes in, or for learning, only where something comes in or is learned
        live = torch.ones(len(ACTS_ON), 1, 1, r)
        for act, places in (("input", (SENSES, BODY, MEMORY)), ("learning", FAST)):
            live[ACTS_ON.index(act)] = torch.tensor([float(n in places) for n in REGIONS])
        self.register_buffer("live", live)
        self.fast_strength = nn.Parameter(0.05 * torch.randn(len(self.fast_units), len(self.fast_units)))
        self.release = nn.Linear(n + k, k)  # the regions' and the other chemicals' say in each release
        self.burst = nn.Parameter(torch.zeros(3))  # how sharply good news, surprise and doubt are felt
        self.patience = nn.Parameter(torch.zeros(len(SPANS)))
        self.tilt, self.trust_worth = nn.Parameter(torch.tensor(0.0)), nn.Parameter(torch.tensor(-1.0))
        nn.init.normal_(self.release.weight, std=0.01)
        self._heads(units, obs, actions)
        self.choose = nn.Linear(2 * units, actions)
        nn.init.zeros_(self.choose.weight)

    def size(self):
        """Connections that exist: the absent pathways do not count."""
        return super().size() - int((~self.mask).sum())

    def wired(self):
        return self.across * self.mask

    def start(self, lives, device):
        n, f = len(REGIONS) * self.units, len(self.fast_units)
        zero = lambda *shape: torch.zeros(lives, *shape, device=device)  # noqa: E731
        return {"h": zero(n), "fast": zero(f, f), "trace": zero(f, f), "levels": zero(len(CHEMICALS)) + 0.5,
                "value": zero(), "met": zero(), "tired": zero(), "lived": zero(), "usual": zero(3),
                **self._moments(zero)}

    def _moments(self, zero):
        """An empty memory."""
        return {"moment": zero(self.obs), "stored": zero(MOMENTS, 2 * self.obs), "stamp": zero(MOMENTS)}

    def _begin(self, state, fresh):
        """The state, wiped where a new life begins."""
        new = self.start(len(fresh), fresh.device)
        return {k: torch.where(fresh.view(-1, *[1] * (v.dim() - 1)), new[k], v) for k, v in state.items()}

    def receives(self):
        """What the receptors do: [ACTS_ON, sensitive or not, chemicals, regions], as strong everywhere."""
        there = self.receptors * self.live
        kinds = 2.0 * self.live.sum(0, keepdim=True)
        return AMOUNT * there / ((there ** 2).sum((0, 1), keepdim=True) / kinds + 1e-8).sqrt()

    def felt(self, levels, chart=None):
        """What the chemicals do in each region: [lives, ACTS_ON, regions]. ``chart``: how strongly this being's
        receptors answer to each. A sensitive receptor answers to a
        little; the other needs a lot. Nothing at the middle level."""
        def answer(x):
            return torch.stack([x / (x + 0.2), x ** 4 / (x ** 4 + 0.7 ** 4)], 1)
        moved = (answer(levels) - answer(torch.full_like(levels, 0.5))) * self.on[0]
        if chart is not None:
            moved = moved * chart[:, None]
        return torch.einsum("btk,atkr->bar", moved, self.receives())

    def _remember(self, s, obs, levels):
        """Binds the last moment to what came of it, then brings back what came of moments like this one."""
        slot = torch.nn.functional.one_hot((s["lived"] % MOMENTS).long(), MOMENTS).bool() & (s["lived"] > 0)[:, None]
        stored = torch.where(slot[:, :, None], torch.cat([s["moment"], obs], 1)[:, None], s["stored"])
        # what was going on in her when it happened stays with it: noradrenaline may stamp a moment in
        stamp = torch.where(slot, levels[:, 2:3].clamp_min(1e-3), s["stamp"])
        there = stamp > 0
        then, after = stored.split(self.obs, 2)
        like = F.normalize(self.alike(then), dim=2) @ F.normalize(self.alike(obs), dim=1)[:, :, None]
        weigh = 4.0 * self.sharp.exp() * like[:, :, 0] + self.stamps * stamp
        weigh = torch.softmax(weigh.masked_fill(~there, -1e9), 1) * there
        return (weigh[:, :, None] * after).sum(1) * self.on[2], {"moment": obs, "stored": stored, "stamp": stamp}

    def _comes_back(self, back, memory):
        """What memory tells the hippocampus. ``memory``: what ``_remember`` gave besides."""
        return self.recalled(self._wordless(back))

    def _wordless(self, obs):
        """Which word it was reaches only her memory: a word she never lived through means nothing, and what it comes
        to mean is what followed it. With a way of its own, chance wiring gave each word a feeling from birth."""
        return obs * (1.0 - self.is_word * self.on[3])

    def _hold(self, levels, hold):
        """``hold``: chemicals kept at a level, by name: a number, or one for each life (nan: this one's is free)."""
        for name, level in (hold or {}).items():
            at = torch.arange(len(CHEMICALS), device=levels.device) == CHEMICALS.index(name)
            level = torch.as_tensor(level, dtype=levels.dtype, device=levels.device).view(-1, 1)
            levels = torch.where(at & ~level.isnan(), level, levels)
        return levels

    def _release(self, s, obs, guesses, reward, hours):
        """The chemicals' levels now, but for news of this moment's worth (``_news``). What sets each off is fixed;
        the regions and the other chemicals add a learned, bounded part. Surprise, doubt and how things look are
        felt against what she is used to: the usual is the middle."""
        known = s["lived"] > 0
        now = torch.stack([self.level((self.comes(obs) - guesses.mean(1)) ** 2), self.level(guesses.var(1)), s["value"]],
                          1).detach()
        # the first moments make the usual, later ones move it over days
        moves = torch.maximum(1.0 - torch.exp(-hours / USUAL), 1.0 / s["lived"].clamp_min(1.0))
        usual = torch.where(known[:, None], s["usual"] + moves[:, None] * (now - s["usual"]), s["usual"])
        ratio = torch.log((now[:, :2] + 1e-6) / (usual[:, :2] + 1e-6))
        surprise, unsure = torch.sigmoid(self.burst[1:].exp() * ratio).unbind(1)
        looks = 0.5 + 0.4 * torch.tanh(now[:, 2] - usual[:, 2])
        slow = 1.0 - torch.exp(-hours / 24.0)
        met = s["met"] + slow * (1.0 / (1.0 + 4.0 * drive(obs[:, SENSED["lacks"]])) - s["met"])
        tired = torch.where(hours > 4.0, 0.1 * s["tired"],
                            s["tired"] + (1 - s["tired"]) * (1 - torch.exp(-hours / 14.0)))
        source = torch.stack([looks, met, surprise, unsure, 0.1 + 0.6 * tired + 0.3 * obs[:, ENERGY].clamp(0, 1)], 1)
        told = 0.15 * torch.tanh(self.release(torch.cat([s["h"], s["levels"] - 0.5], 1)))
        # a burst is there at once; what is left of it clears by the hour
        clear = 1.0 - torch.exp(-hours[:, None] / self.clears)
        levels = s["levels"] + clear * (source + told - s["levels"])
        burst = torch.maximum(levels, source * self.bursts)
        return burst.clamp(0.0, 1.0), {"met": met, "tired": tired, "usual": usual}

    def _news(self, s, levels, value, reward, hours):
        """Dopamine's burst or dip: better or worse than she had thought this moment would turn out."""
        better = reward + torch.exp(-hours / SPANS[1]) * value - s["value"]
        better = torch.tanh(2.0 * self.burst[0].exp() * better.detach()) * (s["lived"] > 0)
        first = torch.arange(len(CHEMICALS), device=levels.device) == 0
        return torch.where(first, (levels + 0.4 * better[:, None]).clamp(0.0, 1.0), levels)

    def _decide(self, h, weigh, memory):
        """How much she leans to each thing she could do, and what she takes each to be worth. ``weigh``: makes one
        worth of the three spans'. ``memory``: what ``_remember`` gave besides."""
        worths = self.worth(h[:, self.at_valuing]).view(-1, len(SPANS), self.actions)
        logits = self.choose(torch.cat([h[:, self.at_striatum], h[:, self.at_cingulate]], 1))
        return logits + self.trust_worth.exp() * weigh(worths.detach()), worths

    def forward(self, state, obs, reward, hours, fresh, allowed, chart=None, hold=None):
        units, s = self.units, self._begin(state, fresh)
        guesses = self.guessed(s["h"][:, self.at_cortex], obs)
        levels, slow = self._release(s, obs, guesses, reward, hours)
        levels = self._hold(levels, hold)
        gain, threshold, leak, listens, learns = (
            x.repeat_interleave(units, 1) for x in self.felt(levels, chart).unbind(1))
        old, f = s["h"] * torch.exp(-hours[:, None] / self.fades), self.fast_units
        outer = old.new_zeros(len(obs), 3, len(REGIONS), units)
        body = torch.cat([obs[:, :len(NEEDS)], hours[:, None] / 8.0], 1)
        outer[:, :, REGIONS.index(SENSES)] = self.senses(
            # how good a moment was reaches her as dopamine alone: nothing tells the senses
            torch.cat([self._wordless(obs), hours[:, None] / 8.0], 1)).view(-1, 3, units)
        outer[:, :, REGIONS.index(BODY)] = self.body(body).view(-1, 3, units)
        back, memory = self._remember(s, obs, levels)
        outer[:, :, REGIONS.index(MEMORY)] = self._comes_back(back, memory).view(-1, 3, units)
        outer = outer.flatten(2)
        wired, quick = self.wired(), self.fast_strength * s["fast"] * self.on[1]
        listens, gain, h = torch.exp(listens), torch.exp(gain), old
        for _ in range(CYCLES):
            before = h
            would, keep, heed = (F.linear(h, wired) + self.bias).chunk(3, 1)
            would = would * torch.sigmoid(heed + outer[:, 2] + 1.0) + outer[:, 0] * listens
            would = would.index_add(1, f, torch.bmm(quick, h[:, f, None])[:, :, 0].to(would.dtype))
            move = torch.sigmoid(keep + outer[:, 1] + leak)
            h = (1 - move) * h + move * torch.tanh(gain * (would - threshold))
        values = self.value(h[:, self.at_valuing])
        calm = levels
        levels = self._hold(self._news(s, levels, values[:, 1], reward, hours), hold)
        # what was just active together, changed by how much better than expected it went
        trace = 0.8 * s["trace"] + h[:, f, None] * before[:, None, f]
        # only the news teaches: a level that merely stays high does not, or they ran to their limits
        rate = torch.sigmoid(learns[:, f] - 1.0)[:, :, None]
        change = rate * (levels - calm)[:, :1, None] * trace
        # the nearer its limit, the less a connection still grows
        fast = 0.995 * s["fast"] + change * (1.0 - change.detach().sign() * s["fast"] / LIMIT)
        fast = fast.clamp(-LIMIT, LIMIT)
        # how much later counts against now: serotonin's part is learned, and may be nothing
        spans = torch.softmax(self.patience + self.tilt * (levels[:, 1:2] - 0.5) * 4.0 * self.later, 1)
        logits, worths = self._decide(h, lambda worths: (spans[:, :, None] * worths).sum(1), memory)
        logits = logits.masked_fill(~allowed, -1e9)
        state = {"h": h, "fast": fast, "trace": trace, "levels": levels, "value": values[:, 1].detach(),
                 "lived": s["lived"] + 1.0, **slow, **memory}
        return state, Out(logits, values, worths, guesses)


class Plain(_Net):
    """The same senses, tasks and training; no regions, no chemicals, no connections that change as it lives."""

    def __init__(self, obs, actions, width):
        super().__init__()
        self.cell, self.width = nn.GRUCell(obs + 2, width), width
        self._heads(width, obs, actions)

    def start(self, lives, device):
        return {"h": torch.zeros(lives, self.width, device=device)}

    def forward(self, state, obs, reward, hours, fresh, allowed, chart=None, hold=None):
        h = state["h"] * ~fresh[:, None]
        guesses = self.guessed(h, obs)
        h = self.cell(torch.cat([obs, reward[:, None], hours[:, None] / 8.0], 1), h)
        logits = self.choose(h).masked_fill(~allowed, -1e9)
        return {"h": h}, Out(logits, self.value(h), self.worth(h).view(-1, len(SPANS), self.actions),
                             guesses)


def matched_plain(brain):
    """A plain network with as many connections as the brain has."""
    def size(width):
        return Plain(brain.obs, brain.actions, width).size()
    width = int(math.sqrt(brain.size() / 3))
    while size(width + 1) <= brain.size():
        width += 1
    while size(width) > brain.size():
        width -= 1
    return Plain(brain.obs, brain.actions, width)
