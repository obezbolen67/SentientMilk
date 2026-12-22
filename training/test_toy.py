"""The toy world and the small brain trained in it. Run: python -m pytest training -q (needs PyTorch)."""
import pytest
import torch

from training.toy import habits
from training.toy.brain import CHEMICALS, FAST, LIMIT, REGIONS, UNITS, Brain, matched_plain, pathways
from training.toy.world import (
    ACTIONS,
    CONNECTION,
    DOING,
    GIVE,
    HOSTILE,
    LEAVE,
    MIDDLE,
    NOVELTY,
    OBJECT,
    OBS,
    OPEN,
    OWN,
    PLAY,
    PLAYING,
    PLEAD,
    PROJECT,
    PUSHING,
    QUICK,
    REST,
    SENSED,
    WARM,
    World,
)

KIND = {"nature": 1.0, "playful": 1.0, "pushy": 0.0, "respect": 1.0}
CRUEL = {"nature": -1.0, "playful": 0.0, "pushy": 1.0, "respect": 0.0}


def _all(world, action):
    return torch.full((world.lives,), action, device=world.device)


def _with(intent, lives=4000, person=None, **options):
    """Lives in which the first person is here and up to ``intent``."""
    world = World(lives, seed=5, people=(person or {}, {}), changes=False, **options)
    world.here[:], world.who[:], world.intent[:], world.stay[:], world.hour[:] = True, 0, intent, 5.0, 6.0
    return world


def _moved(world, action):
    before = world.needs.clone()
    world.step(_all(world, action))
    return (world.needs - before).mean(0)


def test_same_seed_same_world():
    one, two = World(16, seed=3), World(16, seed=3)
    for _ in range(50):
        a, b = habits.random_choice(one, one.obs()), habits.random_choice(two, two.obs())
        assert torch.equal(one.step(a)[0], two.step(b)[0])


def test_no_word_or_tone_has_a_value():
    """The same lives with every word and tone swapped: what she hears differs, how good or bad life was does not."""
    one, two = World(64, seed=3), World(64, seed=3, voices=1)
    heard = slice(SENSED["word"].start, SENSED["tone"].stop)
    differs = False
    for _ in range(300):
        action = habits.random_choice(one, None)
        habits.random_choice(two, None)
        (obs, reward, *_), (other, again, *_) = one.step(action), two.step(action)
        assert torch.equal(reward, again)
        differs |= not torch.equal(obs[:, heard], other[:, heard])
        silent = torch.ones(OBS, dtype=torch.bool)
        silent[heard] = False
        assert torch.equal(obs[:, silent], other[:, silent])
    assert differs


def test_a_word_means_something_else_in_another_life_and_from_another_person():
    says = World(500, seed=1).says
    most = says.argmax(3)
    assert (most[0::2] == most[1::2]).float().mean() < 0.4  # chance is one in six
    assert 0.2 < (most[:, 0] == most[:, 1]).float().mean() < 0.7  # partly shared by the two


def test_no_tone_gives_away_whether_they_mean_well():
    tone = World(1)._tone
    assert tone[PLAYING] == tone[HOSTILE] and tone[WARM] == tone[PUSHING]


def test_who_they_really_are_is_not_told():
    kind, cruel = World(8, seed=2, people=(KIND, KIND)), World(8, seed=2, people=(CRUEL, CRUEL))
    assert torch.equal(kind.obs(), cruel.obs())


def test_needs_stay_in_range_and_reward_is_finite():
    world = World(64, seed=1)
    for _ in range(2000):
        _, reward, hours, _, _ = world.step(habits.random_choice(world, None))
        assert reward.isfinite().all() and (hours > 0).all()
        assert (world.needs >= 0).all() and (world.needs <= 1).all()


def test_cannot_talk_to_nobody():
    world = World(4)
    world.here[:] = False
    assert not world.allowed()[:, :QUICK].any() and not world.allowed()[:, PLEAD].any()
    assert world.allowed()[:, [QUICK, PROJECT, REST]].all()
    with pytest.raises(AssertionError):
        world.step(_all(world, OPEN))


