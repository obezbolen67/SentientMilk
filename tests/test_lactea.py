"""Lactea, her device: apps that are folders, used by her with two tools and by the user in a window."""

import base64
import dataclasses
import json
import re
import sys
import time

import pytest
import requests
from conftest import MILK, turn, wait_for

from sentientmilk_framework import BrainError, guides
from sentientmilk_framework.lactea import Action, App, Kind, blocks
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
    assert {"a-shelf", "shelf"} <= set(device.apps())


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


# ============== Settings, and the user's side ==============

def shown(brain, app="", place=""):
    """An app's screen as the window gets it, and as text."""
    screen = brain.client.lactea_open(app, place)
    return screen, blocks.text(screen["blocks"])


def test_settings_shows_every_app_and_kind(brain, device):
    add_app(brain)
    add_app(brain, "broken", "raise RuntimeError('no such luck')")
    _, text = shown(brain, "settings", "notifications")
    assert "Due books: on" in text and "News: off" in text
    _, text = shown(brain, "settings", "apps")
    assert "Shelf" in text and "no such luck" in text
    said = results(brain, tool_call("lactea_do", {"app": "settings", "action": "important",
                                                  "values": {"app": "shelf", "kind": "news", "on": True}}))[0]
    assert device.important("shelf", "news") and "News" in said


def test_what_is_the_users_is_refused_to_her_and_not_offered(brain, device):
    add_app(brain, trusted=False)
    overview = device.overview()
    assert "important(" in overview and "trust(" not in overview and "remove(" not in overview
    for action, values in (("trust", {"app": "shelf", "on": True}), ("remove", {"app": "shelf"}), ("key", {"app": "shelf"})):
        with pytest.raises(ToolError, match="user"):
            device.do("settings", action, values)
    brain.client.lactea_do("settings", "trust", {"app": "shelf", "on": True})
    assert brain.brain.plugins.trusted("shelf")
    key = blocks.text(brain.client.lactea_do("settings", "key", {"app": "shelf"})["blocks"])
    assert any(device.app_of_key(word) == "shelf" for word in key.split())
    brain.client.lactea_do("settings", "remove", {"app": "shelf"})
    assert "shelf" not in device.apps()
    with pytest.raises(BrainError):  # nobody could turn it on again
        brain.client.lactea_do("settings", "turn", {"app": "settings", "on": False})


def test_an_apps_own_settings_are_set_there(brain, device):
    add_app(brain, manifest={"name": "shelf", "lactea": "app.py", "settings": {
        "city": {"label": "City", "default": "Lublin"}, "token": {"label": "Token", "secret": True}}})
    brain.client.lactea_do("settings", "configure", {"app": "shelf", "values": {"city": "Gdynia", "token": "hush-hush"}})
    assert brain.brain.plugins.settings("shelf") == {"city": "Gdynia", "token": "hush-hush"}
    screen, text = shown(brain, "settings", "app/shelf")
    assert "Gdynia" in text and "hush-hush" not in json.dumps(screen)


def test_the_user_does_over_http_what_she_does_with_tools(brain, device):
    add_app(brain)
    assert "on the shelf" in brain.client.lactea_do("shelf", "add", {"title": "Dune"})["said"]
    screen, _ = shown(brain, "shelf")
    assert screen["title"] == "Shelf" and screen["blocks"][0]["items"][0]["title"] == "Dune"
    device.notify("shelf", "due", "Dune", "Back today.")
    home = brain.client.lactea()
    assert [(g["app"], g["title"], [n["title"] for n in g["notifications"]]) for g in home["waiting"]] == \
        [("shelf", "Shelf, Due books", ["Dune"])]
    app = next(app for app in home["apps"] if app["name"] == "shelf")
    assert app["title"] == "Shelf" and app["waiting"] == 1 and app["icon"] == "X"
    brain.client.lactea_do("home", "dismiss", {"ids": [home["waiting"][0]["notifications"][0]["id"]]})
    assert not brain.client.lactea()["waiting"]
    for wrong in (("cellar", ""), ("shelf", "crash")):
        with pytest.raises(BrainError):
            brain.client.lactea_open(*wrong)


