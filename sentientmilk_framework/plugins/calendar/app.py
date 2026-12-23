"""Calendar: entries, once or repeating, that run her at their time (scheduler.py keeps and fires them; docs/scheduling.md).
One the user asked for is a promise; one of her own (``mine``) is hers to do, move or drop."""

import calendar
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from sentientmilk_framework.lactea import HER, USER, Action, App, Kind, Screen
from sentientmilk_framework.scheduler import calendar_zone, next_fire
from sentientmilk_framework.toolkits import ToolError

DUE = "due"
WHEN = "Once: 2026-11-06T17:00 or 'in 20m'. Repeating: 'every 2h', or cron for clock times ('0 9 * * 1-5')"
ON = {"type": "boolean"}


def _every(seconds: int) -> str:
    for unit, size in (("d", 86400), ("h", 3600)):
        if seconds % size == 0:
            return f"every {seconds // size}{unit}"
    return f"every {seconds // 60}m"


def _when(entry: dict) -> str:
    """Its rule as ``add`` takes it."""
    return _every(int(entry["spec"])) if entry["kind"] == "every" else entry["spec"]


def _at(entry: dict, stamp: float) -> str:
    return datetime.fromtimestamp(stamp, calendar_zone(entry["timezone"])).strftime("%Y-%m-%d %H:%M %Z")


def _state(entry: dict) -> str:
    if entry["next_at"]:
        return f"next {_at(entry, entry['next_at'])}"
    return f"done, it ran at {_at(entry, entry['last_at'])}" if entry["kind"] == "at" and entry["last_at"] else "paused"


def describe(entry: dict) -> str:
    rule = {"at": f"once at {_at(entry, datetime.fromisoformat(entry['spec']).timestamp())}" if entry["kind"] == "at" else "",
            "every": _when(entry), "cron": f"repeats on cron {entry['spec']}"}[entry["kind"]]
    mine = " (your own)" if entry["payload"].get("mine") else ""
    return (f"Entry {entry['id']} \"{entry['payload']['title']}\"{mine}: {rule}, {_state(entry)}; conversation "
            f"{entry['execution_session']}. Note: {entry['payload']['text']}")


def _entry(ctx, entry) -> dict:
    found = ctx.brain.store.schedule(int(entry)) if str(entry).isdigit() else None
    if found is None:
        raise ToolError(f"There is no entry {entry}: the first screen lists them.")
    return found


CLOCK = re.compile(r"(\d{1,2}) (\d{1,2}) \* \* (\*|1-5|[0-6](?:,[0-6])*)")  # the rules people say in a word or two


def _said(entry: dict) -> str:
    """Its rule as people say it; one with no such words stays as it is written."""
    if entry["kind"] == "every":
        count, unit = re.fullmatch(r"every (\d+)([dhm])", _every(int(entry["spec"]))).groups()
        word = {"d": "day", "h": "hour", "m": "minute"}[unit]
        return f"Every {word}" if count == "1" else f"Every {count} {word}s"
    if entry["kind"] == "at":
        return "Once"
    found = CLOCK.fullmatch(entry["spec"])
    if not found:
        return entry["spec"]
    minute, hour, days = found.groups()
    named = {"*": "Every day", "1-5": "Weekdays"}.get(days) or ", ".join(
        f"{name}s" for number, name in enumerate(calendar.day_name, 1) if str(number % 7) in days)
    return f"{named} at {int(hour):02}:{int(minute):02}"


def _day_name(day: date, today: date) -> str:
    near = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((day - today).days)
    return near or f"{day:%A}, {day.day} {day:%B}" + (f" {day.year}" if day.year != today.year else "")


def _soon(ctx, entry: dict) -> str:
    """When it comes next, for the user: Tomorrow, 17:00."""
    at = datetime.fromtimestamp(entry["next_at"], calendar_zone(entry["timezone"]))
    return f"{_day_name(at.date(), date.fromtimestamp(ctx.now))}, {at:%H:%M}"


def _whose(ctx, entry: dict) -> str:
    return ctx.whose(HER if entry["payload"].get("mine") else USER)


def _row(ctx, entry: dict, when: str) -> dict:
    title, note = entry["payload"]["title"], entry["payload"]["text"]
    return {"title": title, "time": when, "note": note if note != title else "", "mark": _whose(ctx, entry),
            "place": f"entry/{entry['id']}"}


def _days(entry: dict, start: date, end: date) -> dict:
    """{day: its times that day} from ``start`` up to ``end``: what still comes, by its rule (a day's first time is
    enough to place it, so one that comes every minute costs a day no more than a daily one)."""
    zone, found = calendar_zone(entry["timezone"]), {}
    if not entry["next_at"]:
        return found
    at = entry["next_at"]
    while at is not None:
        day = datetime.fromtimestamp(at, zone).date()
        if day >= end:
            break
        if day >= start:
            found[day] = at
        midnight = datetime.combine(max(day + timedelta(days=1), start), datetime.min.time(), zone).timestamp()
        at = next_fire(entry["kind"], entry["spec"], midnight - 1, entry["created"], entry["timezone"])
    return found


