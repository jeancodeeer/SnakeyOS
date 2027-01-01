# Rich text: the document model, the editing operations and the page layout
# shared by the Escritor, the text boxes of Presentaciones and the exporters.
#
# A document is a flat list of paragraphs. A paragraph is a dict:
#   text    the characters ("\n" is a line break inside the paragraph)
#   runs    [(length, format), ...] covering the text
#   style   a key of STYLES;  align  left | center | right | justify
#   list    None | "bullet" | "number";  level  0..5 (indentation)
#   cell    None, or (table id, row, column): the paragraph is inside a table
#   image   None, or {"data": bytes, "ext": "png", "w": points, "h": points}
#   break   True: it starts a new page
# A format is a tuple, see the indexes B, I, U... None means "as the style says".
#
# Paragraphs are never changed in place by the operations here (they are
# copied first), so an undo step is only a copy of the list.
from office import fonts

B, I, U, S, SIZE, COLOR, HL, FAM, LINK = range(9)
PLAIN = (False, False, False, False, None, None, None, None, None)

#          name on the screen, size, bold, italic, colour, space before, after, family
STYLES = {
    "normal": ("Normal", 11, False, False, (28, 30, 36), 0, 8, "sans"),
    "titulo": ("Título", 26, True, False, (20, 24, 34), 0, 10, "sans"),
    "subtitulo": ("Subtítulo", 15, False, False, (96, 104, 120), 0, 14, "sans"),
    "h1": ("Encabezado 1", 19, True, False, (28, 72, 140), 14, 6, "sans"),
    "h2": ("Encabezado 2", 15, True, False, (28, 72, 140), 10, 5, "sans"),
    "h3": ("Encabezado 3", 12.5, True, False, (50, 62, 84), 8, 4, "sans"),
    "cita": ("Cita", 11, False, True, (90, 98, 114), 4, 10, "sans"),
    "codigo": ("Código", 10, False, False, (36, 44, 60), 0, 2, "mono"),
}
STYLE_ORDER = ("normal", "titulo", "subtitulo", "h1", "h2", "h3", "cita", "codigo")
INDENT = 24
TAB = 36
UNDO_LIMIT = 200


def new_par(text="", style="normal", **kw):
    p = {"text": text, "runs": [(len(text), PLAIN)] if text else [], "style": style, "align": "left", "list": None,
         "level": 0, "cell": None, "image": None, "break": False}
    p.update(kw)
    return p


def fmt_with(fmt, index, value):
    return fmt[:index] + (value,) + fmt[index + 1:]


def copy_par(par):
    p = dict(par)
    p.pop("_l", None)
    return p


def runs_of(par):
    """The runs, repaired if somebody changed the text without them."""
    runs, n = par.get("runs") or [], len(par["text"])
    total = sum([r[0] for r in runs])
    if total != n:
        if total < n:
            runs = list(runs) + [(n - total, runs[-1][1] if runs else PLAIN)]
        else:
            runs = cut_runs(runs, 0, n)
        par["runs"] = runs
    return runs


def cut_runs(runs, a, b):
    """The runs of the characters a..b."""
    out, at = [], 0
    for n, f in runs:
        x, y = max(a, at), min(b, at + n)
        if y > x:
            out.append((y - x, f))
        at += n
        if at >= b:
            break
    return out


def join_runs(*parts):
    out = []
    for runs in parts:
        for n, f in runs:
            if n <= 0:
                continue
            if out and out[-1][1] == f:
                out[-1] = (out[-1][0] + n, f)
            else:
                out.append((n, f))
    return out


def fmt_at(par, col):
    """The format of the character before col (what typing there continues)."""
    runs = runs_of(par)
    if not runs:
        return par.get("empty") or PLAIN
    at = 0
    for n, f in runs:
        at += n
        if col <= at and (col > 0 or n > 0):
            return f
    return runs[-1][1]


def resolved(par, fmt):
    """(family, bold, italic, size, colour) as drawn."""
    st = STYLES.get(par["style"], STYLES["normal"])
    color = fmt[COLOR] or ((26, 92, 200) if fmt[LINK] else st[4])
    # bold in a style that is already bold makes no difference, as in Word without toggling
    return (fmt[FAM] or st[7], fmt[B] or st[2], fmt[I] or st[3], fmt[SIZE] or st[1], color)


def is_word(ch):
    return ch.isalpha() or ch.isdigit() or ch == "_" or ord(ch) > 191


# ---- layout: everything in points ----

class Line:
    """start, end: characters. frags: [x, start, text, format, width]."""

    def __init__(self, start):
        self.start, self.end, self.frags = start, start, []
        self.x = self.w = self.h = self.asc = 0


def list_indent(par):
    return INDENT * (par["level"] + (1 if par["list"] else 0))


def layout_par(par, width):
    """The lines of a paragraph broken to `width` points; kept until it changes."""
    text, runs = par["text"], runs_of(par)
    old = par.get("_l")
    key = (width, par["style"], par["align"], par["level"], par["list"])
    if old is not None and old[0] is text and old[1] is runs and old[2] == key:
        return old[3], old[4]
    left = list_indent(par) + (INDENT if par["style"] == "cita" else 0)
    img = par.get("image")
    lines = []
    if img:
        ln = Line(0)
        k = min(1.0, (width - left) / max(1, img["w"]))
        ln.w, ln.h = img["w"] * k, img["h"] * k
        ln.asc = ln.h
        lines.append(ln)
    else:
        _break(par, text, runs, max(20, width - left), lines)
    total = 0
    for k, ln in enumerate(lines):
        free = width - left - ln.w
        ln.x = left
        if par["align"] == "center":
            ln.x += max(0, free / 2)
        elif par["align"] == "right":
            ln.x += max(0, free)
        elif par["align"] == "justify" and free > 0 and k + 1 < len(lines) and not text[ln.end - 1:ln.end] == "\n":
            gaps = [f for f in ln.frags[:-1] if f[2].endswith(" ")]
            if gaps:
                extra, shift = free / len(gaps), 0
                for f in ln.frags:
                    f[0] += shift
                    if f[2].endswith(" ") and f is not ln.frags[-1]:
                        f[4] += extra
                        shift += extra
        total += ln.h
    par["_l"] = (text, runs, key, lines, total)
    return lines, total