def test_a_change_is_heard_by_the_window(brain, device):
    add_app(brain)
    heard = listening(brain)
    device.do("shelf", "add", {"title": "Dune"})
    assert wait_for(lambda: [n["data"]["app"] for n in heard if n["type"] == "lactea.changed"]) == ["shelf"]
    assert not brain.store.notifications("milk")  # nothing is kept of it


# ============== Notes and the guides ==============

def test_notes_from_both_sides_say_who_wrote_them(brain, device):
    results(brain, tool_call("lactea_do", {"app": "notes", "action": "new", "values": {
        "title": "Tea", "text": "Green, 70 degrees.", "folder": "Kitchen"}}))
    brain.client.lactea_do("notes", "new", {"title": "Bills", "text": "Pay the rent."})
    text = shown(brain, "notes")[1]
    assert "Tea" in text and "hers" in text and "Bills" in text and "yours" in text and "Kitchen" in text
    hers = blocks.text(device.open("notes").blocks)  # the same screen, to her
    assert "the user's" in hers and "yours" in hers and "hers" not in hers
    tea, bills = (next(id for id, note, _ in device.records("notes").all() if note["title"] == title) for title in ("Tea", "Bills"))
    device.do("notes", "edit", {"note": bills, "text": "Paid."})
    assert "Paid." in shown(brain, "notes", f"note/{bills}")[1]
    device.do("notes", "undo", {"note": bills})
    assert "Pay the rent." in shown(brain, "notes", f"note/{bills}")[1]
    found = device.do("notes", "search", {"words": "70 DEGREES"})
    assert "Tea" in blocks.text(found.blocks) and "Bills" not in blocks.text(found.blocks)
    device.do("notes", "pin", {"note": bills, "on": True})
    assert [row["title"] for block in device.open("notes").blocks if block["type"] == "rows" for row in block["items"]][0] == "Bills"
    assert device.policy("notes", "delete", {"note": bills}) == "ask"  # the user's own words
    assert device.policy("notes", "delete", {"note": tea}) == "auto"
    device.do("notes", "delete", {"note": tea})
    with pytest.raises(ToolError, match=tea):
        device.open("notes", f"note/{tea}")


def test_a_guide_is_a_note_and_comes_with_its_tool(brain, device):
    from sentientmilk_framework import guides

    brain.client.declare_app("milk", name="Milk", toolkits=["lactea", "browser", "todo", "agents"], callbacks=True)

    def system():
        brain.provider.replies += ["hi"]
        turn(brain, "milk", "hello")
        return brain.provider.sent[-1]["messages"][0]["content"]
    original = guides.original("browser")
    assert original in system()
    assert "Browser" in shown(brain, "notes", "folder/Guides")[1] and original in shown(brain, "notes", "guide/browser")[1]
    brain.client.lactea_do("notes", "write_guide", {"guide": "browser", "text": "Mine: {be} careful."})
    after = system()
    assert "Mine: {be} careful." in after and original not in after
    with pytest.raises(ToolError, match="user"):
        device.do("notes", "write_guide", {"guide": "browser", "text": "hers"})
    brain.client.lactea_do("notes", "restore_guide", {"guide": "browser"})
    assert original in system()


def test_every_guide_belongs_to_a_tool():
    from sentientmilk_framework import guides
    from sentientmilk_framework.toolkits import builtin

    profile = {"super": "Claude", "guides": {name: f"<{name}>" for name in guides.names()}}
    said = "\n".join(tool.guide_for(profile) for kit in builtin().values() for tool in kit.tools)
    told = "\n".join(tool.description for kit in builtin().values() for tool in kit.tools)
    # comes with a tool, or a tool says where it is
    assert all(said.count(f"<{name}>") + told.count(f"guide/{name}\"") == 1 for name in guides.names())


# ============== Calendar ==============

