"""What an act changed on a screen, the same for her browser (a page's lines) and her computer use (a window's): what
changed in a view's lines (words_changed), and waiting for a part to change and then to settle (until_changed). What
stands on a screen is hers to read, from its things, their places and its picture: nothing here knows any kind of
content (the user, 2026-12-22: finders of boards, their squares and what stands on them were taken out)."""

import difflib
import re
import time
from typing import Callable, List, Optional, Sequence, Tuple

PLACE = re.compile(r"@(-?\d+),(-?\d+)(?= \d+x\d+)")  # a thing's place in a view's line
TOGETHER = 3  # things that moved by the same amount are one line (a list scrolled), from this many
CHANGES = 0.6  # a reply shows the whole page or window when more of it than this changed


def remade(line: str) -> str:
    """A view's line as it reads without its ids, its links' queries and long numbers (an ad's serial): the same for
    a thing made anew."""
    return re.sub(r"\be\d+\b|\d{8,}", "e", re.sub(r"\?[^\s\"]*", "", line))


def moved_together(changed: List[str]) -> Tuple[List[str], List[str]]:
    """The changed lines without those of things that only moved, together (what was scrolled), and a line for each such
    move."""
    was = {PLACE.sub("@", line[2:]): line for line in changed if line[0] == "-" and PLACE.search(line)}
    moves: dict = {}
    for line in changed:
        old = was.get(PLACE.sub("@", line[2:])) if line[0] == "+" and re.search(r"\be\d+\b", line) else None
        if old:
            (x, y), (left, top) = (map(int, PLACE.search(one).groups()) for one in (line, old))
            moves.setdefault((x - left, y - top), []).append((old, line))
    told = []
    for (x, y), pairs in moves.items():
        if len(pairs) >= TOGETHER:
            gone = {line for pair in pairs for line in pair}
            changed = [line for line in changed if line not in gone]
            names = ", ".join(re.search(r"\be\d+\b", line).group() for _old, line in pairs)
            told.append(f"Moved together by {x:+d},{y:+d}, else as before: {names}.")
    return changed, told


def words_changed(before: Optional[Sequence[str]], now: Sequence[str], what: str) -> Tuple[str, bool]:
    """What an act changed in a view's lines, for its reply, and whether nothing did. All of the ``what`` (page,
    window) when most of it changed or there is no ``before``. Things made anew the same but for their ids (an ad
    drawn again) are one line, their new ids, while they keep their order."""
    whole = f"The {what} now:\n" + ("\n".join(now) or f"(The {what} shows nothing.)")
    if before is None:
        return whole, False
    changed, anew = [], []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, before, now, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        gone, new, again = list(range(a, b)), [], {}  # again: a line made anew -> what it was
        for at in range(c, d):
            same = next((old for old in gone if remade(before[old]) == remade(now[at])), None)
            if same is not None and before[same] != now[at]:
                gone.remove(same)
                again[at] = same
            else:
                new.append(at)
        if list(again.values()) != sorted(again.values()):  # the same things in another order (a list sorted): news
            gone, new, again = list(range(a, b)), list(range(c, d)), {}
        anew += [name for at in again for name in re.findall(r"\be\d+\b", now[at])[:1]]
        changed += ["- " + before[old] for old in gone] + ["+ " + now[at] for at in new]
    made = [f"Made anew, the same but for their ids: {', '.join(anew)}."] if anew else []
    changed, moves = moved_together(changed)
    if moves and not changed:
        return "\n".join(moves + made), False
    made = moves + made
    if not changed:
        return "\n".join([f"Nothing changed {'on' if what == 'page' else 'in'} the {what}."] + made), True
    if len(changed) > CHANGES * max(len(now), 1):
        return whole, False
    return "\n".join(["Changed (+ new, - gone; the rest is as before):"] + changed + made), False


def until_changed(look: Callable[[], object], same: Callable[[object, object], bool], seconds: float,
                  settle: float = 0.6, step: float = 0.15, stop: Optional[Callable[[], bool]] = None) -> Optional[float]:
    """Seconds until what ``look`` sees changed (and then stayed the same for ``settle`` seconds: a piece that
    slides, a list that fills), or None when it did not change within ``seconds``."""
    began = time.monotonic()
    first = last = look()
    changed = quiet = None
    while time.monotonic() - began < seconds:
        if stop is not None and stop():
            return None
        time.sleep(step)
        now = look()
        if changed is None:
            if not same(first, now):
                changed = quiet = time.monotonic()
                last = now
            continue
        if same(last, now):
            if time.monotonic() - quiet >= settle:
                break
        else:
            last, quiet = now, time.monotonic()
    return None if changed is None else changed - began
