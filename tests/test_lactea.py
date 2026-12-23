"""Lactea, her device: apps that are folders, used by her with two tools and by the user in a window."""

import json

import pytest
from conftest import turn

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
