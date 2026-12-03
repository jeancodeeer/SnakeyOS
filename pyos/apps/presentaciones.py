# pyos-app
# name: Presentaciones
# icon: presentaciones
# mode: window
#
# Slides with a title and bullet points, in a few colour themes. Click the
# title or the text of a slide to write in it; "Presentar" shows them full
# screen (arrows or click to move, Esc to stop). Saved like PowerPoint does:
# .pptx (PowerPoint, LibreOffice Impress and Google Slides open it), and
# also .pdf (one page per slide) or .json.
# The arrows, Home and End move the text cursor; Ctrl+Z / Ctrl+Y undo and redo.
import json
import os
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App as Base

THEMES = [  # background, title colour, text colour, accent
    ((255, 255, 255), (30, 50, 100), (40, 44, 52), (64, 120, 242)),
    ((24, 30, 48), (255, 255, 255), (210, 216, 232), (255, 200, 80)),
    ((240, 248, 240), (20, 110, 70), (40, 60, 50), (60, 170, 110)),
    ((255, 244, 230), (180, 70, 30), (70, 50, 40), (240, 130, 40)),
]
THEME_NAMES = ("Clasico", "Noche", "Bosque", "Terracota")
THUMB_W = 150
DEFAULT = "/disk/Documentos/presentacion.pptx"

MENU_H = 28
TOOL_H = 44
HEAD_H = MENU_H + TOOL_H
STATUS_H = 26
FADE_MS = 220


def _sfx(name="click"):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _palette():
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        return {
            "canvas_bg": (0, 0, 0),
            "rail_bg": (0, 0, 0),
            "toolbar_bg": (0, 0, 0),
            "status_bg": (0, 0, 0),
            "card_bg": (0, 0, 0),
            "card_border": (255, 255, 255),
            "card_hover": (255, 255, 0),
            "slide_border": (255, 255, 255),
            "shadow": None,
            "badge_bg": (28, 28, 28),
            "num_fg": (255, 255, 255),
        }
    if mode == "oscuro":
        return {
            "canvas_bg": (21, 23, 31),
            "rail_bg": (31, 34, 45),
            "toolbar_bg": (35, 38, 50),
            "status_bg": (29, 32, 42),
            "card_bg": (40, 44, 56),
            "card_border": (68, 74, 92),
            "card_hover": (110, 118, 142),
            "slide_border": (66, 72, 90),
            "shadow": (10, 12, 18),
            "badge_bg": (48, 53, 68),
            "num_fg": (196, 202, 218),
        }
    return {
        "canvas_bg": (233, 237, 245),
        "rail_bg": (244, 246, 251),
        "toolbar_bg": (246, 248, 252),
        "status_bg": (242, 245, 250),
        "card_bg": (255, 255, 255),
        "card_border": (204, 210, 224),
        "card_hover": (156, 168, 192),
        "slide_border": (196, 204, 218),
        "shadow": (206, 213, 228),
        "badge_bg": (230, 235, 245),
        "num_fg": (94, 102, 118),
    }


def _mix(c1, c2, t):
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


class _ToolPill(ui.Widget):
    """Liquid Glass toolbar pill button with hover, press, and optional theme swatch."""

    def __init__(self, rect, label, on_click=None, primary=False, swatch_fn=None, enabled_fn=None):
        ui.Widget.__init__(self, rect)
        self.label = label
        self.on_click = on_click
        self.primary = primary
        self.swatch_fn = swatch_fn
        self.enabled_fn = enabled_fn
        self.hover = False
        self.down = False

    def _enabled(self):
        return self.enabled_fn() if self.enabled_fn else True

    def draw(self, surf):
        r = self.rect
        enabled = self._enabled()
        if self.primary:
            if self.down:
                fill = tuple(max(0, c - 24) for c in T.ACCENT[:3])
            elif self.hover:
                fill = tuple(min(255, c + 16) for c in T.ACCENT[:3])
            else:
                fill = T.ACCENT
            border = None
            fg = T.ACCENT_TEXT
        elif not enabled:
            fill = T.BUTTON
            border = T.DIVIDER
            fg = T.MUTED
        elif self.down:
            fill = T.SELECT
            border = T.ACCENT
            fg = T.TEXT
        elif self.hover:
            fill = T.BUTTON_HI
            border = T.FIELD_BORDER
            fg = T.TEXT
        else:
            fill = T.BUTTON
            border = T.DIVIDER
            fg = T.TEXT

        ui.box(surf, r, fill, border, 8)
        if self.primary and r.w > 12 and r.h > 8:
            hi = tuple(min(255, c + 36) for c in fill[:3])
            pygame.draw.line(surf, hi, (r.x + 6, r.y + 1), (r.right - 7, r.y + 1))

        f = ui.font(13, self.primary)
        ty = r.y + (r.h - f.get_height()) // 2
        if self.swatch_fn is not None and r.w >= 54:
            bg_c, acc_c = self.swatch_fn()
            sx = r.x + 11
            sy = r.centery
            pygame.draw.circle(surf, acc_c, (sx, sy), 6)
            pygame.draw.circle(surf, bg_c, (sx, sy), 4)
            pygame.draw.circle(surf, acc_c, (sx, sy), 2)
            ui.text(surf, self.label, sx + 10, ty, fg, f, max_w=max(10, r.right - sx - 14))
        else:
            ui.text(surf, self.label, r.centerx, ty, fg, f, max_w=max(10, r.w - 10), center=True)

    def event(self, ev, pos):
        if not self._enabled():
            self.hover = False
            self.down = False
            return False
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
            if ui.inside(self.rect, pos):
                _sfx("click")
                if self.on_click:
                    self.on_click()
            return True
        return False


