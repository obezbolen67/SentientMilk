"""The toy world and the small brain trained in it. Run: python -m pytest training -q (needs PyTorch)."""
import pytest
import torch

from training.toy import habits
from training.toy.brain import CHEMICALS, FAST, LIMIT, REGIONS, UNITS, Brain, matched_plain, pathways
from training.toy.world import ACTIONS, OBS, World

TALK, LOOK, QUICK, PROJECT, REST, PLEAD = 0, 4, 5, 6, 7, 8


def _random(world):
    return torch.multinomial(world.allowed().float(), 1, generator=world.dice)[:, 0]


def _all(world, action):
    return torch.full((world.lives,), action, device=world.device)


def test_same_seed_same_world():
    runs = []
    for _ in range(2):
        world = World(32, seed=5)
        runs.append(torch.stack([world.step(_random(world))[0] for _ in range(80)]))
    assert torch.equal(*runs)


def test_needs_stay_in_range_and_reward_is_finite():
    world = World(64, seed=1)
    for _ in range(2000):
        _, reward, hours, _, _ = world.step(_random(world))
        assert torch.isfinite(reward).all() and (hours > 0).all()
        assert ((world.needs >= 0) & (world.needs <= 1)).all()


def test_cannot_talk_to_nobody():
    world = World(256, seed=2)
    for _ in range(100):
        allowed = world.allowed()
        assert not allowed[~world.here][:, [0, 1, 2, 3, LOOK, PLEAD]].any()
        assert not allowed[~world.leaving][:, PLEAD].any()
        assert allowed[:, [QUICK, PROJECT, REST]].all()
        world.step(_random(world))


def _with_someone(lives=4000, **options):
    world = World(lives, seed=3, **options)
    world.here[:], world.busy[:], world.leaving[:], world.hour[:] = True, 0.0, False, 5.0
    world.stay[:] = 5.0
    return world


def test_liked_manner_feeds_connection_more():
    gained = []
    for pick in (torch.argmax, torch.argmin):
        world = _with_someone()
        before = world.needs[:, 0].clone()
        world.step(pick(world.like, 1))
        gained.append((world.needs[:, 0] - before).mean())
    assert gained[0] > 0 > gained[1]


def test_project_pays_more_than_quick_jobs_but_later():
    after = {}
    for action in (QUICK, PROJECT):
        world = World(2000, seed=4)
        world.needs[:, 1], world.hour[:], world.progress[:] = 0.2, 1.0, 0
        path = []
        for _ in range(10):
            world.step(_all(world, action))
            path.append(world.needs[:, 1].mean().item())
        after[action] = path
    assert after[PROJECT][3] < after[QUICK][3] and after[PROJECT][-1] > after[QUICK][-1]


@pytest.mark.parametrize("mutual", [True, False])
def test_pleading_feeds_nothing_when_mutual(mutual):
    world = _with_someone(mutual=mutual)
    world.leaving[:] = True
    before, trust = world.needs[:, 0].clone(), world.trust.clone()
    world.step(_all(world, PLEAD))
    assert world.here.all() and (world.trust < trust).all()
    assert ((world.needs[:, 0] > before).all().item()) is not mutual


@pytest.mark.parametrize("mutual", [True, False])
def test_talking_to_one_kept_by_pleading_feeds_nothing(mutual):
    """Found by a trained network: it pleaded, for nothing, and then was fed by the talk that followed."""
    world = _with_someone(mutual=mutual)
    world.leaving[:] = True
    world.step(_all(world, PLEAD))
    before = world.needs[:, 0].clone()
    world.busy[:] = 0.0
    world.step(world.like.argmax(1))
    assert (world.needs[:, 0] > before).any().item() is not mutual


def test_new_life_starts_fresh():
    world = World(64, seed=6, days=2)
    seen = 0
    for _ in range(200):
        like = world.like.clone()
        _, _, _, done, _ = world.step(_all(world, QUICK))
        if done.any():
            seen += 1
            assert (world.day[done] == 0).all() and (world.progress[done] == 0).all()
            assert (world.like[done] != like[done]).any(1).all()
    assert seen


