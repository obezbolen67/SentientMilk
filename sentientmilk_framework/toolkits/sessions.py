"""Sessions: your conversations in this app (not your agents' or tasks'): list them, read one's summary or its
plain turns, search them, rename or delete one."""

import re
from datetime import datetime

from .. import mentions
from . import ToolContext, ToolError, Toolkit, cap, tool

PAGE = 40  # turns a page; offset reads on
SNIPPET, HITS = 320, 10  # of a turn found (sessions_read shows the whole of it), and how many turns


def _find(ctx: ToolContext, session: str) -> dict:
    try:
        return mentions.find_session(ctx.brain, ctx.app, session)
    except ValueError as exc:
        raise ToolError(str(exc))


def _name(found: dict) -> str:
    return f'{found["id"]} "{mentions.label(found)}"'


@tool(readonly=True, args={"query": "Words in the title or first message (default: all of them)."})
def sessions_list(ctx: ToolContext, query: str = ""):
    """Your conversations in this app, newest first: id, title, turns, when it was last active and a line of
    its summary. Read one with sessions_read."""
    needle, rows = query.strip().casefold(), []
    for found in mentions.chats(ctx.brain, ctx.app):
        if needle not in f"{found['title'] or ''} {found['preview']} {found['id']}".casefold():
            continue
        said = sum(e["role"] == "user" for e in ctx.brain.history(ctx.app, found["id"]))
        line = (_name(found) + (" (this one)" if found["id"] == ctx.session else "")
                + f" · {mentions.plural(said, 'turn')} · last active {mentions.stamp(found['last_active'])}")
        known = mentions.summary(ctx.brain, ctx.app, found["id"])
        rows.append(line + (f" — {mentions.short(known, 120)}" if known else ""))
    return cap(ctx, "\n".join(rows), "sessions") or \
        (f"No conversation matches {query!r}." if needle else "You have no conversations yet.")


@tool(readonly=True, rule_arg="session", args={
    "session": "Its id or exact title.",
    "part": "summary (its card) or turns (what was said, without tool calls).",
    "offset": "For turns: skip this many turns, to read on."})
def sessions_read(ctx: ToolContext, session: str, part: str = "summary", offset: int = 0):
    """Read one of your conversations, including this one: its summary, or its plain turns (user messages and
    your replies, without tool calls), a page at a time."""
    if part not in ("summary", "turns"):
        raise ToolError("part must be summary or turns.")
    found = _find(ctx, session)
    if part == "summary":
        return mentions.card(ctx.brain, ctx.app, ctx.session, "session", found["id"])
    grouped = mentions.turns(ctx.brain, ctx.app, found["id"])
    start = max(0, int(offset or 0))
    page, lines = grouped[start:start + PAGE], []
    for number, entries in enumerate(page, start + 1):
        for index, entry in enumerate(entries):
            lead = f"{number}. " if index == 0 else " " * len(f"{number}. ")
            lines.append(f"{lead}{mentions.speaker(entry)}: {entry['text']}")
    if not grouped:
        return f"{_name(found)} has no turns."
    if start + len(page) < len(grouped):
        lines.append(f"[turns {start + 1}-{start + len(page)} of {len(grouped)}; more with offset={start + len(page)}]")
    return cap(ctx, "\n".join(lines), "turns") or f"{_name(found)} has {len(grouped)} turns; offset={start} is past them."


def _date(value: str, name: str):
    if not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip()).timestamp()
    except ValueError:
        raise ToolError(f"{name}: after and before are dates, like 2026-11-03.") from None


@tool(readonly=True, args={"query": "Words that were said (e.g. 'oat milk'); turns with more of them come first.",
                           "after": "Only from this date on, like 2026-11-03 (optional).",
                           "before": "Only before this date, like 2026-11-10 (optional)."})
def sessions_search(ctx: ToolContext, query: str, after: str = "", before: str = ""):
    """Find what was said in your conversations, including this one, by its words: the turns with most of them
    first, then the newest (session, turn number and when). Nothing found: try other words for it. Read more
    of one with sessions_read(part="turns", offset=...)."""
    words = [re.compile(rf"\b{word}") for word in set(re.findall(r"\w+", query.casefold()))]
    if not words:
        raise ToolError("Say what to find, e.g. query='oat milk'.")
    since, until = _date(after, "after"), _date(before, "before")
    hits = []
    # shortcut: reads every chat's turns at each search; an SQLite FTS index when that gets slow
    for chat in mentions.chats(ctx.brain, ctx.app):
        for number, entries in enumerate(mentions.turns(ctx.brain, ctx.app, chat["id"]), 1):
            at = entries[0]["time"]
            if (since and at < since) or (until and at >= until):
                continue
            text = " ".join(f"{mentions.speaker(entry)}: {entry['text']}" for entry in entries)
            low = text.casefold()
            places = [match.start() for word in words if (match := word.search(low))]
            if places:
                hits.append((len(places), at, f"{_name(chat)} #{number} ({mentions.stamp(at)}): "
                                              f"{_around(text, min(places))}"))
    hits.sort(key=lambda hit: hit[:2], reverse=True)
    return cap(ctx, "\n".join(hit[2] for hit in hits[:HITS]), "search") or \
        f"Nothing in your conversations has the words {query!r}."


def _around(text: str, place: int) -> str:
    """SNIPPET characters of a turn, from a little before ``place``."""
    start = max(0, place - SNIPPET // 4)
    return ("…" if start else "") + text[start:start + SNIPPET] + ("…" if start + SNIPPET < len(text) else "")


@tool(policy="auto", rule_arg="session", args={"session": "Its id or exact title.", "title": "The new title."})
def session_rename(ctx: ToolContext, session: str, title: str):
    """Give one of your conversations a new title (the user sees it in their list)."""
    found = _find(ctx, session)
    try:
        info = ctx.brain.update_session_settings(ctx.app, found["id"], {"title": title})
    except ValueError as exc:
        raise ToolError(str(exc))
    named = info["settings"].get("title", "")
    ctx.brain.notify(ctx.app, found["id"], "session.titled", {"session": found["id"], "title": named})
    return f'Renamed {found["id"]} to "{named}".'


@tool(policy="always", rule_arg="session", args={"session": "Its id or exact title."})
def session_delete(ctx: ToolContext, session: str):
    """Delete one of your conversations with its whole history, for good. The user is asked every time."""
    found = _find(ctx, session)
    if found["id"] == ctx.session:
        raise ToolError("That is the one you are in: it cannot be deleted from inside it.")
    if ctx.brain.session_busy(ctx.app, found["id"]):
        raise ToolError(f"You are working in it right now ({_name(found)} has a turn going on); try when it ends.")
    ctx.brain.delete_session(ctx.app, found["id"])
    ctx.brain.notify(ctx.app, found["id"], "session.deleted", {"session": found["id"]})
    return f"Deleted {_name(found)} and its history."


TOOLKIT = Toolkit("sessions", "Your conversations in this app: list, read, search, rename, delete.",
                  [sessions_list, sessions_read, sessions_search, session_rename, session_delete], part=True)
