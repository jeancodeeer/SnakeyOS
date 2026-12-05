# pyos-app
# name: Hoja de calculo
# icon: sheet
# mode: window
#
# A spreadsheet: click a cell, type, Enter. A cell that starts with '='
# is a formula: A1, B2... are the values of other cells, $A$1 a fixed one,
# and Excel's functions work in English or Spanish (SUM/SUMA, AVERAGE/PROMEDIO,
# IF/SI, COUNTIF/CONTAR.SI...) with Excel's operators (^ & = <>), or plain
# Python. Shift+arrows or a drag select a range: copy, paste, clear, fill
# down (Ctrl+D) or right (Ctrl+R), sort; Ctrl+Z / Ctrl+Y undo and redo,
# Ctrl+F finds. Saved like Excel does: .xlsx (Excel, LibreOffice and Google
# Sheets open it, formulas included), and also .csv or .pdf.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App as Base


def _alnum(c):
    """str.isalnum for one character: MicroPython's str has no isalnum."""
    return c.isalpha() or c.isdigit()

COLS, ROWS = 26, 100
CW, RH = 96, 25
ROW_W = 46
TB_H = 44
FB_H = 38
SB_H = 24
HEAD = TB_H + FB_H

_ERRORS = ("#DIV/0!", "#CIRC!", "#ERR", "#REF!")


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _agg(fn):
    """max/min that work on ranges (A1:A5) and separate numbers, like Excel's."""
    def f(*args):
        nums = _nums(args)
        return fn(nums) if nums else 0
    return f


def _avg(*args):
    nums = _nums(args)
    return (sum(nums) / len(nums)) if nums else 0


def _sum_fn(*args):
    return sum(_nums(args))


def _flat(args):
    out = []
    for a in args:
        if isinstance(a, list):
            out.extend(a)
        else:
            out.append(a)
    return out