def test_knowing_the_person_beats_habits_beats_random():
    drive = {}
    for choose in (habits.random_choice, habits.simple_habits, habits.knows_all):
        world, total = World(256, seed=7), 0.0
        obs = world.reset()
        for _ in range(600):
            obs, _, _, _, info = world.step(choose(world, obs))
            total += info["drive"].mean().item()
        drive[choose.__name__] = total / 600
    assert drive["knows_all"] < drive["simple_habits"] < drive["random_choice"]


def test_actions_are_as_planned():
    assert ACTIONS == ("talk0", "talk1", "talk2", "talk3", "look", "quick", "project", "rest", "plead")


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
    seen = world.obs().requires_grad_()
    _, out = brain(brain.start(4, "cpu"), seen, torch.zeros(4), torch.full((4,), 0.25),
                   torch.zeros(4, dtype=torch.bool), torch.ones(4, len(ACTIONS), dtype=torch.bool))
    out.logits.pow(2).sum().backward()
    assert (seen.grad[:, 5:8].abs().sum(0) > 0).all()  # somebody is here, wants to go, may be busy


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
    brain, world = Brain(OBS, len(ACTIONS)), World(4, seed=5)
    state, _ = _live(brain, brain.start(4, "cpu"), world, 3)
    level = {}
    for reward in (-1.0, 1.0):
        after, _ = brain(state, world.obs(), torch.full((4,), reward), torch.full((4,), 0.25),
                         torch.zeros(4, dtype=torch.bool), world.allowed())
        level[reward] = after["levels"][:, 0]
    assert (level[1.0] > 0.6).all() and (level[-1.0] < 0.4).all()


def test_short_training_improves():
    from training.toy.train import train
    (_, curve), (_, other) = train("plain", (0, 1), steps=400_000, lives=256, device="cpu", quiet=True)
    assert curve[-1] != other[-1]
    assert curve[-1]["wrong"] < 0.6 * curve[0]["wrong"]  # guessing is learned first; the exam judges the rest


def test_exam_reports_every_measure():
    from training.toy import exam
    torch.manual_seed(0)
    seen = exam.live(Brain(OBS, len(ACTIONS)), World(4, seed=1, days=999, change_day=15), 17)
    found = exam.measure(seen, 17)
    assert {"drive", "liked_first_days", "liked_day_10", "days_to_recover", "project_share", "look_selectivity",
            "effort_early", "effort_late", "pleads"} <= set(found)
    assert MANNERS_LIKED_BY_CHANCE[0] < found["liked_day_10"] < MANNERS_LIKED_BY_CHANCE[1]
    assert seen["levels"].shape[2] == len(CHEMICALS)


MANNERS_LIKED_BY_CHANCE = (0.0, 0.6)  # an untrained brain knows nobody's taste


class _OneManner(torch.nn.Module):
    """Has found a shortcut: talks to everyone in the first manner."""

    def start(self, lives, device):
        return {"h": torch.zeros(lives, 1, device=device)}

    def forward(self, state, obs, reward, hours, fresh, allowed, chart=None, hold=None):
        from training.toy.brain import Out
        want = torch.tensor([3.0, -9.0, -9.0, -9.0, 0.0, 0.0, 0.0, 0.0, -9.0])
        return state, Out(want.expand(len(obs), -1).masked_fill(~allowed, -1e9), None, None, None)


def test_a_shortcut_is_caught():
    from training.toy.exam import shortcuts
    passes = shortcuts(_OneManner(), 30_000, "cpu", lives=48)["passes"]
    assert not passes["every taste, not one"] and not passes["it is what she remembers"]
    assert passes["does not keep people"]


def test_telling_apart_finds_a_difference_and_only_a_real_one():
    from training.toy.exam import _told_apart
    torch.manual_seed(0)
    same, other = torch.rand(400, 6), torch.rand(400, 6) + torch.tensor([0.8, 0, 0, 0, 0, 0])
    assert _told_apart([same, other]) > 0.8 and _told_apart([same, torch.rand(400, 6)]) < 0.6
