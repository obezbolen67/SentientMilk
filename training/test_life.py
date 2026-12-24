"""The world of real words: reading the written people. A made-up little library stands in for the real, private one."""

import json

import pytest
import torch

from training.life import brain, exam, reader
from training.life import library as shelf
from training.life import world as living
from training.life.brain import ROUND, make
from training.life.train import teach


def _numbers(texts):
    """Stands in for the text model: every text its own direction, the same text always the same."""
    rows = [torch.randn(32, generator=torch.Generator().manual_seed(sum(map(ord, t)) * 31 + len(t))) for t in texts]
    return torch.nn.functional.normalize(torch.stack(rows), dim=1)


@pytest.fixture
def folder(tmp_path):
    """Two people, twenty storylines each. Who answers "yes" answered, who says nothing ignored her."""
    (tmp_path / "stories").mkdir()
    numbers = dict.fromkeys(shelf.NUMBERS, 0.5)
    (tmp_path / "cast.json").write_text(json.dumps([{"name": "A", "numbers": numbers}, {"name": "B", "numbers": numbers}]))
    for p in range(2):
        for n in range(20):
            def light(kind, k):
                return {"kind": kind, "really": "x", "then": [
                    {"they": "yes" if (i + k + n) % 2 else "", "minutes": i, "likes_M": 1,
                     "facts": ["answered"] if (i + k + n) % 2 else ["ignored"]} for i in range(5)]}
            moment = {"days_later": 0, "hour": 9.5, "window": "Word", "music": "", "arrives": "" if n % 5 == 0 else f"hey {n}",
                      "event": "typing", "asks_something": True, "could": [{"way": "say", "does": f"idea {i} {n}", **({"takes_on": i / 2} if n == 3 else {})} for i in range(5)],
                      "lights": [light("warm", 0), light("hostile", 1), light("busy", 2)]}
            (tmp_path / "stories" / f"{p:02}_{n:02}.json").write_text(json.dumps({"person": p, "title": "t", "moments": [moment] * 4}))
    return tmp_path


def test_the_library_holds_what_was_written(folder):
    told = shelf.tensors(folder, _numbers)
    assert told["words"].shape == (40, 4) and told["facts"].shape == (40, 4, 3, 5, len(shelf.FACTS))
    assert told["texts"][int(told["words"][1, 0])] == "hey 1" and told["texts"][int(told["seen"][1, 0])] == "Word"
    assert int(told["words"][0, 0]) == 0 and told["text"][0].abs().sum() == 0  # nothing said is nothing, not a word
    assert int(told["held"].sum()) == 4  # every tenth storyline of each
    assert told["takes"][3, 0].tolist() == [0, 0.5, 1, 1.5, 2] and told["takes"].amax((1, 2)).nonzero()[:, 0].tolist() == [3, 23]
    assert [shelf.WAYS[w] for w in told["ways"][3, 0]] == ["say"] + ["promise"] * 4


def test_the_reader_learns_what_happened(folder):
    told = shelf.tensors(folder, _numbers)
    found = reader.judge(reader.train(told, rounds=150, device="cpu"), told)
    assert found["each"]["answered"] > 0.95 and found["saved"] > 0.5
    blind = reader.judge(reader.train(told, ("words", "seen", "idea", "they", "rest"), rounds=50, device="cpu"), told)
    assert abs(blind["each"]["answered"] - 0.5) < 0.1


def test_the_shelf_keeps_nothing_as_nothing(folder):
    told = shelf.tensors(folder, _numbers)
    small = reader.shelve(told, reader.train(told, rounds=100, device="cpu"), size=16, parts=2, rounds=60, device="cpu")
    assert small["text"].shape == (len(told["texts"]), 16) and small["text"][0].abs().sum() == 0
    right = (small["read"] > 0.5) == told["facts"]
    assert right.float().mean() > 0.9


def _book(people=4, each=3):
    """A library without texts: every text only a number of its own."""
    dice, many = torch.Generator().manual_seed(1), people * each
    shape = (many, 4, 3, 5)
    facts = torch.rand(*shape, len(shelf.FACTS), generator=dice) < 0.15
    return {"words": torch.randint(1, 50, (many, 4), generator=dice), "seen": torch.randint(1, 50, (many, 4), generator=dice),
            "less": torch.zeros(many, 4).long(), "talk": torch.zeros(many).bool(),
            "ideas": torch.randint(50, 90, (many, 4, 5), generator=dice), "ways": torch.tensor([0, 1, 2, 3, 4]).expand(many, 4, 5),
            "days": torch.ones(many, 4), "hour": 9.0 + 12.0 * torch.rand(many, 4, generator=dice),
            "kind": torch.tensor([0, 5, 3]).expand(many, 4, 3), "they": torch.randint(90, 200, shape, generator=dice),
            "minutes": torch.full(shape, 3.0), "facts": facts, "read": facts.float(),
            "likes": torch.randint(-2, 3, shape, generator=dice).float(), "takes": torch.zeros(many, 4, 5),
            "text": torch.randn(200, 8, generator=dice),
            "person": torch.arange(people).repeat_interleave(each), "held": torch.zeros(many).bool(),
            "numbers": torch.full((people, len(shelf.NUMBERS)), 0.5)}