def _nums(args):
    return [v for v in _flat(args) if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _count(*args):
    return len(_nums(args))


def _counta(*args):
    return len([v for v in _flat(args) if v != ""])


def _median(*args):
    v = sorted(_nums(args))
    if not v:
        return 0
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


def _product(*args):
    out = 1
    for v in _nums(args):
        out *= v
    return out


def _round(x, n=0):
    n = int(n)
    f = 10 ** n
    v = abs(x) * f
    r = int(v + 0.5)                      # Excel rounds halves away from zero
    r = r / f if n > 0 else r * (10 ** -n) if n < 0 else r
    return -r if x < 0 else r


def _roundup(x, n=0):
    import math
    f = 10 ** int(n)
    r = math.ceil(abs(x) * f) / f
    return -r if x < 0 else (int(r) if n <= 0 else r)


def _rounddown(x, n=0):
    import math
    f = 10 ** int(n)
    r = math.floor(abs(x) * f) / f
    return -r if x < 0 else (int(r) if n <= 0 else r)


def _int(x):
    import math
    return int(math.floor(x))


def _if(cond, yes=True, no=False):
    return yes if cond else no


def _and(*args):
    return all(_flat(args))


def _or(*args):
    return any(_flat(args))


def _text(v):
    if isinstance(v, bool):
        return "VERDADERO" if v else "FALSO"
    if isinstance(v, float):
        return "%.10g" % v
    return str(v)


def _cat(*args):
    return "".join(_text(v) for v in _flat(args))


def _left(s, n=1):
    return _text(s)[:int(n)]


def _right(s, n=1):
    n = int(n)
    return _text(s)[-n:] if n > 0 else ""


def _mid(s, start, n):
    start = int(start) - 1
    return _text(s)[max(0, start):max(0, start) + int(n)]


def _trim(s):
    return " ".join(_text(s).split())


def _today():
    t = time.localtime()
    return "%04d-%02d-%02d" % (t[0], t[1], t[2])


def _now():
    t = time.localtime()
    return "%04d-%02d-%02d %02d:%02d" % (t[0], t[1], t[2], t[3], t[4])


def _crit(c):
    """An Excel criterion (5, ">5", "<>x", "=x") as a test function."""
    if not isinstance(c, str):
        return lambda v: v == c
    for op in (">=", "<=", "<>", ">", "<", "="):
        if c.startswith(op):
            rest = c[len(op):]
            break
    else:
        op, rest = "=", c
    ref = _parse_literal(rest)

    def test(v):
        if isinstance(ref, str) or isinstance(v, str):
            a, b = _text(v).lower(), _text(ref).lower()
            if op == "=":
                return a == b
            if op == "<>":
                return a != b
            if not (isinstance(v, (int, float)) and isinstance(ref, (int, float))):
                return False
        a, b = v, ref
        if op == "=":
            return a == b
        if op == "<>":
            return a != b
        if op == ">":
            return a > b
        if op == "<":
            return a < b
        if op == ">=":
            return a >= b
        return a <= b
    return test


def _countif(rng, c):
    t = _crit(c)
    return len([v for v in _flat([rng]) if t(v)])


def _sumif(rng, c, sum_rng=None):
    t = _crit(c)
    vals = _flat([rng])
    other = _flat([sum_rng]) if sum_rng is not None else vals
    out = 0
    for i, v in enumerate(vals):
        if t(v) and i < len(other):
            w = other[i]
            if isinstance(w, (int, float)) and not isinstance(w, bool):
                out += w
    return out


def _averageif(rng, c, avg_rng=None):
    t = _crit(c)
    vals = _flat([rng])
    other = _flat([avg_rng]) if avg_rng is not None else vals
    got = [other[i] for i, v in enumerate(vals) if t(v) and i < len(other)
           and isinstance(other[i], (int, float)) and not isinstance(other[i], bool)]
    return sum(got) / len(got) if got else "#DIV/0!"


def _iferror(v, alt=""):
    return alt if isinstance(v, str) and v in _ERRORS else v


def _vlookup(key, table, col, exact=True):
    rows = _ROWS.get(id(table))
    if not rows:
        return "#REF!"
    col = int(col) - 1
    for row in rows:
        v = row[0]
        if v == key or (isinstance(v, str) and isinstance(key, str) and v.lower() == key.lower()):
            return row[col] if 0 <= col < len(row) else "#REF!"
    return "#ERR"


def _math(name):
    def f(*a):
        import math
        return getattr(math, name)(*a)
    return f


def _log(x, base=10):
    import math
    return math.log(x) / math.log(base)


# canonical (English, upper case) name -> function
FUNCS = {
    "SUM": _sum_fn, "AVERAGE": _avg, "MAX": _agg(max), "MIN": _agg(min), "COUNT": _count,
    "COUNTA": _counta, "MEDIAN": _median, "PRODUCT": _product, "ABS": abs, "ROUND": _round,
    "ROUNDUP": _roundup, "ROUNDDOWN": _rounddown, "INT": _int, "MOD": lambda a, b: a % b,
    "POWER": lambda a, b: a ** b, "SQRT": _math("sqrt"), "PI": lambda: 3.141592653589793,
    "EXP": _math("exp"), "LN": _math("log"), "LOG": _log, "LOG10": lambda x: _log(x, 10),
    "SIN": _math("sin"), "COS": _math("cos"), "TAN": _math("tan"),
    "IF": _if, "AND": _and, "OR": _or, "NOT": lambda v: not v, "IFERROR": _iferror,
    "CONCAT": _cat, "CONCATENATE": _cat, "UPPER": lambda s: _text(s).upper(),
    "LOWER": lambda s: _text(s).lower(), "LEN": lambda s: len(_text(s)), "LEFT": _left,
    "RIGHT": _right, "MID": _mid, "TRIM": _trim, "TODAY": _today, "NOW": _now,
    "COUNTIF": _countif, "SUMIF": _sumif, "AVERAGEIF": _averageif, "VLOOKUP": _vlookup,
}
# Spanish Excel names
ALIASES = {
    "SUMA": "SUM", "PROMEDIO": "AVERAGE", "CONTAR": "COUNT", "CONTARA": "COUNTA",
    "MEDIANA": "MEDIAN", "PRODUCTO": "PRODUCT", "REDONDEAR": "ROUND", "REDONDEAR.MAS": "ROUNDUP",
    "REDONDEAR.MENOS": "ROUNDDOWN", "ENTERO": "INT", "RESIDUO": "MOD", "POTENCIA": "POWER",
    "RAIZ": "SQRT", "SI": "IF", "Y": "AND", "O": "OR", "NO": "NOT", "SI.ERROR": "IFERROR",
    "CONCATENAR": "CONCATENATE", "MAYUSC": "UPPER", "MINUSC": "LOWER", "LARGO": "LEN",
    "IZQUIERDA": "LEFT", "DERECHA": "RIGHT", "EXTRAE": "MID", "ESPACIOS": "TRIM", "HOY": "TODAY",
    "AHORA": "NOW", "CONTAR.SI": "COUNTIF", "SUMAR.SI": "SUMIF", "PROMEDIO.SI": "AVERAGEIF",
    "BUSCARV": "VLOOKUP", "SENO": "SIN", "TRUE": "TRUE", "VERDADERO": "TRUE", "FALSO": "FALSE",
}


def _func_name(word):
    """The canonical name of a function word (any case, English or Spanish), or None."""
    u = word.upper()
    if u in FUNCS or u in ("TRUE", "FALSE"):
        return u
    return ALIASES.get(u)


def _amp(s):
    """Excel's & (marked as \x00) -> _cat(a, b), inside each bracket level."""
    n = len(s)

    def seq(i, stop):
        parts, cur = [], []
        while i < n and s[i] not in stop:
            ch = s[i]
            if ch in "\"'":
                j = i + 1
                while j < n and s[j] != ch:
                    j += 2 if s[j] == "\\" else 1
                cur.append(s[i:j + 1])
                i = j + 1
            elif ch in "([":
                close = ")" if ch == "(" else "]"
                args = []
                i += 1
                while True:
                    a, i = seq(i, "," + close)
                    args.append(a)
                    if i >= n or s[i] == close:
                        break
                    i += 1
                cur.append(ch + ",".join(args) + close)
                i += 1
            elif ch == "\x00":
                parts.append("".join(cur))
                cur = []
                i += 1
            else:
                cur.append(ch)
                i += 1
        parts.append("".join(cur))
        if len(parts) > 1:
            return "_cat(%s)" % ",".join(parts), i
        return parts[0], i

    return seq(0, "")[0]


def _map_refs(raw, fn):
    """The formula with each cell reference passed through fn(c, r, abs_c, abs_r),
    which returns the new (c, r) or None (the reference is gone: #REF!)."""
    out, i, n = [], 0, len(raw)
    while i < n:
        ch = raw[i]
        if ch in "\"'":
            j = raw.find(ch, i + 1)
            j = n if j < 0 else j + 1
            out.append(raw[i:j])
            i = j
            continue
        if (ch == "$" or ch.isalpha()) and not (i and (_alnum(raw[i - 1]) or raw[i - 1] in "_.")):
            j = i
            absc = raw[j] == "$"
            if absc:
                j += 1
            k = j
            while k < n and raw[k].isalpha():
                k += 1
            letters = raw[j:k]
            absr = k < n and raw[k] == "$"
            m = k + 1 if absr else k
            d = m
            while d < n and raw[d].isdigit():
                d += 1
            ok = 1 <= len(letters) <= 2 and d > m and not (d < n and (_alnum(raw[d]) or raw[d] in "_("))
            if ok:
                ref = _parse_ref(letters + raw[m:d])
                if ref is not None:
                    new = fn(ref[0], ref[1], absc, absr)
                    if new is None or new[0] < 0 or new[1] < 0:
                        out.append("#REF!")
                    else:
                        out.append(("$" if absc else "") + cell_name(new[0], 0)[:-1] +
                                   ("$" if absr else "") + str(new[1] + 1))
                    i = d
                    continue
            k = max(k, i + 1)
            while k < n and (_alnum(raw[k]) or raw[k] in "_."):
                k += 1
            out.append(raw[i:k])
            i = k
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _no_dollars(s):
    out, q = [], None
    for ch in s:
        if q:
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "$":
            continue
        out.append(ch)
    return "".join(out)


def _shift(raw, dc, dr):
    """A formula copied dc columns and dr rows away (relative references move)."""
    if not raw.startswith("="):
        return raw
    return _map_refs(raw, lambda c, r, ac, ar: (c if ac else c + dc, r if ar else r + dr))


def _canon(raw):
    """A formula with its function names in Excel's English (for .xlsx files)."""
    if not raw.startswith("="):
        return raw
    out, i, n = [], 0, len(raw)
    while i < n:
        ch = raw[i]
        if ch in "\"'":
            j = raw.find(ch, i + 1)
            j = n if j < 0 else j + 1
            out.append(raw[i:j])
            i = j
        elif ch.isalpha() or ch == "_":
            j = i
            while j < n and (_alnum(raw[j]) or raw[j] in "_."):
                j += 1
            word = raw[i:j]
            k = j
            while k < n and raw[k] == " ":
                k += 1
            name = _func_name(word) if k < n and raw[k] == "(" else None
            out.append(name if name else word)
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def cell_name(c, r):
    name = ""
    n = c + 1
    while n:
        n, rest = divmod(n - 1, 26)
        name = chr(65 + rest) + name
    return "%s%d" % (name, r + 1)


def _parse_ref(word):
    n = len(word)
    if n < 2 or n > 7:
        return None
    i = 0
    while i < n and word[i].isalpha():
        i += 1
    if i == 0 or i > 2 or i == n:
        return None
    rest = word[i:]
    if not rest.isdigit():
        return None
    row = int(rest) - 1
    if row < 0 or row >= 10000:
        return None
    col = 0
    for ch in word[:i].upper():
        col = col * 26 + (ord(ch) - 64)
    col -= 1
    if col < 0 or col >= 100:
        return None
    return col, row


# id(range list) -> its rows, for the lookups (MicroPython lists take no attributes)
_ROWS = {}


def _is_finite_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (v == v) and abs(v) != float("inf")


def _parse_literal(raw):
    if not raw or "_" in raw:
        return raw
    try:
        if any(ch in raw for ch in ".eE"):
            v = float(raw)
            return v if (v == v and abs(v) != float("inf")) else raw
        return int(raw)
    except ValueError:
        return raw


def _palette():
    mode = getattr(T, "mode", "claro")
    acc = T.ACCENT
    if mode == "contraste":
        return {
            "grid_bg": (0, 0, 0),
            "row_alt": (0, 0, 0),
            "grid_line": (128, 128, 128),
            "hdr_bg": (22, 22, 22),
            "hdr_border": (255, 255, 255),
            "hdr_active_bg": (0, 70, 160),
            "hdr_active_fg": (255, 255, 0),
            "sel_border": (255, 255, 0),
            "sel_fill": (0, 56, 130),
            "fx_bg": (32, 32, 32),
            "fx_fg": (255, 255, 0),
            "err": (255, 110, 110),
            "formula_dot": (0, 255, 160),
            "pill_bg": (24, 24, 24),
        }
    if mode == "oscuro":
        sel_border = tuple(min(255, c + 65) for c in acc[:3])
        return {
            "grid_bg": T.FIELD,
            "row_alt": (36, 40, 50),
            "grid_line": T.DIVIDER,
            "hdr_bg": (34, 37, 47),
            "hdr_border": (64, 70, 84),
            "hdr_active_bg": T.SELECT,
            "hdr_active_fg": (236, 242, 255),
            "sel_border": sel_border,
            "sel_fill": T.SELECT,
            "fx_bg": T.SELECT,
            "fx_fg": sel_border,
            "err": (255, 118, 112),
            "formula_dot": (72, 212, 120),
            "pill_bg": (46, 51, 64),
        }
    return {
        "grid_bg": T.FIELD,
        "row_alt": (247, 249, 253),
        "grid_line": T.DIVIDER,
        "hdr_bg": (237, 240, 247),
        "hdr_border": (208, 214, 226),
        "hdr_active_bg": T.SELECT,
        "hdr_active_fg": acc,
        "sel_border": acc,
        "sel_fill": T.SELECT,
        "fx_bg": T.SELECT,
        "fx_fg": acc,
        "err": (210, 48, 48),
        "formula_dot": (38, 166, 86),
        "pill_bg": (232, 237, 246),
    }


class App(Base):
    title = "Hoja de calculo"
    size = (820, 560)

    def __init__(self, win, path="/disk/Documentos/hoja.xlsx"):
        Base.__init__(self, win)
        self.path = path
        self.cells = {}
        self.max_cols = COLS
        self.max_rows = ROWS
        self.sel = (0, 0)
        self.scroll_c = 0
        self.scroll_r = 0
        self.editing = None
        self.edit_mode = "quick"
        self.cursor = 0
        self.modified = False
        self._val_cache = {}
        self._visiting = set()
        self._stats_text = "0 celdas"
        self._last_click = (0, None)
        self.msg = ""
        self.anchor = None             # the other corner of a selected range, or None
        self._drag = False
        self._undo = []
        self._redo = []
        self._copied = None            # (c0, r0, text, cut) of the last copy, to move formulas on paste
        self._find = ""
        self._force_close = False

        self.form = ui.Form()
        self.btn_new = self.form.add(ui.Button((0, 0, 60, 28), "Nuevo", self.new_sheet))
        self.btn_edit = self.form.add(ui.Button((0, 0, 72, 28), "Editar", self.edit_menu))
        self.btn_open = self.form.add(ui.Button((0, 0, 64, 28), "Abrir", self.ask_open))
        self.btn_pdf = self.form.add(ui.Button((0, 0, 48, 28), "PDF", self.export_pdf))
        self.btn_save_as = self.form.add(ui.Button((0, 0, 106, 28), "Guardar como", self.ask_save))
        self.btn_save = self.form.add(ui.Button((0, 0, 80, 28), "Guardar", self.save, primary=True))

        self.badge_rect = pygame.Rect(10, TB_H + 5, 56, 28)
        self.fx_rect = pygame.Rect(72, TB_H + 5, 32, 28)
        self.fbar_rect = pygame.Rect(110, TB_H + 5, 400, 28)
        self.pill_rect = pygame.Rect(12, 8, 200, 28)

        self.load()
        self._layout()
        self._update_title()

    def _layout(self):
        w = self.win.w
        y = 8
        rx = w - 10
        compact = w < 540
        for btn, bw, hide in (
            (self.btn_save, 80, False),
            (self.btn_save_as, 106, False),
            (self.btn_open, 64, False),
            (self.btn_edit, 72, False),
            (self.btn_pdf, 48, compact),
            (self.btn_new, 60, compact),
        ):
            btn.visible = not hide
            if btn.visible:
                rx -= bw
                btn.rect = pygame.Rect(rx, y, bw, 28)
                rx -= 6

        pill_w = max(80, min(260, rx - 16))
        self.pill_rect = pygame.Rect(12, y, pill_w, 28)
        self.badge_rect = pygame.Rect(10, TB_H + 5, 56, 28)
        self.fx_rect = pygame.Rect(72, TB_H + 5, 32, 28)
        self.fbar_rect = pygame.Rect(110, TB_H + 5, max(80, w - 120), 28)
        self._clamp_scroll()

    def resized(self, w, h):
        self._layout()
        self._ensure_visible()

    def _vis_cols(self):
        return max(1, (self.win.w - ROW_W - 10) // CW)

    def _vis_rows(self):
        return max(1, (self.win.h - HEAD - RH - SB_H - 10) // RH)

    def _clamp_scroll(self):
        vc = self._vis_cols()
        vr = self._vis_rows()
        self.scroll_c = max(0, min(max(0, self.max_cols - vc), self.scroll_c))
        self.scroll_r = max(0, min(max(0, self.max_rows - vr), self.scroll_r))

    def _ensure_visible(self):
        c, r = self.sel
        vc = self._vis_cols()
        vr = self._vis_rows()
        if c < self.scroll_c:
            self.scroll_c = c
        elif c >= self.scroll_c + vc:
            self.scroll_c = c - vc + 1
        if r < self.scroll_r:
            self.scroll_r = r
        elif r >= self.scroll_r + vr:
            self.scroll_r = r - vr + 1
        self._clamp_scroll()

    def _update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "hoja.xlsx"
        if hasattr(self.win, "set_title"):
            self.win.set_title(("*" if self.modified else "") + name + " - Hoja de calculo")

    def _invalidate_cache(self):
        self._val_cache.clear()
        self._visiting.clear()
        self._refresh_stats()

    def _refresh_stats(self):
        count = 0
        total = 0.0
        num_count = 0
        for (c, r), raw in self.cells.items():
            if raw != "":
                count += 1
                v = self.value(c, r)
                if _is_finite_num(v):
                    total += v
                    num_count += 1
        if num_count > 0:
            if total == int(total):
                s_tot = str(int(total))
            else:
                s_tot = "%.6g" % total
            self._stats_text = "%d celdas · Suma: %s" % (count, s_tot)
        else:
            self._stats_text = "%d celdas" % count

    # ---- files: .xlsx like Excel, and .csv, .pdf ----
    def load(self, path=None):
        from office import excel, files
        path = path or self.path
        try:
            data = files.read(path)
        except OSError:
            self._invalidate_cache()
            return                                        # a new sheet
        try:
            if files.ext(path) == "xlsx":
                loaded = excel.from_xlsx(data)
            else:
                loaded = excel.from_csv(data.decode())
        except Exception as e:
            self.msg = "No se pudo abrir: %s" % e
            _sfx("error")
            return
        self.cells = loaded
        self.path = path
        self.editing = None
        self.anchor = None
        self._undo, self._redo = [], []
        self.sel = (0, 0)
        self.scroll_c = 0
        self.scroll_r = 0
        self.modified = False
        max_c = max([c for c, _ in self.cells] + [0]) + 1
        max_r = max([r for _, r in self.cells] + [0]) + 1
        self.max_cols = max(COLS, max_c)
        self.max_rows = max(ROWS, max_r)
        self._invalidate_cache()
        self._update_title()
        self.msg = "Abierto: %s" % path

    def new_sheet(self):
        def do_new():
            self.cells = {}
            self.max_cols = COLS
            self.max_rows = ROWS
            self.sel = (0, 0)
            self.scroll_c = 0
            self.scroll_r = 0
            self.editing = None
            self.anchor = None
            self._undo, self._redo = [], []
            self.modified = False
            self._invalidate_cache()
            self._update_title()
            self.msg = "Hoja nueva"
            _sfx("click")

        if self.modified and self.cells:
            ui.confirm("Nueva hoja", "Descartar los cambios sin guardar?", lambda ok: ok and do_new())
        else:
            do_new()

    def write(self, path):
        from office import excel, files
        kind = files.ext(path)
        if kind == "xlsx":
            canon = {}
            for k, raw in self.cells.items():
                canon[k] = _canon(raw)
            data = excel.to_xlsx(canon, self.value, "Hoja1")
        elif kind == "pdf":
            data = self.pdf(path.rsplit("/", 1)[-1])
        else:
            data = excel.to_csv(self.cells, self.value)
        files.write(path, data)

    def save(self):
        self.commit()
        try:
            self.write(self.path)
            self.modified = False
            self._update_title()
            self.msg = "Guardado en " + self.path
            _sfx("click")
        except OSError as e:
            self.msg = "No se pudo guardar: %s" % e
            _sfx("error")

    def export_pdf(self):
        from office import files
        self.commit()
        default_pdf = files.with_ext(self.path, "pdf")

        def chosen(p):
            if files.ext(p) != "pdf":
                p = files.with_ext(p, "pdf")
            try:
                self.write(p)
                self.msg = "Exportado PDF: " + p
                _sfx("click")
            except OSError as e:
                self.msg = "No se pudo exportar: %s" % e
                _sfx("error")

        ui.ask("Exportar PDF", "Ruta del PDF:", default_pdf, chosen)

    def ask_save(self):
        from office import files
        self.commit()

        def chosen(p):
            if files.ext(p) not in ("xlsx", "csv", "pdf"):
                p = files.with_ext(p, "xlsx")
            if files.ext(p) == "pdf":                      # a PDF is an export: keep editing the sheet
                try:
                    self.write(p)
                    self.msg = "Exportado: " + p
                    _sfx("click")
                except OSError as e:
                    self.msg = "No se pudo exportar: %s" % e
                    _sfx("error")
                return
            self.path = p
            self.save()

        ui.ask("Guardar como", "Ruta (.xlsx, .csv o .pdf):", self.path, chosen)

    def ask_open(self):
        self.commit()
        ui.ask("Abrir", "Ruta de la hoja (.xlsx o .csv):", self.path, lambda p: self.load(p))

    def pdf(self, title):
        """The sheet as a table in a PDF (values, not formulas), like Excel's export."""
        from pyos.printing import PDF, _pdf_string, _info
        from office import word
        used = [k for k in self.cells]
        cols = max([c for c, _ in used] + [0]) + 1
        rows = max([r for _, r in used] + [0]) + 1
        cw = min(64, max(28, (595 - 80) // max(1, cols)))
        rh, left, top = 16, 40, 800
        pdf = PDF()
        pages_obj = pdf.reserve()
        font = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        per_page = (top - 40) // rh
        kids = []
        for first in range(0, rows, per_page):
            out = bytearray(b"0.8 g 0.5 w\n")
            n = min(per_page, rows - first)
            for k in range(n + 1):                                 # the grid
                y = top - k * rh
                out += b"%d %d m %d %d l S\n" % (left, y, left + cols * cw, y)
            for c in range(cols + 1):
                out += b"%d %d m %d %d l S\n" % (left + c * cw, top, left + c * cw, top - n * rh)
            out += b"0 g\n"
            for k in range(n):
                for c in range(cols):
                    v = self.value(c, first + k) if (c, first + k) in self.cells else ""
                    s = ("%.6g" % v) if isinstance(v, float) else str(v)
                    while s and word.text_width(s, 9) > cw - 6:
                        s = s[:-1]
                    num = isinstance(v, (int, float)) and not isinstance(v, bool)
                    x = left + c * cw + (cw - 3 - word.text_width(s, 9) if num else 3)
                    out += b"BT /F1 9 Tf %.1f %d Td " % (x, top - k * rh - 12) + _pdf_string(s) + b" Tj ET\n"
            stream = pdf.stream("", bytes(out))
            kids.append(pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                                "/Resources << /Font << /F1 %d 0 R >> >> >>" % (pages_obj, stream, font)))
        pdf.set(pages_obj, "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids)))
        root = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)
        return pdf.output(root, _info(pdf, title))

    # ---- formula evaluation (cached + cycle-safe) ----
    def value(self, c, r, depth=0):
        key = (c, r)
        if key in self._val_cache:
            return self._val_cache[key]
        raw = self.cells.get(key)
        if not raw:
            return ""
        if not raw.startswith("="):
            val = _parse_literal(raw)
            self._val_cache[key] = val
            return val
        if key in self._visiting:
            return "#CIRC!"
        self._visiting.add(key)
        try:
            val = self._eval_formula(raw[1:].strip())
        finally:
            self._visiting.discard(key)
        self._val_cache[key] = val
        return val

    def _eval_formula(self, expr):
        if not expr:
            return ""
        env = {"__builtins__": {}, "len": len, "int": int, "float": float, "str": str, "_cat": _cat,
               "TRUE": True, "FALSE": False, "True": True, "False": False}
        for name, fn in FUNCS.items():
            env[name] = fn
        if "$" in expr:                              # $A$1: a fixed reference reads like A1
            expr = _no_dollars(expr)
        out = []
        i, n = 0, len(expr)
        range_idx = 0
        amp = False
        mine = []
        while i < n:
            ch = expr[i]
            if ch in "^&<=":
                nxt = expr[i + 1] if i + 1 < n else ""
                prev = out[-1][-1:] if out else ""
                if ch == "^":
                    out.append("**")
                elif ch == "&":
                    out.append("\x00")
                    amp = True
                elif ch == "<" and nxt == ">":
                    out.append("!=")
                    i += 1
                elif ch == "=" and nxt != "=" and prev not in ("<", ">", "!", "="):
                    out.append("==")
                else:
                    out.append(ch)
                i += 1
                continue
            if ch in ('"', "'"):
                q = ch
                j = i + 1
                while j < n:
                    if expr[j] == "\\" and j + 1 < n:
                        j += 2
                    elif expr[j] == q:
                        j += 1
                        break
                    else:
                        j += 1
                out.append(expr[i:j])
                i = j
            elif ch.isalpha() or ch == "_":
                j = i + 1
                while j < n and (_alnum(expr[j]) or expr[j] == "_" or
                                 (expr[j] == "." and j + 1 < n and expr[j + 1].isalpha())):
                    j += 1
                word = expr[i:j]
                ref_a = _parse_ref(word)
                # Check for cell range A1:B5
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if ref_a is not None and k < n and expr[k] == ":":
                    m = k + 1
                    while m < n and expr[m] == " ":
                        m += 1
                    p = m
                    while p < n and _alnum(expr[p]):
                        p += 1
                    ref_b = _parse_ref(expr[m:p])
                    if ref_b is not None:
                        ca, ra = ref_a
                        cb, rb = ref_b
                        c0, c1 = min(ca, cb), max(ca, cb)
                        r0, r1 = min(ra, rb), max(ra, rb)
                        if (c1 - c0 + 1) * (r1 - r0 + 1) > 10000:
                            return "#ERR"
                        vals = []
                        rows = []
                        for y in range(r0, r1 + 1):
                            row = []
                            for x in range(c0, c1 + 1):
                                v = self.value(x, y)
                                if isinstance(v, str) and v in _ERRORS:
                                    return v
                                row.append(v)
                            rows.append(row)
                        for x in range(c0, c1 + 1):
                            for row in rows:
                                vals.append(row[x - c0])
                        _ROWS[id(vals)] = rows
                        mine.append(id(vals))
                        rname = "__rng_%d" % range_idx
                        range_idx += 1
                        env[rname] = vals
                        out.append(rname)
                        i = p
                        continue
                # Check single cell ref (not followed by '(' like a function call)
                if ref_a is not None and (k >= n or expr[k] != "("):
                    v = self.value(ref_a[0], ref_a[1])
                    if isinstance(v, str) and v in _ERRORS:
                        return v
                    env[word] = 0 if v == "" else v
                    out.append(word)
                elif word not in env and k < n and expr[k] == "(" and _func_name(word):
                    out.append(_func_name(word))
                elif word not in env and _func_name(word) in ("TRUE", "FALSE"):
                    out.append(_func_name(word))
                else:
                    out.append(word)
                i = j
            else:
                out.append(ch)
                i += 1

        compiled = "".join(out)
        if amp:
            compiled = _amp(compiled)
        try:
            res = eval(compiled, env)
        except ZeroDivisionError:
            return "#DIV/0!"
        except Exception:
            return "#ERR"
        finally:
            for i in mine:
                _ROWS.pop(i, None)
        if isinstance(res, float) and not _is_finite_num(res):
            return "#ERR"
        return res

    @staticmethod
    def _sum(values):
        return _sum_fn(values)

    # ---- rendering (macOS Numbers Liquid Glass) ----
    def draw(self, surf):
        pal = _palette()
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)

        # Toolbar (Liquid Glass)
        surf.blit(glass.panel(w, TB_H, radius=0, alpha=195, border=True), (0, 0))
        name = self.path.rsplit("/", 1)[-1] if self.path else "hoja.xlsx"
        pill_label = ("%s *" % name) if self.modified else name
        ui.box(surf, self.pill_rect, pal["pill_bg"], T.FIELD_BORDER, 8)
        ui.text(surf, pill_label, self.pill_rect.x + 10, self.pill_rect.y + 6,
                T.TEXT, ui.font(12, True), max_w=self.pill_rect.w - 20)
        self.form.draw(surf)

        # Formula Bar (Liquid Glass)
        surf.blit(glass.panel(w, FB_H, radius=0, alpha=150, border=True), (0, TB_H))
        c, r = self.sel
        ui.box(surf, self.badge_rect, T.ACCENT, None, 8)
        f_bold = ui.font(12, True)
        ui.text(surf, cell_name(c, r), self.badge_rect.centerx,
                self.badge_rect.y + (self.badge_rect.h - f_bold.get_height()) // 2,
                T.ACCENT_TEXT, f_bold, max_w=self.badge_rect.w - 8, center=True)

        shown = self.editing if self.editing is not None else self.cells.get(self.sel, "")
        is_formula = shown.startswith("=")
        fx_border = pal["sel_border"] if (self.editing is not None and is_formula) else T.FIELD_BORDER
        ui.box(surf, self.fx_rect, pal["fx_bg"], fx_border, 8)
        ui.text(surf, "fx", self.fx_rect.centerx,
                self.fx_rect.y + (self.fx_rect.h - f_bold.get_height()) // 2,
                pal["fx_fg"], f_bold, center=True)

        fb = self.fbar_rect
        ui.box(surf, fb, T.FIELD, pal["sel_border"] if self.editing is not None else T.FIELD_BORDER, 8)
        f = ui.FONT()
        ty = fb.y + (fb.h - f.get_height()) // 2
        inner_w = max(8, fb.w - 16)
        if self.editing is not None:
            before = self.editing[:self.cursor]
            shift_x = max(0, ui.width(before, f) - inner_w)
            if self.editing:
                img = ui.render(self.editing, T.TEXT, f)
                surf.blit(img, (fb.x + 8, ty), (shift_x, 0, inner_w, img.get_height()))
            cx_bar = fb.x + 8 + ui.width(before, f) - shift_x
            pygame.draw.line(surf, pal["sel_border"], (cx_bar, ty + 1), (cx_bar, ty + f.get_height() - 2), 2)
        elif shown:
            ui.text(surf, shown, fb.x + 8, ty, T.TEXT, f, max_w=inner_w)
        else:
            ui.text(surf, "Valor o formula (=A1*2, =sum(A1:A5))", fb.x + 8, ty, T.MUTED, f, max_w=inner_w)

        # Grid geometry
        grid_y = HEAD
        grid_bottom = h - SB_H
        grid_h = max(RH, grid_bottom - grid_y)
        vis_cols = min(self.max_cols - self.scroll_c, (w - ROW_W + CW - 1) // CW)
        vis_rows = min(self.max_rows - self.scroll_r, max(0, (grid_h - RH + RH - 1) // RH))
        full_grid_w = min(w - ROW_W, vis_cols * CW)
        full_grid_h = min(grid_h - RH, vis_rows * RH)

        # Grid base & subtle alternating row fills (fast batch drawing)
        pygame.draw.rect(surf, pal["grid_bg"], (ROW_W, grid_y + RH, full_grid_w, full_grid_h))
        if pal["row_alt"] != pal["grid_bg"]:
            for j in range(vis_rows):
                rr = self.scroll_r + j
                if rr % 2 == 1:
                    ry = grid_y + RH + j * RH
                    rh_draw = min(RH, grid_bottom - ry)
                    if rh_draw > 0:
                        pygame.draw.rect(surf, pal["row_alt"], (ROW_W, ry, full_grid_w, rh_draw))

        # Highlight selected cell background before text & grid lines
        if self.editing is None and self.scroll_r <= r < self.scroll_r + vis_rows and self.scroll_c <= c < self.scroll_c + vis_cols:
            ry = grid_y + RH + (r - self.scroll_r) * RH
            rh_draw = min(RH, grid_bottom - ry)
            cx = ROW_W + (c - self.scroll_c) * CW
            cw_draw = min(CW, w - cx)
            if rh_draw > 2 and cw_draw > 2:
                pygame.draw.rect(surf, pal["sel_fill"], (cx, ry, cw_draw, rh_draw))

        # The selected range
        if self._is_range():
            c0, r0, c1, r1 = self._range()
            x0 = ROW_W + (max(c0, self.scroll_c) - self.scroll_c) * CW
            y0 = grid_y + RH + (max(r0, self.scroll_r) - self.scroll_r) * RH
            x1 = min(w, ROW_W + (c1 + 1 - self.scroll_c) * CW)
            y1 = min(grid_bottom, grid_y + RH + (r1 + 1 - self.scroll_r) * RH)
            if x1 > x0 and y1 > y0 and c1 >= self.scroll_c and r1 >= self.scroll_r:
                pygame.draw.rect(surf, pal["sel_fill"], (x0, y0, x1 - x0, y1 - y0))
                self._range_box = (x0, y0, x1 - x0, y1 - y0)
            else:
                self._range_box = None
        else:
            self._range_box = None

        # Grid lines (single pass horizontal & vertical)
        line_col = pal["grid_line"]
        for i in range(vis_cols + 1):
            lx = ROW_W + i * CW
            if lx < w:
                pygame.draw.line(surf, line_col, (lx, grid_y + RH), (lx, grid_y + RH + full_grid_h))
        for j in range(vis_rows + 1):
            ly = grid_y + RH + j * RH
            if ly <= grid_bottom:
                pygame.draw.line(surf, line_col, (ROW_W, ly), (ROW_W + full_grid_w, ly))

        # Corner & Column headers
        pygame.draw.rect(surf, pal["hdr_bg"], (0, grid_y, ROW_W, RH))
        pygame.draw.line(surf, pal["hdr_border"], (0, grid_y + RH - 1), (ROW_W, grid_y + RH - 1))
        pygame.draw.line(surf, pal["hdr_border"], (ROW_W - 1, grid_y), (ROW_W - 1, grid_bottom))

        f_hdr = ui.font(12, True)
        f_hdr_norm = ui.font(12, False)
        for i in range(vis_cols):
            cc = self.scroll_c + i
            x = ROW_W + i * CW
            cw_draw = min(CW, w - x)
            if cw_draw <= 0:
                break
            active_c = (cc == c)
            bg = pal["hdr_active_bg"] if active_c else pal["hdr_bg"]
            fg = pal["hdr_active_fg"] if active_c else T.MUTED
            hf = f_hdr if active_c else f_hdr_norm
            pygame.draw.rect(surf, bg, (x, grid_y, cw_draw, RH))
            pygame.draw.line(surf, pal["hdr_border"], (x + cw_draw - 1, grid_y), (x + cw_draw - 1, grid_y + RH - 1))
            pygame.draw.line(surf, pal["hdr_border"], (x, grid_y + RH - 1), (x + cw_draw, grid_y + RH - 1))
            if active_c:
                pygame.draw.rect(surf, pal["sel_border"], (x, grid_y + RH - 2, cw_draw, 2))
            if cw_draw >= 24:
                lbl = cell_name(cc, 0)[:-1]
                ui.text(surf, lbl, x + cw_draw // 2, grid_y + (RH - hf.get_height()) // 2, fg, hf, center=True)

        # Row headers
        for j in range(vis_rows):
            rr = self.scroll_r + j
            y = grid_y + RH + j * RH
            rh_draw = min(RH, grid_bottom - y)
            if rh_draw <= 0:
                break
            active_r = (rr == r)
            bg = pal["hdr_active_bg"] if active_r else pal["hdr_bg"]
            fg = pal["hdr_active_fg"] if active_r else T.MUTED
            hf = f_hdr if active_r else f_hdr_norm
            pygame.draw.rect(surf, bg, (0, y, ROW_W, rh_draw))
            pygame.draw.line(surf, pal["hdr_border"], (0, y + rh_draw - 1), (ROW_W - 1, y + rh_draw - 1))
            pygame.draw.line(surf, pal["hdr_border"], (ROW_W - 1, y), (ROW_W - 1, y + rh_draw))
            if active_r:
                pygame.draw.rect(surf, pal["sel_border"], (ROW_W - 2, y, 2, rh_draw))
            if rh_draw >= 14:
                ui.text(surf, str(rr + 1), ROW_W // 2, y + (rh_draw - hf.get_height()) // 2, fg, hf, center=True)

        # Cell values (cached — zero formula evaluation in draw loop after first pass)
        text_y_off = (RH - f.get_height()) // 2
        for j in range(vis_rows):
            rr = self.scroll_r + j
            y = grid_y + RH + j * RH
            if y + 12 > grid_bottom:
                break
            for i in range(vis_cols):
                cc = self.scroll_c + i
                x = ROW_W + i * CW
                cw_draw = min(CW, w - x)
                if cw_draw < 16:
                    break
                key = (cc, rr)
                if self.editing is not None and key == self.sel:
                    continue
                raw = self.cells.get(key)
                if not raw:
                    continue
                v = self.value(cc, rr)
                if v == "":
                    continue
                is_err = isinstance(v, str) and v in _ERRORS
                s = ("%.6g" % v) if isinstance(v, float) else str(v)
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                fg = pal["err"] if is_err else T.TEXT
                cf = f_hdr if is_err else f
                avail = max(4, cw_draw - 10)
                if num:
                    tw = min(avail, ui.width(s, cf))
                    ui.text(surf, s, x + cw_draw - tw - 5, y + text_y_off, fg, cf, avail)
                else:
                    ui.text(surf, s, x + 5, y + text_y_off, fg, cf, avail)
                if raw.startswith("="):
                    pygame.draw.rect(surf, pal["formula_dot"], (x + 2, y + 2, 3, 3))

        # Active cell selection box (and inline editing text if editing)
        if self.scroll_c <= c < self.scroll_c + vis_cols and self.scroll_r <= r < self.scroll_r + vis_rows:
            cx = ROW_W + (c - self.scroll_c) * CW
            cy = grid_y + RH + (r - self.scroll_r) * RH
            cw_draw = min(CW, w - cx)
            rh_draw = min(RH, grid_bottom - cy)
            if cw_draw > 4 and rh_draw > 4:
                if self.editing is not None:
                    pygame.draw.rect(surf, T.FIELD, (cx + 1, cy + 1, cw_draw - 2, rh_draw - 2))
                    avail = max(4, cw_draw - 10)
                    before = self.editing[:self.cursor]
                    sx = max(0, ui.width(before, f) - avail)
                    if self.editing:
                        img = ui.render(self.editing, T.TEXT, f)
                        surf.blit(img, (cx + 5, cy + text_y_off), (sx, 0, avail, img.get_height()))
                    cur_x = cx + 5 + ui.width(before, f) - sx
                    pygame.draw.line(surf, pal["sel_border"], (cur_x, cy + 4), (cur_x, cy + rh_draw - 4), 2)
                pygame.draw.rect(surf, pal["sel_border"], (cx, cy, cw_draw, rh_draw), 2)
                if self.editing is None and cw_draw > 8 and rh_draw > 8:
                    pygame.draw.rect(surf, pal["sel_border"], (cx + cw_draw - 4, cy + rh_draw - 4, 5, 5))

        if self._range_box:
            pygame.draw.rect(surf, pal["sel_border"], self._range_box, 1)

        # Subtle scrollbars
        vr_full = self._vis_rows()
        if self.max_rows > vr_full and grid_h > RH + 20:
            track_h = grid_h - RH - 8
            bh = max(20, track_h * vr_full // self.max_rows)
            by = grid_y + RH + 4 + (track_h - bh) * self.scroll_r // max(1, self.max_rows - vr_full)
            pygame.draw.rect(surf, T.MUTED, (w - 6, by, 4, bh), 0, 2)
        vc_full = self._vis_cols()
        if self.max_cols > vc_full and w > ROW_W + 20:
            track_w = w - ROW_W - 12
            bw = max(24, track_w * vc_full // self.max_cols)
            bx = ROW_W + 4 + (track_w - bw) * self.scroll_c // max(1, self.max_cols - vc_full)
            pygame.draw.rect(surf, T.MUTED, (bx, grid_bottom - 6, bw, 4), 0, 2)

        # Status bar (Liquid Glass)
        surf.blit(glass.panel(w, SB_H, radius=0, alpha=185, border=True), (0, h - SB_H))
        f_stat = ui.font(11)
        sy = h - SB_H + (SB_H - f_stat.get_height()) // 2
        stats = self._stats_text
        if self._is_range():
            c0, r0, c1, r1 = self._range()
            nums = []
            for (cc, rr) in self.cells:
                if c0 <= cc <= c1 and r0 <= rr <= r1:
                    v = self.value(cc, rr)
                    if _is_finite_num(v):
                        nums.append(v)
            if nums:
                tot = sum(nums)
                stats = "%s · Suma: %s · Promedio: %s · Recuento: %d" % (
                    self._range_name(), _text(tot), _text(tot / len(nums)), len(nums))
            else:
                stats = self._range_name()
        stats_w = ui.width(stats, f_stat) + 20
        hint = self.msg or "= para formulas: =A1*2  =sum(A1:A5)  ·  F2 editar  ·  Ctrl+S guardar"
        ui.text(surf, hint, 12, sy, T.MUTED, f_stat, max_w=max(40, w - stats_w - 20))
        ui.text(surf, stats, w - stats_w + 8, sy, T.MUTED, f_stat)

    # ---- editing & events ----
    def commit(self):
        if self.editing is None:
            return
        old = self.cells.get(self.sel, "")
        if self.editing != old:
            self._snap()
            if self.editing:
                self.cells[self.sel] = self.editing
            else:
                self.cells.pop(self.sel, None)
            self._changed()
        self.editing = None

    def _start_edit(self, text=None, mode="text", cursor=None):
        if text is None:
            text = self.cells.get(self.sel, "")
        self.editing = text
        self.edit_mode = mode
        self.cursor = len(text) if cursor is None else max(0, min(len(text), cursor))

    def _changed(self, msg=None):
        self.modified = True
        self._invalidate_cache()
        self._update_title()
        if msg is not None:
            self.msg = msg

    # ---- undo ----
    def _snap(self):
        self._undo.append((dict(self.cells), self.sel))
        if len(self._undo) > 40:
            del self._undo[0]
        self._redo = []

    def undo(self, redo=False):
        self.editing = None
        src, dst = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not src:
            self.msg = "Nada que rehacer" if redo else "Nada que deshacer"
            return
        dst.append((dict(self.cells), self.sel))
        self.cells, self.sel = src.pop()
        self.anchor = None
        self._grow()
        self._ensure_visible()
        self._changed("Rehecho" if redo else "Deshecho")
        _sfx("click")

    def _grow(self):
        if self.cells:
            self.max_cols = max(self.max_cols, max(c for c, _ in self.cells) + 1)
            self.max_rows = max(self.max_rows, max(r for _, r in self.cells) + 1)

    # ---- the selected range ----
    def _range(self):
        """(c0, r0, c1, r1) of the selection (one cell when there is no range)."""
        c, r = self.sel
        if self.anchor is None:
            return c, r, c, r
        ac, ar = self.anchor
        return min(c, ac), min(r, ar), max(c, ac), max(r, ar)

    def _is_range(self):
        return self.anchor is not None and self.anchor != self.sel

    def _range_name(self):
        c0, r0, c1, r1 = self._range()
        a = cell_name(c0, r0)
        return a if (c0, r0) == (c1, r1) else a + ":" + cell_name(c1, r1)

    def select_all(self):
        self.commit()
        mc = max([c for c, _ in self.cells] + [0])
        mr = max([r for _, r in self.cells] + [0])
        self.anchor = (0, 0)
        self.sel = (mc, mr)
        self._ensure_visible()

    def _move_sel(self, dx, dy):
        c, r = self.sel
        nc = max(0, min(self.max_cols - 1, c + dx))
        nr = max(0, min(self.max_rows - 1, r + dy))
        self.sel = (nc, nr)
        self._ensure_visible()

    def _copy_cell(self):
        c0, r0, c1, r1 = self._range()
        rows = []
        for r in range(r0, r1 + 1):
            rows.append("\t".join(self.cells.get((c, r), "") for c in range(c0, c1 + 1)))
        text = "\n".join(rows)
        clipboard.set(text)
        self._copied = (c0, r0, text, False)
        self.msg = "Copiado %s" % self._range_name()
        _sfx("click")

    def _cut_cell(self):
        self._copy_cell()
        self._copied = self._copied[:3] + (True,)
        self._clear_cell(msg="Cortado %s" % self._range_name())

    def _paste_cell(self):
        raw = clipboard.get()
        if self.editing is not None:
            text = raw.split("\n")[0].rstrip("\r")
            self.editing = self.editing[:self.cursor] + text + self.editing[self.cursor:]
            self.cursor += len(text)
            return
        rows = raw.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n").split("\n")
        grid = [row.split("\t") for row in rows]
        dc = dr = 0
        cut = False
        if self._copied and self._copied[2] == raw:
            dc, dr = self.sel[0] - self._copied[0], self.sel[1] - self._copied[1]
            cut = self._copied[3]
        self._snap()
        c0, r0 = self.sel
        for j, row in enumerate(grid):
            for i, text in enumerate(row):
                key = (c0 + i, r0 + j)
                if text:
                    self.cells[key] = text if cut else _shift(text, dc, dr)
                else:
                    self.cells.pop(key, None)
        if len(grid) > 1 or len(grid[0]) > 1:
            self.anchor = (c0, r0)
            self.sel = (c0 + max(len(row) for row in grid) - 1, r0 + len(grid) - 1)
        self._grow()
        self._changed("Pegado en %s" % self._range_name())
        _sfx("click")

    def _clear_cell(self, msg=None):
        c0, r0, c1, r1 = self._range()
        keys = [k for k in self.cells if c0 <= k[0] <= c1 and r0 <= k[1] <= r1]
        if keys:
            self._snap()
            for k in keys:
                del self.cells[k]
            self._changed(msg or ("Borrado %s" % self._range_name()))

    def fill(self, down=True):
        """Ctrl+D / Ctrl+R: copy the first row (column) of the range over the rest,
        moving relative references; with one cell, copy the one above (left)."""
        self.commit()
        c0, r0, c1, r1 = self._range()
        if down:
            src = r0 if r1 > r0 else r0 - 1
            if src < 0:
                return
            self._snap()
            for c in range(c0, c1 + 1):
                raw = self.cells.get((c, src), "")
                for r in range(src + 1, r1 + 1):
                    if raw:
                        self.cells[(c, r)] = _shift(raw, 0, r - src)
                    else:
                        self.cells.pop((c, r), None)
        else:
            src = c0 if c1 > c0 else c0 - 1
            if src < 0:
                return
            self._snap()
            for r in range(r0, r1 + 1):
                raw = self.cells.get((src, r), "")
                for c in range(src + 1, c1 + 1):
                    if raw:
                        self.cells[(c, r)] = _shift(raw, c - src, 0)
                    else:
                        self.cells.pop((c, r), None)
        self._changed("Rellenado %s" % self._range_name())

    def sort(self, reverse=False):
        """Sort the rows of the range (or of the whole table) by the selected column."""
        self.commit()
        col = self.sel[0]
        if self._is_range() and self._range()[3] > self._range()[1]:
            c0, r0, c1, r1 = self._range()
        else:
            if not self.cells:
                return
            c0, c1 = 0, max(c for c, _ in self.cells)
            r0, r1 = 0, max(r for _, r in self.cells)
            first = self.value(col, 0)
            below = [self.value(col, r) for r in range(1, r1 + 1)]
            if isinstance(first, str) and first and any(isinstance(v, (int, float)) for v in below):
                r0 = 1                                  # a header row stays on top
            elif isinstance(first, str) and first and r1 > 0 and all(
                    isinstance(self.value(c, 0), str) for c in range(c0, c1 + 1)) and any(
                    not isinstance(self.value(c, 1), str) or self.value(c, 1) == "" for c in range(c0, c1 + 1)):
                r0 = 1
        rows = []
        for r in range(r0, r1 + 1):
            v = self.value(col, r)
            if v == "":
                k = (2, 0, "")
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                k = (0, v, "")
            else:
                k = (1, 0, _text(v).lower())
            rows.append((k, [self.cells.get((c, r)) for c in range(c0, c1 + 1)]))
        empties = [row for row in rows if row[0][0] == 2]
        full = [row for row in rows if row[0][0] != 2]
        full.sort(key=lambda row: row[0], reverse=reverse)
        rows = full + empties
        self._snap()
        for j, (_, vals) in enumerate(rows):
            for i, raw in enumerate(vals):
                key = (c0 + i, r0 + j)
                if raw:
                    self.cells[key] = raw
                else:
                    self.cells.pop(key, None)
        self._changed("Ordenado por la columna %s" % cell_name(col, 0)[:-1])
        _sfx("click")

    def _rebuild(self, move, fix):
        """Move every cell with move(c, r) -> (c, r) or None (deleted) and every
        reference with fix(c, r) -> (c, r) or None (#REF!)."""
        self._snap()
        cells = {}
        for (c, r), raw in self.cells.items():
            to = move(c, r)
            if to is None:
                continue
            if raw.startswith("="):
                raw = _map_refs(raw, lambda c2, r2, ac, ar: fix(c2, r2))
            cells[to] = raw
        self.cells = cells
        self.anchor = None
        self._grow()

    def insert_row(self):
        self.commit()
        at = self._range()[1]
        mv = lambda c, r: (c, r + 1 if r >= at else r)
        self._rebuild(mv, mv)
        self.max_rows += 1
        self._changed("Fila %d insertada" % (at + 1))

    def delete_row(self):
        self.commit()
        _, r0, _, r1 = self._range()
        n = r1 - r0 + 1
        mv = lambda c, r: None if r0 <= r <= r1 else (c, r - n if r > r1 else r)
        self._rebuild(mv, mv)
        self._changed("Fila %d borrada" % (r0 + 1) if n == 1 else "Filas %d-%d borradas" % (r0 + 1, r1 + 1))

    def insert_col(self):
        self.commit()
        at = self._range()[0]
        mv = lambda c, r: (c + 1 if c >= at else c, r)
        self._rebuild(mv, mv)
        self.max_cols += 1
        self._changed("Columna %s insertada" % cell_name(at, 0)[:-1])

    def delete_col(self):
        self.commit()
        c0, _, c1, _ = self._range()
        n = c1 - c0 + 1
        mv = lambda c, r: None if c0 <= c <= c1 else (c - n if c > c1 else c, r)
        self._rebuild(mv, mv)
        self._changed("Columna %s borrada" % cell_name(c0, 0)[:-1])

    def ask_find(self):
        self.commit()
        ui.ask("Buscar", "Texto a buscar en las celdas:", self._find, self._do_find)

    def _do_find(self, q):
        self._find = q or ""
        self.find_next()

    def find_next(self):
        q = self._find.lower()
        if not q:
            self.ask_find()
            return
        keys = sorted(self.cells, key=lambda k: (k[1], k[0]))
        cur = (self.sel[1], self.sel[0])
        hits = [k for k in keys if q in self.cells[k].lower() or q in _text(self.value(k[0], k[1])).lower()]
        if not hits:
            self.msg = "No se encontro: %s" % self._find
            _sfx("error")
            return
        nxt = [k for k in hits if (k[1], k[0]) > cur]
        self.sel = (nxt or hits)[0]
        self.anchor = None
        self._ensure_visible()
        self.msg = "Encontrado en %s (%d en total) · F3 siguiente" % (cell_name(*self.sel), len(hits))

    def _menu_items(self):
        return [
            ("Deshacer (Ctrl+Z)", self.undo),
            ("Rehacer (Ctrl+Y)", lambda: self.undo(True)),
            None,
            ("Copiar (Ctrl+C)", self._copy_cell),
            ("Cortar (Ctrl+X)", self._cut_cell),
            ("Pegar (Ctrl+V)", self._paste_cell),
            ("Borrar (Supr)", self._clear_cell),
            ("Seleccionar todo (Ctrl+A)", self.select_all),
            None,
            ("Rellenar hacia abajo (Ctrl+D)", lambda: self.fill(True)),
            ("Rellenar a la derecha (Ctrl+R)", lambda: self.fill(False)),
            ("Ordenar de menor a mayor", lambda: self.sort(False)),
            ("Ordenar de mayor a menor", lambda: self.sort(True)),
            None,
            ("Insertar fila", self.insert_row),
            ("Borrar fila", self.delete_row),
            ("Insertar columna", self.insert_col),
            ("Borrar columna", self.delete_col),
            None,
            ("Buscar... (Ctrl+F)", self.ask_find),
        ]

    def edit_menu(self):
        from desktop import wm
        r = self.btn_edit.rect
        ox, oy = self.win.client_origin() if hasattr(self.win, "client_origin") else (0, 0)
        wm.wm.context_menu((ox + r.x, oy + r.bottom + 2), self._menu_items())

    def _cell_context_menu(self):
        try:
            from desktop import wm
            items = [("Editar (F2)", lambda: self._start_edit(mode="text"))] + self._menu_items()
            wm.wm.context_menu(wm.wm.mouse, items)
        except Exception:
            pass

    def _cell_at(self, pos):
        cc = self.scroll_c + (pos[0] - ROW_W) // CW
        rr = self.scroll_r + (pos[1] - HEAD - RH) // RH
        return max(0, min(self.max_cols - 1, cc)), max(0, min(self.max_rows - 1, rr))

    def event(self, ev, pos):
        if self._drag and ev.type == pygame.MOUSEMOTION and pos is not None:
            cell = self._cell_at(pos)
            if cell != self.sel:
                self.sel = cell
                self._ensure_visible()
                return True
            return False
        if self._drag and ev.type == pygame.MOUSEBUTTONUP:
            self._drag = False
            return True
        # Route toolbar button events first
        if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            any_down = any(getattr(w, "down", False) for w in self.form.widgets)
            if pos is None or pos[1] < TB_H or any_down:
                if self.form.event(ev, pos):
                    return True

        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            # Scroll wheel
            if ev.button in (4, 5):
                step = -1 if ev.button == 4 else 1
                if ui.shift(ev):
                    self.scroll_c += step * 2
                else:
                    self.scroll_r += step * 3
                self._clamp_scroll()
                return True

            # Click fx pill -> start formula
            if ui.inside(self.fx_rect, pos) and ev.button == 1:
                if self.editing is None:
                    cur = self.cells.get(self.sel, "")
                    self._start_edit(cur if cur.startswith("=") else ("=" + cur), mode="text")
                elif not self.editing.startswith("="):
                    self.editing = "=" + self.editing
                    self.cursor += 1
                return True

            # Click formula bar -> start text editing at clicked offset
            if ui.inside(self.fbar_rect, pos) and ev.button == 1:
                if self.editing is None:
                    self._start_edit(mode="text")
                f = ui.FONT()
                inner_w = max(8, self.fbar_rect.w - 16)
                before = self.editing[:self.cursor]
                shift_x = max(0, ui.width(before, f) - inner_w)
                x_rel = pos[0] - (self.fbar_rect.x + 8) + shift_x
                i = 0
                while i < len(self.editing) and ui.width(self.editing[:i + 1], f) < x_rel:
                    i += 1
                self.cursor = i
                return True

            # Click grid / headers
            grid_bottom = self.win.h - SB_H
            if HEAD <= pos[1] < grid_bottom:
                # Click column header: select the column
                if pos[1] < HEAD + RH and pos[0] > ROW_W:
                    self.commit()
                    cc = self.scroll_c + (pos[0] - ROW_W) // CW
                    cc = max(0, min(self.max_cols - 1, cc))
                    last = max([r for _, r in self.cells] + [0])
                    self.anchor = (cc, 0)
                    self.sel = (cc, last)
                    self._ensure_visible()
                    if ev.button == 3:
                        self._cell_context_menu()
                    return True
                # Click row header: select the row
                if pos[1] >= HEAD + RH and pos[0] <= ROW_W:
                    self.commit()
                    rr = self.scroll_r + (pos[1] - HEAD - RH) // RH
                    rr = max(0, min(self.max_rows - 1, rr))
                    last = max([c for c, _ in self.cells] + [0])
                    self.anchor = (0, rr)
                    self.sel = (last, rr)
                    self._ensure_visible()
                    if ev.button == 3:
                        self._cell_context_menu()
                    return True
                # Click cell
                if pos[1] >= HEAD + RH and pos[0] > ROW_W:
                    cc = self.scroll_c + (pos[0] - ROW_W) // CW
                    rr = self.scroll_r + (pos[1] - HEAD - RH) // RH
                    cc = max(0, min(self.max_cols - 1, cc))
                    rr = max(0, min(self.max_rows - 1, rr))
                    target = (cc, rr)
                    if ev.button == 3:
                        self.commit()
                        c0, r0, c1, r1 = self._range()
                        if not (c0 <= cc <= c1 and r0 <= rr <= r1):
                            self.sel = target
                            self.anchor = None
                        self._ensure_visible()
                        self._cell_context_menu()
                        return True
                    if ev.button == 1:
                        now = time.ticks_ms()
                        double = (
                            self.editing is None
                            and self._last_click[1] == target
                            and time.ticks_diff(now, self._last_click[0]) < 420
                        )
                        self._last_click = (now, target)
                        self.commit()
                        if ui.shift(ev):
                            if self.anchor is None:
                                self.anchor = self.sel
                        else:
                            self.anchor = target
                            self._drag = True
                        self.sel = target
                        self._ensure_visible()
                        if double:
                            self.anchor = None
                            self._drag = False
                            self._start_edit(mode="text")
                        return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            ctrl = ui.ctrl(ev)
            sh = ui.shift(ev)

            if ctrl:
                if k == pygame.K_s:
                    if sh:
                        self.ask_save()
                    else:
                        self.save()
                    return True
                if k == pygame.K_o:
                    self.ask_open()
                    return True
                if k == pygame.K_n:
                    self.new_sheet()
                    return True
                if k == pygame.K_z and self.editing is None:
                    self.undo(redo=sh)
                    return True
                if k == pygame.K_y and self.editing is None:
                    self.undo(redo=True)
                    return True
                if k == pygame.K_a and self.editing is None:
                    self.select_all()
                    return True
                if k == pygame.K_d:
                    self.fill(True)
                    return True
                if k == pygame.K_r:
                    self.fill(False)
                    return True
                if k == pygame.K_f:
                    self.ask_find()
                    return True
                if k == pygame.K_c:
                    if self.editing is not None:
                        clipboard.set(self.editing)
                        self.msg = "Copiado texto"
                    else:
                        self._copy_cell()
                    return True
                if k == pygame.K_x:
                    if self.editing is not None:
                        clipboard.set(self.editing)
                        self.editing, self.cursor = "", 0
                    else:
                        self._cut_cell()
                    return True
                if k == pygame.K_v:
                    self._paste_cell()
                    return True
                if k == pygame.K_HOME:
                    self.commit()
                    self.sel = (0, 0)
                    self.anchor = None
                    self._ensure_visible()
                    return True

            if k == pygame.K_F3:
                self.find_next()
                return True

            if k == pygame.K_RETURN:
                self.commit()
                self._move_sel(0, -1 if sh else 1)
                return True

            if k == pygame.K_TAB:
                self.commit()
                self._move_sel(-1 if sh else 1, 0)
                return True

            if k == pygame.K_ESCAPE:
                if self.editing is not None:
                    self.editing = None
                    return True
                if self.anchor is not None:
                    self.anchor = None
                    return True
                return False

            if k == pygame.K_F2:
                if self.editing is None:
                    self._start_edit(mode="text")
                else:
                    self.edit_mode = "text"
                return True

            if self.editing is not None:
                if k == pygame.K_LEFT:
                    if self.edit_mode == "text":
                        self.cursor = max(0, self.cursor - 1)
                    else:
                        self.commit()
                        self._move_sel(-1, 0)
                    return True
                if k == pygame.K_RIGHT:
                    if self.edit_mode == "text":
                        self.cursor = min(len(self.editing), self.cursor + 1)
                    else:
                        self.commit()
                        self._move_sel(1, 0)
                    return True
                if k in (pygame.K_UP, pygame.K_DOWN):
                    self.commit()
                    self._move_sel(0, -1 if k == pygame.K_UP else 1)
                    return True
                if k == pygame.K_HOME:
                    self.cursor = 0
                    return True
                if k == pygame.K_END:
                    self.cursor = len(self.editing)
                    return True
                if k == pygame.K_BACKSPACE:
                    if self.cursor > 0:
                        self.editing = self.editing[:self.cursor - 1] + self.editing[self.cursor:]
                        self.cursor -= 1
                    return True
                if k == pygame.K_DELETE:
                    if self.cursor < len(self.editing):
                        self.editing = self.editing[:self.cursor] + self.editing[self.cursor + 1:]
                    return True
                if ui.is_text_key(ev):
                    self.editing = self.editing[:self.cursor] + ev.unicode + self.editing[self.cursor:]
                    self.cursor += len(ev.unicode)
                    return True
                return False

            # Navigation & quick edit when not editing
            moves = {
                pygame.K_UP: (0, -1),
                pygame.K_DOWN: (0, 1),
                pygame.K_LEFT: (-1, 0),
                pygame.K_RIGHT: (1, 0),
                pygame.K_PAGEUP: (0, -max(1, self._vis_rows() - 1)),
                pygame.K_PAGEDOWN: (0, max(1, self._vis_rows() - 1)),
            }
            if k in moves:
                dx, dy = moves[k]
                if sh:
                    if self.anchor is None:
                        self.anchor = self.sel
                else:
                    self.anchor = None
                self._move_sel(dx, dy)
                return True
            if k == pygame.K_HOME:
                self.sel = (0, self.sel[1])
                self._ensure_visible()
                return True
            if k == pygame.K_END:
                used_c = [cc for cc, rr in self.cells if rr == self.sel[1]]
                self.sel = (max(used_c) if used_c else 0, self.sel[1])
                self._ensure_visible()
                return True
            if k == pygame.K_DELETE:
                self._clear_cell()
                return True
            if k == pygame.K_BACKSPACE:
                cur = self.cells.get(self.sel, "")
                self._start_edit(cur[:-1], mode="text")
                return True
            if ui.is_text_key(ev):
                self.anchor = None
                self._start_edit(ev.unicode, mode="quick")
                return True
            return False

        return self.form.event(ev, pos)

    def close(self):
        self.commit()
        if not self.modified or self._force_close:
            return True
        from desktop import wm

        def answer(discard):
            if discard:
                self._force_close = True
                wm.wm.close(self.win)
        name = self.path.rsplit("/", 1)[-1] if self.path else "La hoja"
        wm.wm.confirm("Cambios sin guardar", "%s tiene cambios sin guardar. Cerrar sin guardar?" % name, answer)
        return False
