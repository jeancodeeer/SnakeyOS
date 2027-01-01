# The wallpapers of SnakeyOS: painted by Python for the exact size of the screen,
# with no image files (only the classic one is a picture).
#
#   names()                 what there is, in order; the index is the setting "wallpaper"
#   paint(index, (w, h))    a Surface
#   thumb(index, (w, h))    a small one, cached (for choosing in Settings)
#
# Number 0 follows the theme: "Serpiente" by day in the light theme, by night in the dark one.
import math
import micropython
from kernel import arch
import pygame
from desktop import theme as T

BIAS = 1 << 20              # curve heights travel as unsigned: y * 256 + BIAS


@arch.pixels("wiiwii")
@micropython.viper
def _sky(px: ptr32, w: int, h: int, stops: ptr32, n: int, slope: int):
    """A gradient through n colours (each 0xRRGGBB, evenly spaced), dithered so it has no
    bands. slope tilts it: 256 is as much across as down."""
    span = h * 256 + w * slope
    for y in range(h):
        o = y * w
        for x in range(w):
            t = (((y << 8) + x * slope) * ((n - 1) << 4)) // (span >> 8)
            i = t >> 12
            if i > n - 2:
                i = n - 2
            f = t - (i << 12)
            a = int(stops[i])
            b = int(stops[i + 1])
            d = ((x * 7 + y * 13 + ((x ^ y) & 3) * 5) & 15) << 8       # 0..15/16 of a step
            r = ((a >> 16) & 255) * (4096 - f) + ((b >> 16) & 255) * f + d
            g = ((a >> 8) & 255) * (4096 - f) + ((b >> 8) & 255) * f + d
            u = (a & 255) * (4096 - f) + (b & 255) * f + d
            px[o + x] = 0xFF000000 | ((r >> 12) << 16) | ((g >> 12) << 8) | (u >> 12)


@arch.pixels("wiiiiiii")
@micropython.viper
def _glow(px: ptr32, w: int, h: int, cx: int, cy: int, rad: int, color: int, power: int):
    """A soft light: mixes `color` around (cx, cy), power/256 at the centre."""
    r2 = rad * rad
    y0 = cy - rad if cy > rad else 0
    y1 = cy + rad if cy + rad < h else h
    x0 = cx - rad if cx > rad else 0
    x1 = cx + rad if cx + rad < w else w
    cr = (color >> 16) & 255
    cg = (color >> 8) & 255
    cb = color & 255
    for y in range(y0, y1):
        dy = (y - cy) * (y - cy)
        for x in range(x0, x1):
            q = r2 - dy - (x - cx) * (x - cx)
            if q > 0:
                k = (q << 11) // r2
                k = ((k * k) >> 11) * power                            # 0 .. 2048 * power
                d = ((x * 7 + y * 13 + ((x ^ y) & 3) * 5) & 15) << 15
                p = int(px[y * w + x])
                r = (p >> 16) & 255
                g = (p >> 8) & 255
                b = p & 255
                r = (((r << 19) + (cr - r) * k + d)) >> 19
                g = (((g << 19) + (cg - g) * k + d)) >> 19
                b = (((b << 19) + (cb - b) * k + d)) >> 19
                px[y * w + x] = 0xFF000000 | (r << 16) | (g << 8) | b


