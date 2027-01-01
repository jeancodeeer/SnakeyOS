# The spreadsheet engine of the Hoja: cells, formulas and recalculation.
# Formulas are written as in Excel (=SUM(A1:A5)*2, =IF(B2>10;"sí";"no"),
# =Hoja2!A1), with function names in English or Spanish; they are parsed
# here, never handed to Python. Cells are computed in dependency order
# without recursion, and a circular reference shows #CIRC!.
import math
import time

ALIASES = {"SUMA": "SUM", "PROMEDIO": "AVERAGE", "MAXIMO": "MAX", "MINIMO": "MIN", "CONTAR": "COUNT",
           "CONTARA": "COUNTA", "SI": "IF", "Y": "AND", "O": "OR", "NO": "NOT", "REDONDEAR": "ROUND",
           "RAIZ": "SQRT", "POTENCIA": "POWER", "RESIDUO": "MOD", "ENTERO": "INT", "PRODUCTO": "PRODUCT",
           "MEDIANA": "MEDIAN", "SUMAR.SI": "SUMIF", "CONTAR.SI": "COUNTIF", "BUSCARV": "VLOOKUP",
           "BUSCARH": "HLOOKUP", "INDICE": "INDEX", "COINCIDIR": "MATCH", "CONCATENAR": "CONCATENATE",
           "IZQUIERDA": "LEFT", "DERECHA": "RIGHT", "EXTRAE": "MID", "LARGO": "LEN", "MAYUSC": "UPPER",
           "MINUSC": "LOWER", "ESPACIOS": "TRIM", "HOY": "TODAY", "AHORA": "NOW", "FECHA": "DATE",
           "AÑO": "YEAR", "MES": "MONTH", "DIA": "DAY", "SI.ERROR": "IFERROR", "ALEATORIO": "RAND",
           "PROMEDIO.SI": "AVERAGEIF", "SUMAPRODUCTO": "SUMPRODUCT", "DESVEST": "STDEV",
           "VALOR": "VALUE", "SUSTITUIR": "SUBSTITUTE", "HALLAR": "SEARCH", "ENCONTRAR": "FIND"}