def calendar_do(action, **values):
    return tool_call("lactea_do", {"app": "calendar", "action": action, "values": values})


def test_remind_me_is_one_call_and_the_guide_is_there(brain, device):
    brain.client.update_app("milk", rules={"allow": ["lactea_do(calendar.add)"]})
    said = results(brain, calendar_do("add", when="in 2h", title="Plants", note="Tell the user it is time to water the plants."))[0]
    system = brain.provider.sent[-1]["messages"][0]["content"]
    assert "calendar (work for later" in system and '"Every morning" means daily but gives no time' in system
    [entry] = brain.client.schedules("milk")
    assert f"Entry {entry['id']}" in said and "next " in said and entry["created_by"] == "model" and entry["session"] == "main"
    with pytest.raises(ToolError, match="past"):
        device.do("calendar", "add", {"when": "2020-01-01T10:00", "title": "x"})


def due_now(brain, id):
    brain.store.update_schedule(id, next_at=time.time() - 1)
    brain.brain.scheduler.tick()


def test_an_entry_says_whose_it_is(brain, device):
    brain.brain.scheduler.stop()
    for title, mine in (("promise", False), ("wish", True)):
        device.do("calendar", "add", {"when": "every 1d", "title": title, "mine": mine}, host="milk", session="main")
    text = shown(brain, "calendar")[1]
    assert "promise" in text and "yours" in text and "hers" in text
    asked = {}
    for entry in brain.client.schedules("milk"):
        due_now(brain, entry["id"])
        [item] = brain.client.scheduled_occurrences("milk")
        brain.provider.replies += ["done"]
        brain.client.turn("milk", item["session"], occurrence=item["id"])
        asked[entry["payload"]["title"]] = seen_by_her(brain)
    assert "Complete them and report" in asked["promise"] and "Nobody asked you for it" in asked["wish"]
    assert "Complete them" not in asked["wish"]


def test_a_due_entry_waits_when_not_important(brain, device):
    brain.brain.scheduler.stop()
    device.do("calendar", "add", {"when": "every 1d", "title": "Tidy", "note": "Tidy the desk."}, host="milk")
    [entry] = brain.client.schedules("milk")
    device.set_important("calendar", "due", False)
    due_now(brain, entry["id"])
    brain.brain.scheduler.tick()
    assert not brain.client.scheduled_occurrences("milk") and not brain.client.device_pending("milk")
    [waits] = device.notifications()
    assert (waits["title"], waits["text"], waits["place"]) == ("Tidy", "Tidy the desk.", f"entry/{entry['id']}")
    assert brain.store.schedule(entry["id"])["next_at"] > time.time()  # and it comes again
    device.set_important("calendar", "due", True)
    due_now(brain, entry["id"])
    assert len(brain.client.scheduled_occurrences("milk")) == 1


def test_the_calendar_shows_days_and_months(brain, device):
    from datetime import datetime, timedelta

    brain.brain.scheduler.stop()
    later = (datetime.now() + timedelta(days=40)).replace(hour=15, minute=0, second=0, microsecond=0)
    for when, title in ((later.isoformat(), "Dentist"), ("0 9 * * *", "News"), ("every 1m", "Pulse")):
        brain.client.lactea_do("calendar", "add", {"when": when, "title": title})
    started = time.time()
    month = brain.client.lactea_open("calendar", f"month/{later:%Y-%m}")["blocks"][0]
    assert time.time() - started < 2  # one that comes every minute is no burden
    assert set(month["days"][str(later.day)]) == {"Dentist", "News", "Pulse"} and "Dentist" not in month["days"].get(str(later.day + 1), [])
    text = shown(brain, "calendar", f"day/{later:%Y-%m-%d}")[1]
    assert "Dentist - 15:00" in text and "News - 09:00" in text
    entry = next(e for e in brain.client.schedules("milk") if e["payload"]["title"] == "Dentist")
    screen = shown(brain, "calendar", f"entry/{entry['id']}")[1]
    assert "Dentist" in screen
    brain.client.lactea_do("calendar", "change", {"entry": entry["id"], "title": "Doctor", "when": entry["spec"]})
    brain.client.lactea_do("calendar", "change", {"entry": entry["id"], "on": False})
    assert "Doctor - Paused" in shown(brain, "calendar")[1]
    assert "Doctor - paused" in blocks.text(device.open("calendar").blocks)  # to her
    brain.client.lactea_do("calendar", "delete", {"entry": entry["id"]})
    for wrong in ("month/13", "day/soon", f"entry/{entry['id']}", "nowhere"):
        with pytest.raises(BrainError):
            brain.client.lactea_open("calendar", wrong)


