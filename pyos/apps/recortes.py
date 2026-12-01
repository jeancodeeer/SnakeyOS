# pyos-app
# name: Recortes
# icon: recortes
# mode: window
#
# Screenshots: the whole screen, or the active window behind this one, now or
# after a 3-second countdown. Pictures are saved as BMP in /disk/Imagenes.
import os
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

FOLDER = "/disk/Imagenes"


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _ticks_add(t, dt):
    if hasattr(time, "ticks_add"):
        return time.ticks_add(t, dt)
    return t + dt


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _fmt_bytes(n):
    if n < 1024:
        return "%d B" % n
    if n < 1048576:
        return "%.1f KB" % (n / 1024.0)
    return "%.2f MB" % (n / 1048576.0)


def _draw_icon(surf, kind, x, y, col):
    if kind == "screen":
        pygame.draw.rect(surf, col, (x, y + 1, 13, 9), 1)
        pygame.draw.line(surf, col, (x + 6, y + 10), (x + 6, y + 12))
        pygame.draw.line(surf, col, (x + 3, y + 12), (x + 9, y + 12))
    elif kind == "window":
        pygame.draw.rect(surf, col, (x, y + 1, 13, 10), 1)
        pygame.draw.line(surf, col, (x + 1, y + 4), (x + 11, y + 4))
    elif kind == "delay":
        pygame.draw.circle(surf, col, (x + 6, y + 6), 5, 1)
        pygame.draw.line(surf, col, (x + 6, y + 6), (x + 6, y + 3))
        pygame.draw.line(surf, col, (x + 6, y + 6), (x + 9, y + 6))
    elif kind == "copy":
        pygame.draw.rect(surf, col, (x + 3, y + 1, 8, 9), 1)
        pygame.draw.rect(surf, col, (x + 1, y + 3, 8, 9), 1)
    elif kind == "open":
        pygame.draw.rect(surf, col, (x, y + 1, 13, 10), 1)
        pygame.draw.line(surf, col, (x + 2, y + 9), (x + 5, y + 5))
        pygame.draw.line(surf, col, (x + 5, y + 5), (x + 8, y + 8))
        pygame.draw.line(surf, col, (x + 8, y + 8), (x + 10, y + 6))
        pygame.draw.line(surf, col, (x + 10, y + 6), (x + 11, y + 9))


