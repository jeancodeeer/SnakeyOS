# Panels that float over the desktop until you click elsewhere: the application
# menu, quick settings, the calendar, notifications... A panel paints itself with
# plain calls and, while painting, says which spots can be clicked:
#
#   class Hello(Popover):
#       def paint(self, scr):
#           self.button(scr, (x, y, 90, 28), "Hola", self.say_hello)
#
# The desktop keeps a picture of what is under the panel (see Shell.keep), so moving the
# mouse over it repaints the panel alone and not the whole screen.
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass

_backs = {}


def sfx(name, priority=False):
    try:
        from desktop import sounds
        sounds.play(name, priority=priority)
    except Exception:
        pass


def back(w, h, radius=14):
    """The background of a floating panel (cached)."""
    key = (w, h, radius, T.mode, T.WIN_BG)
    s = _backs.get(key)
    if s is None:
        if len(_backs) > 8:
            _backs.clear()
        s = pygame.Surface((w, h), SRCALPHA)
        s.fill((0, 0, 0, 0))
        pygame.draw.rect(s, T.WIN_BORDER + (255,), (0, 0, w, h), 0, radius)
        pygame.draw.rect(s, T.WIN_BG + (250,), (1, 1, w - 2, h - 2), 0, radius - 1)
        _backs[key] = s
    return s


class Popover:
    radius = 14
    shadow = 14

    def __init__(self, wm, rect):
        self.wm = wm
        r = pygame.Rect(rect)
        r.w = min(r.w, T.SCREEN[0] - 16)
        r.h = min(r.h, T.SCREEN[1] - T.TOP_H - 12)
        r.x = max(8, min(r.x, T.SCREEN[0] - r.w - 8))
        r.y = max(0, min(r.y, T.SCREEN[1] - r.h - 6))
        self.rect = r
        self.spots = []              # [(rect, fn, fn of the right button or None)], filled while painting
        self.sliders = []            # [(rect, set(share, done))]
        self.held = None
        self.under = None

    # ---- painting ----
    def draw(self, scr):
        r = self.rect
        self.spots, self.sliders = [], []
        if self.shadow:
            p = self.shadow
            scr.blit(glass.shadow(r.w, r.h, self.radius, p), (r.x - p, r.y - p))
        scr.blit(back(r.w, r.h, self.radius), r.topleft)
        self.paint(scr)

    def paint(self, scr):
        pass

    def redraw(self):
        self.wm.shell.touch(self)

    def hot(self, rect):
        return pygame.Rect(rect).collidepoint(self.wm.mouse) and not self.wm.menu

    def spot(self, rect, fn, right=None):
        self.spots.append((pygame.Rect(rect), fn, right))

    def button(self, scr, rect, label, fn, on=False, enabled=True, bold=False):
        r = pygame.Rect(rect)
        hot = enabled and self.hot(r)
        fill = T.ACCENT if on else T.BUTTON_HI if hot else T.BUTTON
        ui.box(scr, r, fill, T.ACCENT if on else T.FIELD_BORDER, 8)
        f = ui.font(13, bold=bold)
        ui.text(scr, label, r.centerx, r.y + (r.h - f.get_height()) // 2,
                T.ACCENT_TEXT if on else T.TEXT if enabled else T.MUTED, f, r.w - 8, center=True)
        if enabled:
            self.spot(r, fn)

    def switch(self, scr, x, y, on, fn):
        """An on/off switch 42 pixels wide."""
        r = pygame.Rect(x, y, 42, 22)
        pygame.draw.rect(scr, T.ACCENT if on else T.MUTED, r, 0, 11)
        pygame.draw.circle(scr, (255, 255, 255), (r.right - 11 if on else r.x + 11, r.centery), 8)
        self.spot(r, fn)

    def slider(self, scr, rect, share, fn, enabled=True):
        """fn(share 0..1, done): done is True when the button is let go."""
        r = pygame.Rect(rect)
        share = max(0.0, min(1.0, share))
        bar = pygame.Rect(r.x, r.centery - 3, r.w, 6)
        pygame.draw.rect(scr, T.BUTTON_HI if enabled else T.BUTTON, bar, 0, 3)
        if not enabled:
            return
        x = r.x + 8 + int((r.w - 16) * share)
        pygame.draw.rect(scr, T.ACCENT, (bar.x, bar.y, max(6, x - bar.x), 6), 0, 3)
        pygame.draw.circle(scr, T.ACCENT, (x, r.centery), 8)
        pygame.draw.circle(scr, (255, 255, 255), (x, r.centery), 5)
        self.sliders.append((r, fn))

    # ---- events ----
    def _slide(self, pos, done):
        r, fn = self.held
        fn(max(0.0, min(1.0, (pos[0] - r.x - 8) / float(max(1, r.w - 16)))), done)

    def event(self, ev):
        """True when the panel used the event."""
        if ev.type == pygame.MOUSEMOTION:
            if self.held:
                self._slide(ev.pos, False)
            self.redraw()
            return True
        if ev.type == pygame.MOUSEBUTTONUP:
            if self.held and ev.button == 1:
                self._slide(ev.pos, True)
                self.held = None
                self.redraw()
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            if not self.rect.collidepoint(ev.pos):
                if ev.button in (4, 5):
                    return True                      # the wheel outside does not close it
                self.close()
                return False                         # the click also does its work outside
            if ev.button in (4, 5):
                self.wheel(-1 if ev.button == 4 else 1, ev.pos)
            elif ev.button == 1:
                for r, fn in self.sliders:
                    if r.inflate(4, 6).collidepoint(ev.pos):
                        self.held = (r, fn)
                        self._slide(ev.pos, False)
                        self.redraw()
                        return True
                self._click(ev.pos, 1)
            elif ev.button == 3:
                self._click(ev.pos, 2)
            self.redraw()
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self.close()
            else:
                self.key(ev)
            self.redraw()
        return True

    def _click(self, pos, which):
        for s in reversed(self.spots):               # the last one painted is on top
            if s[0].collidepoint(pos) and s[which]:
                sfx("click")
                s[which]()
                return

    def key(self, ev):
        pass

    def wheel(self, step, pos):
        pass

    def tick(self, now):
        pass

    def close(self):
        self.wm.shell.dismiss(self)