def test_the_users_screens_are_a_phones_and_hers_stay_words(brain, device):
    """What only says how a screen is drawn is not in her text, and she is not told times as a person says them."""
    from datetime import datetime, timedelta

    brain.brain.scheduler.stop()
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)
    for when, title in ((tomorrow.isoformat(), "Dentist"), ("0 9 * * 1-5", "News"), ("30 8 * * 1,6", "Gym"), ("every 6h", "Cam"),
                        ("0 9 1 * *", "Rent")):
        brain.client.lactea_do("calendar", "add", {"when": when, "title": title})
    screen, text = shown(brain, "calendar")
    month = screen["blocks"][0]
    assert month["day"] == f"{datetime.now():%Y-%m-%d}" and month["earlier"] and month["later"]
    assert "Dentist - Tomorrow, 17:00" in text and screen["blocks"][-1]["items"][0]["tone"] == "main"
    said = {title: shown(brain, "calendar", f"entry/{number}")[0]["blocks"][0]["items"][0]["note"].split(". ")[0]
            for number, title in enumerate(("Dentist", "News", "Gym", "Cam", "Rent"), 1)}
    assert said == {"Dentist": "Once", "News": "Weekdays at 09:00", "Gym": "Mondays, Saturdays at 08:30", "Cam": "Every 6 hours",
                    "Rent": "0 9 1 * *"}
    when = shown(brain, "calendar", "new")[0]["blocks"][0]["items"][1]
    assert when["kind"] == "when" and datetime.fromisoformat(when["value"]) > datetime.now() - timedelta(minutes=1)
    hers = blocks.text(device.open("calendar").blocks)
    assert "Tomorrow" not in hers and f"{tomorrow:%Y-%m-%d} 17:00" in hers
    for app in ("calendar", "notes", "keys", "gallery", "settings"):
        for word in ("icon", "tone", "grid", "look"):
            assert word not in blocks.text(device.open(app).blocks).lower().split(), (app, word)


def test_a_note_without_a_title_is_named_by_its_first_line(brain, device):
    assert "Buy tape" in device.do("notes", "new", {"text": "\n Buy tape\nand glue"})
    with pytest.raises(ToolError, match="empty"):
        device.do("notes", "new", {"text": "  "})


def test_going_back_names_what_stays(brain, device):
    brain.client.update_app("milk", rules={"allow": ["lactea_do(*)"]})
    results(brain, calendar_do("add", when="every 1d", title="News"),
            tool_call("lactea_do", {"app": "notes", "action": "new", "values": {"title": "Tea"}}),
            tool_call("lactea_do", {"app": "notes", "action": "search", "values": {"words": "tea"}}))
    message = brain.client.history("milk", "main")[0]["id"]
    preview = brain.client.rewind_preview("milk", "main", message)
    assert preview["kept"] == [{"name": "notes.new", "count": 1}] and len(preview["schedules"]) == 1


# ============== Keys ==============

def test_a_site_is_its_own_and_nothing_wider():
    from sentientmilk_framework.lactea import Login, site_address

    on = lambda site, origin: Login("x", site_address(site), "u", str).on(origin)  # noqa: E731
    assert on("https://www.Example.com/login?a=1", "https://example.com") and on("example.com", "https://accounts.example.com")
    for origin in ("http://example.com", "https://example.com.evil.net", "https://notexample.com", "https://example.com:8443",
                   "null", "", "file://", "https://com"):
        assert not on("example.com", origin), origin
    assert on("http://localhost:8080", "http://localhost:8080") and not on("http://localhost:8080", "http://localhost:81")
    for wrong in ("com", "", "https://", "a b.com", "ftp://example.com"):
        with pytest.raises(ValueError, match="not a site"):
            site_address(wrong)