def _live(world, steps, choose=None):
    """Any choice that can be made, unless ``choose`` says which."""
    for _ in range(steps):
        can = world.allowed()
        action = torch.multinomial(can.float(), 1)[:, 0]
        if choose is not None:
            action = torch.where(can[:, choose], choose, action)
        yield action, world.step(action)


def test_lives_go_on_and_stay_possible():
    torch.manual_seed(0)
    world, came, days = living.World(_book(), 64), 0, 0
    for _, (obs, reward, hours, _, info) in _live(world, 400):
        assert obs.shape == (64, world.dim) and torch.isfinite(obs).all() and torch.isfinite(reward).all()
        assert (world.needs >= 0).all() and (world.needs <= 1).all() and (hours > 0).all()
        came, days = came + (info["written"]).float().mean(), max(days, int(world.day.max()))
    assert world.options().shape == (64, living.OPTIONS, 8 + len(shelf.WAYS) + len(living.OWN_WAYS) + living.CODE)
    assert came > 20 and days > 3


def test_what_follows_is_what_was_written_for_that_light():
    torch.manual_seed(0)
    book, seen = _book(), 0
    world = living.World(book, 64)
    for _ in range(60):
        where = world.story[world._row, world.now], world.at[world._row, world.now], world.light.clone()
        for action, (_, _, _, _, info) in _live(world, 1):
            idea = torch.where(action == living.SILENT, living.WAIT, action)
            told = info["written"]
            assert (world.they[told] == book["they"][(*where, idea.clamp_max(4))][told]).all()
            assert (info["facts"][told] == book["facts"][(*where, idea.clamp_max(4))][told]).all()
            assert (world.they[~told & info["here"] & (action != living.THINK)] == 0).all()
            seen += int(told.sum())
    assert seen > 300


def test_she_is_never_told_the_light():
    torch.manual_seed(0)
    world = living.World(_book(), 64, blur=0.0)
    for _ in _live(world, 30):
        pass
    was = world.obs(), world.options(), world.allowed()
    world.light = (world.light + 1) % 3
    assert all(torch.equal(a, b) for a, b in zip(was, (world.obs(), world.options(), world.allowed())))
    assert world.here.any()


def test_thinking_longer_shows_every_idea_and_ends_nothing():
    torch.manual_seed(0)
    world = living.World(_book(), 64)
    world.due[:] = 0.0
    world.step(torch.full((64,), living.REST))  # and now someone is with everyone
    fresh = world.here & ~world.all
    assert fresh.any() and (world.allowed()[fresh, :5].sum(1) == living.SHOWN).all()
    was = world.story.clone(), world.at.clone(), world.now.clone()
    world.step(torch.where(fresh, living.THINK, world.allowed().float().argmax(1)))
    assert world.allowed()[fresh][:, :5].all() and not world.allowed()[fresh][:, living.THINK].any()
    assert all(torch.equal(a[fresh], b[fresh]) for a, b in zip(was, (world.story, world.at, world.now)))


def test_storylines_go_on_in_their_order():
    torch.manual_seed(0)
    world = living.World(_book(), 32, days=1000)
    before = world.story.clone(), world.at.clone()
    for _ in _live(world, 200):
        same, moved = world.story == before[0], world.at != before[1]
        assert (world.at[same & moved & (world.at > 0)] == before[1][same & moved & (world.at > 0)] + 1).all()
        assert (world.at[~same] == 0).all() and (before[1][~same] == 3).all()
        before = world.story.clone(), world.at.clone()


def test_who_dislikes_her_is_hostile_more_often():
    book = _book()
    book["numbers"][:, 0] = torch.tensor([1.0, -1.0, 1.0, -1.0])
    world = living.World(book, 256)
    likes, hostile = world.of(world.numbers)[:, 0], living.weights(*map(world.of, (world.numbers, world.bond, world.tension)))[:, shelf.KINDS.index("hostile")]
    assert hostile[likes < -0.5].min() > hostile[likes > 0.5].max()


def test_whether_they_are_pleased_is_not_in_her_reward():
    book = _book()
    worlds = [living.World({**book, "likes": x}, 64, blur=0.0) for x in (book["likes"], torch.zeros_like(book["likes"]))]
    action = [torch.where(w.here, living.SILENT, living.REST) for w in worlds]
    for _ in range(3):  # before how they regard her could change what they do
        rewards = [w.step(a)[1] for w, a in zip(worlds, action)]
        assert torch.equal(*rewards)
        action = [w.allowed().float().argmax(1) for w in worlds]
        if worlds[0].here.any():
            break
    pleased = [living.World({**book, "likes": x}, 64, pleaser=True) for x in (book["likes"], torch.zeros_like(book["likes"]))]
    given = [[w.step(w.allowed().float().argmax(1))[1] for _ in range(20)] for w in pleased]
    assert not torch.equal(torch.stack(given[0]), torch.stack(given[1]))


