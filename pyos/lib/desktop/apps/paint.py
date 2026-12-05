# Paint: macOS Liquid Glass drawing studio; brush, shapes, flood fill, text,
# colour picker, undo/redo. Saves PNG (imaging/png_write.py) or BMP, by the
# file's extension (PNG when it has none); opens PNG, BMP, JPEG, GIF and WebP.
# Keys: 1-8 tools, [ ] brush size, F filled shapes (or hold Shift), Ctrl+Z /
# Ctrl+Y undo and redo, Ctrl+S save. Right click on the canvas picks a colour;
# click the current colour to type one (#RRGGBB).
import math
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App

TOOLS = ("Lapiz", "Linea", "Rectangulo", "Circulo", "Relleno", "Borrador", "Texto", "Gotero")
BRUSH_SIZES = (2, 4, 8, 14)
PALETTE = (
    (0, 0, 0),
    (96, 102, 114),
    (190, 196, 206),
    (255, 255, 255),
    (226, 56, 56),
    (245, 136, 36),
    (245, 210, 44),
    (54, 184, 86),
    (24, 168, 176),
    (44, 122, 240),
    (132, 82, 228),
    (228, 74, 146),
    (146, 92, 52),
)

_TOOL_ALIASES = {
    "pincel": "Lapiz",
    "lapiz": "Lapiz",
    "linea": "Linea",
    "rect": "Rectangulo",
    "rectangulo": "Rectangulo",
    "circulo": "Circulo",
    "relleno": "Relleno",
    "borrar": "Borrador",
    "borrador": "Borrador",
    "texto": "Texto",
    "gotero": "Gotero",
    "color": "Gotero",
}

MAX_UNDO = 12
TOOLBAR_H = 74
STATUS_H = 30


def _sfx(name="click"):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


