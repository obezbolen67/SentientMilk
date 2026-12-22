"""What she sees on a screen: one way for her browser (a page's elements) and her computer use (a window's controls
and pixels), so both name, place, act on and report things alike.

- **Layout.** A group whose things stand on a regular lattice (a board's pieces, a grid of cells or icons, a
  calendar) has places: its slots, r1c1 at its top left, targets as "e18 r3c5" even where nothing stands. The
  lattice comes from the things' own boxes (a page's elements: laid_out) or, in pixels, from long straight lines
  evenly spaced (drawn lines, the edges of a board's squares: ruled).
- **Looks.** What has no name is named by its look: the same picture gets the same name on every square and in
  every reply (Looks), as a page names a picture by its file. A look that is a glyph is read as its text by the
  reader the caller has (Windows' OCR in MilkChan): new looks are laid out in a row, two heights apart, and read in
  one go, since an OCR engine reads no lone glyph (measured: 12 of 12 digits, 3 ms; a whole board read at once
  merged neighbouring squares, "8" and "1" as "81").
- **Places.** The slot a point is in, and whether it is on the border of two (a point on a border lands on
  either: she once moved the pawn beside the bishop she meant).
- **Changes.** What an act changed in a view's lines (words_changed), and in a grid, slot by slot (grid_changes);
  waiting for a part to change waits for a change and then for it to settle (until_changed).

Boxes are (left, top, right, bottom) in the caller's pixels: a page's, or the screen's."""

import difflib
import itertools
import re
import time
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy
from PIL import Image

Box = Tuple[float, float, float, float]
Reader = Callable[[Image.Image], List[Tuple[Box, str]]]  # the text an image shows: (its box, the text) each

SIDE = 12  # pixels: the least side of a slot
LEAST = 2  # slots a laid out group has at least, each way
EVEN = 0.12  # how far (a share of the spacing) a thing or a line may be from where an even spacing puts it
BORDER = 3  # pixels from a slot's edge within which a point is on the border of two
CHANGES = 0.6  # a reply shows the whole page or window when more of it than this changed
SLOT = re.compile(r'\b(?:(e\d+)[\s.:]*)?r(\d+)\s*c(\d+)\b', re.I)


# ============== Words ==============

def remade(line: str) -> str:
    """A view's line as it reads without its ids, its links' queries and long numbers (an ad's serial): the same for
    a thing made anew."""
    return re.sub(r"\be\d+\b|\d{8,}", "e", re.sub(r"\?[^\s\"]*", "", line))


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
    if not changed:
        return "\n".join([f"Nothing changed {'on' if what == 'page' else 'in'} the {what}."] + made), True
    if len(changed) > CHANGES * max(len(now), 1):
        return whole, False
    return "\n".join(["Changed (+ new, - gone):"] + changed + made), False


# ============== Layout ==============

class Grid(NamedTuple):
    """A lattice of slots: the edges of its columns and rows (one more than there are)."""
    xs: Tuple[float, ...]
    ys: Tuple[float, ...]

    @property
    def box(self) -> Box:
        return self.xs[0], self.ys[0], self.xs[-1], self.ys[-1]

    @property
    def columns(self) -> int:
        return len(self.xs) - 1

    @property
    def rows(self) -> int:
        return len(self.ys) - 1

    def slot(self, row: int, column: int) -> Box:
        """The box of the slot in ``row`` and ``column``, counted from 1 (r1c1 is the top left)."""
        return self.xs[column - 1], self.ys[row - 1], self.xs[column], self.ys[row]

    def middle(self, row: int, column: int) -> Tuple[float, float]:
        left, top, right, bottom = self.slot(row, column)
        return (left + right) / 2, (top + bottom) / 2

    def at(self, x: float, y: float) -> Optional[Tuple[int, int]]:
        """The (row, column) a point is in, or None outside."""
        if not (self.xs[0] <= x < self.xs[-1] and self.ys[0] <= y < self.ys[-1]):
            return None
        return next(i for i in range(1, len(self.ys)) if y < self.ys[i]), next(
            i for i in range(1, len(self.xs)) if x < self.xs[i])

    def border(self, x: float, y: float) -> Optional[str]:
        """The slot across the border a point is on (BORDER pixels from an inner edge), or None."""
        place = self.at(x, y)
        if place is None:
            return None
        row, column = place
        left, top, right, bottom = self.slot(row, column)
        for near, (r, c) in ((x - left, (row, column - 1)), (right - x, (row, column + 1)),
                             (y - top, (row - 1, column)), (bottom - y, (row + 1, column))):
            if near <= BORDER and 1 <= r <= self.rows and 1 <= c <= self.columns:
                return slot_name(r, c)
        return None

    def same_place(self, other: 'Grid') -> bool:
        """The same slots where they were, a few pixels aside: one grid seen again."""
        if (self.rows, self.columns) != (other.rows, other.columns):
            return False
        near = max(6.0, (self.xs[-1] - self.xs[0]) / self.columns / 6)
        return all(abs(a - b) <= near for a, b in zip(self.box, other.box))

    def shifted(self, dx: float, dy: float) -> 'Grid':
        return Grid(tuple(x + dx for x in self.xs), tuple(y + dy for y in self.ys))

    def words(self) -> str:
        return f'{self.rows}x{self.columns}'


def slot_name(row: int, column: int) -> str:
    return f'r{row}c{column}'


