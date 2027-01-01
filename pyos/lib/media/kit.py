# What the media apps and the games share: smooth icons drawn in code, icon
# buttons, sliders, tabs, and the file that remembers the best scores.
#
#   kit.icon(surf, "play", cx, cy, 16, T.TEXT)
#   kit.Btn(rect, icon="play", label="", on_click=fn, primary=False, active=lambda: x)
#   kit.Slider(rect, get, set, done=None)          get() and set(v) use 0.0 .. 1.0
#   kit.Tabs(rect, ("Uno", "Dos"), get, set)
#   kit.best("snake"); kit.record("snake", 120)    True when it is a new record
import json
import math
import time
import micropython
from kernel import arch
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui


def sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def dark():
    return sum(T.WIN_BG) < 380


# ---- smooth shapes: drawn a few times bigger, then averaged ----

@arch.pixels("wiwiii")
@micropython.viper
def _shrink(src: ptr32, sw: int, dst: ptr32, w: int, h: int, k: int):
    kk = k * k
    for y in range(h):
        for x in range(w):
            a = 0
            r = 0
            g = 0
            b = 0
            for j in range(k):
                i = (y * k + j) * sw + x * k
                for m in range(k):
                    p = src[i + m]
                    q = (p >> 24) & 255
                    if q:
                        a += q
                        r += ((p >> 16) & 255) * q
                        g += ((p >> 8) & 255) * q
                        b += (p & 255) * q
            if a:
                dst[y * w + x] = ((a // kk) << 24) | ((r // a) << 16) | ((g // a) << 8) | (b // a)
            else:
                dst[y * w + x] = 0


def smooth(w, h, paint, k=4):
    """A transparent w x h Surface with soft edges: paint(big, k) draws on a
    Surface k times bigger."""
    big = pygame.Surface((w * k, h * k), SRCALPHA)
    big.fill((0, 0, 0, 0))
    paint(big, k)
    out = pygame.Surface((w, h), SRCALPHA)
    _shrink(big._buf, w * k, out._buf, w, h, k)
    return out


def shrunk(surface, w, h):
    """surface made smaller by averaging (photos keep their detail); any size."""
    sw, sh = surface.get_size()
    k = min(sw // max(1, w), sh // max(1, h))
    if k < 2:
        return pygame.transform.scale(surface, (w, h))
    mid = pygame.transform.scale(surface, (w * k, h * k)) if (sw, sh) != (w * k, h * k) else surface
    out = pygame.Surface((w, h), surface.get_flags())
    _shrink(mid._buf, w * k, out._buf, w, h, k)
    return out


_disc = {}


def disc(surf, color, center, r):
    """A filled circle with a soft edge."""
    key = (color, r)
    s = _disc.get(key)
    if s is None:
        if len(_disc) > 60:
            _disc.clear()
        n = 2 * r + 2
        s = _disc[key] = smooth(n, n, lambda b, k: pygame.draw.circle(b, color, (n * k // 2, n * k // 2), r * k))
    surf.blit(s, (center[0] - r - 1, center[1] - r - 1))


_icons = {}


def icon(surf, name, cx, cy, size, color):
    color = tuple(color[:3])
    key = (name, size, color)
    s = _icons.get(key)
    if s is None:
        if len(_icons) > 250:
            _icons.clear()
        s = _icons[key] = smooth(size, size, lambda b, k: _draw(b, name, size * k / 24.0, color), 3)
    surf.blit(s, (cx - size // 2, cy - size // 2))


def _draw(s, name, u, c):
    """The icon on a 24 x 24 grid of u pixels."""
    d = pygame.draw
    P = lambda x, y: (int(x * u), int(y * u))
    R = lambda x, y, w, h: (int(x * u), int(y * u), max(1, int(w * u)), max(1, int(h * u)))
    W = max(1, int(2 * u))

    def poly(*pts):
        d.polygon(s, c, [P(x, y) for x, y in pts])

    def seg(*pts, width=2, close=False):
        """A thick line with round ends and corners, in any direction."""
        r = width / 2.0
        pts = list(pts) + ([pts[0]] if close else [])
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2) or 1
            nx, ny = -(y1 - y0) / n * r, (x1 - x0) / n * r
            d.polygon(s, c, [P(x0 + nx, y0 + ny), P(x1 + nx, y1 + ny), P(x1 - nx, y1 - ny), P(x0 - nx, y0 - ny)])
        for x, y in pts:
            d.circle(s, c, P(x, y), max(1, int(r * u)))

    def curve(cx, cy, r, a0, a1, width=2):
        n = 14
        seg(*[(cx + math.cos(math.radians(a0 + (a1 - a0) * i / n)) * r,
               cy + math.sin(math.radians(a0 + (a1 - a0) * i / n)) * r) for i in range(n + 1)], width=width)

    if name == "play":
        poly((7, 4), (20, 12), (7, 20))
    elif name == "pause":
        d.rect(s, c, R(6, 4, 4, 16), 0, W // 2)
        d.rect(s, c, R(14, 4, 4, 16), 0, W // 2)
    elif name == "stop":
        d.rect(s, c, R(5, 5, 14, 14), 0, W)
    elif name == "next":
        poly((5, 5), (16, 12), (5, 19))
        d.rect(s, c, R(16, 5, 3, 14), 0, W // 2)
    elif name == "prev":
        poly((19, 5), (8, 12), (19, 19))
        d.rect(s, c, R(5, 5, 3, 14), 0, W // 2)
    elif name == "back10":
        poly((12, 6), (12, 18), (3, 12))
        poly((21, 6), (21, 18), (12, 12))
    elif name == "fwd10":
        poly((3, 6), (3, 18), (12, 12))
        poly((12, 6), (12, 18), (21, 12))
    elif name == "shuffle":
        seg((3, 7), (7, 7), (15, 17), (18, 17))
        seg((3, 17), (7, 17), (9.5, 14))
        seg((12.5, 10), (15, 7), (18, 7))
        poly((17, 3), (22, 7), (17, 11))
        poly((17, 13), (22, 17), (17, 21))
    elif name in ("repeat", "repeat1"):
        seg((4, 11), (4, 7), (17, 7))
        seg((20, 13), (20, 17), (7, 17))
        poly((16, 3), (21, 7), (16, 11))
        poly((8, 13), (3, 17), (8, 21))
        if name == "repeat1":
            seg((11, 11), (12.5, 10), (12.5, 14.5), width=1.6)
    elif name in ("volume", "volume1", "mute"):
        poly((3, 9), (7, 9), (12, 4), (12, 20), (7, 15), (3, 15))
        if name == "mute":
            seg((16, 9), (21, 15))
            seg((21, 9), (16, 15))
        else:
            curve(12, 12, 4.5, -50, 50)
            if name == "volume":
                curve(12, 12, 8.5, -50, 50)
    elif name == "plus":
        seg((12, 5), (12, 19))
        seg((5, 12), (19, 12))
    elif name == "minus":
        seg((5, 12), (19, 12))
    elif name == "close":
        seg((6, 6), (18, 18))
        seg((18, 6), (6, 18))
    elif name == "check":
        seg((5, 13), (10, 18), (19, 7), width=2.6)
    elif name == "folder":
        poly((3, 5), (9, 5), (11, 8), (21, 8), (21, 19), (3, 19))
    elif name == "full":
        for x, y, a, b in ((4, 4, 5, 5), (20, 4, -5, 5), (4, 20, 5, -5), (20, 20, -5, -5)):
            seg((x + a, y), (x, y), (x, y + b))
    elif name == "unfull":
        for x, y, a, b in ((9, 9, -5, -5), (15, 9, 5, -5), (9, 15, -5, 5), (15, 15, 5, 5)):
            seg((x + a, y), (x, y), (x, y + b))
    elif name == "sidebar":
        seg((3, 5), (21, 5), (21, 19), (3, 19), close=True)
        d.rect(s, c, R(3, 5, 6, 14))
    elif name == "subs":
        seg((3, 5), (21, 5), (21, 19), (3, 19), close=True)
        seg((7, 14), (12, 14))
        seg((15, 14), (17, 14))
        seg((7, 10), (9, 10))
        seg((12, 10), (17, 10))
    elif name == "list":
        for y in (6, 12, 18):
            seg((9, y), (20, y))
            d.circle(s, c, P(4.5, y), int(1.5 * u))
    elif name == "queue":
        seg((3, 6), (20, 6))
        seg((3, 11), (20, 11))
        seg((3, 16), (11, 16))
        poly((14, 13), (22, 17.5), (14, 22))
    elif name == "note":
        d.circle(s, c, P(7.5, 18), int(3.2 * u))
        d.circle(s, c, P(17.5, 16), int(3.2 * u))
        seg((9.8, 18), (9.8, 5.5), (19.8, 3.8), (19.8, 16))
        poly((9, 5), (20.6, 3), (20.6, 7), (9, 9))
    elif name == "artist":
        d.circle(s, c, P(12, 8), int(4.5 * u))
        poly((4, 21), (5, 16.5), (8.5, 14), (15.5, 14), (19, 16.5), (20, 21))
    elif name == "album":
        d.circle(s, c, P(12, 12), int(9 * u))
        d.circle(s, (0, 0, 0, 0), P(12, 12), int(3 * u))
        d.circle(s, c, P(12, 12), int(1.2 * u))
    elif name == "heart":
        d.circle(s, c, P(8, 9), int(4.6 * u))
        d.circle(s, c, P(16, 9), int(4.6 * u))
        poly((4, 11.5), (20, 11.5), (12, 21))
    elif name == "search":
        curve(10, 10, 6, 0, 360)
        seg((14.5, 14.5), (20, 20), width=2.6)
    elif name == "trash":
        seg((4, 7), (20, 7))
        seg((9, 6), (10, 4), (14, 4), (15, 6))
        seg((6, 8), (7, 20), (17, 20), (18, 8))
        seg((10, 11), (10, 17), width=1.6)
        seg((14, 11), (14, 17), width=1.6)
    elif name == "undo":
        curve(13, 13, 6, -100, 90)
        seg((12, 7), (6, 7))
        poly((8, 2), (2.5, 7), (8, 12))
        seg((13, 19), (8, 19))
    elif name == "redo":
        curve(11, 13, 6, -80, -270)
        seg((12, 7), (18, 7))
        poly((16, 2), (21.5, 7), (16, 12))
        seg((11, 19), (16, 19))
    elif name == "refresh":
        curve(12, 12, 7.5, -60, 200)
        poly((12, 1), (20, 5), (13, 9.5))
    elif name == "copy":
        seg((8, 8), (20, 8), (20, 20), (8, 20), close=True)
        seg((5, 15), (4, 15), (4, 4), (15, 4), (15, 5))
    elif name == "save":
        seg((4, 4), (17, 4), (20, 7), (20, 20), (4, 20), close=True)
        d.rect(s, c, R(8, 4, 7, 5))
        d.rect(s, c, R(7, 13, 10, 7))
    elif name == "image":
        seg((3, 5), (21, 5), (21, 19), (3, 19), close=True)
        poly((5, 17), (10, 10), (14, 14.5), (16, 12.5), (19, 17))
        d.circle(s, c, P(16, 9), int(1.6 * u))
    elif name == "screen":
        seg((3, 5), (21, 5), (21, 16), (3, 16), close=True)
        seg((12, 16), (12, 20))
        seg((8, 20), (16, 20))
    elif name == "window":
        seg((3, 5), (21, 5), (21, 19), (3, 19), close=True)
        d.rect(s, c, R(3, 5, 18, 4))
    elif name == "crop":
        seg((7, 2), (7, 17), (22, 17))
        seg((2, 7), (17, 7), (17, 22))
    elif name == "select":
        for a in (4, 10, 16):
            for q in ((a, 4, a + 3, 4), (a, 20, a + 3, 20), (4, a, 4, a + 3), (20, a, 20, a + 3)):
                seg((q[0], q[1]), (q[2], q[3]))
    elif name == "clock":
        curve(12, 12, 9, 0, 360)
        seg((12, 6.5), (12, 12), (16, 14))
    elif name == "alarm":
        curve(12, 13, 7.5, 0, 360)
        seg((12, 9), (12, 13), (15, 14.5))
        seg((3, 7), (7, 3), width=2.6)
        seg((21, 7), (17, 3), width=2.6)
    elif name == "globe":
        curve(12, 12, 9, 0, 360, 1.8)
        seg((3, 12), (21, 12), width=1.6)
        seg(*[(12 + math.sin(i * math.pi / 10) * 4.5, 3 + 1.8 * i) for i in range(11)], width=1.6)
        seg(*[(12 - math.sin(i * math.pi / 10) * 4.5, 3 + 1.8 * i) for i in range(11)], width=1.6)
    elif name == "timer":
        seg((6, 3), (18, 3))
        seg((6, 21), (18, 21))
        poly((7, 4), (17, 4), (12, 12.5))
        poly((12, 11.5), (17, 20), (7, 20))
    elif name == "stopwatch":
        curve(12, 13.5, 7.5, 0, 360)
        seg((12, 13.5), (12, 9))
        seg((10, 2.5), (14, 2.5))
        seg((12, 3), (12, 6))
        seg((18, 6), (19.5, 7.5))
    elif name == "tomato":
        d.circle(s, c, P(12, 14), int(8 * u))
        poly((12, 8), (6, 5), (10.5, 5), (12, 1.5), (13.5, 5), (18, 5))
    elif name == "gear":
        for k in range(8):
            a = k * math.pi / 4
            seg((12, 12), (12 + math.cos(a) * 8.5, 12 + math.sin(a) * 8.5), width=3.6)
        d.circle(s, c, P(12, 12), int(6.5 * u))
        d.circle(s, (0, 0, 0, 0), P(12, 12), int(2.8 * u))
    elif name == "pencil":
        poly((3, 21), (4.5, 15.5), (15.5, 4.5), (19.5, 8.5), (8.5, 19.5))
        poly((16.5, 3.5), (18, 2.5), (21.5, 6), (20.5, 7.5))
    elif name == "marker":
        poly((9, 12), (17, 3), (21, 7), (12, 15))
        poly((8, 13), (11, 16), (7, 19), (5, 19), (5, 17))
        seg((3, 21.5), (14, 21.5), width=1.6)
    elif name == "spray":
        d.rect(s, c, R(9, 9, 9, 13), 0, W)
        d.rect(s, c, R(11, 5, 5, 3))
        for x, y in ((7, 5), (4, 3), (4, 7), (2, 5), (7, 2)):
            d.circle(s, c, P(x, y), max(1, int(1.1 * u)))
    elif name == "eraser":
        poly((3, 15), (13, 4), (20, 10), (11, 20), (7, 20))
        seg((8, 21), (21, 21), width=1.8)
    elif name == "fill":
        poly((3, 12), (11, 4), (19, 12), (11, 20))
        seg((8, 2), (12, 6))
        d.circle(s, c, P(20.5, 18), int(2 * u))
        poly((18.6, 17.5), (20.5, 13.5), (22.4, 17.5))
    elif name == "dropper":
        seg((4, 20), (6, 15.5), (13, 8.5))
        seg((4, 20), (8.5, 18), (15.5, 11))
        seg((12, 6), (18, 12), width=2.6)
        seg((15, 9), (19, 5), width=5)
    elif name == "line":
        seg((4, 20), (20, 4), width=2.4)
    elif name == "arrow":
        seg((4, 20), (17, 7), width=2.4)
        poly((21, 3), (19, 13), (11, 5))
    elif name == "rect":
        seg((4, 6), (20, 6), (20, 18), (4, 18), close=True)
    elif name == "ellipse":
        d.ellipse(s, c, R(2, 5, 20, 14))
        d.ellipse(s, (0, 0, 0, 0), R(4.2, 7.2, 15.6, 9.6))
    elif name == "text":
        seg((5, 5), (19, 5), width=2.6)
        seg((12, 5), (12, 20), width=2.6)
        seg((5, 5), (5, 8))
        seg((19, 5), (19, 8))
    elif name == "blur":
        for y in range(4):
            for x in range(4):
                if (x + y) % 2 == 0:
                    d.rect(s, c, R(4 + x * 4, 4 + y * 4, 4, 4))
    elif name == "resize":
        seg((3, 21), (3, 11), (13, 11), (13, 21), close=True)
        seg((12, 12), (20, 4))
        seg((14, 4), (20, 4), (20, 10))
    elif name == "rotate":
        d.rect(s, c, R(3, 12, 12, 9), 0, W // 2)
        curve(12, 11, 8, -90, 0)
        poly((16, 10), (24, 10), (20, 16))
    elif name == "fliph":
        seg((12, 3), (12, 21), width=1.6)
        poly((10, 6), (10, 18), (2, 18))
        poly((14, 6), (14, 18), (22, 18))
    elif name == "history":
        curve(13, 12, 8, -160, 130)
        poly((1.5, 9), (9.5, 9), (5, 15))
        seg((13, 8), (13, 12), (16, 14))
    elif name == "more":
        for x in (5, 12, 19):
            d.circle(s, c, P(x, 12), int(2 * u))
    elif name == "lap":
        seg((6, 3), (6, 21))
        poly((6, 4), (20, 4), (16, 8.5), (20, 13), (6, 13))
    elif name == "swap":
        seg((7, 20), (7, 6))
        poly((2.5, 9), (7, 3), (11.5, 9))
        seg((17, 4), (17, 18))
        poly((12.5, 15), (17, 21), (21.5, 15))
    elif name == "bulb":
        d.circle(s, c, P(12, 9), int(6.5 * u))
        d.rect(s, c, R(9, 14, 6, 4))
        seg((10, 21), (14, 21))
    elif name == "trophy":
        poly((7, 3), (17, 3), (16.5, 11), (12, 15), (7.5, 11))
        seg((7, 5), (3.5, 5), (4.5, 9.5), (8, 10.5), width=1.8)
        seg((17, 5), (20.5, 5), (19.5, 9.5), (16, 10.5), width=1.8)
        seg((12, 14), (12, 19))
        seg((8, 20), (16, 20), width=2.6)
    else:
        seg((6, 12), (18, 12))


class Btn(ui.Widget):
    """A button with an icon, a label or both. active() lights it up; enabled() can grey it."""

    def __init__(self, rect, icon=None, label="", on_click=None, primary=False, active=None, enabled=None,
                 tip="", flat=False, size=18, round=8, colors=None):
        ui.Widget.__init__(self, rect)
        self.icon, self.label, self.on_click, self.primary = icon, label, on_click, primary
        self.active, self.enabled = active, enabled
        self.tip, self.flat, self.size, self.round, self.colors = tip, flat, size, round, colors
        self.hover = self.down = False

    def draw(self, surf):
        r = self.rect
        on = bool(self.active()) if self.active else False
        ok = bool(self.enabled()) if self.enabled else True
        if self.colors:                                   # (background, over, ink): on dark stages
            bg, over, ink = self.colors
            fill, border, fg = (over if (self.hover or self.down) and ok else bg), None, ink
            if on:
                fill, fg = T.ACCENT, T.ACCENT_TEXT
        elif self.primary:
            fill, border, fg = T.ACCENT, None, T.ACCENT_TEXT
            if self.down or self.hover:
                fill = mix(T.ACCENT, (0, 0, 0) if self.down else (255, 255, 255), 0.14)
        else:
            fill, border, fg = T.BUTTON, T.FIELD_BORDER, T.TEXT
            if self.flat:
                fill = border = None
            if on:
                fill, border, fg = T.ACCENT, None, T.ACCENT_TEXT
            elif self.down and ok:
                fill = T.SELECT
            elif self.hover and ok:
                fill = T.BUTTON_HI
        if not ok:
            if self.primary:
                fill = T.BUTTON
            fg = mix(T.WIN_BG, T.TEXT, 0.38) if not self.colors else mix((20, 24, 32), fg, 0.4)
        if fill is not None or border is not None:
            ui.box(surf, r, fill, border, self.round)
        name = self.icon() if callable(self.icon) else self.icon
        label = self.label() if callable(self.label) else self.label
        f = ui.FONT()
        if name and label:
            tw = min(ui.width(label, f), r.w - self.size - 20)
            x = r.x + (r.w - tw - self.size - 6) // 2
            icon(surf, name, x + self.size // 2, r.centery, self.size, fg)
            ui.text(surf, label, x + self.size + 6, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - self.size - 14)
        elif name:
            icon(surf, name, r.centerx, r.centery, self.size, fg)
        else:
            ui.text(surf, label, r.centerx, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - 6, center=True)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            self.down = True
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down:
            self.down = False
            if ui.inside(self.rect, pos) and self.on_click and (self.enabled is None or self.enabled()):
                sfx("click")
                self.on_click()
            return True
        return False


def tip(surf, widgets):
    """The name of the icon button under the mouse, in a small label below it."""
    for w in widgets:
        if getattr(w, "hover", False) and getattr(w, "tip", "") and w.visible and not w.down:
            f = ui.font(11)
            tw, th = ui.width(w.tip, f) + 14, f.get_height() + 8
            sw, sh = surf.get_size()
            x = max(4, min(sw - tw - 4, w.rect.centerx - tw // 2))
            y = w.rect.bottom + 5
            if y + th > sh - 2:
                y = w.rect.y - th - 5
            pygame.draw.rect(surf, (32, 35, 44) if not dark() else (232, 236, 244), (x, y, tw, th), 0, 6)
            ui.text(surf, w.tip, x + 7, y + 4, (255, 255, 255) if not dark() else (24, 26, 32), f)
            return


class Slider(ui.Widget):
    def __init__(self, rect, get, set, done=None, enabled=None, track=None, label=None):
        ui.Widget.__init__(self, rect)
        self.get, self.set, self.done, self.enabled = get, set, done, enabled
        self.track, self.label = track, label
        self.drag = self.hover = False
        self.at = 0.0

    def value(self):
        return self.at if self.drag else max(0.0, min(1.0, self.get()))

    def draw(self, surf):
        r, v = self.rect, self.value()
        cy = r.centery
        ok = self.enabled is None or self.enabled()
        pygame.draw.rect(surf, self.track or T.BUTTON_HI, (r.x, cy - 2, r.w, 5), 0, 2)
        if not ok:
            return
        n = int(r.w * v)
        if n > 3:
            pygame.draw.rect(surf, T.ACCENT, (r.x, cy - 2, n, 5), 0, 2)
        disc(surf, T.ACCENT, (r.x + n, cy), 8 if (self.drag or self.hover) else 6)
        disc(surf, (255, 255, 255), (r.x + n, cy), 4 if (self.drag or self.hover) else 3)
        if self.label and (self.drag or self.hover):
            s = self.label(self.at if (self.drag or self.hover) else v)
            f = ui.font(11)
            tw = ui.width(s, f) + 12
            x = max(r.x - 10, min(r.right - tw + 10, r.x + int(r.w * self.at) - tw // 2))
            pygame.draw.rect(surf, (32, 35, 44), (x, cy - 31, tw, 19), 0, 6)
            ui.text(surf, s, x + 6, cy - 28, (255, 255, 255), f)

    def _at(self, pos):
        return max(0.0, min(1.0, (pos[0] - self.rect.x) / float(max(1, self.rect.w))))

    def event(self, ev, pos):
        if self.enabled is not None and not self.enabled():
            self.drag = False
            return False
        if ev.type == pygame.MOUSEMOTION and pos:
            if self.drag:
                self.at = self._at(pos)
                if self.done is None:
                    self.set(self.at)
                return True
            h = self.rect.inflate(8, 0).collidepoint(pos)
            moved = h and self.label is not None
            if h:
                self.at = self._at(pos)
            if h != self.hover or moved:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and pos and self.rect.inflate(12, 4).collidepoint(pos):
            if ev.button == 1:
                self.drag, self.at = True, self._at(pos)
                if self.done is None:
                    self.set(self.at)
                return True
            if ev.button in (4, 5) and self.done is None:
                self.set(max(0.0, min(1.0, self.get() + (0.05 if ev.button == 4 else -0.05))))
                return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.drag:
            if pos:
                self.at = self._at(pos)
            self.drag = False
            if self.done is not None:
                self.done(self.at)
            return True
        return False


class Tabs(ui.Widget):
    def __init__(self, rect, names, get, set):
        ui.Widget.__init__(self, rect)
        self.names, self.get, self.set = names, get, set
        self.hover = -1

    def cell(self, i):
        r, n = self.rect, len(self.names)
        x0, x1 = r.x + r.w * i // n, r.x + r.w * (i + 1) // n
        return pygame.Rect(x0, r.y, x1 - x0, r.h)

    def draw(self, surf):
        ui.box(surf, self.rect, T.BUTTON, T.FIELD_BORDER, 9)
        cur = self.get()
        f = ui.FONT()
        for i, s in enumerate(self.names):
            c = self.cell(i)
            if i == cur:
                ui.box(surf, c.inflate(-4, -4), T.ACCENT, None, 7)
            elif i == self.hover:
                ui.box(surf, c.inflate(-4, -4), T.BUTTON_HI, None, 7)
            ui.text(surf, s, c.centerx, c.y + (c.h - f.get_height()) // 2, T.ACCENT_TEXT if i == cur else T.TEXT, f,
                    c.w - 8, center=True)

    def event(self, ev, pos):
        if ev.type not in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            return False
        i = -1
        if ui.inside(self.rect, pos):
            i = min(len(self.names) - 1, (pos[0] - self.rect.x) * len(self.names) // max(1, self.rect.w))
        if ev.type == pygame.MOUSEMOTION:
            if i != self.hover:
                self.hover = i
                return True
            return False
        if ev.button == 1 and i >= 0:
            if i != self.get():
                sfx("click")
                self.set(i)
            return True
        return False


# ---- best scores of the games, in one file on the disk ----

SCORES = "/disk/etc/juegos.json"
_scores = None


def _load():
    global _scores
    if _scores is None:
        try:
            with open(SCORES) as f:
                _scores = json.load(f)
        except (OSError, ValueError):
            _scores = {}
    return _scores


def best(game, default=0):
    return _load().get(game, default)


def keep(game, value):
    """Remember any value (a saved game, an option)."""
    _load()[game] = value
    try:
        import os
        try:
            os.mkdir("/disk/etc")
        except OSError:
            pass
        with open(SCORES, "w") as f:
            json.dump(_scores, f)
    except OSError:
        pass


def record(game, value, lower=False):
    """Keep value if it beats the best one (lower: the smallest wins). True if it did."""
    old = _load().get(game)
    if value and (old is None or (value < old if lower else value > old)):
        keep(game, value)
        return True
    return False


def clock_text(t):
    t = int(max(0, t))
    return "%d:%02d:%02d" % (t // 3600, t // 60 % 60, t % 60) if t >= 3600 else "%d:%02d" % (t // 60, t % 60)


def ticks_ago(t0):
    return time.ticks_diff(time.ticks_ms(), t0)