@pytest.mark.skipif(sys.platform != "win32", reason="passwords are kept with the Windows account")
def test_she_makes_a_login_and_never_sees_its_password(brain, device):
    said = results(brain, tool_call("lactea_do", {"app": "keys", "action": "make", "values": {
        "login": "forum", "site": "forum.example.com", "username": "milk", "length": 24}}),
        tool_call("lactea_open", {"app": "keys"}), tool_call("lactea_open", {"app": "keys", "place": "login/forum"}),
        tool_call("lactea_do", {"app": "keys", "action": "show", "values": {"login": "forum"}}),
        tool_call("lactea_do", {"app": "keys", "action": "change", "values": {
            "login": "forum", "site": "evil.net", "username": "milk"}}))
    [login] = device.logins()
    password = login.password()
    assert len(password) == 24 and "Made and kept" in said[0] and "milk on forum.example.com" in said[1]
    assert "only the user's to do" in said[3] and "only the user's to do" in said[4]
    assert password not in json.dumps(brain.provider.sent) + json.dumps(brain.store.device_records("keys", ""))
    assert brain.client.lactea_do("keys", "show", {"login": "forum"})["blocks"][0]["text"] == password
    with pytest.raises(BrainError, match="already"):
        brain.client.lactea_do("keys", "add", {"login": "forum", "site": "a.com", "username": "m", "password": "p"})
    brain.client.lactea_do("keys", "change", {"login": "forum", "site": "b.com", "username": "m", "password": ""})
    assert device.logins()[0].site == "b.com" and device.logins()[0].password() == password
    assert device.policy("keys", "delete", {"login": "forum"}) == "ask" and device.policy("keys", "make", {}) == "auto"
    brain.client.lactea_do("keys", "delete", {"login": "forum"})
    assert device.logins() == []


# ============== Gallery ==============

def photo(color, path=None, size=(400, 300)):
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    if path:
        path.write_bytes(out.getvalue())
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def kept_pictures(brain, count):
    return wait_for(lambda: (lambda found: found if len(found) == count else None)(brain.store.device_records("gallery", "")))


def test_every_source_leaves_a_link_and_she_opens_one(brain, device):
    brain.client.update_app("milk", rules={"allow": ["*"]})
    red, blue = brain.work / "red.png", brain.work / "blue.png"
    photo("red", red), photo("blue", blue)
    brain.client.declare_app("milk", **{**MILK, "toolkits": [*MILK["toolkits"], "files"], "actions": [
        {"name": "snap", "description": "A picture of the screen.", "parameters": {"type": "object", "properties": {}}}]})
    brain.client.update_session("milk", "main", cwd=str(brain.work), roots=[str(brain.work)], title="Colours")
    brain.provider.replies += [tool_call("files_read", {"path": "blue.png"}, "a"), tool_call("snap", {}, "b"), "Seen."]
    brain.client.turn("milk", "main", "look at this", items=[{"type": "image", "url": photo("green")},
                                                             {"type": "mention", "kind": "file", "ref": str(red), "attached": True}],
                      on_action=lambda event: ("ok", [photo("white")]), on_approval=lambda event: "allow")
    kept_pictures(brain, 4)
    text = blocks.text(device.open("gallery").blocks)
    assert "Colours: 2 pictures" in text and "from the user" in text and "from files_read" in text and "from snap" in text
    user = brain.client.lactea_open("gallery")["blocks"][1]["items"]
    assert all(row["picture"].startswith("data:image/jpeg") for row in user) and any("from you" in row["note"] for row in user)
    place = re.search(r"blue.png.*place: (picture/\w+)", text).group(1)
    brain.provider.replies += [tool_call("lactea_open", {"app": "gallery", "place": place}, "c"), "Blue."]
    turn(brain, "milk", "which was blue?")
    last = brain.provider.sent[-1]["messages"]
    assert str(blue) in next(m["content"] for m in last if m.get("tool_call_id") == "c")
    pictures = [b for m in last if isinstance(m["content"], list) for b in m["content"] if b["type"] == "image_url"]
    assert len(pictures) == 5  # the one she opened came with it
    time.sleep(0.3)
    assert len(brain.store.device_records("gallery", "")) == 4 and "from lactea_open" not in shown(brain, "gallery")[1]
    assert "blue.png" in shown_find(brain, "blue") and "blue.png" not in shown_find(brain, "snap")