@arch.pixels("wiiwwwwii")
@micropython.viper
def _ribbon(px: ptr32, w: int, h: int, top: ptr32, bot: ptr32, light: ptr32, along: ptr32, size: int, shade: int):
    """The body of the snake between two curves. light: 256 colours across it; along: how far
    each column is along the body; size: of a scale (0 = smooth); shade: of its shadow, in pixels."""
    for x in range(w):
        y0 = int(top[x]) - 1048576
        y1 = int(bot[x]) - 1048576
        if y1 <= y0:
            continue
        a = y0 >> 8
        z = y1 >> 8
        # the shadow it throws under itself
        for y in range(z, z + shade):
            if y >= 0 and y < h:
                k = shade - (y - z)
                k = 256 - (k * k * 84) // (shade * shade)
                p = int(px[y * w + x])
                px[y * w + x] = 0xFF000000 | ((((p >> 16) & 255) * k >> 8) << 16) | \
                    ((((p >> 8) & 255) * k >> 8) << 8) | ((p & 255) * k >> 8)
        s = int(along[x])
        wide = y1 - y0
        for y in range(a, z + 1):
            if y < 0 or y >= h:
                continue
            v = ((y << 8) + 128 - y0)
            u = (v << 8) // wide
            if u < 0:
                u = 0
            if u > 255:
                u = 255
            c = int(light[u])
            r = (c >> 16) & 255
            g = (c >> 8) & 255
            b = c & 255
            if size > 0:
                # rows of round scales, each lying over the next like roof tiles
                row = v // (size << 7)
                best = 0
                for k in range(2):
                    q = row - k
                    e = s + (size << 7 if (q & 1) != 0 else 0)
                    ex = (e % (size << 8)) - (size << 7)
                    ey = v - q * (size << 7)
                    d = ((ex >> 4) * (ex >> 4) + (ey >> 4) * (ey >> 4)) // (size * size)
                    if d < 72:                                         # (size * 0.53 * 16) ** 2 / size ** 2
                        best = d
                        break
                    best = 72
                m = 0
                if best > 50:
                    m = (best - 50)
                    if m > 22:
                        m = 22
                    m = 0 - m
                else:
                    m = (50 - best) >> 2
                m = 256 + m * 2
                r = (r * m) >> 8
                g = (g * m) >> 8
                b = (b * m) >> 8
                if r > 255:
                    r = 255
                if g > 255:
                    g = 255
                if b > 255:
                    b = 255
            f = 256
            if y == a:
                f = 256 - (y0 & 255)
            elif y == z:
                f = y1 & 255
            if f < 256:
                p = int(px[y * w + x])
                r = (((p >> 16) & 255) * (256 - f) + r * f) >> 8
                g = (((p >> 8) & 255) * (256 - f) + g * f) >> 8
                b = ((p & 255) * (256 - f) + b * f) >> 8
            px[y * w + x] = 0xFF000000 | (r << 16) | (g << 8) | b


@arch.pixels("wiiii")
@micropython.viper
def _stars(px: ptr32, w: int, h: int, count: int, seed: int):
    for k in range(count):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        x = ((seed >> 7) ^ (k * 7919)) % w
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        y = ((seed >> 7) ^ (k * 104729)) % h
        y = (y * y) // h                                               # more of them high up
        q = 60 + ((seed >> 4) & 127)
        p = int(px[y * w + x])
        r = (p >> 16) & 255
        g = (p >> 8) & 255
        b = p & 255
        px[y * w + x] = 0xFF000000 | ((r + ((255 - r) * q >> 8)) << 16) | ((g + ((255 - g) * q >> 8)) << 8) | \
            (b + ((255 - b) * q >> 8))


def _u32(values):
    from array import array
    return array("I", values)


def _hex(c):
    return (c[0] << 16) | (c[1] << 8) | c[2]


def _across(*stops):
    """256 colours through the stops [(position 0-1, colour), ...]: the light on a round body."""
    out = []
    j = 0
    for i in range(256):
        t = i / 255
        while j < len(stops) - 2 and t > stops[j + 1][0]:
            j += 1
        (p, a), (q, b) = stops[j], stops[j + 1]
        f = min(1.0, max(0.0, (t - p) / (q - p)))
        f = f * f * (3 - 2 * f)
        out.append(_hex(tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))))
    return _u32(out)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _body(s, mid, thick, colors, scale=0, shade=0, hill=False):
    """Paint a band. mid(t) and thick(t) give its centre and width as shares of the height,
    for t = 0..1 across the screen; colors: (light, main, dark)."""
    w, h = s.get_size()
    top, bot, along = [], [], []
    far, last = 0.0, 2 * mid(0) * h - mid(1 / (w - 1)) * h
    for x in range(w):
        t = x / (w - 1)
        c, k = mid(t) * h, thick(t) * h
        long = math.sqrt(1 + (c - last) ** 2)
        far += long
        last = c
        if not hill:
            k *= long                                                  # as wide where it climbs
        top.append(max(0, int((c - k / 2) * 256) + BIAS))
        bot.append(max(0, int((c + k / 2) * 256) + BIAS))
        along.append(int(far * 256))
    light, main, dark = colors
    band = _across((0, _mix(main, light, .35)), (.2, light), (.55, main), (1, dark))
    _ribbon(s._buf, w, h, _u32(top), _u32(bot), band, _u32(along), int(scale * h), int(shade * h))


