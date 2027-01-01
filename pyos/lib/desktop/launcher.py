# The launcher: every app in a Liquid Glass grid, a search box, and power buttons.
# Opens with the SnakeyOS button, the Windows key or Ctrl+Space.
import pygame
from desktop import theme as T, ui, icons, glass

CATEGORIES = (
    ("Sistema", ("files", "terminal", "settings", "clock", "sysmon", "disks", "store", "updates", "about",
                 "snapshots", "welcome")),
    ("Creatividad", ("editor", "images", "paint", "music", "videos", "jeancode")),
    ("Utilidades", ("calc", "browser", "pywin", "bloc", "escritor", "hoja", "presentaciones", "calendario",
                    "notas", "tareas", "recortes", "caracteres", "lupa", "teclado")),
    ("Juegos", ("snake", "blocks", "mines", "solitario", "espacio", "pelota", "cubo")),
)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def apps_icon(name):
    if name.startswith("win:"):
        return "exe"
    from desktop import apps
    return apps.icon_name(name)


class Launcher:
    """Every app in Liquid Glass panels by kind, a search box on top and power pills below."""

    def __init__(self, wm):
        from desktop import apps
        self.wm = wm
        apps.scan()
        self.all = [(name, apps.label(name)) for name in apps.names()]
        self.query = ""
        self.sel = 0
        sw, sh = T.SCREEN
        self.rect = pygame.Rect(40, T.TOP_H + 16, sw - 80, sh - T.TOP_H - 32)
        self._layout = None
        for icon, cell in ((64, (112, 104)), (56, (100, 92)), (48, (92, 80)), (40, (84, 70)), (32, (76, 58))):
            self.icon, self.cell = icon, cell
            self._layout = None
            panels, _ = self.layout()
            if not panels or panels[-1][1].bottom <= self.rect.bottom - 40:
                break
        self.power = [("Bloquear", self.lock), ("Cerrar sesion", self.log_out), ("Consola", self.leave),
                      ("Reiniciar", self.reboot), ("Apagar", self.poweroff)]

    def items(self):
        q = self.query.lower()
        out = [(n, l) for n, l in self.all if q in l.lower() or q in n]
        out += [("win:%d" % i, s["name"]) for i, s in enumerate(self.windows_apps()) if q in s["name"].lower()]
        return out

    def sections(self):
        if self.query:
            return [("Resultados", self.items())]
        labels = dict(self.all)
        placed = set()
        out = []
        for title, names in CATEGORIES:
            row = [(n, labels[n]) for n in names if n in labels]
            placed.update(n for n, _ in row)
            out.append([title, row])
        extra = [(n, l) for n, l in self.all if n not in placed]
        out[2][1].extend(extra)
        out.append(["Windows", [("win:%d" % i, s["name"]) for i, s in enumerate(self.windows_apps())]])
        return [(t, r) for t, r in out if r]

    def windows_apps(self):
        if not hasattr(self, "_win_apps"):
            try:
                from pywin import install
                self._win_apps = install.shortcuts()
            except Exception:
                self._win_apps = []
        return self._win_apps

    def open(self, name):
        _sfx("click")
        self.wm.launcher = None
        if name.startswith("win:"):
            try:
                from pywin import install
                install.launch(self.windows_apps()[int(name[4:])])
            except Exception as e:
                self.wm.error(e)
            return
        self.wm.launch(name)

    def layout(self):
        key = (self.query,)
        if self._layout and self._layout[0] == key:
            return self._layout[1]
        r = self.rect
        cw, ch = self.cell
        cols = max(1, (r.w - 40) // cw)
        y = r.y + 62
        panels, cells = [], []
        for title, items in self.sections():
            rows = (len(items) + cols - 1) // cols
            h = 40 + rows * ch + 8
            panels.append((title, pygame.Rect(r.x, y, r.w, h)))
            for k, (name, label) in enumerate(items):
                cells.append((name, label, pygame.Rect(r.x + 20 + (k % cols) * cw, y + 36 + (k // cols) * ch, cw, ch)))
            y += h + 14
        self._layout = (key, (panels, cells))
        return panels, cells

    def cells(self):
        return self.layout()[1]

    def power_rects(self):
        out, x = [], self.rect.right
        f = ui.font(13)
        for label, fn in reversed(self.power):
            w = ui.width(label, f) + 26
            x -= w
            out.append((label, fn, pygame.Rect(x, self.rect.bottom - 30, w, 28)))
            x -= 8
        return out

    def draw(self, scr):
        r = self.rect
        wall = self.wm.wallpaper
        search = pygame.Rect(r.centerx - 220, r.y, 440, 38)
        scr.blit(glass.backdrop(wall, search, 19, 175, 8), search.topleft)
        f = ui.font(15)
        ui.text(scr, self.query or "Buscar aplicaciones...", search.x + 18, search.y + 10,
                T.GLASS_TEXT if self.query else T.MUTED, f)
        mouse = self.wm.mouse
        ink = T.GLASS_TEXT if glass.is_contrast() else (255, 255, 255)
        panels, cells = self.layout()
        for title, pr in panels:
            if pr.bottom > r.bottom - 36:
                pr = pygame.Rect(pr.x, pr.y, pr.w, max(40, r.bottom - 36 - pr.y))
            scr.blit(glass.backdrop(wall, pr, 22, 95, 10), pr.topleft)
            ui.text(scr, title, pr.x + 20, pr.y + 10, ink, ui.font(17, bold=True))
        lf = ui.font(13)
        for idx, (name, label, cell) in enumerate(cells):
            if cell.bottom > r.bottom - 36:
                continue
            hot = cell.collidepoint(mouse)
            if hot or (self.query and idx == self.sel):
                scr.blit(glass.panel(cell.w - 8, cell.h - 4, 16, 115 if hot else 85), (cell.x + 4, cell.y + 2))
            scr.blit(icons.icon(apps_icon(name), self.icon, label), (cell.centerx - self.icon // 2, cell.y + 6))
            ui.text(scr, label, cell.centerx, cell.y + self.icon + 12, ink, lf, cell.w - 6, center=True)
        for label, fn, pr in self.power_rects():
            hot = pr.collidepoint(mouse)
            scr.blit(glass.backdrop(wall, pr, 14, 195 if hot else 145, 6), pr.topleft)
            ui.text(scr, label, pr.centerx, pr.y + 6, T.GLASS_TEXT, ui.font(13), center=True)

    def event(self, ev):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                _sfx("close")
                self.wm.launcher = None
            elif ev.key == pygame.K_RETURN:
                cells = self.cells()
                if self.query and cells and 0 <= self.sel < len(cells):
                    self.open(cells[self.sel][0])
                else:
                    found = self.items()
                    if found:
                        self.open(found[0][0])
            elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
                cells = self.cells()
                if cells:
                    cols = max(1, (self.rect.w - 40) // self.cell[0])
                    step = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -cols, pygame.K_DOWN: cols}[ev.key]
                    self.sel = max(0, min(len(cells) - 1, self.sel + step))
            elif ev.key == pygame.K_BACKSPACE:
                self.query = self.query[:-1]
                self.sel = 0
                self._layout = None
            elif ui.is_text_key(ev):
                self.query += ev.unicode
                self.sel = 0
                self._layout = None
            return
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            panels, _ = self.layout()
            on_panel = any(pr.collidepoint(ev.pos) for _, pr in panels)
            on_power = any(pr.collidepoint(ev.pos) for _, _, pr in self.power_rects())
            if not on_panel and not on_power and ev.pos[1] > self.rect.y + 40:
                self.wm.launcher = None
                return
            for name, label, cell in self.cells():
                if cell.collidepoint(ev.pos):
                    self.open(name)
                    return
            for label, fn, pr in self.power_rects():
                if pr.collidepoint(ev.pos):
                    _sfx("click")
                    fn()

    def lock(self):
        from desktop import splash
        self.wm.launcher = None
        splash.lock_screen(self.wm)

    def log_out(self):
        from desktop import splash
        self.wm.launcher = None
        self.wm.later(lambda: splash.log_out(self.wm))

    def poweroff(self):
        from kernel import acpi
        acpi.poweroff()

    def reboot(self):
        from kernel import acpi
        acpi.reset()

    def leave(self):
        self.wm.launcher = None
        self.wm.running = False
