# Text at any size, with real italics, for the office apps.
#
# The system fonts are glyph images at seven sizes (pygame.font). A page has
# to be drawn at any zoom, so here each glyph is made from the nearest larger
# image, averaging its pixels, and slanted for italics. Measuring uses the
# largest image (44 px), so a line breaks at the same word at every zoom, on
# the screen and in the PDF.
#
#   f = fonts.face("sans", True, False, 17)     family, bold, italic, pixels
#   f.width("hola")       f.render("hola", (0, 0, 0)) -> Surface
#   fonts.measure("hola", "sans", True, 12)     in points, wherever it is drawn
import json
import struct

SIZES = {"sans": (11, 13, 15, 18, 24, 32, 44), "mono": (13, 15)}
SCALE = 0.9                    # DejaVu is wide: at 90% its letters are as wide as Helvetica's
_adv = {}                      # (family, bold) -> {code: advance / size}


def _path(name):
    from office import files
    if files.exists("/share/fonts/" + name):
        return "/share/fonts/" + name
    here = __file__.replace("\\", "/").rsplit("/", 3)[0]       # on a PC (tests): pyos/share/fonts
    return here + "/share/fonts/" + name


def advances(family, bold):
    table = _adv.get((family, bold))
    if table is None:
        size = SIZES[family][-1]
        with open(_path("%s%s-%d.pkf" % (family, "-bold" if bold else "", size)), "rb") as f:
            n = struct.unpack("<I", f.read(8)[4:])[0]
            head = json.loads(f.read(n).decode())
        table = {}
        for k, v in head["glyphs"].items():
            table[chr(int(k))] = v[6] / size * SCALE
        table["\t"] = table[" "] * 4
        _adv[(family, bold)] = table
    return table


def measure(text, family, bold, size):
    a = advances(family, bold)
    try:
        return sum([a[ch] for ch in text]) * size
    except KeyError:
        q = a["?"]
        return sum([a.get(ch, q) for ch in text]) * size


try:
    import micropython

    @micropython.viper
    def _sample(src: ptr8, sw: int, gx: int, gy: int, gw: int, gh: int, dst: ptr8, dw: int, dh: int,
                x0: int, y0: int, step: int, slant: int):
        """dst pixel (x, y) = the mean of the source square whose corner is
        (x0 + x*step + slant*y, y0 + y*step). All in 1/256 of a source pixel."""
        area = (step * step) >> 8
        y = 0
        while y < dh:
            ya = y0 + y * step
            yb = ya + step
            x = 0
            while x < dw:
                xa = x0 + x * step + slant * y
                xb = xa + step
                total = 0
                j = ya >> 8
                while (j << 8) < yb:
                    if 0 <= j and j < gh:
                        ta = j << 8
                        tb = ta + 256
                        if ta < ya:
                            ta = ya
                        if tb > yb:
                            tb = yb
                        row = (gy + j) * sw + gx
                        part = 0
                        i = xa >> 8
                        while (i << 8) < xb:
                            if 0 <= i and i < gw:
                                la = i << 8
                                lb = la + 256
                                if la < xa:
                                    la = xa
                                if lb > xb:
                                    lb = xb
                                part += src[row + i] * (lb - la)
                            i += 1
                        total += (part >> 4) * (tb - ta) >> 4
                    j += 1
                v = total // area
                dst[y * dw + x] = 255 if v > 255 else v
                x += 1
            y += 1

    @micropython.viper
    def _shrink(sp: ptr8, sw: int, sh: int, dp: ptr8, dw: int, dh: int):
        """Scale a 32-bit picture averaging the source pixels under each new one."""
        y = 0
        while y < dh:
            ya = y * sh // dh
            yb = (y + 1) * sh // dh
            if yb <= ya:
                yb = ya + 1
            x = 0
            while x < dw:
                xa = x * sw // dw
                xb = (x + 1) * sw // dw
                if xb <= xa:
                    xb = xa + 1
                b = 0
                g = 0
                r = 0
                a = 0
                j = ya
                while j < yb:
                    o = (j * sw + xa) * 4
                    i = xa
                    while i < xb:
                        k = int(sp[o + 3])
                        b += sp[o] * k
                        g += sp[o + 1] * k
                        r += sp[o + 2] * k
                        a += k
                        o += 4
                        i += 1
                    j += 1
                o = (y * dw + x) * 4
                if a:
                    dp[o] = b // a
                    dp[o + 1] = g // a
                    dp[o + 2] = r // a
                    dp[o + 3] = a // ((yb - ya) * (xb - xa))
                x += 1
            y += 1