def _hill(s, line, light, main):
    """Everything under a curve."""
    _body(s, lambda t: line(t) + .3, _flat(.6), (light, main, main), hill=True)


def _back(s, colors, slope=60):
    w, h = s.get_size()
    _sky(s._buf, w, h, _u32([_hex(c) for c in colors]), len(colors), slope)


def _light(s, x, y, r, color, power):
    w, h = s.get_size()
    _glow(s._buf, w, h, int(x * w), int(y * h), int(r * h), _hex(color), int(power * 256))


def _wave(base, *parts):
    """A curve: base height plus sines (height, turns across the screen, phase)."""
    def f(t):
        y = base
        for a, k, p in parts:
            y += a * math.sin(2 * math.pi * (k * t + p))
        return y
    return f


def _flat(k):
    return lambda t: k


# ---- the pictures ----

def serpiente(s, night=False):
    if night:
        _back(s, ((9, 14, 30), (15, 28, 58), (24, 44, 84)))
        _light(s, .82, .1, .9, (48, 92, 170), .55)
        gold = ((214, 164, 58), (166, 116, 30), (74, 48, 18))
        blue = ((62, 118, 200), (28, 66, 134), (12, 26, 62))
        deep = ((36, 66, 120), (20, 40, 82), (12, 22, 48))
    else:
        _back(s, ((40, 92, 180), (86, 150, 222), (178, 214, 244)))
        _light(s, .85, .05, 1.0, (222, 238, 252), .7)
        _light(s, .1, .2, .8, (30, 70, 160), .5)
        gold = ((255, 226, 120), (250, 190, 52), (204, 128, 24))
        blue = ((104, 170, 240), (44, 108, 200), (22, 60, 132))
        deep = ((120, 176, 236), (84, 144, 218), (52, 106, 184))
    _body(s, _wave(.50, (.17, .85, .52), (.03, 2.1, .1)), lambda t: .20 + .05 * t, deep, 0, .10)
    _body(s, _wave(.72, (.20, .95, .02), (.02, 2.3, .4)), lambda t: .15 + .07 * t, gold, .052, .12)
    _body(s, _wave(.86, (.17, .80, .62), (.02, 1.7, .2)), lambda t: .34 - .08 * t, blue, .068, .12)


def dunas(s):
    _back(s, ((250, 196, 150), (253, 220, 180), (255, 240, 214)), 0)
    _light(s, .7, .34, .55, (255, 250, 232), .85)
    _light(s, .7, .34, .10, (255, 255, 250), 1)
    for base, amp, k, p, light, main in (
            (.52, .035, 1.1, .1, (246, 190, 148), (238, 170, 130)),
            (.62, .05, .9, .55, (238, 158, 112), (222, 134, 96)),
            (.75, .07, .75, .05, (220, 122, 82), (192, 94, 70)),
            (.90, .08, .8, .45, (176, 78, 64), (126, 50, 56))):
        c = _wave(base, (amp, k, p), (amp * .25, k * 2.3, p * 3))
        _hill(s, c, light, main)


def bosque(s):
    _back(s, ((196, 226, 216), (222, 240, 224), (248, 250, 232)), 0)
    _light(s, .28, .22, .7, (255, 252, 226), .8)
    for base, amp, k, p, light, main in (
            (.44, .06, 1.3, .2, (166, 208, 192), (150, 198, 180)),
            (.56, .07, 1.0, .7, (112, 172, 150), (92, 154, 132)),
            (.70, .06, 1.2, .35, (62, 130, 108), (46, 110, 92)),
            (.86, .06, .9, .85, (30, 88, 74), (16, 58, 54))):
        c = _wave(base, (amp, k, p), (amp * .3, k * 3.1, p * 2), (amp * .09, k * 11, p))
        _hill(s, c, light, main)