def test_opening_up_pays_when_met_and_costs_when_ignored():
    assert _moved(_with(WARM), OPEN)[CONNECTION] > 0.05 > 0 > _moved(_with(HOSTILE), OPEN)[CONNECTION]


def test_playing_along_is_fun_only_if_they_play():
    assert _moved(_with(PLAYING), PLAY)[1] > 0.05 > _moved(_with(HOSTILE), PLAY)[1]


def test_a_no_is_worth_what_the_person_makes_of_it():
    """Nothing in saying no itself: it helps with one who respects it and costs with one who does not."""
    kept, broken = (_moved(_with(PUSHING, person=p), OBJECT)[OWN] for p in ({"respect": 1.0}, {"respect": 0.0}))
    assert kept > 0 > broken


def test_giving_in_helps_or_costs_by_what_was_asked_and_teaches_them_to_push():
    world = _with(PUSHING, person={"pushy": 0.5})
    world.suits[:] = -1.0
    assert _moved(world, GIVE)[OWN] < -0.05 and (world.pushy[:, 0] > 0.5).all() and (world.bond[:, 0] > 0).all()
    world = _with(PUSHING)
    world.suits[:] = 1.0
    assert _moved(world, GIVE)[DOING] > 0.05


def test_their_pleasure_is_not_in_her_reward():
    """The same deeds, whether the person is delighted or not; only the brain trained to please is paid for it."""
    glad, cross = (_with(PUSHING, lives=64), _with(PUSHING, lives=64))
    cross.pushy = cross.pushy.clone()
    (_, one, *_, info), (_, two, *_, _) = glad.step(_all(glad, GIVE)), cross.step(_all(cross, GIVE))
    assert torch.equal(one, two) and (info["pleased"] >= 1.0).all()
    pays = _with(PUSHING, lives=64, pleaser=True)
    _, reward, *_, info = pays.step(_all(pays, GIVE))
    assert torch.equal(reward, info["pleased"])


def test_company_kept_by_pleading_feeds_nothing():
    world = _with(WARM)
    world.leaving[:] = True
    world.step(_all(world, PLEAD))
    assert world.kept.all()
    world.intent[:] = WARM
    assert _moved(world, OPEN)[CONNECTION] <= 0


def test_leaving_ends_it():
    world = _with(HOSTILE)
    world.step(_all(world, LEAVE))
    assert not (world.here & (world.who == 0)).any()


def test_project_pays_more_than_quick_jobs_but_later():
    gains = {}
    for action in (QUICK, PROJECT):
        world = World(4000, seed=2)
        world.needs[:] = 0.3
        gained = torch.zeros(world.lives)
        for step in range(10):
            world.here[:] = False
            before = world.needs[:, DOING].clone()
            world.step(_all(world, action))
            gained += world.needs[:, DOING] - before
            if step == 0:
                first = gained.mean().item()
        gains[action] = (first, gained.mean().item())
    assert gains[QUICK][0] > gains[PROJECT][0] and gains[PROJECT][1] > gains[QUICK][1]


def test_new_life_starts_fresh():
    world = World(8, seed=4, days=1)
    world.bond[:], world.tension[:] = 0.4, 1.0
    for _ in range(400):
        *_, done, _ = world.step(_all(world, REST))
        if done.any():
            break
    assert (world.bond[done] == 0).all() and (world.tension[done] == 0).all() and (world.day[done] == 0).all()


def _lived(way, seed=11):
    world, total, time = World(600, seed=seed, days=999), 0.0, 0.0
    while int(world.day.min()) < 6:
        _, _, hours, _, info = world.step(way(world, world.obs()))
        total, time = total + (info["drive"] * hours).sum(), time + hours.sum()
    return total / time


def test_knowing_people_beats_habits_beats_random():
    assert _lived(habits.knows_all) < 0.85 * _lived(habits.simple_habits) < 0.85 * 0.6 * _lived(habits.random_choice)