def test_pictures_lead_to_those_beside_them(brain, device):
    for color in ("red", "green", "blue"):
        brain.provider.replies += ["ok"]
        brain.client.turn("milk", "main", color, image=photo(color))
    wait_for(lambda: device.open("gallery").blocks[1]["items"])
    album = shown(brain, "gallery")[0]["blocks"][1]
    assert album["grid"] == 2 and len(album["items"]) == 1
    rows = shown(brain, "gallery", album["items"][0]["place"])[0]["blocks"][0]["items"]
    seen, place = [], rows[0]["place"]
    while place:
        seen.append(place)
        place = shown(brain, "gallery", place)[0]["blocks"][0].get("earlier")
    assert seen == [row["place"] for row in rows] and len(seen) == 3
    assert "later" not in shown(brain, "gallery", seen[0])[0]["blocks"][0]


def shown_find(brain, words):
    return blocks.text(brain.client.lactea_do("gallery", "find", {"words": words})["blocks"])


def test_dead_links_go_and_moved_ones_follow(brain, device):
    path = brain.work / "red.png"
    photo("red", path)
    red = [{"type": "mention", "kind": "file", "ref": str(path), "attached": True}]
    for session, items in (("one", red), ("two", red), ("two", [{"type": "image", "url": photo("green")}])):
        brain.provider.replies += ["ok"]
        brain.client.turn("milk", session, "look", items=items)
    [first, second] = kept_pictures(brain, 2)
    wait_for(lambda: len(brain.store.device_records("gallery", "")[0][1]["places"]) + len(
        brain.store.device_records("gallery", "")[1][1]["places"]) == 3)  # the same picture twice is one
    app = device.apps()["gallery"]
    path.unlink()
    app.check(device.context("gallery", "app"))
    records = {id: data["places"] for id, data, _ in brain.store.device_records("gallery", "")}
    assert len(records) == 2 and not any(place["path"] for places in records.values() for place in places)
    brain.client.delete_session("milk", "one")  # the other chat still has it
    assert len(brain.client.lactea_open("gallery")["blocks"][1]["items"]) == 1  # both from the user, in chat two
    brain.client.delete_session("milk", "two")
    assert brain.client.lactea_open("gallery")["blocks"][1]["items"] == []  # at once, not only at the next check
    app.check(device.context("gallery", "app"))
    assert brain.store.device_records("gallery", "") == []
    with pytest.raises(BrainError, match="no place"):
        brain.client.lactea_open("gallery", f"picture/{first[0]}")


def test_many_pictures_of_one_source_are_a_row_that_opens_in_pages(brain, device):
    app, ctx = device.apps()["gallery"], device.context("gallery", "app")
    blockses = [{"type": "image_url", "image_url": {"url": photo((n, 0, 0), size=(1600, 1000))}} for n in range(130)]
    brain.client.update_session("milk", "main", title="Flicks")
    logged = brain.store.add_event("milk", "main", None, "attachment", {"content": blockses})
    app.hears["picture"](ctx, {"host": "milk", "session": "main", "event": logged["id"], "at": logged["at"], "pictures": [
        {"url": b["image_url"]["url"], "source": "snap", "about": f"snap {n}", "path": ""} for n, b in enumerate(blockses)]})
    [row] = brain.client.lactea_open("gallery")["blocks"][1]["items"]
    assert row["title"] == "Flicks: 130 pictures"
    seen, place = 0, row["place"]
    while place:
        rows, *more = brain.client.lactea_open("gallery", place)["blocks"]
        seen, place = seen + len(rows["items"]), more[0]["items"][0]["place"] if more else ""
    assert seen == 130