class App(Base):
    title = "Presentaciones"
    size = (840, 540)

    def __init__(self, win, path=None):
        Base.__init__(self, win)
        self.path = path or DEFAULT
        self.slides = [
            {"title": "Mi presentacion", "body": "Hecha en SnakeyOS\nCon Python y pygame"},
            {"title": "Segunda diapositiva", "body": "Primer punto\nSegundo punto"},
        ]
        self.theme = 0
        self.current = 0
        self.editing = "title"
        self.modified = False
        self.cpos = None              # the text cursor in the part being edited (None: at the end)
        self._cpos_key = None
        self._undo = []
        self._redo = []
        self._undo_kind = None
        self._force_close = False

        self._last_size = (win.w, win.h)
        self._rail_scroll = 0.0
        self._rail_target = 0.0
        self._rail_hover = -1
        self._thumb_cache = {}
        self._dividers = []

        self._fade_t0 = None
        self._fade_from = None
        self._fade_to = None
        self._fade_alpha = 255

        self.menu = ui.MenuBar(win.w, [
            ("Archivo", [
                ("Nueva", self.new),
                ("Abrir... (Ctrl+O)", self.ask_open),
                ("Guardar (Ctrl+S)", self.save),
                ("Guardar como...", self.ask_save),
                None,
                ("Exportar a PDF", lambda: self.export("pdf")),
                ("Exportar a PowerPoint (.pptx)", lambda: self.export("pptx")),
            ]),
            ("Diapositiva", [
                ("Deshacer (Ctrl+Z)", self.undo),
                ("Rehacer (Ctrl+Y)", lambda: self.undo(True)),
                None,
                ("Nueva diapositiva", self.add),
                ("Duplicar diapositiva", self.duplicate),
                ("Borrar diapositiva", self.remove),
                None,
                ("Subir", lambda: self.shift(-1)),
                ("Bajar", lambda: self.shift(1)),
            ]),
            ("Presentacion", [
                ("Iniciar presentacion (F5)", self.present),
                ("Cambiar tema", self.next_theme),
            ]),
        ], height=MENU_H)

        self.form = ui.Form()
        self._build_toolbar()

        try:
            self.open(self.path)
        except (OSError, ValueError):
            pass
        self._update_title()

    @property
    def i(self):
        return self.current

    @i.setter
    def i(self, val):
        if not self.slides:
            self.current = 0
        else:
            self.current = max(0, min(int(val), len(self.slides) - 1))

    # ---- geometry & toolbar ----
    def _rail_width(self):
        return 176 if self.win.w >= 560 else 136

    def _rail_rect(self):
        h = max(40, self.win.h - HEAD_H - STATUS_H)
        return pygame.Rect(0, HEAD_H, self._rail_width(), h)

    def _thumb_metrics(self):
        rw = self._rail_width()
        pad_x = 12
        tw = max(72, rw - pad_x * 2 - 6)
        th = max(40, tw * 9 // 16)
        step = th + 16
        return pad_x, tw, th, step

    def _clamp_rail_scroll(self):
        rail = self._rail_rect()
        _, _, _, step = self._thumb_metrics()
        total = max(0, len(self.slides) * step + 12)
        max_sc = max(0.0, float(total - rail.h))
        self._rail_target = max(0.0, min(max_sc, self._rail_target))
        self._rail_scroll = max(0.0, min(max_sc, self._rail_scroll))

    def _ensure_rail_visible(self):
        rail = self._rail_rect()
        _, _, _, step = self._thumb_metrics()
        top = 10 + self.current * step
        bot = top + step - 8
        if top < self._rail_target:
            self._rail_target = float(max(0, top - 8))
        elif bot > self._rail_target + rail.h:
            self._rail_target = float(bot - rail.h + 8)
        self._clamp_rail_scroll()

    def _build_toolbar(self):
        self.form = ui.Form()
        self._dividers = []
        w = self.win.w
        y = MENU_H + 7
        bh = 30
        f = ui.font(13)
        compact = w < 640
        pad = 12 if compact else 18
        gap = 4 if compact else 6

        w_new = max(76 if compact else 90, ui.width("Nueva diap.", f) + pad)
        w_dup = max(58 if compact else 68, ui.width("Duplicar", f) + pad)
        w_del = max(50 if compact else 58, ui.width("Borrar", f) + pad)
        w_thm = max(58 if compact else 68, ui.width("Tema", f) + (22 if compact else 28))
        w_open = max(48 if compact else 56, ui.width("Abrir", f) + pad)
        w_save = max(58 if compact else 68, ui.width("Guardar", f) + pad)
        w_pres = max(72 if compact else 86, ui.width("Presentar", f) + (14 if compact else 22))

        x = 10
        self.form.add(_ToolPill((x, y, w_new, bh), "Nueva diap.", self.add))
        x += w_new + gap
        self.form.add(_ToolPill((x, y, w_dup, bh), "Duplicar", self.duplicate))
        x += w_dup + gap
        self.form.add(_ToolPill((x, y, w_del, bh), "Borrar", self.remove,
                                enabled_fn=lambda: len(self.slides) > 1))
        x += w_del + gap

        self._dividers.append(x + 2)
        x += 8

        self.form.add(_ToolPill(
            (x, y, w_thm, bh), "Tema", self.next_theme,
            swatch_fn=lambda: (THEMES[self.theme][0], THEMES[self.theme][3]),
        ))

        rx = w - 10 - w_pres
        self.form.add(_ToolPill((rx, y, w_pres, bh), "Presentar", self.present, primary=True))
        rx -= gap + w_save
        self.form.add(_ToolPill((rx, y, w_save, bh), "Guardar", self.save))
        rx -= gap + w_open
        self.form.add(_ToolPill((rx, y, w_open, bh), "Abrir", self.ask_open))

        if rx > x + w_thm + 12:
            self._dividers.append(rx - 6)

    def _sync_size(self):
        cur = (self.win.w, self.win.h)
        if cur != self._last_size:
            self.resized(cur[0], cur[1])

    def resized(self, w, h):
        self._last_size = (w, h)
        self.menu.rect.w = w
        self._build_toolbar()
        self._thumb_cache.clear()
        self._fade_t0 = None
        self._fade_from = None
        self._fade_to = None
        self._clamp_rail_scroll()
        self._ensure_rail_visible()

    def _update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "presentacion.pptx"
        star = " *" if self.modified else ""
        try:
            self.win.set_title("Presentaciones — %s%s" % (name, star))
        except Exception:
            pass

    # ---- slide navigation & fade ----
    def _clamp_current(self):
        if not self.slides:
            self.slides = [{"title": "Nueva diapositiva", "body": ""}]
        self.current = max(0, min(self.current, len(self.slides) - 1))

    def slide(self):
        self._clamp_current()
        return self.slides[self.current]

    def _anims_on(self):
        try:
            from desktop import wm
            wmm = getattr(wm, "wm", None)
            return wmm._anims_on() if wmm else True
        except Exception:
            return True

    def _start_stage_fade(self):
        if not self._anims_on():
            return
        st = self.stage()
        if st.w <= 0 or st.h <= 0:
            return
        try:
            if self._fade_from is None or self._fade_from.get_size() != st.size:
                self._fade_from = pygame.Surface(st.size)
            self.render(self._fade_from, pygame.Rect(0, 0, st.w, st.h), self.slide(), None)
            self._fade_t0 = time.ticks_ms()
            self._fade_alpha = 0
        except Exception:
            self._fade_t0 = None
            self._fade_from = None

    def _select_slide(self, idx, animate=True):
        self._clamp_current()
        idx = max(0, min(idx, len(self.slides) - 1))
        if idx == self.current:
            return
        if animate:
            self._start_stage_fade()
        self.current = idx
        self._ensure_rail_visible()
        _sfx("click")

    def tick(self, now_ms):
        dirty = False
        if self._fade_t0 is not None:
            elapsed = time.ticks_diff(now_ms, self._fade_t0)
            if elapsed < 0:
                elapsed = 0
            if elapsed < FADE_MS:
                t = elapsed / float(FADE_MS)
                ease = t * (2.0 - t)
                self._fade_alpha = max(0, min(255, int(255 * ease)))
                dirty = True
            else:
                self._fade_t0 = None
                self._fade_from = None
                self._fade_alpha = 255
                dirty = True

        diff = self._rail_target - self._rail_scroll
        if abs(diff) > 0.6:
            self._rail_scroll += diff * 0.35
            dirty = True
        elif self._rail_scroll != self._rail_target:
            self._rail_scroll = self._rail_target
            dirty = True

        return dirty

    # ---- undo ----
    def _snap(self, kind=None):
        """Remember the slides before a change (typing in a row is one step)."""
        if kind and kind == self._undo_kind and self._undo:
            return
        self._undo_kind = kind
        self._undo.append(([dict(s) for s in self.slides], self.current, self.theme))
        if len(self._undo) > 60:
            del self._undo[0]
        self._redo = []

    def undo(self, redo=False):
        src, dst = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not src:
            return
        dst.append(([dict(s) for s in self.slides], self.current, self.theme))
        self.slides, self.current, self.theme = src.pop()
        self._undo_kind = None
        self.cpos = None
        self.modified = True
        self._thumb_cache.clear()
        self._clamp_current()
        self._ensure_rail_visible()
        self._update_title()
        _sfx("click")

    # ---- slides ----
    def add(self):
        self._snap()
        self._clamp_current()
        self._start_stage_fade()
        self.slides.insert(self.current + 1, {"title": "Nueva diapositiva", "body": ""})
        self.current += 1
        self.editing = "title"
        self.modified = True
        self._ensure_rail_visible()
        self._update_title()
        _sfx("click")

    def duplicate(self):
        self._snap()
        self._clamp_current()
        self._start_stage_fade()
        cur = self.slide()
        copy = {"title": cur.get("title", ""), "body": cur.get("body", "")}
        self.slides.insert(self.current + 1, copy)
        self.current += 1
        self.modified = True
        self._ensure_rail_visible()
        self._update_title()
        _sfx("click")

    def remove(self):
        if len(self.slides) > 1:
            self._snap()
            self._start_stage_fade()
            del self.slides[self.current]
            self.current = min(self.current, len(self.slides) - 1)
            self.modified = True
            self._thumb_cache.clear()
            self._ensure_rail_visible()
            self._update_title()
            _sfx("click")

    def shift(self, d):
        j = self.current + d
        if 0 <= j < len(self.slides):
            self._snap()
            self.slides[self.current], self.slides[j] = self.slides[j], self.slides[self.current]
            self.current = j
            self.modified = True
            self._ensure_rail_visible()
            self._update_title()
            _sfx("click")

    def next_theme(self):
        self._snap()
        self.theme = (self.theme + 1) % len(THEMES)
        self._thumb_cache.clear()
        self.modified = True
        self._update_title()
        _sfx("click")

    # ---- files ----
    def new(self):
        if self.modified and not getattr(self, "_discard", False):
            def answer(ok):
                if ok:
                    self._discard = True
                    self.new()
                    self._discard = False
            ui.confirm("Presentacion nueva", "Hay cambios sin guardar. Descartarlos?", answer)
            return
        self._undo, self._redo = [], []
        self._start_stage_fade()
        self.slides = [{"title": "Titulo", "body": ""}]
        self.current, self.path = 0, DEFAULT
        self.editing = "title"
        self.modified = False
        self._thumb_cache.clear()
        self._rail_scroll = 0.0
        self._rail_target = 0.0
        self._update_title()
        _sfx("click")

    def _normalize_slides(self, raw_slides):
        out = []
        if isinstance(raw_slides, list):
            for s in raw_slides:
                if isinstance(s, dict):
                    out.append({
                        "title": str(s.get("title", "")),
                        "body": str(s.get("body", "")),
                    })
        return out or [{"title": "Sin titulo", "body": ""}]

    def open(self, path):
        from office import files, powerpoint
        if files.ext(path) == "pptx":
            slides, background = powerpoint.from_pptx(files.read(path))
            if background is not None:
                self.theme = min(
                    range(len(THEMES)),
                    key=lambda idx: sum((a - b) ** 2 for a, b in zip(THEMES[idx][0], background)),
                )
            self.slides = self._normalize_slides(slides)
        else:
            with open(path) as f:
                data = json.load(f)
            self.slides = self._normalize_slides(data.get("slides"))
            self.theme = int(data.get("theme", 0)) % len(THEMES)
        self.path = path
        self.current = 0
        self.editing = "title"
        self.modified = False
        self._thumb_cache.clear()
        self._rail_scroll = 0.0
        self._rail_target = 0.0
        self._fade_t0 = None
        self._fade_from = None
        self._update_title()

    def load(self, path):
        return self.open(path)

    def write(self, path):
        from office import files, powerpoint
        self._clamp_current()
        kind = files.ext(path)
        if kind == "pptx":
            data = powerpoint.to_pptx(self.slides, THEMES[self.theme])
        elif kind == "pdf":
            data = self.pdf(path.rsplit("/", 1)[-1])
        else:
            data = json.dumps({"slides": self.slides, "theme": self.theme})
        files.write(path, data)

    def pdf(self, title):
        """One page per slide, drawn as on the screen (16:9)."""
        from pyos import printing
        pages = []
        for slide in self.slides:
            page = pygame.Surface((1024, 576))
            self.render(page, pygame.Rect(0, 0, 1024, 576), slide)
            pages.append(page)
        return printing.image_pdf(pages, 77, title)

    def save(self):
        _sfx("click")
        try:
            self.write(self.path)
            self.modified = False
            self._update_title()
            ui.toast("guardado: " + self.path)
        except OSError as e:
            ui.toast("no se pudo guardar: %s" % e)

    def ask_save(self):
        def chosen(p):
            from office import files
            if files.ext(p) not in ("pptx", "pdf", "json"):
                p = files.with_ext(p, "pptx")
            if files.ext(p) == "pdf":
                return self.export("pdf", p)
            self.path = p
            self.save()
        ui.ask("Guardar como", "Ruta (.pptx, .pdf o .json):", self.path, chosen)

    def export(self, kind, path=None):
        from office import files
        path = path or files.with_ext(self.path, kind)
        try:
            self.write(path)
            ui.toast("exportado: " + path)
        except OSError as e:
            ui.toast("no se pudo exportar: %s" % e)

    def ask_open(self):
        _sfx("click")

        def chosen(p):
            if not _exists(p):
                ui.toast("no existe: " + p)
                return
            try:
                self.open(p)
                ui.toast("abierto: " + p)
            except (OSError, ValueError, KeyError, TypeError) as e:
                ui.toast("no se pudo abrir: %s" % e)

        ui.ask("Abrir", "Ruta de la presentacion:", self.path, chosen)

    # ---- drawing a slide at any size ----
    def render(self, surf, rect, slide, editing=None, caret=None):
        if rect.w <= 0 or rect.h <= 0:
            return
        bg, title_c, text_c, accent = THEMES[self.theme]
        pygame.draw.rect(surf, bg, rect)
        s = rect.w / 1024.0
        bar_h = max(2, int(10 * s))
        pygame.draw.rect(surf, accent, (rect.x, rect.y, rect.w, bar_h))

        tf = ui.font(_size(44 * s), bold=True)
        bf = ui.font(_size(24 * s))
        x = rect.x + int(70 * s)
        y = rect.y + int(68 * s)
        max_tw = max(20, rect.w - int(140 * s))
        title_str = slide.get("title", "")
        title_lines = ui.wrap(title_str, max_tw, tf)[:2]
        if not title_lines:
            title_lines = [""]

        caret_x, caret_y, caret_h = x, y, tf.get_height()
        if not title_str and editing == "title":
            ph_col = _mix(bg, title_c, 0.35)
            ui.text(surf, "Titulo de la diapositiva", x, y, ph_col, tf, max_w=max_tw)
            y += tf.get_height()
        else:
            at = len(title_str) if caret is None or editing != "title" else caret
            used = 0
            placed = False
            for line in title_lines:
                w_drawn = ui.text(surf, line, x, y, title_c, tf, max_w=max_tw)
                if not placed:
                    caret_x = x + w_drawn + 1
                    caret_y = y
                    if at <= used + len(line):
                        caret_x = x + ui.width(line[:max(0, at - used)], tf) + 1
                        placed = True
                used += len(line) + 1
                y += tf.get_height()

        if editing == "title":
            box_h = max(tf.get_height() + 12, y - rect.y - int(56 * s))
            pygame.draw.rect(surf, accent, (x - 8, rect.y + int(60 * s), rect.w - int(124 * s), box_h), 1)
            cx = min(rect.right - int(66 * s), caret_x)
            pygame.draw.line(surf, accent, (cx, caret_y + 3), (cx, caret_y + caret_h - 3), 2)

        y += int(28 * s)
        body_top = y
        body_str = slide.get("body", "")
        points = body_str.split("\n")
        max_bw = max(20, rect.w - int(190 * s))
        bottom_limit = rect.bottom - int(22 * s)
        b_caret_x, b_caret_y, b_caret_h = x + int(30 * s), y, bf.get_height()

        if not body_str and editing == "body":
            ph_col = _mix(bg, text_c, 0.35)
            pygame.draw.circle(surf, accent, (x + int(8 * s), y + bf.get_height() // 2), max(2, int(6 * s)))
            ui.text(surf, "Escribe los puntos de la diapositiva...", x + int(30 * s), y, ph_col, bf, max_w=max_bw)
            b_caret_x = x + int(30 * s)
            b_caret_y = y
            y += bf.get_height() + int(8 * s)
        else:
            last_idx = len(points) - 1
            at = len(body_str) if caret is None or editing != "body" else caret
            start = 0
            for p_idx, point in enumerate(points):
                here = editing == "body" and start <= at <= start + len(point)
                if here:
                    last_idx = p_idx                         # the caret is in this point
                off = at - start
                start += len(point) + 1
                if not point.strip() and editing != "body":
                    continue
                if y + bf.get_height() > bottom_limit:
                    break
                pygame.draw.circle(surf, accent, (x + int(8 * s), y + bf.get_height() // 2), max(2, int(6 * s)))
                wrapped = ui.wrap(point, max_bw, bf) or [""]
                used = 0
                for line in wrapped:
                    if y + bf.get_height() > bottom_limit:
                        break
                    w_drawn = ui.text(surf, line, x + int(30 * s), y, text_c, bf, max_w=max_bw)
                    if p_idx == last_idx and (not here or used <= off):
                        b_caret_x = x + int(30 * s) + w_drawn + 1
                        if here and off <= used + len(line):
                            b_caret_x = x + int(30 * s) + ui.width(line[:max(0, off - used)], bf) + 1
                        b_caret_y = y
                    used += len(line) + 1
                    y += bf.get_height() + int(6 * s)
                y += int(8 * s)

        if editing == "body":
            bh = max(int(56 * s), min(bottom_limit, y) - body_top + 10)
            pygame.draw.rect(surf, accent, (x - 8, body_top - 6, rect.w - int(124 * s), bh), 1)
            cx = min(rect.right - int(66 * s), b_caret_x)
            pygame.draw.line(surf, accent, (cx, b_caret_y + 2), (cx, b_caret_y + b_caret_h - 2), 2)

    def stage(self):
        rw = self._rail_width()
        avail_w = max(120, self.win.w - rw - 40)
        avail_h = max(80, self.win.h - HEAD_H - STATUS_H - 28)
        w = avail_w
        h = w * 9 // 16
        if h > avail_h:
            h = avail_h
            w = h * 16 // 9
        x = rw + (self.win.w - rw - w) // 2
        y = HEAD_H + (self.win.h - HEAD_H - STATUS_H - h) // 2
        return pygame.Rect(x, y, w, h)

    def _get_thumb(self, slide, tw, th):
        key = (slide.get("title", ""), slide.get("body", ""), self.theme, tw, th)
        surf = self._thumb_cache.get(key)
        if surf is None:
            if len(self._thumb_cache) > 64:
                self._thumb_cache.clear()
            surf = pygame.Surface((tw, th))
            self.render(surf, pygame.Rect(0, 0, tw, th), slide)
            self._thumb_cache[key] = surf
        return surf

    def draw(self, surf):
        self._sync_size()
        self._clamp_current()
        pal = _palette()
        surf.fill(pal["canvas_bg"])

        # 1. Left thumbnail rail (drawn before header/status so edges clip cleanly)
        rail = self._rail_rect()
        pygame.draw.rect(surf, pal["rail_bg"], rail)
        pad_x, tw, th, step = self._thumb_metrics()
        scroll_y = int(round(self._rail_scroll))
        nf = ui.font(11, bold=True)

        for idx, sl in enumerate(self.slides):
            ry = rail.y + 10 + idx * step - scroll_y
            if ry + th < rail.y - 4 or ry > rail.bottom + 4:
                continue
            r = pygame.Rect(pad_x, ry, tw, th)
            active = idx == self.current
            hovered = idx == self._rail_hover

            if active:
                ui.box(surf, r.inflate(8, 8), T.SELECT, T.ACCENT, 8)
            elif hovered:
                ui.box(surf, r.inflate(6, 6), pal["card_bg"], pal["card_hover"], 7)
            else:
                ui.box(surf, r.inflate(4, 4), pal["card_bg"], pal["card_border"], 6)

            thumb = self._get_thumb(sl, tw, th)
            surf.blit(thumb, r.topleft)
            pygame.draw.rect(surf, T.ACCENT if active else pal["card_border"], r, 2 if active else 1)

            # Slide number pill badge
            num_s = str(idx + 1)
            bw = max(18, ui.width(num_s, nf) + 10)
            br = pygame.Rect(r.x + 4, r.bottom - 18, bw, 15)
            ui.box(surf, br, T.ACCENT if active else pal["badge_bg"], None, 5)
            ui.text(surf, num_s, br.centerx, br.y + (br.h - nf.get_height()) // 2,
                    T.ACCENT_TEXT if active else pal["num_fg"], nf, center=True)

        # Rail scrollbar pill if overflowing
        total_h = len(self.slides) * step + 12
        if total_h > rail.h and rail.h > 20:
            track_h = rail.h - 12
            bar_h = max(20, track_h * rail.h // total_h)
            max_sc = max(1, total_h - rail.h)
            bar_y = rail.y + 6 + (track_h - bar_h) * scroll_y // max_sc
            pygame.draw.rect(surf, T.MUTED, (rail.right - 6, bar_y, 3, bar_h), 0, 2)

        pygame.draw.line(surf, T.DIVIDER, (rail.right - 1, rail.y), (rail.right - 1, rail.bottom))

        # 2. Main slide canvas stage
        st = self.stage()
        if pal["shadow"] is not None:
            ui.box(surf, (st.x + 3, st.y + 5, st.w, st.h), pal["shadow"], None, 4)

        if self._fade_from is not None and self._fade_t0 is not None and self._fade_from.get_size() == st.size:
            if self._fade_to is None or self._fade_to.get_size() != st.size:
                self._fade_to = pygame.Surface(st.size)
            self.render(self._fade_to, pygame.Rect(0, 0, st.w, st.h), self.slide(), self.editing, self._caret())
            surf.blit(self._fade_from, st.topleft)
            self._fade_to.set_alpha(self._fade_alpha)
            surf.blit(self._fade_to, st.topleft)
            self._fade_to.set_alpha(255)
        else:
            self.render(surf, st, self.slide(), self.editing, self._caret())

        pygame.draw.rect(surf, pal["slide_border"], st, 1)

        # 3. Top Liquid Glass toolbar & menu bar (covers any top-scrolled rail overflow)
        pygame.draw.rect(surf, pal["toolbar_bg"], (0, MENU_H, self.win.w, TOOL_H))
        if not glass.is_contrast():
            sh = glass.panel(self.win.w, TOOL_H, radius=0, alpha=95, border=False)
            surf.blit(sh, (0, MENU_H))
        pygame.draw.line(surf, T.DIVIDER, (0, HEAD_H - 1), (self.win.w, HEAD_H - 1))
        for dx in self._dividers:
            pygame.draw.line(surf, T.DIVIDER, (dx, MENU_H + 9), (dx, HEAD_H - 9))

        self.form.draw(surf)
        self.menu.rect.w = self.win.w
        self.menu.draw(surf)

        # 4. Bottom status bar
        sy = self.win.h - STATUS_H
        pygame.draw.rect(surf, pal["status_bg"], (0, sy, self.win.w, STATUS_H))
        pygame.draw.line(surf, T.DIVIDER, (0, sy), (self.win.w, sy))

        sf = ui.font(12)
        ty = sy + (STATUS_H - sf.get_height()) // 2
        x = 12
        counter = "Diapositiva %d de %d" % (self.current + 1, len(self.slides))
        x += ui.text(surf, counter, x, ty, T.TEXT, sf) + 12

        mode_lbl = "Titulo" if self.editing == "title" else "Texto"
        mw = ui.width(mode_lbl, sf) + 14
        ui.box(surf, (x, sy + 4, mw, STATUS_H - 8), T.SELECT, None, 6)
        ui.text(surf, mode_lbl, x + mw // 2, ty, T.ACCENT if not glass.is_contrast() else T.TEXT, sf, center=True)
        x += mw + 8

        tname = THEME_NAMES[self.theme % len(THEME_NAMES)]
        tw_lbl = ui.width(tname, sf) + 24
        ui.box(surf, (x, sy + 4, tw_lbl, STATUS_H - 8), pal["badge_bg"], T.DIVIDER, 6)
        pygame.draw.circle(surf, THEMES[self.theme][3], (x + 9, sy + STATUS_H // 2), 4)
        ui.text(surf, tname, x + 17, ty, T.MUTED, sf)
        x += tw_lbl + 12

        fname = (self.path.rsplit("/", 1)[-1] if self.path else "presentacion.pptx") + (" *" if self.modified else "")
        fw = ui.width(fname, sf)
        if self.win.w - x - fw > 220:
            ui.text(surf, "Tab cambiar · PageUp/Dn · F5 presentar", x, ty, T.MUTED, sf)
        if self.win.w - fw - 12 > x:
            ui.text(surf, fname, self.win.w - fw - 12, ty, T.MUTED, sf)

    # ---- presenting: fullscreen with smooth fade transitions ----
    def _render_present_frame(self, target, idx, total):
        self.render(target, target.get_rect(), self.slides[idx])
        badge = "%d / %d" % (idx + 1, total)
        f = ui.font(15, bold=True)
        bw = max(56, ui.width(badge, f) + 22)
        bh = 28
        bx = target.get_width() - bw - 18
        by = target.get_height() - bh - 16
        target.blit(glass.panel(bw, bh, 14, 165), (bx, by))
        ui.text(target, badge, bx + bw // 2, by + (bh - f.get_height()) // 2,
                T.GLASS_TEXT, f, center=True)

    def present(self):
        from desktop import wm
        wmm = getattr(wm, "wm", None)
        screen = getattr(wmm, "screen", None) if wmm else None
        if screen is None:
            return
        _sfx("click")
        self._clamp_current()
        sw, sh = screen.get_size()
        clock = pygame.time.Clock()
        i = self.current
        n = len(self.slides)
        fade_ms = 240 if self._anims_on() else 0

        cur_surf = pygame.Surface((sw, sh))
        prev_surf = pygame.Surface((sw, sh))
        fade_buf = pygame.Surface((sw, sh))
        self._render_present_frame(cur_surf, i, n)
        prev_surf.fill((0, 0, 0))
        fade_t0 = time.ticks_ms() if fade_ms > 0 else None
        dirty = True

        while True:
            now = time.ticks_ms()
            fading = False
            if fade_t0 is not None and fade_ms > 0:
                elapsed = time.ticks_diff(now, fade_t0)
                if elapsed < 0:
                    elapsed = 0
                if elapsed < fade_ms:
                    fading = True
                    dirty = True
                else:
                    fade_t0 = None
                    dirty = True

            if dirty:
                if fading:
                    t = min(1.0, time.ticks_diff(now, fade_t0) / float(fade_ms))
                    ease = t * (2.0 - t)
                    screen.blit(prev_surf, (0, 0))
                    fade_buf.blit(cur_surf, (0, 0))
                    fade_buf.set_alpha(max(0, min(255, int(255 * ease))))
                    screen.blit(fade_buf, (0, 0))
                else:
                    screen.blit(cur_surf, (0, 0))
                pygame.display.flip()
                dirty = False

            for ev in pygame.event.get():
                if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_q)):
                    self.current = i
                    self._ensure_rail_visible()
                    wmm.dirty = True
                    return
                forward = (ev.type == pygame.KEYDOWN and ev.key in (
                    pygame.K_RIGHT, pygame.K_DOWN, pygame.K_SPACE, pygame.K_PAGEDOWN, pygame.K_RETURN
                )) or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
                back = (ev.type == pygame.KEYDOWN and ev.key in (
                    pygame.K_LEFT, pygame.K_UP, pygame.K_PAGEUP
                )) or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3)
                home = ev.type == pygame.KEYDOWN and ev.key == pygame.K_HOME
                end = ev.type == pygame.KEYDOWN and ev.key == pygame.K_END

                nxt = None
                if forward:
                    if i + 1 >= n:
                        self.current = i
                        self._ensure_rail_visible()
                        wmm.dirty = True
                        return
                    nxt = i + 1
                elif back and i > 0:
                    nxt = i - 1
                elif home and i != 0:
                    nxt = 0
                elif end and i != n - 1:
                    nxt = n - 1

                if nxt is not None:
                    _sfx("click")
                    prev_surf.blit(cur_surf, (0, 0))
                    i = nxt
                    self._render_present_frame(cur_surf, i, n)
                    fade_t0 = time.ticks_ms() if fade_ms > 0 else None
                    dirty = True

            clock.tick(60 if fading else 24)

    # ---- events ----
    def _rail_hit(self, pos):
        rail = self._rail_rect()
        if not rail.collidepoint(pos):
            return -1
        pad_x, tw, th, step = self._thumb_metrics()
        if not (pad_x - 4 <= pos[0] <= pad_x + tw + 4):
            return -1
        rel_y = pos[1] - rail.y - 10 + int(round(self._rail_scroll))
        if rel_y < 0:
            return -1
        idx = rel_y // step
        rem = rel_y % step
        if 0 <= idx < len(self.slides) and rem <= th + 4:
            return idx
        return -1

    def _caret(self):
        """The cursor position in the text being edited."""
        key = "title" if self.editing == "title" else "body"
        if self._cpos_key != (self.current, self.editing) or self.cpos is None:
            self._cpos_key = (self.current, self.editing)
            self.cpos = len(self.slide().get(key, ""))
        return min(self.cpos, len(self.slide().get(key, "")))

    def _edit(self, sl, key, text, cpos, kind):
        self._snap(kind)
        sl[key] = text
        self.cpos = cpos
        self.modified = True
        self._update_title()

    def close(self):
        if self.modified and not self._force_close:
            from desktop import wm

            def answer(discard):
                if discard:
                    self._force_close = True
                    wm.wm.close(self.win)
            ui.confirm("Presentacion sin guardar", "Hay cambios sin guardar. Cerrar sin guardar?", answer)
            return False
        return True

    def event(self, ev, pos):
        if self.menu.event(ev, pos) or self.form.event(ev, pos):
            return True

        if ev.type == pygame.MOUSEMOTION:
            nh = self._rail_hit(pos) if pos else -1
            if nh != self._rail_hover:
                self._rail_hover = nh
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            rail = self._rail_rect()
            if rail.collidepoint(pos):
                if ev.button in (4, 5):
                    _, _, _, step = self._thumb_metrics()
                    delta = -step // 2 if ev.button == 4 else step // 2
                    self._rail_target += delta
                    self._clamp_rail_scroll()
                    return True
                if ev.button == 1:
                    idx = self._rail_hit(pos)
                    if idx >= 0:
                        self._select_slide(idx)
                        return True
            if ev.button == 1:
                st = self.stage()
                if st.collidepoint(pos):
                    new_part = "title" if pos[1] < st.y + st.h * 0.28 else "body"
                    if new_part != self.editing:
                        self.editing = new_part
                        _sfx("click")
                    return True

        if ev.type == pygame.KEYDOWN:
            key = "title" if self.editing == "title" else "body"
            sl = self.slide()
            s = sl.get(key, "")
            c = self._caret()
            if ui.ctrl(ev) and ev.key in (pygame.K_z, pygame.K_y):
                self.undo(redo=ev.key == pygame.K_y or ui.shift(ev))
                return True
            if ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END, pygame.K_UP, pygame.K_DOWN):
                self._undo_kind = None
                if ev.key == pygame.K_LEFT:
                    self.cpos = max(0, c - 1)
                elif ev.key == pygame.K_RIGHT:
                    self.cpos = min(len(s), c + 1)
                else:
                    ls = s.rfind("\n", 0, c) + 1              # where this point (line) starts
                    le = s.find("\n", c)
                    le = len(s) if le < 0 else le
                    if ev.key == pygame.K_HOME:
                        self.cpos = ls
                    elif ev.key == pygame.K_END:
                        self.cpos = le
                    elif ev.key == pygame.K_UP:
                        if ls == 0:
                            self.cpos = 0
                        else:
                            pls = s.rfind("\n", 0, ls - 1) + 1
                            self.cpos = min(pls + c - ls, ls - 1)
                    elif le == len(s):
                        self.cpos = len(s)
                    else:
                        nle = s.find("\n", le + 1)
                        nle = len(s) if nle < 0 else nle
                        self.cpos = min(le + 1 + c - ls, nle)
                return True
            if ev.key == pygame.K_DELETE:
                if c < len(s):
                    self._edit(sl, key, s[:c] + s[c + 1:], c, "del")
                return True

            if ev.key == pygame.K_F5:
                self.present()
                return True
            if ev.key == pygame.K_PAGEDOWN:
                self._select_slide(self.current + 1)
                return True
            if ev.key == pygame.K_PAGEUP:
                self._select_slide(self.current - 1)
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_s:
                if ui.shift(ev):
                    self.ask_save()
                else:
                    self.save()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_o:
                self.ask_open()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_d:
                self.duplicate()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_n:
                self.new()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_m:
                self.add()
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_c:
                clipboard.set(s)
                return True
            if ui.ctrl(ev) and ev.key == pygame.K_v:
                pasted = clipboard.get() or ""
                if key == "title":
                    pasted = pasted.replace("\n", " ")
                if pasted:
                    self._edit(sl, key, s[:c] + pasted + s[c:], c + len(pasted), None)
                return True
            if ev.key == pygame.K_TAB:
                self.editing = "body" if self.editing == "title" else "title"
                _sfx("click")
                return True
            if ev.key == pygame.K_BACKSPACE:
                if c:
                    self._edit(sl, key, s[:c - 1] + s[c:], c - 1, "bs")
                return True
            if ev.key == pygame.K_RETURN:
                if key == "title":
                    self.editing = "body"
                else:
                    self._edit(sl, key, s[:c] + "\n" + s[c:], c + 1, None)
                return True
            if ui.is_text_key(ev):
                self._edit(sl, key, s[:c] + ev.unicode + s[c:], c + len(ev.unicode), "type")
                return True
            return False

        return False


def _size(px):
    """The nearest font size the system has."""
    return min((11, 13, 15, 18, 24, 32, 44), key=lambda s: abs(s - px))


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False
