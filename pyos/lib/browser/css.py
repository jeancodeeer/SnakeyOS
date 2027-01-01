# CSS: parse style sheets, match selectors against the HTML tree, and work
# out each element's computed style (cascade, specificity, inheritance).
# A useful subset: the properties layout.py understands.

COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
    "yellow": (255, 255, 0), "gray": (128, 128, 128), "grey": (128, 128, 128), "silver": (192, 192, 192),
    "maroon": (128, 0, 0), "purple": (128, 0, 128), "fuchsia": (255, 0, 255), "lime": (0, 255, 0),
    "olive": (128, 128, 0), "navy": (0, 0, 128), "teal": (0, 128, 128), "aqua": (0, 255, 255),
    "orange": (255, 165, 0), "pink": (255, 192, 203), "brown": (165, 42, 42), "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169), "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211),
    "darkblue": (0, 0, 139), "darkred": (139, 0, 0), "darkgreen": (0, 100, 0), "lightblue": (173, 216, 230),
    "lightgreen": (144, 238, 144), "gold": (255, 215, 0), "indigo": (75, 0, 130), "violet": (238, 130, 238),
    "beige": (245, 245, 220), "ivory": (255, 255, 240), "khaki": (240, 230, 140), "coral": (255, 127, 80),
    "salmon": (250, 128, 114), "tomato": (255, 99, 71), "crimson": (220, 20, 60), "steelblue": (70, 130, 180),
    "royalblue": (65, 105, 225), "dodgerblue": (30, 144, 255), "skyblue": (135, 206, 235),
    "slategray": (112, 128, 144), "dimgray": (105, 105, 105), "whitesmoke": (245, 245, 245),
    "gainsboro": (220, 220, 220), "aliceblue": (240, 248, 255), "lavender": (230, 230, 250),
    "darkslategray": (47, 79, 79), "midnightblue": (25, 25, 112), "seagreen": (46, 139, 87),
    "forestgreen": (34, 139, 34), "firebrick": (178, 34, 34), "chocolate": (210, 105, 30), "tan": (210, 180, 140),
    "wheat": (245, 222, 179), "linen": (250, 240, 230), "snow": (255, 250, 250), "honeydew": (240, 255, 240),
    "mintcream": (245, 255, 250), "azure": (240, 255, 255), "ghostwhite": (248, 248, 255),
    "lightyellow": (255, 255, 224), "lightcyan": (224, 255, 255), "cyan": (0, 255, 255),
    "magenta": (255, 0, 255), "orangered": (255, 69, 0), "darkorange": (255, 140, 0),
}

INHERITED = ("color", "font-size", "font-weight", "font-style", "font-family", "text-align", "white-space",
             "list-style-type", "list-style-position", "visibility", "line-height", "text-transform", "cursor",
             "letter-spacing", "border-collapse", "border-spacing", "word-break", "overflow-wrap", "--deco")

UA = """
html, body, div, p, h1, h2, h3, h4, h5, h6, ul, ol, li, dl, dt, dd, pre, blockquote, form, table, header, footer,
nav, section, article, aside, main, figure, figcaption, address, hr, fieldset, details, summary, center,
legend, hgroup, menu, dir, noscript, search, optgroup { display: block }
head, script, style, title, meta, link, base, template, noembed, iframe, object, embed, canvas, video,
audio, map, area, param, source, track, datalist, dialog, rp, [hidden], input[type=hidden] { display: none }
dialog[open] { display: block; border: 1px solid; padding: 1em; background: white }
li { display: list-item }
table { display: table; border-spacing: 2px; text-indent: 0 }
tr { display: table-row } td, th { display: table-cell; padding: 1px; vertical-align: middle }
th { font-weight: bold; text-align: center }
thead, tbody, tfoot { display: table-row-group }
caption { display: block; text-align: center }
body { margin: 8px; color: black }
p, dl, blockquote, figure, pre, ul, ol, menu, dir { margin-top: 1em; margin-bottom: 1em }
h1 { font-size: 2em; font-weight: bold; margin-top: 0.67em; margin-bottom: 0.67em }
h2 { font-size: 1.5em; font-weight: bold; margin-top: 0.83em; margin-bottom: 0.83em }
h3 { font-size: 1.17em; font-weight: bold; margin-top: 1em; margin-bottom: 1em }
h4 { font-weight: bold; margin-top: 1.33em; margin-bottom: 1.33em }
h5 { font-size: 0.83em; font-weight: bold; margin-top: 1.67em; margin-bottom: 1.67em }
h6 { font-size: 0.67em; font-weight: bold; margin-top: 2.33em; margin-bottom: 2.33em }
ul, ol, menu, dir { padding-left: 40px } dd { margin-left: 40px }
blockquote, figure { margin-left: 40px; margin-right: 40px }
ul { list-style-type: disc } ol { list-style-type: decimal } ul ul, ol ul { list-style-type: circle }
ul ul, ul ol, ol ul, ol ol { margin-top: 0; margin-bottom: 0 } ul ul ul, ol ul ul { list-style-type: square }
b, strong { font-weight: bold } i, em, cite, var, dfn, address { font-style: italic }
u, ins { text-decoration: underline } s, strike, del { text-decoration: line-through }
a[href] { color: #0645ad; text-decoration: underline }
pre, code, kbd, samp, tt { font-family: monospace; font-size: 13px } pre code, pre samp { font-size: 1em }
pre { white-space: pre }
hr { border-top: 1px solid #a0a0a0; margin-top: 0.5em; margin-bottom: 0.5em }
center { text-align: center } nobr { white-space: nowrap }
small { font-size: 0.83em } big { font-size: 1.17em }
sub, sup { font-size: 0.83em } sub { vertical-align: sub } sup { vertical-align: super }
mark { background-color: yellow; color: black }
fieldset { border: 1px solid #b0b0b8; padding: 6px 12px 10px; margin: 0 2px }
button, input, select, textarea { display: inline-block; font-family: sans-serif; font-size: 13px; color: #18181c;
  font-weight: normal; font-style: normal; text-align: left; line-height: normal; letter-spacing: 0;
  text-transform: none; box-sizing: border-box; background-color: white; border: 1px solid #8b8b98;
  border-radius: 3px; padding: 4px 6px }
textarea { white-space: pre-wrap; vertical-align: text-bottom; font-family: monospace }
select { padding-right: 22px }
button, input[type=submit], input[type=button], input[type=reset] { background-color: #ececf0; text-align: center;
  padding: 4px 12px; white-space: nowrap }
input[type=checkbox], input[type=radio] { width: 13px; height: 13px; padding: 0; margin: 3px 4px }
input[type=image] { padding: 0; border: 0; background: none }
img, svg { display: inline-block } picture, source { display: inline }
details:not([open]) > :not(summary) { display: none }
summary { display: list-item; list-style-type: disclosure-closed; list-style-position: inside }
br { display: inline } ruby rt { font-size: 0.6em }
"""


def split_top(text, sep):
    """Split at `sep` where it is not inside (), [] or quotes."""
    if "(" not in text and "[" not in text and '"' not in text and "'" not in text:
        return text.split(sep)                       # the usual case, done by the C split
    out, cur, depth, quote = [], "", 0, None
    for ch in text:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            out.append(cur)
            cur = ""
            continue
        cur += ch
    out.append(cur)
    return out


def tokens(value):
    """Split a CSS value at spaces and commas, but not inside parentheses."""
    if "(" not in value:
        return value.replace(",", " ").split()
    out, cur, depth = [], "", 0
    for ch in value:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0 and (ch.isspace() or ch == ","):
            if cur:
                out.append(cur)
            cur = ""
            continue
        cur += ch
    if cur:
        out.append(cur)
    return out


