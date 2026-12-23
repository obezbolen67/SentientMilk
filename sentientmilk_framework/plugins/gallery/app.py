"""Gallery: a link to every picture she received, whoever or whatever gave it. The device tells it of each as it comes
(Device.pictures); nothing is copied. A link leads to the chat's record, which keeps the picture as she saw it, and to its
file when it came from one. A picture seen again is the same one, listed where it came first."""

import base64
import functools
import hashlib
import io
import threading
from pathlib import Path

from sentientmilk_framework import transport
from sentientmilk_framework.lactea import USER, Action, App, Screen
from sentientmilk_framework.lactea.device import ago
from sentientmilk_framework.toolkits import ToolError

PAGE = 60  # pictures on a screen; the rest a press away
THUMB = (360, 270)
_writing = threading.Lock()  # what comes and what the check drops


def came(ctx, data):
    """Pictures came into a conversation: {host, session, event, at, pictures: [{url, source, about, path}]}."""
    where = {key: data[key] for key in ("host", "session", "event", "at")}
    for index, picture in enumerate(data["pictures"]):
        id = hashlib.sha256(picture["url"].encode("utf-8")).hexdigest()[:16]
        place = {**where, "index": index, **{key: picture[key] for key in ("source", "about", "path")}}
        with _writing:
            kept = ctx.records.get(id) or {"places": []}
            ctx.records.put(id, {"places": kept["places"] + [place]})


def follow(ctx):
    """Links whose file or record is gone lose that part; those with neither go."""
    with _writing:
        pictures = _pictures(ctx)
        for id, places in pictures.items():
            left = []
            for place in places:
                path = place["path"] if place["path"] and Path(place["path"]).is_file() else ""
                if place["record"] or path:
                    left.append({**{key: value for key, value in place.items() if key != "record"}, "path": path})
            if left:
                ctx.records.put(id, {"places": left})
            else:
                ctx.records.delete(id)
        for id, _, _ in ctx.records.all():
            if id not in pictures:
                ctx.records.delete(id)


def _pictures(ctx) -> dict:
    """{id: its places that still are}, each with whether the chat still has the ``record``."""
    kept = {id: data["places"] for id, data, _ in ctx.records.all()}
    there = ctx.brain.store.event_times({place["event"] for places in kept.values() for place in places})
    found = {}
    for id, places in kept.items():
        places = [{**place, "record": there.get(place["event"]) == place["at"]} for place in places]
        places = [place for place in places if place["record"] or place["path"]]
        if places:
            found[id] = places
    return found


def _url(ctx, places: list) -> str:
    """The picture itself: as she received it, or from its file once no chat has it."""
    for place in places:
        if place["record"]:
            content = ctx.brain.store.event(place["event"])["content"]
            return [block["image_url"]["url"] for block in content if block["type"] == "image_url"][place["index"]]
    for place in places:
        try:
            return transport.picture_file(place["path"], ctx.brain.config.values()["image_pixels"])
        except (OSError, ValueError):
            pass
    raise ToolError("This picture is gone: neither its chat nor its file is there any more.")