class Error(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Err(str):
    """An error value in a cell ("#DIV/0!")."""


def col_name(c):
    name = ""
    c += 1
    while c:
        c, rest = divmod(c - 1, 26)
        name = chr(65 + rest) + name
    return name


def cell_name(c, r):
    return "%s%d" % (col_name(c), r + 1)


def parse_ref(word):
    """'$B$12' -> (column, row, column fixed, row fixed), or None."""
    i, n = 0, len(word)
    cfix = word[:1] == "$"
    i += cfix
    c = 0
    start = i
    while i < n and "A" <= word[i].upper() <= "Z":
        c = c * 26 + ord(word[i].upper()) - 64
        i += 1
    if i == start or i - start > 3:
        return None
    rfix = word[i:i + 1] == "$"
    i += rfix
    if i >= n or not word[i:].isdigit():
        return None
    r = int(word[i:])
    if not r or r > 1048576:
        return None
    return c - 1, r - 1, cfix, rfix


def ref_text(c, r, cfix=False, rfix=False):
    return ("$" if cfix else "") + col_name(c) + ("$" if rfix else "") + str(r + 1)


def _digit(ch):
    return "0" <= ch <= "9"


def _wordch(ch):
    return ch.isalpha() or _digit(ch) or ch in "_.$" or ord(ch) > 191


def tokens(text):
    """[(kind, text)]: num str word ref op space. Joining the texts gives the formula back."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        j = i + 1
        if ch == " ":
            kind = "space"
        elif ch == '"' or ch == "'":
            while j < n and text[j] != ch:
                j += 1
            j += 1
            kind = "str" if ch == '"' else "word"
        elif _digit(ch) or (ch == "." and j < n and _digit(text[j])):
            while j < n and (_digit(text[j]) or text[j] == "."):
                j += 1
            if j < n and text[j] in "eE" and j + 1 < n and (_digit(text[j + 1]) or text[j + 1] in "+-"):
                j += 2
                while j < n and _digit(text[j]):
                    j += 1
            kind = "num"
        elif _wordch(ch):
            while j < n and _wordch(text[j]):
                j += 1
            kind = "ref" if parse_ref(text[i:j]) and text[j:j + 1] not in ("(", "!") else "word"
        else:
            if text[i:i + 2] in ("<=", ">=", "<>", "**"):
                j = i + 2
            kind = "op"
        out.append((kind, text[i:j]))
        i = j
    return out


def rewrite(formula, fn):
    """The formula with every reference replaced: fn(c, r, cfix, rfix, sheet) -> (c, r) or None (#REF!)."""
    out, sheet = [], None
    toks = tokens(formula)
    for k, (kind, s) in enumerate(toks):
        if kind == "ref":
            c, r, cf, rf = parse_ref(s)
            if k >= 2 and toks[k - 1][1] == "!":
                sheet = toks[k - 2][1].strip("'")
            elif not (k >= 2 and toks[k - 1][1] == ":"):
                sheet = None
            new = fn(c, r, cf, rf, sheet)
            s = "#REF!" if new is None or new[0] < 0 or new[1] < 0 else ref_text(new[0], new[1], cf, rf)
        out.append(s)
    return "".join(out)


def moved(formula, dc, dr):
    """As when copying a formula: references without $ move with it."""
    return rewrite(formula, lambda c, r, cf, rf, s: (c if cf else c + dc, r if rf else r + dr))


# ---- parsing: a formula becomes nested tuples ----

_LEVELS = (("=", "<>", "<", ">", "<=", ">="), ("&",), ("+", "-"), ("*", "/"), ("^", "**"))


def parse(formula):
    toks = [t for t in tokens(formula) if t[0] != "space"]
    pos = [0]

    def peek():
        return toks[pos[0]][1] if pos[0] < len(toks) else None

    def take(expected=None):
        if pos[0] >= len(toks):
            raise Error("#ERR")
        t = toks[pos[0]]
        if expected and t[1] != expected:
            raise Error("#ERR")
        pos[0] += 1
        return t

    def binary(level):
        if level == len(_LEVELS):
            return unary()
        left = binary(level + 1)
        while peek() in _LEVELS[level]:
            op = take()[1]
            left = ("op", op, left, binary(level + 1))
        return left

    def unary():
        if peek() in ("-", "+"):
            op = take()[1]
            return ("neg", unary()) if op == "-" else unary()
        node = primary()
        while peek() == "%":
            take()
            node = ("op", "/", node, ("num", 100))
        return node

    def primary():
        kind, s = take()
        if kind == "num":
            return ("num", float(s) if "." in s or "e" in s or "E" in s else int(s))
        if kind == "str":
            return ("str", s[1:-1])
        if s == "(":
            node = binary(0)
            take(")")
            return node
        if kind == "ref":
            return reference(None, s)
        if kind == "word":
            if peek() == "!":
                take()
                k, ref = take()
                if k != "ref":
                    raise Error("#REF!")
                return reference(s.strip("'"), ref)
            if peek() == "(":
                take()
                args = []
                while peek() != ")":
                    args.append(None if peek() in (",", ";") else binary(0))
                    if peek() in (",", ";"):
                        take()
                    else:
                        break
                take(")")
                name = s.upper()
                return ("call", ALIASES.get(name, name), args)
            if s.upper() in ("TRUE", "VERDADERO", "FALSE", "FALSO"):
                return ("num", s.upper() in ("TRUE", "VERDADERO"))
            raise Error("#NAME?")
        raise Error("#ERR")

    def reference(sheet, s):
        c, r = parse_ref(s)[:2]
        if peek() == ":":
            take()
            k, other = take()
            if k != "ref":
                raise Error("#REF!")
            c2, r2 = parse_ref(other)[:2]
            return ("range", sheet, min(c, c2), min(r, r2), max(c, c2), max(r, r2))
        return ("ref", sheet, c, r)

    node = binary(0)
    if pos[0] != len(toks):
        raise Error("#ERR")
    return node


# ---- values ----

def literal(raw):
    """What a typed text means: a number, or itself."""
    s = raw.strip()
    if s and (_digit(s[-1]) or s[-1] in ".%") and (_digit(s[0]) or s[0] in "+-."):
        try:
            if s[-1] == "%":
                return float(s[:-1]) / 100
            if "_" not in s:
                return float(s) if "." in s or "e" in s or "E" in s else int(s)
        except ValueError:
            pass
    return raw


def number(v):
    if isinstance(v, Err):
        raise Error(v)
    if isinstance(v, (int, float)):
        return v
    if v == "" or v is None:
        return 0
    n = literal(v)
    if isinstance(n, str):
        raise Error("#VALUE!")
    return n


def text(v):
    if isinstance(v, Err):
        raise Error(v)
    if isinstance(v, bool):
        return "VERDADERO" if v else "FALSO"
    if isinstance(v, float):
        return "%.10g" % v
    return "" if v is None else str(v)


def serial(y, m, d):
    """Excel's day number."""
    a = (14 - m) // 12
    yy, mm = y + 4800 - a, m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045 - 2415019


def from_serial(n):
    a = int(n) + 2415019 + 32044
    b = (4 * a + 3) // 146097
    c = a - 146097 * b // 4
    d = (4 * c + 3) // 1461
    e = c - 1461 * d // 4
    m = (5 * e + 2) // 153
    return 100 * b + d - 4800 + m // 10, m + 3 - 12 * (m // 10), e - (153 * m + 2) // 5 + 1


def _matches(value, crit):
    """COUNTIF's criterion: 5, "pan", ">=10", "<>0"."""
    op, want = "=", crit
    if isinstance(crit, str):
        for o in ("<=", ">=", "<>", "<", ">", "="):
            if crit.startswith(o):
                op, want = o, crit[len(o):]
                break
        want = literal(want)
    if isinstance(want, (int, float)):
        v = literal(value) if isinstance(value, str) else value
        if not isinstance(v, (int, float)):
            return op == "<>"
    else:
        v, want = text(value).lower(), want.lower()
    return _compare(op, v, want)


def _compare(op, a, b):
    if isinstance(a, str) and isinstance(b, str):
        a, b = a.lower(), b.lower()
    elif isinstance(a, str) or isinstance(b, str):
        if a == "":
            a = 0
        elif b == "":
            b = 0
        else:
            a, b = isinstance(a, str), isinstance(b, str)        # text sorts after numbers
    if op == "=":
        return a == b
    if op == "<>":
        return a != b
    if op == "<":
        return a < b
    if op == ">":
        return a > b
    return a <= b if op == "<=" else a >= b


class Grid:
    """The values of a range, row by row. (Not a list subclass: MicroPython's
    built-in types cannot be subclassed reliably.)"""

    def __init__(self, values, width):
        self.values, self.width = values, width

    def __len__(self):
        return len(self.values)

    def __getitem__(self, i):
        return self.values[i]

    def __iter__(self):
        return iter(self.values)


def _flat(args):
    for a in args:
        if isinstance(a, Grid):
            for v in a.values:
                if isinstance(v, Err):
                    raise Error(v)
                yield v, True
        else:
            yield a, False


def _numbers(args):
    out = []
    for v, ranged in _flat(args):
        if not ranged:
            out.append(number(v))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(v)
    return out


def _round(x, d, how):
    k = 10 ** int(d)
    y = abs(x) * k
    y = math.floor(y + 0.5 + 1e-9) if how == 0 else math.ceil(y - 1e-9) if how > 0 else math.floor(y + 1e-9)
    r = y / k if d > 0 else y * (10 ** int(-d))
    r = -r if x < 0 else r
    return int(r) if d <= 0 else r


def _average(a):
    n = _numbers(a)
    if not n:
        raise Error("#DIV/0!")
    return sum(n) / len(n)


def _median(a):
    n = sorted(_numbers(a))
    if not n:
        raise Error("#VALUE!")
    k = len(n) // 2
    return n[k] if len(n) % 2 else (n[k - 1] + n[k]) / 2


def _stdev(a):
    n = _numbers(a)
    if len(n) < 2:
        raise Error("#DIV/0!")
    m = sum(n) / len(n)
    return math.sqrt(sum([(x - m) ** 2 for x in n]) / (len(n) - 1))


def _sumif(cells, crit, values=None):
    values = cells if values is None else values
    return sum([values[i] for i, v in enumerate(cells)
                if i < len(values) and _matches(v, crit) and isinstance(values[i], (int, float))])


def _averageif(cells, crit, values=None):
    values = cells if values is None else values
    got = [values[i] for i, v in enumerate(cells)
           if i < len(values) and _matches(v, crit) and isinstance(values[i], (int, float))]
    if not got:
        raise Error("#DIV/0!")
    return sum(got) / len(got)


def _lookup(value, table, index, approx, vertical):
    w = table.width
    h = len(table) // w
    index = int(number(index)) - 1
    if not 0 <= index < (w if vertical else h):
        raise Error("#REF!")
    keys = [table[k * w] for k in range(h)] if vertical else table[:w]
    found = None
    for k, key in enumerate(keys):
        if _compare("=", key, value):
            found = k
            break
        if approx and key != "" and _compare("<=", key, value):
            found = k
    if found is None:
        raise Error("#N/A")
    return table[found * w + index] if vertical else table[index * w + found]


def _match(value, cells, kind=1):
    best = None
    for k, v in enumerate(cells):
        if _compare("=", v, value):
            return k + 1
        if kind and v != "" and _compare("<=" if kind > 0 else ">=", v, value):
            best = k + 1
    if best is None:
        raise Error("#N/A")
    return best


def _index(table, row, col=None):
    w = table.width
    if col is None:
        if len(table) // w == 1:
            row, col = 1, row
        else:
            col = 1
    r, c = int(number(row)) - 1, int(number(col)) - 1
    if not (0 <= c < w and 0 <= r < len(table) // w):
        raise Error("#REF!")
    return table[r * w + c]


def _today():
    t = time.localtime()
    return serial(t[0], t[1], t[2])


def _now():
    t = time.localtime()
    return serial(t[0], t[1], t[2]) + (t[3] * 3600 + t[4] * 60 + t[5]) / 86400


def _rand():
    import random
    return random.getrandbits(30) / (1 << 30)


def _find(what, where, start=1, fold=False):
    what, where = text(what), text(where)
    if fold:
        what, where = what.lower(), where.lower()
    k = where.find(what, int(number(start)) - 1)
    if k < 0:
        raise Error("#VALUE!")
    return k + 1


FUNCS = {
    "SUM": lambda *a: sum(_numbers(a)),
    "AVERAGE": lambda *a: _average(a),
    "MIN": lambda *a: min(_numbers(a) or [0]),
    "MAX": lambda *a: max(_numbers(a) or [0]),
    "COUNT": lambda *a: len([v for v, _ in _flat(a) if isinstance(v, (int, float))]),
    "COUNTA": lambda *a: len([v for v, _ in _flat(a) if v != ""]),
    "COUNTBLANK": lambda *a: len([v for v, _ in _flat(a) if v == ""]),
    "PRODUCT": lambda *a: math.prod(_numbers(a)) if hasattr(math, "prod") else _product(_numbers(a)),
    "MEDIAN": lambda *a: _median(a),
    "STDEV": lambda *a: _stdev(a),
    "SUMPRODUCT": lambda *a: sum([_product([number(v) for v in row]) for row in zip(*[g.values for g in a])]),
    "AND": lambda *a: all([number(v) for v, _ in _flat(a)]),
    "OR": lambda *a: any([number(v) for v, _ in _flat(a)]),
    "NOT": lambda v: not number(v),
    "ROUND": lambda x, d=0: _round(number(x), number(d), 0),
    "ROUNDUP": lambda x, d=0: _round(number(x), number(d), 1),
    "ROUNDDOWN": lambda x, d=0: _round(number(x), number(d), -1),
    "INT": lambda x: int(math.floor(number(x))),
    "ABS": lambda x: abs(number(x)),
    "SQRT": lambda x: math.sqrt(number(x)),
    "POWER": lambda x, y: number(x) ** number(y),
    "MOD": lambda x, y: number(x) % number(y),
    "PI": lambda: math.pi,
    "RAND": _rand,
    "RANDBETWEEN": lambda a, b: int(number(a) + math.floor(_rand() * (number(b) - number(a) + 1))),
    "SUMIF": _sumif,
    "COUNTIF": lambda cells, crit: len([v for v in cells if _matches(v, crit)]),
    "AVERAGEIF": _averageif,
    "VLOOKUP": lambda v, t, i, approx=True: _lookup(v, t, i, approx, True),
    "HLOOKUP": lambda v, t, i, approx=True: _lookup(v, t, i, approx, False),
    "MATCH": _match,
    "INDEX": _index,
    "CONCAT": lambda *a: "".join([text(v) for v, _ in _flat(a)]),
    "CONCATENATE": lambda *a: "".join([text(v) for v, _ in _flat(a)]),
    "LEFT": lambda s, n=1: text(s)[:int(number(n))],
    "RIGHT": lambda s, n=1: text(s)[-int(number(n)):] if number(n) else "",
    "MID": lambda s, a, n: text(s)[int(number(a)) - 1:int(number(a)) - 1 + int(number(n))],
    "LEN": lambda s: len(text(s)),
    "UPPER": lambda s: text(s).upper(),
    "LOWER": lambda s: text(s).lower(),
    "TRIM": lambda s: " ".join(text(s).split()),
    "SUBSTITUTE": lambda s, a, b: text(s).replace(text(a), text(b)),
    "FIND": _find,
    "SEARCH": lambda a, b, s=1: _find(a, b, s, True),
    "VALUE": number,
    "TODAY": _today,
    "NOW": _now,
    "DATE": lambda y, m, d: serial(int(number(y)) + (int(number(m)) - 1) // 12, (int(number(m)) - 1) % 12 + 1, 1)
    + int(number(d)) - 1,
    "YEAR": lambda n: from_serial(number(n))[0],
    "MONTH": lambda n: from_serial(number(n))[1],
    "DAY": lambda n: from_serial(number(n))[2],
}


def _product(values):
    p = 1
    for v in values:
        p *= v
    return p


class Sheet:
    def __init__(self, name="Hoja1"):
        self.name = name
        self.cells = {}                  # (column, row) -> the text typed
        self.fmt = {}                    # (column, row) -> {"b","i","al","num","fg","bg"}
        self.widths = {}                 # column -> pixels
        self.freeze = 0                  # rows that stay at the top
        self.hidden = set()              # rows a filter hides

    def copy(self):
        s = Sheet(self.name)
        s.cells, s.widths, s.hidden = dict(self.cells), dict(self.widths), set(self.hidden)
        s.fmt = dict(self.fmt)           # a format dict is replaced, never changed
        s.freeze = self.freeze
        return s

    def used(self):
        """(columns, rows) up to the last cell with something."""
        c = r = 0
        for x, y in self.cells:
            c, r = max(c, x + 1), max(r, y + 1)
        return c, r


class Book:
    def __init__(self, sheets=None):
        self.sheets = sheets or [Sheet()]
        self.values = {}                 # (sheet index, c, r) -> value
        self.trees = {}                  # formula text -> parsed

    def dirty(self):
        self.values = {}

    def index(self, name):
        for k, s in enumerate(self.sheets):
            if s.name.lower() == name.lower():
                return k
        raise Error("#REF!")

    def tree(self, raw):
        t = self.trees.get(raw)
        if t is None:
            try:
                t = ("num", 0) if not raw[1:].strip() else parse(raw[1:])
            except Error as e:
                t = ("err", e.code)
            except Exception:
                t = ("err", "#ERR")
            if len(self.trees) > 4000:
                self.trees.clear()
            self.trees[raw] = t
        return t

    def _needs(self, key):
        """Formula cells that must be computed before this one."""
        s = key[0]
        out, stack = [], [self.tree(self.sheets[s].cells[(key[1], key[2])])]
        while stack:
            node = stack.pop()
            if node is None:
                continue
            kind = node[0]
            if kind in ("ref", "range"):
                try:
                    k = s if node[1] is None else self.index(node[1])
                except Error:
                    continue
                cells = self.sheets[k].cells
                if kind == "ref":
                    spots = ((node[2], node[3]),)
                else:
                    c0, r0, c1, r1 = node[2:]
                    if (c1 - c0 + 1) * (r1 - r0 + 1) > len(cells):
                        spots = [p for p in cells if c0 <= p[0] <= c1 and r0 <= p[1] <= r1]
                    else:
                        spots = [(c, r) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
                for p in spots:
                    raw = cells.get(p)
                    if raw and raw[0] == "=" and (k, p[0], p[1]) not in self.values:
                        out.append((k, p[0], p[1]))
            elif kind == "op":
                stack += [node[2], node[3]]
            elif kind == "neg":
                stack.append(node[1])
            elif kind == "call":
                stack += node[2]
        return out

    def value(self, c, r, sheet=0):
        key = (sheet, c, r)
        v = self.values.get(key)
        if v is not None:
            return v
        raw = self.sheets[sheet].cells.get((c, r))
        if not raw:
            return ""
        if raw[0] != "=":
            v = self.values[key] = literal(raw)
            return v
        stack, open_ = [key], set()
        while stack:                              # depth first, without recursion
            top = stack[-1]
            if top in self.values:
                stack.pop()
                continue
            if top not in open_:
                open_.add(top)
                needs = self._needs(top)
                circular = [n for n in needs if n in open_]
                if circular:
                    for n in circular + [top]:
                        self.values[n] = Err("#CIRC!")
                    continue
                if needs:
                    stack += needs
                    continue
            self.values[top] = self._compute(top)
            stack.pop()
        return self.values[key]

    def _compute(self, key):
        s = key[0]
        try:
            v = self._eval(self.tree(self.sheets[s].cells[(key[1], key[2])]), s)
            if isinstance(v, Grid):
                v = v[0] if len(v) == 1 else Err("#VALUE!")
            if isinstance(v, float):
                if v != v or v in (float("inf"), float("-inf")):
                    return Err("#NUM!")
                if abs(v) < 1e15 and v == int(v):
                    v = int(v)
            return 0 if v == "" and self.sheets[s].cells[(key[1], key[2])][1:2] != '"' else v
        except Error as e:
            return Err(e.code)
        except ZeroDivisionError:
            return Err("#DIV/0!")
        except Exception:
            return Err("#VALUE!")

    def _eval(self, node, s):
        kind = node[0]
        if kind in ("num", "str"):
            return node[1]
        if kind == "err":
            raise Error(node[1])
        if kind == "ref":
            v = self.value(node[2], node[3], s if node[1] is None else self.index(node[1]))
            if isinstance(v, Err):
                raise Error(v)
            return v
        if kind == "range":
            k = s if node[1] is None else self.index(node[1])
            c0, r0, c1, r1 = node[2:]
            cols, rows = self.sheets[k].used()
            c1, r1 = min(c1, max(c0, cols - 1)), min(r1, max(r0, rows - 1))
            if (c1 - c0 + 1) * (r1 - r0 + 1) > 60000:
                raise Error("#REF!")
            return Grid([self.value(c, r, k) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)], c1 - c0 + 1)
        if kind == "neg":
            return -number(self._eval(node[1], s))
        if kind == "call":
            name, args = node[1], node[2]
            if name == "IF":
                pick = 1 if number(self._eval(args[0], s)) else 2
                if pick >= len(args):
                    return pick == 1
                return 0 if args[pick] is None else self._eval(args[pick], s)
            if name == "IFERROR":
                try:
                    v = self._eval(args[0], s)
                    if not isinstance(v, Err):
                        return v
                except (Error, ZeroDivisionError, ValueError, TypeError):
                    pass
                return self._eval(args[1], s)
            f = FUNCS.get(name)
            if f is None:
                raise Error("#NAME?")
            return f(*[0 if a is None else self._eval(a, s) for a in args])
        op = node[1]
        a, b = self._eval(node[2], s), self._eval(node[3], s)
        if op == "&":
            return text(a) + text(b)
        if op in _LEVELS[0]:
            return _compare(op, a, b)
        a, b = number(a), number(b)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        if abs(b) > 1000:
            raise Error("#NUM!")
        return a ** b


# ---- how a value is shown ----

def _group(s):
    """'1234567.50' -> '1.234.567,50' (as written in Spanish)."""
    sign = ""
    if s[:1] == "-":
        sign, s = "-", s[1:]
    whole, _, frac = s.partition(".")
    parts = []
    while len(whole) > 3:
        parts.append(whole[-3:])
        whole = whole[:-3]
    parts.append(whole)
    return sign + ".".join(reversed(parts)) + ("," + frac if frac else "")


def show(v, fmt=None):
    num = fmt.get("num") if fmt else None
    if isinstance(v, Err) or isinstance(v, bool) or not isinstance(v, (int, float)):
        return text(v) if not isinstance(v, Err) else str(v)
    if num == "int":
        return "%d" % _round(v, 0, 0)
    if num == "dec":
        return "%.2f" % v
    if num == "thousands":
        return _group("%.2f" % v)
    if num == "money":
        return _group("%.2f" % v) + " €"
    if num == "percent":
        return ("%.2f" % (v * 100)).rstrip("0").rstrip(".") + " %"
    if num == "date":
        y, m, d = from_serial(v)
        return "%02d/%02d/%04d" % (d, m, y)
    return "%.10g" % v if isinstance(v, float) else str(v)
