"""SnakeyOS's own pygame on this PC, so the browser engine can be tried without
booting anything: the same Surface, fonts (.pkf atlases) and drawing code of
pyfs/lib/pygame, with the kernel's pixel primitives done here with numpy.

    python tools/browser_host.py page.html out.png [--width 928] [--height 700] [--scroll 0] [--full]

Tests do `import browser_host` before `import pygame`.
"""
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_FAKE = {}


def _array(buf, w):
    import numpy as np
    return np.frombuffer(memoryview(buf), dtype="<u4").reshape(-1, w) if w else None


def _gfx():
    import numpy as np
    g = types.ModuleType("_gfx")

    def fill(buf, w, h, x, y, rw, rh, c):
        x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + rw), min(h, y + rh)
        if x1 > x0 and y1 > y0:
            _array(buf, w)[y0:y1, x0:x1] = c

    def blit(dbuf, dw, dh, dx, dy, sbuf, sw, sh, sx, sy, cw, ch, flags, key, alpha):
        if sx < 0:
            cw += sx; dx -= sx; sx = 0
        if sy < 0:
            ch += sy; dy -= sy; sy = 0
        cw, ch = min(cw, sw - sx), min(ch, sh - sy)
        if dx < 0:
            cw += dx; sx -= dx; dx = 0
        if dy < 0:
            ch += dy; sy -= dy; dy = 0
        cw, ch = min(cw, dw - dx), min(ch, dh - dy)
        if cw <= 0 or ch <= 0:
            return
        d = _array(dbuf, dw)[dy:dy + ch, dx:dx + cw]
        s = _array(sbuf, sw)[sy:sy + ch, sx:sx + cw]
        if not flags:
            d[:] = s
            return
        a = (s >> 24).astype("u4") if flags & 2 else np.full(s.shape, 255, "u4")
        if flags & 4:
            a = a * alpha // 255
        if flags & 1:
            a = np.where((s & 0xFFFFFF) == key, 0, a)
        da = d >> 24
        out = np.zeros(s.shape, "u4")
        oa = a + da * (255 - a) // 255
        for sh_ in (0, 8, 16):
            sc, dc = (s >> sh_) & 255, (d >> sh_) & 255
            mixed = (sc * a + dc * (255 - a) * da // 255) // np.maximum(oa, 1)
            out |= np.minimum(mixed, 255).astype("u4") << sh_
        d[:] = np.where(a > 0, out | (oa << 24), d)

    def ellipse(buf, w, h, bx, by, ew, eh, c, width):
        if ew <= 0 or eh <= 0:
            return
        yy, xx = np.mgrid[0:eh, 0:ew]
        u, v = (xx + .5 - ew / 2) / (ew / 2), (yy + .5 - eh / 2) / (eh / 2)
        m = u * u + v * v <= 1
        if width > 0 and ew > 2 * width and eh > 2 * width:
            u, v = (xx + .5 - ew / 2) / (ew / 2 - width), (yy + .5 - eh / 2) / (eh / 2 - width)
            m &= u * u + v * v > 1
        x0, y0, x1, y1 = max(0, bx), max(0, by), min(w, bx + ew), min(h, by + eh)
        if x1 > x0 and y1 > y0:
            _array(buf, w)[y0:y1, x0:x1][m[y0 - by:y1 - by, x0 - bx:x1 - bx]] = c

    def line(buf, w, h, x0, y0, x1, y1, c, width=1):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        a = _array(buf, w)
        for i in range(n + 1):
            x, y = round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n)
            for k in range(width):
                o = k - (width - 1) // 2
                px, py = (x + o, y) if abs(y1 - y0) > abs(x1 - x0) else (x, y + o)
                if 0 <= px < w and 0 <= py < h:
                    a[py, px] = c

    def polygon(buf, w, h, pts, c):
        a = _array(buf, w)
        for y in range(max(0, min(p[1] for p in pts)), min(h - 1, max(p[1] for p in pts)) + 1):
            xs = []
            for (xa, ya), (xb, yb) in zip(pts, pts[1:] + pts[:1]):
                if ya != yb and (ya <= y < yb or yb <= y < ya):
                    xs.append(xa + (y - ya) * (xb - xa) // (yb - ya))
            xs.sort()
            for l, r in zip(xs[::2], xs[1::2]):
                a[y, max(0, l):min(w, r + 1)] = c

    def scale(sbuf, sw, sh, dbuf, dw, dh):
        if dw and dh:
            yy, xx = np.arange(dh) * sh // dh, np.arange(dw) * sw // dw
            _array(dbuf, dw)[:] = _array(sbuf, sw)[yy][:, xx]

    def flip(sbuf, w, h, dbuf, fx, fy):
        _array(dbuf, w)[:] = _array(sbuf, w)[::-1 if fy else 1, ::-1 if fx else 1]

    def get_at(buf, w, h, x, y):
        return int(_array(buf, w)[y, x])

    def set_at(buf, w, h, x, y, c):
        if 0 <= x < w and 0 <= y < h:
            _array(buf, w)[y, x] = c

    for k, v in list(locals().items()):
        if isinstance(v, types.FunctionType):
            setattr(g, k, v)
    return g


def _font_put(dst, dw, dh, dx, dy, src, sw, sx, sy, w, h, b, g, r):
    import numpy as np
    x0, y0, x1, y1 = max(0, dx), max(0, dy), min(dw, dx + w), min(dh, dy + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = np.frombuffer(src, "u1").reshape(-1, sw)[sy + y0 - dy:sy + y1 - dy, sx + x0 - dx:sx + x1 - dx].astype("u4")
    d = _array(dst, dw)[y0:y1, x0:x1]
    d[:] = np.where(s > (d >> 24), (s << 24) | (r << 16) | (g << 8) | b, d)


def _unrle(src, i, end, dst):
    o = 0
    while i < end:
        if src[i] == 0:
            o += src[i + 1]
            i += 2
        else:
            dst[o] = src[i]
            o += 1
            i += 1


def install():
    """Put the stand-ins for the kernel's modules in place."""
    if "_gfx" in sys.modules:
        return
    viper = types.ModuleType("micropython")
    viper.viper = viper.native = lambda f: f
    viper.const = lambda x: x
    arch = types.ModuleType("kernel.arch")
    arch.ARM = False
    arch.fast = lambda f, name: {"font_put": _font_put, "font_unrle": _unrle}.get(name, f)
    kernel = types.ModuleType("kernel")
    kernel.arch = arch
    kernel.__path__ = []
    sys.modules.update({"micropython": viper, "kernel": kernel, "kernel.arch": arch, "_gfx": _gfx(),
                        "_kernel": types.ModuleType("_kernel")})
    import builtins
    builtins.ptr8 = builtins.ptr32 = builtins.ptr16 = int
    if not hasattr(time, "ticks_ms"):
        time.ticks_ms = lambda: int(time.monotonic() * 1000)
        time.ticks_diff = lambda a, b: a - b
        time.ticks_add = lambda a, b: a + b
        time.sleep_ms = lambda ms: time.sleep(ms / 1000)
    import gc
    import traceback
    if not hasattr(gc, "mem_free"):
        gc.mem_free = lambda: 1 << 30
    if not hasattr(sys, "print_exception"):
        sys.print_exception = lambda e, f=None: traceback.print_exception(e, file=f)
    import zlib
    deflate = types.ModuleType("deflate")
    deflate.AUTO, deflate.RAW, deflate.ZLIB, deflate.GZIP = 0, 1, 2, 3

    class DeflateIO:
        def __init__(self, f, fmt=0, wbits=0):
            self.f, self.fmt = f, fmt

        def read(self, n=-1):
            return zlib.decompress(self.f.read(), {1: -15, 3: 31}.get(self.fmt, 47))
    deflate.DeflateIO = DeflateIO
    sys.modules["deflate"] = deflate
    # only pygame from pyfs/lib: its socket, ssl... must not hide this Python's own
    import importlib.util
    folder = ROOT / "pyfs" / "lib" / "pygame"
    pg = types.ModuleType("pygame")
    pg.__path__ = [str(folder)]
    sys.modules["pygame"] = pg
    from pygame import constants, surface, font, draw, transform, rect, color
    for m in (constants, color):
        for k in dir(m):
            if not k.startswith("_"):
                setattr(pg, k, getattr(m, k))
    pg.Surface, pg.Rect, pg.Color = surface.Surface, rect.Rect, color.Color
    pg.font, pg.draw, pg.transform, pg.surface = font, draw, transform, surface
    pg.init = lambda: None
    font.FONT_DIR = str(ROOT / "pyos" / "share" / "fonts")
    from pygame import image
    pg.image = image
    sys.path.insert(0, str(ROOT / "pyos" / "lib"))
    from browser import webfont
    webfont.DIR = str(ROOT / "pyos" / "share" / "fonts" / "web")


install()


def save(surf, path):
    from PIL import Image
    w, h = surf.get_size()
    Image.frombuffer("RGBA", (w, h), bytes(surf._buf), "raw", "BGRA", 0, 1).convert("RGB").save(path)


def open_page(url, width=928, height=700):
    """A finished Page (its scripts are not run): fetched with this PC's network."""
    from browser import page as P
    if "://" not in url:
        url = "file://" + str(Path(url).resolve())
    p = P.Page(url)
    p.width = width
    p.height = height
    p._run_scripts = lambda: None
    p._load(None, "GET")
    return p


def picture(p, height=700, scroll=0):
    import pygame
    s = pygame.Surface((p.width, height))
    p.paint(s, scroll, (0, 0, p.width, height))
    return s


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=928)
    ap.add_argument("--height", type=int, default=700)
    ap.add_argument("--scroll", type=int, default=0)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    t = time.time()
    p = open_page(a.page, a.width, a.height)
    print("%s: %d px high, %d things to draw, %.2f s %s" % (p.title, p.layout.height, len(p.layout.items),
                                                          time.time() - t, p.error or ""))
    save(picture(p, p.layout.height if a.full else a.height, a.scroll), a.out)


if __name__ == "__main__":
    main()