def _titles(ctx, start: date) -> dict:
    """What is on each day of the month that begins with ``start``: {"24": [titles]}"""
    end, days = start + timedelta(days=calendar.monthrange(start.year, start.month)[1]), {}
    for entry in ctx.brain.store.schedules():
        for day, at in _days(entry, start, end).items():
            days.setdefault(day.day, []).append((at, entry["payload"]["title"]))
    return {str(day): [title for _, title in sorted(titles)] for day, titles in sorted(days.items())}


def _month(ctx, start: date) -> Screen:
    end = start + timedelta(days=calendar.monthrange(start.year, start.month)[1])
    return Screen(f"{start:%B %Y}", [
        {"type": "month", "month": f"{start:%Y-%m}", "place": "day/{date}", "days": _titles(ctx, start)},
        {"type": "buttons", "items": [{"label": "Earlier", "place": f"month/{start - timedelta(days=1):%Y-%m}"},
                                      {"label": "Later", "place": f"month/{end:%Y-%m}"},
                                      {"label": "New entry", "place": "new"}]}])


def _on(ctx, day: date) -> list:
    """The rows of a day, by their time."""
    came = []
    for entry in ctx.brain.store.schedules():
        at = _days(entry, day, day + timedelta(days=1)).get(day)
        if at:
            came.append((at, entry))
    return [_row(ctx, entry, f"{datetime.fromtimestamp(at, calendar_zone(entry['timezone'])):%H:%M}" +
                 ("" if entry["kind"] == "at" else ", " + ctx.say(_when(entry), _said(entry).lower())))
            for at, entry in sorted(came, key=lambda item: item[0])]


def _plan(ctx, day: date) -> Screen:
    """The user's: the month with ``day`` chosen and what is on it, then what comes after it, and what rests."""
    today, start = date.fromtimestamp(ctx.now), day.replace(day=1)
    after = start + timedelta(days=calendar.monthrange(start.year, start.month)[1])
    entries = ctx.brain.store.schedules()
    coming = sorted((entry for entry in entries if entry["next_at"]), key=lambda entry: entry["next_at"])
    later = [_row(ctx, entry, _soon(ctx, entry)) for entry in coming
             if datetime.fromtimestamp(entry["next_at"], calendar_zone(entry["timezone"])).date() > day]
    rest = [_row(ctx, entry, "Paused" if _state(entry) == "paused" else f"Done {_at(entry, entry['last_at'])[:16]}")
            for entry in entries if not entry["next_at"]]
    return Screen("Calendar", [
        {"type": "month", "month": f"{start:%Y-%m}", "place": "day/{date}", "day": day.isoformat(), "days": _titles(ctx, start),
         "earlier": f"month/{start - timedelta(days=1):%Y-%m}", "later": f"month/{after:%Y-%m}"},
        {"type": "rows", "title": _day_name(day, today), "items": _on(ctx, day)},
        *({"type": "rows", "title": title, "items": rows}
          for title, rows in (("Coming up", later), ("Done or paused", rest)) if rows),
        {"type": "buttons", "items": [
            {"label": "New entry", "place": f"new/{max(day, today).isoformat()}", "tone": "main"}]}])


def _day(ctx, day: date) -> Screen:
    return Screen(f"{day:%A, %d %B %Y}", [
        {"type": "rows", "items": _on(ctx, day)},
        {"type": "buttons", "items": [{"label": "The month", "place": f"month/{day:%Y-%m}"},
                                      {"label": "New entry", "place": f"new/{day.isoformat()}"}]}])


def _when_field(ctx, value: str) -> dict:
    return {"name": "when", "label": "When", "value": value, **({"note": WHEN} if ctx.by == HER else {"kind": "when"})}


def _new(ctx, day: str = "") -> Screen:
    now = datetime.fromtimestamp(ctx.now)
    if day and day != now.date().isoformat():
        value = f"{day}T09:00"
    else:  # the next full hour
        value = f"{now + timedelta(hours=1):%Y-%m-%dT%H}:00" if day or ctx.by == USER else ""
    return Screen("New entry", [
        {"type": "fields", "action": "add", "button": "Add", "items": [
            {"name": "title", "label": "Title"}, _when_field(ctx, value),
            {"name": "note", "label": "Note", "kind": "long", "note": "What she does then, and what to tell you"}]}])


