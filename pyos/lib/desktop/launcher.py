# The application menu: categories on the left, applications on the right, and a
# search that finds applications, settings and files at once. Opens with the
# SnakeyOS button, the Super key or Ctrl+Space; works with the keyboard alone.
import os
import pygame
from desktop import theme as T, ui, icons
from desktop.popover import Popover, sfx

#   category, its apps (those installed later go to "Accesorios")
CATEGORIES = (
    ("Internet", ("browser", "store")),
    ("Oficina", ("escritor", "hoja", "presentaciones", "editor", "bloc", "calendario", "tareas", "notas")),
    ("Multimedia", ("music", "videos", "images", "paint", "recortes")),
    ("Accesorios", ("files", "calc", "clock", "caracteres", "lupa", "teclado", "jeancode")),
    ("Sistema", ("settings", "terminal", "sysmon", "disks", "updates", "snapshots", "pywin",
                 "installer", "welcome", "about")),
    ("Juegos", ("snake", "blocks", "mines", "solitario", "dosmil", "espacio", "pelota", "cubo")),
)
ABOUT = {
    "browser": "Navegar por la web", "store": "Instalar aplicaciones", "files": "Carpetas y archivos",
    "editor": "Editar texto y código", "bloc": "Notas de texto sencillas", "escritor": "Documentos con formato",
    "hoja": "Hoja de cálculo", "presentaciones": "Diapositivas", "calendario": "Citas y fechas",
    "tareas": "Lista de cosas por hacer", "notas": "Notas adhesivas", "music": "Escuchar música",
    "videos": "Ver vídeos", "images": "Ver fotos", "paint": "Dibujar", "recortes": "Capturar la pantalla",
    "calc": "Hacer cuentas", "clock": "Hora, alarmas y cronómetro", "caracteres": "Símbolos y acentos",
    "lupa": "Ampliar la pantalla", "teclado": "Teclado en pantalla", "jeancode": "Programar con asistente",
    "settings": "Configurar el equipo", "terminal": "Línea de órdenes de Python", "sysmon": "Procesos y memoria",
    "disks": "Discos y particiones", "updates": "Actualizar el sistema", "pywin": "Programas de Windows",
    "snapshots": "Copias para volver atrás", "welcome": "Primeros pasos",
    "installer": "Poner el sistema en el disco de este equipo", "about": "Versión y equipo", "snake": "La serpiente clásica", "blocks": "Encaja las piezas",
    "mines": "Descubre las minas", "solitario": "Cartas", "dosmil": "Junta números hasta 2048", "espacio": "Naves en el espacio",
    "pelota": "Rompe los ladrillos", "cubo": "Demostración en 3D",
}
#   settings section (ASCII start of its name), words that find it
PAGES = (
    ("Pantalla", "pantalla resolución brillo luz nocturna escala"),
    ("Personaliz", "personalización tema oscuro fondo color acento dock iconos animaciones"),
    ("Sonido", "sonido volumen audio"),
    ("Rat", "ratón teclado puntero zurdo idioma"),
    ("Fecha", "fecha hora zona reloj"),
    ("Red", "red internet proxy cortafuegos ip"),
    ("Usuarios", "usuarios cuentas contraseña"),
    ("Accesibilidad", "accesibilidad contraste texto"),
    ("Notificaciones", "notificaciones avisos molestar"),
    ("Privacidad", "privacidad historial javascript"),
    ("Almacen", "almacenamiento disco espacio libre"),
    ("Energ", "energía apagar bloquear suspender"),
)
FAVOURITES = ["browser", "files", "terminal", "editor", "music", "images", "settings", "store"]
PLAIN = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u", "ñ": "n"}
ROW, SIDE = 42, 172


def plain(s):
    return "".join(PLAIN.get(c, c) for c in s.lower())


def favourites():
    from pyos import config
    return list(config.get("favoritos", None) or FAVOURITES)


def remember(name, args):
    """Called when something opens: the menu's "Recientes"."""
    from pyos import config
    if args:
        path = args[0]
        if not (isinstance(path, str) and path.startswith("/")):
            return
        try:
            if os.stat(path)[0] & 0x4000:
                return
        except OSError:
            return
        key, item = "recientes_archivos", path
    else:
        key, item = "recientes_apps", name
    old = config.get(key, [])
    if not old or old[0] != item:
        config.set(key, ([item] + [x for x in old if x != item])[:8])


