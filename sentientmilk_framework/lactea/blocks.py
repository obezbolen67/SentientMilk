"""What an app's screen is made of: blocks, the same for her (text) and the user (MilkChan's window draws each kind).
``check`` says what is wrong with a screen an app returned; ``text`` is how she reads it. What only says how the window draws
a block (icon, grid, look, tone, earlier and later) is not in her text."""

import json
import re
from typing import Any, Dict, List

MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
FIELDS = ("text", "long", "secret", "choice", "toggle", "when")  # when: a time or a rule, as the calendar takes it

# kind -> what it must have: {key: type}
KINDS: Dict[str, Dict[str, Any]] = {
    "text": {"text": str},
    "note": {"text": str},  # and tone: good, bad, info
    "facts": {"items": list},  # [name, value] pairs
    "stats": {"items": list},  # {label, value, note?}
    "list": {"items": list},  # {text, note?, done?, time?}
    "table": {"rows": list},  # and columns
    # path (a file) or url (a data URL), caption?; earlier?, later?: places a swipe leads to
    "picture": {},
    # {title, note?, time?, mark?, place?, app?}: opens that screen (of another app); picture?: a small one, icon?: both only
    # drawn. grid: 2 or 3: the pictures side by side, 3 without their words
    "rows": {"items": list},
    # {name, label, kind?, value?, options?, note?}; button; values: sent along; as: the filled ones go as one value;
    # look: search (one line, sent with Enter) or page (a sheet to write on, saved as one leaves it)
    "fields": {"items": list, "action": str},
    "toggles": {"items": list},  # {label, note?, on, action, values?}: the action gets the values and ``on``
    "buttons": {"items": list},  # {label, action, values?} or {label, place}; tone?: bad (asks first), main (floats over the screen)
    "month": {"month": str, "days": dict},  # days: {"24": [titles]}; place: "day/{date}" opens a day; day?: the chosen one;
    # earlier?, later?: places of the months beside it
}


def _is_item(kind: str, item: Any) -> bool:
    if kind == "facts":
        return isinstance(item, (list, tuple)) and len(item) == 2
    if kind == "rows":
        return isinstance(item, dict) and bool(item.get("title"))
    if kind == "list":
        return isinstance(item, dict) and bool(item.get("text"))
    if kind == "stats":
        return isinstance(item, dict) and "value" in item
    if kind == "fields":
        return isinstance(item, dict) and bool(item.get("name")) and item.get("kind", "text") in FIELDS
    if kind == "toggles":
        return isinstance(item, dict) and bool(item.get("label") and item.get("action"))
    return isinstance(item, dict) and bool(item.get("label") and (item.get("action") or "place" in item))


def check(written: Any) -> List[dict]:
    """The blocks as the device passes them on: a secret field never carries its value. ValueError says what is wrong."""
    if not isinstance(written, list):
        raise ValueError("a screen's blocks must be a list")
    checked = []
    for block in written:
        if not isinstance(block, dict) or block.get("type") not in KINDS:
            named = block.get("type") if isinstance(block, dict) else block
            raise ValueError(f"there is no block of type {named!r}: the types are {', '.join(KINDS)}")
        kind = block["type"]
        for key, wanted in KINDS[kind].items():
            if not isinstance(block.get(key), wanted):
                raise ValueError(f"a {kind} block needs {key}: a {wanted.__name__}")
        if "items" in KINDS[kind]:
            for item in block["items"]:
                if not _is_item(kind, item):
                    raise ValueError(f"a {kind} block has a wrong item: {json.dumps(item, ensure_ascii=False, default=str)[:200]}")
        if kind == "month" and not MONTH.fullmatch(block["month"]):
            raise ValueError("a month block needs month as YYYY-MM")
        if kind == "picture" and not (block.get("path") or block.get("url")):
            raise ValueError("a picture block needs a path or a url")
        if kind == "fields":
            block = {**block, "items": [{**item, "value": ""} if item.get("kind") == "secret" else item
                                        for item in block["items"]]}
        checked.append(block)
    return checked


def _call(item: dict) -> str:
    """What a button or toggle does, as she would call it."""
    values = item.get("values") or {}
    return item["action"] + (f" {json.dumps(values, ensure_ascii=False)}" if values else "")


def _noted(text: Any, *more: Any) -> str:
    return " - ".join(str(part) for part in (text, *more) if part not in (None, ""))


def _leads(item: dict) -> str:
    where = ", ".join(f"{key}: {item[key]}" for key in ("app", "place") if item.get(key))
    return f" [{where}]" if where else ""


def _text(block: dict) -> str:
    kind, items = block["type"], block.get("items") or []
    if kind in ("text", "note"):
        return block["text"]
    if kind == "facts":
        return "\n".join(f"{name}: {value}" for name, value in items)
    if kind == "stats":
        return "\n".join(_noted(f"{item.get('label', '')}: {item['value']}", item.get("note")) for item in items)
    if kind == "list":
        return "\n".join(("- " if item.get("done") is None else "[x] " if item["done"] else "[ ] ") +
                         _noted(item["text"], item.get("time"), item.get("note")) for item in items)
    if kind == "table":
        return "\n".join(" | ".join(str(cell) for cell in row) for row in [block.get("columns") or [], *block["rows"]] if row)
    if kind == "picture":
        return "[Picture] " + _noted(block.get("caption"), block.get("path"))
    if kind == "rows":
        return "\n".join("- " + _noted(item["title"], item.get("time"), item.get("mark"), item.get("note")) +
                         _leads(item) for item in items) or "(nothing)"
    if kind == "fields":
        lines = [f"{item.get('label') or item['name']}: " + (
            "(hidden)" if item.get("kind") == "secret" else str(item.get("value", "")) or "(empty)") for item in items]
        return "\n".join(lines)
    if kind == "toggles":
        return "\n".join("- " + _noted(f"{item['label']}: {'on' if item.get('on') else 'off'}", item.get("note")) +
                         f" [{_call(item)}]" for item in items)
    if kind == "buttons":
        return "\n".join(f"- {item['label']} [{_call(item) if item.get('action') else 'place: ' + item['place']}]"
                         for item in items)
    days = sorted(block["days"].items(), key=lambda day: int(day[0]))
    return block["month"] + "\n" + ("\n".join(f"{day}: {'; '.join(titles)}" for day, titles in days) or "(nothing)")


def text(blocks: List[dict]) -> str:
    """The screen as she reads it."""
    return "\n\n".join(filter(None, ((f"{block['title']}\n" if block.get("title") else "") + _text(block) for block in blocks)))