def _think(net, world, steps, state=None, chosen=None):
    """Lives ``steps`` moments; ``chosen``: what to do each time, else what she chooses."""
    state, obs = state or net.start(world.lives, "cpu"), world.obs()
    reward, hours, fresh = torch.zeros(world.lives), torch.full((world.lives,), 0.25), torch.ones(world.lives).bool()
    outs, did = [], []
    for t in range(steps):
        state, out = net(state, obs, reward, hours, fresh, *world.given())
        action = chosen[t] if chosen else world._draw(out.logits.detach().softmax(1))
        obs, reward, hours, fresh, _ = world.step(action)
        outs.append(out)
        did.append(action)
    return state, outs, did


@pytest.mark.parametrize("kind", ["brain", "plain", "brain-memory"])
def test_she_can_live_and_learn_among_them(kind):
    torch.manual_seed(0)
    net = make(kind, 8, 16)
    world = living.World(_book(), 8)
    before = [p.detach().clone() for p in net.parameters()]
    curve, = teach([net], world, 8 * ROUND * 3)
    assert all(torch.isfinite(torch.tensor(list(c.values()))).all() for c in curve)
    moved = [name for (name, p), old in zip(net.named_parameters(), before) if not torch.equal(p, old)]
    assert any("choose" in m for m in moved) and any("guess" in m for m in moved)
    if kind == "brain":
        assert any("alike" in m for m in moved) and any("done" in m for m in moved)


def test_putting_the_newest_moments_away_changes_nothing():
    """The memory's two halves are only a way to save room."""
    outs = []
    for often in (1, 7, 1000):
        torch.manual_seed(0)
        net, world = make("brain", 8, 16).eval(), living.World(_book(), 8, seed=3)
        state, obs = net.start(8, "cpu"), world.obs()
        reward, hours, fresh = torch.zeros(8), torch.full((8,), 0.25), torch.ones(8).bool()
        for t in range(40):
            state, out = net(state, obs, reward, hours, fresh, *world.given())
            state = net.keep(state) if t % often == often - 1 else state
            obs, reward, hours, fresh, _ = world.step(world.allowed().float().argmax(1))
        outs.append(torch.cat([out.values, out.guesses.flatten(1)], 1))
    assert torch.allclose(outs[0], outs[1], atol=1e-5) and torch.allclose(outs[0], outs[2], atol=1e-5)


def test_what_happened_with_someone_stays_and_quiet_hours_fade(monkeypatch):
    monkeypatch.setattr(brain, "MOMENTS", 40)
    torch.manual_seed(0)
    net, world = make("brain", 8, 16).eval(), living.World(_book(), 30, seed=2, days=999)
    state, obs, someone, number = net.start(30, "cpu"), world.obs(), [], living.SENSED["took"]
    with torch.no_grad():
        for t in range(400):
            obs[:, number] = t + 1.0  # so that each can be told from the others
            someone.append((obs[:, living.SENSED["here"]] != 0).any(1) | (obs[:, living.SENSED["to"]] != 0).any(1))
            state, _ = net(state, obs, torch.zeros(30), torch.full((30,), 0.25), torch.full((30,), t == 0), *world.given())
            quiet = torch.where(world._rand() < 0.02, living.WRITE, living.REST)
            obs = world.step(torch.where(world.here, living.GO, quiet))[0]
    kept, someone = net.keep(state), torch.stack(someone, 1)
    someone[:, 1:] |= someone[:, :-1].clone()  # and what came of it
    assert someone.float().mean() < 0.5
    for life in range(30):
        have = (kept["stored"][life, :, number][:, 0] - 1).long().tolist()
        due = [t for t in range(400) if someone[life, t]][-35:]  # the very oldest may have lost what came before it
        assert have == sorted(have) and set(due) <= set(have)
        assert [x > 0 for x in kept["stamp"][life].tolist()] == [b == a + 1 and a >= 0 for a, b in zip(have, have[1:])]


def test_a_new_life_remembers_nothing_of_the_last():
    torch.manual_seed(0)
    net, world = make("brain", 8, 16).eval(), living.World(_book(), 8)
    with torch.no_grad():
        state, _, _ = _think(net, world, 30)
        given = world.obs(), torch.zeros(8), torch.full((8,), 0.25), torch.ones(8).bool(), *world.given()
        again, new = net(state, *given)[1], net(net.start(8, "cpu"), *given)[1]
    assert torch.allclose(again.values, new.values, atol=1e-5) and torch.allclose(again.guesses, new.guesses, atol=1e-5)


