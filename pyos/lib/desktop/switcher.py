# Alt+Tab: every window of this workspace with a small picture of it. Hold Alt and press
# Tab (Shift+Tab goes back), or use the arrows and the mouse; letting go of Alt opens it.
# Ctrl+Alt+Down shows the same pictures and waits for a click.
import pygame
from desktop import theme as T, ui, icons
from desktop.popover import Popover, sfx

CELL_W, CELL_H, PIC_W, PIC_H = 212, 176, 188, 118


def thumb(surf, w, h):
    """A small, smooth picture of a surface: four samples of every pixel, averaged."""
    w, h = max(1, int(w)), max(1, int(h))
    sw, sh = surf.get_size()
    tr = pygame.transform
    if tr.smoothscale is not tr.scale:
        return tr.smoothscale(surf, (w, h))
    if sw < w * 2 or sh < h * 2:
        return tr.scale(surf, (w, h))
    big = tr.scale(surf, (w * 2, h * 2))
    out = tr.scale(big, (w, h))
    moved = pygame.Surface((w * 2, h * 2))
    for i, (dx, dy) in enumerate(((1, 0), (0, 1), (1, 1))):
        moved.blit(big, (-dx, -dy))
        s = tr.scale(moved, (w, h))
        s.set_alpha(255 // (i + 2))
        out.blit(s, (0, 0))
    return out


def picture(win, w, h):
    """A picture of a window that fits in w x h."""
    k = min(w / float(win.w), h / float(win.h), 1.0)
    return thumb(win.surf, win.w * k, win.h * k)


class Switcher(Popover):
    radius = 18

    def __init__(self, wm, step=1, sticky=False):
        self.wins = [w for w in reversed(wm.windows) if w.ws == wm.ws and not w.minimized]
        self.wins += [w for w in reversed(wm.windows) if w.ws == wm.ws and w.minimized]
        self.sticky = sticky
        n = max(1, len(self.wins))
        self.cols = max(1, min(n, (T.SCREEN[0] - 60) // CELL_W, 5 if n > 5 else n))
        rows = (n + self.cols - 1) // self.cols
        self.rows = min(rows, max(1, (T.SCREEN[1] - T.TOP_H - 60) // CELL_H))
        w, h = self.cols * CELL_W + 24, self.rows * CELL_H + 24
        Popover.__init__(self, wm, ((T.SCREEN[0] - w) // 2, (T.SCREEN[1] - h) // 2, w, h))
        for win in self.wins:                    # the pictures show what the windows look like now
            if win.dirty:
                try:
                    win.app.draw(win.surf)
                    win.dirty = False
                except Exception:
                    pass
        self.pics = {}
        self.sel = 0 if sticky else step % n
        self.top = 0

    def paint(self, scr):
        first = self.top * self.cols
        for i in range(first, min(len(self.wins), first + self.rows * self.cols)):
            win = self.wins[i]
            k = i - first
            r = pygame.Rect(self.rect.x + 12 + (k % self.cols) * CELL_W, self.rect.y + 12 + (k // self.cols) * CELL_H,
                            CELL_W, CELL_H)
            on = i == self.sel
            if on:
                ui.box(scr, r.inflate(-6, -6), T.SELECT, T.ACCENT, 12)
            pic = self.pics.get(i)
            if pic is None:
                pic = self.pics[i] = picture(win, PIC_W, PIC_H)
            if win.minimized:
                pic.set_alpha(120)
            pw, ph = pic.get_size()
            px, py = r.centerx - pw // 2, r.y + 12 + (PIC_H - ph) // 2
            pygame.draw.rect(scr, T.WIN_BORDER, (px - 1, py - 1, pw + 2, ph + 2), 1)
            scr.blit(pic, (px, py))
            f = ui.font(13, bold=on)
            name = ui.fit(win.title, CELL_W - 56, f)
            tw = ui.width(name, f) + 26
            x = r.centerx - tw // 2
            scr.blit(icons.icon(self.wm.icon_of(win.name), 20), (x, r.bottom - 36))
            ui.text(scr, name, x + 26, r.bottom - 34, T.TEXT, f)
            self.spot(r, lambda i=i: self.commit(i))

    def step(self, d):
        if self.wins:
            self.sel = (self.sel + d) % len(self.wins)
            row = self.sel // self.cols
            self.top = max(row - self.rows + 1, min(self.top, row))
            self.redraw()

    def commit(self, i=None):
        i = self.sel if i is None else i
        self.close()
        if 0 <= i < len(self.wins) and self.wins[i] in self.wm.windows:
            self.wm.focus(self.wins[i])

    def event(self, ev):
        if ev.type == pygame.KEYUP and ev.key == pygame.K_LALT and not self.sticky:
            self.commit()
            return True
        if ev.type == pygame.MOUSEMOTION:
            for i, s in enumerate(self.spots):
                k = self.top * self.cols + i
                if s[0].collidepoint(ev.pos) and k != self.sel:
                    self.sel = k
                    self.redraw()
            return True
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_TAB:
            self.step(-1 if ui.shift(ev) else 1)
            return True
        return Popover.event(self, ev)

    def key(self, ev):
        moves = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -self.cols, pygame.K_DOWN: self.cols}
        if ev.key in moves:
            self.step(moves[ev.key])
        elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
            self.commit()

    def wheel(self, step, pos):
        self.step(step)

    def tick(self, now):
        if not self.sticky and not pygame.key.get_mods() & pygame.KMOD_LALT and \
                not pygame.event.peek(pygame.KEYUP):
            self.commit()                        # Alt was let go while nobody was listening


def open_switcher(wm, step=1, sticky=False):
    if not [w for w in wm.windows if w.ws == wm.ws]:
        return
    sfx("menu")
    wm.shell.show(Switcher(wm, step, sticky))
