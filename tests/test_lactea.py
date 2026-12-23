"""Lactea, her device: apps that are folders, used by her with two tools and by the user in a window."""

import json
import time

import pytest
import requests
from conftest import turn, wait_for

from sentientmilk_framework import BrainError
from sentientmilk_framework.lactea import blocks
from sentientmilk_framework.testing import tool_call
from sentientmilk_framework.toolkits import ToolError

SHELF = '''
from sentientmilk_framework.lactea import Action, App, Kind, Screen
from sentientmilk_framework.toolkits import ToolError


def look(ctx, place):
    if place == "crash":
        raise RuntimeError("shelf fell down")
    if place == "nonsense":
        return Screen("Shelf", [{"type": "hologram"}])
    return Screen("Shelf", [{"type": "rows", "items": [{"title": data["title"], "place": key}
                                                        for key, data, _ in ctx.records.all()]}])


def add(ctx, title, loud=False):
    if title == "bad":
        raise ToolError("Give the book a real title.")
    ctx.records.put(title, {"title": title.upper() if loud else title, "by": ctx.by})
    return f"{title} is on the shelf."


def burn(ctx, title):
    ctx.records.delete(title)


APP = App("Shelf", "X", "Books the two of you read.", look,
          actions=[Action("add", "put a book on it", add, {"title": "Its title", "loud?": {"type": "boolean"}}),
                   Action("burn", "take one off for good", burn, {"title": "Which"}, ask=True)],
          kinds=[Kind("due", "Due books", "A book has to go back.", important=True),
                 Kind("news", "News", "Something new to read.")])
'''


def add_app(brain, name="shelf", code=SHELF, trusted=True, manifest=None):
    folder = brain.home / "made" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.json").write_text(json.dumps(
        manifest or {"name": name, "version": "1", "description": "A test app.", "lactea": "app.py"}), encoding="utf-8")
    (folder / "app.py").write_text(code, encoding="utf-8")
    brain.brain.install_plugin(str(folder), trusted=trusted)
    return folder


@pytest.fixture
def device(brain):
    brain.client.declare_app("milk", name="Milk", environment="A desktop character.", persona="You are Milk.",
                             toolkits=["lactea"], callbacks=True)
    return brain.brain.device


def results(brain, *replies):
    """What her calls came back with, in order."""
    brain.provider.replies += [*replies, "ok"]
    return [event["result"] for event in turn(brain, "milk", "go")["events"] if event["type"] == "tool.end"]


def test_an_app_is_a_folder_and_both_sides_use_it(brain, device):
    add_app(brain)
    said, shown = results(brain, tool_call("lactea_do", {"app": "shelf", "action": "add", "values": {"title": "Dune"}}),
                          tool_call("lactea_open", {"app": "shelf"}))
    assert said == "Dune is on the shelf." and "Dune" in shown
    device.do("shelf", "add", {"title": "Solaris"}, by="user")
    records = {key: data["by"] for key, data, _ in device.records("shelf").all()}
    assert records == {"Dune": "her", "Solaris": "user"}
    assert "Shelf" in results(brain, tool_call("lactea_open", {}))[0]  # the home screen


def test_her_overview_lists_what_apps_declare(brain, device):
    add_app(brain)
    brain.provider.replies += ["hi"]
    turn(brain, "milk", "hello")
    system = brain.provider.sent[-1]["messages"][0]["content"]
    assert "shelf (Books the two of you read.): add(title, loud?): put a book on it" in system
    assert [t["function"]["name"] for t in brain.provider.sent[-1]["tools"] if "lactea" in t["function"]["name"]] == \
        ["lactea_open", "lactea_do"]
    brain.brain.update_plugin("shelf", enabled=False)
    assert "shelf" not in device.overview()