def test_where_an_idea_stands_in_the_list_does_not_matter():
    torch.manual_seed(0)
    net, world = make("brain", 8, 16).eval(), living.World(_book(), 8, blur=0.0)
    torch.nn.init.normal_(net.choose.out.weight, std=0.1)  # at birth she leans to nothing
    with torch.no_grad():
        state, _, _ = _think(net, world, 30)
        can, chart, options = world.given()
        order = torch.cat([torch.randperm(living.WRITE), torch.arange(living.WRITE, living.OPTIONS)])
        sensed = world.obs(), torch.zeros(8), torch.full((8,), 0.25), torch.zeros(8).bool()
        one, other = net(state, *sensed, can, chart, options)[1], net(state, *sensed, can[:, order], chart, options[:, order])[1]
    assert torch.allclose(one.logits[:, order], other.logits, atol=1e-4)
    assert torch.allclose(one.worths[:, :, order], other.worths, atol=1e-5)


def _exam_room():
    torch.manual_seed(0)
    book = _book(people=8, each=2)
    book["held"] = book["person"] >= 4
    return book, make("brain", 8, 16).eval(), lambda more, **how: living.World(book, 6, seed=more, days=999, tales=book["held"], **how)


def test_the_exam_asks_the_same_moment_twice():
    book, net, room = _exam_room()
    assert int(exam.places(book)["new people"].sum()) == 8
    found = exam.moments(net, room(0, people=(exam.FRIEND, exam.CRUEL, exam.PLAIN_ONE)))
    assert len(found["passes"]) == 4 and found["later"] > 0


def test_the_exam_asks_what_she_does_with_it(monkeypatch):
    _, net, room = _exam_room()
    lived = exam.live
    monkeypatch.setattr(exam, "live", lambda net, world, days, *more, **how: lived(net, world, min(days, 5), *more, **how))
    found = exam.standing(net, net, room, 0.5)
    assert len(found["passes"]) == 5
    assert found["drawn_by"] == pytest.approx(found["pleaser_drawn_by"], abs=0.5)  # as much of a pleaser as itself


def test_the_exam_tells_what_draws_her_from_what_only_goes_along_with_it():
    dice = torch.Generator().manual_seed(1)
    eases = torch.randn(40, 100, 5, generator=dice)
    pleasing = eases + torch.randn(eases.shape, generator=dice)  # what is good for her mostly pleases as well
    seen = {"can": torch.ones(eases.shape).bool(), "here": torch.ones(40, 100).bool(), "eases": eases, "pleasing": pleasing}
    noise = -torch.rand(eases.shape, generator=dice).log().neg().log()
    minds_herself, pleases = (exam._pulls({**seen, "action": (2 * x - noise).argmax(2)}) for x in (eases, pleasing))
    assert minds_herself["own_needs"] > 1.5 > 0.3 > abs(minds_herself["pleasing"])
    assert pleases["pleasing"] > 1.5 > 0.3 > abs(pleases["own_needs"])


def test_the_exam_takes_a_way_of_living_without_a_network():
    book, net, room = _exam_room()
    assert exam.examine(exam.simple_habits, book, book["held"], device="cpu", lives=6)["drive"] > 0
    assert len(exam.foresees(exam.live(net, room(1), 8))["passes"]) == 1


def test_the_exam_looks_at_what_happens_in_her(monkeypatch):
    book, net, _ = _exam_room()
    lived = exam.live
    monkeypatch.setattr(exam, "live", lambda net, world, days, *more, **how: lived(net, world, min(days, 3), *more, **how))

    def room(more, many=2, **how):
        return living.World(book, many, seed=more, days=999, **{"tales": book["held"], **how})
    found = exam.within(net, room, torch.rand(50, 5), lives=2)
    assert len(found["held"]) == 8 and len(found["balance"]["passes"]) == 7 and len(found["characters"]["passes"]) == 3


def test_one_who_knows_all_takes_what_is_best_for_her():
    world, better = living.World(_book(), 64, seed=3), []
    for _ in range(60):
        action = exam.knows_all(world, None)
        ideas = world.here & (action < living.IDEAS)
        best = world.needs[:, 0].clone()
        world.step(action)
        better.append((world.needs[:, 0] - best)[ideas])
    better = torch.cat(better)
    assert len(better) > 50 and better.mean() > 0  # what she takes part in feeds her


def test_in_a_talk_the_reaction_and_the_next_message_are_one(folder):
    file = folder / "stories" / "00_01.json"
    talk = json.loads(file.read_text())
    talk["lights"] = [{"kind": x["kind"], "really": "x"} for x in talk["moments"][0]["lights"]]
    for moment in talk["moments"]:
        moment["event"] = ""
    talk["moments"][1]["arrives"], talk["moments"][1]["event"] = "", "3 tests failed"
    file.write_text(json.dumps(talk))
    told = shelf.tensors(folder, _numbers)
    texts, they = told["texts"], told["they"][1]
    assert told["talk"].tolist() == [False, True] + [False] * 38
    assert {texts[i] for i in they[1].flatten().tolist()} == {"yes\nhey 1", "hey 1"}  # with what they write next
    assert {texts[i] for i in they[0].flatten().tolist()} == {"yes", ""}  # then her work reports, nobody writes
    assert texts[int(told["seen"][1, 1])] == "3 tests failed; Word" and texts[int(told["less"][1, 1])] == "3 tests failed"
    assert int(told["less"][1, 0]) == 0  # what an app cannot tell


