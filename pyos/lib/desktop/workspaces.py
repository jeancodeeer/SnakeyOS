# Four workspaces: each window lives in one of them (win.ws), and only those of the
# current one (wm.ws) are on the screen. Ctrl+Alt+Left / Right changes, with Shift the
# window goes too; Ctrl+Alt+Up shows them all, and windows can be dragged between them.
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.popover import Popover, sfx
from desktop.switcher import thumb, picture

COUNT = 4
NAME = "Área %d"


def go(wm, n, osd=True):
    n = max(0, min(COUNT - 1, n))
    if n == wm.ws:
        return
    wm.ws = n
    wm.anims = []
    sfx("focus")
    if osd:
        wm.shell.osd = ("ws", time.ticks_ms() + 900)
    wm.dirty = True


def move(wm, win, n, follow=True):
    """Send a window to workspace n (and go there with it)."""
    n = max(0, min(COUNT - 1, n))
    if win is None or n == win.ws:
        return
    win.ws = n
    if follow:
        go(wm, n)
        if not win.minimized:
            wm.focus(win)
    wm.dirty = True


def menu_items(wm, win):
    return [("Llevar a " + (NAME % (i + 1)).lower(), None if i == win.ws else (lambda i=i: move(wm, win, i, False)))
            for i in range(COUNT)]


# ---- the indicator in the top bar ----

def tray_width():
    return COUNT * 22


def draw_tray(wm, scr, x, cy, ink):
    """Four little screens; the current one is filled, the ones with windows have a mark."""
    rects = []
    used = {w.ws for w in wm.windows}
    for i in range(COUNT):
        r = pygame.Rect(x + i * 22, cy - 7, 18, 14)
        if i == wm.ws:
            pygame.draw.rect(scr, ink, r, 0, 3)
        else:
            pygame.draw.rect(scr, ink, r, 1, 3)
            if i in used:
                pygame.draw.rect(scr, ink, (r.centerx - 3, r.centery - 1, 6, 3))
        rects.append(r.inflate(4, 10))
    return rects


