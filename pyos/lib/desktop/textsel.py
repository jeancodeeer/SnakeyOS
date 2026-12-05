# Text selection helpers shared by the text apps (Bloc de notas, Escritor).
#
# A position is a (row, col) tuple over a list of strings (the lines of Bloc,
# the paragraphs of Escritor). A selection is an anchor position plus the
# cursor; these functions take the two ends in any order.
#
#   a, b = textsel.order(anchor, cursor)
#   s = textsel.text(lines, a, b)            # rows joined with "\n"
#   a, b = textsel.word(line, col)           # the word around col
#   n = clicks.click(cell)                   # 1, 2 (double) or 3 (triple)
import time


def order(a, b):
    return (a, b) if a <= b else (b, a)


def text(lines, a, b):
    """The text between two positions, rows joined with newlines."""
    (r0, c0), (r1, c1) = order(a, b)
    if r0 == r1:
        return lines[r0][c0:c1]
    return "\n".join([lines[r0][c0:]] + list(lines[r0 + 1:r1]) + [lines[r1][:c1]])


def clamp(lines, pos):
    """pos moved inside the text (after an undo, a reload...)."""
    r = max(0, min(len(lines) - 1, pos[0]))
    return r, max(0, min(len(lines[r]), pos[1]))


def is_word_char(ch):
    # str.isalnum is missing in MicroPython; letters with accents count too
    return ch.isalpha() or ch.isdigit() or ch == "_" or ord(ch) > 127


def word(line, col):
    """(start, end) of the word at col; spaces or symbols give their own run."""
    n = len(line)
    if n == 0:
        return 0, 0
    if col >= n:
        col = n - 1
    if col > 0 and not is_word_char(line[col]) and is_word_char(line[col - 1]):
        col -= 1                          # double click just after a word
    kind = is_word_char(line[col])
    space = line[col] == " "
    a = b = col
    if kind:
        while a > 0 and is_word_char(line[a - 1]):
            a -= 1
        while b < n and is_word_char(line[b]):
            b += 1
    elif space:
        while a > 0 and line[a - 1] == " ":
            a -= 1
        while b < n and line[b] == " ":
            b += 1
    else:
        b = col + 1
    return a, b


def span(row_start, row_end, sel, row, line_len, last):
    """The part of a screen row covered by the selection.

    The row shows columns [row_start, row_end) of line `row`; sel is the
    ordered ((r0, c0), (r1, c1)); last says the row is the line's last one
    (then a selection going on to the next line marks the line break too).
    Returns (start, end, line_break) or None."""
    (r0, c0), (r1, c1) = sel
    if row < r0 or row > r1:
        return None
    a = c0 if row == r0 else 0
    b = c1 if row == r1 else line_len
    s = max(a, row_start)
    e = min(b, line_len if last else row_end)
    brk = last and row < r1
    if e <= s:
        if not brk:
            return None
        e = s
    return s, e, brk


class Clicks:
    """Counts quick clicks on the same spot: 1 single, 2 double, 3 triple."""

    def __init__(self, ms=400):
        self.ms = ms
        self.at = 0
        self.cell = None
        self.n = 0

    def click(self, cell):
        now = time.ticks_ms()
        if self.cell == cell and self.n and time.ticks_diff(now, self.at) < self.ms:
            self.n = self.n % 3 + 1
        else:
            self.n = 1
        self.at = now
        self.cell = cell
        return self.n