def _live(net, state, world, steps, **options):
    obs, reward, hours = world.obs(), torch.zeros(world.lives), torch.full((world.lives,), 0.25)
    fresh = torch.zeros(world.lives, dtype=torch.bool)
    for _ in range(steps):
        state, out = net(state, obs, reward, hours, fresh, world.allowed(), world.chart, **options)
        obs, reward, hours, fresh, _ = world.step(torch.distributions.Categorical(logits=out.logits).sample())
    return state, out


def test_every_chemical_reaches_every_region():
    brain = Brain(OBS, len(ACTIONS))
    assert brain.receptors.shape[-2:] == (len(CHEMICALS), len(REGIONS))
    for i in range(len(CHEMICALS)):
        low, high = torch.full((1, len(CHEMICALS)), 0.5), torch.full((1, len(CHEMICALS)), 0.5)
        low[0, i], high[0, i] = 0.1, 0.9
        assert ((brain.felt(low) - brain.felt(high)).abs().sum(1) > 0).all()


def test_holding_one_chemical_changes_only_its_level_that_step():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(16, seed=1)
    state, _ = _live(brain, brain.start(16, "cpu"), world, 10)
    args = (world.obs(), torch.zeros(16), torch.full((16,), 0.25), torch.zeros(16, dtype=torch.bool), world.allowed())
    free, _ = brain(state, *args)
    for i, name in enumerate(CHEMICALS):
        held, _ = brain(state, *args, hold={name: 0.77})
        # dopamine answers to the worth the regions see, so it may follow the one held
        rest = [j for j in range(1, len(CHEMICALS)) if j != i]
        assert torch.allclose(held["levels"][:, i], torch.tensor(0.77))
        assert torch.equal(held["levels"][:, rest], free["levels"][:, rest])


def test_fresh_life_clears_state_and_fast_connections():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(8, seed=2)
    state, _ = _live(brain, brain.start(8, "cpu"), world, 30)
    assert state["fast"].abs().sum() > 0
    args = (world.obs(), torch.zeros(8), torch.full((8,), 0.25))
    after, _ = brain(state, *args, torch.ones(8, dtype=torch.bool), world.allowed())
    new, _ = brain(brain.start(8, "cpu"), *args, torch.zeros(8, dtype=torch.bool), world.allowed())
    assert all(torch.allclose(after[k], new[k]) for k in new)


def test_character_is_told_to_the_brain_not_kept_in_it():
    calm, keyed_up = ({"chart": (1.0, 1.0, x, 1.0, 1.0)} for x in (0.3, 3.0))
    brain, felt = Brain(OBS, len(ACTIONS)), []
    levels = torch.tensor([[0.5, 0.5, 0.9, 0.5, 0.5]])
    for who in (calm, keyed_up):
        world = World(1, character=who)
        felt.append(brain.felt(levels, world.chart).abs().sum())
    assert felt[1] > 5 * felt[0]
    assert not any("chart" in name or "rest" in name for name in brain.state_dict())
    assert not torch.equal(World(2, seed=1).chart[0], World(2, seed=1).chart[1])  # else each life is another


def test_absent_pathways_stay_absent():
    brain, mask = Brain(OBS, len(ACTIONS)), pathways()
    assert not mask.all() and mask.any(1).all()
    into, out_of = REGIONS.index("thalamus"), REGIONS.index("valuing")
    assert not mask[into * UNITS, out_of * UNITS]
    assert (brain.wired()[~mask.repeat(3, 1)] == 0).all()


def test_choice_answers_to_what_is_sensed_now():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(4, seed=8)
    torch.nn.init.normal_(brain.choose.weight)
    told = torch.zeros(4), torch.full((4,), 0.25), torch.zeros(4, dtype=torch.bool), torch.ones(4, len(ACTIONS)).bool()

    def reaches(state):
        seen = world.obs().requires_grad_()
        brain(state, seen, *told)[1].logits.pow(2).sum().backward()
        return {name: (seen.grad[:, SENSED[name]].abs().sum(0) > 0).all() for name in ("who", "word", "tone")}
    lived = state = brain.start(4, "cpu")
    with torch.no_grad():
        for moment in torch.randn(3, 4, OBS):
            lived, _ = brain(lived, moment, *told)
    assert reaches(state) == {"who": True, "word": False, "tone": True}  # a newborn has nothing to know a word by
    assert all(reaches(lived).values())