def slot_target(target: str) -> Optional[Tuple[Optional[str], int, int]]:
    """A target naming a slot ("e18 r3c5", "e18.r3c5", "r3c5"): (the group's id or None, row, column)."""
    found = SLOT.fullmatch(target.strip())
    return (found[1].lower() if found[1] else None, int(found[2]), int(found[3])) if found else None


def laid_out(boxes: Sequence[Box], frame: Optional[Box] = None) -> Optional[Grid]:
    """The lattice a group's things stand on, from their boxes (and the group's own box, ``frame``): things of one
    size whose places are whole steps of that size apart; None when they are not laid out so. The frame's edges
    are the lattice's when they fall on its steps (a board whose empty squares are no things)."""
    sized = [box for box in boxes if box[2] - box[0] >= SIDE and box[3] - box[1] >= SIDE]
    if len(sized) < 3:
        return None
    width = float(numpy.median([b[2] - b[0] for b in sized]))
    height = float(numpy.median([b[3] - b[1] for b in sized]))
    cells = [b for b in sized if abs(b[2] - b[0] - width) <= EVEN * width and abs(b[3] - b[1] - height) <= EVEN * height]
    if len(cells) < 3:
        return None
    xs = _steps([b[0] for b in cells], width, None if frame is None else (frame[0], frame[2]))
    ys = _steps([b[1] for b in cells], height, None if frame is None else (frame[1], frame[3]))
    if xs is None or ys is None or len(xs) - 1 < LEAST or len(ys) - 1 < LEAST:
        return None
    return Grid(tuple(xs), tuple(ys))


def _steps(starts: Sequence[float], step: float, frame: Optional[Tuple[float, float]]) -> Optional[List[float]]:
    """The edges of a lattice one way from where its things start: each a whole number of steps from the first;
    reaching the frame's ends when those are whole steps away too."""
    origin = min(starts)
    if any(abs((s - origin) / step - round((s - origin) / step)) > EVEN for s in starts):
        return None
    first, last = 0, max(round((s - origin) / step) for s in starts) + 1
    if frame is not None:
        before, after = (origin - frame[0]) / step, (frame[1] - origin) / step
        if abs(before - round(before)) <= EVEN and abs(after - round(after)) <= EVEN and round(after) >= last:
            first, last = -round(before), round(after)
    return [origin + index * step for index in range(first, last + 1)]


EDGE = 40  # sum of the channels' steps between neighbouring pixels that is an edge
GAP = 8  # pixels a line may break for: where a line crosses it, antialiasing
NEAR = 4  # pixels apart that edges are one line (the two sides of a thick line)
HELD = 0.5  # share of a line that shows between the outer lines it crosses
CROSSED = 0.8  # share of the points beside a lattice's crossings that its lines hold


def ruled(image: Image.Image, origin: Tuple[float, float] = (0, 0)) -> List[Grid]:
    """The lattices in a picture, biggest first: a family of long, evenly spaced lines of one extent crossed by
    another whose extent matches. Drawn lines are such lines, and the edges of a board's squares of two colours,
    and inner lines alone (tic-tac-toe: the ends give the outer slots). Text, pictures and icons never span such a
    family, so they make none. Boxes in the caller's pixels (``origin``: the picture's top left)."""
    rgb = numpy.asarray(image.convert('RGB'), dtype=numpy.int16)
    if rgb.shape[0] < 3 * SIDE or rgb.shape[1] < 3 * SIDE:
        return []
    across = numpy.abs(numpy.diff(rgb, axis=1)).sum(axis=2) > EDGE
    down = numpy.abs(numpy.diff(rgb, axis=0)).sum(axis=2) > EDGE
    least = 3 * SIDE - 2 * GAP
    upright, level = _lines(across, least), _lines(down.T, least)
    columns, rows = _families(upright), _families(level)
    found: List[Grid] = []
    for (xs, top, bottom), (ys, left, right) in itertools.chain(
            itertools.product(columns, rows), ((one, other) for one in columns for other in _held(down.T, one)),
            ((other, one) for one in rows for other in _held(across, one))):
        grid = _cross(xs, (top, bottom), ys, (left, right))
        if grid is None or grid.rows < 3 or grid.columns < 3 or not _crossed(grid, across, down):
            continue
        xs = _grown(grid.xs, across, grid.ys, down.T)  # both ways' lines may be broken: this may be a part of it
        grid = Grid(xs, _grown(grid.ys, down.T, xs, across))
        if grid not in found:
            found.append(grid)
    kept: List[Grid] = []
    for grid in sorted(found, key=lambda g: -g.rows * g.columns):  # a board, not its parts too (sudoku's boxes)
        if not any(_overlap(grid.box, other.box) for other in kept):
            kept.append(grid)
    return [grid.shifted(origin[0], origin[1]) for grid in kept]


