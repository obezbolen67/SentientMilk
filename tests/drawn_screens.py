"""Boards drawn with Pillow, as windows show them, for the board-reading tests: a chess board (pieces are glyphs
drawn as pictures: white ones filled white with a black outline, as sites draw them; coordinates in the corners
of its edge squares; the last move's squares tinted), a sudoku (lines, thick every three; given digits dark, the
ones put in blue; a selection with its row, column and box tinted), a tic-tac-toe board drawn with inner lines
only, and a window with no board (rows of text, a list with separators)."""
from PIL import Image, ImageDraw, ImageFont

LIGHT, DARK = (235, 236, 208), (115, 149, 82)
TINT_LIGHT, TINT_DARK = (245, 246, 130), (185, 202, 67)
WHITE_PIECES, BLACK_PIECES = '♔♕♖♗♘♙', '♚♛♜♝♞♟'
START = ['rnbqkbnr', 'pppppppp', '........', '........', '........', '........', 'PPPPPPPP', 'RNBQKBNR']
PUZZLE = ['060208100', '581009600', '002500000', '090803000', '000745926', '250006804', '125000000',
          '708612400', '940007200']


def _font(name: str, size: int):
    return ImageFont.truetype(name, size)


def chess(rows=START, square=64, at=(60, 50), tinted=(), coordinates=True, size=(760, 640)) -> Image.Image:
    """A board in ``rows`` (FEN letters, '.' empty; white's first rank at the bottom) at ``at``."""
    image = Image.new('RGB', size, (48, 46, 43))
    draw = ImageDraw.Draw(image)
    glyphs = _font('seguisym.ttf', int(square * 0.82))
    small = _font('arialbd.ttf', max(9, square // 6))
    for r in range(8):
        for c in range(8):
            light = (r + c) % 2 == 0
            colour = (TINT_LIGHT if light else TINT_DARK) if (r, c) in tinted else (LIGHT if light else DARK)
            x, y = at[0] + c * square, at[1] + r * square
            draw.rectangle((x, y, x + square - 1, y + square - 1), fill=colour)
            piece = rows[r][c]
            if piece != '.':
                index = 'kqrbnp'.index(piece.lower())
                middle = (x + square / 2, y + square / 2 + square * 0.04)
                if piece.isupper():  # white: the filled glyph in white, the outline glyph over it in black
                    draw.text(middle, BLACK_PIECES[index], fill=(250, 250, 250), font=glyphs, anchor='mm')
                    draw.text(middle, WHITE_PIECES[index], fill=(20, 20, 20), font=glyphs, anchor='mm')
                else:
                    draw.text(middle, BLACK_PIECES[index], fill=(30, 30, 30), font=glyphs, anchor='mm')
            if coordinates:
                ink = DARK if light else LIGHT
                if c == 0:
                    draw.text((x + 3, y + 2), str(8 - r), fill=ink, font=small)
                if r == 7:
                    draw.text((x + square - 4, y + square - 3), 'abcdefgh'[c], fill=ink, font=small, anchor='rd')
    return image


def sudoku(grid=PUZZLE, cell=56, at=(40, 40), entered=(), selected=None, size=(620, 600)) -> Image.Image:
    """A sudoku: ``grid`` rows of digits ('0' empty); ``entered`` {(row, column): digit} put in, in blue;
    ``selected`` (row, column) tinted, with its row, column and box lighter."""
    image = Image.new('RGB', size, (240, 242, 245))
    draw = ImageDraw.Draw(image)
    font = _font('arial.ttf', int(cell * 0.6))
    side = cell * 9
    draw.rectangle((at[0], at[1], at[0] + side, at[1] + side), fill='white')
    for r in range(9):
        for c in range(9):
            x, y = at[0] + c * cell, at[1] + r * cell
            if selected is not None:
                sr, sc = selected
                if (r, c) == selected:
                    draw.rectangle((x, y, x + cell, y + cell), fill=(187, 222, 251))
                elif r == sr or c == sc or (r // 3, c // 3) == (sr // 3, sc // 3):
                    draw.rectangle((x, y, x + cell, y + cell), fill=(226, 235, 243))
            digit, colour = grid[r][c], (52, 72, 97)
            if (r, c) in entered:
                digit, colour = str(entered[(r, c)]), (50, 90, 220)
            if digit != '0':
                draw.text((x + cell / 2, y + cell / 2), digit, fill=colour, font=font, anchor='mm')
    for i in range(10):
        width = 3 if i % 3 == 0 else 1
        draw.line((at[0] + i * cell, at[1], at[0] + i * cell, at[1] + side), fill=(52, 72, 97), width=width)
        draw.line((at[0], at[1] + i * cell, at[0] + side, at[1] + i * cell), fill=(52, 72, 97), width=width)
    return image


def tic_tac_toe(marks=('X.O', '.X.', '..O'), cell=110, at=(80, 60), size=(520, 460)) -> Image.Image:
    """Inner lines only, as the game is drawn on paper; X and O drawn as shapes."""
    image = Image.new('RGB', size, (250, 248, 240))
    draw = ImageDraw.Draw(image)
    for i in (1, 2):
        draw.line((at[0] + i * cell, at[1], at[0] + i * cell, at[1] + 3 * cell), fill=(40, 40, 40), width=4)
        draw.line((at[0], at[1] + i * cell, at[0] + 3 * cell, at[1] + i * cell), fill=(40, 40, 40), width=4)
    for r in range(3):
        for c in range(3):
            x, y, pad = at[0] + c * cell, at[1] + r * cell, cell * 0.25
            if marks[r][c] == 'X':
                draw.line((x + pad, y + pad, x + cell - pad, y + cell - pad), fill=(200, 40, 40), width=8)
                draw.line((x + cell - pad, y + pad, x + pad, y + cell - pad), fill=(200, 40, 40), width=8)
            elif marks[r][c] == 'O':
                draw.ellipse((x + pad, y + pad, x + cell - pad, y + cell - pad), outline=(40, 80, 200), width=8)
    return image


def no_board(size=(900, 600)) -> Image.Image:
    """A window of text rows and a list with separators: lines, but no board."""
    image = Image.new('RGB', size, 'white')
    draw = ImageDraw.Draw(image)
    font = _font('segoeui.ttf', 15)
    draw.rectangle((0, 0, size[0], 40), fill=(32, 96, 200))
    draw.text((16, 10), 'Inbox - Mail', fill='white', font=font)
    draw.line((220, 40, 220, size[1]), fill=(200, 200, 200), width=1)
    for i in range(12):
        y = 60 + i * 40
        draw.text((240, y), f'Letter number {i} about something long enough to read', fill=(30, 30, 30), font=font)
        draw.line((230, y + 32, size[0] - 10, y + 32), fill=(225, 225, 225), width=1)
        draw.text((20, y), ['Inbox', 'Sent', 'Drafts', 'Spam'][i % 4], fill=(60, 60, 60), font=font)
    return image
