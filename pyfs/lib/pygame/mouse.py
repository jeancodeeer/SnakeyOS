# pygame.mouse: the PS/2 mouse (kernel/mouse.py) and an on-screen pointer.
import _gfx
from kernel import mouse as _m
from pygame import constants as C

_visible = True
_rel = [0, 0]
_last_buttons = 0
_shape = 0                  # which pointer is shown: C.SYSTEM_CURSOR_...
_cursors = {}               # shape -> (pixels, width, height, hot spot x, y)

# an arrow pointer: X = black edge, . = white, space = transparent
_ARROW = (
    "X          ",
    "XX         ",
    "X.X        ",
    "X..X       ",
    "X...X      ",
    "X....X     ",
    "X.....X    ",
    "X......X   ",
    "X.......X  ",
    "X........X ",
    "X.....XXXXX",
    "X..X..X    ",
    "X.X X..X   ",
    "XX  X..X   ",
    "X    X..X  ",
    "     XXXX  ",
)


_HAND = (
    "    XX           ",
    "   X..X          ",
    "   X..X          ",
    "   X..X          ",
    "   X..XXX        ",
    "   X..X..XXX     ",
    "   X..X..X..XX   ",
    "XX X..X..X..X.X  ",
    "X.XX..X..X..X..X ",
    "X..X........X..X ",
    " X.X...........X ",
    " X.............X ",
    "  X............X ",
    "  X...........X  ",
    "   X..........X  ",
    "    X........X   ",
    "    XXXXXXXXXX   ",
)


def _white(shape):
    """The white pixels of the shapes that are only lines, in a 21 x 21 square."""
    if shape == C.SYSTEM_CURSOR_IBEAM:
        return [(10, y) for y in range(3, 18)] + [(x, y) for y in (2, 18) for x in (7, 8, 9, 11, 12, 13)]
    if shape in (C.SYSTEM_CURSOR_CROSSHAIR, C.SYSTEM_CURSOR_NO):
        return [(10, i) for i in range(2, 19)] + [(i, 10) for i in range(2, 19)]
    if shape in (C.SYSTEM_CURSOR_SIZENWSE, C.SYSTEM_CURSOR_SIZENESW):
        dots = [(i + d, i) for i in range(5, 16) for d in (0, 1)]
        dots += [(3 + a, 3 + b) for a in range(7) for b in range(7 - a)]
        dots += [(17 - a, 17 - b) for a in range(7) for b in range(7 - a)]
        return dots if shape == C.SYSTEM_CURSOR_SIZENWSE else [(20 - x, y) for x, y in dots]
    across = [(x, y) for x in range(5, 16) for y in (10, 11)]
    for i in range(6):
        across += [(x, 10 + d) for x in (1 + i, 19 - i) for d in range(-i, i + 1)]
    if shape == C.SYSTEM_CURSOR_SIZEWE:
        return across
    up = [(y, x) for x, y in across]
    return up if shape == C.SYSTEM_CURSOR_SIZENS else across + up


def _cursor_pixels():
    c = _cursors.get(_shape)
    if c is not None:
        return c
    if _shape in (C.SYSTEM_CURSOR_ARROW, C.SYSTEM_CURSOR_HAND):
        rows = _ARROW if _shape == C.SYSTEM_CURSOR_ARROW else _HAND
        w, h = len(rows[0]), len(rows)
        hot = (0, 0) if rows is _ARROW else (5, 0)
        black = [(x, y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch == "X"]
        white = [(x, y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch == "."]
    else:
        w = h = 21
        hot = (10, 10)
        white = _white(_shape)
        black = [(x + i, y + j) for x, y in white for i in (-1, 0, 1) for j in (-1, 0, 1)]
    buf = bytearray(b"\xff\x00\xff\x00" * (w * h))            # the colour that is not drawn
    for dots, colour in ((black, 0xFF000000), (white, 0xFFFFFFFF)):
        for x, y in dots:
            _gfx.set_at(buf, w, h, x, y, colour)
    c = _cursors[_shape] = (buf, w, h, hot[0], hot[1])
    return c


def _cursor_box():
    """The rectangle of the screen the pointer covers now."""
    _, w, h, hx, hy = _cursor_pixels()
    return _m.x - hx, _m.y - hy, w, h


def _draw_cursor(fb):
    if not (_visible and _m.present):
        return
    buf, w, h, hx, hy = _cursor_pixels()
    # straight onto the framebuffer: the next flip() rubs it out again
    _gfx.blit(fb.buf, fb.width, fb.height, _m.x - hx, _m.y - hy, buf, w, h, 0, 0, w, h, 1, 0xFF00FF, 255)


def _clamp():
    _m.x = max(0, min(_m.bounds[0] - 1, _m.x))
    _m.y = max(0, min(_m.bounds[1] - 1, _m.y))


def _buttons_tuple(bits):
    return (bool(bits & 1), bool(bits & 4), bool(bits & 2))      # left, middle, right


def _moved(dx, dy, bits, add, Event):
    global _last_buttons
    _rel[0] += dx
    _rel[1] += dy
    pos = (_m.x, _m.y)
    if dx or dy:
        add(Event(C.MOUSEMOTION, pos=pos, rel=(dx, dy), buttons=_buttons_tuple(bits), touch=False))
        if _visible:
            try:
                from pygame import display
                display._move_cursor()            # the pointer follows the hand, frame or no frame
            except Exception:
                pass
    changed = bits ^ _last_buttons
    for bit, button in ((1, C.BUTTON_LEFT), (4, C.BUTTON_MIDDLE), (2, C.BUTTON_RIGHT)):
        if changed & bit:
            kind = C.MOUSEBUTTONDOWN if bits & bit else C.MOUSEBUTTONUP
            add(Event(kind, pos=pos, button=button, touch=False))
    _last_buttons = bits


def _wheel(steps, add, Event):
    pos = (_m.x, _m.y)
    button = C.BUTTON_WHEELDOWN if steps > 0 else C.BUTTON_WHEELUP
    for _ in range(min(8, abs(steps))):
        add(Event(C.MOUSEBUTTONDOWN, pos=pos, button=button, touch=False))
        add(Event(C.MOUSEBUTTONUP, pos=pos, button=button, touch=False))
    add(Event(C.MOUSEWHEEL, x=0, y=-steps, flipped=False, touch=False))


def get_pos():
    return (_m.x, _m.y)


def get_rel():
    r = (_rel[0], _rel[1])
    _rel[0] = _rel[1] = 0
    return r


def get_pressed(num_buttons=3):
    t = _buttons_tuple(_m.buttons)
    return t if num_buttons == 3 else t + (False, False)


def set_pos(*pos):
    x, y = pos if len(pos) == 2 else pos[0]
    _m.x, _m.y = int(x), int(y)
    _clamp()


def set_visible(on):
    global _visible
    was, _visible = _visible, bool(on)
    return was


def get_visible():
    return _visible


def get_focused():
    return True


def set_cursor(*args):
    """set_cursor(pygame.SYSTEM_CURSOR_IBEAM): one of the system's pointer shapes.
    (Cursors made of bitmaps are accepted and shown as the arrow.)"""
    global _shape
    shape = args[0] if len(args) == 1 and isinstance(args[0], int) and 0 <= args[0] < 12 else 0
    if shape in (C.SYSTEM_CURSOR_WAIT, C.SYSTEM_CURSOR_WAITARROW):
        shape = C.SYSTEM_CURSOR_ARROW
    if shape == _shape:
        return
    _shape = shape
    _cursor_pixels()
    if _visible:
        from pygame import display
        display._move_cursor()


def get_cursor():
    return _shape