def _open(ctx, entry: dict) -> Screen:
    payload, values = entry["payload"], {"entry": entry["id"]}
    facts = {"type": "facts", "items": [["Entry", entry["id"]], ["Whose", _whose(ctx, entry)], ["When", _when(entry)],
                                        ["Now", _state(entry)], ["Timezone", entry["timezone"]],
                                        ["Conversation", entry["execution_session"]]]}
    fields = {"type": "fields", "action": "change", "button": "Save", "values": values, "items": [
        {"name": "title", "label": "Title", "value": payload["title"]}, _when_field(ctx, _when(entry)),
        {"name": "note", "label": "Note", "kind": "long", "value": payload["text"]}]}
    toggle = {"label": "On", "on": entry["enabled"], "action": "change", "values": values}
    buttons = {"type": "buttons", "items": [{"label": "Delete", "action": "delete", "values": values, "tone": "bad"}]}
    if ctx.by == HER:
        return Screen(payload["title"], [facts, fields, {"type": "toggles", "items": [toggle]}, buttons])
    toggle["note"] = f"{_said(entry)}. Next: {_soon(ctx, entry)}" if entry["next_at"] else _state(entry).capitalize()
    return Screen(payload["title"], [{"type": "toggles", "items": [toggle]}, fields,
                                     {**facts, "items": [facts["items"][index] for index in (1, 4)]}, buttons])


def look(ctx, place):
    kind, _, where = place.partition("/")
    try:
        if kind == "month":
            today = date.fromtimestamp(ctx.now)
            first = date.fromisoformat(f"{where}-01") if where else today.replace(day=1)
            return _month(ctx, first) if ctx.by == HER else _plan(ctx, today if today.replace(day=1) == first else first)
        if kind == "day":
            day = date.fromisoformat(where) if where else date.fromtimestamp(ctx.now)
            return _day(ctx, day) if ctx.by == HER else _plan(ctx, day)
        if kind == "new":
            return _new(ctx, date.fromisoformat(where).isoformat() if where else "")
    except (ValueError, OverflowError):
        raise ToolError("Calendar has the places month/2026-12, day/2026-12-24, entry/<number> and new.")
    if kind == "entry":
        return _open(ctx, _entry(ctx, where))
    if place:
        raise ToolError("Calendar has the places month/2026-12, day/2026-12-24, entry/<number> and new.")
    if ctx.by == USER:
        return _plan(ctx, date.fromtimestamp(ctx.now))
    entries = ctx.brain.store.schedules()
    coming = sorted((entry for entry in entries if entry["next_at"]), key=lambda entry: entry["next_at"])
    others = [entry for entry in entries if not entry["next_at"]]
    today = date.fromtimestamp(ctx.now)
    return Screen("Calendar", [
        {"type": "buttons", "items": [{"label": "New entry", "place": "new"}, {"label": "Month", "place": f"month/{today:%Y-%m}"}]},
        {"type": "rows", "title": "Coming", "items": [_row(ctx, entry, _at(entry, entry["next_at"])) for entry in coming]},
        *([{"type": "rows", "title": "Done or paused", "items": [_row(ctx, entry, _state(entry)) for entry in others]}]
          if others else [])])


def add(ctx, when, title, note="", timezone="", mine=False):
    try:
        entry = ctx.brain.scheduler.create(
            ctx.host, ctx.session or "main", when, note.strip() or title, title=title, timezone=timezone,
            created_by="model" if ctx.by == HER else "app",
            more={"device": {"app": ctx.app.name, "kind": DUE, "place": "entry/{id}"}, **({"mine": True} if mine and ctx.by == HER else {})})
    except ValueError as exc:
        raise ToolError(str(exc))
    return "Added. " + describe(entry)


def change(ctx, entry, when=None, title=None, note=None, timezone=None, on=None):
    found = _entry(ctx, entry)
    given = {"when": None if when is None or when.strip() in ("", _when(found)) else when, "title": title, "text": note,
             "timezone": timezone or None, "enabled": on}
    changes = {key: value for key, value in given.items() if value is not None}
    if not changes:
        return "Nothing changed."
    try:
        return "Changed. " + describe(ctx.brain.scheduler.update(found["id"], **changes))
    except ValueError as exc:
        raise ToolError(str(exc))


def delete(ctx, entry):
    found = _entry(ctx, entry)
    ctx.brain.scheduler.delete(found["id"])
    return f"Deleted: {found['payload']['title']}. Its conversation stays."


APP = App("Calendar", "calendar", "work for later, once or repeating, reminders included", look, actions=[
    Action("add", "add an entry", add, {"when": WHEN, "title": "A short name", "note?": "What to do then",
                                        "timezone?": "IANA, e.g. Europe/Warsaw", "mine?": ON}, ask=True, undone=True),
    Action("change", "move, rewrite, pause (on=false) or resume one", change, {
        "entry": "Its number", "when?": WHEN, "title?": "", "note?": "", "timezone?": "", "on?": ON}, ask=True),
    Action("delete", "delete one", delete, {"entry": "Its number"})],
    kinds=[Kind(DUE, "Entries due", "An entry's time has come.", important=True)],
    guide=(Path(__file__).parent / "guide.md").read_text(encoding="utf-8"))
