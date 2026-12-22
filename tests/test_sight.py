"""sight.py: lattices from things' boxes and from drawn lines, looks named once, slots as places, and what changed."""
import itertools
import random
import time

import drawn_screens as drawn
import numpy
import pytest
from PIL import Image, ImageDraw, ImageFont

from sentientmilk_framework import sight


def test_things_laid_out_evenly_have_slots_and_the_frame_gives_the_empty_ones():
    pieces = [(20, 20, 120, 120), (220, 220, 320, 320), (220, 20, 320, 120)]
    grid = sight.laid_out(pieces, (20, 20, 320, 320))
    assert grid == sight.Grid((20, 120, 220, 320), (20, 120, 220, 320))
    assert grid.middle(2, 2) == (170, 170) and grid.at(25, 300) == (3, 1) and grid.at(400, 30) is None
    assert sight.laid_out([(0, 0, 50, 50), (70, 0, 120, 50), (13, 60, 63, 110)]) is None  # not on one lattice
    assert sight.laid_out([(0, 0, 50, 50), (50, 0, 100, 50)]) is None  # two make no grid


def test_a_point_on_a_border_names_the_slot_across_and_a_slot_is_a_target():
    grid = sight.Grid((0, 100, 200, 300), (0, 100, 200, 300))
    assert grid.border(101, 150) == 'r2c1' and grid.border(150, 150) is None and grid.border(150, 198) == 'r3c2'
    assert sight.slot_words(101, 150, {'e9': grid}) == (' (r2c2 of e9, on its border with r2c1: it may land on '
                                                       'either; a slot as the target ("e9 r2c2") is its middle)')
    assert sight.slot_words(150, 150, {'e9': grid}) == ' (r2c2 of e9)' and sight.slot_words(900, 9, {'e9': grid}) == ''
    assert sight.slot_target('e18 r3c5') == ('e18', 3, 5) and sight.slot_target('E18.R3C5') == ('e18', 3, 5)
    assert sight.slot_target('r10c2') == (None, 10, 2) and sight.slot_target('e18') is None


def test_drawn_lattices_are_found_and_text_makes_none():
    chess = sight.ruled(drawn.chess())
    assert [(g.rows, g.columns, g.box) for g in chess] == [(8, 8, (60, 50, 572, 562))]
    assert [(g.rows, g.columns) for g in sight.ruled(drawn.sudoku())] == [(9, 9)]  # not its 3x3 boxes too
    assert [(g.rows, g.columns) for g in sight.ruled(drawn.tic_tac_toe())] == [(3, 3)]  # inner lines only
    assert sight.ruled(drawn.no_board()) == []
    assert sight.ruled(drawn.chess(), origin=(100, 10))[0].box == (160, 60, 672, 572)  # in the caller's pixels


