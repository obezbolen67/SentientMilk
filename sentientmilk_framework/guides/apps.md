An app for Lactea is a plugin: a folder with two files, written with files_write and installed with plugin_install. You and the user then use the same app: you read its screens as text and call its actions, the user sees them drawn and presses them.

plugin.json
{"name": "books", "version": "0.1.0", "description": "Books to read.", "lactea": "app.py"}

app.py
from sentientmilk_framework.lactea import Action, App, Kind, Screen
from sentientmilk_framework.toolkits import ToolError

def look(ctx, place):  # place: "" for the first screen; the others are yours to name
    if place.startswith("book/"):
        book = ctx.records.get(place[5:])
        if book is None:
            raise ToolError("There is no such book.")
        return Screen(book["title"], [
            {"type": "facts", "items": [["Pages", book["pages"]]]},
            {"type": "buttons", "items": [{"label": "Remove", "action": "remove", "values": {"book": place[5:]}, "tone": "bad"}]}])
    return Screen("Books", [
        {"type": "rows", "items": [{"title": book["title"], "place": f"book/{id}"} for id, book, at in ctx.records.all()]},
        {"type": "fields", "action": "add", "button": "Add", "items": [
            {"name": "title", "label": "Title"}, {"name": "pages", "label": "Pages"}]}])

def add(ctx, title, pages=0):  # returns what to say about it, or a Screen to show next
    ctx.records.put(title.lower(), {"title": title, "pages": int(pages or 0)})
    return f"{title} is on the list."

def remove(ctx, book):
    ctx.records.delete(book)
    return "Removed."

APP = App("Books", "book", "books to read", look, actions=[
    Action("add", "put a book on the list", add, {"title": "Its title", "pages?": "How many"}),
    Action("remove", "take one off", remove, {"book": "As in its place"}, ask=True)])

- App(title, icon, about, open, actions=[], kinds=[], check=None, every=0); Action(name, about, do, values={}, ask=False, undone=False, users=False); Kind(name, title, about="", important=False).
- ctx.records is the app's own storage: get(id), put(id, {...}), delete(id), all() giving (id, data, when). ctx.by is "her" (you) or "user". ctx.settings are the plugin's settings.
- Action values: name -> what it is, or a JSON schema such as {"type": "boolean"}; a name ending in ? may be left out. ask=True asks the user before you do it, users=True leaves it to them, undone=True says it changes nothing.
- Blocks, each with an optional title: text {text}; note {text, tone: good, bad or info}; facts {items: [[name, value]]}; stats {items: [{label, value, note}]}; list {items: [{text, note, done, time}]}; table {columns, rows}; picture {path or url (a data URL), caption, earlier, later: places a swipe leads to}; rows {items: [{title, note, time, mark, place, icon, picture: a small data URL}], grid: 2 or 3 for pictures side by side}; fields {items: [{name, label, kind: text, long, secret, choice, toggle or when (a time picker: 2026-11-06T17:00, or cron), value, options, note}], action, button, values, look: search or page (to write on)}; toggles {items: [{label, note, on, action, values}]} (the action gets on); buttons {items: [{label, action, values} or {label, place}], tone: bad asks first, main floats over the screen as the thing to do there}; month {month: "2026-12", days: {"24": [titles]}, place: "day/{date}", day: the chosen one, earlier, later}.
- Notifications: kinds=[Kind("due", "Books due", "One has to go back.", important=True)] on the App, then ctx.notify("due", title, text, place). Whether one reaches you at once is the user's toggle; important is only how it starts.
- In the background: check=f, every=3600 on the App runs f(ctx) that often, without you.
- Icons: calendar, note, key, picture, gear, message, mail, bell, book, star, music, clock, cart, game, person.

Once installed, open it and try each action. After a change, plugin_reload.