class App(Base):
    title = "Recortes"
    size = (640, 440)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self.delay = 0
        self.pending = None
        self.target = None
        self.shot = None              # alias of cached preview thumbnail
        self.path = None

        self._source = None           # full-res captured Surface (only rescaled on capture/resize)
        self._thumb = None            # cached scaled preview thumbnail
        self._thumb_key = None
        self._thumb_rect = None
        self._pic_size = None
        self._file_size = 0
        self._capture_kind = ""
        self._last_countdown = -1

        self._pills = []
        self._hover_idx = -1
        self._down_idx = -1
        self._last_thumb_click = 0
        self._bar_rect = pygame.Rect(12, 10, 100, 46)
        self._preview_rect = pygame.Rect(12, 66, 100, 200)
        self._status_rect = pygame.Rect(12, 300, 100, 54)
        self._layout(self.win.w, self.win.h)

    def _build_pills(self):
        delay_lbl = "Retraso: %ds" % self.delay
        has_shot = self.path is not None
        return [
            {
                "id": "screen",
                "icon": "screen",
                "label": "Pantalla completa",
                "fn": lambda: self.start("screen"),
                "primary": True,
                "active": False,
                "enabled": True,
                "rect": pygame.Rect(0, 0, 0, 0),
            },
            {
                "id": "window",
                "icon": "window",
                "label": "Ventana activa",
                "fn": lambda: self.start("window"),
                "primary": False,
                "active": False,
                "enabled": True,
                "rect": pygame.Rect(0, 0, 0, 0),
            },
            {
                "id": "delay",
                "icon": "delay",
                "label": delay_lbl,
                "fn": self.cycle_delay,
                "primary": False,
                "active": self.delay > 0,
                "enabled": True,
                "rect": pygame.Rect(0, 0, 0, 0),
            },
            {
                "id": "copy",
                "icon": "copy",
                "label": "Copiar ruta",
                "fn": self.copy_path,
                "primary": False,
                "active": False,
                "enabled": has_shot,
                "rect": pygame.Rect(0, 0, 0, 0),
            },
            {
                "id": "open",
                "icon": "open",
                "label": "Abrir en Imagenes",
                "fn": self.open_image,
                "primary": False,
                "active": False,
                "enabled": has_shot,
                "rect": pygame.Rect(0, 0, 0, 0),
            },
        ]

    def _layout(self, w, h):
        w = max(240, int(w))
        h = max(200, int(h))
        pills = self._build_pills()
        f = ui.font(12, bold=True)
        pad_x, pad_y = 10, 8
        gap_x, gap_y = 6, 6
        pill_h = 30
        max_row_w = max(120, w - 24 - 2 * pad_x)

        rows = [[]]
        row_w = 0
        for p in pills:
            pw = min(max_row_w, ui.width(p["label"], f) + 36)
            p["w"] = pw
            need = pw if not rows[-1] else row_w + gap_x + pw
            if rows[-1] and need > max_row_w:
                rows.append([p])
                row_w = pw
            else:
                rows[-1].append(p)
                row_w = need

        bar_h = len(rows) * pill_h + (len(rows) - 1) * gap_y + 2 * pad_y
        self._bar_rect = pygame.Rect(12, 10, w - 24, bar_h)

        ry = self._bar_rect.y + pad_y
        for row in rows:
            rx = self._bar_rect.x + pad_x
            for p in row:
                p["rect"] = pygame.Rect(rx, ry, p["w"], pill_h)
                rx += p["w"] + gap_x
            ry += pill_h + gap_y
        self._pills = pills

        status_h = 54
        status_y = max(self._bar_rect.bottom + 70, h - status_h - 10)
        self._status_rect = pygame.Rect(12, status_y, w - 24, status_h)
        prev_y = self._bar_rect.bottom + 10
        prev_h = max(50, self._status_rect.y - 10 - prev_y)
        self._preview_rect = pygame.Rect(12, prev_y, w - 24, prev_h)

        self._rebuild_thumb()

    def _rebuild_thumb(self):
        if self._source is None:
            self._thumb = None
            self.shot = None
            self._thumb_key = None
            self._thumb_rect = None
            return
        area = self._preview_rect
        avail_w = max(24, area.w - 28)
        avail_h = max(24, area.h - 24)
        pw, ph = self._source.get_size()
        pw, ph = max(1, pw), max(1, ph)
        scale = min(avail_w / pw, avail_h / ph, 1.0)
        tw = max(1, int(round(pw * scale)))
        th = max(1, int(round(ph * scale)))
        key = (id(self._source), tw, th)
        if self._thumb is None or self._thumb_key != key:
            self._thumb = pygame.transform.scale(self._source, (tw, th))
            self._thumb_key = key
            self.shot = self._thumb
        self._thumb_rect = pygame.Rect(
            area.centerx - tw // 2,
            area.centery - th // 2,
            tw,
            th,
        )

    def resized(self, w, h):
        self._hover_idx = -1
        self._down_idx = -1
        self._layout(w, h)

    def cycle_delay(self):
        self.delay = 3 if self.delay == 0 else 0
        self._layout(self.win.w, self.win.h)

    def start(self, what):
        from desktop import wm
        self.target = None
        if what == "window":
            others = [w for w in wm.wm.windows if w is not self.win and not w.minimized]
            if not others:
                ui.toast("No hay otra ventana abierta")
                return
            self.target = others[-1]
            self._capture_kind = "Ventana activa"
        else:
            self._capture_kind = "Pantalla completa"
        self.win.minimized = True
        wait_ms = 350 if self.delay == 0 else self.delay * 1000
        self.pending = _ticks_add(time.ticks_ms(), wait_ms)
        self._last_countdown = -1
        wm.wm.dirty = True

    def tick(self, now):
        if self.pending is None:
            return False
        rem = time.ticks_diff(self.pending, now)
        if rem > 0:
            if self.delay > 0:
                from desktop import wm
                w = wm.wm
                if rem <= 150:
                    if w.caption[0] and w.caption[0].startswith("Captura en "):
                        w.caption = ("", 0)
                        w.dirty = True
                else:
                    secs = (rem + 999) // 1000
                    if secs != self._last_countdown:
                        self._last_countdown = secs
                        w.subtitle("Captura en %d s..." % secs, ms=1100)
            return False

        from desktop import wm, theme
        self.pending = None
        self._last_countdown = -1
        w = wm.wm

        # Clear transient countdown/toast banners before rendering the clean frame
        if w.caption[0] and w.caption[0].startswith("Captura en "):
            w.caption = ("", 0)
        if w.notice[0]:
            w.notice = ("", 0, 0)

        if self.target is not None:
            if self.target not in w.windows or self.target.minimized:
                self.target = None
                self.win.minimized = False
                w.focus(self.win)
                w.dirty = True
                ui.toast("La ventana ya no esta visible")
                return True

        w.draw()
        if self.target is not None:
            t = self.target
            rect = pygame.Rect(t.x, t.y, t.w, t.h + theme.TITLE_H).clip(w.screen.get_rect())
            if rect.w <= 0 or rect.h <= 0:
                self.target = None
                self.win.minimized = False
                w.focus(self.win)
                w.dirty = True
                ui.toast("La ventana esta fuera de pantalla")
                return True
            picture = pygame.Surface(rect.size)
            picture.blit(w.screen, (0, 0), rect)
        else:
            picture = w.screen.copy()

        try:
            os.mkdir(FOLDER)
        except OSError:
            pass
        n = 1
        while _exists("%s/Captura %d.bmp" % (FOLDER, n)):
            n += 1
        self.path = "%s/Captura %d.bmp" % (FOLDER, n)
        pygame.image.save(picture, self.path)

        self._pic_size = picture.get_size()
        try:
            self._file_size = os.stat(self.path)[6]
        except OSError:
            self._file_size = 0
        self._source = picture
        self._thumb = None
        self._thumb_key = None
        self._layout(self.win.w, self.win.h)

        self.win.minimized = False
        w.focus(self.win)
        w.dirty = True
        _sfx("screenshot")
        ui.toast("Captura guardada")
        return True

    def copy_path(self):
        if not self.path:
            ui.toast("Primero haz una captura")
            return
        try:
            from desktop import clipboard
            clipboard.set(self.path)
            ui.toast("Ruta copiada")
        except Exception:
            pass

    def open_image(self):
        if not self.path:
            ui.toast("Primero haz una captura")
            return
        from desktop import wm
        wm.wm.launch("images", self.path)

    def _draw_pill(self, surf, p, idx, f):
        r = p["rect"]
        hovered = idx == self._hover_idx
        down = idx == self._down_idx
        enabled = p["enabled"]
        rad = r.h // 2

        if p["primary"]:
            if down:
                fill = tuple(max(0, c - 24) for c in T.ACCENT)
            elif hovered:
                fill = tuple(min(255, c + 16) for c in T.ACCENT)
            else:
                fill = T.ACCENT
            border = None
            fg = T.ACCENT_TEXT
        elif p["active"]:
            fill = T.SELECT
            border = T.ACCENT
            fg = T.TEXT
        elif not enabled:
            fill = T.BUTTON
            border = T.DIVIDER
            fg = T.MUTED
        else:
            if down:
                fill = T.SELECT
            elif hovered:
                fill = T.BUTTON_HI
            else:
                fill = T.BUTTON
            border = T.FIELD_BORDER
            fg = T.TEXT

        ui.box(surf, r, fill, border, rad)
        if p["primary"] and r.w > 16 and not glass.is_contrast():
            hi = tuple(min(255, c + 40) for c in fill[:3])
            pygame.draw.line(surf, hi, (r.x + rad // 2, r.y + 1), (r.right - rad // 2 - 1, r.y + 1))

        ix = r.x + 11
        iy = r.y + (r.h - 13) // 2
        _draw_icon(surf, p["icon"], ix, iy, fg)
        tx = ix + 18
        tw = max(10, r.right - tx - 8)
        ty = r.y + (r.h - f.get_height()) // 2
        ui.text(surf, p["label"], tx, ty, fg, f, max_w=tw)

    def _draw_empty(self, surf, area):
        cx, cy = area.centerx, area.centery - 18
        bw, bh = 54, 38
        bx, by = cx - bw // 2, cy - bh // 2
        col = T.MUTED
        arm = 11
        # Viewfinder corner brackets (lines only, no temp surface allocation)
        for (px, py), (dx, dy) in (
            ((bx, by), (1, 1)),
            ((bx + bw, by), (-1, 1)),
            ((bx, by + bh), (1, -1)),
            ((bx + bw, by + bh), (-1, -1)),
        ):
            pygame.draw.line(surf, col, (px, py), (px + dx * arm, py), 2)
            pygame.draw.line(surf, col, (px, py), (px, py + dy * arm), 2)
        pygame.draw.circle(surf, T.ACCENT, (cx, cy), 9, 2)
        pygame.draw.circle(surf, T.ACCENT, (cx, cy), 3)

        f_title = ui.font(15, bold=True)
        f_sub = ui.font(12)
        f_hint = ui.font(11)
        ui.text(surf, "Listo para capturar", cx, by + bh + 12, T.TEXT, f_title, area.w - 24, center=True)
        ui.text(surf, "Elige pantalla completa o ventana activa", cx, by + bh + 34, T.MUTED, f_sub, area.w - 24, center=True)
        if area.h >= 190:
            ui.text(surf, "Enter: Pantalla  ·  W: Ventana  ·  D: Retraso", cx, area.bottom - 24, T.MUTED, f_hint, area.w - 24, center=True)

    def _draw_status(self, surf):
        sr = self._status_rect
        surf.blit(glass.panel(sr.w, sr.h, 12, 175), sr.topleft)
        f_main = ui.font(13, bold=True)
        f_sub = ui.font(11)

        if self.path:
            dot = T.GREEN
            pygame.draw.circle(surf, dot, (sr.x + 16, sr.y + 18), 4)
            size_txt = _fmt_bytes(self._file_size)
            dims_txt = "%dx%d px" % self._pic_size if self._pic_size else ""
            meta = "  ·  ".join([s for s in (self._capture_kind, dims_txt, size_txt) if s])
            show_meta = bool(meta and sr.w > 340)
            mw = (ui.width(meta, f_sub) + 18) if show_meta else 0
            text_max_w = max(60, sr.w - 42 - mw)
            ui.text(surf, self.path, sr.x + 28, sr.y + 10, T.TEXT, f_main, max_w=text_max_w)
            ui.text(surf, "Guardada en /disk/Imagenes · Doble clic en la vista previa para abrir",
                    sr.x + 28, sr.y + 30, T.MUTED, f_sub, max_w=text_max_w)
            if show_meta:
                ui.text(surf, meta, sr.right - mw + 6, sr.y + 19, T.MUTED, f_sub)
        else:
            pygame.draw.circle(surf, T.ACCENT, (sr.x + 16, sr.y + 18), 4)
            ui.text(surf, "Sin capturas todavia", sr.x + 28, sr.y + 10, T.TEXT, f_main, max_w=sr.w - 40)
            ui.text(surf, "Guardado automatico en %s (BMP) · Retraso actual: %ds" % (FOLDER, self.delay),
                    sr.x + 28, sr.y + 30, T.MUTED, f_sub, max_w=sr.w - 40)

    def draw(self, surf):
        surf.fill(T.WIN_BG)

        # Liquid Glass action bar
        br = self._bar_rect
        surf.blit(glass.panel(br.w, br.h, 12, 185), br.topleft)
        f_btn = ui.font(12, bold=True)
        for i, p in enumerate(self._pills):
            self._draw_pill(surf, p, i, f_btn)

        # Preview canvas
        area = self._preview_rect
        if glass.is_contrast():
            canvas_bg = T.FIELD
        elif glass.is_dark():
            canvas_bg = (20, 23, 30)
        else:
            canvas_bg = (236, 240, 246)
        ui.box(surf, area, canvas_bg, T.FIELD_BORDER, 12)

        if self._thumb is not None and self._thumb_rect is not None:
            tr = self._thumb_rect
            surf.blit(self._thumb, tr.topleft)
            pygame.draw.rect(surf, T.FIELD_BORDER, tr.inflate(2, 2), 1)
        else:
            self._draw_empty(surf, area)

        # Liquid Glass status card
        self._draw_status(surf)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nh = -1
            for i, p in enumerate(self._pills):
                if p["enabled"] and ui.inside(p["rect"], pos):
                    nh = i
                    break
            if nh != self._hover_idx:
                self._hover_idx = nh
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for i, p in enumerate(self._pills):
                if p["enabled"] and ui.inside(p["rect"], pos):
                    self._down_idx = i
                    return True
            if self._thumb_rect and ui.inside(self._thumb_rect, pos):
                now = time.ticks_ms()
                if self._last_thumb_click and time.ticks_diff(now, self._last_thumb_click) < 450:
                    self._last_thumb_click = 0
                    self.open_image()
                else:
                    self._last_thumb_click = now
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self._down_idx >= 0:
            idx = self._down_idx
            self._down_idx = -1
            if 0 <= idx < len(self._pills):
                p = self._pills[idx]
                if p["enabled"] and ui.inside(p["rect"], pos):
                    _sfx("click")
                    p["fn"]()
            return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            ctrl = ui.ctrl(ev)
            if k in (pygame.K_RETURN, pygame.K_F5, pygame.K_1):
                self.start("screen")
                return True
            if k in (pygame.K_w, pygame.K_2) and not ctrl:
                self.start("window")
                return True
            if k in (pygame.K_d, pygame.K_t) and not ctrl:
                self.cycle_delay()
                return True
            if k == pygame.K_c:
                self.copy_path()
                return True
            if k == pygame.K_o:
                self.open_image()
                return True
        return False

    def close(self):
        self.pending = None
        self.target = None
        self._source = None
        self._thumb = None
        self.shot = None
        return True