def open_file(wm, path, folder=False):
    ext = path.rsplit(".", 1)[-1].lower()
    for app, exts in (("images", ("png", "jpg", "jpeg", "bmp", "gif")), ("music", ("mp3", "wav", "ogg")),
                      ("videos", ("mp4", "avi", "mpg", "mpeg", "mkv", "mov")),
                      ("editor", ("txt", "py", "md", "json", "ini", "cfg", "log", "csv", "html", "css"))):
        if not folder and ext in exts:
            wm.launch(app, path)
            return
    wm.launch("files", path if folder else path.rsplit("/", 1)[0])


def index_files(top="/disk", limit=600):
    """[(path, is folder)] of the person's files, nearest first."""
    out, todo = [], [(top, 0)]
    while todo and len(out) < limit:
        folder, depth = todo.pop(0)
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for n in names:
            if n.startswith(".") or (depth == 0 and n in ("etc", "var", "apps", "windows")):
                continue
            path = folder + "/" + n
            try:
                is_dir = bool(os.stat(path)[0] & 0x4000)
            except OSError:
                continue
            out.append((path, is_dir))
            if is_dir and depth < 3:
                todo.append((path, depth + 1))
            if len(out) >= limit:
                break
    return out


class Launcher(Popover):
    kind = "apps"

    def __init__(self, wm):
        from desktop import apps
        apps.scan()
        self.labels = {n: apps.label(n) for n in apps.names()}
        self.query = ""
        self.sel = 0
        self.scroll = 0
        self.files = None
        self._rows = None
        self.win_apps = self._windows_apps()
        h = min(548, T.SCREEN[1] - T.TOP_H - 16)
        Popover.__init__(self, wm, (8, T.TOP_H + 6, 640, h))
        placed = set()
        self.cats = [["Favoritos", [n for n in favourites() if n in self.labels]]]
        self.cats.append(["Todas", sorted(self.labels, key=lambda n: plain(self.labels[n]))])
        for title, names in CATEGORIES:
            placed.update(names)
            self.cats.append([title, [n for n in names if n in self.labels]])
        for c in self.cats:
            if c[0] == "Accesorios":
                c[1] += [n for n in self.labels if n not in placed]
        if self.win_apps:
            self.cats.append(["Windows", ["win:%d" % i for i in range(len(self.win_apps))]])
        self.cats.append(["Recientes", None])
        self.cat = 0
        self.per = max(1, (self.rect.h - 108) // ROW)

    def _windows_apps(self):
        try:
            from pywin import install
            return install.shortcuts()
        except Exception:
            return []

    # ---- what is listed ----
    def app_row(self, name):
        if name.startswith("win:"):
            label = self.win_apps[int(name[4:])]["name"]
            return (name, label, "Programa de Windows", "exe", lambda: self.run_windows(name))
        from desktop import apps
        return (name, self.labels[name], ABOUT.get(name, "Aplicación"), apps.icon_name(name),
                lambda: self.wm.launch(name))

    def file_row(self, path, folder):
        base = path.rsplit("/", 1)[-1]
        icon = "files" if folder else "editor"
        ext = base.rsplit(".", 1)[-1].lower()
        if ext in ("png", "jpg", "jpeg", "bmp", "gif"):
            icon = "images"
        elif ext in ("mp3", "wav"):
            icon = "music"
        return (path, base, path.rsplit("/", 1)[0], icon, lambda: open_file(self.wm, path, folder))

    def rows(self):
        """[(name, label, description, icon, open)] of the list on screen."""
        if self._rows is None:
            if self.query:
                self._rows = self.search(plain(self.query))
            else:
                title, names = self.cats[self.cat]
                if names is None:
                    from pyos import config
                    out = [self.app_row(n) for n in config.get("recientes_apps", []) if n in self.labels]
                    for p in config.get("recientes_archivos", []):
                        try:
                            os.stat(p)
                            out.append(self.file_row(p, False))
                        except OSError:
                            pass
                    self._rows = out
                else:
                    self._rows = [self.app_row(n) for n in names]
        return self._rows

    def search(self, q):
        names = [n for n in self.labels] + ["win:%d" % i for i in range(len(self.win_apps))]
        found = []
        for n in names:
            row = self.app_row(n)
            label = plain(row[1])
            if label.startswith(q):
                rank = 0
            elif q in label or q in n:
                rank = 1
            elif len(q) > 2 and q in plain(row[2]):
                rank = 2
            else:
                continue
            found.append((rank, label, row))
        found.sort(key=lambda f: (f[0], f[1]))
        out = [f[2] for f in found if f[0] < 2]
        if len(q) > 1:
            from desktop.apps import settings as page
            for start, words in PAGES:
                if any(w.startswith(q) for w in plain(words).split()):
                    for s in page.SECTIONS:
                        if s.startswith(start):
                            out.append(("ajustes:" + s, s, "Ajustes", "settings",
                                        lambda s=s: self.wm.launch("settings", s)))
            out += [f[2] for f in found if f[0] == 2]           # what only the description matches
            if self.files is None:
                self.files = index_files()
            hits = [(p, d) for p, d in self.files if q in plain(p.rsplit("/", 1)[-1])]
            out += [self.file_row(p, d) for p, d in hits[:12]]
        else:
            out += [f[2] for f in found if f[0] == 2]
        return out

    def changed(self):
        self._rows = None
        self.sel = self.scroll = 0

    # ---- painting ----
    def paint(self, scr):
        r = self.rect
        f, fb, small = ui.FONT(), ui.font(13, bold=True), ui.font(12)
        field = pygame.Rect(r.x + 12, r.y + 12, r.w - 24, 34)
        ui.box(scr, field, T.FIELD, T.ACCENT, 9)
        ui.text(scr, self.query or "Buscar aplicaciones, ajustes y archivos…", field.x + 12, field.y + 9,
                T.TEXT if self.query else T.MUTED, f, field.w - 24)
        if self.query:
            pygame.draw.rect(scr, T.TEXT, (field.x + 13 + ui.width(self.query, f), field.y + 8, 1, 18))
        top = r.y + 56
        step = min(30, (r.h - 108) // len(self.cats))
        for i, (title, _) in enumerate(self.cats):
            c = pygame.Rect(r.x + 10, top + i * step, SIDE - 14, step - 2)
            on = i == self.cat and not self.query
            if on:
                pygame.draw.rect(scr, T.ACCENT, c, 0, 7)
            elif self.hot(c):
                pygame.draw.rect(scr, T.BUTTON_HI, c, 0, 7)
            ui.text(scr, title, c.x + 12, c.y + (c.h - f.get_height()) // 2, T.ACCENT_TEXT if on else T.TEXT, f)
            self.spot(c, lambda i=i: self.pick(i))
        pygame.draw.line(scr, T.DIVIDER, (r.x + SIDE + 2, top), (r.x + SIDE + 2, r.bottom - 52))
        rows = self.rows()
        if not rows:
            ui.text(scr, "Sin resultados" if self.query else "Todavía no hay nada aquí",
                    r.x + SIDE + (r.w - SIDE) // 2, top + 60, T.MUTED, f, center=True)
        for name, label, about, icon, fn, c in self.visible():
            on = self.scroll <= self.sel < len(rows) and rows[self.sel][0] == name
            if on:
                pygame.draw.rect(scr, T.SELECT, c, 0, 9)
            scr.blit(icons.icon(icon, 32, label), (c.x + 8, c.y + 4))
            ui.text(scr, label, c.x + 50, c.y + 4, T.TEXT, fb, c.w - 60)
            ui.text(scr, about, c.x + 50, c.y + 22, T.MUTED, small, c.w - 60)
            self.spot(c, lambda name=name: self.open(name), lambda name=name: self.item_menu(name))
        if len(rows) > self.per:
            track = self.per * ROW
            h = max(24, track * self.per // len(rows))
            y = top + (track - h) * self.scroll // (len(rows) - self.per)
            pygame.draw.rect(scr, T.MUTED, (r.right - 8, y, 4, h), 0, 2)
        y = r.bottom - 44
        pygame.draw.line(scr, T.DIVIDER, (r.x + 1, y - 8), (r.right - 2, y - 8))
        actions = (("Bloquear", self.lock), ("Cerrar sesión", self.log_out), ("Consola", self.leave),
                   ("Reiniciar", self.reboot), ("Apagar", self.poweroff))
        x = r.right - 12
        for label, fn in reversed(actions):
            w = ui.width(label, f) + 24
            x -= w
            self.button(scr, (x, y, w, 30), label, fn)
            x -= 8

    def visible(self):
        """(name, label, description, icon, open, rect) of the rows on screen."""
        x, y, w = self.rect.x + SIDE + 8, self.rect.y + 56, self.rect.w - SIDE - 20
        out = []
        for k, row in enumerate(self.rows()[self.scroll:self.scroll + self.per]):
            out.append(row + (pygame.Rect(x, y + k * ROW, w, ROW - 2),))
        return out

    def cells(self):
        """(name, label, rect), for the robot."""
        return [(v[0], v[1], v[5]) for v in self.visible()]

    # ---- doing ----
    def pick(self, i):
        self.cat, self.query = i, ""
        self.changed()

    def open(self, name):
        for row in self.rows():
            if row[0] == name:
                sfx("click")
                self.close()
                row[4]()
                return

    def run_windows(self, name):
        from pywin import install
        install.launch(self.win_apps[int(name[4:])])

    def item_menu(self, name):
        if name not in self.labels:
            return
        from pyos import config
        favs = favourites()
        pins = self.wm.shell.pins()
        fav, pinned = name in favs, name in pins

        def set_fav():
            config.set("favoritos", [n for n in favs if n != name] if fav else favs + [name])
            self.cats[0][1] = [n for n in favourites() if n in self.labels]
            self.changed()

        self.wm.context_menu(self.wm.mouse, [
            ("Abrir", lambda: self.open(name)),
            None,
            ("Quitar de favoritos" if fav else "Añadir a favoritos", set_fav),
            ("Quitar del dock" if pinned else "Fijar en el dock", lambda: self.wm.shell.pin(name, not pinned))])

    def wheel(self, step, pos):
        self.scroll = max(0, min(max(0, len(self.rows()) - self.per), self.scroll + step))

    def event(self, ev):
        if ev.type == pygame.MOUSEMOTION and not self.held:
            rows = self.rows()
            for name, _, c in self.cells():
                if c.collidepoint(ev.pos):
                    for i, row in enumerate(rows):
                        if row[0] == name:
                            self.sel = i
        return Popover.event(self, ev)

    def key(self, ev):
        k = ev.key
        n = len(self.rows())
        if k == pygame.K_RETURN or k == pygame.K_KP_ENTER:
            if 0 <= self.sel < n:
                self.open(self.rows()[self.sel][0])
            return
        if k in (pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            d = {pygame.K_UP: -1, pygame.K_DOWN: 1, pygame.K_PAGEUP: -self.per, pygame.K_PAGEDOWN: self.per}[k]
            self.sel = max(0, min(n - 1, self.sel + d))
            self.scroll = max(self.sel - self.per + 1, min(self.scroll, self.sel))
        elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_TAB):
            back = k == pygame.K_LEFT or (k == pygame.K_TAB and ui.shift(ev))
            self.query = ""
            self.cat = (self.cat + (-1 if back else 1)) % len(self.cats)
            self.changed()
        elif k == pygame.K_BACKSPACE:
            self.query = self.query[:-1]
            self.changed()
        elif ui.is_text_key(ev):
            self.query += ev.unicode
            self.changed()

    def close(self):
        self.wm.launcher = None

    def lock(self):
        from desktop import splash
        self.close()
        splash.lock_screen(self.wm)

    def log_out(self):
        from desktop import splash
        self.close()
        self.wm.later(lambda: splash.log_out(self.wm))

    def poweroff(self):
        from desktop.quick import power
        self.close()
        power(self.wm, "Apagar", "poweroff")

    def reboot(self):
        from desktop.quick import power
        self.close()
        power(self.wm, "Reiniciar", "reset")

    def leave(self):
        self.close()
        self.wm.running = False