except (ImportError, AttributeError, SyntaxError, NameError):
    _sample = _shrink = None                    # on a PC only measuring is needed


def shrink(surface, w, h):
    """surface at another size, without the jagged edges of transform.scale."""
    import pygame
    w, h = max(1, int(w)), max(1, int(h))
    sw, sh = surface.get_size()
    if (w, h) == (sw, sh):
        return surface
    if w > sw or h > sh or sw * sh // max(1, w * h) > 60:
        if w > sw or h > sh:
            return pygame.transform.scale(surface, (w, h))
        k = 1                                   # a huge photo: first a quick cut to four times the size
        while sw // (k + 1) >= w * 4 and sh // (k + 1) >= h * 4:
            k += 1
        if k > 1:
            surface = pygame.transform.scale(surface, (sw // k, sh // k))
            sw, sh = surface.get_size()
    out = pygame.Surface((w, h), surface.get_flags())
    _shrink(surface._buf, sw, sh, out._buf, w, h)
    return out


class Face:
    def __init__(self, family, bold, italic, px):
        from pygame import font
        self.px, self.italic = px, italic
        sizes = SIZES[family]
        best = sizes[-1]
        for s in sizes:
            if s >= px:
                best = s
                break
        self.src = font._atlas(family, bold, best)
        self.k = px / best
        self.exact = best == px and not italic
        self.ascent = int(self.src.ascent * self.k + 0.5)
        self.height = max(1, int(self.src.height * self.k + 0.999))
        self.adv = {}
        for ch, a in advances(family, bold).items():
            self.adv[ch] = a * px / SCALE
        self.glyphs = {}

    def width(self, text):
        a = self.adv
        q = a["?"]
        return sum([a.get(ch, q) for ch in text])

    def glyph(self, ch):
        g = self.glyphs.get(ch)
        if g is None:
            gx, gy, gw, gh, left, top, _ = self.src.glyph(ch)
            if not gw:
                g = (None, 0, 0, 0, 0)
            elif self.exact:
                g = (self.src.pixels, gw, gh, left, top, gx, gy, self.src.w)
            else:
                k = self.k
                step = max(1, int(256 / k + 0.5))
                base = self.src.ascent
                y0 = int((top - base) * k + 1000) - 1000 - 1
                y1 = int((top + gh - base) * k + 1000) - 1000 + 2
                lean = 0.21 if self.italic else 0
                x0 = int((left + lean * (base - top - gh)) * k + 1000) - 1000 - 1
                x1 = int((left + gw + lean * (base - top)) * k + 1000) - 1000 + 2
                w, h = x1 - x0, y1 - y0
                buf = bytearray(w * h)
                slant = int(lean * step + 0.5)
                sx = x0 * step - left * 256 + (slant * y0)
                sy = y0 * step + (base - top) * 256
                _sample(self.src.pixels, self.src.w, gx, gy, gw, gh, buf, w, h, sx, sy, step, slant)
                g = (buf, w, h, x0, self.ascent + y0, 0, 0, w)
            self.glyphs[ch] = g
        return g

    def render(self, text, color):
        """(surface, x offset): italic letters can start before their origin."""
        import pygame
        from pygame.font import _put
        pad = 2 + (self.px // 4 if self.italic else self.px // 12)
        w, h = int(self.width(text)) + 2 * pad + 1, self.height + 1
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        r, g, b = color[0], color[1], color[2]
        buf, x, adv = surf._buf, pad + 0.5, self.adv
        q = adv["?"]
        for ch in text:
            gl = self.glyph(ch)
            if gl[0] is not None:
                pix, gw, gh, left, top, gx, gy, aw = gl
                _put(buf, w, h, int(x) + left, top, pix, aw, gx, gy, gw, gh, b, g, r)
            x += adv.get(ch, q)
        return surf, pad


_faces = {}
_words = {}


def face(family, bold, italic, px):
    px = max(5, int(px + 0.5))
    key = (family, bool(bold), bool(italic), px)
    f = _faces.get(key)
    if f is None:
        if len(_faces) > 60:
            _faces.clear()
            _words.clear()
        f = _faces[key] = Face(*key)
    return f


def draw(surf, text, x, base, f, color):
    """Draw text with its baseline at y = base."""
    key = (text, id(f), color)
    hit = _words.get(key)
    if hit is None:
        if len(_words) > 2500:
            _words.clear()
        hit = _words[key] = f.render(text, color)
    surf.blit(hit[0], (int(x + 0.5) - hit[1], int(base + 0.5) - f.ascent))
