# The behaviour of the shell, glued to the window manager with small hooks:
# floating panels, global keyboard shortcuts, the dock's menus, edges and pointer,
# workspaces and notifications.
import time
import pygame
from desktop import theme as T, ui, icons, menus, notifications, switcher, workspaces, tiling
from desktop.popover import Popover, sfx

SUPER = (pygame.K_LMETA, pygame.K_RMETA)
ARROWS = {pygame.K_LEFT: "left", pygame.K_RIGHT: "right", pygame.K_UP: "up", pygame.K_DOWN: "down"}

SHORTCUTS = (
    ("Aplicaciones y ventanas", (
        ("Super  o  Ctrl+Espacio", "Menú de aplicaciones"),
        ("Alt+Tab", "Cambiar de ventana"),
        ("Alt+F4", "Cerrar la ventana"),
        ("Super+E", "Archivos"),
        ("Ctrl+Alt+T", "Terminal"),
        ("Super+D", "Mostrar el escritorio"),
        ("Super+L", "Bloquear la pantalla"),
    )),
    ("Colocar ventanas", (
        ("Super+Izquierda / Derecha", "Media pantalla"),
        ("Super+Arriba", "Maximizar, o cuarto superior"),
        ("Super+Abajo", "Restaurar, minimizar o cuarto inferior"),
    )),
    ("Áreas de trabajo", (
        ("Ctrl+Alt+Izquierda / Derecha", "Cambiar de área"),
        ("Ctrl+Alt+Mayús+Izq. / Der.", "Llevar la ventana"),
        ("Ctrl+Alt+Arriba", "Ver todas las áreas"),
        ("Ctrl+Alt+Abajo", "Ver todas las ventanas"),
    )),
    ("Paneles", (
        ("Super+N", "Notificaciones"),
        ("Super+S", "Ajustes rápidos"),
        ("Super+C", "Calendario"),
        ("Super+F1", "Esta ayuda"),
    )),
)