def color(value):
    """A CSS colour as (r, g, b), 'transparent', or None. See-through ones as they look on white."""
    c = color4(value)
    if isinstance(c, tuple) and len(c) == 4:
        a = c[3]
        return tuple((x * a + 255 * (255 - a)) // 255 for x in c[:3])
    return c


_colors = {}


def color4(value):
    """The same, but a see-through colour keeps its alpha: (r, g, b, a), a in 0..255."""
    c = _colors.get(value, 0)
    if c == 0:
        try:
            c = _color(value)
        except (ValueError, IndexError):
            c = None
        if len(_colors) > 2000:
            _colors.clear()
        _colors[value] = c
    return c


def _alpha(text):
    return float(text[:-1]) / 100 if text.endswith("%") else float(text)


def _with_alpha(rgb, a):
    if a < 0.01:
        return "transparent"
    rgb = tuple(max(0, min(255, int(c))) for c in rgb)
    return rgb if a > 0.99 else rgb + (int(a * 255),)


def _color(value):
    v = value.strip().lower()
    if v in COLORS:
        return COLORS[v]
    if v.startswith("#"):
        h = v[1:]
        try:
            if len(h) in (3, 4):
                h = "".join(c * 2 for c in h)
            if len(h) in (6, 8):
                rgb = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
                return _with_alpha(rgb, int(h[6:], 16) / 255) if len(h) == 8 else rgb
        except ValueError:
            return None
    if v.startswith(("rgb(", "rgba(")):
        inner = v[v.index("(") + 1:v.rindex(")")].replace("/", " ").replace(",", " ").split()
        try:
            rgb = [int(float(x[:-1]) * 2.55) if x.endswith("%") else int(float(x)) for x in inner[:3]]
            return _with_alpha(rgb, _alpha(inner[3]) if len(inner) > 3 else 1)
        except (ValueError, IndexError):
            return None
    if v.startswith(("hsl(", "hsla(")):
        inner = v[v.index("(") + 1:v.rindex(")")].replace("/", " ").replace(",", " ").split()
        try:
            h = float(inner[0].replace("deg", "")) / 360
            s = float(inner[1].rstrip("%")) / 100
            l = float(inner[2].rstrip("%")) / 100
            return _with_alpha(_hsl(h, s, l), _alpha(inner[3]) if len(inner) > 3 else 1)
        except (ValueError, IndexError):
            return None
    if v.startswith(("oklch(", "oklab(")):
        inner = v[v.index("(") + 1:v.rindex(")")].split("/")[0].replace(",", " ").split()
        try:
            L = float(inner[0][:-1]) / 100 if inner[0].endswith("%") else float(inner[0])
            if v.startswith("oklch("):
                import math
                C = float(inner[1][:-1]) * 0.004 if inner[1].endswith("%") else float(inner[1])
                hue = float(inner[2].replace("deg", "")) if inner[2] != "none" else 0.0
                a, b = C * math.cos(math.radians(hue)), C * math.sin(math.radians(hue))
            else:
                a, b = float(inner[1]), float(inner[2])
            return _oklab(L, a, b)
        except (ValueError, IndexError):
            return None
    if v == "transparent":
        return "transparent"
    if v.startswith("color-mix("):                       # the first colour: near enough
        for w in split_top(v[10:-1], ","):
            c = _color(w.split()[0]) if not w.strip().startswith("in ") else None
            if c is not None:
                return c
    return None


def _oklab(L, a, b):
    """OKLab -> sRGB (0..255)."""
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)
    out = []
    for c in rgb:
        c = max(0.0, min(1.0, c))
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(int(round(c * 255)))
    return tuple(out)


def _hsl(h, s, l):
    def hue(p, q, t):
        t %= 1
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p
    if s == 0:
        r = g = b = l
    else:
        q = l * (1 + s) if l < 0.5 else l + s - l * s
        p = 2 * l - q
        r, g, b = hue(p, q, h + 1 / 3), hue(p, q, h), hue(p, q, h - 1 / 3)
    return (int(r * 255), int(g * 255), int(b * 255))


VW, VH = 1000, 700               # the viewport (the browser window), for vw and vh
REM = 16                         # the root element's font size
DARK = False                     # prefers-color-scheme: the desktop's theme


def length(value, font_size=16, relative_to=None):
    """A CSS length in pixels; percentages need relative_to. None if not a length."""
    v = value.strip().lower()
    if not v:
        return None
    if v in ("0", "auto"):
        return 0 if v == "0" else None
    if v.endswith(")") and v.startswith(("calc(", "min(", "max(", "clamp(", "-webkit-calc(")):
        if relative_to is None and "%" in v:
            return ("fn", v, font_size)                  # worked out when the box around it is known: resolve()
        return _math(v, font_size, relative_to)
    try:
        if v.endswith("px"):
            f = float(v[:-2])
            return 1 if 0 < f < 1 else int(f)
        if v.endswith("rem"):
            return int(float(v[:-3]) * REM + 0.01)
        if v.endswith("em"):
            return int(float(v[:-2]) * font_size + 0.01)
        if v.endswith("ex") or v.endswith("ch"):
            return int(float(v[:-2]) * font_size * 0.5)
        if v.endswith("pt"):
            return int(float(v[:-2]) * 4 / 3)
        if v.endswith(("vw", "dvw", "svw", "lvw")):
            return int(float(v[:-2].rstrip("dsl")) * VW / 100)
        if v.endswith(("vh", "dvh", "svh", "lvh")):
            return int(float(v[:-2].rstrip("dsl")) * VH / 100)
        if v.endswith("vmin"):
            return int(float(v[:-4]) * min(VW, VH) / 100)
        if v.endswith("vmax"):
            return int(float(v[:-4]) * max(VW, VH) / 100)
        if v.endswith("%"):
            if relative_to is None:
                return ("%", float(v[:-1]))
            return int(float(v[:-1]) * relative_to / 100)
        return int(float(v))
    except ValueError:
        return None


def resolve(v, base):
    """A converted length (_convert) in pixels, now that what percentages refer to is known."""
    if isinstance(v, int):
        return v
    if isinstance(v, tuple):
        if v[0] == "%":
            return int(v[1] * base / 100)
        if v[0] == "fn":
            return _math(v[1], v[2], base)
    return None


def _math(v, font_size, relative_to):
    """calc(), min(), max(), clamp(): worked out in pixels. A percentage with
    nothing to be a percentage of counts as a share of the viewport width."""
    base = relative_to if relative_to is not None else VW
    name = v[:v.index("(")].replace("-webkit-", "")
    inner = v[v.index("(") + 1:-1]
    if name != "calc":
        vals = [_math("calc(" + a.strip() + ")", font_size, base) for a in split_top(inner, ",")]
        vals = [x for x in vals if isinstance(x, int)]
        if not vals:
            return None
        if name == "min":
            return min(vals)
        if name == "max":
            return max(vals)
        return max(vals[0], min(vals[1], vals[2])) if len(vals) == 3 else vals[0]
    # calc: numbers and lengths with + - * / and brackets, read left to right
    toks, i, n = [], 0, len(inner)
    while i < n:
        c = inner[i]
        if c.isspace():
            i += 1
        elif c in "()*/":
            toks.append(c)
            i += 1
        elif c in "+-" and (not toks or toks[-1] in "(*/+-") and i + 1 < n and (inner[i + 1].isdigit() or inner[i + 1] == "."):
            j = i + 1
            while j < n and not inner[j].isspace() and inner[j] not in "()*/":
                j += 1
            toks.append(inner[i:j])
            i = j
        elif c in "+-":
            toks.append(c)
            i += 1
        else:
            j = i
            depth = 0
            while j < n and (depth or (not inner[j].isspace() and inner[j] not in ")*/")):
                if inner[j] == "(":
                    depth += 1
                elif inner[j] == ")":
                    depth -= 1
                j += 1
            toks.append(inner[i:j])
            i = j
    pos = [0]

    def value(t):
        if t.replace(".", "", 1).lstrip("-+").isdigit():
            return float(t)                              # a plain number (for * and /)
        if "(" in t:
            r = length(t, font_size, base)
        else:
            r = length(t, font_size, base)
        return float(r) if isinstance(r, int) else 0.0

    def atom():
        t = toks[pos[0]] if pos[0] < len(toks) else "0"
        pos[0] += 1
        if t == "(":
            r = expr()
            pos[0] += 1                                  # the ")"
            return r
        return value(t)

    def term():
        r = atom()
        while pos[0] < len(toks) and toks[pos[0]] in ("*", "/"):
            op = toks[pos[0]]
            pos[0] += 1
            b = atom()
            r = r * b if op == "*" else (r / b if b else r)
        return r

    def expr():
        r = term()
        while pos[0] < len(toks) and toks[pos[0]] in ("+", "-"):
            op = toks[pos[0]]
            pos[0] += 1
            b = term()
            r = r + b if op == "+" else r - b
        return r

    try:
        return int(expr())
    except (IndexError, ValueError, ZeroDivisionError):
        return None