def test_an_action_that_asks_asks_and_one_that_does_not_runs(brain, device):
    add_app(brain)
    asked = []

    def deny(request):
        asked.append(request)
        return "deny"
    brain.provider.replies += [tool_call("lactea_do", {"app": "shelf", "action": "add", "values": {"title": "Dune"}}),
                               tool_call("lactea_do", {"app": "shelf", "action": "burn", "values": {"title": "Dune"}}), "ok"]
    turn(brain, "milk", "go", on_approval=deny)
    assert [(a["name"], a["arguments"]["what"]) for a in asked] == [("lactea_do", "shelf.burn")]
    assert device.records("shelf").get("Dune")
    brain.client.update_app("milk", rules={"allow": ["lactea_do(shelf.burn)"]})
    asked.clear()
    results(brain, tool_call("lactea_do", {"app": "shelf", "action": "burn", "values": {"title": "Dune"}}))
    assert not asked and device.records("shelf").get("Dune") is None


def test_an_untrusted_apps_actions_always_ask(brain, device):
    add_app(brain, trusted=False)
    asked = []

    def deny(request):
        asked.append(request)
        return "deny"
    brain.client.update_app("milk", rules={"allow": ["*"]})
    brain.provider.replies += [tool_call("lactea_do", {"app": "shelf", "action": "add", "values": {"title": "Dune"}}),
                               tool_call("lactea_open", {"app": "shelf"}), "ok"]
    turn(brain, "milk", "go", on_approval=deny)
    assert len(asked) == 2 and all(request["always_ask"] for request in asked)  # its code would run to open it too
    assert not device.records("shelf").all()


def test_a_broken_app_says_so_and_the_others_work(brain, device):
    add_app(brain)
    add_app(brain, "broken", "raise RuntimeError('no such luck')")
    crash, nonsense, fine = results(brain, tool_call("lactea_open", {"app": "shelf", "place": "crash"}),
                                    tool_call("lactea_open", {"app": "shelf", "place": "nonsense"}),
                                    tool_call("lactea_open", {"app": "shelf"}))
    assert "Shelf" in crash and "shelf fell down" in crash
    assert "hologram" in nonsense and "Error" in nonsense
    assert "Error" not in fine
    assert "no such luck" in next(p for p in brain.client.plugins() if p["name"] == "broken")["error"]


def test_an_apps_records_are_its_own(brain, device):
    add_app(brain)
    add_app(brain, "attic", SHELF)
    device.do("shelf", "add", {"title": "Dune"}, by="user")
    assert device.records("attic").all() == []
    device.records("attic").put("Dune", {"title": "another"}, collection="old")
    assert device.records("attic").all() == [] and device.records("shelf").get("Dune")["title"] == "Dune"


def test_a_wrong_call_reads_what_there_is(brain, device):
    add_app(brain)
    for call, said in ((("cellar", "add", {}), "shelf"), (("shelf", "sell", {}), "add, burn"),
                       (("shelf", "add", {}), "title"), (("shelf", "add", {"title": "a", "color": 1}), "color"),
                       (("shelf", "add", {"title": "bad"}), "real title")):
        with pytest.raises(ToolError, match=said):
            device.do(*call, by="her")
    device.do("shelf", "add", {"title": "a", "loud": "true"}, by="her")  # as models write a yes
    assert device.records("shelf").get("a")["title"] == "A"


def test_a_new_app_never_takes_the_place_of_another(brain, device):
    add_app(brain)
    add_app(brain, "a-shelf")  # the same title, and loaded first
    assert list(device.apps()) == ["a-shelf", "shelf"]