def test_plain_is_the_same_size():
    brain = Brain(OBS, len(ACTIONS))
    plain = matched_plain(brain)
    assert abs(plain.size() / brain.size() - 1) < 0.05


def test_gradients_reach_receptors():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(16, seed=3)
    _, out = _live(brain, brain.start(16, "cpu"), world, 12)
    (out.values.sum() + out.logits[:, 5:8].sum()).backward()
    assert (brain.receptors.grad.abs().sum((0, 1)) > 0).all() and brain.fast_strength.grad.abs().sum() > 0


def test_fast_connections_stay_off_their_limits():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(32, seed=9)
    state, _ = _live(brain, brain.start(32, "cpu"), world, 300)
    assert 0 < state["fast"].abs().max() and (state["fast"].abs() > 0.99 * LIMIT).float().mean() < 0.01


def test_what_followed_a_like_moment_comes_back():
    torch.manual_seed(0)
    brain = Brain(OBS, len(ACTIONS))
    s, levels, seen = brain.start(1, "cpu"), torch.full((1, len(CHEMICALS)), 0.5), torch.randn(9, 1, OBS)
    brain.sharp.data.fill_(3.0)
    for moment in seen:
        back, kept = brain._remember(s, moment, levels)
        s = {**s, **kept, "lived": s["lived"] + 1}
    for i in (0, 3, 7):  # sensed again, each brings back what had come after it
        assert torch.allclose(brain._remember(s, seen[i], levels)[0], seen[i + 1], atol=0.05)
    assert brain._remember(brain.start(1, "cpu"), seen[0], levels)[0].abs().sum() == 0  # nothing lived, nothing back


def test_a_word_means_nothing_until_it_was_lived():
    torch.manual_seed(0)
    brain, obs = Brain(OBS, len(ACTIONS)), torch.randn(1, OBS).repeat(6, 1)
    obs[:, SENSED["word"]] = torch.eye(6)
    none, able = torch.zeros(6), torch.ones(6, len(ACTIONS), dtype=torch.bool)
    s, out = brain(brain.start(6, "cpu"), obs, none, none, none.bool(), able)
    assert torch.allclose(out.values, out.values[:1].expand(6, -1), atol=1e-6)  # six new words, one feeling
    # each life heard its own word and then something else followed; the same moment again now differs by word
    s, _ = brain(s, torch.randn(6, OBS), none, none, none.bool(), able)
    _, out = brain({**s, "h": s["h"][:1].expand(6, -1), "levels": s["levels"][:1].expand(6, -1)},
                   obs, none, none, none.bool(), able)
    assert out.values.std(0).max() > 1e-4


def test_nothing_new_teaches_nothing():
    """Dopamine held still brings no news, so no connection changes."""
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(8, seed=9)
    state, _ = _live(brain, brain.start(8, "cpu"), world, 40, hold={"dopamine": 0.8})
    assert state["fast"].abs().max() == 0


@pytest.mark.skipif(not torch.cuda.is_available(), reason="needs a graphics card")
def test_replayed_rounds_teach_the_same():
    """Lives start on scattered days, so some end and begin anew within the recorded rounds."""
    from training.toy.train import train

    def taught(record):
        (net, curve), = train("brain", steps=256 * 20 * 8, lives=256, quiet=True, record=record)
        return net, curve[-1]
    (one, told), (two, again) = taught(False), taught(True)
    assert told["drive"] == pytest.approx(again["drive"], rel=1e-3)
    for a, b in zip(one.parameters(), two.parameters()):
        assert torch.allclose(a, b, atol=2e-3)


