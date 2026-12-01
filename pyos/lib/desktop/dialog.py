# Small modal windows: ask for a name, confirm something, show a message.
# Opened with wm.wm.ask(...), wm.wm.confirm(...); drawn above everything.
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


class Dialog:
    def __init__(self, wm, title, message, text=None, buttons=(("Aceptar", True),), on_done=None):
        self.wm, self.title, self.message, self.on_done = wm, title, message, on_done
        self.rect = pygame.Rect((T.SCREEN[0] - 420) // 2, (T.SCREEN[1] - 180) // 2 - 40, 420,
                                182 if text is not None else 150)
        self.form = ui.Form()
        self.field = None
        if text is not None:
            self.field = self.form.add(ui.Field((20, 72, 380, 32), text, lambda s: self.done(True)))
            self.field.focus = True
            dot = text.rfind(".")
            self.field.cursor = dot if dot > 0 else len(text)          # cursor before the extension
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
            p = pygame.Surface(r.size, SRCALPHA)
            p.fill((0, 0, 0, 0))
            alpha = 248 if glass.is_contrast() else 238
            pygame.draw.rect(p, T.WIN_BG + (alpha,), (0, 0, r.w, r.h), 0, 16)
            p.blit(glass.panel(r.w, r.h, 16, 40 if not glass.is_contrast() else 0, border=True), (0, 0))
            self._bg_surf = p
            self._bg_key = key
        return self._bg_surf

    def draw(self, scr):
        r = self.rect
        scr.blit(glass.shadow(r.w, r.h, 16), (r.x - 14, r.y - 14))
        panel = self._panel().copy()
        ui.text(panel, self.title, 20, 18, T.TEXT, ui.font(15, bold=True), r.w - 40)
        ui.text(panel, self.message, 20, 44, T.MUTED, ui.font(13), r.w - 40)
        self.form.draw(panel)
        scr.blit(panel, r.topleft)

    def event(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.done(False)
            return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_RETURN and self.field is None:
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
            p = pygame.Surface(r.size, SRCALPHA)
            p.fill((0, 0, 0, 0))
            bg = T.WIN_BG + (248 if glass.is_contrast() else 232,)
            pygame.draw.rect(p, bg, (0, 0, r.w, r.h), 0, 12)
            p.blit(glass.panel(r.w, r.h, 12, 36 if not glass.is_contrast() else 0, border=True), (0, 0))
            self._bg_surf = p
            self._bg_key = key
        return self._bg_surf

    def draw(self, scr):
        scr.blit(glass.shadow(self.rect.w, self.rect.h, 12, 10), (self.rect.x - 10, self.rect.y - 10))
        scr.blit(self._panel(), self.rect.topleft)
        for item, r in self.rows():
            if item is None:
                pygame.draw.line(scr, T.DIVIDER, (r.x + 8, r.centery), (r.right - 8, r.centery))
                continue
            hot = r.collidepoint(self.wm.mouse)
            if hot:
                pygame.draw.rect(scr, T.ACCENT, r, 0, 7)
            ui.text(scr, item[0], r.x + 12, r.y + 5, T.ACCENT_TEXT if hot else T.TEXT)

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
