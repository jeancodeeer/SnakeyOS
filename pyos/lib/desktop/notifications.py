# Notifications: every message of the system is kept here with its time, and the
# bell in the top bar opens the list. "No molestar" keeps the messages from popping up
# (they still arrive in the list); it is the setting "notificaciones", turned round.
import time
import pygame
from desktop import theme as T, ui, icons
from desktop.popover import Popover, sfx

MAX = 60


class Note:
    def __init__(self, text, title="", app=None, action=None):
        self.error = text.startswith("error")
        self.title = title or ("Error" if self.error else "SnakeyOS")
        self.text = text[6:].strip() if text.startswith("error:") else text
        self.app, self.action = app, action
        self.at = time.time()


class Center:
    def __init__(self, wm):
        self.wm = wm
        self.notes = []              # newest first
        self.unread = 0

    def add(self, text, title="", app=None, action=None):
        n = Note(text, title, app, action)
        if self.notes and self.notes[0].text == n.text and n.at - self.notes[0].at < 5:
            self.notes.pop(0)                    # the same thing again
            self.unread = max(0, self.unread - 1)
        self.notes.insert(0, n)
        del self.notes[MAX:]
        self.unread += 1
        return n

    def quiet(self):
        from pyos import settings
        return settings.get("notificaciones") is False

    def set_quiet(self, on):
        from pyos import settings
        settings.set("notificaciones", not on)
        self.wm.dirty = True

    def run(self, note):
        if note in self.notes:
            self.notes.remove(note)
        if note.action:
            note.action()


def ago(then):
    s = max(0, int(time.time() - then))
    if s < 60:
        return "ahora"
    if s < 3600:
        return "hace %d min" % (s // 60)
    if s < 86400:
        return "hace %d h" % (s // 3600)
    return "hace %d d" % (s // 86400)


def draw_bell(scr, x, cy, ink, unread, quiet):
    """The bell of the top bar, centred at x: a dot when there is something new, struck out when quiet."""
    pygame.draw.circle(scr, ink, (x, cy - 2), 4)
    pygame.draw.rect(scr, ink, (x - 4, cy - 2, 9, 5))
    pygame.draw.rect(scr, ink, (x - 6, cy + 3, 13, 2))
    pygame.draw.rect(scr, ink, (x - 1, cy + 6, 3, 2))
    pygame.draw.rect(scr, ink, (x, cy - 8, 1, 3))
    if quiet:
        pygame.draw.line(scr, T.RED, (x - 7, cy + 7), (x + 7, cy - 7), 2)
    elif unread:
        pygame.draw.circle(scr, T.RED, (x + 6, cy - 5), 4)


class Panel(Popover):
    """The list, on the right."""

    def __init__(self, wm):
        self.center = wm.shell.center
        self.scroll = 0
        self.max_scroll = 0
        h = min(560, T.SCREEN[1] - T.TOP_H - T.DOCK_H - 24)
        Popover.__init__(self, wm, (T.SCREEN[0] - 388, T.TOP_H + 8, 380, h))
        self.center.unread = 0

    def paint(self, scr):
        r, c = self.rect, self.center
        c.unread = 0
        ui.text(scr, "Notificaciones", r.x + 18, r.y + 14, T.TEXT, ui.font(15, bold=True))
        self.button(scr, (r.right - 106, r.y + 10, 90, 26), "Borrar todo", self.clear, enabled=bool(c.notes))
        f, fb, small = ui.FONT(), ui.font(13, bold=True), ui.font(11)
        y = r.y + 46
        bottom = r.bottom - 48
        pygame.draw.line(scr, T.DIVIDER, (r.x + 1, y), (r.right - 2, y))
        ui.text(scr, "No molestar", r.x + 18, bottom + 16, T.TEXT, f)
        quiet = c.quiet()
        ui.text(scr, "los avisos solo llegan a esta lista" if quiet else "los avisos aparecen en pantalla",
                r.x + 108, bottom + 16, T.MUTED, f, r.w - 190)
        self.switch(scr, r.right - 60, bottom + 13, quiet, lambda: c.set_quiet(not quiet))
        pygame.draw.line(scr, T.DIVIDER, (r.x + 1, bottom), (r.right - 2, bottom))
        if not c.notes:
            draw_bell(scr, r.centerx, r.centery - 26, T.MUTED, 0, False)
            ui.text(scr, "No hay notificaciones", r.centerx, r.centery - 8, T.MUTED, f, center=True)
            return
        area = pygame.Rect(r.x + 10, y + 1, r.w - 20, bottom - y - 1)
        shown = 0
        yy = area.y + 8
        for i, n in enumerate(c.notes):
            lines = ui.wrap(n.text, area.w - 70, f)[:5]
            h = 34 + 17 * len(lines) + 6
            if i < self.scroll:
                continue
            if yy + h > area.bottom:
                break
            box = pygame.Rect(area.x, yy, area.w, h)
            ui.box(scr, box, T.BUTTON_HI if self.hot(box) else T.BUTTON, T.DIVIDER, 10)
            if n.app:
                scr.blit(icons.icon(n.app, 20), (box.x + 10, box.y + 9))
            else:
                pygame.draw.circle(scr, T.RED if n.error else T.ACCENT, (box.x + 20, box.y + 18), 5)
            ui.text(scr, n.title, box.x + 38, box.y + 9, T.TEXT, fb, box.w - 150)
            when = ago(n.at)
            ui.text(scr, when, box.right - 34 - ui.width(when, small), box.y + 10, T.MUTED, small)
            for k, line in enumerate(lines):
                ui.text(scr, line, box.x + 38, box.y + 29 + 17 * k, T.TEXT, f, area.w - 60)
            if n.action:
                self.spot(box, lambda n=n: self.open(n))
            x = pygame.Rect(box.right - 28, box.y + 5, 22, 22)
            if self.hot(x):
                ui.box(scr, x, T.SELECT, None, 6)
            ui.text(scr, "✕", x.centerx, x.y + 3, T.MUTED, f, center=True)
            self.spot(x, lambda n=n: c.notes.remove(n))
            yy += h + 8
            shown += 1
        self.max_scroll = max(0, len(c.notes) - max(1, shown)) if self.scroll + shown < len(c.notes) else self.scroll
        if self.scroll + shown < len(c.notes):
            ui.text(scr, "▼", r.centerx, bottom - 15, T.MUTED, small, center=True)

    def open(self, note):
        self.close()
        self.center.run(note)

    def clear(self):
        self.center.notes.clear()
        self.scroll = 0
        sfx("trash")

    def wheel(self, step, pos):
        self.scroll = max(0, min(self.max_scroll, self.scroll + step))

    def key(self, ev):
        if ev.key in (pygame.K_UP, pygame.K_DOWN):
            self.wheel(1 if ev.key == pygame.K_DOWN else -1, None)
        elif ev.key == pygame.K_DELETE:
            self.clear()
