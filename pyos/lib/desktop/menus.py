# Menus: right-click menus, the menus of the top bar and those of the apps.
#
#   wm.context_menu(pos, items)     items: None is a line between groups, or
#       ("Cerrar", fn)                       an entry
#       ("Cerrar", None)                     greyed out: it does not apply now
#       ("Cerrar", fn, {"key": "Alt+F4"})    with its shortcut on the right
#       ("Grande", fn, {"check": True})      with a tick
# Arrows, Enter, Esc and first letters work; Left and Right go to the next menu of the top bar.
import pygame
from desktop import theme as T, ui, glass
from desktop.popover import back, sfx


class Menu:
    def __init__(self, wm, pos, items, bar=None, above=False):
        self.wm, self.items, self.bar = wm, items, bar
        self.under = None
        self.ticks = any(i and len(i) > 2 and "check" in i[2] for i in items)
        f = ui.FONT()
        w = 120
        for i in items:
            if i:
                key = self.opts(i).get("key", "")
                w = max(w, ui.width(i[0], f) + (ui.width(key, f) + 28 if key else 0) + 40 + (18 if self.ticks else 0))
        w = min(w, T.SCREEN[0] - 16)
        self.row_h = 27
        n = sum(1 for i in items if i)
        room = T.SCREEN[1] - T.TOP_H - 12 - 9 * (len(items) - n)
        if n * self.row_h + 12 > room:
            self.row_h = max(18, (room - 12) // max(1, n))
        h = n * self.row_h + 9 * (len(items) - n) + 12
        x = max(4, min(pos[0], T.SCREEN[0] - w - 4))
        y = pos[1] - h if above or (pos[1] + h > T.SCREEN[1] - 4 and pos[1] - h > T.TOP_H) else pos[1]
        y = max(T.TOP_H + 2, min(y, T.SCREEN[1] - h - 4))
        self.rect = pygame.Rect(x, y, w, h)
        self.sel = -1

    def opts(self, item):
        return item[2] if len(item) > 2 else {}

    def rows(self):
        y = self.rect.y + 6
        for item in self.items:
            h = self.row_h if item else 9
            yield item, pygame.Rect(self.rect.x + 5, y, self.rect.w - 10, h)
            y += h

    def at(self, pos):
        for i, (item, r) in enumerate(self.rows()):
            if item and item[1] and r.collidepoint(pos):
                return i
        return -1

    def draw(self, scr):
        m = self.rect
        scr.blit(glass.shadow(m.w, m.h, 12, 10), (m.x - 10, m.y - 10))
        scr.blit(back(m.w, m.h, 12), m.topleft)
        f = ui.FONT()
        dy = (self.row_h - f.get_height()) // 2
        for i, (item, r) in enumerate(self.rows()):
            if item is None:
                pygame.draw.line(scr, T.DIVIDER, (r.x + 6, r.centery), (r.right - 6, r.centery))
                continue
            opts, on = self.opts(item), bool(item[1])
            hot = i == self.sel and on
            if hot:
                pygame.draw.rect(scr, T.ACCENT, r, 0, 7)
            ink = T.ACCENT_TEXT if hot else T.TEXT if on else T.MUTED
            x = r.x + 12
            if self.ticks:
                if opts.get("check"):
                    ui.text(scr, "✓", x - 2, r.y + dy, ink, f)
                x += 18
            key = opts.get("key", "")
            kw = ui.width(key, f) + 16 if key else 0
            ui.text(scr, item[0], x, r.y + dy, ink, f, r.right - x - kw - 6)
            if key:
                ui.text(scr, key, r.right - kw + 4, r.y + dy, ink if hot else T.MUTED, f)

    def choose(self, i):
        fn = self.items[i][1]
        self.wm.menu = None
        self.wm.dirty = True
        sfx("click")
        try:
            fn()
        except Exception as e:
            self.wm.error(e)

    def move(self, step):
        n = len(self.items)
        i = self.sel if self.sel >= 0 else (-1 if step > 0 else 0)
        for _ in range(n):
            i = (i + step) % n
            if self.items[i] and self.items[i][1]:
                self.sel = i
                return

    def event(self, ev):
        """True when the menu used the event; False: it was for something behind it."""
        if ev.type == pygame.MOUSEMOTION:
            if self.bar and self.wm.shell.menu_bar_hover(ev.pos, self.bar):
                return True
            i = self.at(ev.pos)
            if i != self.sel and (i >= 0 or self.rect.collidepoint(ev.pos)):
                self.sel = i
                self.wm.shell.touch(self)
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button in (4, 5):
                return True
            if self.rect.collidepoint(ev.pos):
                i = self.at(ev.pos)
                if i >= 0:
                    self.choose(i)
                return True
            self.wm.menu = None
            self.wm.dirty = True
            return ev.button != 3 or (self.bar is not None and ev.pos[1] < T.TOP_H)
        if ev.type != pygame.KEYDOWN:
            return True
        k = ev.key
        if k == pygame.K_ESCAPE:
            self.wm.menu = None
            self.wm.dirty = True
            return True
        if k in (pygame.K_UP, pygame.K_DOWN, pygame.K_TAB):
            self.move(-1 if k == pygame.K_UP else 1)
        elif k in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            if self.sel >= 0:
                self.choose(self.sel)
            return True
        elif k in (pygame.K_LEFT, pygame.K_RIGHT) and self.bar:
            self.wm.shell.menu_bar_step(self.bar, 1 if k == pygame.K_RIGHT else -1)
            return True
        elif ev.unicode:
            c = ev.unicode.lower()
            hits = [i for i, it in enumerate(self.items) if it and it[1] and it[0][:1].lower() == c]
            if hits:
                later = [i for i in hits if i > self.sel]
                self.sel = (later or hits)[0]
        self.wm.shell.touch(self)
        return True