def _break(par, text, runs, width, lines):
    measure = fonts.measure
    line = Line(0)
    word, word_w = [], 0                       # pieces of the word being read
    look = {}

    def metrics(fmt):
        m = look.get(fmt)
        if m is None:
            m = look[fmt] = resolved(par, fmt)
        return m

    def flush():
        nonlocal line, word, word_w
        if not word:
            return
        solid = word_w
        last = word[-1]
        if last[1].endswith(" "):                  # spaces may hang over the margin
            m = metrics(last[2])
            solid -= measure(" ", m[0], m[1], m[3]) * (len(last[1]) - len(last[1].rstrip(" ")))
        if line.frags and line.w + solid > width:
            close()
        if solid > width:                          # a word longer than the line: cut it
            for at, s, fmt, w in word:
                m = metrics(fmt)
                k = 0
                while k < len(s):
                    n, used = k, 0
                    while n < len(s):
                        cw = measure(s[n], m[0], m[1], m[3])
                        if line.w + used + cw > width and (n > k or line.frags):
                            break
                        used += cw
                        n += 1
                    if n > k:
                        line.frags.append([line.w, at + k, s[k:n], fmt, used])
                        line.w += used
                        line.end = at + n
                    if n < len(s):
                        close()
                    k = n
        else:
            for at, s, fmt, w in word:
                line.frags.append([line.w, at, s, fmt, w])
                line.w += w
                line.end = at + len(s)
        word, word_w = [], 0

    def close(at=None):
        nonlocal line
        lines.append(line)
        line = Line(line.end if at is None else at)

    at = 0
    for n, fmt in runs:
        fam, bold, _, size, _ = metrics(fmt)
        end = at + n
        while at < end:
            ch = text[at]
            if ch == "\n":
                flush()
                line.end = at + 1
                close()
                at += 1
                continue
            if ch == "\t":
                flush()
                w = TAB - line.w % TAB
                if line.w + w > width and line.frags:
                    close()
                    w = TAB
                line.frags.append([line.w, at, "\t", fmt, w])
                line.w += w
                at += 1
                line.end = at
                continue
            sp = text.find(" ", at, end)
            stop = end if sp < 0 else sp
            for c in ("\n", "\t"):
                k = text.find(c, at, stop)
                if k >= 0:
                    stop = k
                    sp = -1
            if sp >= 0 and stop == sp:
                stop += 1
                while stop < end and text[stop] == " ":
                    stop += 1
            s = text[at:stop]
            w = measure(s, fam, bold, size)
            word.append((at, s, fmt, w))
            word_w += w
            if s.endswith(" "):
                flush()
            at = stop
    flush()
    lines.append(line)
    for ln in lines:
        big = 0
        for f in ln.frags:
            big = max(big, metrics(f[3])[3])
        if not big:
            big = metrics(runs[-1][1] if runs else par.get("empty") or PLAIN)[3]
        ln.h = big * 1.3
        ln.asc = big * 1.02
        if ln.frags and ln.frags[-1][2].endswith(" "):     # centre without the final spaces
            f = ln.frags[-1]
            m = metrics(f[3])
            ln.w -= measure(" ", m[0], m[1], m[3]) * (len(f[2]) - len(f[2].rstrip(" ")))


class Page:
    def __init__(self, w=595, h=842, left=72, top=72, right=72, bottom=72, gap=16):
        self.w, self.h, self.left, self.top, self.right, self.bottom, self.gap = w, h, left, top, right, bottom, gap

    def step(self):
        return self.h + self.gap

    def body(self):
        return self.h - self.top - self.bottom


class Seg:
    """Lines first..last of paragraph p, at (x, y) of the document."""

    def __init__(self, p, first, last, x, y, h, label=None):
        self.p, self.first, self.last, self.x, self.y, self.h, self.label = p, first, last, x, y, h, label


CELL_PAD = 5


def column_widths(table, width):
    cols = table["cols"]
    total = sum(cols) or 1
    return [c * width / total for c in cols]


def layout(pars, tables, page, width=None):
    """(segments in order, [table cell (table id, row, col, x, y, w, h)], pages, end y).
    page None: one endless box of `width` points (a slide's text box)."""
    segs, cells = [], []
    if page is not None:
        left, top, body, step = page.left, page.top, page.body(), page.step()
        width = page.w - page.left - page.right
    else:
        left, top, body, step = 0, 0, 1 << 30, 1 << 30
    n_page, y = 0, 0                       # y: inside the page's body
    counters = [0] * 8
    counting = False
    i, n = 0, len(pars)
    while i < n:
        par = pars[i]
        cell = par["cell"]
        if cell is not None:                        # a whole table, row by row
            tid = cell[0]
            table = tables.get(tid) or {"cols": [1] * 40}
            widths = column_widths(table, width)
            y += 2
            while i < n and pars[i]["cell"] is not None and pars[i]["cell"][0] == tid:
                row = pars[i]["cell"][1]
                j, high, inside = i, 0, []
                ch = {}
                marks = [0] * 8
                while j < n and pars[j]["cell"] is not None and pars[j]["cell"][:2] == (tid, row):
                    col = pars[j]["cell"][2]
                    lines, h = layout_par(pars[j], max(12, widths[col] - 2 * CELL_PAD))
                    at = ch.get(col, CELL_PAD)
                    lab, _ = _label(pars[j], marks, j > i and pars[j - 1]["cell"] == pars[j]["cell"])
                    inside.append((j, col, at, h, len(lines), lab))
                    ch[col] = at + h + 2
                    j += 1
                high = max(ch.values()) + CELL_PAD - 2
                if y + high > body and y > 0:
                    n_page, y = n_page + 1, 0
                x = left
                oy = n_page * step + top + y
                xs = []
                for c, w in enumerate(widths):
                    xs.append(x)
                    cells.append((tid, row, c, x, oy, w, high))
                    x += w
                for j2, col, at, h, count, lab in inside:
                    segs.append(Seg(j2, 0, count, xs[col] + CELL_PAD, oy + at, h, lab))
                y += high
                i = j
            y += 10
            counting = False
            continue
        lines, h = layout_par(par, width)
        st = STYLES.get(par["style"], STYLES["normal"])
        if par.get("break") and i:
            n_page, y = n_page + 1, 0
        if y > 0:
            y += st[5]
        label, counting = _label(par, counters, counting)
        k = first = 0
        used = 0
        if y + (lines[0].h if lines else 0) > body and y > 0:
            n_page, y = n_page + 1, 0
        elif par["style"] in ("titulo", "h1", "h2", "h3") and y + h + 28 > body and y > 0 and h < body / 2:
            n_page, y = n_page + 1, 0                   # a heading stays with what follows
        start = y
        while k < len(lines):
            lh = lines[k].h
            if y + lh > body and k > first:
                segs.append(Seg(i, first, k, left, n_page * step + top + start, used, label))
                label = None
                n_page, y, first, start, used = n_page + 1, 0, k, 0, 0
            y += lh
            used += lh
            k += 1
        segs.append(Seg(i, first, k, left, n_page * step + top + start, used, label))
        after = st[6]
        if par["list"] and i + 1 < n and pars[i + 1]["list"] and pars[i + 1]["cell"] is None:
            after = 2                                   # the items of a list stay together
        y += after
        i += 1
    return segs, cells, n_page + 1, n_page * step + top + y