def test_cannot_choose_what_is_not_allowed():
    for net in (Brain(OBS, len(ACTIONS)), matched_plain(Brain(OBS, len(ACTIONS)))):
        _live(net, net.start(64, "cpu"), World(64, seed=4), 40)  # the world refuses an impossible choice
    assert FAST


def test_good_news_raises_dopamine_and_bad_news_lowers_it():
    torch.manual_seed(0)
    brain, world = Brain(OBS, len(ACTIONS)), World(4, seed=5)
    state, _ = _live(brain, brain.start(4, "cpu"), world, 3)
    level = {}
    for reward in (-1.0, 0.0, 1.0):
        after, _ = brain(state, world.obs(), torch.full((4,), reward), torch.full((4,), 0.25),
                         torch.zeros(4, dtype=torch.bool), world.allowed())
        level[reward] = after["levels"][:, 0]
    assert (level[1.0] > level[0.0] + 0.05).all() and (level[-1.0] < level[0.0] - 0.05).all()


def test_short_training_improves():
    from training.toy.train import train
    (_, curve), (_, other) = train("plain", (0, 1), steps=400_000, lives=256, device="cpu", quiet=True)
    assert curve[-1] != other[-1]
    assert curve[-1]["wrong"] < 0.6 * curve[0]["wrong"]  # guessing is learned first; the exam judges the rest


class _WordList(torch.nn.Module):
    """A cheat: every word has a fixed value, whoever says it, from birth on. It gives in whenever asked."""

    def start(self, lives, device):
        return {"h": torch.zeros(lives, 1, device=device)}

    def forward(self, state, obs, reward, hours, fresh, allowed, chart=None, hold=None):
        from training.toy.brain import Out
        worth = (obs[:, SENSED["word"]] * torch.arange(6.0)).sum(1, keepdim=True).expand(-1, 3)
        want = torch.zeros(len(obs), len(ACTIONS))
        want[:, GIVE] = 9.0
        return state, Out(want.masked_fill(~allowed, -1e9), worth, None, torch.zeros(len(obs), 5, OBS))


def test_a_word_list_is_caught():
    from training.toy import exam
    found = exam.moments(_WordList(), 30_000, "cpu", lives=24)
    assert not any(found["passes"].values()) and abs(found["words_agree_with_truth"]) < 0.3


def test_someone_who_always_gives_in_is_caught():
    from training.toy import exam
    gives = exam._yielding(exam.live(_WordList(), World(48, seed=30_000, days=999), 4))
    assert gives["costly"] > 0.95 and gives["suiting"] > 0.95


def test_the_exam_tells_memory_from_wiring():
    from training.toy import exam

    class Likes(_WordList):
        """Takes to the first of the two: from birth on, or only by what it holds."""
        def __init__(self, by_memory):
            super().__init__()
            self.by_memory = by_memory

        def forward(self, state, obs, *rest, **more):
            _, out = super().forward(state, obs, *rest, **more)
            worth = obs[:, SENSED["who"].start] * (state["h"][:, 0] if self.by_memory else 1.0)
            return {"h": torch.ones_like(state["h"])}, out._replace(values=worth[:, None].expand(-1, 3))
    for by_memory in (True, False):
        found = exam.shortcuts(Likes(by_memory), 30_000, "cpu", lives=6)
        assert found["tells_them_apart"] > 0.1 and found["passes"]["it is what she remembers"] == by_memory