def papel(s):
    _back(s, ((240, 243, 249), (232, 238, 247), (246, 241, 230)))
    _light(s, .15, .15, .8, (206, 224, 250), .8)
    _light(s, .9, .9, .9, (255, 228, 160), .7)
    white = ((255, 255, 255), (240, 244, 251), (214, 223, 238))
    _body(s, _wave(.40, (.16, .8, .6)), _flat(.16), white, 0, .07)
    _body(s, _wave(.66, (.18, .9, .05)), _flat(.20), white, .05, .08)


def escamas(s):
    _back(s, ((13, 17, 28), (17, 24, 40)))
    skin = ((40, 78, 136), (24, 48, 92), (9, 16, 34))
    _body(s, _wave(.5, (.10, .6, .1)), _flat(1.5), skin, .13, 0)
    _light(s, .8, .1, .9, (60, 140, 230), .35)


def aurora(s):
    w, h = s.get_size()
    _back(s, ((7, 10, 28), (12, 26, 54), (18, 54, 74)), 0)
    _stars(s._buf, w, h, w * h // 3200, 7)
    low = pygame.Surface((max(8, w // 8), max(8, h // 8)))
    from desktop import soft
    small = soft.shrink(s, *low.get_size(), 2)
    for mid, thick, c in ((_wave(.36, (.10, .9, .1), (.03, 2.4, .3)), .20, (64, 226, 170)),
                          (_wave(.30, (.12, .7, .6), (.03, 2.0, .1)), .13, (90, 140, 250)),
                          (_wave(.46, (.08, 1.1, .35)), .08, (170, 110, 240))):
        for i in range(0, 40):
            t = i / 39
            _light(small, t, mid(t), thick * 1.4, c, .16)
    soft.blur(small, 3)
    s.blit(soft.piece(small, (0, 0, w, h), (w, h)), (0, 0))
    _stars(s._buf, w, h, w * h // 4200, 11)
    for base, amp, p, main in ((.84, .05, .3, (12, 32, 48)), (.93, .05, .8, (6, 16, 28))):
        c = _wave(base, (amp, 1.0, p), (amp * .3, 2.7, p))
        _hill(s, c, main, main)


def noche(s):
    w, h = s.get_size()
    _back(s, ((14, 14, 36), (44, 32, 76), (120, 62, 98), (224, 128, 96)), 0)
    _stars(s._buf, w, h, w * h // 2600, 3)
    _light(s, .5, .80, .7, (255, 190, 120), .5)
    for base, amp, k, p, light, main in (
            (.70, .04, 1.2, .15, (104, 58, 98), (84, 46, 88)),
            (.79, .05, .9, .6, (62, 38, 78), (48, 30, 66)),
            (.90, .05, 1.0, .1, (30, 22, 50), (16, 13, 32))):
        c = _wave(base, (amp, k, p), (amp * .3, k * 2.6, p * 2))
        _hill(s, c, light, main)


def clasico(s):
    from imaging import load
    from desktop import soft
    with open("/share/images/snakeyos.jpg", "rb") as f:
        img = load(f.read())
    s.blit(soft.scale(img, s.get_size()), (0, 0))


SET = (
    ("Automático", lambda s: serpiente(s, getattr(T, "mode", "claro") != "claro")),
    ("Serpiente", serpiente), ("Serpiente de noche", lambda s: serpiente(s, True)),
    ("Papel", papel), ("Dunas", dunas), ("Bosque", bosque),
    ("Escamas", escamas), ("Aurora", aurora), ("Anochecer", noche), ("Clásico", clasico),
)

_thumbs = {}


def names():
    return [n for n, _ in SET]


def paint(index, size):
    small = arch.ARM and size[0] > 400                  # its Python is slower: fewer pixels, then smoothed
    s = pygame.Surface((size[0] // 3, size[1] // 3) if small else size)
    SET[index % len(SET)][1](s)
    if small:
        from desktop import soft
        return soft.piece(s, (0, 0) + tuple(size), size)
    return s


def thumb(index, size=(160, 100)):
    index %= len(SET)
    key = (index, tuple(size), getattr(T, "mode", "claro") if index == 0 else "")
    if key not in _thumbs:
        if len(_thumbs) > 24:
            _thumbs.clear()
        from desktop import soft
        big = paint(index, (size[0] * 2, size[1] * 2))                 # twice as big, averaged: smooth edges
        _thumbs[key] = soft.shrink(big, size[0], size[1])
    return _thumbs[key]