@pytest.mark.parametrize("size", [0.9, 1.15, 1.4])
def test_a_board_is_found_whole_however_its_pieces_stand_over_its_lines(size):
    dice = random.Random(3)
    for _ in range(8):  # pieces bigger than their squares, with edges of their own along the lines
        image = Image.new('RGB', (560, 560), (48, 46, 43))
        draw = ImageDraw.Draw(image)
        for row, column in itertools.product(range(8), repeat=2):
            x, y = 24 + 64 * column, 24 + 64 * row
            draw.rectangle((x, y, x + 63, y + 63), fill=(115, 149, 82) if (row + column) % 2 else (235, 236, 208))
        for place in dice.sample(range(64), 24):
            x, y = 56 + 64 * (place % 8), 56 + 64 * (place // 8)
            shade, half = dice.choice([(30, 30, 30), (250, 250, 250)]), 32 * size
            draw.polygon((x, y - half, x + half / 2, y + half, x - half / 2, y + half), fill=shade, outline=(20, 20, 20))
        assert [(g.rows, g.columns, round(g.box[0]), round(g.box[3])) for g in sight.ruled(image)] == [(8, 8, 24, 536)]


def test_cards_in_rows_are_no_lattice_and_boards_side_by_side_are_two():
    cards, boards = Image.new('RGB', (700, 500), (240, 240, 240)), Image.new('RGB', (700, 300), (255, 255, 255))
    draw = ImageDraw.Draw(cards)
    for row, column in itertools.product(range(3), range(4)):
        x, y = 20 + 160 * column, 20 + 150 * row
        draw.rectangle((x, y, x + 143, y + 133), fill=(255, 255, 255), outline=(90, 90, 90))
    assert sight.ruled(cards) == []
    draw = ImageDraw.Draw(boards)
    for left in (20, 360):
        for index in range(8):
            draw.line((left + 40 * index, 20, left + 40 * index, 220), fill=(60, 60, 60))
        for index in range(6):
            draw.line((left, 20 + 40 * index, left + 280, 20 + 40 * index), fill=(60, 60, 60))
    assert sorted((g.rows, g.columns, round(g.box[0], -1)) for g in sight.ruled(boards)) == [(5, 7, 20), (5, 7, 360)]


def test_the_same_look_has_one_name_on_every_square_and_in_every_reading():
    looks = sight.Looks()  # no reader: pictures are numbered
    image = drawn.chess(tinted=((6, 4), (4, 4)))
    grid = sight.ruled(image)[0]
    reading = sight.read_slots(image, grid, looks)
    rows = reading.tokens
    assert all(not token for row in rows[2:6] for token in row) and all(rows[1]) and all(rows[6])
    assert len(set(rows[1])) == 1 and len(set(rows[6])) == 1 and rows[1][0] != rows[6][0]  # pawns of two sides
    assert rows[0][0] == rows[0][7] and rows[0][0] != rows[0][1] and rows[7][1] == rows[7][6]
    assert reading.apart == {(5, 5): 'yellow', (7, 5): 'yellow'}  # the last move's squares
    later = sight.read_slots(drawn.chess(rows=['r...k..r', 'ppp..ppp', '..n.....', '...pP...', '...P....', '..N..N..',
                                               'PP...PPP', 'R..QK..R']), grid, looks)
    assert later.tokens[3][3] == rows[1][0] and later.tokens[2][2] == rows[0][1]  # known looks keep their names
    assert sight.grid_changes(reading, reading) == []
    said = sight.grid_changes(reading, later)
    assert f'r2c4 {rows[1][3]} → .' in said and f'r4c4 . → {rows[1][3]}' in said
    assert 'no longer coloured apart: r5c5 r7c5' in said


def test_a_reading_is_kept_only_when_the_text_has_the_glyph_shape():
    def glyph(text, font='arial.ttf'):
        picture = Image.new('L', (90, 90), 0)
        ImageDraw.Draw(picture).text((15, 5), text, fill=255, font=ImageFont.truetype(font, 64))
        return numpy.asarray(picture) > 128
    assert sight._written(glyph('7'), '7') and sight._written(glyph('3', 'times.ttf'), '3')
    assert not sight._written(glyph('7'), '2')
    pawn = glyph('♟', 'seguisym.ttf')
    assert not sight._written(pawn, '2') and not sight._written(pawn, 'X')  # what OCR made of pieces


def test_text_is_read_in_one_go_from_a_row_of_glyphs():
    sheets = []

    def reader(image):  # reads each dark run as the digit drawn at its place, as OCR would
        sheets.append(image.size)
        dark = numpy.asarray(image.convert('L')) < 128
        columns = numpy.flatnonzero(dark.any(axis=0))
        runs = numpy.split(columns, numpy.flatnonzero(numpy.diff(columns) > 1) + 1)
        rows = numpy.flatnonzero(dark.any(axis=1))
        return [((run[0], rows[0], run[-1] + 1, rows[-1] + 1), '7') for run in runs if len(run)]
    looks = sight.Looks(reader)
    image = drawn.sudoku(grid=['7' * 9] + ['0' * 9] * 8)
    reading = sight.read_slots(image, sight.ruled(image)[0], looks)
    assert reading.tokens[0] == ('7',) * 9 and len(sheets) == 1  # one look, read once


def test_a_wait_for_a_change_ends_once_it_settles():
    began = time.monotonic()
    value = {'n': 0}

    def look():
        elapsed = time.monotonic() - began
        return 0 if elapsed < 0.3 else 1 if elapsed < 0.5 else 2
    after = sight.until_changed(look, lambda a, b: a == b, 5, settle=0.3, step=0.05)
    assert after is not None and 0.25 <= after < 0.6 and time.monotonic() - began < 1.5
    assert sight.until_changed(lambda: value['n'], lambda a, b: a == b, 0.3, step=0.05) is None


# ============== Words ==============

def test_an_act_tells_what_changed_and_what_was_made_anew_only_while_it_keeps_its_order():
    before = ['e1 button "Sort"', 'e2 item "May"', 'e3 item "June"', 'e4 item "July"'] + ["x", "y", "z"] * 4
    assert sight.words_changed(before, list(before), "window") == ("Nothing changed in the window.", True)
    anew = [before[0], 'e5 item "May"', 'e6 item "June"', 'e7 item "July"'] + before[4:]
    assert sight.words_changed(before, anew, "window") == (
        "Nothing changed in the window.\nMade anew, the same but for their ids: e5, e6, e7.", True)
    turned = [before[0], 'e5 item "July"', 'e6 item "June"', 'e7 item "May"'] + before[4:]
    said, still = sight.words_changed(before, turned, "page")  # sorted: she is told the order
    assert not still and said.splitlines()[-3:] == ["+ " + line for line in turned[1:4]]
    assert sight.words_changed(None, ["a"], "page") == ("The page now:\na", False)


def test_a_glyph_alone_is_read_among_copies_of_itself_and_a_row_read_as_one_word_is_split():
    """A digit put in a puzzle came back as an unnamed picture: OCR reads no lone glyph, and reads a row of the same
    one as a word ("222222")."""
    picture = Image.new('L', (90, 90), 255)
    ImageDraw.Draw(picture).text((15, 5), '2', fill=0, font=ImageFont.truetype('arial.ttf', 64))
    dark = numpy.asarray(picture)
    ys, xs = numpy.nonzero(dark < 128)
    shade = dark[ys.min():ys.max() + 1, xs.min():xs.max() + 1]

    def reader(image):
        runs = numpy.flatnonzero((numpy.asarray(image.convert('L')) < 128).any(axis=0))
        count = 1 + int((numpy.diff(runs) > 1).sum())
        return [((runs[0], 0, runs[-1], image.height), '2' * count)] if count > 1 else []
    assert sight._read([shade], reader) == ['2']
