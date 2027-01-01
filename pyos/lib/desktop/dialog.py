# Small modal windows: ask for a name, confirm something, show a message.
# Opened with wm.wm.ask(...), wm.wm.confirm(...); drawn above everything.
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass, soft


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


_dim = {}


class Dialog:
    def __init__(self, wm, title, message, text=None, buttons=(("Aceptar", True),), on_done=None):
        self.wm, self.title, self.message, self.on_done = wm, title, message, on_done
        self.lines = ui.wrap(message, 376, ui.font(13))[:6]
        height = (182 if text is not None else 150) + 18 * max(0, len(self.lines) - 1)
        self.rect = pygame.Rect((T.SCREEN[0] - 420) // 2, (T.SCREEN[1] - height) // 2 - 40, 420, height)
        self.form = ui.Form()
        self.field = None
        if text is not None:
            self.field = self.form.add(ui.Field((20, height - 110, 380, 32), text, lambda s: self.done(True)))
            self.field.focus = True
            dot = text.rfind(".")
            self.field.select(0, dot if dot > 0 else len(text))        # the name, not its extension
        x = self.rect.w - 20
        for label, value in reversed(buttons):
            w = max(96, ui.width(label) + 30)
            x -= w
            self.form.add(ui.Button((x, self.rect.h - 48, w, 32), label,
                                    lambda v=value: self.done(v), primary=value is True))
            x -= 10
        self._bg_key = None
        self._bg_surf = None
        _sfx("open")

    def done(self, value):
        _sfx("click")
        self.wm.dialog = None
        self.wm.dirty = True
        if self.on_done:
            try:
                if self.field is not None:
                    if value is True:
                        self.on_done(self.field.text)
                else:
                    self.on_done(value)
            except Exception as e:
                self.wm.error(e)

    def _panel(self):
        r = self.rect
        key = (r.w, r.h, getattr(T, "mode", "claro"))
        if self._bg_key != key:
            contrast = glass.is_contrast()
            self._bg_surf = soft.tile(r.w, r.h, 14, T.WIN_BG + (255,),
                                      (255, 255, 255, 255) if contrast else T.WIN_BORDER + (255,))
            self._bg_key = key
        return self._bg_surf

    def draw(self, scr):
        r = self.rect
        if _dim.get("size") != scr.get_size():               # the desktop behind a question goes dim
            layer = pygame.Surface(scr.get_size(), SRCALPHA)
            layer.fill((8, 12, 24, 90))
            _dim["size"], _dim["layer"] = scr.get_size(), layer
        scr.blit(_dim["layer"], (0, 0))
        glass.drop_shadow(scr, r.x, r.y, r.w, r.h, 14, 24, dy=8)
        panel = self._panel().copy()
        ui.text(panel, self.title, 20, 18, T.TEXT, ui.font(15, bold=True), r.w - 40)
        for i, line in enumerate(self.lines):
            ui.text(panel, line, 20, 44 + i * 18, T.MUTED, ui.font(13), r.w - 40)
        self.form.draw(panel)
        scr.blit(panel, r.topleft)

    def event(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.done(False)
            return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_RETURN and self.field is None \
                and not any(w.focus for w in self.form.widgets):
            self.done(True)
            return
        pos = (ev.pos[0] - self.rect.x, ev.pos[1] - self.rect.y) if hasattr(ev, "pos") else None
        self.form.event(ev, pos)


class Menu:
    """A right-click Liquid Glass menu: items are (label, fn) or None for a separator."""

    def __init__(self, wm, pos, items):
        self.wm, self.items = wm, items
        w = max((ui.width(i[0]) for i in items if i), default=80) + 44
        h = sum(26 if i else 9 for i in items) + 12
        x = max(4, min(pos[0], T.SCREEN[0] - w - 4))
        y = max(T.TOP_H + 2, min(pos[1], T.SCREEN[1] - h - 4))
        self.rect = pygame.Rect(x, y, w, h)
        self._bg_key = None
        self._bg_surf = None

    def rows(self):
        y = self.rect.y + 6
        for item in self.items:
            h = 26 if item else 9
            yield item, pygame.Rect(self.rect.x + 5, y, self.rect.w - 10, h)
            y += h

    def _panel(self):
        r = self.rect
        key = (r.w, r.h, getattr(T, "mode", "claro"))
        if self._bg_key != key:
            contrast = glass.is_contrast()
            self._bg_surf = soft.tile(r.w, r.h, 10, T.WIN_BG + (248,),
                                      (255, 255, 255, 255) if contrast else T.WIN_BORDER + (255,))
            self._bg_key = key
        return self._bg_surf

    def draw(self, scr):
        r = self.rect
        glass.drop_shadow(scr, r.x, r.y, r.w, r.h, 10, 14, dy=4)
        scr.blit(self._panel(), r.topleft)
        for item, row in self.rows():
            if item is None:
                pygame.draw.line(scr, T.DIVIDER, (row.x + 8, row.centery), (row.right - 8, row.centery))
                continue
            hot = row.collidepoint(self.wm.mouse)
            if hot:
                ui.box(scr, row, T.ACCENT, None, 6)
            ui.text(scr, item[0], row.x + 12, row.y + 5, T.ACCENT_TEXT if hot else T.TEXT)

    def event(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.wm.menu = None
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            self.wm.menu = None
            if self.rect.collidepoint(ev.pos):
                for item, r in self.rows():
                    if item and r.collidepoint(ev.pos):
                        _sfx("click")
                        try:
                            item[1]()
                        except Exception as e:
                            self.wm.error(e)
                        break
        self.wm.dirty = True