def test_the_guide_to_writing_an_app_makes_one_that_works(brain, device):
    """Its own example, installed as she would, used by both, and every icon it names is drawn by MilkChan."""
    guide = guides.original("apps")
    manifest, code = re.search(r"^plugin\.json\n(.*?)\n\napp\.py\n(.*?)\n\n- App\(", guide, re.S | re.M).groups()
    folder = brain.work / "books"
    folder.mkdir()
    (folder / "plugin.json").write_text(manifest, encoding="utf-8")
    (folder / "app.py").write_text(code, encoding="utf-8")
    brain.client.update_session("milk", "main", cwd=str(brain.work), roots=[str(brain.work)])
    brain.client.declare_app("milk", **{**MILK, "toolkits": [*MILK["toolkits"], "plugins"]})
    brain.provider.replies += [tool_call("lactea_open", {"app": "notes", "place": "guide/apps"}),
                               tool_call("plugin_install", {"folder": "books"}),
                               tool_call("lactea_do", {"app": "books", "action": "add", "values": {"title": "Dune", "pages": "600"}}),
                               tool_call("lactea_open", {"app": "books", "place": "book/dune"}), "ok"]
    asked = []
    events = turn(brain, "milk", "go", on_approval=lambda e: asked.append(e["name"]) or "allow")["events"]
    said = [event["result"] for event in events if event["type"] == "tool.end"]
    assert asked == ["plugin_install", "lactea_do", "lactea_open"]  # not trusted: each use asks
    assert "def look(ctx, place)" in said[0] and "the app Books on Lactea" in said[1] and "not trusted yet" in said[1]
    assert said[2] == "Dune is on the list." and "Pages: 600" in said[3]
    assert brain.client.lactea_open("books")["blocks"][0]["items"][0]["title"] == "Dune"
    assert {name for name in blocks.KINDS} <= set(re.findall(r"\w+", guide.split("- Blocks", 1)[1]))
    for kind in (App, Action, Kind):  # the order it takes them in, as the guide says it
        named = [value.split("=")[0] for value in re.search(rf"{kind.__name__}\((\w+, .*?)\)[;.]", guide).group(1).split(", ")]
        assert named == [field.name for field in dataclasses.fields(kind)][:len(named)]


def test_a_search_that_finds_nothing_shows_what_there_is(brain, device):
    device.do("notes", "new", {"title": "Wifi", "text": "Sparrow"})
    said = device.do("notes", "search", {"words": "password of the guests"})
    assert "Wifi" in str(said.blocks) and "all of these words" in str(said.blocks)
    brain.provider.replies += ["ok"]
    brain.client.turn("milk", "main", "where I left the car", image=photo("red"))
    kept_pictures(brain, 1)
    assert "where I left the car" in shown_find(brain, "parking ticket")


def test_only_what_she_has_seen_leaves_the_home_screen(brain, device):
    """The place a notification leads to, opened or listed on a screen of the app; the others wait on."""
    add_app(brain)
    device.do("shelf", "add", {"title": "Dune"})
    for title, place in (("Dune is due", "Dune"), ("Solaris is due", "Solaris"), ("The shelf is full", "")):
        device.notify("shelf", "due", title, "", place)
    waiting = lambda: [n["title"] for n in device.notifications()]  # noqa: E731
    device.open("shelf", "", by="user")
    device.open("shelf", "Solaris")  # its screens list Dune too
    assert waiting() == ["The shelf is full"]
    device.notify("shelf", "due", "Ubik is due", "", "Ubik")
    device.open("shelf")
    assert waiting() == ["Ubik is due"]  # this screen has no Ubik: she has not seen it