def test_every_kind_of_block_reads_as_text(brain):
    written = [
        {"type": "text", "text": "words"}, {"type": "note", "text": "careful", "tone": "bad"},
        {"type": "facts", "items": [["Site", "a.example"]]},
        {"type": "stats", "items": [{"label": "Books", "value": 3}]},
        {"type": "list", "items": [{"text": "milk", "done": True}]},
        {"type": "table", "columns": ["a", "b"], "rows": [["1", "2"]]},
        {"type": "picture", "path": "C:/cat.png", "caption": "A cat"},
        {"type": "rows", "items": [{"title": "Dune", "note": "Herbert", "time": "now", "place": "book/1"}]},
        {"type": "fields", "action": "add", "button": "Add", "items": [
            {"name": "title", "label": "Title", "value": "Dune"},
            {"name": "password", "label": "Password", "kind": "secret", "value": "hunter2"}]},
        {"type": "toggles", "items": [{"label": "Loud", "on": True, "action": "loud", "values": {"of": "x"}}]},
        {"type": "buttons", "items": [{"label": "Burn", "action": "burn", "values": {"title": "Dune"}},
                                      {"label": "All", "place": "all"}]},
        {"type": "month", "month": "2026-12", "days": {"24": ["Tree", "Dinner"]}, "place": "day/{date}"}]
    assert {block["type"] for block in written} == set(blocks.KINDS)
    checked = blocks.check(written)
    text = blocks.text(checked)
    for said in ("words", "careful", "Site: a.example", "Books: 3", "[x] milk", "a | b", "A cat", "Dune", "book/1", "Title: Dune",
                 "Loud: on", "burn", "24: Tree; Dinner"):
        assert said in text
    assert "hunter2" not in text and "hunter2" not in json.dumps(checked)  # a secret is never shown back
    for wrong in ({"type": "rows", "items": "x"}, {"type": "month", "month": "soon"}, "words", {"type": "text"}):
        with pytest.raises(ValueError):
            blocks.check([wrong])


# ============== Notifications ==============

def listening(brain, app="milk"):
    """The app as MilkChan is: it hears its news and starts a turn when the device has something for her."""
    import threading

    heard = []

    def listen():
        try:
            for news in brain.client.events(app, after=-1):
                heard.append(news)
        except BrainError:
            pass  # the brain closed
    threading.Thread(target=listen, daemon=True).start()
    wait_for(lambda: brain.brain.bus.listening(("app", app)))
    return heard


def ready(heard):
    return [news["session"] for news in heard if news["type"] == "lactea.ready"]


def seen_by_her(brain):
    """All she was sent in her last request, as text."""
    return json.dumps(brain.provider.sent[-1]["messages"], ensure_ascii=False)


def test_important_starts_a_turn_when_she_is_free(brain, device):
    add_app(brain)
    heard = listening(brain)
    device.notify("shelf", "due", "Dune", "It goes back today.", place="book/1")
    session = wait_for(lambda: ready(heard))[0]
    assert session == "lactea-shelf" and brain.client.device_pending("milk") == [session]
    brain.provider.replies += ["I'll bring it back."]
    result = brain.client.turn("milk", session, device=True)
    said = seen_by_her(brain)
    assert result["reply"] and "Shelf, Due books: Dune. It goes back today." in said and "book/1" in said
    assert "not from the user" in said  # whatever a message says, it is not the user speaking
    assert brain.client.device_pending("milk") == []
    with pytest.raises(BrainError):  # told once: there is nothing to start a turn with
        brain.client.turn("milk", session, device=True)
    assert brain.client.session("milk", session)["settings"]["title"] == "Shelf"


def test_important_is_seen_between_two_steps(brain, device):
    add_app(brain)
    heard = listening(brain)

    def first(payload):
        device.notify("shelf", "due", "Dune", "It goes back today.")
        return tool_call("lactea_open", {})
    brain.provider.replies += [first, "done"]
    turn(brain, "milk", "look")
    assert "Due books: Dune" in seen_by_her(brain) and not ready(heard)
    assert brain.client.device_pending("milk") == []


def test_the_rest_waits_and_nothing_mentions_it(brain, device):
    add_app(brain)
    heard = listening(brain)
    device.notify("shelf", "news", "Solaris", "A new edition.")
    brain.provider.replies += [tool_call("lactea_do", {"app": "shelf", "action": "add", "values": {"title": "x"}}), "done"]
    turn(brain, "milk", "hello")
    assert "Solaris" not in seen_by_her(brain) and not ready(heard)
    assert "Solaris" in results(brain, tool_call("lactea_open", {}))[0]  # until she looks