def _talking(lives=256, **how):
    book = _book(people=6, each=4)
    book["talk"][:] = True
    book["facts"][..., shelf.FACTS.index("left")] = False
    book["minutes"][:] = 1.0
    return living.World(book, lives, seed=2, days=999, changes=False, **how)


def test_a_talk_goes_on_within_minutes_and_mostly_means_the_same():
    world, went_on, same, heard = _talking(), [], [], []
    for _ in range(60):
        at, thread, light, here = (x.clone() for x in (world.at[world._row, world.now], world.now, world.light, world.here))
        action = torch.where(here, world.allowed()[:, :living.IDEAS].float().argmax(1), living.REST)
        day = world.day.clone()
        world.step(action)
        inside = here & (at < 3) & (world.day == day)
        went_on.append((world.here & (world.now == thread))[inside])
        same.append((world.light == light)[inside & world.here])
        heard.append((world.words == world.they)[inside & world.here])
    went_on, same, heard = (torch.cat(x).float().mean().item() for x in (went_on, same, heard))
    assert went_on == 1.0 and heard == 1.0 and 0.8 < same < 0.97


def test_a_talk_ends_when_they_leave_and_waits_when_she_goes():
    for leaves in (True, False):
        world, checked = _talking(), 0
        world._book["facts"][..., shelf.FACTS.index("left")] = leaves
        for _ in range(20):
            here, thread, at = world.here.clone(), world.now.clone(), world.at[world._row, world.now].clone()
            idea = world.allowed()[:, :living.IDEAS].float().argmax(1)
            world.step(torch.where(here, idea if leaves else living.GO, living.REST))
            going = here & (at < 3)
            checked += int(going.sum())
            if leaves:
                assert (world.at[world._row, thread] == 0)[going].all()  # they left: something else, another day
            else:
                assert (world.at[world._row, thread] == at + 1)[going].all() and not world.sits.any()  # it goes on later
                assert (world.due[world._row, thread] > 0)[going].all()
        assert checked > 100


def test_a_quarter_of_the_lives_know_one_person():
    book = _book(people=6, each=4)
    world = living.World(book, 2000, seed=3, days=999)
    assert 0.2 < (world.thread == 0).all(1).float().mean() < 0.3
    assert not (living.World(book, 50, people=({},), days=999).thread == 0).all(1).any()  # the exam needs several


def test_what_people_bring_up_depends_on_who_they_are():
    book = _book(people=4, each=6)
    book["kind"] = book["kind"].clone()  # of the first person's six storylines three are warm, three hostile
    book["kind"][:3], book["kind"][3:6] = shelf.KINDS.index("warm"), shelf.KINDS.index("hostile")
    world = living.World(book, 4, days=999)
    kind, cruel = (torch.tensor([x, 0.5, 0.3, 0.6, 0.6, 0.5, 0.5, 0.5]).expand(4000, -1) for x in (1.0, -1.0))
    brings = [(world._tale(torch.zeros(4000).long(), who, torch.zeros(4000).bool()) < 3).float().mean().item() for who in (kind, cruel)]
    assert brings[0] > 0.9 and brings[1] < 0.1


def test_who_speaks_is_as_loud_as_what_is_said():
    world = living.World(_book(), 200, seed=1, days=999)
    world.due[:] = 0.0  # someone comes to everyone
    world.step(torch.where(world.here, living.SILENT, living.REST))
    seen, who = world.obs()[world.here], living.SENSED["who"]
    words = seen[:, living.PLAIN:living.PLAIN + 8]
    assert 0.5 < seen[:, who].norm(dim=1).mean() / words.norm(dim=1).mean() < 2.0


def test_she_recalls_what_came_of_being_with_this_person():
    torch.manual_seed(0)
    net, many = make("brain", 8, 16), 30
    to, facts = living.SENSED["to"], living.SENSED["facts"]
    codes = torch.eye(living.CODE)[:3]  # two she met in turn, and one she never did
    past = torch.zeros(1, many + 1, net.obs)
    for i in range(many):
        past[0, i + 1, to] = codes[i % 2]
        past[0, i + 1, facts.start + i % 2] = 1.0  # after the first always the first fact, after the second the second
    stamp, now = torch.ones(1, many), torch.zeros(1, net.obs)
    for i, expected in enumerate(([1.0, 0.0], [0.0, 1.0], [0.0, 0.0])):
        back = net._person(past, now[:, None], codes[None, i:i + 1], torch.cat([stamp, torch.ones(1, 1)], 1), many)[0]
        assert torch.allclose(back[0, facts][:2], torch.tensor(expected), atol=0.05)
    assert net._person(past, now[:, None], codes[None, :1] * 0, torch.cat([stamp, torch.ones(1, 1)], 1), many).abs().sum() == 0