class Help(Popover):
    def __init__(self, wm):
        w, h = 760, 400
        Popover.__init__(self, wm, ((T.SCREEN[0] - w) // 2, (T.SCREEN[1] - h) // 2, w, h))

    def paint(self, scr):
        r = self.rect
        ui.text(scr, "Atajos de teclado", r.x + 24, r.y + 18, T.TEXT, ui.font(17, bold=True))
        f, fb = ui.font(12), ui.font(13, bold=True)
        for col, groups in enumerate((SHORTCUTS[:2], SHORTCUTS[2:])):
            x, y = r.x + 24 + col * 368, r.y + 56
            for title, rows in groups:
                ui.text(scr, title, x, y, T.ACCENT if T.mode != "oscuro" else T.TEXT, fb)
                y += 24
                for keys, what in rows:
                    ui.text(scr, keys, x, y, T.TEXT, f, 170)
                    ui.text(scr, what, x + 174, y, T.MUTED, f, 186)
                    y += 21
                y += 12


class Shell:
    def __init__(self, wm):
        self.wm = wm
        self.center = notifications.Center(wm)
        self.pop = None              # the floating panel that is open
        self.osd = None              # (kind, until ms)
        self.touched = []            # panels to repaint without redrawing the desktop
        self.tap = False             # Super is down and nothing else was pressed
        self.hidden = []             # windows hidden by "show desktop"
        self.cursor = 0
        self.tray = []               # [(rect, name)] in the top bar, set while drawing

    # ---- panels ----
    def show(self, pop):
        self.wm.menu = None
        self.pop = pop
        self.wm.hub = None
        self.wm.dirty = True

    def dismiss(self, pop):
        if self.pop is pop:
            self.pop = None
            self.wm.dirty = True

    def toggle(self, make, kind):
        if self.pop is not None and getattr(self.pop, "kind", None) == kind:
            self.pop = None
            self.wm.dirty = True
            return
        sfx("menu")
        pop = make()
        pop.kind = kind
        self.show(pop)

    def open_menu(self):
        from desktop.launcher import Launcher
        self.toggle(lambda: Launcher(self.wm), "apps")

    def open_quick(self):
        from desktop.quick import QuickSettings
        self.toggle(lambda: QuickSettings(self.wm), "quick")

    def open_calendar(self):
        from desktop.quick import Calendar
        self.toggle(lambda: Calendar(self.wm), "calendar")

    def open_notes(self):
        self.wm.notice = ("", 0, 0)
        self.toggle(lambda: notifications.Panel(self.wm), "notes")

    def open_overview(self):
        self.toggle(lambda: workspaces.Overview(self.wm), "overview")

    def open_help(self):
        self.toggle(lambda: Help(self.wm), "help")

    def touch(self, obj):
        """Repaint one panel or menu; the rest of the screen stays as it is."""
        wm = self.wm
        if obj.under and not (wm.anims or wm.notice[0] or self.osd or wm._dock_anim):
            self.touched.append(obj)
        else:
            wm.dirty = True

    def keep(self, scr, obj):
        """Before painting a panel: keep a picture of what is under it."""
        p = getattr(obj, "shadow", 10)
        r = obj.rect.inflate(2 * p + 4, 2 * p + 4).clip(scr.get_rect())
        s = pygame.Surface(r.size)
        s.blit(scr, (0, 0), r)
        obj.under = (s, r)

    def repaint(self):
        """Draw the touched panels again. False: the whole screen is needed."""
        wm, objs = self.wm, self.touched
        self.touched = []
        if wm.drag or getattr(wm, "fullscreen", None):
            return False
        scr = wm.screen
        for obj in objs:
            if obj is not (wm.menu or self.pop):         # something is above it, or it is gone
                return False
            under, r = obj.under
            scr.blit(under, r.topleft)
            obj.draw(scr)
            wm.draw_night_light_at(scr, r)
            pygame.display.update(r)
        return True

    def draw(self, scr):
        """Panels, above the dock and below dialogs."""
        if self.pop:
            self.keep(scr, self.pop)
            self.pop.draw(scr)

    def draw_menu(self, scr):
        if self.wm.menu:
            self.keep(scr, self.wm.menu)
            self.wm.menu.draw(scr)
        if self.osd:
            workspaces.draw_osd(self.wm, scr)

    def tick(self, now):
        if self.pop:
            self.pop.tick(now)
        if self.osd and time.ticks_diff(now, self.osd[1]) > 0:
            self.osd = None
            self.wm.dirty = True

    # ---- the top bar ----
    def draw_tray(self, scr, x):
        """Workspaces and the bell, left of x (the status icons)."""
        cy = T.TOP_H // 2
        self.tray = []
        x -= 30
        notifications.draw_bell(scr, x, cy, T.GLASS_TEXT, self.center.unread, self.center.quiet())
        self.tray.append((pygame.Rect(x - 12, 2, 24, T.TOP_H - 4), "notes"))
        x -= workspaces.tray_width() + 18
        for i, r in enumerate(workspaces.draw_tray(self.wm, scr, x, cy, T.GLASS_TEXT)):
            self.tray.append((r, i))

    def top_click(self, ev):
        wm, pos = self.wm, ev.pos
        for r, what in self.tray:
            if r.collidepoint(pos):
                if ev.button in (4, 5):
                    if what != "notes":
                        workspaces.go(wm, wm.ws + (1 if ev.button == 5 else -1))
                elif what == "notes":
                    self.open_notes()
                elif ev.button == 1:
                    workspaces.go(wm, what, False)
                return True
        clock = getattr(wm, "_clock_rect", None)
        speaker = getattr(wm, "_speaker_rect", None)
        if clock and clock.collidepoint(pos):
            if ev.button == 1:
                self.open_calendar()
            return True
        if speaker and pos[0] >= speaker.x - 30 and (not clock or pos[0] < clock.x):
            if ev.button == 1:
                self.open_quick()
            elif ev.button in (4, 5):
                from pyos import settings
                v = max(0, min(100, settings.get("volumen") + (5 if ev.button == 4 else -5)))
                settings.set("volumen", v)
                wm.subtitle("Volumen %d %%" % v, 900)
            return True
        return False

    def menu_bar_hover(self, pos, bar):
        for title, r in self.wm.top_menu_rects():
            if title != bar and r.collidepoint(pos):
                self.wm.top_menu(title, r)
                return True
        return False

    def menu_bar_step(self, bar, step):
        rects = self.wm.top_menu_rects()
        names = [t for t, _ in rects]
        title, r = rects[(names.index(bar) + step) % len(rects)]
        self.wm.top_menu(title, r)
        self.wm.menu.move(1)

    # ---- windows ----
    def show_desktop(self):
        wm = self.wm
        shown = [w for w in wm.windows if wm.shown(w)]
        if shown:
            self.hidden = shown
            for w in shown:
                w.minimized = True
            sfx("minimize")
        else:
            for w in self.hidden:
                if w in wm.windows:
                    w.minimized = False
            self.hidden = []
        wm.dirty = True

    def window_items(self, win):
        """The menu of a window: what cannot be done now is grey."""
        wm = self.wm
        can = tiling.resizable(win)
        here = tiling.place(win)
        put = tiling.put
        items = [("Minimizar", lambda: wm.minimize(win)),
                 ("Restaurar", (lambda: put(wm, win, "")) if here else None),
                 ("Maximizar", (lambda: put(wm, win, "max")) if can and here != "max" else None,
                  {"key": "Super+Arriba"}),
                 ("Mitad izquierda", (lambda: put(wm, win, "l")) if can and here != "l" else None),
                 ("Mitad derecha", (lambda: put(wm, win, "r")) if can and here != "r" else None),
                 None]
        items += workspaces.menu_items(wm, win)
        items += [None, ("Cerrar", lambda: wm.close(win), {"key": "Alt+F4"})]
        return items

    # ---- the dock ----
    def pins(self):
        from pyos import config
        from desktop import apps
        names = config.get("dock_fijos", None)
        if names is None:
            names = apps.DOCK
        known = apps.names()
        return [n for n in names if n in known]

    def pin(self, name, on):
        from pyos import config
        names = [n for n in self.pins() if n != name]
        if on:
            names.append(name)
        config.set("dock_fijos", names)
        self.wm.dirty = True

    def dock_menu(self, name, rect):
        from desktop import apps
        wm = self.wm
        mine = [w for w in wm.windows if w.name == name]
        items = []
        for w in mine:
            items.append((w.title[:36], lambda w=w: wm.focus(w), {"check": w is wm.top()}))
        if items:
            items.append(None)
        label = apps.label(name)
        items.append(("Nueva ventana" if mine else "Abrir " + label, lambda: wm.launch(name)))
        if name in self.pins():
            items.append(("Quitar del dock", lambda: self.pin(name, False)))
        else:
            items.append(("Fijar en el dock", (lambda: self.pin(name, True)) if name in apps.names() else None))

        def close_all():
            for w in mine:
                if w in wm.windows:
                    wm.close(w)
        items.append(("Cerrar todas" if len(mine) > 1 else "Cerrar", close_all if mine else None))
        sfx("menu")
        wm.menu = menus.Menu(wm, (rect.x - 20, wm.dock_rects()[0].y - 6), items, above=True)
        wm.dirty = True

    def dock_event(self, ev):
        wm = self.wm
        for name, r in wm.dock_rects()[1]:
            if not r.collidepoint(ev.pos):
                continue
            if ev.button == 3:
                self.dock_menu(name, r)
            elif ev.button == 2:
                wm.launch(name)
            elif ev.button in (4, 5):
                mine = [w for w in wm.windows if w.name == name]
                if mine:
                    top = wm.top()
                    i = mine.index(top) if top in mine else -1
                    wm.focus(mine[(i + (1 if ev.button == 5 else -1)) % len(mine)])
            else:
                return False
            return True
        return ev.button != 1

    # ---- the pointer ----
    def pointer(self, shape):
        if shape != self.cursor:
            self.cursor = shape
            pygame.mouse.set_cursor(shape)

    def hover(self, pos):
        """The shape of the pointer over pos."""
        wm = self.wm
        if wm.drag:
            return
        if self.pop or wm.menu or wm.dialog:
            self.pointer(pygame.SYSTEM_CURSOR_ARROW)
            return
        win, edge = tiling.edge_at(wm, pos)
        if edge:
            self.pointer(tiling.CURSORS[edge])
            return
        shape = pygame.SYSTEM_CURSOR_ARROW
        win = wm.window_at(pos)
        if win is not None and pos[1] >= win.y + T.TITLE_H and not wm.dock_rects()[0].collidepoint(pos):
            if win.name in ("editor", "bloc", "terminal"):
                shape = pygame.SYSTEM_CURSOR_IBEAM
            form = getattr(win.app, "form", None)
            ox, oy = win.client_origin()
            for wd in getattr(form, "widgets", ()):
                if isinstance(wd, ui.Field) and wd.rect.collidepoint((pos[0] - ox, pos[1] - oy)):
                    shape = pygame.SYSTEM_CURSOR_IBEAM
        self.pointer(shape)

    # ---- events ----
    def event(self, ev):
        """True when the shell used the event."""
        wm = self.wm
        kind = ev.type
        if kind == pygame.MOUSEWHEEL:
            return True                  # the desktop's apps scroll with buttons 4 and 5
        if kind == pygame.KEYUP:
            if ev.key in SUPER:
                tap, self.tap = self.tap, False
                if tap:
                    self.open_menu()
                return True
        elif kind == pygame.KEYDOWN:
            if ev.key in SUPER:
                self.tap = True
                return True
            self.tap = False
            if self.shortcut(ev):
                return True
        elif kind == pygame.MOUSEBUTTONDOWN:
            self.tap = False
        if wm.menu:
            return False
        if self.pop:
            pop = self.pop
            if kind == pygame.MOUSEBUTTONDOWN and ev.button not in (4, 5) and ev.pos[1] < T.TOP_H and not pop.rect.collidepoint(ev.pos):
                before = pop.kind
                self.pop = None
                wm.dirty = True
                wm.mouse_down(ev)                    # another button of the bar, or the same one
                if self.pop is not None and self.pop.kind == before:
                    self.pop = None
                return True
            if kind == pygame.MOUSEMOTION:
                self.pointer(pygame.SYSTEM_CURSOR_ARROW)
            return pop.event(ev)
        if kind == pygame.MOUSEMOTION:
            if isinstance(wm.drag, tiling.Resize):
                wm.drag.to(ev.pos)
                wm.dirty = True
                return True
            self.hover(ev.pos)
        elif kind == pygame.MOUSEBUTTONUP:
            if isinstance(wm.drag, tiling.Resize):
                wm.drag = None
                wm.dirty = True
                return True
        elif kind == pygame.MOUSEBUTTONDOWN:
            if ev.pos[1] >= T.TOP_H and wm.dock_rects()[0].collidepoint(ev.pos):
                return self.dock_event(ev)
            if ev.button == 1:
                win, edge = tiling.edge_at(wm, ev.pos)
                if edge:
                    wm.focus(win)
                    wm.desktop_focus = False
                    wm.drag = tiling.Resize(win, edge, ev.pos)
                    return True
        return False

    def shortcut(self, ev):
        wm, k = self.wm, ev.key
        alt, ctrl, shift = ev.mod & pygame.KMOD_LALT, ui.ctrl(ev), ui.shift(ev)
        sup = ev.mod & (pygame.KMOD_LMETA | pygame.KMOD_RMETA)
        sw = self.pop if isinstance(self.pop, switcher.Switcher) else None
        if k == pygame.K_TAB and (alt or sup):
            if sw:
                sw.step(-1 if shift else 1)
            else:
                switcher.open_switcher(wm, -1 if shift else 1)
                if self.pop:
                    self.pop.kind = "switch"
            return True
        if ctrl and alt:
            if k in (pygame.K_LEFT, pygame.K_RIGHT):
                n = wm.ws + (1 if k == pygame.K_RIGHT else -1)
                self.pop = None
                if shift and wm.top():
                    workspaces.move(wm, wm.top(), n)
                    if 0 <= n < workspaces.COUNT:
                        self.osd = ("ws", time.ticks_ms() + 900)
                else:
                    workspaces.go(wm, n)
                wm.dirty = True
                return True
            if k == pygame.K_UP:
                self.open_overview()
                return True
            if k == pygame.K_DOWN:
                switcher.open_switcher(wm, 1, True)
                if self.pop:
                    self.pop.kind = "switch"
                return True
            if k == pygame.K_t:
                self.pop = None
                wm.launch("terminal")
                return True
        if sup:
            if k in ARROWS:
                self.pop = None
                tiling.arrow(wm, ARROWS[k])
                wm.dirty = True
            elif k == pygame.K_d:
                self.pop = None
                self.show_desktop()
            elif k == pygame.K_e:
                self.pop = None
                wm.launch("files")
            elif k == pygame.K_l:
                self.pop = None
                from desktop import splash
                splash.lock_screen(wm)
            elif k == pygame.K_n:
                self.open_notes()
            elif k == pygame.K_s:
                self.open_quick()
            elif k == pygame.K_c:
                self.open_calendar()
            elif k == pygame.K_F1:
                self.open_help()
            return True
        if wm.dialog:
            return False
        if k == pygame.K_SPACE and ctrl:
            self.open_menu()
            return True
        if k == pygame.K_F4 and alt:
            if self.pop:
                self.pop = None
            elif wm.top():
                wm.close(wm.top())
            wm.dirty = True
            return True
        return False