def test_the_toggle_changes_what_the_next_one_does(brain, device):
    add_app(brain)
    heard = listening(brain)
    device.notify("shelf", "news", "Old", "")
    device.set_important("shelf", "news", True)
    device.set_important("shelf", "due", False)
    device.notify("shelf", "due", "Quiet", "")
    device.notify("shelf", "news", "Loud", "", thread="loud")
    assert wait_for(lambda: ready(heard)) == ["lactea-shelf-loud"]
    waiting = {n["title"]: n["important"] for n in device.notifications()}
    assert waiting == {"Old": False, "Quiet": False, "Loud": True}
    for wrong in (("shelf", "gossip"), ("cellar", "due")):
        with pytest.raises(ToolError):
            device.set_important(*wrong, True)


def test_several_reach_her_together_once(brain, device):
    add_app(brain)
    for title in ("Dune", "Solaris", "Ubik"):
        device.notify("shelf", "due", title, "Back today.")
    heard = listening(brain)
    device.reach()
    assert wait_for(lambda: ready(heard)) == ["lactea-shelf"]
    brain.provider.replies += ["ok"]
    brain.client.turn("milk", "lactea-shelf", device=True)
    assert all(title in seen_by_her(brain) for title in ("Dune", "Solaris", "Ubik"))
    assert brain.client.device_pending("milk") == []


def test_with_no_app_open_it_waits_for_one(brain, device):
    add_app(brain)
    device.notify("shelf", "due", "Dune", "")
    assert brain.client.device_pending("milk") == ["lactea-shelf"]
    assert brain.client.device_pending("cli") == []  # it could not start a turn of its own


def test_a_restart_neither_loses_nor_repeats(brain, device):
    add_app(brain)
    device.notify("shelf", "due", "Dune", "")
    run = brain.store.start_device_run("milk", "lactea-shelf", {}, lambda rows: [
        {"type": "event", "name": "lactea", "text": rows[0]["title"]}])
    brain.store.add_event("milk", "lactea-shelf", run, "input", {"content": "x", "display": None, "memory": {}})
    brain.store.update_run(run, status="working")
    assert brain.client.device_pending("milk") == []
    brain.brain.runs.recover()  # the brain stopped before she thought about it: it is still hers to hear
    assert brain.client.device_pending("milk") == ["lactea-shelf"]
    run = brain.store.start_device_run("milk", "lactea-shelf", {}, lambda rows: [])
    brain.store.add_event("milk", "lactea-shelf", run, "input", {"content": "x", "display": None, "memory": {}})
    brain.store.add_event("milk", "lactea-shelf", run, "assistant", {"message": {"content": "I know"}, "usage": {}})
    brain.store.update_run(run, status="working")
    brain.brain.runs.recover()
    assert brain.client.device_pending("milk") == []


def test_snooze_and_dismiss(brain, device):
    add_app(brain)
    first = device.notify("shelf", "due", "Dune", "")
    second = device.notify("shelf", "news", "Solaris", "")
    said, _ = results(brain, tool_call("lactea_do", {"app": "home", "action": "snooze", "values": {"ids": [first], "when": "in 1h"}}),
                      tool_call("lactea_do", {"app": "home", "action": "dismiss", "values": {"ids": [second]}}))
    assert "Dune" in said
    left = device.notifications()
    assert [n["id"] for n in left] == [first] and left[0]["due"] > time.time() + 3000
    assert brain.client.device_pending("milk") == []
    heard = listening(brain)
    brain.store.snooze_device_notifications([first], time.time() + 0.3)
    device.wake()
    assert wait_for(lambda: ready(heard)) == ["lactea-shelf"]
    with pytest.raises(ToolError, match="99"):
        device.do("home", "dismiss", {"ids": [99]})


def test_opening_the_app_takes_its_notifications_down(brain, device):
    add_app(brain)
    device.notify("shelf", "news", "Solaris", "")
    device.open("shelf", by="user")
    assert device.notifications()  # the user looking is not her looking
    device.open("shelf")
    assert not device.notifications()


def test_the_lock_screen_survives_a_removed_app(brain, device):
    add_app(brain)
    device.notify("shelf", "due", "Dune", "")
    brain.brain.update_plugin("shelf", enabled=False)
    assert "Dune" in blocks.text(device.home().blocks)
    brain.client.remove_plugin("shelf")
    assert "Dune" not in blocks.text(device.home().blocks) and not device.records("shelf").all()


