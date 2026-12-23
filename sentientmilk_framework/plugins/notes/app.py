"""Notes: hers and the user's in one place, and the guides to her tools, which only the user changes."""

import secrets

from sentientmilk_framework import guides
from sentientmilk_framework.lactea import USER, Action, App, Screen
from sentientmilk_framework.lactea.device import ago
from sentientmilk_framework.toolkits import ToolError

GUIDES = "Guides"
NOTE = "The note, as in its place: note/<this>"


def _note(ctx, note: str) -> dict:
    found = ctx.records.get(note)
    if found is None:
        raise ToolError(f"There is no note {note!r}: the first screen lists them.")
    return found


def _start(text: str) -> str:
    line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return line if len(line) <= 90 else line[:89] + "…"


def _rows(ctx, kept: list) -> list:
    """A block for each folder; what is pinned comes first, then the newest."""
    folders = {}
    for id, note, at in sorted(kept, key=lambda item: (not item[1]["pinned"], -item[2])):
        folders.setdefault(note["folder"], []).append(
            {"title": note["title"], "note": _start(note["text"]), "time": ago(at, ctx.now), "place": f"note/{id}",
             "mark": ", ".join(filter(None, ["pinned" if note["pinned"] else "", ctx.whose(note["by"])]))})
    return [{"type": "rows", "title": folder, "items": rows} for folder, rows in folders.items()]


def _guides(ctx) -> dict:
    """Every guide there is: name -> (title, the original): her tools', and those apps bring."""
    found = {name: (name.replace("-", " ").capitalize(), guides.original(name)) for name in guides.names()}
    return {**found, **{name: (app.title, app.guide.strip()) for name, app in ctx.device.apps().items() if app.guide}}


def _guide(ctx, name: str) -> tuple:
    """(title, original, the user's version or None)"""
    there = _guides(ctx)
    if name not in there:
        raise ToolError(f"There is no guide {name!r}. The guides: {', '.join(there)}.")
    return (*there[name], guides.edited(ctx.device.store).get(name))


def look(ctx, place):
    kind, _, name = place.partition("/")
    if kind == "note":
        return _open(ctx, name)
    if kind == "guide":
        title, original, edited = _guide(ctx, name)
        return Screen(title, [
            {"type": "note", "text": ctx.say("How your tools and apps are used. Only the user changes it.",
                                             "What she reads about it; yours to change.") +
             (" This is the user's version." if edited is not None else "")},
            {"type": "fields", "look": "page", "action": "write_guide", "button": "Save", "values": {"guide": name}, "items": [
                {"name": "text", "label": "Guide", "kind": "long", "value": original if edited is None else edited}]},
            *([{"type": "buttons", "items": [{"label": "Restore the original", "action": "restore_guide",
                                              "values": {"guide": name}}]}] if edited is not None else [])])
    if place == f"folder/{GUIDES}":
        edited = guides.edited(ctx.device.store)
        return Screen(GUIDES, [{"type": "rows", "items": [
            {"title": title, "note": _start(edited.get(name, original)), "place": f"guide/{name}",
             "mark": "changed" if name in edited else ""} for name, (title, original) in _guides(ctx).items()]}])
    if place == "new":
        return Screen("New note", [{"type": "fields", "look": "page", "action": "new", "button": "Save", "items": [
            {"name": "title", "label": "Title"}, {"name": "text", "label": "Text", "kind": "long"},
            {"name": "folder", "label": "Folder"}]}])
    if place:
        raise ToolError(f"Notes has the places new, note/<note>, folder/{GUIDES} and guide/<name>.")
    return Screen("Notes", [
        {"type": "buttons", "items": [{"label": "New note", "place": "new", "tone": "main"}]},
        {"type": "fields", "look": "search", "action": "search", "button": "Search", "items": [{"name": "words", "label": "Search"}]},
        *_rows(ctx, ctx.records.all()),
        {"type": "rows", "title": GUIDES, "items": [
            {"title": ctx.say("Guides to your tools", "Guides to her tools"), "note": f"{len(_guides(ctx))} of them", "place": f"folder/{GUIDES}",
             "icon": "book"}]}])