def _lines(edges: numpy.ndarray, least: int) -> List[Tuple[float, int, int]]:
    """Long straight runs down the columns of an edge map, breaks of GAP pixels joined: (column, first row, last
    row + 1). Runs a few columns apart along the same rows are one line, where its longest are: what stands beside
    a line has short edges of its own there, and neither moves it nor makes it longer."""
    height, width = edges.shape
    closed = edges.copy()
    for shift in range(1, GAP + 1):  # an edge up to GAP pixels below keeps a run going
        closed[:-shift] |= edges[shift:]
    padded = numpy.zeros((height + 2, width), dtype=numpy.int8)
    padded[1:-1] = closed
    change = numpy.diff(padded, axis=0)
    starts, ends = numpy.nonzero(change == 1), numpy.nonzero(change == -1)
    start_order, end_order = numpy.lexsort((starts[0], starts[1])), numpy.lexsort((ends[0], ends[1]))
    first, column, last = starts[0][start_order] + GAP, starts[1][start_order], ends[0][end_order]
    long = (last - first) >= least
    runs = sorted(zip(column[long].tolist(), first[long].tolist(), last[long].tolist()),
                  key=lambda run: (run[1] - run[2], run))  # the longest first
    lines: List[List[float]] = []  # sum of x, count, top, bottom
    near: Dict[int, List[List[float]]] = {}  # by the column of its longest run
    for x, top, bottom in runs:
        line = next((line for by in range(x - NEAR, x + NEAR + 1) for line in near.get(by, ())
                     if min(bottom, line[3]) - max(top, line[2]) > 0.5 * (bottom - top)), None)
        if line is None:
            lines.append([x, 1, top, bottom])
            near.setdefault(x, []).append(lines[-1])
        elif bottom - top > 0.5 * (line[3] - line[2]):
            line[:] = line[0] + x, line[1] + 1, min(line[2], top), max(line[3], bottom)
    return [(line[0] / line[1] + 0.5, int(line[2]), int(line[3])) for line in lines]


def _held(edges: numpy.ndarray, family: Tuple[List[float], int, int]) -> List[Tuple[List[float], int, int]]:
    """The family that crosses this one, by how much of each line across it shows (``edges``: with those lines
    upright): what stands over a line, as a piece bigger than its square, leaves bits of it too short to count."""
    places, start, end = family
    if len(places) < 3:
        return []
    first, last = int(places[0]), int(places[-1]) + 1
    shown = numpy.nonzero(edges[first:last, max(0, start - NEAR):end + NEAR].mean(axis=0) >= HELD)[0]
    lines = [group for group in numpy.split(shown, numpy.nonzero(numpy.diff(shown) > NEAR)[0] + 1) if len(group)]
    return _families([(float(group.mean()) + max(0, start - NEAR) + 0.5, first, last) for group in lines])


def _grown(places: Sequence[float], edges: numpy.ndarray, others: Sequence[float],
           crossing: numpy.ndarray) -> Tuple[int, ...]:
    """A lattice's lines one way (``edges``: with them upright) and those a step farther out that show across it
    and that the ``others`` (``crossing``: with those upright) reach."""
    places, step = list(places), (places[-1] - places[0]) / (len(places) - 1)
    across = edges[int(others[0]):int(others[-1])]
    for end, way in ((0, -1), (-1, 1)):
        while True:
            place = round(places[end] + way * step)
            shown = across[:, max(0, place - NEAR):max(0, place + NEAR)].mean(axis=0)
            if not len(shown) or shown.max() < HELD:
                break
            place = max(0, place - NEAR) + int(shown.argmax()) + 1
            between = crossing[int(min(place, places[end])):int(max(place, places[end]))]
            if numpy.mean([between[:, max(0, int(o) - NEAR):int(o) + NEAR].any(axis=1) for o in others]) < HELD:
                break
            places = [place] + places if way < 0 else places + [place]
    return tuple(int(p) for p in places)


def _crossed(grid: Grid, across: numpy.ndarray, down: numpy.ndarray) -> bool:
    """Whether the lines go on through their crossings, as a lattice's do: the sides of cards with room between
    them end there, and what only _edges makes up has none."""
    def share(edges, places, others) -> float:  # of the points beside the crossings, those on a line
        reach = int(max(4, min(GAP + 4, (others[1] - others[0]) / 4)))
        beside = [int(o) + side * d for o in others[1:-1] for d in range(3, reach + 1) for side in (-1, 1)]
        return float(numpy.mean([edges[beside, max(0, int(p) - NEAR):int(p) + NEAR].any(axis=1)
                                 for p in places[1:-1]]))
    return min(share(across, grid.xs, grid.ys), share(down.T, grid.ys, grid.xs)) >= CROSSED


def _families(lines: Sequence[Tuple[float, int, int]]) -> List[Tuple[List[float], int, int]]:
    """Evenly spaced lines of one extent: (their places, the extent's start, its end), the longest run in each
    group of lines that start and end together. Two lines count: a tic-tac-toe board's inner lines."""
    groups: List[List[Tuple[float, int, int]]] = []
    for line in sorted(lines, key=lambda one: (one[1], one[2])):
        near = max(GAP + 2, 0.05 * (line[2] - line[1]))
        group = next((g for g in groups if abs(g[0][1] - line[1]) <= near and abs(g[0][2] - line[2]) <= near), None)
        if group is None:
            groups.append([line])
        else:
            group.append(line)
    families = []
    for group in groups:
        places = sorted(line[0] for line in group)
        best: List[float] = []
        for i, start in enumerate(places):
            for j in range(i + 1, len(places)):
                step = places[j] - start
                if step < SIDE:
                    continue
                chain, want = [start, places[j]], places[j] + step
                for place in places[j + 1:]:
                    if abs(place - want) <= max(2.0, EVEN * step):
                        chain.append(place)
                        want = place + step
                    elif place > want + EVEN * step:
                        break
                if len(chain) > len(best) or len(chain) == len(best) and chain[1] - chain[0] < best[1] - best[0]:
                    best = chain
        if len(best) >= 2:
            families.append((best, min(line[1] for line in group), max(line[2] for line in group)))
    return families