def _label(par, counters, counting):
    """The bullet or number of a list item, and whether the list goes on."""
    kind, level = par["list"], min(7, par["level"])
    if kind is None:
        if counting and par["level"] == 0:
            for k in range(8):
                counters[k] = 0
            return None, False
        return None, counting
    if not counting:
        for k in range(8):
            counters[k] = 0
    for k in range(level + 1, 8):
        counters[k] = 0
    if kind == "bullet":
        return "•–·"[level % 3], True
    counters[level] += 1
    c = counters[level]
    if level % 3 == 1:
        return chr(96 + (c - 1) % 26 + 1) + ")", True
    return "%d." % c, True


# ---- the editor: a cursor, a selection, undo ----

class Editor:
    def __init__(self, pars=None, tables=None):
        self.changed = 0                       # grows with every change
        self.on_change = None
        self.reset(pars, tables)

    def reset(self, pars=None, tables=None):
        self.pars = pars or [new_par()]
        self.tables = tables or {}
        self.p = self.c = 0
        self.anchor = None                     # (paragraph, column) where the selection began
        self.typing = None                     # a format chosen with nothing selected
        self.undo_steps, self.redo_steps = [], []
        self.burst = None
        self.changed += 1

    # -- undo --
    def state(self):
        return (list(self.pars), dict(self.tables), self.p, self.c, self.anchor)

    def step(self, kind=None):
        """Remember the document before a change. The same kind again (typing) joins the last step."""
        if kind is not None and kind == self.burst:
            return
        self.burst = kind
        self.undo_steps.append(self.state())
        if len(self.undo_steps) > UNDO_LIMIT:
            del self.undo_steps[0]
        self.redo_steps = []

    def _put(self, state):
        self.pars, self.tables, self.p, self.c, self.anchor = state
        self.pars, self.tables = list(self.pars), dict(self.tables)
        self.typing = self.burst = None
        self.touch()

    def undo(self):
        if not self.undo_steps:
            return False
        self.redo_steps.append(self.state())
        self._put(self.undo_steps.pop())
        return True

    def redo(self):
        if not self.redo_steps:
            return False
        self.undo_steps.append(self.state())
        self._put(self.redo_steps.pop())
        return True

    def touch(self):
        self.changed += 1
        if self.on_change:
            self.on_change()

    def own(self, i):
        """Paragraph i, safe to change."""
        p = self.pars[i] = copy_par(self.pars[i])
        runs_of(p)
        return p

    # -- the cursor and the selection --
    def cur(self):
        self.p = max(0, min(self.p, len(self.pars) - 1))
        par = self.pars[self.p]
        self.c = max(0, min(self.c, len(par["text"])))
        return par

    def sel(self):
        """((p, c), (p, c)) in order, or None."""
        if self.anchor is None:
            return None
        a, b = self.anchor, (self.p, self.c)
        if a[0] >= len(self.pars):
            self.anchor = None
            return None
        a = (a[0], min(a[1], len(self.pars[a[0]]["text"])))
        if a == b:
            return None
        return (a, b) if a < b else (b, a)

    def go(self, p, c, keep=False):
        """Move the cursor; keep=True extends the selection."""
        if keep:
            if self.anchor is None:
                self.anchor = (self.p, self.c)
        else:
            self.anchor = None
        self.p, self.c = p, c
        self.cur()
        self.typing = self.burst = None

    def select(self, p, a, b):
        self.anchor = (p, a)
        self.p, self.c = p, b
        self.typing = self.burst = None

    def select_all(self):
        self.anchor = (0, 0)
        self.p = len(self.pars) - 1
        self.c = len(self.pars[self.p]["text"])
        self.typing = self.burst = None

    def left(self, keep=False, word=False):
        s = self.sel()
        if s and not keep:
            return self.go(s[0][0], s[0][1])
        self.cur()
        if self.c == 0:
            if self.p:
                self.go(self.p - 1, len(self.pars[self.p - 1]["text"]), keep)
            elif not keep:
                self.anchor = None
        else:
            self.go(self.p, self.word_edge(-1) if word else self.c - 1, keep)

    def right(self, keep=False, word=False):
        s = self.sel()
        if s and not keep:
            return self.go(s[1][0], s[1][1])
        n = len(self.cur()["text"])
        if self.c == n:
            if self.p + 1 < len(self.pars):
                self.go(self.p + 1, 0, keep)
            elif not keep:
                self.anchor = None
        else:
            self.go(self.p, self.word_edge(1) if word else self.c + 1, keep)

    def word_edge(self, d):
        t, c = self.cur()["text"], self.c
        if d < 0:
            while c and not is_word(t[c - 1]):
                c -= 1
            while c and is_word(t[c - 1]):
                c -= 1
        else:
            while c < len(t) and is_word(t[c]):
                c += 1
            while c < len(t) and not is_word(t[c]):
                c += 1
        return c

    def select_word(self):
        t, a = self.cur()["text"], self.c
        b = a
        while a and is_word(t[a - 1]):
            a -= 1
        while b < len(t) and is_word(t[b]):
            b += 1
        if a == b and b < len(t):
            b += 1
        self.select(self.p, a, b)

    def text_of(self, s=None):
        s = s or self.sel()
        if not s:
            return ""
        (p1, c1), (p2, c2) = s
        out = []
        for i in range(p1, p2 + 1):
            t = self.pars[i]["text"]
            piece = t[c1 if i == p1 else 0:c2 if i == p2 else len(t)]
            same_row = i > p1 and self.pars[i]["cell"] and self.pars[i - 1]["cell"] and \
                self.pars[i]["cell"][:2] == self.pars[i - 1]["cell"][:2] and self.pars[i]["cell"] != self.pars[i - 1]["cell"]
            out.append(("" if i == p1 else "\t" if same_row else "\n") + piece)
        return "".join(out)

    def plain(self):
        return "\n".join([p["text"] for p in self.pars])

    # -- changing the text --
    def _splice(self, i, a, b, text, runs):
        """Replace characters a..b of paragraph i."""
        par = self.own(i)
        old, t = par["runs"], par["text"]
        if a == 0 and b == len(t) and not text and old:
            par["empty"] = old[0][1]                     # an emptied paragraph keeps its format
        par["runs"] = join_runs(cut_runs(old, 0, a), runs, cut_runs(old, b, len(t)))
        par["text"] = t[:a] + text + t[b:]
        return par

    def _join(self, i):
        """Put paragraph i + 1 at the end of paragraph i."""
        a, b = self.own(i), self.pars[i + 1]
        if not a["text"] and b["text"] and not a["image"]:
            for k in ("style", "align", "list", "level"):
                a[k] = b[k]
        if b["image"] and not a["text"]:
            a["image"] = b["image"]
            a["align"] = b["align"]
        a["runs"] = join_runs(a["runs"], runs_of(b))
        a["text"] = a["text"] + b["text"]
        del self.pars[i + 1]

    def _cut(self):
        """Delete the selection (no undo step). True if there was one."""
        s = self.sel()
        self.anchor = None
        if not s:
            return False
        (p1, c1), (p2, c2) = s
        self.p, self.c = p1, c1
        if p1 == p2:
            self._splice(p1, c1, c2, "", [])
            return True
        cell1, cell2 = self.pars[p1]["cell"], self.pars[p2]["cell"]
        if cell1 == cell2:
            whole = [p for p in self.pars[p1 + 1:p2] if p["cell"] != cell1]
            if whole:                                 # complete tables in between go away with their cells
                self._drop_unused()
            self._splice(p2, 0, c2, "", [])
            self._splice(p1, c1, len(self.pars[p1]["text"]), "", [])
            if c1 == 0 and self.pars[p1]["image"]:
                self.pars[p1]["image"] = None
            del self.pars[p1 + 1:p2]
            self._join(p1)
            self._drop_unused()
            return True
        # the selection starts or ends inside a table: empty the cells, keep the table
        for i in range(p2, p1 - 1, -1):
            par = self.pars[i]
            t = par["text"]
            a, b = (c1 if i == p1 else 0), (c2 if i == p2 else len(t))
            alone = not par["cell"] or (i and self.pars[i - 1]["cell"] == par["cell"])
            if a == 0 and b == len(t) and alone and i not in (p1, p2):
                del self.pars[i]
            else:
                self._splice(i, a, b, "", [])
                if a == 0 and par["image"] and i not in (p1,):
                    self.pars[i]["image"] = None
        self.cur()
        return True

    def _drop_unused(self):
        used = set([p["cell"][0] for p in self.pars if p["cell"]])
        for t in list(self.tables):
            if t not in used:
                del self.tables[t]

    def typing_fmt(self):
        if self.typing is not None:
            return self.typing
        f = fmt_at(self.cur(), self.c)
        if f[LINK] and self.c >= len(self.cur()["text"]):
            f = fmt_with(f, LINK, None)
        return f

    def insert(self, text, kind="type"):
        if not text:
            return
        fmt = self.typing_fmt()
        self.step(None if self.sel() or text in " \n\t" else kind)
        if text in " \n\t":
            self.burst = kind
        self._cut()
        pieces = text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if len(text) > 1 else [text]
        self.cur()
        for k, piece in enumerate(pieces):
            if k:
                self._split()
            if piece:
                if self.pars[self.p]["image"]:
                    self._split()
                self._splice(self.p, self.c, self.c, piece, [(len(piece), fmt)])
                self.c += len(piece)
        self.typing = None
        self.touch()

    def _split(self):
        par = self.cur()
        t, runs, c = par["text"], runs_of(par), self.c
        a, b = copy_par(par), copy_par(par)
        a["text"], a["runs"] = t[:c], cut_runs(runs, 0, c)
        b["text"], b["runs"] = t[c:], cut_runs(runs, c, len(t))
        if par["image"]:
            b["image"] = None
            b["align"] = "left"
        b["break"] = False
        if c == len(t) and par["style"] in ("titulo", "subtitulo", "h1", "h2", "h3"):
            b["style"], b["align"] = "normal", "left"           # after a heading comes normal text
        elif not b["text"] and runs:
            b["empty"] = fmt_with(runs[-1][1], LINK, None)
        self.pars[self.p] = a
        self.pars.insert(self.p + 1, b)
        self.p, self.c = self.p + 1, 0

    def enter(self):
        par = self.cur()
        if par["list"] and not par["text"] and not self.sel():       # Enter on an empty item leaves the list
            self.step()
            p = self.own(self.p)
            if p["level"]:
                p["level"] -= 1
            else:
                p["list"] = None
            self.touch()
            return
        self.step()
        fmt = self.typing_fmt()
        self._cut()
        self._split()
        if self.pars[self.p]["style"] == par["style"]:
            self.typing = fmt
        self.touch()

    def soft_break(self):
        """Shift+Enter: a new line in the same paragraph."""
        fmt = self.typing_fmt()
        self.step()
        self._cut()
        self._splice(self.p, self.c, self.c, "\n", [(1, fmt)])
        self.c += 1
        self.touch()

    def backspace(self, word=False):
        if self.sel():
            self.step()
            self._cut()
            return self.touch()
        par = self.cur()
        if self.c:
            self.step("back")
            a = self.word_edge(-1) if word else self.c - 1
            self._splice(self.p, a, self.c, "", [])
            self.c = a
        elif par["image"]:
            self.step()
            self.own(self.p)["image"] = None
        elif par["list"] or par["level"]:
            self.step()
            p = self.own(self.p)
            if p["list"]:
                p["list"] = None
            else:
                p["level"] -= 1
        elif self.p and self.pars[self.p - 1]["cell"] == par["cell"]:
            self.step()
            before = self.pars[self.p - 1]
            if before["image"] and not par["text"]:
                del self.pars[self.p]
                self.p, self.c = self.p - 1, 0
            elif before["image"]:
                self.own(self.p - 1)["image"] = None
            else:
                self.p -= 1
                self.c = len(before["text"])
                self._join(self.p)
        elif self.p and not par["text"] and not par["cell"] and self.p + 1 < len(self.pars):
            self.step()                                       # an empty line after a table
            del self.pars[self.p]
            self.p -= 1
            self.c = len(self.pars[self.p]["text"])
        else:
            return
        self.touch()

    def delete(self, word=False):
        if self.sel():
            return self.backspace()
        par = self.cur()
        if self.c < len(par["text"]):
            self.step("del")
            self._splice(self.p, self.c, self.word_edge(1) if word else self.c + 1, "", [])
        elif par["image"]:
            self.step()
            self.own(self.p)["image"] = None
        elif self.p + 1 < len(self.pars) and self.pars[self.p + 1]["cell"] == par["cell"]:
            self.step()
            self._join(self.p)
        else:
            return
        self.touch()

    # -- formats --
    def spans(self):
        """[(paragraph, from, to)] of the selection."""
        s = self.sel()
        if not s:
            return []
        (p1, c1), (p2, c2) = s
        return [(i, c1 if i == p1 else 0, c2 if i == p2 else len(self.pars[i]["text"])) for i in range(p1, p2 + 1)]

    def fmt(self):
        """The format to show in the toolbar."""
        s = self.sel()
        if s:
            par = self.pars[s[0][0]]
            return fmt_at(par, min(len(par["text"]), s[0][1] + 1))
        return self.typing_fmt()

    def look(self):
        """(family, bold, italic, size, colour) at the cursor."""
        s = self.sel()
        return resolved(self.pars[s[0][0]] if s else self.cur(), self.fmt())

    def set_fmt(self, index, value):
        if not self.sel():
            self.typing = fmt_with(self.typing_fmt(), index, value)
            par = self.cur()
            if not par["text"]:
                p = self.own(self.p)
                p["empty"] = self.typing
                self.touch()
            return
        self.step()
        for i, a, b in self.spans():
            par = self.pars[i]
            if a == b and par["text"]:
                continue
            runs = runs_of(par)
            mid = [(n, fmt_with(f, index, value)) for n, f in cut_runs(runs, a, b)]
            p = self.own(i)
            p["runs"] = join_runs(cut_runs(runs, 0, a), mid, cut_runs(runs, b, len(par["text"])))
            if not par["text"]:
                p["empty"] = fmt_with(par.get("empty") or PLAIN, index, value)
        self.touch()

    def toggle(self, index):
        self.set_fmt(index, not self.fmt()[index])

    def clear_fmt(self):
        if not self.sel():
            self.typing = PLAIN
            return
        self.step()
        for i, a, b in self.spans():
            runs = runs_of(self.pars[i])
            p = self.own(i)
            p["runs"] = join_runs(cut_runs(runs, 0, a), [(b - a, PLAIN)], cut_runs(runs, b, len(p["text"])))
        self.touch()

    def chosen(self):
        """The paragraphs the selection touches (or the cursor's)."""
        s = self.sel()
        if not s:
            self.cur()
            return range(self.p, self.p + 1)
        return range(s[0][0], s[1][0] + 1)

    def set_par(self, **values):
        self.step()
        for i in self.chosen():
            self.own(i).update(values)
        self.touch()

    def set_style(self, style):
        """A paragraph style; sizes and bold given by hand go back to the style's."""
        self.step()
        for i in self.chosen():
            p = self.own(i)
            p["style"] = style
            p["runs"] = join_runs([(n, (False, f[1], f[2], f[3], None, None) + f[6:]) for n, f in p["runs"]])
            p.pop("empty", None)
        self.typing = None
        self.touch()

    def toggle_list(self, kind):
        on = all([self.pars[i]["list"] == kind for i in self.chosen()])
        self.set_par(list=None if on else kind)

    def indent(self, d):
        self.step()
        for i in self.chosen():
            p = self.own(i)
            p["level"] = max(0, min(5, p["level"] + d))
        self.touch()

    # -- rich copy and paste --
    def fragment(self):
        """The selection as (paragraphs, tables)."""
        out, tables = [], {}
        spans = self.spans()
        cells = set([self.pars[i]["cell"] for i, _, _ in spans])
        for i, a, b in spans:
            p = copy_par(self.pars[i])
            p["runs"] = cut_runs(runs_of(p), a, b)
            p["text"] = p["text"][a:b]
            if len(cells) == 1:
                p["cell"] = None
            elif p["cell"]:
                tables[p["cell"][0]] = self.tables.get(p["cell"][0])
            out.append(p)
        return out, tables

    def paste(self, frag):
        pars, tables = frag
        if not pars:
            return
        self.step()
        self._cut()
        here = self.cur()["cell"]
        if len(pars) == 1 and not pars[0]["image"] and not pars[0]["cell"]:
            p = pars[0]
            self._splice(self.p, self.c, self.c, p["text"], runs_of(p))
            self.c += len(p["text"])
            return self.touch()
        names, new = {}, []
        for p in pars:
            q = copy_par(p)
            if here or not q["cell"]:
                q["cell"] = here
            else:
                old = q["cell"][0]
                if old not in names:
                    names[old] = self.new_id()
                    self.tables[names[old]] = dict(tables[old])
                q["cell"] = (names[old],) + q["cell"][1:]
            new.append(q)
        self._split()
        at = self.p
        first, last = self.pars[at - 1], self.pars[at]
        self.pars[at:at] = new
        end = at + len(new)
        if new[-1]["cell"] == here and not new[-1]["image"]:         # the end joins the text that followed
            self.p, self.c = end - 1, len(new[-1]["text"])
            if last["text"] or end + 1 < len(self.pars):
                self._join(end - 1)
            else:
                del self.pars[end]
        else:
            self.p, self.c = end, 0
        if new[0]["cell"] == here and not first["image"]:
            if first["text"]:
                keep = len(first["text"])
                self._join(at - 1)
                self.p -= 1
                if self.p == at - 1:
                    self.c += keep
            else:
                del self.pars[at - 1]
                self.p -= 1
        self._complete_tables()
        self.touch()

    def _complete_tables(self):
        """Every table keeps all its cells (a pasted piece of one may lack some)."""
        i = 0
        while i < len(self.pars):
            cell = self.pars[i]["cell"]
            if not cell:
                i += 1
                continue
            tid, j, have = cell[0], i, {}
            while j < len(self.pars) and self.pars[j]["cell"] and self.pars[j]["cell"][0] == tid:
                have.setdefault(self.pars[j]["cell"][1:], []).append(self.pars[j])
                j += 1
            ncols = len(self.tables[tid]["cols"])
            rows = sorted(set([r for r, _ in have]))
            if len(have) != len(rows) * ncols or rows != list(range(len(rows))):
                fresh = []
                for k, r in enumerate(rows):
                    for c in range(ncols):
                        for p in have.get((r, c)) or [new_par()]:
                            p["cell"] = (tid, k, c)
                            fresh.append(p)
                self.pars[i:j] = fresh
                j = i + len(fresh)
            i = j

    # -- images, breaks, tables --
    def new_id(self):
        n = 1
        while n in self.tables:
            n += 1
        return n

    def insert_image(self, image, align="center"):
        self.step()
        self._cut()
        par = self.cur()
        cell = par["cell"]
        pic = new_par(image=image, align=align, cell=cell)
        if not par["text"] and not par["image"]:
            self.pars[self.p] = pic
            if self.p + 1 == len(self.pars) or self.pars[self.p + 1]["cell"] != cell:
                self.pars.insert(self.p + 1, new_par(cell=cell))
        else:
            self._split()
            self.pars.insert(self.p, pic)
        self.p, self.c = self.p + 1, 0
        self.touch()

    def page_break(self):
        self.step()
        self._cut()
        if self.cur()["cell"]:
            return
        self._split()
        self.own(self.p)["break"] = True
        self.touch()

    def insert_table(self, rows, cols, header=True):
        if self.cur()["cell"]:
            return False
        self.step()
        self._cut()
        tid = self.new_id()
        self.tables[tid] = {"cols": [1] * cols, "header": header}
        par = self.cur()
        if par["text"] or par["image"]:
            self._split()
            at = self.p
        else:
            at = self.p
        if at >= len(self.pars) or self.pars[at]["cell"]:
            self.pars.insert(at, new_par())
        new = []
        for r in range(rows):
            for c in range(cols):
                new.append(new_par(cell=(tid, r, c)))
        self.pars[at:at] = new
        self.p, self.c = at, 0
        self.touch()
        return True

    def table_span(self, tid):
        idx = [i for i, p in enumerate(self.pars) if p["cell"] and p["cell"][0] == tid]
        return idx[0], idx[-1] + 1

    def table_op(self, op):
        """row_above, row_below, row_delete, col_left, col_right, col_delete, delete, header"""
        cell = self.cur()["cell"]
        if not cell:
            return
        tid, row, col = cell
        a, b = self.table_span(tid)
        body = self.pars[a:b]
        ncols = len(self.tables[tid]["cols"])
        nrows = max([p["cell"][1] for p in body]) + 1
        self.step()
        table = dict(self.tables[tid])
        if op == "delete" or (op == "row_delete" and nrows == 1) or (op == "col_delete" and ncols == 1):
            del self.pars[a:b]
            del self.tables[tid]
            if not self.pars or a >= len(self.pars):
                self.pars.append(new_par())
            self.p, self.c = a, 0
            self.anchor = None
            return self.touch()
        if op == "header":
            table["header"] = not table.get("header")
            self.tables[tid] = table
            return self.touch()
        grid = {}
        for p in body:
            grid.setdefault(p["cell"][1:], []).append(p)
        rows = [[grid.get((r, c)) or [new_par()] for c in range(ncols)] for r in range(nrows)]
        blank = lambda: [new_par()]
        cols = list(table["cols"])
        if op in ("row_above", "row_below"):
            row += op == "row_below"
            rows.insert(row, [blank() for _ in range(ncols)])
        elif op == "row_delete":
            del rows[row]
            row = min(row, len(rows) - 1)
        elif op in ("col_left", "col_right"):
            col += op == "col_right"
            for r in rows:
                r.insert(col, blank())
            cols.insert(col, sum(cols) / len(cols))
        elif op == "col_delete":
            for r in rows:
                del r[col]
            del cols[col]
            col = min(col, len(cols) - 1)
        table["cols"] = cols
        self.tables[tid] = table
        fresh, target = [], a
        for r, line in enumerate(rows):
            for c, items in enumerate(line):
                if (r, c) == (row, col):
                    target = a + len(fresh)
                for p in items:
                    q = copy_par(p)
                    q["cell"] = (tid, r, c)
                    fresh.append(q)
        self.pars[a:b] = fresh
        self.p, self.c, self.anchor = target, 0, None
        self.touch()

    def next_cell(self, d):
        """Tab in a table; at its end it adds a row."""
        cell = self.cur()["cell"]
        i = self.p
        while 0 <= i < len(self.pars) and self.pars[i]["cell"] == cell:
            i += d
        if 0 <= i < len(self.pars) and self.pars[i]["cell"] and self.pars[i]["cell"][0] == cell[0]:
            if d < 0:
                other = self.pars[i]["cell"]
                while i and self.pars[i - 1]["cell"] == other:
                    i -= 1
            self.go(i, 0)
        elif d > 0:
            self.table_op("row_below")
            self.go(self.table_span(cell[0])[1] - len(self.tables[cell[0]]["cols"]), 0)

    # -- find and replace --
    def find(self, what, case=False, forward=True, wrap=True):
        """Select the next match; False if there is none."""
        if not what:
            return False
        w = what if case else what.lower()
        s = self.sel()
        self.cur()
        p, c = (s[1] if forward else s[0]) if s else (self.p, self.c)
        n = len(self.pars)
        for k in range(n + 1 if wrap else n - p if forward else p + 1):
            i = (p + k) % n if forward else (p - k) % n
            t = self.pars[i]["text"]
            t = t if case else t.lower()
            if forward:
                at = t.find(w, c if k == 0 else 0)
            else:
                at = t.rfind(w, 0, c if k == 0 else len(t))
            if at >= 0:
                self.select(i, at, at + len(w))
                return True
        return False

    def matches(self, what, case=False):
        w = what if case else what.lower()
        if not w:
            return 0
        return sum([(p["text"] if case else p["text"].lower()).count(w) for p in self.pars])

    def replace(self, what, new, case=False):
        """Replace the selected match and go to the next one."""
        s = self.sel()
        got = self.text_of(s) if s else ""
        if got and (got == what if case else got.lower() == what.lower()):
            (p, a), (_, b) = s
            self.step()
            self._splice(p, a, b, new, [(len(new), fmt_at(self.pars[p], a + 1))])
            self.p, self.c, self.anchor = p, a + len(new), None
            self.touch()
        return self.find(what, case)

    def replace_all(self, what, new, case=False):
        w, count = what if case else what.lower(), 0
        if not w:
            return 0
        self.step()
        for i in range(len(self.pars)):
            at = 0
            while True:
                t = self.pars[i]["text"]
                at = (t if case else t.lower()).find(w, at)
                if at < 0:
                    break
                self._splice(i, at, at + len(w), new, [(len(new), fmt_at(self.pars[i], at + 1))])
                at += len(new)
                count += 1
        if count:
            self.anchor = None
            self.cur()
            self.touch()
        else:
            self.undo_steps.pop()
        return count

    def counts(self):
        words = chars = 0
        for p in self.pars:
            words += len(p["text"].split())
            chars += len(p["text"])
        return words, chars