def _open(ctx, id: str) -> Screen:
    note = _note(ctx, id)
    at = next(at for found, _, at in ctx.records.all() if found == id)
    buttons = [{"label": "Unpin" if note["pinned"] else "Pin", "action": "pin", "values": {"note": id, "on": not note["pinned"]}}]
    if note.get("before") is not None:
        buttons.append({"label": "Undo the last change", "action": "undo", "values": {"note": id}})
    buttons.append({"label": "Delete", "action": "delete", "values": {"note": id}, "tone": "bad"})
    facts = {"type": "facts", "items": [["Whose", ctx.whose(note["by"])], ["Changed", ago(at, ctx.now)]]}
    page = {"type": "fields", "look": "page", "action": "edit", "button": "Save", "values": {"note": id}, "items": [
        {"name": "title", "label": "Title", "value": note["title"]},
        {"name": "text", "label": "Text", "kind": "long", "value": note["text"]},
        {"name": "folder", "label": "Folder", "value": note["folder"]}]}
    if ctx.by == USER:  # its title is on the page
        return Screen("Note", [page, facts, {"type": "buttons", "items": buttons}])
    return Screen(note["title"], [facts, page, {"type": "buttons", "items": buttons}])


def new(ctx, title="", text="", folder=""):
    title = title.strip() or _start(text)
    if not title:
        raise ToolError("The note is empty.")
    id = secrets.token_hex(3)
    ctx.records.put(id, {"title": title, "text": text, "folder": folder.strip(), "pinned": False, "by": ctx.by,
                         "before": None})
    return ctx.say(f"Noted: {title} (note {id}).", "Saved.")


def edit(ctx, note, title=None, text=None, folder=None):
    kept = _note(ctx, note)
    changed = {key: value for key, value in (("title", title), ("text", text), ("folder", folder)) if value is not None}
    if title is not None and not title.strip():
        raise ToolError("A note needs a title.")
    before = {key: kept[key] for key in ("title", "text", "folder")}
    if {**before, **changed} == before:
        return "Nothing changed."
    ctx.records.put(note, {**kept, **changed, "before": before})
    return ctx.say(f"Changed: {changed.get('title', kept['title'])}. undo puts it back as it was.", "Saved.")


def undo(ctx, note):
    kept = _note(ctx, note)
    if kept.get("before") is None:
        raise ToolError("That note has no change to undo.")
    ctx.records.put(note, {**kept, **kept["before"], "before": {key: kept[key] for key in kept["before"]}})
    return f"{kept['before']['title']} is as it was before its last change."


def delete(ctx, note):
    title = _note(ctx, note)["title"]
    ctx.records.delete(note)
    return f"Deleted: {title}."


def search(ctx, words):
    wanted = words.casefold().split()
    found = [item for item in ctx.records.all()
             if all(word in f"{item[1]['title']} {item[1]['text']} {item[1]['folder']}".casefold() for word in wanted)]
    return Screen(f"Notes with: {words}", _rows(ctx, found) or [
        {"type": "text", "text": "No note has all of these words. Those there are:"}, *_rows(ctx, ctx.records.all())])


def pin(ctx, note, on=True):
    ctx.records.put(note, {**_note(ctx, note), "pinned": on})
    return "Pinned." if on else "Not pinned any more."


def write_guide(ctx, guide, text):
    title, original, _ = _guide(ctx, guide)
    if text.strip() == original:
        guides.restore(ctx.device.store, guide)
    else:
        guides.edit(ctx.device.store, guide, text)
    return f"{title}: she reads it from her next turn on."


def restore_guide(ctx, guide):
    title = _guide(ctx, guide)[0]
    guides.restore(ctx.device.store, guide)
    return f"{title} is the original again."


def _is_the_users(ctx, values: dict) -> bool:
    """Deleting what the user wrote asks them."""
    return (ctx.records.get(str(values.get("note"))) or {}).get("by") == USER


APP = App("Notes", "note", "notes of yours and the user's, and the guides to your tools", look, actions=[
    Action("new", "write one", new, {"title?": "Title; the text's first line when left out", "text?": "Text", "folder?": "Folder"}),
    Action("edit", "change one; what you leave out stays", edit, {"note": NOTE, "title?": "Title", "text?": "The whole new text",
                                                                "folder?": "Folder"}),
    Action("undo", "put back what the last change replaced", undo, {"note": NOTE}),
    Action("delete", "delete one", delete, {"note": NOTE}, ask=_is_the_users),
    Action("search", "find notes with these words", search, {"words": "Words"}, undone=True),
    Action("pin", "keep one on top, or no longer", pin, {"note": NOTE, "on?": {"type": "boolean"}}),
    Action("write_guide", "change a guide", write_guide, {"guide": "Its name", "text": "The whole new text"}, users=True),
    Action("restore_guide", "bring back the original", restore_guide, {"guide": "Its name"}, users=True)])