def _cross(xs: List[float], down: Tuple[int, int], ys: List[float], across: Tuple[int, int]) -> Optional[Grid]:
    """A lattice from upright lines at ``xs`` running ``down`` and level ones at ``ys`` running ``across``, when
    each family spans the other."""
    (left, right), (top, bottom) = across, down
    step_x, step_y = (xs[-1] - xs[0]) / (len(xs) - 1), (ys[-1] - ys[0]) / (len(ys) - 1)
    slack_x, slack_y = max(GAP + 2, EVEN * step_x), max(GAP + 2, EVEN * step_y)
    if not (left <= xs[0] + slack_x and right >= xs[-1] - slack_x and top <= ys[0] + slack_y
            and bottom >= ys[-1] - slack_y):
        return None
    edges_x, edges_y = _edges(xs, left, right, step_x), _edges(ys, top, bottom, step_y)
    return None if edges_x is None or edges_y is None else Grid(tuple(edges_x), tuple(edges_y))


def _edges(lines: List[float], start: int, end: int, step: float) -> Optional[List[float]]:
    """The edges of a lattice's slots one way: its lines, and whole slots on past the outer ones as far as the
    crossing lines reach (inner lines only, as tic-tac-toe; or outer lines broken by what stands over them, as
    pieces drawn bigger than their squares); None when the slots are not even."""
    edges = [float(x) for x in lines]
    slack = max(GAP + 2, EVEN * step)
    loose = max(slack, 0.2 * step)
    for side, room in ((0, edges[0] - start), (1, end - edges[-1])):
        if room <= slack:
            continue
        slots = round(room / step)
        if slots < 1 or abs(room - slots * step) > loose:
            return None
        for _ in range(slots):
            if side:
                edges.append(edges[-1] + step)
            else:
                edges.insert(0, edges[0] - step)
    if any(abs(b - a - step) > loose for a, b in zip(edges, edges[1:])):
        return None
    return [round(edge) for edge in edges]


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# ============== Looks ==============

INSET = 0.04  # share of a slot's side left out on each side when reading what stands in it: its edge lines
RING = 0.08  # share of a slot's side, just inside its edges, whose median colour is its ground
INK = 60  # sum of the channels a pixel differs from the ground by to be part of what stands there
EMPTY = 0.02  # share of a slot's inside that differs, below which it is empty
EDGEWAYS = 0.25  # how far from a slot's middle (a share of its side) a small mark is a note by its edge
APART_PART = 0.25  # share of the main shape's box a separate part has at least to be part of what stands there
BLOCKS = 12  # blocks each way of a look's shape and colours
SHAPE, HUE = 0.2, 0.12  # how far apart two looks' shapes (share of what is drawn) and colours may be, and be one
APART = 90  # sum of the channels a slot's ground differs from the usual by to be coloured apart


class Look(NamedTuple):
    shape: numpy.ndarray  # BLOCKS x BLOCKS: how much of each block is drawn
    colour: numpy.ndarray  # BLOCKS x BLOCKS x 3: the drawn pixels' mean colour in each
    token: str  # its text, or #n
    words: str  # its colours in words
    small: bool  # much smaller than where it stands (a dot)


class Looks:
    """The looks seen on one screen (a window, a tab), each named once: the same picture keeps its name in every
    view and reply. ``reader``: what reads text in a picture (None: looks are only numbered)."""

    def __init__(self, reader: Optional[Reader] = None) -> None:
        self.reader = reader
        self.known: List[Look] = []
        self.pictures = 0

    def match(self, shape: numpy.ndarray, colour: numpy.ndarray) -> Optional[Look]:
        return next((look for look in self.known if _alike(shape, colour, look.shape, look.colour)), None)

    def name(self, drawn: Sequence['Drawn']) -> List[str]:
        """The tokens of what is drawn, in order: known looks by their names, new ones read in one go and named."""
        tokens: List[Optional[str]] = []
        new: List[List] = []  # [drawn, indexes]
        for index, thing in enumerate(drawn):
            look = self.match(thing.shape, thing.colour)
            if look is not None:
                tokens.append(look.token)
                continue
            tokens.append(None)
            group = next((g for g in new if _alike(thing.shape, thing.colour, g[0].shape, g[0].colour)), None)
            if group is None:
                new.append([thing, [index]])
            else:
                group[1].append(index)
        texts = _read([group[0].shade for group in new], self.reader) if new else []
        for (thing, indexes), text in zip(new, texts):
            if not text:
                self.pictures += 1
            look = Look(thing.shape, thing.colour, text or f'#{self.pictures}', _colours(thing.pixels), thing.small)
            self.known.append(look)
            for index in indexes:
                tokens[index] = look.token
        return [token or '' for token in tokens]

    def described(self, token: str) -> str:
        look = next((look for look in self.known if look.token == token), None)
        return '' if look is None else look.words + (', small' if look.small else '')


class Drawn(NamedTuple):
    """What stands on a ground: its look's shape and colours, itself dark on light (for reading), its pixels, and
    whether it is much smaller than where it stands."""
    shape: numpy.ndarray
    colour: numpy.ndarray
    shade: numpy.ndarray
    pixels: numpy.ndarray
    small: bool


