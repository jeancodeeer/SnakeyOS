# Placing windows: halves and quarters with Super + arrows, resizing from any
# edge or corner, and the pointer that says which one you are over.
import pygame
from desktop import theme as T
from desktop.popover import sfx

ZONES = {"l": (0, 0, .5, 1), "r": (.5, 0, .5, 1), "t": (0, 0, 1, .5), "b": (0, .5, 1, .5),
         "tl": (0, 0, .5, .5), "tr": (.5, 0, .5, .5), "bl": (0, .5, .5, .5), "br": (.5, .5, .5, .5)}

# where each arrow takes a window from the place it is in ("" = free, "min" = to the dock)
NEXT = {
    "left": {"": "l", "max": "l", "r": "", "t": "tl", "b": "bl", "tr": "t", "br": "b"},
    "right": {"": "r", "max": "r", "l": "", "t": "tr", "b": "br", "tl": "t", "bl": "b"},
    "up": {"": "max", "l": "tl", "r": "tr", "bl": "l", "br": "r", "b": "", "max": "t"},
    "down": {"": "min", "max": "", "l": "bl", "r": "br", "tl": "l", "tr": "r", "t": ""},
}

OUT, IN, CORNER = 5, 2, 16
CURSORS = {"l": pygame.SYSTEM_CURSOR_SIZEWE, "r": pygame.SYSTEM_CURSOR_SIZEWE,
           "t": pygame.SYSTEM_CURSOR_SIZENS, "b": pygame.SYSTEM_CURSOR_SIZENS,
           "tl": pygame.SYSTEM_CURSOR_SIZENWSE, "br": pygame.SYSTEM_CURSOR_SIZENWSE,
           "tr": pygame.SYSTEM_CURSOR_SIZENESW, "bl": pygame.SYSTEM_CURSOR_SIZENESW}


def resizable(win):
    return getattr(win.app, "resizable", True)


def zone(name):
    from desktop import wm
    return wm.zone_rect(ZONES[name])


def place(win):
    """Which half or quarter a window fills now; "max", or "" when it is free."""
    if win.maximized:
        return "max"
    if win.saved is not None:
        fr = win.frame_rect()
        for name in ZONES:
            z = zone(name)
            if abs(fr.x - z.x) < 3 and abs(fr.y - z.y) < 3 and abs(fr.w - z.w) < 3 and abs(fr.h - z.h) < 3:
                return name
    return ""


def put(wm, win, where):
    """Move a window to a place of ZONES, "max", "" (back to its own size) or "min"."""
    if win is None or (where != "min" and not resizable(win)):
        return
    if where == "min":
        wm.minimize(win)
        return
    old = win.frame_rect()
    if where == "max":
        if not win.maximized:
            win.toggle_maximize()
    elif where == "":
        win.restore()
        sfx("maximize")
    else:
        win.snap(zone(where))
        sfx("maximize")
    wm._add_anim("snap", win, old, win.frame_rect(), 145)
    wm.dirty = True


def arrow(wm, name):
    win = wm.top()
    if win is None:
        return
    if not resizable(win):
        if name == "down":
            wm.minimize(win)
        return
    here = place(win)
    where = NEXT[name].get(here)
    if where is not None:
        put(wm, win, where)


# ---- the edges ----

def edge_of(win, pos):
    """"l", "tr"...: the edge or corner of a window under pos; "" if none."""
    if win.maximized or not resizable(win):
        return ""
    r, (x, y) = win.frame_rect(), pos
    if not r.inflate(2 * OUT, 2 * OUT).collidepoint(pos):
        return ""
    left, right = x < r.x + IN, x >= r.right - IN
    top, bottom = y < r.y + IN, y >= r.bottom - IN
    if x >= r.right - 13 and y >= r.bottom - 13:          # the grip drawn in the corner
        return "br"
    if left or right:
        top, bottom = y < r.y + CORNER, y >= r.bottom - CORNER
    elif top or bottom:
        left, right = x < r.x + CORNER, x >= r.right - CORNER
    return ("t" if top else "b" if bottom else "") + ("l" if left else "r" if right else "")


def edge_at(wm, pos):
    """(window, edge) under the pointer, or (None, "")."""
    if pos[1] < T.TOP_H or wm.dock_rects()[0].collidepoint(pos):
        return None, ""
    for win in reversed(wm.windows):
        if wm.shown(win):
            e = edge_of(win, pos)
            if e:
                return win, e
            if win.frame_rect().collidepoint(pos):
                break
    return None, ""


class Resize:
    """One drag of an edge."""

    def __init__(self, win, edge, pos):
        self.win, self.edge, self.pos = win, edge, pos
        self.frame = win.frame_rect()
        self.min = getattr(win.app, "min_size", (240, 120))
        win.saved = None                         # a half that is resized becomes a free window

    def to(self, pos):
        win, e, f = self.win, self.edge, self.frame
        dx, dy = pos[0] - self.pos[0], pos[1] - self.pos[1]
        w, h, x, y = f.w, f.h - T.TITLE_H, f.x, f.y
        if "r" in e:
            w = max(self.min[0], w + dx)
        elif "l" in e:
            w = max(self.min[0], w - dx)
            x = f.right - w
        if "b" in e:
            h = max(self.min[1], h + dy)
        elif "t" in e:
            y = max(T.TOP_H, f.y + dy)
            h = f.bottom - y - T.TITLE_H
            if h < self.min[1]:
                h = self.min[1]
                y = f.bottom - h - T.TITLE_H
        win.x, win.y = x, y
        win.resize(w, h)