def test_an_app_may_only_give_the_kinds_it_declared(brain, device):
    add_app(brain)
    for wrong in (("shelf", "gossip", "x"), ("shelf", "due", " ")):
        with pytest.raises(ValueError):
            device.notify(*wrong, "")


def test_a_posted_one_needs_its_apps_key(brain, device):
    add_app(brain)
    add_app(brain, "attic")
    key = device.new_key("shelf")
    url = f"{brain.server.url}/v1/lactea/notify"

    def post(token, **body):
        return requests.post(url, json={"kind": "news", "title": "Solaris", **body},
                             headers={"Authorization": f"Bearer {token}"}, timeout=5).status_code
    assert post("wrong") == 401 and post("") == 401 and post(key, kind="gossip") == 400 and post(key, app="attic") == 400
    assert post(key) == 200
    assert [(n["app"], n["title"]) for n in device.notifications()] == [("shelf", "Solaris")]
    again = device.new_key("shelf")
    assert post(key) == 401 and post(again) == 200  # a new key ends the old one
    opened = requests.get(f"{brain.server.url}/v1/apps", headers={"Authorization": f"Bearer {again}"}, timeout=5)
    assert opened.status_code == 401  # and it opens nothing else
    assert again not in json.dumps(brain.store.device_records("home", "keys"))


# ============== The background job ==============

TICKER = '''
import time
from sentientmilk_framework.lactea import App, Kind, Screen


def check(ctx):
    count = (ctx.records.get("count") or {"n": 0})["n"] + 1
    ctx.records.put("count", {"n": count})
    MODE


APP = App("Ticker", "T", "Counts.", lambda ctx, place: Screen("Ticker", []), kinds=[Kind("tick", "Ticks")],
          check=check, every=EVERY)
'''


def ticker(mode="pass", every="0.05"):
    return TICKER.replace("MODE", mode).replace("EVERY", every)


def count(device, app="ticker"):
    return (device.records(app).get("count") or {"n": 0})["n"]


def test_checks_go_on_by_themselves_and_never_call_the_model(brain, device):
    add_app(brain, "ticker", ticker('ctx.notify("tick", f"Tick {count}")'))
    wait_for(lambda: count(device) >= 3)  # no app is connected
    assert not brain.provider.sent
    assert {n["kind"] for n in device.notifications()} == {"tick"}
    brain.brain.update_plugin("ticker", enabled=False)
    time.sleep(0.2)
    stopped = count(device)
    time.sleep(0.3)
    assert count(device) == stopped


def test_a_hanging_or_failing_check_holds_nothing_up_and_is_shown(brain, device):
    add_app(brain, "hangs", ticker("time.sleep(30)"))
    add_app(brain, "fails", ticker("raise RuntimeError('no such site')"))
    add_app(brain, "works", ticker())
    wait_for(lambda: count(device, "works") >= 3)
    assert count(device, "hangs") == 1  # not started again on top of itself
    assert "no such site" in device.checked("fails")["problem"]
    assert device.checked("hangs")["running"] and not device.checked("works")["problem"]


def test_a_check_is_due_by_when_it_last_ran(brain, device):
    device.records("home").put("ticker", {"at": time.time() - 10, "problem": ""}, collection="checks")
    add_app(brain, "ticker", ticker(every="3600"))
    time.sleep(0.3)
    assert count(device) == 0  # a restart is no reason to check again


def test_an_app_hears_what_it_listens_to(brain, device):
    hearing = ticker(every="0").replace("check=check, every=0", "hears={'picture': lambda ctx, data: ctx.records.put(data['id'], data)}")
    add_app(brain, "ticker", hearing)
    add_app(brain, "fails", hearing.replace("ctx.records.put(data['id'], data)", "1 / 0"))
    for number in range(20):
        device.tell("picture", {"id": f"p{number}"})
    wait_for(lambda: len(device.records("ticker").all()) == 20)