def _alike(shape_a, colour_a, shape_b, colour_b) -> bool:
    drawn = (shape_a.sum() + shape_b.sum()) / 2
    if drawn <= 0:
        return False
    if numpy.abs(shape_a - shape_b).sum() / drawn > SHAPE:
        return False
    solid = numpy.minimum(shape_a, shape_b) > 0.6  # colours where both are drawn through, not their edges
    return not solid.any() or numpy.abs(colour_a - colour_b).sum(axis=2)[solid].mean() / 765 <= HUE


def drawn_on(rgb: numpy.ndarray, ground: numpy.ndarray, inset: float = INSET) -> Optional[Drawn]:
    """What stands in a part of a picture (``rgb``, an array) apart from its ``ground`` colour; None when nothing
    does. ``inset``: share of each side left out (a slot's edges and lines)."""
    height, width = rgb.shape[:2]
    inset_y, inset_x = round(inset * height), round(inset * width)
    inside = rgb[inset_y:height - inset_y, inset_x:width - inset_x]
    if inside.shape[0] < 4 or inside.shape[1] < 4:
        return None
    away = numpy.abs(inside - ground).sum(axis=2)
    mask = away > INK
    if mask.mean() < EMPTY:
        return None
    mask = _main(mask)
    if mask.mean() < EMPTY:
        return None
    shape, colour = _blocks(inside, mask)
    ys, xs = numpy.nonzero(mask)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    tall, wide = mask.shape
    small = max(box[2] - box[0], box[3] - box[1]) < 0.45 * min(tall, wide)
    if small and max(abs((box[0] + box[2]) / 2 - wide / 2) / wide, abs((box[1] + box[3]) / 2 - tall / 2) / tall) > EDGEWAYS:
        return None  # a small mark by its edge is a note on the slot (a board's coordinate), not what stands there
    shade = numpy.clip(255 - away, 0, 255).astype(numpy.uint8)
    shade[~mask] = 255
    solid = mask.copy()  # its colours are those of its body, not of its edges blended with the ground
    solid[1:, :] &= mask[:-1, :]
    solid[:-1, :] &= mask[1:, :]
    solid[:, 1:] &= mask[:, :-1]
    solid[:, :-1] &= mask[:, 1:]
    body = inside[solid] if solid.sum() >= 0.2 * mask.sum() else inside[mask]
    return Drawn(shape, colour, shade[box[1]:box[3], box[0]:box[2]], body, small)