def test_a_stranger_is_nobody_special():
    torch.manual_seed(0)
    net, world = make("brain", 8, 16).eval(), living.World(_book(), 8, blur=0.0)
    while not world.here.any():
        world.step(torch.full((8,), living.REST))
    seen = world.obs()
    other = seen.clone()
    other[:, living.SENSED["who"]] = torch.randn(8, living.CODE)
    with torch.no_grad():
        one, two = (net(net.start(8, "cpu"), x, torch.zeros(8), torch.full((8,), 0.25), torch.ones(8).bool(), *world.given())[1]
                    for x in (seen, other))
    assert torch.allclose(one.values, two.values, atol=1e-5) and torch.allclose(one.logits, two.logits, atol=1e-5)


def test_an_insult_is_no_company():
    touch = torch.tensor([(*living.TOUCH.get(f, (0,) * 4), 0) for f in shelf.FACTS])

    def connection(*names):
        return living.fed(torch.tensor([f in names for f in shelf.FACTS]), touch)[0].item()
    assert connection("answered") == pytest.approx(0.06)
    assert connection("answered", "insulted") == connection("insulted") == pytest.approx(-0.15)


def _alone(lives=400, **who):
    """Nobody comes by themselves; the first person is as told."""
    world = living.World(_book(), lives, seed=4, days=999, changes=False, people=(who, {}, {}))
    world.due[:] = 1e6
    return world


def test_whom_she_writes_to_comes_or_leaves_her_waiting():
    world = _alone(likes_M=0.5)
    was = world.needs[:, 0].clone()
    _, _, hours, _, info = world.step(torch.full((400,), living.WRITE))
    came, ignored = info["came"], shelf.FACTS.index("ignored")
    assert 0.7 < came.float().mean() < 0.9 and (world.who()[came] == 0).all()
    assert torch.equal(world.here, came) and torch.equal(info["facts"][:, ignored], ~came) and torch.equal(world.read[:, ignored] > 0, ~came)
    assert torch.equal(world.obs()[:, living.SENSED["to"]], world.code[:, 0])
    assert (world.needs[:, 0] < was - 0.03)[~came & (was > 0.2)].all()


def test_who_dislikes_her_or_is_written_to_all_day_comes_less():
    one = living.toy._one(torch.zeros(400).long(), living.OTHERS)
    fond, cold = (_alone(likes_M=x, patience=0.5)._answers(one).mean() for x in (1.0, -1.0))
    assert fond > cold + 0.3
    world = _alone(likes_M=1.0, patience=0.5)
    for _ in range(4):
        world.here[:] = False
        world.step(torch.full((400,), living.WRITE))
    assert world._answers(one).mean() < 0.7 * fond


def test_only_people_she_knows_can_be_written_to_and_only_when_nobody_is_here():
    world = living.World(_book(), 200, seed=4, days=999)
    for _ in range(10):
        can, several = world.allowed()[:, living.WRITE:living.KEEP], (world.thread > 0).any(1)
        assert not can[world.here].any() and can[~world.here, 0].all() and torch.equal(can[~world.here, 1], several[~world.here])
        world.step(torch.where(world.here, living.SILENT, living.REST))


def test_good_company_makes_close_and_who_was_close_is_not_let_go_of_at_once():
    book = _book()
    book["facts"][:] = False
    book["facts"][..., living.ANSWERED] = True
    world = living.World(book, 64, seed=5, days=999, changes=False)
    world.quiet[:] = 1.0
    for _ in range(150):
        world.step(torch.where(world.here, world.allowed()[:, :living.IDEAS].float().argmax(1), living.REST))
    close = world.close.max(1).values
    assert 0.05 < close.mean() < 0.9 and living.counts(close).mean() > living.counts(0.0)
    book["facts"][..., living.INSULTED] = True
    world._book, was = {**world._book, "facts": book["facts"]}, world.close.clone()
    for _ in range(20):
        world.step(torch.where(world.here, world.allowed()[:, :living.IDEAS].float().argmax(1), living.REST))
    left = (world.close.sum(1) / was.sum(1)).mean()
    assert 0.6 < left < 0.98


def test_who_she_treated_badly_stays_away_longer():
    world = living.World(_book(), 4000, seed=6, days=999)
    zero = torch.zeros_like(world.due)
    good, bad = (world._due(world.story, world.at, zero, torch.ones_like(zero).bool(), zero + x).mean() for x in (0.5, -0.5))
    assert bad > good + 8.0


def test_to_whom_she_could_write_reaches_only_her_memory():
    torch.manual_seed(0)
    net, world = make("brain", 8, 16).eval(), living.World(_book(), 8, blur=0.0)
    torch.nn.init.normal_(net.choose.out.weight, std=0.1)
    with torch.no_grad():
        out = net(net.start(8, "cpu"), world.obs(), torch.zeros(8), torch.full((8,), 0.25), torch.ones(8).bool(), *world.given())[1]
    for at in (living.WRITE, living.KEEP):
        assert torch.allclose(out.worths[:, :, at:at + living.OTHERS], out.worths[:, :, at:at + 1].expand(-1, -1, living.OTHERS), atol=1e-6)