def draw_osd(wm, scr):
    w, h = COUNT * 76 + 28, 96
    x, y = (T.SCREEN[0] - w) // 2, (T.SCREEN[1] - h) // 2
    scr.blit(glass.panel(w, h, 18, 232), (x, y))
    for i in range(COUNT):
        r = pygame.Rect(x + 20 + i * 76, y + 16, 60, 40)
        on = i == wm.ws
        pygame.draw.rect(scr, T.ACCENT if on else T.MUTED, r, 0 if on else 1, 6)
        ui.text(scr, str(i + 1), r.centerx, r.y + 11, T.ACCENT_TEXT if on else T.GLASS_TEXT, ui.font(15, bold=True),
                center=True)
    ui.text(scr, NAME % (wm.ws + 1), T.SCREEN[0] // 2, y + 66, T.GLASS_TEXT, ui.font(13, bold=True), center=True)


# ---- all of them at once ----

class Overview(Popover):
    radius, shadow = 0, 0

    def __init__(self, wm):
        sw, sh = T.SCREEN
        Popover.__init__(self, wm, (0, 0, sw, sh))
        self.rect = pygame.Rect(0, 0, sw, sh)
        self.sel = wm.ws
        self.k = min((sw - 120) / 2.0 / sw, (sh - 150) / 2.0 / sh)
        tw, th = int(sw * self.k), int(sh * self.k)
        x0, y0 = (sw - 2 * tw - 40) // 2, (sh - 2 * (th + 36)) // 2
        self.tiles = [pygame.Rect(x0 + (i % 2) * (tw + 40), y0 + (i // 2) * (th + 40), tw, th) for i in range(COUNT)]
        self.wall = thumb(wm.wallpaper, tw, th)
        self.pics = {}
        self.drag = None                         # [window, dx, dy, moved]
        self.boxes = []

    def draw(self, scr):
        self.spots, self.sliders = [], []
        scr.fill((18, 20, 28))
        self.paint(scr)

    def _box(self, win, tile):
        r = win.frame_rect()
        return pygame.Rect(tile.x + int(r.x * self.k), tile.y + int(r.y * self.k),
                           max(24, int(r.w * self.k)), max(18, int(r.h * self.k)))

    def paint(self, scr):
        self.boxes = []
        f = ui.font(15, bold=True)
        for i, t in enumerate(self.tiles):
            if i == self.sel:
                pygame.draw.rect(scr, T.ACCENT, t.inflate(10, 10), 0, 6)
                pygame.draw.rect(scr, (255, 255, 255), t.inflate(4, 4), 0, 2)
            scr.blit(self.wall, t.topleft)
            wins = [w for w in self.wm.windows if w.ws == i and not w.minimized]
            for w in wins:
                if not (self.drag and self.drag[0] is w and self.drag[3]):
                    self._window(scr, w, self._box(w, t).clip(t))
            n = sum(1 for w in self.wm.windows if w.ws == i)
            ui.text(scr, (NAME % (i + 1)) + (" · %d ventana%s" % (n, "" if n == 1 else "s") if n else ""),
                    t.centerx, t.bottom + 10, (236, 240, 248), f, center=True)
        if self.drag and self.drag[3]:
            w, dx, dy, _ = self.drag
            b = self._box(w, self.tiles[w.ws])
            b.topleft = (self.wm.mouse[0] - dx, self.wm.mouse[1] - dy)
            self._window(scr, w, b, False)
        ui.text(scr, "Clic para ir a un área. Arrastra una ventana para llevarla a otra.", T.SCREEN[0] // 2, 12,
                (190, 198, 214), ui.font(13), center=True)

    def _window(self, scr, w, b, keep=True):
        if b.w < 4 or b.h < 4:
            return
        key = id(w)
        pic = self.pics.get(key)
        head = max(4, int(T.TITLE_H * self.k))
        if pic is None:
            pic = self.pics[key] = picture(w, max(8, int(w.w * self.k)), max(8, int(w.h * self.k)))
        pygame.draw.rect(scr, T.TITLE_BG, b)
        scr.blit(pic, (b.x, b.y + head), (0, 0, b.w, max(0, b.h - head)))
        pygame.draw.rect(scr, T.WIN_BORDER, b, 1)
        ui.text(scr, w.title, b.x + 6, b.y + (head - 13) // 2, T.TITLE_TEXT, ui.font(11), b.w - 12)
        if keep:
            self.boxes.append((b, w))

    def go(self, i):
        self.close()
        go(self.wm, i, False)

    def event(self, ev):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for b, w in reversed(self.boxes):
                if b.collidepoint(ev.pos):
                    full = self._box(w, self.tiles[w.ws])
                    self.drag = [w, ev.pos[0] - full.x, ev.pos[1] - full.y, False]
                    self.start = ev.pos
                    return True
            for i, t in enumerate(self.tiles):
                if t.collidepoint(ev.pos):
                    self.go(i)
                    return True
            self.close()
            return True
        if ev.type == pygame.MOUSEMOTION:
            if self.drag:
                if abs(ev.pos[0] - self.start[0]) + abs(ev.pos[1] - self.start[1]) > 6:
                    self.drag[3] = True
                self.redraw()
            return True
        if ev.type == pygame.MOUSEBUTTONUP and self.drag:
            w, _, _, moved = self.drag
            self.drag = None
            for i, t in enumerate(self.tiles):
                if t.collidepoint(ev.pos):
                    if moved:
                        w.ws = i
                        sfx("focus")
                    else:
                        self.go(i)
                        self.wm.focus(w)
                    break
            self.redraw()
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            return True
        return Popover.event(self, ev)

    def key(self, ev):
        step = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -2, pygame.K_DOWN: 2}.get(ev.key)
        if step:
            self.sel = max(0, min(COUNT - 1, self.sel + step))
        elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
            self.go(self.sel)
        elif pygame.K_1 <= ev.key < pygame.K_1 + COUNT:
            self.go(ev.key - pygame.K_1)