def ground_of(rgb: numpy.ndarray) -> numpy.ndarray:
    """A slot's ground colour: the median of a ring just inside its edges (past its lines)."""
    height, width = rgb.shape[:2]
    inner = max(2, round(RING * min(height, width)))
    band = max(1, inner // 2)
    ring = numpy.concatenate([
        rgb[inner:inner + band, inner:width - inner].reshape(-1, 3),
        rgb[height - inner - band:height - inner, inner:width - inner].reshape(-1, 3),
        rgb[inner:height - inner, inner:inner + band].reshape(-1, 3),
        rgb[inner:height - inner, width - inner - band:width - inner].reshape(-1, 3)])
    return numpy.median(ring, axis=0)


def ground_around(rgb: numpy.ndarray, box: Tuple[int, int, int, int], band: int = 3) -> numpy.ndarray:
    """The colour around a box in a picture: the median of a band just outside it."""
    left, top, right, bottom = box
    height, width = rgb.shape[:2]
    outer = (max(0, left - band), max(0, top - band), min(width, right + band), min(height, bottom + band))
    part = rgb[outer[1]:outer[3], outer[0]:outer[2]]
    keep = numpy.ones(part.shape[:2], dtype=bool)
    keep[top - outer[1]:bottom - outer[1], left - outer[0]:right - outer[0]] = False
    ring = part[keep]
    return numpy.median(ring, axis=0) if len(ring) else numpy.median(rgb.reshape(-1, 3), axis=0)


def _blocks(inside: numpy.ndarray, mask: numpy.ndarray) -> Tuple[numpy.ndarray, numpy.ndarray]:
    size = (BLOCKS, BLOCKS)
    shape = numpy.asarray(Image.fromarray(mask.astype(numpy.float32)).resize(size, Image.Resampling.BOX))
    colour = numpy.stack([numpy.asarray(Image.fromarray((inside[:, :, channel] * mask).astype(numpy.float32)).resize(
        size, Image.Resampling.BOX)) for channel in range(3)], axis=2)
    with numpy.errstate(invalid='ignore', divide='ignore'):
        colour = numpy.where(shape[..., None] > 0, colour / shape[..., None], 0.0)
    return shape.astype(float), colour


def _main(mask: numpy.ndarray) -> numpy.ndarray:
    """What stands in a slot without what is beside it: its biggest shape, the parts inside that shape's box (the
    dots and holes of a glyph), and other big parts (the second digit of 12). Left out: a coordinate in a corner,
    the tip of a piece below drawn bigger than its square."""
    parts = components(mask)
    if len(parts) <= 1:
        return mask
    def size(box):
        return (box[2] - box[0]) * (box[3] - box[1])
    main = max(parts, key=size)
    kept = numpy.zeros_like(mask)
    for box in parts:
        inside = main[0] <= box[0] and main[1] <= box[1] and box[2] <= main[2] and box[3] <= main[3]
        if box == main or inside or size(box) >= APART_PART * size(main):
            kept[box[1]:box[3], box[0]:box[2]] = True
    return mask & kept


def components(mask: numpy.ndarray) -> List[Tuple[int, int, int, int]]:
    """The boxes (left, top, right, bottom; right and bottom past the last pixel) of the groups of True pixels
    that touch, diagonals too. Each row's runs are joined to the runs they touch in the row above (union-find):
    the work follows the runs, not the pixels."""
    height, width = mask.shape
    padded = numpy.zeros((height, width + 2), dtype=numpy.int8)
    padded[:, 1:-1] = mask
    change = numpy.diff(padded, axis=1)
    rows_s, starts = numpy.nonzero(change == 1)
    rows_e, ends = numpy.nonzero(change == -1)  # past the run's last pixel
    parent = list(range(len(starts)))
    boxes = [[int(s), int(r), int(e), int(r) + 1] for r, s, e in zip(rows_s, starts, ends)]

    def root(run: int) -> int:
        while parent[run] != run:
            parent[run] = parent[parent[run]]
            run = parent[run]
        return run

    by_row: Dict[int, List[int]] = {}
    for index, row in enumerate(rows_s.tolist()):
        by_row.setdefault(row, []).append(index)
    for row, runs in by_row.items():
        above = by_row.get(row - 1, [])
        cursor = 0
        for run in runs:
            start, end = boxes[run][0], boxes[run][2]
            while cursor < len(above) and boxes[above[cursor]][2] < start:  # ends before (diagonals touch)
                cursor += 1
            index = cursor
            while index < len(above) and boxes[above[index]][0] <= end:
                a, b = root(above[index]), root(run)
                if a != b:
                    parent[a] = b
                index += 1
    merged: Dict[int, List[int]] = {}
    for run, box in enumerate(boxes):
        top = root(run)
        if top not in merged:
            merged[top] = list(box)
        else:
            whole = merged[top]
            whole[0], whole[1] = min(whole[0], box[0]), min(whole[1], box[1])
            whole[2], whole[3] = max(whole[2], box[2]), max(whole[3], box[3])
    return [tuple(box) for box in merged.values()]


def _read(shades: List[numpy.ndarray], reader: Optional[Reader]) -> List[str]:
    """The text of each glyph (dark on light), laid out in a row two heights apart and read in one go; a reading is
    kept only when the text, drawn in a common font, has the glyph's shape: an OCR engine reads pictures as letters
    too (a pawn as "2", a knight as "4"), and those shapes are far from the letters' (measured: digits 0.14 to 0.26
    from their reading, pieces 0.41 to 0.76)."""
    if reader is None or not shades:
        return [''] * len(shades)
    tall = max(shade.shape[0] for shade in shades)
    times = -(-ROW // len(shades))  # a digit just put in comes alone, and no engine reads a lone glyph
    copies = _sheet_reading(list(shades) * times, reader, min(3.0, max(1.0, 32 / max(1, tall))))
    readings = [max(read, key=read.count) if (read := [text for text in copies[at::len(shades)] if text]) else ''
                for at in range(len(shades))]
    return [text if text and _written(shade < 255, text) else _shaped(shade < 255)
            for shade, text in zip(shades, readings)]


FONTS = ('arial.ttf', 'arialbd.ttf', 'segoeui.ttf', 'times.ttf', 'consola.ttf', 'verdana.ttf', 'DejaVuSans.ttf')
ROW = 6  # glyphs a sheet to read has at least: fewer are laid out more than once
WRITTEN = 0.33  # how far a glyph's shape may be from its reading drawn in a font, and be that text
_fonts: List = []


def _written(mask: numpy.ndarray, text: str) -> bool:
    """Whether a glyph has the shape of ``text`` drawn in one of the common fonts."""
    from PIL import ImageDraw, ImageFont

    if not _fonts:
        for name in FONTS:
            try:
                _fonts.append(ImageFont.truetype(name, 60))
            except OSError:
                continue
        _fonts.append(ImageFont.load_default(size=60))
    glyph = _cover(mask)
    for font in _fonts:
        left, top, right, bottom = font.getbbox(text)
        picture = Image.new('L', (max(1, right - left) + 20, max(1, bottom - top) + 20), 0)
        ImageDraw.Draw(picture).text((10 - left, 10 - top), text, fill=255, font=font)
        drawn = _cover(numpy.asarray(picture) > 128)
        if drawn is not None and glyph is not None and                 numpy.abs(glyph - drawn).sum() / ((glyph.sum() + drawn.sum()) / 2) <= WRITTEN:
            return True
    return False


SURE, MARGIN = 0.12, 0.2  # a glyph OCR gave nothing for is the one character this near, the others this much farther
_characters: List[Tuple[str, numpy.ndarray]] = []


def _shaped(mask: numpy.ndarray) -> str:
    """The letter or digit a glyph is by its shape alone, when OCR reads nothing or something else (a lone "1",
    read as nothing or as "l": measured 0.08 from
    "1" and 0.54 from the next); '' unless one character is that near and every other far (a white queen came
    0.06 from both "l" and "I")."""
    from PIL import ImageDraw

    glyph = _cover(mask)
    if glyph is None:
        return ''
    if not _characters:
        _written(mask, '0')  # the fonts
        for character in '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz':
            for font in _fonts:
                left, top, right, bottom = font.getbbox(character)
                picture = Image.new('L', (max(1, right - left) + 20, max(1, bottom - top) + 20), 0)
                ImageDraw.Draw(picture).text((10 - left, 10 - top), character, fill=255, font=font)
                drawn = _cover(numpy.asarray(picture) > 128)
                if drawn is not None:
                    _characters.append((character, drawn))
    nearest: Dict[str, float] = {}
    for character, drawn in _characters:
        far = float(numpy.abs(glyph - drawn).sum() / ((glyph.sum() + drawn.sum()) / 2))
        nearest[character] = min(nearest.get(character, far), far)
    ranked = sorted(nearest.items(), key=lambda item: item[1])
    return ranked[0][0] if ranked[0][1] <= SURE and ranked[1][1] >= ranked[0][1] + MARGIN else ''


def _cover(mask: numpy.ndarray) -> Optional[numpy.ndarray]:
    """How much of each of BLOCKS x BLOCKS blocks of a mask's own box is drawn."""
    ys, xs = numpy.nonzero(mask)
    if not len(ys):
        return None
    part = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(numpy.float32)
    return numpy.asarray(Image.fromarray(part).resize((BLOCKS, BLOCKS), Image.Resampling.BOX))


def _sheet_reading(shades: List[numpy.ndarray], reader: Reader, zoom: float) -> List[str]:
    pictures = [Image.fromarray(shade).resize((max(1, round(shade.shape[1] * zoom)), max(1, round(shade.shape[0] * zoom))),
                                              Image.Resampling.LANCZOS) for shade in shades]
    tall = max(picture.height for picture in pictures)
    gap, per_row = 2 * tall, 12
    rows = [pictures[i:i + per_row] for i in range(0, len(pictures), per_row)]
    width = max(sum(p.width for p in row) + gap * (len(row) + 1) for row in rows)
    sheet = Image.new('L', (width, (2 * len(rows) + 1) * tall), 255)
    places: List[Tuple[int, int, int, int]] = []
    for number, row in enumerate(rows):
        x, y = gap, (2 * number + 1) * tall
        for picture in row:
            sheet.paste(picture, (x, y + (tall - picture.height) // 2))
            places.append((x, y, x + picture.width, y + tall))
            x += picture.width + gap
    try:
        found = reader(sheet.convert('RGB'))
    except Exception:  # no reading: the looks keep their numbers
        return [''] * len(shades)
    texts: List[List[Tuple[float, float, str]]] = [[] for _ in shades]
    for (left, top, right, bottom), text in found:
        x, y = (left + right) / 2, (top + bottom) / 2
        under = [i for i, (x0, y0, x1, y1) in enumerate(places)
                 if left <= (x0 + x1) / 2 <= right and y0 - tall / 2 <= y <= y1 + tall / 2]
        characters = ''.join(text.split())
        if len(under) > 1:  # several glyphs read as one word: a character each
            if len(characters) == len(under):
                for i, character in zip(under, characters):
                    texts[i].append((top, left, character))
            continue
        index = next((i for i, (x0, y0, x1, y1) in enumerate(places)
                      if x0 - gap / 2 <= x <= x1 + gap / 2 and y0 - tall / 2 <= y <= y1 + tall / 2), None)
        if index is not None and any(c.isalnum() for c in text):
            texts[index].append((top, left, text.strip()))
    return [' '.join(text for _, _, text in sorted(words)) for words in texts]


HUES = ((15, 'red'), (45, 'orange'), (70, 'yellow'), (165, 'green'), (195, 'teal'), (255, 'blue'), (290, 'purple'),
        (345, 'pink'), (361, 'red'))


def colour(rgb: Sequence[float]) -> str:
    """A colour's everyday name: "green", "dark grey", "dark blue"... as a person would say it."""
    import colorsys

    hue, saturation, value = colorsys.rgb_to_hsv(*(float(channel) / 255 for channel in rgb[:3]))
    if value < 0.08:
        return 'black'
    if saturation < 0.25:
        return 'white' if value > 0.85 else 'grey' if value > 0.45 else 'dark grey'
    name = next(name for limit, name in HUES if hue * 360 < limit)
    return ('dark ' if value < 0.45 else '') + name


def _colours(pixels: numpy.ndarray) -> str:
    """The colours of what is drawn, in words: the most of it, and another that is a fair part."""
    names: Dict[str, int] = {}
    for pixel in pixels[::max(1, len(pixels) // 400)]:
        name = colour(pixel)
        names[name] = names.get(name, 0) + 1
    ranked = sorted(names.items(), key=lambda item: -item[1])
    total = sum(names.values())
    return ' and '.join([name for name, count in ranked[:2] if count >= 0.2 * total] or [ranked[0][0]])


# ============== What a grid shows ==============

class Reading(NamedTuple):
    """What a grid's slots hold, row by row ('' when empty), and the slots coloured apart (row, column): the
    colour's name."""
    tokens: Tuple[Tuple[str, ...], ...]
    apart: Dict[Tuple[int, int], str]


def read_slots(image: Image.Image, grid: Grid, looks: Looks, origin: Tuple[float, float] = (0, 0)) -> Reading:
    """What each slot of ``grid`` holds in ``image`` (whose top left is ``origin``): its look, and its ground."""
    rgb = numpy.asarray(image.convert('RGB'), dtype=numpy.int16)
    grounds: Dict[Tuple[int, int], numpy.ndarray] = {}
    places, drawn = [], []
    for row in range(1, grid.rows + 1):
        for column in range(1, grid.columns + 1):
            left, top, right, bottom = (round(v - o) for v, o in zip(grid.slot(row, column), tuple(origin) * 2))
            part = rgb[max(0, top):max(0, bottom), max(0, left):max(0, right)]
            if part.shape[0] < 4 or part.shape[1] < 4:
                continue
            ground = ground_of(part)
            grounds[(row, column)] = ground
            thing = drawn_on(part, ground)
            if thing is not None:
                places.append((row, column))
                drawn.append(thing)
    named = dict(zip(places, looks.name(drawn)))
    tokens = tuple(tuple(named.get((row, column), '') for column in range(1, grid.columns + 1))
                   for row in range(1, grid.rows + 1))
    return Reading(tokens, _apart(grounds))


def _apart(grounds: Dict[Tuple[int, int], numpy.ndarray]) -> Dict[Tuple[int, int], str]:
    """The slots whose ground is not the usual one for their place: one colour for all, or two alternating."""
    if not grounds:
        return {}
    classes = {parity: numpy.median([g for (r, c), g in grounds.items() if (r + c) % 2 == parity], axis=0)
               for parity in (0, 1) if any((r + c) % 2 == parity for r, c in grounds)}
    if len(classes) < 2 or numpy.abs(classes[0] - classes[1]).sum() <= APART:
        usual = numpy.median(list(grounds.values()), axis=0)
        classes = {0: usual, 1: usual}
    return {place: colour(ground) for place, ground in grounds.items()
            if numpy.abs(ground - classes[(place[0] + place[1]) % 2]).sum() > APART}


def grid_lines(key: str, grid: Grid, reading: Reading, looks: Looks, where: Callable[[float, float], Tuple]) -> List[str]:
    """A grid in a view: its id and place (``where``: a point of the caller's to its place in the picture she
    gets), its rows, its slots coloured apart, and what its looks are like."""
    (left, top), (right, bottom) = where(grid.xs[0], grid.ys[0]), where(grid.xs[-1], grid.ys[-1])
    wide = max([1] + [len(token) for row in reading.tokens for token in row])
    rows = [f'  r{number}: ' + ' '.join((token or '.').ljust(wide) for token in row).rstrip()
            for number, row in enumerate(reading.tokens, 1)]
    head = (f'{key} grid {grid.words()} at {round(left)},{round(top)} to {round(right)},{round(bottom)}, each slot '
            f'{(right - left) / grid.columns:.0f}x{(bottom - top) / grid.rows:.0f}; r1c1 is its top left, "." an empty '
            f'slot; act on a slot as "{key} r3c2":')
    return [head] + rows + apart_line(reading.apart) + _legend(reading, looks)


def apart_line(apart: Dict[Tuple[int, int], str]) -> List[str]:
    if not apart:
        return []
    by_colour: Dict[str, List[str]] = {}
    for (row, column), name in sorted(apart.items()):
        by_colour.setdefault(name, []).append(slot_name(row, column))
    return ['  coloured apart: ' + '; '.join(f'{" ".join(names)} ({name})' for name, names in by_colour.items())]


def _legend(reading: Reading, looks: Looks) -> List[str]:
    counts: Dict[str, int] = {}
    for row in reading.tokens:
        for token in row:
            if token:
                counts[token] = counts.get(token, 0) + 1
    shown = [look for look in looks.known if look.token in counts]
    pictures = [f'{look.token} {look.words}{", small" if look.small else ""} ({counts[look.token]})'
                for look in shown if look.token.startswith('#')]
    written: Dict[str, List[str]] = {}
    for look in shown:
        if not look.token.startswith('#') and look.token not in written.get(look.words, []):
            written.setdefault(look.words, []).append(look.token)
    out = ['  pictures: ' + '; '.join(pictures)] if pictures else []
    if len(written) > 1:  # the same text in more than one colour: a puzzle's given digits and the ones put in
        out.append('  text by colour: ' + '; '.join(f'{" ".join(tokens)} {words}' for words, tokens in written.items()))
    return out


def grid_changes(before: Reading, after: Reading) -> List[str]:
    """What changed in a grid, slot by slot, and in its slots coloured apart."""
    said = [f'{slot_name(row, column)} {was or "."} → {now or "."}'
            for row, (old, new) in enumerate(zip(before.tokens, after.tokens), 1)
            for column, (was, now) in enumerate(zip(old, new), 1) if was != now]
    now_apart = sorted(place for place in after.apart if before.apart.get(place) != after.apart[place])
    no_longer = sorted(set(before.apart) - set(after.apart))
    if now_apart:
        said.append('now coloured apart: ' + ' '.join(f'{slot_name(*p)} ({after.apart[p]})' for p in now_apart))
    if no_longer:
        said.append('no longer coloured apart: ' + ' '.join(slot_name(*p) for p in no_longer))
    return said


# ============== Places ==============

def slot_words(x: float, y: float, grids: Dict[str, Grid]) -> str:
    """Where a point is in the grids she was shown, for a reply: " (r7c5 of e9)", and the slot across when it is
    on a border, where it may land on either side (a point on a square's edge moved the pawn beside the bishop
    she meant); '' outside them."""
    for key, grid in grids.items():
        place = grid.at(x, y)
        if place is None:
            continue
        across = grid.border(x, y)
        return f' ({slot_name(*place)} of {key}' + (
            f', on its border with {across}: it may land on either; a slot as the target ("{key} '
            f'{slot_name(*place)}") is its middle)' if across else ')')
    return ''


# ============== Changes over time ==============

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