@functools.lru_cache(maxsize=4096)
def _small(url_of) -> str:
    from PIL import Image

    try:
        with Image.open(io.BytesIO(base64.b64decode(url_of.url().split(",", 1)[1]))) as image:
            image.draft("RGB", (THUMB[0] * 2, THUMB[1] * 2))
            image = image.convert("RGB")
            image.thumbnail(THUMB, Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()
    except (OSError, ValueError, IndexError, ToolError):
        return ""  # shown by its words


class _Thumb:
    """A picture by its id, for the cache: it is read only when it is not in it."""

    def __init__(self, ctx, id: str, places: list):
        self.id, self.url = id, lambda: _url(ctx, places)

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        return self.id == other.id


def _chat(ctx, place: dict) -> str:
    found = ctx.brain.store.find_session(place["host"], place["session"])
    return (found["settings"].get("title") or place["session"]) if found else "a deleted chat"


def _source(ctx, place: dict) -> str:
    if place["source"] == USER:
        return ctx.say("the user", "you")
    return ctx.say(place["source"], place["source"].replace("_", " "))  # a tool's name, readable


def _name(place: dict) -> str:
    said = Path(place["path"]).name if place["path"] else " ".join(place["about"].split())
    return (said if len(said) <= 90 else said[:89] + "…") or "a picture"


def _row(ctx, id: str, places: list, **more) -> dict:
    return {"title": _name(places[0]), "time": ago(places[0]["at"], ctx.now), "place": f"picture/{id}", **more,
            **({"picture": _small(_Thumb(ctx, id, places))} if ctx.by == USER else {})}


def _group(place: dict) -> tuple:
    return place["host"], place["session"], place["source"]


def _newest(pictures: dict) -> list:
    return sorted(pictures.items(), key=lambda item: -item[1][0]["at"])


def _groups(ctx, pictures: dict) -> list:
    """The first screen's rows: what came together is one."""
    groups = {}
    for id, places in _newest(pictures):
        groups.setdefault(_group(places[0]), []).append((id, places))
    rows = []
    for group in groups.values():
        id, places = group[0]
        row = _row(ctx, id, places)
        if len(group) > 1:
            row.update(title=f"{len(group)} pictures", place=f"from/{id}")
        rows.append({**row, "title": f"{_chat(ctx, places[0])}: {row['title']}", "note": f"from {_source(ctx, places[0])}"})
    return rows


def look(ctx, place):
    kind, _, where = place.partition("/")
    pictures = _pictures(ctx)
    if not place:
        return Screen("Gallery", [
            {"type": "fields", "look": "search", "action": "find", "button": "Find", "items": [{"name": "words", "label": "Find"}]},
            {"type": "rows", "grid": 2, "items": _groups(ctx, pictures)}])
    id, _, start = where.partition("/")
    if kind not in ("from", "picture") or id not in pictures or (start and not start.isdigit()):
        raise ToolError(f"Gallery has no place {place!r}: its screens name the places, picture/<id> and from/<id>.")
    places = pictures[id]
    first = places[0]
    rows = [item for item in _newest(pictures) if _group(item[1][0]) == _group(first)]
    if kind == "picture":
        at = next(number for number, (other, _) in enumerate(rows) if other == id)
        beside = {name: f"picture/{rows[number][0]}" for name, number in (("later", at - 1), ("earlier", at + 1))
                  if 0 <= number < len(rows)}
        return Screen(Path(first["path"]).name or "Picture", [
            {"type": "picture", "url": _url(ctx, places), "caption": " ".join(first["about"].split()), **beside},
            {"type": "facts", "items": [
                ["From", _source(ctx, first)], ["Chat", _chat(ctx, first)], ["When", ago(first["at"], ctx.now)],
                *([["File", first["path"]]] if first["path"] else []),
                *([["Seen", f"{len(places)} times"]] if len(places) > 1 else [])]}])
    start = int(start or 0)
    return Screen(f"{_chat(ctx, first)}, from {_source(ctx, first)}", [
        {"type": "rows", "grid": 3, "items": [_row(ctx, *item) for item in rows[start:start + PAGE]]},
        *([{"type": "buttons", "items": [{"label": f"Earlier ones ({len(rows) - start - PAGE})", "place": f"from/{id}/{start + PAGE}"}]}]
          if len(rows) > start + PAGE else [])])


def find(ctx, words):
    wanted = words.lower().split()
    rows = []
    for id, places in _newest(_pictures(ctx)):
        first = places[0]
        text = " ".join([first["about"], first["path"], first["source"], _chat(ctx, first)]).lower()
        if all(word in text for word in wanted):
            rows.append(_row(ctx, id, places, note=f"from {_source(ctx, first)}, {_chat(ctx, first)}") if len(rows) < PAGE else None)
    if not rows:  # the words are those it came with, not what it shows: what there is says more than nothing
        return Screen(f"Pictures with {words!r}", [
            {"type": "text", "text": "None came with all of these words. The newest there are:"},
            {"type": "rows", "grid": 2, "items": _groups(ctx, _pictures(ctx))[:PAGE]}])
    more = len(rows) - PAGE
    return Screen(f"Pictures with {words!r}", [
        {"type": "rows", "grid": 2, "items": [row for row in rows if row]},
        *([{"type": "text", "text": f"And {more} older ones: more words find fewer."}] if more > 0 else [])])


APP = App("Gallery", "picture", "every picture you received, from anyone or any tool", look, hears={"picture": came},
          check=follow, every=3600, actions=[
    Action("find", "find pictures by the words, file, tool or chat they came with", find, {"words": "Words"}, undone=True)])