# ---- where things are on the screen ----

class View:
    """An Editor laid out and drawn: `z` pixels per point."""

    def __init__(self, ed, page=None, width=300):
        self.ed, self.page, self.width = ed, page, width
        self.z = 1.0
        self.key = None
        self.segs, self.cells, self.pages, self.end = [], [], 1, 0
        self.want_x = None                     # the column that Up and Down try to keep
        self.pictures = {}
        self.colors = {"sel": (184, 212, 250), "caret": (30, 90, 200), "grid": (168, 176, 190),
                       "head": (232, 238, 248)}

    def update(self):
        key = (self.ed.changed, self.width, id(self.ed.pars))
        if key != self.key:
            self.key = key
            self.segs, self.cells, self.pages, self.end = layout(self.ed.pars, self.ed.tables, self.page, self.width)
            self.by_par = {}
            for s in self.segs:
                self.by_par.setdefault(s.p, []).append(s)
        return self.segs

    def lines(self, seg):
        """(line, y) of a segment."""
        lines = self.ed.pars[seg.p]["_l"][3]
        y = seg.y
        for k in range(seg.first, seg.last):
            yield lines[k], y
            y += lines[k].h

    def caret(self, p=None, c=None):
        """(x, y, height) of a position, in points."""
        self.update()
        if p is None:
            self.ed.cur()
            p, c = self.ed.p, self.ed.c
        last = None
        for seg in self.by_par.get(p, ()):
            for ln, y in self.lines(seg):
                last = (seg, ln, y)
                if c < ln.end or (c == ln.end and ln.start == ln.end):
                    return (seg.x + ln.x + self.x_in(p, ln, c), y, ln.h)
        if last is None:
            return (0, 0, 14)
        seg, ln, y = last
        if self.ed.pars[p]["text"][ln.end - 1:ln.end] == "\n" and c == ln.end:
            y += ln.h
        return (seg.x + ln.x + self.x_in(p, ln, c), y, ln.h)

    def x_in(self, p, ln, c):
        par = self.ed.pars[p]
        for f in ln.frags:
            if f[1] <= c <= f[1] + len(f[2]):
                if c == f[1]:
                    return f[0]
                if c == f[1] + len(f[2]):
                    return f[0] + f[4]
                m = resolved(par, f[3])
                return f[0] + fonts.measure(f[2][:c - f[1]], m[0], m[1], m[3])
        return ln.frags[-1][0] + ln.frags[-1][4] if ln.frags and c > ln.start else 0

    def hit(self, x, y):
        """The (paragraph, column) nearest to a point."""
        self.update()
        best, far = None, None
        cell = None
        for t in self.cells:
            if t[3] <= x < t[3] + t[5] and t[4] <= y < t[4] + t[6]:
                cell = t[:3]
        for seg in self.segs:
            if cell is not None and self.ed.pars[seg.p]["cell"] != cell:
                continue
            d = max(seg.y - y, y - seg.y - seg.h, 0)
            if self.ed.pars[seg.p]["cell"] and cell is None:
                d += max(seg.x - x, 0) * 0.01 + max(x - seg.x, 0) * 0.001
            if far is None or d < far:
                best, far = seg, d
        if best is None:
            return 0, 0
        line = None
        for ln, ly in self.lines(best):
            if line is None or y >= ly:
                line = ln
        return best.p, self.col_at(best.p, line, x - best.x - line.x)

    def col_at(self, p, ln, x):
        par = self.ed.pars[p]
        if not ln.frags or x <= 0:
            return ln.start
        for f in ln.frags:
            if x < f[0] + f[4]:
                m = resolved(par, f[3])
                at = f[0]
                for k, ch in enumerate(f[2]):
                    w = fonts.measure(ch, m[0], m[1], m[3])
                    if x < at + w / 2:
                        return f[1] + k
                    at += w
                return min(f[1] + len(f[2]), max(ln.start, self.line_end(p, ln)))
        return self.line_end(p, ln)

    def line_end(self, p, ln):
        """The last column of a line where the cursor still shows on that line."""
        t = self.ed.pars[p]["text"]
        if ln.end == len(t) and t[ln.end - 1:ln.end] != "\n":
            return ln.end
        return max(ln.start, ln.end - 1)

    def cur_line(self):
        """(segment index, line, y) of the cursor."""
        _, cy, _ = self.caret()
        for k, seg in enumerate(self.segs):
            if seg.p == self.ed.p:
                for ln, y in self.lines(seg):
                    if abs(y - cy) < 0.5:
                        return k, ln, y
        return 0, Line(0), 0

    def vertical(self, d, keep=False, far=None):
        """Up (-1), down (1), or `far` points (Page Up, Page Down)."""
        x, y, h = self.caret()
        want = self.want_x if self.want_x is not None else x
        ed = self.ed
        if far:
            p, c = self.hit(want, max(0, y + d * far))
        else:
            cell = ed.pars[ed.p]["cell"]
            best = None
            for seg in self.segs:                       # the nearest line above or below, in the same column
                other = ed.pars[seg.p]["cell"]
                for ln, ly in self.lines(seg):
                    gap = (ly - y) * d
                    if gap <= 0.5:
                        continue
                    if other and (not cell or other[0] == cell[0]):
                        side = max(seg.x - want, 0) + max(want - seg.x - 400, 0)
                        w = [t for t in self.cells if t[:3] == other]
                        if w and not (w[0][3] <= want < w[0][3] + w[0][5]):
                            if want >= w[0][3] or any([t[:2] == other[:2] and t[3] <= want < t[3] + t[5] for t in self.cells]):
                                continue
                    if best is None or gap < best[0]:
                        best = (gap, seg, ln)
            if best is None:
                p, c = (0, 0) if d < 0 else (len(ed.pars) - 1, len(ed.pars[-1]["text"]))
            else:
                _, seg, ln = best
                p, c = seg.p, self.col_at(seg.p, ln, want - seg.x - ln.x)
        ed.go(p, c, keep)
        self.want_x = want

    def home(self, keep=False):
        _, ln, _ = self.cur_line()
        self.ed.go(self.ed.p, ln.start, keep)

    def to_end(self, keep=False):
        _, ln, _ = self.cur_line()
        self.ed.go(self.ed.p, self.line_end(self.ed.p, ln), keep)

    # -- drawing --
    def picture(self, image, w, h):
        k = (id(image["data"]), int(w), int(h))
        s = self.pictures.get(k)
        if s is None:
            if len(self.pictures) > 24:
                self.pictures.clear()
            try:
                s = fonts.shrink(load_picture(image), w, h)
            except Exception:
                s = False
            self.pictures[k] = s
        return s

    def draw(self, surf, ox, oy, caret=True, clip=None):
        """Draw with the document's origin at pixel (ox, oy) of surf."""
        import pygame
        self.update()
        ed, z, col = self.ed, self.z, self.colors
        y0, y1 = clip or (0, surf.get_height())
        top, bottom = (y0 - oy) / z, (y1 - oy) / z
        rect = pygame.draw.rect
        for tid, r, c, x, y, w, h in self.cells:
            if y + h < top or y > bottom:
                continue
            box = (int(ox + x * z), int(oy + y * z), int((x + w) * z) - int(x * z) + 1, int((y + h) * z) - int(y * z) + 1)
            if r == 0 and ed.tables.get(tid, {}).get("header"):
                rect(surf, col["head"], box)
            rect(surf, col["grid"], box, 1)
        sel = ed.sel()
        for seg in self.segs:
            if seg.y + seg.h < top or seg.y > bottom:
                continue
            par = ed.pars[seg.p]
            if par["style"] == "cita":
                rect(surf, (190, 200, 216), (int(ox + (seg.x + 8) * z), int(oy + seg.y * z), max(2, int(2 * z)), int(seg.h * z)))
            elif par["style"] == "codigo":
                full = self.page.w - self.page.left - self.page.right if self.page else self.width
                rect(surf, (242, 244, 248), (int(ox + (seg.x - 4) * z), int(oy + seg.y * z),
                                             int((full + 8) * z), int((seg.h + 2) * z) + 1))
            if seg.label and not par["image"]:
                ln = par["_l"][3][0]
                m = resolved(par, runs_of(par)[0][1] if par["runs"] else PLAIN)
                f = fonts.face("sans", m[1], False, m[3] * z * fonts.SCALE)
                lx = seg.x + ln.x - 8 - fonts.measure(seg.label, "sans", m[1], m[3])
                fonts.draw(surf, seg.label, ox + lx * z, oy + (seg.y + ln.asc) * z, f, m[4])
            for ln, y in self.lines(seg):
                if y + ln.h < top or y > bottom:
                    continue
                self._draw_line(surf, ox, oy, seg, par, ln, y, sel)
        if caret:
            x, y, h = self.caret()
            px, py = int(ox + x * z), int(oy + y * z)
            rect(surf, col["caret"], (px, py + 1, 2 if z < 2 else 3, max(8, int(h * z) - 2)))

    def _draw_line(self, surf, ox, oy, seg, par, ln, y, sel):
        import pygame
        rect = pygame.draw.rect
        z, col = self.z, self.colors
        lx = seg.x + ln.x
        ty, th = int(oy + y * z), int((y + ln.h) * z) - int(y * z)
        if par["image"]:
            s = self.picture(par["image"], ln.w * z, ln.h * z)
            box = (int(ox + lx * z), ty, int(ln.w * z), int(ln.h * z))
            if s:
                surf.blit(s, box[:2])
            else:
                rect(surf, (236, 238, 243), box)
                rect(surf, (180, 186, 198), box, 1)
            if (sel and sel[0][0] <= seg.p <= sel[1][0]) or self.ed.p == seg.p:
                rect(surf, col["caret"], (box[0] - 2, box[1] - 2, box[2] + 4, box[3] + 4), 2)
                if self.ed.p == seg.p:
                    rect(surf, col["caret"], (box[0] + box[2] - 5, box[1] + box[3] - 5, 10, 10))
            return
        for f in ln.frags:
            if f[3][HL]:
                rect(surf, f[3][HL], (int(ox + (lx + f[0]) * z), ty + 1, int(f[4] * z) + 2, th - 1))
        if sel:
            (p1, c1), (p2, c2) = sel
            if p1 <= seg.p <= p2:
                a = max(ln.start, c1) if seg.p == p1 else ln.start
                b = min(ln.end, c2) if seg.p == p2 else ln.end
                if b > a or (ln.start == ln.end and p1 <= seg.p < p2 and a <= ln.start):
                    xa = lx + self.x_in(seg.p, ln, a)
                    xb = lx + self.x_in(seg.p, ln, b)
                    if seg.p < p2 and ln.end == len(par["text"]):
                        xb += 5
                    rect(surf, col["sel"], (int(ox + xa * z), ty, max(3, int((xb - xa) * z)), th + 1))
        base = oy + (y + ln.asc) * z
        for f in ln.frags:
            fam, bold, ital, size, color = resolved(par, f[3])
            x = ox + (lx + f[0]) * z
            s = f[2].rstrip(" \t")
            if s:
                fonts.draw(surf, s, x, base, fonts.face(fam, bold, ital, size * z * fonts.SCALE), color)
            if f[3][U] or f[3][LINK]:
                rect(surf, color, (int(x), int(base + 1.5 * z), int(f[4] * z) + 1, max(1, int(size * z / 16))))
            if f[3][S]:
                rect(surf, color, (int(x), int(base - size * z * 0.27), int(f[4] * z) + 1, max(1, int(size * z / 16))))


def load_picture(image):
    """The Surface of an image, decoded once."""
    s = image.get("_s")
    if s is None:
        from imaging import load
        s = image["_s"] = load(image["data"], image.get("name", ""))
    return s