def substitute(value, variables, depth=0):
    """Replace var(--name, fallback) with the variable's value."""
    while "var(" in value and depth < 8:
        i = value.find("var(")
        j, level = i + 4, 1
        while j < len(value) and level:
            if value[j] == "(":
                level += 1
            elif value[j] == ")":
                level -= 1
            j += 1
        inner = value[i + 4:j - 1]
        parts = split_top(inner, ",")
        name = parts[0].strip()
        got = variables.get(name)
        if got is None:
            got = variables.get(name.lower())
        if got is None:
            got = ",".join(parts[1:]).strip() if len(parts) > 1 else ""
        value = value[:i] + got + value[j:]
        depth += 1
    return value


# ---- parsing ----

def _strip_comments(text):
    if isinstance(text, str):
        return _strip_comments(text.encode()).decode("utf-8", "replace")
    out, i = [], 0
    while True:
        j = text.find(b"/*", i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        k = text.find(b"*/", j + 2)
        if k < 0:
            break
        i = k + 2
    return b"".join(out)


def parse_declarations(text):
    decls = []
    for part in (split_top(text, ";") if "url(" in text or '"' in text else text.split(";")):
        if ":" not in part:
            continue
        name, value = part.split(":", 1)
        name = name.strip().lower()
        value = value.strip()
        important = False
        if value.lower().endswith("!important"):
            value = value[:-10].strip()
            important = True
        if name:
            decls.extend((n, v, important) for n, v in expand(name, value))
    return decls


def _sides(values):
    if len(values) == 1:
        return values * 4
    if len(values) == 2:
        return [values[0], values[1], values[0], values[1]]
    if len(values) == 3:
        return [values[0], values[1], values[2], values[1]]
    return values[:4]


_BORDER_STYLES = ("none", "hidden", "solid", "dotted", "dashed", "double", "groove", "ridge", "inset", "outset")
_THICK = {"thin": "1px", "medium": "3px", "thick": "5px"}
_FONT_SIZES = {"xx-small": 9, "x-small": 10, "small": 13, "medium": 16, "large": 18, "x-large": 24, "xx-large": 32,
               "xxx-large": 48, "smaller": -1, "larger": -2}
_LOGICAL = {}
for _box in ("margin", "padding"):
    for _a, _b in (("inline-start", "left"), ("inline-end", "right"), ("block-start", "top"), ("block-end", "bottom")):
        _LOGICAL["%s-%s" % (_box, _a)] = "%s-%s" % (_box, _b)
_LOGICAL.update({"inline-size": "width", "block-size": "height", "max-inline-size": "max-width", "word-wrap": "overflow-wrap",
                 "min-inline-size": "min-width", "grid-gap": "gap", "grid-row-gap": "row-gap", "grid-column-gap": "column-gap",
                 "-webkit-box-shadow": "box-shadow", "text-decoration-line": "text-decoration"})


def expand(name, value):
    """Shorthands -> longhands."""
    if "var(" in value and not name.startswith("--"):
        return [(name, value)]              # expanded once the variable is known (compute)
    if name in ("margin", "padding"):
        t, r, b, l = _sides(tokens(value) or ["0"])
        return [(name + "-top", t), (name + "-right", r), (name + "-bottom", b), (name + "-left", l)]
    if name in ("border", "border-top", "border-bottom", "border-left", "border-right"):
        sides = ("top", "right", "bottom", "left") if name == "border" else (name[7:],)
        width, col, style = None, "currentcolor", None
        for word in tokens(value):
            low = word.lower()
            if low in _BORDER_STYLES:
                style = low
            elif low in _THICK or length(low) is not None:
                width = _THICK.get(low, low)
            elif low == "currentcolor" or color4(low) is not None:
                col = word
        if style in (None, "none", "hidden"):
            width = "0"                                  # no style: no line, whatever its width
        out = []
        for side in sides:
            out.append(("border-%s-width" % side, "3px" if width is None else width))
            out.append(("border-%s-color" % side, col))
        return out
    if name in ("border-width", "border-color", "border-style"):
        what = name[7:]
        vals = _sides(tokens(value) or ["0"])
        if what == "style":                              # only 'none' matters here: the line goes
            return [("border-%s-width" % k, "0") for k, v in zip(("top", "right", "bottom", "left"), vals)
                    if v in ("none", "hidden")]
        return [("border-%s-%s" % (k, what), _THICK.get(v, v)) for k, v in zip(("top", "right", "bottom", "left"), vals)]
    if name in ("border-inline", "border-block"):
        return []
    if name in ("margin-inline", "margin-block", "padding-inline", "padding-block"):
        base, axis = name.split("-")
        p = tokens(value) or ["0"]
        one, two = ("left", "right") if axis == "inline" else ("top", "bottom")
        return [(base + "-" + one, p[0]), (base + "-" + two, p[-1])]
    if name in _LOGICAL:
        return [(_LOGICAL[name], value)]
    if name == "inset":
        return list(zip(("top", "right", "bottom", "left"), _sides(tokens(value) or ["auto"])))
    if name == "border-radius":
        t, r, b, l = _sides(tokens(value.split("/")[0]) or ["0"])
        return [("border-top-left-radius", t), ("border-top-right-radius", r), ("border-bottom-right-radius", b),
                ("border-bottom-left-radius", l)]
    if name in ("background", "background-image"):
        layers = split_top(value, ",")
        out = {}
        col = None
        for layer in layers:
            words = [w for w in split_top(layer.replace("/", " / ") if "url(" not in layer else layer, " ") if w]
            pos, size, after = [], [], False
            for w in words:
                low = w.lower()
                if "gradient(" in low or low.startswith("url("):
                    out.setdefault("background-image", w)
                elif w == "/":
                    after = True
                elif low in ("no-repeat", "repeat", "repeat-x", "repeat-y", "space", "round"):
                    out.setdefault("background-repeat", low)
                elif low in ("fixed", "scroll", "local", "border-box", "padding-box", "content-box", "none", "text"):
                    if low == "text":
                        out["background-clip"] = "text"
                elif color4(low) is not None:
                    col = w
                elif after:
                    size.append(low)
                else:
                    pos.append(low)
            if pos:
                out.setdefault("background-position", " ".join(pos))
            if size:
                out.setdefault("background-size", " ".join(size))
        if name == "background":
            out.setdefault("background-image", "none")
            out["background-color"] = col or "transparent"
            out.setdefault("background-repeat", "repeat")
            out.setdefault("background-position", "0 0")
            out.setdefault("background-size", "auto")
        else:
            out = {"background-image": out.get("background-image", "none")}
        return list(out.items())
    if name == "font":
        out = {"font-weight": "normal", "font-style": "normal", "line-height": "normal"}
        words = split_top(value, " ")
        for i, word in enumerate(words):
            low = word.lower()
            if low in ("bold", "bolder") or (low.isdigit() and len(low) == 3):
                out["font-weight"] = low
            elif low in ("italic", "oblique"):
                out["font-style"] = low
            elif low and (low[0].isdigit() or low[0] == "." or low.startswith(("calc(", "clamp(")) or low in _FONT_SIZES):
                size, _, lh = low.partition("/")
                out["font-size"] = size
                if lh:
                    out["line-height"] = lh
                rest = " ".join(words[i + 1:])
                if rest.startswith("/"):                # 'font: 16px / 1.5 serif'
                    bits = rest[1:].split(None, 1)
                    out["line-height"], rest = bits[0], (bits[1] if len(bits) > 1 else "")
                if rest.strip():
                    out["font-family"] = rest.strip()
                break
        return list(out.items()) if "font-size" in out or value == "inherit" else []
    if name == "list-style":
        for word in value.split():
            if word in ("none", "disc", "circle", "square", "decimal", "lower-alpha", "upper-alpha", "lower-roman",
                        "upper-roman"):
                return [("list-style-type", word)]
        return []
    if name in ("gap", "grid-gap"):
        parts = tokens(value)
        return [("row-gap", parts[0]), ("column-gap", parts[-1])]
    if name == "flex":
        v = value.strip().lower()
        if v == "none":
            return [("flex-grow", "0"), ("flex-shrink", "0"), ("flex-basis", "auto")]
        if v == "auto":
            return [("flex-grow", "1"), ("flex-shrink", "1"), ("flex-basis", "auto")]
        parts = v.split()
        out, nums = [], [w for w in parts if w.replace(".", "", 1).isdigit()]
        basis = [w for w in parts if w not in nums]
        out.append(("flex-grow", nums[0] if nums else "1"))
        out.append(("flex-shrink", nums[1] if len(nums) > 1 else "1"))
        out.append(("flex-basis", basis[0] if basis else "0%"))
        return out
    if name == "flex-flow":
        out = []
        for w in value.split():
            out.append(("flex-wrap" if "wrap" in w else "flex-direction", w))
        return out
    if name == "place-items":
        return [("align-items", value.split()[0]), ("justify-items", value.split()[-1])]
    if name == "place-content":
        return [("align-content", value.split()[0]), ("justify-content", value.split()[-1])]
    if name == "place-self":
        return [("align-self", value.split()[0]), ("justify-self", value.split()[-1])]
    if name in ("grid-template", "grid"):
        rows, _, cols = value.partition("/")
        if '"' in rows or "'" in rows:
            return [("grid-template-areas", " ".join('"%s"' % p for p in rows.replace("'", '"').split('"')[1::2])),
                    ("grid-template-columns", cols.strip() or "none")]
        return [("grid-template-rows", rows.strip()), ("grid-template-columns", cols.strip() or "none")]
    if name == "grid-area":
        p = [x.strip() for x in value.split("/")]
        if len(p) == 1:
            return [("grid-area", value)]
        out = [("grid-row", p[0] + (" / " + p[2] if len(p) > 2 else ""))]
        out.append(("grid-column", p[1] + (" / " + p[3] if len(p) > 3 else "")))
        return out
    if name in ("grid-column-start", "grid-row-start"):
        return [(name[:-6], value), (name, value)]
    if name == "overflow":
        w = value.split() or ["visible"]
        return [("overflow", w[0]), ("overflow-y", w[-1])]
    return [(name, value)]


# pseudo-classes and pseudo-elements this browser is never in (no hover, no focus...) or
# never draws: a rule about them is dropped when the sheet is read
NEVER = ("hover", "focus", "active", "visited", "target", "placeholder",
         "selection", "-", "file-selector-button", "backdrop", "host", "marker", "first-line", "first-letter",
         "cue", "part(", "slotted(", "spelling-error", "grammar-error", "view-transition", "autofill",
         "invalid", "user-invalid", "fullscreen", "modal", "popover-open", "indeterminate", "read-write",
         "default", "in-range", "out-of-range", "target-text", "picture-in-picture", "playing", "paused")


class Rule:
    __slots__ = ("selector", "decls", "spec", "order", "need", "trivial", "vars", "media")

    def __init__(self, selector, decls, spec, order, media=None):
        self.media = media                               # the @media block it is in, when that depends on the window
        self.selector, self.decls, self.spec, self.order = selector, decls, spec, order
        self.vars = any(n[:2] == "--" or "var(" in v for n, v, _ in decls)   # custom properties in it
        # ".x", "p" or "#y" alone: every element the index offers for it matches, no need to check
        compounds = selector[0]
        tag, ident, classes, attrs, pseudos = compounds[0]
        self.trivial = len(compounds) == 1 and not attrs and not pseudos and \
            (bool(tag) + bool(ident) + len(classes)) <= 1
        # tags/classes/ids some ancestor must have (descendant and child combinators)
        need = []
        compounds, combs = selector
        for i in range(1, len(compounds)):
            if combs[i - 1] in (" ", ">"):
                tag, ident, classes, attrs, pseudos = compounds[i]
                if ident:
                    need.append("#" + ident)
                for c in classes:
                    need.append("." + c)
                if tag:
                    need.append(tag)
        self.need = need


def _name(s, i):
    """A class or id name starting at i, with CSS escapes ('md\\:flex'): (name, end)."""
    out, n = "", len(s)
    while i < n and s[i] not in ".#[:":
        if s[i] == "\\" and i + 1 < n:
            j = i + 1
            hexd = ""
            while j < n and len(hexd) < 6 and s[j] in "0123456789abcdefABCDEF":
                hexd += s[j]
                j += 1
            if hexd:                                   # \31 0 -> "10"
                out += chr(int(hexd, 16))
                i = j + 1 if j < n and s[j] == " " else j
                continue
            out += s[i + 1]
            i += 2
            continue
        out += s[i]
        i += 1
    return out, i


def _split_compound(s):
    """'div.a#b[x]:hover' -> (tag, id, classes, attrs, pseudos)."""
    if "[" not in s and ":" not in s and "\\" not in s:
        # the usual case (div, .a, div.a.b, #x): split by the C methods, not char by char
        tag, ident, classes = None, None, []
        i = 0
        while i < len(s) and s[i] not in ".#":
            i += 1
        if i:
            tag = s[:i].lower()
            if tag == "*":
                tag = None
        rest = s[i:]
        if "#" in rest:
            parts = rest.replace("#", ".#").split(".")
        else:
            parts = rest.split(".")
        for part in parts:
            if not part:
                continue
            if part[0] == "#":
                ident = part[1:]
            else:
                classes.append(part)
        return (tag, ident, classes, [], [])
    tag, ident, classes, attrs, pseudos = None, None, [], [], []
    i, n = 0, len(s)
    start = i
    while i < n and s[i] not in ".#[:":
        i += 1
    if i > start:
        tag = s[start:i].lower()
        if tag == "*":
            tag = None
    while i < n:
        c = s[i]
        if c in ".#":
            name, j = _name(s, i + 1)
            if c == ".":
                classes.append(name)
            else:
                ident = name
            i = j
        elif c == "[":
            j = s.find("]", i)
            if j < 0:
                j = n
            body = s[i + 1:j]
            for op in ("~=", "^=", "$=", "*=", "|=", "="):
                if op in body:
                    k, v = body.split(op, 1)
                    attrs.append((k.strip().lower(), op, v.strip().strip("\"'")))
                    break
            else:
                attrs.append((body.strip().lower(), None, None))
            i = j + 1
        elif c == ":":
            j = i + 1
            if j < n and s[j] == ":":
                j += 1
            depth = 0
            while j < n and (depth or s[j] not in ".#[:"):
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                j += 1
            p = s[i:j].lstrip(":")
            k = p.find("(")
            if k > 0 and p.endswith(")"):
                name = p[:k]
                if name in ("is", "where", "matches", "-webkit-any", "not"):
                    alts = [a.strip() for a in split_top(p[k + 1:-1], ",")]
                    simple = [_split_compound(a) for a in alts if a and not any(ch in a for ch in " >+~")]
                    complex_ = []                       # '.dark *', 'nav > a': whole selectors
                    for a in alts:
                        if a and any(ch in a for ch in " >+~"):
                            try:
                                complex_.append(parse_selector(a))
                            except Exception:
                                pass
                    p = (name, simple, complex_)
            pseudos.append(p)
            i = j
        else:
            i += 1
    return (tag, ident, classes, attrs, pseudos)


def parse_selector(text):
    """'div > p.x a' -> [(compound, combinator_to_the_left), ...] right to left."""
    if not any(c in text for c in ">+~([\"'"):
        comps = [_split_compound(w) for w in text.split()]       # the usual case: descendants only
        comps.reverse()
        return comps, [" "] * len(comps)
    parts = []
    for word in split_top(" ".join(text.split()), " "):
        # a combinator glued to a compound ('a>b'), outside () and []
        buf, depth = "", 0
        for ch in word:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            if depth == 0 and ch in ">+~" and not buf.endswith("("):
                if buf:
                    parts.append(buf)
                parts.append(ch)
                buf = ""
                continue
            buf += ch
        if buf:
            parts.append(buf)
    chain, comb = [], " "
    items = []
    for p in parts:
        if p in (">", "+", "~"):
            comb = p
            continue
        items.append((p, comb))
        comb = " "
    for p, c in items:
        chain.append((_split_compound(p), c))
    chain.reverse()
    out = []
    for i, (comp, c) in enumerate(chain):
        # the combinator stored on an item says how it relates to the next one to the LEFT
        left_comb = chain[i - 1][1] if i > 0 else None
        out.append(comp)
    combs = [c for _, c in chain]      # combs[i]: relation between item i and item i+1 (to its left)
    return out, combs


def _specificity(compounds):
    a = b = c = 0
    for tag, ident, classes, attrs, pseudos in compounds:
        if ident:
            a += 1
        b += len(classes) + len(attrs) + len([p for p in pseudos if not (isinstance(p, str) and p.startswith(("before", "after")))])
        if tag:
            c += 1
    return (a, b, c)


class Media:
    """An @media block whose condition depends on the window's size. Its rules are
    read the first time it holds."""

    def __init__(self, query, parent, text, order):
        self.query, self.parent, self.text, self.order = query, parent, text, order
        self.ok = False


class StyleSheet:
    def __init__(self):
        self.media, self.now, self.at = [], None, None
        self.pseudo = {}                 # "before"/"after" -> StyleSheet with those rules
        self.by_id, self.by_class, self.by_tag, self.universal = {}, {}, {}, []
        self.by_attr = {}
        self.multi = False               # a rule is indexed under more than one key
        self.order = 0

    def add(self, text, viewport_w=1000):
        # bytes: indexing a long str is slow in MicroPython (UTF-8 inside)
        if isinstance(text, str):
            text = text.encode("utf-8")
        text = _strip_comments(text)
        self._parse_block(text, viewport_w)
        self.at = None
        self.update(viewport_w)

    def update(self, vw):
        """The window is vw wide now: which @media blocks hold."""
        if self.at == (vw, VH):
            return
        self.at = (vw, VH)
        for m in self.media:                             # grows while it is walked: blocks inside blocks
            m.ok = (m.parent is None or m.parent.ok) and _media_ok(m.query, vw)
            if m.ok and m.text is not None:
                text, m.text = m.text, None
                saved, self.order, self.now = self.order, m.order, m
                self._parse_block(text, vw)
                self.order, self.now = saved, None

    def _parse_block(self, text, vw):
        i, n = 0, len(text)
        while i < n:
            brace = text.find(b"{", i)
            if brace < 0:
                break
            head = text[i:brace].strip().decode("utf-8", "replace")
            if ";" in head and head.lstrip().startswith("@") and not head.lower().startswith(("@media", "@supports", "@layer")):
                # '@import ...;' or '@charset ...;' before this block
                cut = text.find(b";", i, brace)
                i = cut + 1
                continue
            if head.startswith("@"):
                end = _match_brace(text, brace)
                inner = text[brace + 1:end]
                low = head.lower()
                if low.startswith("@media"):
                    q = low[6:]
                    if "width" in q or "height" in q or "orientation" in q:
                        self.media.append(Media(q, self.now, inner, self.order))
                        self.order += inner.count(b"{") + inner.count(b",")      # room for its rules, in their place
                    elif _media_ok(q, vw):
                        self._parse_block(inner, vw)
                elif low.startswith("@supports") and low[9:].strip().startswith("not"):
                    pass
                elif low.startswith(("@supports", "@layer", "@container", "@scope", "@document", "@starting-style")) \
                        and not low.startswith("@starting-style"):
                    self._parse_block(inner, vw)        # Tailwind 4 puts every rule inside @layer
                i = end + 1
                continue
            close = text.find(b"}", brace)
            if close < 0:
                close = n
            decls = parse_declarations(text[brace + 1:close].decode("utf-8", "replace"))
            if decls:
                for sel in split_top(head, ","):
                    sel = sel.strip()
                    if not sel or "@" in sel:
                        continue
                    try:
                        compounds, combs = parse_selector(sel)
                    except Exception:
                        continue
                    if not compounds:
                        continue
                    # pseudo-elements and states we never are in: skip
                    skip, box = False, None
                    if ":" in sel:
                        for comp in compounds:
                            for p in comp[4]:
                                if isinstance(p, str) and p.startswith(NEVER):
                                    skip = True
                        last = compounds[0][4]
                        if last and last[-1] in ("before", "after"):
                            box = last.pop()             # a box of its own: rules kept apart
                        if any(p in ("before", "after") for p in last):
                            skip = True
                    if skip:
                        continue
                    self.order += 1
                    rule = Rule((compounds, combs), decls, _specificity(compounds), self.order, self.now)
                    where = self
                    if box:
                        where = self.pseudo.get(box)
                        if where is None:
                            where = self.pseudo[box] = StyleSheet()
                    where._index(rule, compounds[0])
            i = close + 1

    def _index(self, rule, key):
        tag, ident, classes, attrs, pseudos = key
        if ident:
            self.by_id.setdefault(ident, []).append(rule)
        elif classes:
            self.by_class.setdefault(classes[0], []).append(rule)
        elif tag:
            self.by_tag.setdefault(tag, []).append(rule)
        elif attrs:
            self.by_attr.setdefault(attrs[0][0], []).append(rule)
        else:
            # ':is(.a, b, #c)' alone: index under each alternative's id, class or tag, when they all
            # have one: then it is only tried on elements that could match (not on every element)
            if "root" in pseudos:
                self.by_tag.setdefault("html", []).append(rule)
                return
            for p in pseudos:
                if isinstance(p, tuple) and p[0] in ("is", "where", "matches") and (p[1] or p[2]):
                    # every alternative, simple or not, by its rightmost part
                    alts = list(p[1]) + [sel[0][0] for sel in p[2] if sel[0]]
                    if not all(a[1] or a[2] or a[0] for a in alts):
                        continue
                    self.multi = self.multi or len(alts) > 1
                    for a in alts:
                        if a[1]:
                            self.by_id.setdefault(a[1], []).append(rule)
                        elif a[2]:
                            self.by_class.setdefault(a[2][0], []).append(rule)
                        else:
                            self.by_tag.setdefault(a[0], []).append(rule)
                    return
            self.universal.append(rule)

    def candidates(self, node):
        out = list(self.universal)
        ident = node.attrs.get("id")
        if ident and ident in self.by_id:
            out += self.by_id[ident]
        for c in node.classes():
            if c in self.by_class:
                out += self.by_class[c]
        if node.tag in self.by_tag:
            out += self.by_tag[node.tag]
        if self.by_attr:
            for name in node.attrs:
                if name in self.by_attr:
                    out += self.by_attr[name]
        if self.multi and len(out) > 1:
            seen, uniq = set(), []
            for r in out:
                if id(r) not in seen:
                    seen.add(id(r))
                    uniq.append(r)
            return uniq
        return out


def _match_brace(text, i):
    """Index of the '}' closing the '{' at i (text is bytes)."""
    depth = 0
    n = len(text)
    while i < n:
        a = text.find(b"{", i)
        b = text.find(b"}", i)
        if b < 0:
            return n
        if 0 <= a < b:
            depth += 1
            i = a + 1
        else:
            depth -= 1
            if depth == 0:
                return b
            i = b + 1
    return n


def _media_ok(query, vw):
    """Does a media query hold for this browser? A screen vw wide, light colours,
    a mouse, landscape. 'a, b' is "or"; 'and' joins conditions; 'not' turns it round."""
    q = query.strip().lower()
    if not q:
        return True
    for part in split_top(q, ","):
        p = part.strip()
        negate = p.startswith("not ")
        if negate:
            p = p[4:]
        p = p.replace("only ", "")
        ok = True
        for cond in p.replace(" and ", "\n").replace(" or ", "\n").split("\n"):
            cond = cond.strip()
            if cond.startswith("not ") or cond.startswith("not("):
                inner = cond[3:].strip()
                if _media_feature(inner.strip("() "), vw):
                    ok = False
                continue
            if cond.startswith("("):
                if not _media_feature(cond.strip("() "), vw):
                    ok = False
            elif cond in ("print", "speech", "tv", "handheld"):
                ok = False
            # "screen", "all": fine
        if ok != negate:
            return True
    return False


def _media_feature(f, vw):
    if ":" not in f:
        if any(op in f for op in ("<", ">")):          # range syntax: (width >= 600px), (400px <= width < 800px)
            return _media_range(f, vw)
        return f not in ("monochrome", "grid", "scan")    # (color), (hover)... : yes
    k, v = f.split(":", 1)
    k, v = k.strip(), v.strip()
    px = length(v) if k.endswith(("width", "height")) else None
    if isinstance(px, int) and v.endswith("px") and "." in v and k.startswith("max"):
        px = int(float(v[:-2]))                         # 'max-width: 639.98px'
    elif v.endswith("em") and px is not None:
        px = int(float(v.rstrip("rem")) * 16)           # em in a query is always the first size, 16 px
    if k in ("max-width", "max-device-width"):
        return isinstance(px, int) and vw <= px
    if k in ("min-width", "min-device-width"):
        return isinstance(px, int) and vw >= px
    if k == "width":
        return px == vw
    if k == "max-height":
        return isinstance(px, int) and VH <= px
    if k == "min-height":
        return isinstance(px, int) and VH >= px
    if k == "prefers-color-scheme":
        return v == ("dark" if DARK else "light")
    if k == "prefers-reduced-motion":
        return v == "reduce"                            # nothing moves here
    if k in ("prefers-contrast", "forced-colors", "inverted-colors"):
        return v in ("no-preference", "none")
    if k in ("hover", "any-hover"):
        return v == "hover"
    if k in ("pointer", "any-pointer"):
        return v == "fine"
    if k == "orientation":
        return v == "landscape"
    if k in ("min-resolution", "min-device-pixel-ratio", "-webkit-min-device-pixel-ratio"):
        return v.startswith(("1", "96dpi", "0"))
    if k in ("max-resolution", "max-device-pixel-ratio", "-webkit-max-device-pixel-ratio"):
        return True
    if k == "display-mode":
        return v == "browser"
    return True


def _media_range(f, vw):
    w, cur, i = [], "", 0
    while i < len(f):                                  # split at <, >, <=, >=
        c = f[i]
        if c in "<>":
            if cur.strip():
                w.append(cur.strip())
            cur = ""
            op = c + ("=" if f[i + 1:i + 2] == "=" else "")
            w.append(op)
            i += len(op)
            continue
        cur += c
        i += 1
    if cur.strip():
        w.append(cur.strip())
    vals = []
    for t in w:
        if t in ("width", "height"):
            vals.append(vw if t == "width" else VH)
        elif t in ("<=", ">=", "<", ">"):
            vals.append(t)
        else:
            px = length(t)
            if not isinstance(px, int):
                return True
            vals.append(px)
    for i in range(1, len(vals) - 1, 2):
        a, op, b = vals[i - 1], vals[i], vals[i + 1]
        if not ((op == "<" and a < b) or (op == "<=" and a <= b) or (op == ">" and a > b) or (op == ">=" and a >= b)):
            return False
    return True


def _compound_matches(node, comp):
    tag, ident, classes, attrs, pseudos = comp
    if node.tag is None or node.tag == "document":
        return False
    if tag and node.tag != tag:
        return False
    if ident and node.attrs.get("id") != ident:
        return False
    if classes:
        mine = node.classes()
        for c in classes:
            if c not in mine:
                return False
    for name, op, value in attrs:
        have = node.attrs.get(name)
        if have is None:
            return False
        if op == "=" and have != value:
            return False
        if op == "~=" and value not in have.split():
            return False
        if op == "^=" and not have.startswith(value):
            return False
        if op == "$=" and not have.endswith(value):
            return False
        if op == "*=" and value not in have:
            return False
        if op == "|=" and not (have == value or have.startswith(value + "-")):
            return False
    for p in pseudos:
        if isinstance(p, tuple):
            name, alts, complex_ = p
            hit = any(_compound_matches(node, a) for a in alts) or \
                any(matches(node, sel) for sel in complex_ if sel[0])
            if name == "not":
                if hit:
                    return False
            elif not hit:
                return False
            continue
        if p in ("checked", "disabled", "enabled", "open"):
            if ((p if p != "enabled" else "disabled") in node.attrs) == (p == "enabled"):
                return False
        elif p in ("link", "any-link"):
            if node.tag != "a" or "href" not in node.attrs:
                return False
        elif p == "first-child":
            sib = [c for c in node.parent.children if c.tag]
            if not sib or sib[0] is not node:
                return False
        elif p == "last-child":
            sib = [c for c in node.parent.children if c.tag]
            if not sib or sib[-1] is not node:
                return False
        elif p in ("root",):
            if node.tag != "html":
                return False
        elif p.startswith(("nth-", "first-of-type", "last-of-type", "only-")) or p == "empty":
            if not _structural(node, p):
                return False
        else:
            return False
    return True


def _structural(node, p):
    """:nth-child(2n+1), :nth-of-type(3), :last-of-type, :only-child, :empty..."""
    if p == "empty":
        return not any(c.tag or c.text.strip() for c in node.children)
    sibs = [c for c in node.parent.children if c.tag] if node.parent else [node]
    if "of-type" in p:
        sibs = [c for c in sibs if c.tag == node.tag]
    if p in ("first-of-type",):
        return sibs[0] is node
    if p in ("last-of-type",):
        return sibs[-1] is node
    if p.startswith("only-"):
        return len(sibs) == 1
    k = sibs.index(node) + 1 if node in sibs else 1
    if p.startswith("nth-last-"):
        k = len(sibs) - k + 1
    arg = p[p.find("(") + 1:p.rfind(")")].strip().lower().replace(" ", "") if "(" in p else "1"
    if " of " in arg or "of" in arg and not arg.replace("of", "").strip():
        return True
    if arg == "odd":
        a, b = 2, 1
    elif arg == "even":
        a, b = 2, 0
    elif "n" in arg:
        front, _, back = arg.partition("n")
        a = -1 if front == "-" else 1 if front in ("", "+") else int(front)
        b = int(back) if back else 0
    else:
        try:
            return k == int(arg)
        except ValueError:
            return True
    if a == 0:
        return k == b
    return (k - b) % a == 0 and (k - b) // a >= 0


def matches(node, selector):
    compounds, combs = selector
    if not _compound_matches(node, compounds[0]):
        return False
    cur = node
    for i in range(1, len(compounds)):
        comb = combs[i - 1]
        comp = compounds[i]
        if comb == ">":
            cur = cur.parent
            if cur is None or not _compound_matches(cur, comp):
                return False
        elif comb in ("+", "~"):
            sibs = [c for c in cur.parent.children if c.tag] if cur.parent else []
            k = sibs.index(cur) if cur in sibs else 0
            found = None
            for s in reversed(sibs[:k]):
                if _compound_matches(s, comp):
                    found = s
                    break
                if comb == "+":
                    break
            if found is None:
                return False
            cur = found
        else:
            cur = cur.parent
            while cur is not None and not _compound_matches(cur, comp):
                cur = cur.parent
            if cur is None:
                return False
    return True


_ua = None


def ua_sheet():
    global _ua
    if _ua is None:
        _ua = StyleSheet()
        _ua.add(UA)
    return _ua


ROOT_STYLE = {"display": "block", "color": (0, 0, 0), "font-size": 16, "font-weight": "normal",
              "font-style": "normal", "text-align": "left", "white-space": "normal", "list-style-type": "disc",
              "visibility": "visible", "text-transform": "none"}


def _keys(node):
    out = [node.tag]
    ident = node.attrs.get("id")
    if ident:
        out.append("#" + ident)
    for c in node.classes():
        out.append("." + c)
    return out


_NO_VARS = {}
# converted values, shared by every element: pages repeat the same declarations thousands of times
_VALUES = {}
_MISSING, _SKIP, _INHERIT, _RESET, _CURRENT = object(), object(), object(), object(), object()
_COLOR_PROPS = ("color", "background-color", "border-top-color", "border-right-color", "border-bottom-color",
                "border-left-color", "outline-color", "text-decoration-color")
_DISPLAYS = ("none", "block", "inline", "inline-block", "list-item", "flex", "inline-flex", "grid", "inline-grid", "table",
             "inline-table", "table-row", "table-cell", "table-row-group", "table-header-group", "table-footer-group",
             "table-column", "table-column-group", "table-caption", "flow-root", "contents")
_KEEP_CASE = ("background-image", "content", "grid-template-areas", "grid-area", "grid-row", "grid-column", "font-family",
              "grid-template-columns")


def _convert(name, value, fs):
    """One declaration's value as layout.py wants it (pixels, colours...), or a marker."""
    v = value.strip()
    low = v.lower()
    if low == "inherit":
        return _INHERIT
    if low in ("initial", "unset", "revert", "revert-layer"):
        return _INHERIT if low == "unset" and name in INHERITED else _RESET
    if name in _COLOR_PROPS:
        if low == "currentcolor":
            return _CURRENT
        c = color4(v) if name != "color" else color(v)
        return _SKIP if c is None else c
    if name in LENGTH_PROPS:
        if low == "auto":
            return "auto"
        if low in ("none", "normal"):
            return _RESET if low == "none" else 0
        px = length(v, fs)
        return _SKIP if px is None else px
    if name == "font-weight":
        return "bold" if low in ("bold", "bolder", "600", "700", "800", "900") else "normal"
    if name == "line-height":                            # px, or ("x", 1.5): times the size of the text
        if low == "normal":
            return "normal"
        try:
            return ("x", float(low))
        except ValueError:
            px = length(v, fs, fs)
            return _SKIP if px is None else px
    if name == "letter-spacing":
        if low == "normal":
            return 0
        try:                                             # in quarters of a pixel: 0.5px shows
            px = float(low[:-2]) * (fs if low.endswith("em") and not low.endswith("rem") else REM if low.endswith("rem") else 1)
            return int(px * 4) / 4
        except ValueError:
            return _SKIP
    if name == "display":
        if low == "-webkit-box" or low == "flow":
            return "block"
        return low if low in _DISPLAYS else _SKIP
    if name == "position":
        return low if low in ("static", "relative", "absolute", "fixed", "sticky") else _SKIP
    if name == "z-index" or name == "order":
        try:
            return int(low)
        except ValueError:
            return "auto"
    if name == "box-shadow":
        return _shadow(v, fs)
    if name in _KEEP_CASE:
        return v
    return low


def _shadow(v, fs):
    """box-shadow -> [(x, y, blur, spread, colour)...]: the ones outside the box."""
    out = []
    for one in split_top(v, ","):
        nums, col = [], (0, 0, 0)
        for w in tokens(one):
            px = length(w, fs)
            if isinstance(px, int):
                nums.append(px)
            elif w == "inset":
                nums = None
                break
            else:
                c = color4(w)
                if c is not None:
                    col = c
        if nums and len(nums) >= 2 and col != "transparent":
            out.append((nums[0], nums[1], nums[2] if len(nums) > 2 else 0, nums[3] if len(nums) > 3 else 0, col))
    return out[:3] or "none"


# properties whose values are lengths (pixels)
LENGTH_PROPS = set(["width", "max-width", "min-width", "height", "text-indent", "min-height",
                    "max-height", "border-spacing", "column-gap", "row-gap", "flex-basis", "top", "left", "right", "bottom"] +
                   [a + "-" + b for a in ("margin", "padding") for b in ("top", "right", "bottom", "left")] +
                   ["border-%s-width" % b for b in ("top", "right", "bottom", "left")] +
                   ["border-%s-radius" % b for b in ("top-left", "top-right", "bottom-right", "bottom-left")])


def _matched(sheets, node, above):
    """[(rank, specificity, order, declarations)] that apply to node, weakest first."""
    out, uses_vars = [], False
    rank = 0
    for sheet in sheets:
        for rule in sheet.candidates(node):
            media = rule.media
            if media is not None and not media.ok:
                continue
            ok = True
            for k in rule.need:
                if k not in above:
                    ok = False
                    break
            if ok and (rule.trivial or matches(node, rule.selector)):
                out.append((1 if rank else 0, rule.spec, rank, rule.order, rule.decls))
                if rule.vars:
                    uses_vars = True
        rank += 1
    if len(out) > 1:
        out.sort(key=_rank)                              # never compares the declarations
    return out, uses_vars


def _rank(m):
    return m[:4]


def _style(node, parent_style, inherited, matched, uses_vars, inline):
    """The computed style from the declarations that apply."""
    declared, important = {}, None
    for m in matched:
        for name, value, imp in m[4]:
            if imp:
                if important is None:
                    important = {}
                important[name] = value
            else:
                declared[name] = value
    if inline:
        if "var(" in inline or "--" in inline:
            uses_vars = True
        for name, value, imp in parse_declarations(inline):
            if imp or not (important and name in important):
                declared[name] = value
                if imp and important:
                    important.pop(name, None)
    if important:
        declared.update(important)
    if node.attrs:
        _presentational(node, declared)
    style = dict(inherited)
    # custom properties (--name): inherited, and used through var()
    variables = parent_style.get("--", _NO_VARS)
    if uses_vars:
        own = [(n, v) for n, v in declared.items() if n[:2] == "--"]
        if own:
            variables = dict(variables)
            for n, v in own:
                variables[n] = v.strip()                 # first all of them: they may use each other in any order
            for n, v in own:
                if "var(" in v:
                    old = variables.pop(n)
                    variables[n] = substitute(old, variables)
        fixed = {}
        for n, v in declared.items():
            if n[:2] == "--":
                continue
            if "var(" in v:
                for n2, v2 in expand(n, substitute(v, variables)):
                    fixed[n2] = v2
            else:
                fixed[n] = v
        declared = fixed
    style["--"] = variables
    fs = parent_style.get("font-size", 16)
    v = declared.pop("font-size", None)
    if v is not None:
        v = v.strip().lower()
        px = _FONT_SIZES.get(v)
        if px is None:
            px = length(v, fs, fs)
        elif px < 0:
            px = int(fs * (0.83 if px == -1 else 1.2))
        if isinstance(px, int) and px >= 0:
            style["font-size"] = fs = px
    cache = _VALUES
    later = None
    for name, value in declared.items():
        key = (name, value, fs)
        got = cache.get(key, _MISSING)
        if got is _MISSING:
            got = _convert(name, value, fs)
            if len(cache) > 20000:                       # a bounded cache
                cache.clear()
            cache[key] = got
        if got is _SKIP:
            continue
        if got is _INHERIT:
            if name in parent_style:
                style[name] = parent_style[name]
        elif got is _RESET:
            style.pop(name, None)
        elif got is _CURRENT:
            if later is None:
                later = []
            later.append(name)                           # the text's colour may come after
        else:
            style[name] = got
    if later:
        c = style.get("color", (0, 0, 0))
        for name in later:
            style[name] = parent_style.get("color", c) if name == "color" else c
    if style.get("background-clip") == "text" or style.get("-webkit-background-clip") == "text":
        bg = style.pop("background-color", None)         # gradient text: the gradient's colour, no box
        img = style.pop("background-image", "")
        if "gradient(" in img:
            for w in tokens(img[img.index("(") + 1:-1]):
                c = color(w)
                if isinstance(c, tuple):
                    bg = c
                    break
        if isinstance(bg, tuple):
            style["color"] = bg[:3]
    fill = style.get("-webkit-text-fill-color")
    if fill and fill not in ("transparent", "currentcolor", "inherit"):
        c = color(fill)
        if isinstance(c, tuple):
            style["color"] = c
    deco = style.get("text-decoration")
    if deco is not None:                                 # drawn under everything inside too
        bits = deco.split()
        style["--deco"] = 0 if "none" in bits else ((inherited.get("--deco") or 0) |
                                                    (1 if "underline" in bits else 0) | (2 if "line-through" in bits else 0))
    d = style.get("display")
    if d is None:
        style["display"] = d = "inline"
    if d == "inline" and (style.get("float") in ("left", "right") or style.get("position") in ("absolute", "fixed")):
        style["display"] = "block"
    return style


def _content(value, node):
    """The text of a 'content' property; None when there is no box."""
    if value in (None, "none", "normal"):
        return None
    out = ""
    for w in split_top(value, " "):
        w = w.strip()
        if w[:1] in ("'", '"'):
            t, i = "", 1
            while i < len(w) - 1:                        # escapes: "\\2192"
                if w[i] == "\\":
                    j = i + 1
                    while j < len(w) - 1 and j - i < 7 and w[j] in "0123456789abcdefABCDEF":
                        j += 1
                    if j > i + 1:
                        code = int(w[i + 1:j], 16)
                        t += chr(code) if 0 < code < 0x110000 and not 0xE000 <= code < 0xF900 else ""   # no icon fonts
                        i = j + 1 if w[j] == " " else j
                        continue
                    i += 1
                t += w[i]
                i += 1
            out += t
        elif w.startswith("attr("):
            out += node.attrs.get(w[5:-1].strip(), "")
        elif w == "/":
            break
    return out


def compute(root, sheets, viewport_w=1000):
    """Set node.style (a dict) for every element under root, and node.box: its
    ::before and ::after as nodes, when a rule makes them."""
    from browser.html import Node
    global VW, REM
    VW = viewport_w
    REM = 16
    for sh in sheets:
        sh.update(viewport_w)
    all_sheets = [ua_sheet()] + list(sheets)
    pseudo = []
    for which in ("before", "after"):
        have = [sh.pseudo[which] for sh in sheets if which in sh.pseudo]
        if have:
            pseudo.append((which, [_EMPTY] + have))
    stack = [(root, ROOT_STYLE, None)]
    above = {}                       # tags/classes/ids of the current node's ancestors -> count
    while stack:
        node, parent_style, inherited = stack.pop()
        if parent_style is None:     # leaving `node`: its keys stop being ancestors
            for k in _keys(node):
                n = above[k] - 1
                if n:
                    above[k] = n
                else:
                    del above[k]
            continue
        tag = node.tag
        if tag is None:
            continue
        if tag == "document":
            node.style = dict(ROOT_STYLE)
            for c in reversed(node.children):
                stack.append((c, node.style, dict((k, ROOT_STYLE[k]) for k in INHERITED if k in ROOT_STYLE)))
            continue
        if inherited is None:                            # a piece of a tree, styled on its own
            inherited = dict((k, parent_style[k]) for k in INHERITED if k in parent_style)
        matched, uses_vars = _matched(all_sheets, node, above)
        style = _style(node, parent_style, inherited, matched, uses_vars, node.attrs.get("style"))
        if "hidden" in node.attrs and style["display"] != "none" and node.attrs["hidden"] != "until-found":
            style["display"] = "none"
        node.style = style
        node.box = None
        if tag == "html":
            REM = style.get("font-size", 16)
        if style["display"] != "none":
            if not node.children and not pseudo:
                continue
            down = {}                                    # what the children inherit
            for k in INHERITED:
                if k in style:
                    down[k] = style[k]
            for which, those in pseudo:
                m, uv = _matched(those, node, above)
                if m:
                    st = _style(_NOBODY, style, down, m, uv, None)
                    text = _content(st.get("content"), node)
                    if text is not None and st["display"] != "none":
                        box = Node("::" + which, {}, node)
                        box.style = st
                        if text:
                            box.children.append(Node(None, None, box, text))
                        node.box = node.box or [None, None]
                        node.box[0 if which == "before" else 1] = box
            if node.children:
                stack.append((node, None, None))
                for k in _keys(node):
                    above[k] = above.get(k, 0) + 1
                for c in reversed(node.children):
                    if c.tag is not None:
                        stack.append((c, style, down))


class _Nobody:
    attrs, tag = {}, "::"


_NOBODY = _Nobody()
_EMPTY = StyleSheet()


def _presentational(node, declared):
    """Old HTML attributes that act like CSS (bgcolor, align, width...)."""
    a = node.attrs
    if "bgcolor" in a and "background-color" not in declared:
        declared["background-color"] = a["bgcolor"]
    if node.tag == "font":
        if "color" in a:
            declared.setdefault("color", a["color"])
        if "size" in a:
            try:
                n = int(a["size"].lstrip("+"))
                declared.setdefault("font-size", "%dpx" % (10, 13, 16, 18, 24, 32, 48)[max(0, min(6, n - 1))])
            except ValueError:
                pass
    if "align" in a:
        al = a["align"].lower()
        if node.tag in ("p", "div", "h1", "h2", "h3", "h4", "td", "th", "tr", "center"):
            declared.setdefault("text-align", al)
        elif node.tag in ("img", "table") and al in ("left", "right"):
            declared.setdefault("float", al)
        elif node.tag == "table" and al == "center":
            declared.setdefault("margin-left", "auto")
            declared.setdefault("margin-right", "auto")
    if "valign" in a and node.tag in ("td", "th", "tr"):
        declared["vertical-align"] = a["valign"].lower()
    if "nowrap" in a and node.tag in ("td", "th"):
        declared.setdefault("white-space", "nowrap")
    if node.tag == "table":
        if "cellspacing" in a and a["cellspacing"].isdigit():
            declared["border-spacing"] = a["cellspacing"] + "px"
    if "width" in a and node.tag in ("table", "td", "th", "img", "hr", "col"):
        w = a["width"].strip().rstrip("px")
        if w.replace(".", "", 1).rstrip("%").isdigit():
            declared.setdefault("width", w if w.endswith("%") else w + "px")
    if "height" in a and node.tag in ("img", "td", "th", "tr") and a["height"].isdigit():
        declared.setdefault("height", a["height"] + "px")
    if node.tag == "table" and a.get("border", "0") != "0":
        for side in ("top", "right", "bottom", "left"):
            declared.setdefault("border-%s-width" % side, "1px")
            declared.setdefault("border-%s-color" % side, "#808080")
    if node.tag == "body" and "text" in a:
        declared.setdefault("color", a["text"])