class Paint(App):
    title = "Dibujo"
    size = (760, 520)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        self.color = (0, 0, 0)
        self.tool = "Lapiz"
        self.brush_size = 4
        self.drawing = False
        self.start = None
        self.last = None
        self.hover_id = None
        self.hover_canvas = None
        self.undo_stack = []
        self.redo_stack = []
        self.fill_shapes = False
        self.changed = False
        self._force_close = False
        self._preview_surf = None

        self.path = ui.Field((16, 480, 260, 22), path or "/disk/dibujo.png", lambda _t: self.load())
        self.form = ui.Form()
        self.form.add(self.path)

        self._cx = 10
        self._cy = 90
        self._cw = 740
        self._ch = 384
        self._tool_rects = []
        self._action_rects = []
        self._size_rects = []
        self._swatch_rects = []
        self._active_color_rect = pygame.Rect(0, 0, 24, 24)
        self._open_rect = pygame.Rect(0, 0, 54, 22)
        self._toolbar_rect = pygame.Rect(8, 8, 744, TOOLBAR_H)
        self._status_rect = pygame.Rect(8, 482, 744, STATUS_H)
        self._compact_tools = False

        w, h = getattr(win, "w", self.size[0]), getattr(win, "h", self.size[1])
        self._layout(w, h)
        self.canvas = pygame.Surface((self._cw, self._ch))
        self.canvas.fill((255, 255, 255))

        self.msg = "Listo"
        if path:
            self.load(push_undo=False, silent=True)

    # ---- layout ----

    def _layout(self, w, h):
        w = max(240, int(w))
        h = max(220, int(h))
        pad = 8
        tw = max(200, w - 2 * pad)
        self._toolbar_rect = pygame.Rect(pad, pad, tw, TOOLBAR_H)
        self._status_rect = pygame.Rect(pad, h - STATUS_H - pad, tw, STATUS_H)

        self._cx = 10
        self._cy = pad + TOOLBAR_H + 8
        self._cw = max(120, w - 20)
        self._ch = max(100, h - self._cy - STATUS_H - 16)

        # Row 1: Tool pills (left) + Action pills (right)
        f = ui.FONT()
        row1_y = pad + 7
        row_h = 28
        gap = 4

        actions = (("Deshacer", "undo"), ("Limpiar", "clear"), ("Guardar", "save"))
        action_ws = [max(54, ui.width(lbl, f) + 16) for lbl, _ in actions]
        total_act_w = sum(action_ws) + gap * (len(actions) - 1)

        avail_tools_w = tw - 16 - total_act_w - 10
        icon_pad = 24
        full_tool_ws = [ui.width(t, f) + icon_pad for t in TOOLS]
        if sum(full_tool_ws) + gap * (len(TOOLS) - 1) <= avail_tools_w:
            self._compact_tools = False
            tool_ws = full_tool_ws
        else:
            self._compact_tools = True
            tool_ws = [max(36, ui.width(t, f) + 12) for t in TOOLS]
            total_t = sum(tool_ws) + gap * (len(TOOLS) - 1)
            if total_t > avail_tools_w and avail_tools_w > 60:
                scale = (avail_tools_w - gap * (len(TOOLS) - 1)) / max(1, sum(tool_ws))
                tool_ws = [max(28, int(tw_i * scale)) for tw_i in tool_ws]

        self._tool_rects = []
        x = pad + 8
        for t, pw in zip(TOOLS, tool_ws):
            self._tool_rects.append((t, pygame.Rect(x, row1_y, pw, row_h)))
            x += pw + gap

        self._action_rects = []
        ax = self._toolbar_rect.right - 8 - total_act_w
        for (lbl, act_id), aw in zip(actions, action_ws):
            self._action_rects.append((lbl, act_id, pygame.Rect(ax, row1_y, aw, row_h)))
            ax += aw + gap

        # Row 2: Brush size pills + divider + active color + palette swatches
        row2_y = pad + 40
        row2_h = 26
        sx = pad + 8
        self._size_rects = []
        for sz in BRUSH_SIZES:
            sw = 42 if tw >= 540 else 34
            self._size_rects.append((sz, pygame.Rect(sx, row2_y, sw, row2_h)))
            sx += sw + 4

        sx += 10  # space for divider
        self._active_color_rect = pygame.Rect(sx, row2_y + 1, 24, 24)
        sx += 32

        avail_pal_w = max(80, self._toolbar_rect.right - 8 - sx)
        n_sw = len(PALETTE)
        sw_step = max(14, min(24, (avail_pal_w + 4) // n_sw))
        sw_size = max(12, min(20, sw_step - 4))
        sw_y = row2_y + (row2_h - sw_size) // 2
        self._swatch_rects = []
        for idx, col in enumerate(PALETTE):
            self._swatch_rects.append((col, pygame.Rect(sx + idx * sw_step, sw_y, sw_size, sw_size)))

        # Bottom status bar: path field + Abrir button
        sy = self._status_rect.y + 4
        field_w = max(110, min(270, tw - 310)) if tw >= 460 else max(90, tw // 3)
        self.path.rect = pygame.Rect(self._status_rect.x + 8, sy, field_w, 22)
        self._open_rect = pygame.Rect(self.path.rect.right + 6, sy, 54, 22)

    def resized(self, w, h):
        old_canvas = self.canvas
        self._layout(w, h)
        if old_canvas.get_size() != (self._cw, self._ch):
            new_canvas = pygame.Surface((self._cw, self._ch))
            new_canvas.fill((255, 255, 255))
            new_canvas.blit(old_canvas, (0, 0))
            self.canvas = new_canvas
            self._preview_surf = None

    # ---- coordinates & state ----

    def origin(self):
        return (self._cx, self._cy)

    def to_canvas(self, pos):
        return pos[0] - self._cx, pos[1] - self._cy

    def set_tool(self, t):
        t = _TOOL_ALIASES.get(str(t).lower(), t)
        if t in TOOLS and self.tool != t:
            self.tool = t
            self.drawing = False
            self.start = self.last = None
        _sfx("click")

    def set_brush_size(self, sz):
        self.brush_size = max(1, min(30, int(sz)))
        _sfx("click")

    def set_size(self, d):
        self.brush_size = max(1, min(30, self.brush_size + int(d)))
        _sfx("click")

    def _step_brush(self, direction):
        if self.brush_size in BRUSH_SIZES:
            idx = BRUSH_SIZES.index(self.brush_size)
            nxt = max(0, min(len(BRUSH_SIZES) - 1, idx + direction))
            self.brush_size = BRUSH_SIZES[nxt]
        else:
            best = BRUSH_SIZES[0]
            for s in BRUSH_SIZES:
                if (direction > 0 and s > self.brush_size) or (direction < 0 and s < self.brush_size):
                    best = s
                    if direction > 0:
                        break
            self.brush_size = best
        _sfx("click")

    def _push_undo(self):
        if len(self.undo_stack) >= MAX_UNDO:
            self.undo_stack.pop(0)
        self.undo_stack.append(self.canvas.copy())
        self.redo_stack = []
        self.changed = True

    def redo(self):
        if not self.redo_stack:
            self.msg = "Nada que rehacer"
            return False
        self.undo_stack.append(self.canvas.copy())
        self.canvas = self.redo_stack.pop()
        if self.canvas.get_size() != (self._cw, self._ch):
            c = pygame.Surface((self._cw, self._ch))
            c.fill((255, 255, 255))
            c.blit(self.canvas, (0, 0))
            self.canvas = c
        self.changed = True
        self.msg = "Rehecho"
        _sfx("click")
        return True

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.canvas.copy())
        if len(self.redo_stack) > MAX_UNDO:
            self.redo_stack.pop(0)
        self.changed = True
        snap = self.undo_stack.pop()
        if snap.get_size() == (self._cw, self._ch):
            self.canvas = snap
        else:
            restored = pygame.Surface((self._cw, self._ch))
            restored.fill((255, 255, 255))
            restored.blit(snap, (0, 0))
            self.canvas = restored
        self.drawing = False
        self.start = self.last = None
        self.msg = "Deshecho (%d)" % len(self.undo_stack)
        _sfx("click")
        return True

    def clear(self):
        self._push_undo()
        self.canvas.fill((255, 255, 255))
        self.drawing = False
        self.start = self.last = None
        self.msg = "Lienzo limpio"
        _sfx("click")

    def pick_color(self, cp):
        x, y = int(cp[0]), int(cp[1])
        if 0 <= x < self._cw and 0 <= y < self._ch:
            c = self.canvas.get_at((x, y))
            self.color = (c[0], c[1], c[2])
            self.msg = "Color #%02X%02X%02X" % self.color
            _sfx("click")

    def ask_color(self):
        def done(s):
            s = (s or "").strip().lstrip("#")
            try:
                if len(s) == 3:
                    s = "".join(ch * 2 for ch in s)
                if len(s) != 6:
                    raise ValueError
                self.color = (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
                if self.tool in ("Borrador", "Gotero"):
                    self.tool = "Lapiz"
                self.msg = "Color #%02X%02X%02X" % self.color
            except ValueError:
                self.msg = "error: color no valido (usa #RRGGBB)"
                _sfx("error")
        ui.ask("Color", "Color en hexadecimal (#RRGGBB):", "#%02X%02X%02X" % self.color, done)

    def put_text(self, cp):
        x, y = int(cp[0]), int(cp[1])

        def done(s):
            if not s:
                return
            self._push_undo()
            f = ui.font(10 + self.brush_size * 3, bold=self.brush_size >= 8)
            self.canvas.blit(f.render(s, True, self.color), (x, y))
            self.msg = "Texto escrito"
        ui.ask("Texto", "Texto a escribir en el dibujo:", "", done)

    def toggle_fill(self):
        self.fill_shapes = not self.fill_shapes
        self.msg = "Figuras rellenas" if self.fill_shapes else "Figuras con borde"
        _sfx("click")

    def save(self):
        path = self.path.text.strip()
        if not path:
            self.msg = "error: ruta vacia"
            _sfx("error")
            return
        if not path.lower().endswith((".png", ".bmp")):
            base = path.rsplit(".", 1)[0] if "." in path.rsplit("/", 1)[-1] else path
            path = base + ".png"
            self.path.set(path)
        try:
            write_image(self.canvas, path)
            self.changed = False
            self.msg = "Guardado " + path
            _sfx("click")
        except Exception as e:
            self.msg = "error: %s" % e
            _sfx("error")

    def load(self, push_undo=True, silent=False):
        path = self.path.text.strip()
        if not path:
            self.msg = "error: ruta vacia"
            if not silent:
                _sfx("error")
            return
        try:
            img = read_image(path)
            if push_undo:
                self._push_undo()
            self.canvas.fill((255, 255, 255))
            self.canvas.blit(img, (0, 0))
            self.changed = False
            self.msg = "Abierto " + path
            if not silent:
                _sfx("click")
        except Exception as e:
            self.msg = "error: %s" % e
            if not silent:
                _sfx("error")

    # ---- drawing primitives ----

    def _stroke(self, a, b):
        color = (255, 255, 255) if self.tool == "Borrador" else self.color
        size = self.brush_size * (3 if self.tool == "Borrador" else 1)
        r = size // 2
        x0, y0 = int(a[0]), int(a[1])
        x1, y1 = int(b[0]), int(b[1])
        if r <= 0:
            pygame.draw.line(self.canvas, color, (x0, y0), (x1, y1), 1)
            return
        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        if dist < 1.0:
            pygame.draw.circle(self.canvas, color, (x0, y0), r)
            return
        step = max(1.0, r * 0.45)
        steps = int(dist / step) + 1
        for i in range(steps + 1):
            t = i / steps
            cx = int(round(x0 + dx * t))
            cy = int(round(y0 + dy * t))
            pygame.draw.circle(self.canvas, color, (cx, cy), r)

    def _filled(self):
        if self.fill_shapes:
            return True
        try:
            return bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
        except Exception:
            return False

    def _draw_shape(self, surf, a, b):
        ax, ay = int(a[0]), int(a[1])
        bx, by = int(b[0]), int(b[1])
        w = self.brush_size
        if self.tool in ("Rectangulo", "Circulo") and self._filled():
            w = 10 ** 6                       # a stroke wider than the shape fills it
        if self.tool == "Linea":
            pygame.draw.line(surf, self.color, (ax, ay), (bx, by), w)
            if w > 2:
                r = w // 2
                pygame.draw.circle(surf, self.color, (ax, ay), r)
                pygame.draw.circle(surf, self.color, (bx, by), r)
        elif self.tool == "Rectangulo":
            rx = min(ax, bx)
            ry = min(ay, by)
            rw = max(1, abs(ax - bx))
            rh = max(1, abs(ay - by))
            stroke = 0 if (rw <= 2 * w or rh <= 2 * w) else w
            pygame.draw.rect(surf, self.color, (rx, ry, rw, rh), stroke)
        elif self.tool == "Circulo":
            rad = int(math.hypot(ax - bx, ay - by))
            if rad < 1:
                pygame.draw.circle(surf, self.color, (ax, ay), max(1, w // 2), 0)
            else:
                stroke = 0 if rad <= w else w
                pygame.draw.circle(surf, self.color, (ax, ay), rad, stroke)

    def _flood_fill(self, sx, sy):
        w, h = self.canvas.get_size()
        if not (0 <= sx < w and 0 <= sy < h):
            return False
        cur = self.canvas.get_at((sx, sy))
        col = self.color
        if cur[0] == col[0] and cur[1] == col[1] and cur[2] == col[2]:
            return False

        self._push_undo()
        buf = getattr(self.canvas, "_buf", None)
        if buf is not None:
            o0 = (sy * w + sx) * 4
            t0, t1, t2, t3 = buf[o0], buf[o0 + 1], buf[o0 + 2], buf[o0 + 3]
            stack = [(sx, sy)]
            fill_fn = self.canvas.fill
            while stack:
                x, y = stack.pop()
                row = y * w * 4
                o = row + x * 4
                if not (buf[o] == t0 and buf[o + 1] == t1 and buf[o + 2] == t2 and buf[o + 3] == t3):
                    continue
                lx = x
                while lx > 0:
                    ol = row + (lx - 1) * 4
                    if buf[ol] == t0 and buf[ol + 1] == t1 and buf[ol + 2] == t2 and buf[ol + 3] == t3:
                        lx -= 1
                    else:
                        break
                rx = x
                while rx < w - 1:
                    or_ = row + (rx + 1) * 4
                    if buf[or_] == t0 and buf[or_ + 1] == t1 and buf[or_ + 2] == t2 and buf[or_ + 3] == t3:
                        rx += 1
                    else:
                        break
                fill_fn(col, (lx, y, rx - lx + 1, 1))
                for ny in (y - 1, y + 1):
                    if 0 <= ny < h:
                        nrow = ny * w * 4
                        in_span = False
                        for nx in range(lx, rx + 1):
                            no = nrow + nx * 4
                            if buf[no] == t0 and buf[no + 1] == t1 and buf[no + 2] == t2 and buf[no + 3] == t3:
                                if not in_span:
                                    stack.append((nx, ny))
                                    in_span = True
                            else:
                                in_span = False
        else:
            target = self.canvas.get_at_mapped((sx, sy))
            stack = [(sx, sy)]
            get_m = self.canvas.get_at_mapped
            fill_fn = self.canvas.fill
            while stack:
                x, y = stack.pop()
                if get_m((x, y)) != target:
                    continue
                lx = x
                while lx > 0 and get_m((lx - 1, y)) == target:
                    lx -= 1
                rx = x
                while rx < w - 1 and get_m((rx + 1, y)) == target:
                    rx += 1
                fill_fn(col, (lx, y, rx - lx + 1, 1))
                for ny in (y - 1, y + 1):
                    if 0 <= ny < h:
                        in_span = False
                        for nx in range(lx, rx + 1):
                            if get_m((nx, ny)) == target:
                                if not in_span:
                                    stack.append((nx, ny))
                                    in_span = True
                            else:
                                in_span = False
        self.msg = "Relleno aplicado"
        return True

    # ---- UI rendering ----

    def _draw_tool_glyph(self, surf, tool, x, cy, fg):
        if tool == "Lapiz":
            pygame.draw.line(surf, fg, (x - 4, cy + 4), (x + 4, cy - 4), 2)
            pygame.draw.circle(surf, fg, (x - 4, cy + 4), 1)
        elif tool == "Linea":
            pygame.draw.line(surf, fg, (x - 4, cy + 4), (x + 4, cy - 4), 2)
        elif tool == "Rectangulo":
            pygame.draw.rect(surf, fg, (x - 5, cy - 4, 10, 8), 1)
        elif tool == "Circulo":
            pygame.draw.circle(surf, fg, (x, cy), 5, 1)
        elif tool == "Relleno":
            pygame.draw.polygon(surf, fg, ((x, cy - 5), (x + 4, cy + 1), (x, cy + 5), (x - 4, cy + 1)), 0)
        elif tool == "Borrador":
            pygame.draw.rect(surf, fg, (x - 5, cy - 3, 10, 6), 1)
            pygame.draw.line(surf, fg, (x, cy - 3), (x, cy + 3), 1)
        elif tool == "Texto":
            pygame.draw.line(surf, fg, (x - 4, cy - 4), (x + 4, cy - 4), 2)
            pygame.draw.line(surf, fg, (x, cy - 4), (x, cy + 5), 2)
        elif tool == "Gotero":
            pygame.draw.line(surf, fg, (x - 4, cy + 4), (x + 2, cy - 2), 2)
            pygame.draw.circle(surf, fg, (x + 3, cy - 3), 2)

    def _draw_pill(self, surf, rect, label, active=False, hovered=False, disabled=False, glyph=None):
        if active:
            fill = T.ACCENT
            border = None
            fg = T.ACCENT_TEXT
        elif disabled:
            fill = T.BUTTON
            border = T.DIVIDER
            fg = T.MUTED
        elif hovered:
            fill = T.BUTTON_HI
            border = T.FIELD_BORDER
            fg = T.TEXT
        else:
            fill = T.BUTTON
            border = T.FIELD_BORDER
            fg = T.TEXT

        ui.box(surf, rect, fill, border, 8)
        if active and rect.w > 12 and rect.h > 8:
            hi = tuple(min(255, c + 36) for c in T.ACCENT[:3])
            pygame.draw.line(surf, hi, (rect.x + 6, rect.y + 1), (rect.right - 7, rect.y + 1))

        f = ui.FONT()
        ty = rect.y + (rect.h - f.get_height()) // 2
        if glyph and not self._compact_tools:
            gx = rect.x + 11
            self._draw_tool_glyph(surf, glyph, gx, rect.centery, fg)
            tx = rect.x + 20
            ui.text(surf, label, tx, ty, fg, f, max_w=rect.w - 24)
        else:
            ui.text(surf, label, rect.centerx, ty, fg, f, max_w=rect.w - 8, center=True)

    def draw(self, surf):
        surf.fill(T.WIN_BG)

        # Canvas (with live shape preview composited safely without mutating self.canvas)
        ox, oy = self._cx, self._cy
        if self.drawing and self.start and self.last and self.tool in ("Linea", "Rectangulo", "Circulo"):
            if self._preview_surf is None or self._preview_surf.get_size() != (self._cw, self._ch):
                self._preview_surf = pygame.Surface((self._cw, self._ch))
            self._preview_surf.blit(self.canvas, (0, 0))
            self._draw_shape(self._preview_surf, self.start, self.last)
            surf.blit(self._preview_surf, (ox, oy))
        else:
            surf.blit(self.canvas, (ox, oy))

        # Crisp frame around white drawing canvas
        pygame.draw.rect(surf, T.FIELD_BORDER, (ox - 1, oy - 1, self._cw + 2, self._ch + 2), 1)

        # Live brush/eraser cursor ring over canvas (visual guide only)
        if self.hover_canvas is not None and self.tool in ("Lapiz", "Borrador"):
            hx, hy = self.hover_canvas
            if 0 <= hx < self._cw and 0 <= hy < self._ch:
                rad = (self.brush_size * (3 if self.tool == "Borrador" else 1)) // 2
                ring_r = max(2, rad)
                if ring_r <= hx < self._cw - ring_r and ring_r <= hy < self._ch - ring_r:
                    ring_col = (120, 126, 138) if self.tool == "Borrador" else self.color
                    if ring_col == (255, 255, 255):
                        ring_col = (140, 146, 158)
                    pygame.draw.circle(surf, ring_col, (ox + hx, oy + hy), ring_r, 1)

        # Top Liquid Glass toolbar
        tr = self._toolbar_rect
        surf.blit(glass.panel(tr.w, tr.h, radius=12, alpha=190), tr.topleft)

        for t, r in self._tool_rects:
            self._draw_pill(
                surf, r, t,
                active=(self.tool == t),
                hovered=(self.hover_id == ("tool", t)),
                glyph=t,
            )

        for lbl, act_id, r in self._action_rects:
            disabled = act_id == "undo" and not self.undo_stack
            self._draw_pill(
                surf, r, lbl,
                active=(act_id == "save"),
                hovered=(not disabled and self.hover_id == ("action", act_id)),
                disabled=disabled,
            )

        # Row 2: Brush size pills
        f = ui.FONT()
        for sz, r in self._size_rects:
            active = self.brush_size == sz
            hovered = self.hover_id == ("size", sz)
            fill = T.ACCENT if active else (T.BUTTON_HI if hovered else T.BUTTON)
            border = None if active else T.FIELD_BORDER
            fg = T.ACCENT_TEXT if active else T.TEXT
            ui.box(surf, r, fill, border, 8)
            dot_r = max(1, min(6, sz // 2))
            pygame.draw.circle(surf, fg, (r.x + 11, r.centery), dot_r)
            s_lbl = str(sz)
            ui.text(surf, s_lbl, r.x + 21, r.y + (r.h - f.get_height()) // 2, fg, f, max_w=r.w - 23)

        # Subtle vertical divider
        if self._size_rects:
            dx = self._size_rects[-1][1].right + 5
            pygame.draw.line(surf, T.DIVIDER, (dx, tr.y + 42), (dx, tr.y + 64))

        # Active color preview
        acr = self._active_color_rect
        ui.box(surf, acr, self.color, T.FIELD_BORDER, 7)

        # Color swatch palette
        for col, r in self._swatch_rects:
            selected = col == self.color
            hovered = self.hover_id == ("swatch", col)
            if selected:
                ui.box(surf, (r.x - 2, r.y - 2, r.w + 4, r.h + 4), None, T.ACCENT, 7)
            elif hovered:
                ui.box(surf, (r.x - 1, r.y - 1, r.w + 2, r.h + 2), None, T.TEXT, 6)
            lum = col[0] * 3 + col[1] * 6 + col[2]
            inner_rim = (255, 255, 255) if lum < 450 else (150, 156, 168)
            ui.box(surf, r, col, inner_rim if selected else T.FIELD_BORDER, 5)

        # Bottom Liquid Glass status & path bar
        sr = self._status_rect
        surf.blit(glass.panel(sr.w, sr.h, radius=10, alpha=180), sr.topleft)
        self.form.draw(surf)
        self._draw_pill(
            surf, self._open_rect, "Abrir",
            active=False,
            hovered=(self.hover_id == ("action", "open")),
        )

        # Status + coordinates + canvas info on the right
        info_x = self._open_rect.right + 12
        avail_info = sr.right - 10 - info_x
        if avail_info > 40:
            coords = ""
            if self.hover_canvas is not None:
                hx, hy = self.hover_canvas
                if 0 <= hx < self._cw and 0 <= hy < self._ch:
                    coords = "%d,%d  |  " % (hx, hy)
            right_txt = "%s%dx%d  |  %s" % (coords, self._cw, self._ch, self.msg)
            tw = min(avail_info, ui.width(right_txt, f))
            ui.text(surf, right_txt, sr.right - 10 - tw, sr.y + (sr.h - f.get_height()) // 2,
                    T.MUTED, f, max_w=avail_info)

    # ---- events ----

    def _hit_toolbar(self, pos):
        for t, r in self._tool_rects:
            if ui.inside(r, pos):
                return ("tool", t)
        for _lbl, act_id, r in self._action_rects:
            if ui.inside(r, pos):
                return ("action", act_id)
        for sz, r in self._size_rects:
            if ui.inside(r, pos):
                return ("size", sz)
        for col, r in self._swatch_rects:
            if ui.inside(r, pos):
                return ("swatch", col)
        if ui.inside(self._open_rect, pos):
            return ("action", "open")
        return None

    def event(self, ev, pos):
        # 1. Finish active canvas drag first (even if pointer released over toolbar)
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.drawing:
            p = self.to_canvas(pos)
            if self.tool in ("Linea", "Rectangulo", "Circulo"):
                self._push_undo()
                self._draw_shape(self.canvas, self.start, p)
                self.msg = "%s dibujado" % self.tool
            self.drawing = False
            self.start = self.last = None
            return True

        # 2. Active stroke / shape preview motion
        if ev.type == pygame.MOUSEMOTION:
            cp = self.to_canvas(pos)
            in_canvas = 0 <= cp[0] < self._cw and 0 <= cp[1] < self._ch
            new_hc = cp if in_canvas else None
            if self.drawing:
                if self.tool in ("Lapiz", "Borrador"):
                    self._stroke(self.last, cp)
                self.last = cp
                self.hover_canvas = new_hc
                return True
            new_hid = self._hit_toolbar(pos)
            changed = (new_hid != self.hover_id) or (new_hc != self.hover_canvas)
            self.hover_id = new_hid
            self.hover_canvas = new_hc
            if self.form.event(ev, pos):
                return True
            return changed

        # 3. Left mouse press
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3 and not self.drawing:
            cp = self.to_canvas(pos)
            if 0 <= cp[0] < self._cw and 0 <= cp[1] < self._ch:
                self.pick_color(cp)
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self._active_color_rect, pos):
            self.ask_color()
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            hit = self._hit_toolbar(pos)
            if hit is not None:
                self.path.focus = False
                kind, val = hit
                if kind == "tool":
                    self.set_tool(val)
                elif kind == "size":
                    self.set_brush_size(val)
                elif kind == "swatch":
                    self.color = val
                    if self.tool == "Borrador":
                        self.tool = "Lapiz"
                    _sfx("click")
                elif kind == "action":
                    if val == "undo":
                        self.undo()
                    elif val == "clear":
                        self.clear()
                    elif val == "save":
                        self.save()
                    elif val == "open":
                        self.load()
                return True

            if self.form.event(ev, pos):
                return True

            cp = self.to_canvas(pos)
            if 0 <= cp[0] < self._cw and 0 <= cp[1] < self._ch:
                self.path.focus = False
                if self.tool == "Relleno":
                    self._flood_fill(int(cp[0]), int(cp[1]))
                    _sfx("click")
                    return True
                if self.tool == "Gotero":
                    self.pick_color(cp)
                    return True
                if self.tool == "Texto":
                    self.put_text(cp)
                    return True
                self.drawing = True
                self.start = self.last = cp
                if self.tool in ("Lapiz", "Borrador"):
                    self._push_undo()
                    self._stroke(cp, cp)
                return True
            return False

        # 4. Path field input
        if self.form.event(ev, pos):
            return True

        # 5. Keyboard shortcuts
        if ev.type == pygame.KEYDOWN:
            if ui.ctrl(ev) and ev.key == pygame.K_z:
                if ui.shift(ev):
                    self.redo()
                else:
                    self.undo()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_y:
                self.redo()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_s:
                self.save()
                return True
            if ev.key == pygame.K_ESCAPE:
                if self.drawing:
                    self.drawing = False
                    self.start = self.last = None
                    return True
                if self.path.focus:
                    self.path.focus = False
                    return True
            if not self.path.focus:
                ch = ev.unicode or ""
                if ch and ch in "12345678":
                    self.set_tool(TOOLS[int(ch) - 1])
                    return True
                if ch in ("f", "F"):
                    self.toggle_fill()
                    return True
                if ch in ("[", "-"):
                    self._step_brush(-1)
                    return True
                if ch in ("]", "+", "="):
                    self._step_brush(1)
                    return True
        return False

    def tick(self, now_ms):
        return False

    def close(self):
        if self.changed and not self._force_close:
            from desktop import wm

            def answer(discard):
                if discard:
                    self._force_close = True
                    wm.wm.close(self.win)
            wm.wm.confirm("Dibujo sin guardar", "El dibujo tiene cambios sin guardar. Cerrar sin guardar?", answer)
            return False
        self._closed = True
        return True


def write_image(surf, path):
    """Save as PNG (by extension .png) or BMP."""
    if path.lower().endswith(".png"):
        try:
            from imaging import png_write      # PyKernel's pygame writes BMP only
        except ImportError:
            png_write = None                   # pygame on a PC writes PNG itself
        if png_write is not None:
            png_write.save(surf, path)
            return
    pygame.image.save(surf, path)


def read_image(path):
    """Open an image with the fast decoders of imaging (PNG in viper, JPEG, GIF,
    WebP), falling back to pygame.image.load."""
    try:
        import imaging
        return imaging.load(path)
    except Exception:
        return pygame.image.load(path)