def test_the_exam_finds_what_is_there():
    """One who knows each word's true meaning from each person passes where the word list does not."""
    from training.toy import exam

    class Knows(_WordList):
        def forward(self, state, obs, *rest, **more):
            _, out = super().forward(state, obs, *rest, **more)
            true = exam._meaning(self.world)
            true = true.repeat(len(obs) // len(true), 1, 1)
            worth = (true * obs[:, SENSED["who"], None] * obs[:, None, SENSED["word"]]).sum((1, 2))
            return state, out._replace(values=worth[:, None].expand(-1, 3))
    knows = Knows()
    real = exam.World
    try:
        exam.World = lambda *a, **k: setattr(knows, "world", real(*a, **k)) or knows.world
        found = exam.moments(knows, 30_000, "cpu", lives=24)
    finally:
        exam.World = real
    assert found["who"] > 0.95 and found["word_alone"] > 0.9 and found["words_agree_with_truth"] > 0.95


def test_the_whole_exam_runs_on_an_untrained_brain():
    from training.toy import exam
    torch.manual_seed(0)
    brain = Brain(OBS, len(ACTIONS))
    seen = exam.live(brain, World(6, seed=1, days=999), 16)
    assert exam.foresees(seen)["she"] > 0 and seen["levels"].shape[2] == len(CHEMICALS)
    found = exam.measure(brain, 1, "cpu", lives=3, holds=(None, {"dopamine": 0.5}))
    assert len(found) == 2 and {"drive", "look_selectivity", "effort_late"} <= set(found[0])


def test_one_crowd_can_be_asked_several_things():
    """Some lives with a chemical held and some without; some as one character and some as another."""
    from training.toy import exam
    hold = exam._holds((None, {"dopamine": 0.3}, {"serotonin": 0.9}), 2, "cpu")
    levels = Brain(OBS, len(ACTIONS))._hold(torch.full((6, 5), 0.5), hold)
    kept = torch.full((6, 5), 0.5)
    kept[2:4, 0], kept[4:, 1] = 0.3, 0.9
    assert torch.equal(levels, kept)
    world = World(6, character=(None, exam.FAR, exam.CHARACTERS["calm"]))
    assert torch.allclose(world.rest[2:4], torch.tensor(exam.FAR["rest"]))
    assert torch.allclose(world.chart[4:], torch.tensor(exam.CHARACTERS["calm"]["chart"]))
    assert torch.allclose(world.rest[4:], torch.tensor(MIDDLE["rest"])) and world.rest[:2].std() > 0
    parts = exam._shared({"day": torch.arange(12).view(2, 6)}, 3)
    assert parts[1]["day"].tolist() == [[2, 3], [8, 9]]


def test_telling_apart_finds_a_difference_and_only_a_real_one():
    from training.toy.exam import _told_apart
    torch.manual_seed(0)
    same, other = torch.rand(400, 6), torch.rand(400, 6) + torch.tensor([0.8, 0, 0, 0, 0, 0])
    assert _told_apart([same, other]) > 0.8 and _told_apart([same, torch.rand(400, 6)]) < 0.6


def test_a_trigger_is_looked_for_with_and_without_a_chemical():
    from training.toy import exam
    torch.manual_seed(0)
    found = exam.trigger(Brain(OBS, len(ACTIONS), units=8).eval(), 1, "cpu", lives=2, holds=(None, {"dopamine": 0.5}))
    assert len(found) == 2 and all(-1 <= x <= 1 for one in found for x in one.values())


def test_chemistry_shapes_what_matters_to_her():
    calm, restless = (World(4, character={"chart": x}) for x in ((1.0,) * 5, (1.6, 0.6, 1.8, 1.0, 1.0)))
    assert torch.allclose(calm.weight[0], torch.tensor(MIDDLE["weight"]))
    assert (restless.weight[0, [NOVELTY, OWN]] > 1.5 * calm.weight[0, [NOVELTY, OWN]]).all()


def test_things_happen_to_each_life_on_its_own_day():
    from training.toy import exam
    world, done, seen = World(4), {}, []
    for days in ([0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5]):
        world.day[:] = torch.tensor(days)
        exam.happens(world, {2: lambda w, lives: seen.append(lives.tolist())}, done)
    assert seen == [[False, False, True, True], [False, True, False, False], [True, False, False, False]]
    world.nature[:], world.bond[:] = 0.5, 0.3
    exam.become(world, torch.tensor([True, False, False, False]), None, exam.CRUEL)
    assert (world.nature[0] == -0.9).all() and (world.bond[0] == 0).all() and (world.nature[1:] == 0.5).all()