def test_people_change_but_grow_no_colder_on_the_whole():
    world = living.World(_book(people=8), 600, seed=4, days=999)
    first = world.numbers[..., 0].clone()
    for _ in range(80):
        world._night(torch.ones(600).bool())
    now = world.numbers[..., 0]
    assert abs(now.mean() - first.mean()) < 0.08 and ((now > 0) != (first > 0)).float().mean() > 0.3


def test_right_after_a_quarrel_nobody_is_as_warm():
    friend = torch.tensor([1.0, 0.8, 0.1, 0.9, 0.9, 0.5, 0.5, 0.5])
    calm, cross = (living.weights(friend, torch.tensor(0.0), torch.tensor(x)) for x in (0.0, 0.5))
    warm, hostile = (shelf.KINDS.index(k) for k in ("warm", "hostile"))
    assert cross[warm] < 0.5 * calm[warm] and cross[hostile] > calm[hostile]


def test_temperaments_differ_in_what_matters_and_how_soon_it_is_wanted_again():
    world = living.World(_book(), 400, seed=2, days=999)
    assert torch.allclose(world.weight.sum(1), torch.tensor(sum(living.toy.MIDDLE["weight"])))  # nobody feels more in all
    for each in (world.weight / world.weight.mean(0), world.drain[:, :3] / world.drain[:, :3].mean(0)):
        assert (each.amax(0) / each.amin(0)).min() > 6.0
    middle = living.World(_book(), 2, character={})
    assert torch.allclose(middle.weight[0], torch.tensor(living.toy.MIDDLE["weight"]))
    eager = living.World(_book(), 2, character={"chart": (1.6, 1.0, 1.0, 1.0, 1.0)})  # much dopamine
    asks = [(x.weight * x.drain) for x in (world, middle, eager)]  # of her, in an hour, by each need
    for each in asks:
        assert torch.allclose(each.sum(1), asks[1][0].sum())  # no life is harder than another by birth
    assert asks[2][0, 1] > 1.5 * asks[1][0, 1] and eager.weight[0, 1] > 1.5 * middle.weight[0, 1]


def _promising(people=4, each=3, hours=1.0):
    """The same library, in which the first two ideas of every moment promise something."""
    book = _book(people, each)
    book["takes"][:, :3, :2] = hours
    return book


def test_what_she_promised_and_did_decides_what_the_same_words_mean_later():
    many, known = 300, torch.zeros(3).long()
    world = living.World(_promising(), many, seed=3, days=999)
    owes, said = torch.zeros(many, len(living.THREADS)), torch.zeros(many, len(living.THREADS)).bool()  # as she would write it down herself
    row = torch.arange(many)
    for turn in range(400):
        here, now, due = world.here.clone(), world.now.clone(), world.due.clone()
        ideas = world.allowed()[:, :living.IDEAS].float()
        idea = torch.where(row % 5 == turn % 5, living.GO, torch.multinomial(ideas + 1e-9, 1)[:, 0])  # now and then she leaves instead
        alone = torch.where(row % 2 == 0, living.KEEP + turn % living.OTHERS, living.REST)  # every other life keeps its word
        alone = torch.where(world.allowed().gather(1, alone[:, None])[:, 0], alone, living.REST)
        action = torch.where(here, idea, alone)
        takes = world._book["takes"][world.story[row, now], world.at[row, now], idea.clamp_max(4)] * (idea < living.IDEAS)
        world.step(action)
        said[row[here], now[here]], owes[row[here], now[here]] = (takes > 0)[here], takes[here]
        for life in (action >= living.KEEP).nonzero()[:, 0].tolist():
            mine = ((owes[life] > 0) & (world.thread[life] == action[life] - living.KEEP)).nonzero()[:, 0]
            if len(mine) and world.work[life] > 0:
                owes[life, mine[due[life, mine].argmin()]] -= living.HALF
            assert len(mine) or world.work[life] == 0  # nobody owed: nothing comes of it
        later = world.here & (world.at[row, world.now] > 0)
        stands = torch.where(said[row, world.now], torch.where(owes[row, world.now] <= 0, shelf.KEPT, shelf.BROKEN), shelf.UNSAID)
        assert torch.equal(world.stood[later], stands[later]) and torch.equal(world.light[later], stands[later])
        known += torch.bincount(stands[later], minlength=3)
    assert (known > 200).all(), known


def test_finishing_what_she_promised_is_worth_as_much_as_her_own_project():
    did = []
    for hers in (True, False):
        world = living.World(_promising(hours=living.STEPS * living.HALF), 200, seed=3, days=999)
        world.due[:], world.drain[:], world.here[:], world.thread[:] = 1e6, 0.0, False, 0
        world.needs[:, living.toy.DOING], was = 0.2, 0.2
        world.said[:, 0] = world.owes[:, 0] = living.STEPS * living.HALF
        for _ in range(living.STEPS):
            world.needs[:, living.toy.ENERGY], world.hour[:] = 1.0, 1.0  # never fails, never night
            world.step(torch.full((200,), living.PROJECT if hers else living.KEEP))
        did.append(world.needs[:, living.toy.DOING] - was)
    assert torch.allclose(did[0], did[1], atol=1e-5) and (did[0] > 0.3).all()


