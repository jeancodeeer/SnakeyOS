# Smooth pixels: the few loops the desktop needs that pygame does not have.
# Averaging a picture down, scaling it up without blocks, blurring, and round
# corners with soft edges. Everything here is Python (viper), and every result is
# cached by its caller (glass, ui, icons, wallpapers): nothing runs per frame.
import micropython
from kernel import arch
import _gfx
import pygame
from pygame.constants import SRCALPHA


@arch.pixels("wiiwiii")
@micropython.viper
def _shrink(src: ptr32, sw: int, sh: int, dst: ptr32, dw: int, dh: int, step: int):
    """Each destination pixel is the mean of the source pixels it covers
    (weighted by their alpha; `step` skips pixels of big pictures)."""
    for y in range(dh):
        y0 = y * sh // dh
        y1 = (y + 1) * sh // dh
        if y1 <= y0:
            y1 = y0 + 1
        for x in range(dw):
            x0 = x * sw // dw
            x1 = (x + 1) * sw // dw
            if x1 <= x0:
                x1 = x0 + 1
            a = r = g = b = n = 0
            j = y0
            while j < y1:
                o = j * sw
                i = x0
                while i < x1:
                    p = int(src[o + i])
                    k = (p >> 24) & 255
                    a += k
                    r += ((p >> 16) & 255) * k
                    g += ((p >> 8) & 255) * k
                    b += (p & 255) * k
                    n += 1
                    i += step
                j += step
            if a > 0:
                h = a >> 1
                dst[y * dw + x] = (((a + (n >> 1)) // n) << 24) | (((r + h) // a) << 16) | \
                    (((g + h) // a) << 8) | ((b + h) // a)
            else:
                dst[y * dw + x] = 0


@arch.pixels("wwiiiii")
@micropython.viper
def _tent(src: ptr32, dst: ptr32, w: int, h: int, stride: int, rows: int, line: int):
    """One 1-2-1 pass along lines of `w` pixels `stride` apart (opaque pixels)."""
    for j in range(rows):
        o = j * line
        for i in range(w):
            c = int(src[o + i * stride])
            l = int(src[o + (i - 1) * stride]) if i > 0 else c
            r = int(src[o + (i + 1) * stride]) if i < w - 1 else c
            rb = ((l & 0xFF00FF) + ((c & 0xFF00FF) << 1) + (r & 0xFF00FF) + 0x20002) >> 2
            g = ((l & 0xFF00) + ((c & 0xFF00) << 1) + (r & 0xFF00) + 0x200) >> 2
            dst[o + i * stride] = 0xFF000000 | (rb & 0xFF00FF) | (g & 0xFF00)


@arch.pixels("wiiwiiiiii")
@micropython.viper
def _grow(src: ptr32, sw: int, sh: int, dst: ptr32, dw: int, dh: int, x0: int, y0: int, fw: int, fh: int):
    """The dw x dh piece at (x0, y0) of `src` stretched to fw x fh, bilinear, opaque."""
    sx = (sw << 16) // fw
    sy = (sh << 16) // fh
    xm = (sw - 1) << 16
    ym = (sh - 1) << 16
    for y in range(dh):
        v = (y0 + y) * sy + (sy >> 1) - 32768
        if v < 0:
            v = 0
        if v > ym:
            v = ym
        t = v >> 16
        fy = (v >> 8) & 255
        ra = t * sw
        rb = ra + sw if t < sh - 1 else ra
        o = y * dw
        u = x0 * sx + (sx >> 1) - 32768
        for x in range(dw):
            c = u
            if c < 0:
                c = 0
            if c > xm:
                c = xm
            i = c >> 16
            fx = (c >> 8) & 255
            k = i + 1 if i < sw - 1 else i
            w11 = fx * fy
            w10 = (fx << 8) - w11
            w01 = (fy << 8) - w11
            w00 = 65536 - (fx << 8) - (fy << 8) + w11
            p = int(src[ra + i])
            q = int(src[ra + k])
            m = int(src[rb + i])
            n = int(src[rb + k])
            r = ((p >> 16) & 255) * w00 + ((q >> 16) & 255) * w10 + ((m >> 16) & 255) * w01 + ((n >> 16) & 255) * w11
            g = ((p >> 8) & 255) * w00 + ((q >> 8) & 255) * w10 + ((m >> 8) & 255) * w01 + ((n >> 8) & 255) * w11
            b = (p & 255) * w00 + (q & 255) * w10 + (m & 255) * w01 + (n & 255) * w11
            dst[o + x] = 0xFF000000 | ((r + 32768) & 0xFF0000) | (((g + 32768) >> 8) & 0xFF00) | ((b + 32768) >> 16)
            u += sx


@micropython.viper
def _quarter(dst: ptr8, r: int, size: int, off: int):
    """How much (0-255) of each pixel of a size x size corner lies inside a circle
    of radius r whose centre is (r + off, r + off): 64 samples a pixel."""
    c = (r + off) << 4
    lim = (r << 4) * (r << 4)
    for y in range(size):
        for x in range(size):
            n = 0
            for j in range(8):
                dy = c - (y << 4) - (j << 1) - 1
                if dy < 0:
                    dy = 0
                dy = dy * dy
                for i in range(8):
                    dx = c - (x << 4) - (i << 1) - 1
                    if dx < 0:
                        dx = 0
                    if dx * dx + dy <= lim:
                        n += 1
            dst[y * size + x] = (n * 255) >> 6


@arch.pixels("wiiibi")
@micropython.viper
def _trim(px: ptr32, w: int, h: int, r: int, cov: ptr8, which: int):
    """Multiply the alpha of the corners by `cov`. which: 1 = top, 2 = bottom, 3 = all."""
    for y in range(r):
        for x in range(r):
            k = int(cov[y * r + x])
            if k == 255:
                continue
            for side in range(4):
                if ((which >> (side >> 1)) & 1) == 0:
                    continue
                yy = y if side < 2 else h - 1 - y
                xx = x if (side & 1) == 0 else w - 1 - x
                o = yy * w + xx
                p = int(px[o])
                a = (((p >> 24) & 255) * k + 127) // 255
                px[o] = (a << 24) | (p & 0xFFFFFF)


@arch.pixels("wiiibbi")
@micropython.viper
def _ring(px: ptr32, w: int, h: int, r: int, out: ptr8, inn: ptr8, color: int):
    """Mix `color` (its alpha too) into the corners, where the outline passes."""
    for y in range(r):
        for x in range(r):
            k = int(out[y * r + x]) - int(inn[y * r + x])
            if k <= 0:
                continue
            for side in range(4):
                yy = y if side < 2 else h - 1 - y
                xx = x if (side & 1) == 0 else w - 1 - x
                o = yy * w + xx
                p = int(px[o])
                v = 0
                for s in range(0, 32, 8):
                    a = (p >> s) & 255
                    b = (color >> s) & 255
                    v |= ((a * (255 - k) + b * k + 127) // 255) << s
                px[o] = v


@arch.pixels("wiiiiwibi")
@micropython.viper
def _keep(scr: ptr32, sw: int, sh: int, x0: int, y0: int, dst: ptr32, r: int, cov: ptr8, right: int):
    """Copy the r x r pixels at (x0, y0), opaque where a round bottom corner leaves them bare."""
    for y in range(r):
        for x in range(r):
            sx = x0 + x
            sy = y0 + y
            v = 0
            if sx >= 0 and sx < sw and sy >= 0 and sy < sh:
                k = int(cov[(r - 1 - y) * r + (r - 1 - x if right != 0 else x)])
                v = ((255 - k) << 24) | (int(scr[sy * sw + sx]) & 0xFFFFFF)
            dst[y * r + x] = v


_quarters = {}


def quarter(r, size=None, off=0):
    """The coverage of a round top-left corner of radius r, size x size bytes."""
    size = size or r
    key = (r, size, off)
    q = _quarters.get(key)
    if q is None:
        if len(_quarters) > 60:
            _quarters.clear()
        q = bytearray(size * size)
        _quarter(q, r, size, off)
        _quarters[key] = q
    return q


def shrink(surf, w, h, step=1):
    w, h = max(1, int(w)), max(1, int(h))
    out = pygame.Surface((w, h), surf._flags)
    if arch.ARM and not surf._flags:                  # no native Python there: the kernel's version
        _gfx.smooth(surf._buf, surf._w, surf._h, out._buf, w, h, 0)
        return out
    _shrink(surf._buf, surf._w, surf._h, out._buf, w, h, step)
    return out


def scale(surf, size):
    """Like pygame.transform.scale, but smooth: averages when smaller, blends when bigger.
    Transparent pictures are only smoothed when they shrink."""
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    sw, sh = surf.get_size()
    if (w, h) == (sw, sh):
        return surf
    if surf._flags or (w <= sw // 2 and h <= sh // 2):
        if w <= sw and h <= sh:
            return shrink(surf, w, h)
        return pygame.transform.scale(surf, (w, h))
    return piece(surf, (0, 0, w, h), (w, h))


def piece(low, rect, full):
    """The part `rect` of the picture `low` stretched to the size `full`."""
    x, y, w, h = rect
    out = pygame.Surface((w, h))
    if arch.ARM and (x, y, w, h) == (0, 0) + tuple(full):
        _gfx.smooth(low._buf, low._w, low._h, out._buf, w, h, 0)
        return out
    _grow(low._buf, low._w, low._h, out._buf, w, h, x, y, full[0], full[1])
    return out


def blur(surf, passes=2):
    """Soften an opaque picture in place."""
    w, h = surf.get_size()
    tmp = bytearray(len(surf._buf))
    for _ in range(passes):
        _tent(surf._buf, tmp, w, h, 1, h, w)
        _tent(tmp, surf._buf, h, w, w, w, 1)
    return surf


def over(top, under):
    """The RGBA colour of `top` laid on `under`."""
    ta = (top[3] if len(top) > 3 else 255) / 255
    ua = (under[3] if len(under) > 3 else 255) / 255
    a = ta + ua * (1 - ta)
    if a <= 0:
        return (0, 0, 0, 0)
    return tuple(int((top[i] * ta + under[i] * ua * (1 - ta)) / a + 0.5) for i in range(3)) + (int(a * 255 + 0.5),)


def _pixel(c):
    return ((c[3] if len(c) > 3 else 255) << 24) | (c[0] << 16) | (c[1] << 8) | c[2]


def finish(surf, r, rim=None, which=3):
    """Give a filled SRCALPHA surface a 1-pixel outline and round corners with soft edges."""
    w, h = surf.get_size()
    r = min(r, w // 2, h // 2)
    if rim is not None:
        surf.fill(rim, (0, 0, w, 1))
        surf.fill(rim, (0, h - 1, w, 1))
        surf.fill(rim, (0, 0, 1, h))
        surf.fill(rim, (w - 1, 0, 1, h))
        if r > 1:
            _ring(surf._buf, w, h, r, quarter(r), quarter(r - 1, r, 1), _pixel(rim))
    if r > 0:
        _trim(surf._buf, w, h, r, quarter(r), which)
    return surf


def tile(w, h, r, fill, rim=None, bottom=None, which=3):
    """A rounded rectangle on its own surface: a flat fill or a vertical gradient."""
    w, h = max(1, int(w)), max(1, int(h))
    s = pygame.Surface((w, h), SRCALPHA)
    if bottom is None or bottom == fill:
        s.fill(fill if fill is not None else (0, 0, 0, 0))
    else:
        a = fill if len(fill) > 3 else tuple(fill) + (255,)
        b = bottom if len(bottom) > 3 else tuple(bottom) + (255,)
        for y in range(h):
            t = y / h
            s.fill(tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(4)), (0, y, w, 1))
    return finish(s, r, rim, which)


@arch.pixels("wiiiib")
@micropython.viper
def _shade(px: ptr32, w: int, h: int, cr: int, pad: int, lut: ptr8):
    """Black with the alpha lut[distance] around a rounded rectangle of corner radius cr
    that lies pad pixels inside the picture. Its inside stays empty (a window covers it)."""
    x0 = pad + cr
    x1 = w - 1 - pad - cr
    y0 = pad + cr
    y1 = h - 1 - pad - cr
    lim = cr + pad
    for y in range(h):
        dy = y0 - y
        if y - y1 > dy:
            dy = y - y1
        if dy < 0:
            dy = 0
        x = 0
        while x < w:
            dx = x0 - x
            if x - x1 > dx:
                dx = x - x1
            if dx < 0:
                dx = 0
            if dx == 0 and dy <= cr - 10:         # deep inside: the window always covers it
                x = x1 + 1
                continue
            q = (dx * dx + dy * dy) << 4          # distance in quarter pixels, squared
            d = 0
            b = 1 << 12
            while b:
                if (d + b) * (d + b) <= q:
                    d += b
                b >>= 1
            d -= cr << 2
            if d < 0:
                d = 0
            if d < pad << 2:
                px[y * w + x] = int(lut[d]) << 24
            x += 1


def shade(w, h, radius, pad, strength):
    """A soft shadow for a w x h rounded rectangle: (w + 2 pad) x (h + 2 pad)."""
    s = pygame.Surface((w + 2 * pad, h + 2 * pad), SRCALPHA)
    s.fill((0, 0, 0, 0))
    n = pad * 4
    lut = bytearray(int(strength * (1 - i / n) * (1 - i / n) + 0.5) for i in range(n))
    r = min(radius, w // 2, h // 2)
    _shade(s._buf, w + 2 * pad, h + 2 * pad, r, pad, lut)
    return s


def keep_corner(scr, x, y, r, right, out=None):
    """What is on the screen under a round bottom corner, ready to be blitted back over it."""
    if out is None or out._w != r:
        out = pygame.Surface((r, r), SRCALPHA)
    _keep(scr._buf, scr._w, scr._h, x, y, out._buf, r, quarter(r), 1 if right else 0)
    return out


_rings = {}


def corner_ring(r, color):
    """The outline of the two bottom corners of radius r: (left, right) surfaces."""
    key = (r, color)
    pair = _rings.get(key)
    if pair is None:
        whole = pygame.Surface((2 * r, 2 * r), SRCALPHA)
        whole.fill(tuple(color[:3]) + (0,))
        _ring(whole._buf, 2 * r, 2 * r, r, quarter(r), quarter(r - 1, r, 1), _pixel(color[:3]))
        pair = []
        for x in (0, r):
            s = pygame.Surface((r, r), SRCALPHA)
            s.fill((0, 0, 0, 0))
            s.blit(whole, (0, 0), (x, r, r, r))
            pair.append(s)
        if len(_rings) > 8:
            _rings.clear()
        _rings[key] = pair
    return pair


def disc(radius, color, rim=None):
    """A smooth filled circle of 2 * radius pixels."""
    d = 2 * radius
    return tile(d, d, radius, tuple(color) if len(color) > 3 else tuple(color) + (255,), rim)
