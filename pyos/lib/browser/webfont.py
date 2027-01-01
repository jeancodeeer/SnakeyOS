# The text of web pages: Liberation Sans/Serif and a monospaced font (drawn into
# atlases by tools/mkwebfonts.py), at any size, bold, slanted and spaced.
#
#   f = webfont.get("Georgia, serif", 18, bold=True)
#   f.width("hola"), f.ascent, f.height
#   surface = f.render("hola", (0, 0, 0))
import io
import struct
from pygame.surface import Surface
from pygame.constants import SRCALPHA
from pygame.color import pixel
from pygame import font as _pgfont

DIR = "/share/fonts/web"
TEXT = (11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 28, 32, 40, 48)
SERIF = (12, 14, 16, 18, 20, 24, 28, 32, 40)
SIZES = {"sans": TEXT, "serif": SERIF, "mono": (11, 12, 13, 14, 16)}
_atlases, _fonts, _families = {}, {}, {}


class Atlas:
    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        if data[:4] != b"PKW1":
            raise OSError("not a PKW1 font")
        import deflate
        raw = deflate.DeflateIO(io.BytesIO(data[4:]), deflate.ZLIB).read()
        self.size, self.ascent, self.height, self.w, h, n = struct.unpack_from("<6H", raw, 0)
        self.glyphs = g = {}
        at = 12
        for _ in range(n):
            code, x, y, w, gh, adv, left, top = struct.unpack_from("<IHHHHHbb", raw, at)
            g[chr(code)] = (x, y, w, gh, left, top, adv)
            at += 16
        self.pixels = memoryview(raw)[at:]
        self.missing = g.get("□") or g["?"]


def _atlas(family, bold, size):
    key = (family, bold, size)
    a = _atlases.get(key)
    if a is None:
        if len(_atlases) > 24:                         # each is 100-300 KB: only what pages use now
            _atlases.clear()
            _fonts.clear()
        a = _atlases[key] = Atlas("%s/%s%s-%d.pkw" % (DIR, family, "-bold" if bold else "", size))
    return a


# invisible characters: joiners, soft hyphens, emoji variation marks
_NOTHING = (0, 0, 0, 0, 0, 0, 0)
_ZERO = "\xad\u200b\u200c\u200d\u2060\ufeff\ufe0e\ufe0f\u200e\u200f"
_LIKE = {"\u2002": " ", "\u2003": " ", "\u2009": " ", "\u202f": " ", "\u200a": " ", "\u2007": " ", "ʻ": "‘", "ʼ": "’",
         "‣": "▸", "⁃": "-", "﹘": "–", "◉": "●", "∙": "·", "⋅": "·", "❯": "›", "❮": "‹", "〉": "›", "🔍": "⌕"}


class WebFont:
    def __init__(self, family, size, bold, italic, spacing):
        sizes = SIZES[family]
        best = sizes[0]
        for s in sizes:
            if abs(s - size) < abs(best - size):
                best = s
        self.a = a = _atlas(family, bold, best)
        self.size, self.bold, self.italic, self.spacing = size, bold, italic, spacing * 64
        self.ascent, self.height = a.ascent, a.height
        self.glyphs = a.glyphs
        self._w = {}
        self.space = self.width(" ")

    def glyph(self, ch):
        g = self.glyphs.get(ch)
        if g is None:
            if ch in _ZERO:
                g = _NOTHING
            else:
                g = self.glyphs.get(_LIKE.get(ch, ch)) or self.a.missing
            self.glyphs[ch] = g
        return g

    def _measure(self, s):
        g, total = self.glyphs, 0
        for ch in s:
            v = g.get(ch) or self.glyph(ch)
            total += v[6]
        return total + self.spacing * len(s)

    def width(self, s):
        w = self._w.get(s)
        if w is None:
            if len(self._w) > 3000:
                self._w.clear()
            w = self._w[s] = (self._measure(s) + 32) >> 6
        return w

    def width_now(self, s):
        """The same, not remembered (pieces of a long word or of a selection)."""
        return (self._measure(s) + 32) >> 6

    size_of = width

    def render(self, s, color):
        a = self.a
        slant = self.height // 5 if self.italic else 0
        w, h = max(1, self.width_now(s) + 2 + slant), a.height
        surf = Surface((w, h), SRCALPHA)
        c = pixel(color)
        r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
        buf, pix, aw, glyphs, gap = surf._buf, a.pixels, a.w, self.glyphs, self.spacing
        put = _pgfont._put
        x = 32
        if slant:                                      # each glyph in bands, moved right the higher they are
            asc = a.ascent
            for ch in s:
                gx, gy, gw, gh, left, top, adv = glyphs.get(ch) or self.glyph(ch)
                if gw:
                    y = 0
                    while y < gh:
                        n = min(5 - (top + y) % 5, gh - y)
                        put(buf, w, h, (x >> 6) + left + (asc - top - y - n) // 5, top + y, pix, aw, gx, gy + y, gw, n, b, g, r)
                        y += n
                x += adv + gap
            return surf
        for ch in s:
            gx, gy, gw, gh, left, top, adv = glyphs.get(ch) or self.glyph(ch)
            if gw:
                put(buf, w, h, (x >> 6) + left, top, pix, aw, gx, gy, gw, gh, b, g, r)
            x += adv + gap
        return surf


_SERIF = ("georgia", "times", "garamond", "cambria", "palatino", "libertine", "merriweather", "playfair", "lora",
          "baskerville", "charter", "didot", "constantia")
_MONO = ("mono", "courier", "consol", "menlo", "code", "fixed")
_SANS = ("sans", "arial", "helvetica", "system-ui", "-apple", "blinkmac", "segoe", "roboto", "verdana", "tahoma",
         "ubuntu", "cantarell", "inter", "trebuchet", "ui-rounded", "open", "lato")


def family(names):
    """What a font-family list means here: 'sans', 'serif' or 'mono'."""
    if not names:
        return "serif"                                 # a page that says nothing: like every browser
    f = _families.get(names)
    if f is None:
        f = "sans"                                     # only web fonts we do not have: nearly always sans
        for n in names.lower().split(","):
            n = n.strip(" \"'")
            if any(k in n for k in _MONO):
                f = "mono"
                break
            if any(k in n for k in _SANS):
                break
            if n in ("serif", "ui-serif") or any(k in n for k in _SERIF):
                f = "serif"
                break
        _families[names] = f
    return f


def get(names, size, bold=False, italic=False, spacing=0):
    key = (names, size, bold, italic, spacing)
    f = _fonts.get(key)
    if f is None:
        if len(_fonts) > 200:
            _fonts.clear()
        f = _fonts[key] = WebFont(family(names), size, bool(bold), bool(italic), spacing)
    return f