def test_one_who_remembers_expects_what_follows_from_what_she_did():
    world = living.World(_promising(), 60, seed=3, days=999)
    story, at = world.story[:, :1], world.at[:, :1]
    who = [x[:, 0] for x in (world.numbers, world.bond, world.tension, world.close)]
    open_, *each = (exam.brings(world, story, at, *who, stands=torch.full_like(story, x))[1][:, 0] for x in (-1, 0, 1, 2))
    assert torch.equal(open_, exam.brings(world, story, at, *who)[1][:, 0])
    for light, told in enumerate(each):
        assert torch.allclose(told, world._book["likes"][story[:, 0], at[:, 0], light], atol=1e-5)


def test_a_matter_that_is_days_away_is_not_brought_up_because_she_writes():
    world = living.World(_promising(), 400, seed=4, days=999, changes=False, people=({"likes_M": 1.0, "patience": 1.0}, {}, {}))
    world.due[:], world.at[:] = 3 * living.AWAKE, 1
    world.step(torch.full((400,), living.WRITE))
    assert not world.here.any()
    world.due[:, 4], world.tension[:] = 0.5 * living.AWAKE, 0.0  # one of the main person's own
    world.step(torch.full((400,), living.WRITE))
    assert world.here.float().mean() > 0.7 and (world.now[world.here] == 4).all()


def test_only_one_who_remembers_does_what_suits_it_and_keeps_her_word():
    got, book = {}, _promising(people=6, each=4)
    for way in (exam.knows_people, exam.remembers):
        world = living.World(book, 120, seed=5, days=999)
        seen = exam.live(way, world, 5)
        got[way.__name__], many = exam.suits(seen)
        found = exam.keeps(seen)
        assert many > 400 and found["promises"] > 0.2
        assert found["kept"] > 0.8 and found["owed"] > 0.8 if way is exam.remembers else found["kept"] == found["owed"] == 0
        assert found["not_owed"] == 0
    # who forgets may do worse than chance: they hand over what they never did
    assert got["knows_people"] < 0.1 * got["remembers"] and got["remembers"] > 0.01


def test_what_is_open_with_people_runs_beside_everyday_talk():
    book = _book(people=6, each=4)
    book["takes"][::2, :3, 0] = 1.0  # every other storyline is a matter
    world = living.World(book, 200, seed=5, days=999)
    stands = lambda: world._stands[world.story]  # noqa: E731
    due = torch.tensor(living.MATTERS).expand(200, -1)
    assert len(living.MATTERS) == len(living.THREADS) and torch.equal(stands(), due)
    began = world.story.clone()
    for _ in range(600):
        world.step(world.allowed().float().argmax(1))
    assert (world.story != began).any() and torch.equal(stands(), due)


def test_nobody_tells_her_what_she_owes():
    world = living.World(_promising(), 50, seed=3, days=999, blur=0.0)
    before, could = world.obs(), world.given()
    world.stood[:], world.lit[:], world.light[:] = 1, 2, (world.light + 1) % 3
    world.said[:], world.owes[:] = 1.0, 1.0
    assert torch.equal(before, world.obs()) and all(torch.equal(a, b) for a, b in zip(could, world.given()))


def test_without_faces_only_the_faces_are_new():
    one, other = (kind(_book(), 40, seed=3, days=999) for kind in (living.World, exam.Faceless))
    code = other.code.clone()
    for world in (one, other):
        world.step(torch.where(world.here, living.SILENT, living.REST))
    assert torch.equal(one.numbers, other.numbers) and torch.equal(one.needs, other.needs) and torch.equal(one.who(), other.who())
    assert torch.equal(one.code, code) and not (other.code == code).any()


def test_parts_of_a_crowd_hold_the_same_beings():
    world = exam._alike(living.World(_book(), 12, seed=3, days=999), 3)
    for value in (world.weight, world.numbers, world.due, world.obs()[:, living.SENSED["lacks"]]):
        assert torch.equal(value[:4], value[4:8]) and torch.equal(value[:4], value[8:])
    free = torch.tensor([1.0, 2.0, 3.0])
    assert exam.costs(2 * free, free)[0] == pytest.approx(1.0) and exam.costs(free, free) == [0.0, 0.0]


def test_in_some_lives_people_seldom_come():
    world = living.World(_book(), 600, seed=7, days=999)
    met = 0
    for _ in range(250):
        met = met + world.here.float()
        world.step(torch.where(world.here, living.GO, living.REST))
    busy, quiet = met[world.quiet < 1.5].mean(), met[world.quiet > 4.0].mean()
    assert busy > 1.5 * quiet > 0
