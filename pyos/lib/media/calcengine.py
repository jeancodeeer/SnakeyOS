# The calculator's mathematics, without any screen: a small parser (no eval)
# with the usual precedence, a programmer mode on 64 bits, and unit conversion.
#
#   value = evaluate("2+3×4", degrees=True)        int when exact, else float
#   value = evaluate("FF AND 0F", base=16)         programmer mode
#   text = fmt(value)
import math

WORDS = ("asin", "acos", "atan", "sin", "cos", "tan", "raíz", "log", "ln", "pi",
         "AND", "XOR", "OR", "NOT", "mod", "<<", ">>", "e")
FUNCS = ("asin", "acos", "atan", "sin", "cos", "tan", "raíz", "log", "ln")
MASK = (1 << 64) - 1


class CalcError(Exception):
    pass


def tokens(s, base=None):
    out = []
    i, n = 0, len(s)
    digits = "0123456789ABCDEF"[:base] if base else "0123456789"
    while i < n:
        c = s[i]
        if c == " ":
            i += 1
            continue
        for w in WORDS:
            if s.startswith(w, i) and not (base and w == "e"):
                out.append(("w", w))
                i += len(w)
                break
        else:
            if c.upper() in digits or (c == "." and not base):
                j = i
                while j < n and (s[j].upper() in digits or (s[j] == "." and not base)):
                    j += 1
                t = s[i:j]
                # 1.5e-7, as a result that was shown with an exponent
                if not base and j + 1 < n and s[j] == "e" and s[j + 1] in "+-0123456789":
                    k = j + 2
                    while k < n and s[k] in digits:
                        k += 1
                    t, j = s[i:k], k
                try:
                    if base:
                        v = int(t, base)
                    elif "." in t or "e" in t:
                        v = float(t)
                    else:
                        v = int(t)
                except ValueError:
                    raise CalcError("Número no válido")
                out.append(("n", v))
                i = j
            elif c in "+-×÷^!%()":
                out.append(("o", c))
                i += 1
            else:
                raise CalcError("Símbolo no válido: " + c)
    return out


def _signed(v):
    v &= MASK
    return v - (1 << 64) if v >> 63 else v


class _Parser:
    def __init__(self, toks, degrees, prog):
        self.t, self.i, self.degrees, self.prog = toks, 0, degrees, prog

    def peek(self):
        return self.t[self.i][1] if self.i < len(self.t) and self.t[self.i][0] != "n" else None

    def number_next(self):
        return self.i < len(self.t) and self.t[self.i][0] == "n"

    def take(self):
        self.i += 1
        return self.t[self.i - 1][1]

    def parse(self):
        v = self.bit_or()
        if self.i < len(self.t):
            raise CalcError("Expresión incompleta")
        return v

    def bit_or(self):
        v = self.bit_xor()
        while self.peek() == "OR":
            self.take()
            v = _signed(v | self.bit_xor())
        return v

    def bit_xor(self):
        v = self.bit_and()
        while self.peek() == "XOR":
            self.take()
            v = _signed(v ^ self.bit_and())
        return v

    def bit_and(self):
        v = self.shift()
        while self.peek() == "AND":
            self.take()
            v = _signed(v & self.shift())
        return v

    def shift(self):
        v = self.sum()
        while self.peek() in ("<<", ">>"):
            op = self.take()
            n = self.sum()
            if not 0 <= n < 64:
                raise CalcError("Desplazamiento fuera de 0-63")
            v = _signed(v << n) if op == "<<" else v >> n
        return v

    def sum(self):
        v = self.product()
        while self.peek() in ("+", "-"):
            op = self.take()
            start = self.i
            r = self.product()
            # 200 + 10% means ten percent of the 200
            if self.i - start > 1 and self.t[self.i - 1] == ("o", "%") and not self.prog:
                r = v * r
            v = v + r if op == "+" else v - r
            if self.prog:
                v = _signed(v)
        return v

    def product(self):
        v = self.unary()
        while True:
            p = self.peek()
            if p in ("×", "÷", "mod"):
                self.take()
                r = self.unary()
                if p == "×":
                    v = v * r
                elif r == 0:
                    raise CalcError("No se puede dividir por cero")
                elif self.prog:
                    q = abs(v) // abs(r)          # towards zero, as C does
                    q = q if (v < 0) == (r < 0) else -q
                    v = q if p == "÷" else v - q * r
                elif p == "mod":
                    v = v % r
                elif isinstance(v, int) and isinstance(r, int) and v % r == 0:
                    v = v // r
                else:
                    v = v / r
                if self.prog:
                    v = _signed(v)
            elif self.number_next() or p == "(" or p in FUNCS or p in ("pi", "e"):
                v = v * self.unary()              # 2pi, 3(4+1)
            else:
                return v

    def unary(self):
        p = self.peek()
        if p == "-":
            self.take()
            v = -self.unary()
            return _signed(v) if self.prog else v
        if p == "+":
            self.take()
            return self.unary()
        if p == "NOT":
            self.take()
            return _signed(~self.unary())
        return self.power()

    def power(self):
        v = self.postfix()
        if self.peek() == "^":
            self.take()
            r = self.unary()                      # right to left: 2^3^2 = 2^9
            if isinstance(v, int) and isinstance(r, int) and r >= 0:
                if abs(v) > 1 and r * math.log(abs(v)) > 700:
                    raise CalcError("Número demasiado grande")
                v = v ** r
            elif v == 0 and r < 0:
                raise CalcError("No se puede dividir por cero")
            elif v < 0 and r != int(r):
                raise CalcError("Resultado no real")
            else:
                v = float(v) ** float(r)
            if self.prog:
                v = _signed(v)
        return v

    def postfix(self):
        v = self.atom()
        while self.peek() in ("!", "%"):
            if self.take() == "%":
                v = v / 100
            else:
                if v != int(v) or v < 0 or v > 170:
                    raise CalcError("Factorial solo de enteros de 0 a 170")
                r = 1
                for k in range(2, int(v) + 1):
                    r *= k
                v = r
        return v

    def atom(self):
        if self.number_next():
            v = self.take()
            return _signed(v) if self.prog else v
        p = self.peek()
        if p == "(":
            self.take()
            v = self.bit_or()
            if self.peek() == ")":
                self.take()
            elif self.i < len(self.t):
                raise CalcError("Falta un paréntesis")
            return v
        if p == "pi":
            self.take()
            return math.pi
        if p == "e":
            self.take()
            return math.e
        if p in FUNCS:
            self.take()
            return self.call(p, self.postfix())
        raise CalcError("Expresión incompleta")

    def call(self, f, x):
        rad = math.pi / 180 if self.degrees else 1.0
        if f == "raíz":
            if x < 0:
                raise CalcError("Raíz de un número negativo")
            r = math.sqrt(x)
            return int(r) if r == int(r) and r < 1e15 else r
        if f in ("ln", "log"):
            if x <= 0:
                raise CalcError("Logaritmo de un número no positivo")
            return math.log10(x) if f == "log" else math.log(x)
        if f in ("sin", "cos", "tan"):
            if f == "tan" and abs(math.cos(x * rad)) < 1e-12:
                raise CalcError("La tangente no existe ahí")
            v = getattr(math, f)(x * rad)
            return 0 if abs(v) < 1e-12 else v
        if f in ("asin", "acos") and not -1 <= x <= 1:
            raise CalcError("Fuera de -1 a 1")
        return getattr(math, f)(x) / rad


def evaluate(s, degrees=True, base=None):
    toks = tokens(s, base)
    if not toks:
        return 0
    if len(toks) > 200:
        raise CalcError("Expresión demasiado larga")
    try:
        v = _Parser(toks, degrees, base is not None).parse()
        if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
            raise CalcError("Número demasiado grande")
    except OverflowError:
        raise CalcError("Número demasiado grande")
    except (ValueError, TypeError):
        raise CalcError("Operación no válida")
    except RuntimeError:
        raise CalcError("Expresión demasiado larga")
    return v


def fmt(v):
    """12 significant digits: enough to be exact, too few to show the noise of 0.1+0.2."""
    if isinstance(v, int):
        s = str(v)
        if len(s.lstrip("-")) <= 16:
            return s
        v = float(v)
    if v == 0:
        return "0"
    s = "%.12g" % v
    if "e" in s:
        m, x = s.split("e")
        if "." in m:
            m = m.rstrip("0").rstrip(".")
        return "%se%d" % (m, int(x))
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def in_base(v, base):
    """A 64-bit value written in base 2, 8, 10 or 16 (two's complement)."""
    if base == 10:
        return str(v)
    v &= MASK
    out = ""
    while True:
        out = "0123456789ABCDEF"[v % base] + out
        v //= base
        if not v:
            return out


# name, factor to the first unit of its family
UNITS = (
    ("Longitud", (("metro", 1), ("kilómetro", 1000), ("centímetro", 0.01), ("milímetro", 0.001),
                  ("milla", 1609.344), ("yarda", 0.9144), ("pie", 0.3048), ("pulgada", 0.0254))),
    ("Masa", (("kilogramo", 1), ("gramo", 0.001), ("tonelada", 1000), ("libra", 0.45359237),
              ("onza", 0.028349523125))),
    ("Temperatura", (("Celsius", 0), ("Fahrenheit", 0), ("Kelvin", 0))),
    ("Volumen", (("litro", 1), ("mililitro", 0.001), ("metro cúbico", 1000), ("galón (EE. UU.)", 3.785411784),
                 ("pinta (EE. UU.)", 0.473176473), ("taza", 0.24))),
    ("Área", (("metro cuadrado", 1), ("km cuadrado", 1000000), ("hectárea", 10000), ("acre", 4046.8564224),
              ("pie cuadrado", 0.09290304))),
    ("Velocidad", (("km/h", 1), ("m/s", 3.6), ("mph", 1.609344), ("nudo", 1.852))),
    ("Datos", (("byte", 1), ("kB", 1000), ("MB", 1000000), ("GB", 1000000000),
               ("KiB", 1024), ("MiB", 1048576), ("GiB", 1073741824))),
    ("Tiempo", (("segundo", 1), ("minuto", 60), ("hora", 3600), ("día", 86400), ("semana", 604800),
                ("año (365 días)", 31536000))),
)


def convert(value, family, a, b):
    name, units = UNITS[family]
    if a == b:
        return value
    if name == "Temperatura":
        c = value if a == 0 else ((value - 32) * 5 / 9 if a == 1 else value - 273.15)
        return c if b == 0 else (c * 9 / 5 + 32 if b == 1 else c + 273.15)
    return value * units[a][1] / units[b][1]
