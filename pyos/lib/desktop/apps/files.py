# Archivos: the file manager. Icon and list views with thumbnails, tabs,
# history, multiple selection, drag and drop, copy/move/trash with progress
# and undo (desktop.fileops), recursive search, bookmarks and properties.
import os
import time
import _thread
import pygame
from desktop import theme as T, ui, places, glass, fileops, fileui, clipboard
from desktop.fileui import symbol, KINDS
from desktop.wm import App
from pyos import config

SIDE_W = 172
TOOL_H = 46
PATH_H = 30
TAB_H = 28
HEAD_H = 24
STATUS_H = 28
ROW_H = 28
CELL_W, CELL_H = 104, 100
THUMB = 56
THUMB_MAX = 3 << 20                      # bigger pictures keep their icon
RESULTS_MAX = 300

SIDE = [("Escritorio", "desktop"), ("Documentos", "documents"), ("Descargas", "downloads"),
        ("Imagenes", "images"), ("Musica", "music"), (".Papelera", "trash")]
_thumbs = {}                             # (path, size, mtime) -> surface or None


def _wm():
    from desktop import wm
    return wm.wm


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def mods():
    m = pygame.key.get_mods()
    return bool(m & pygame.KMOD_CTRL), bool(m & pygame.KMOD_SHIFT)


class Entry:
    def __init__(self, name, path, isdir, size, mtime):
        self.name, self.path, self.isdir, self.size, self.mtime = name, path, isdir, size, mtime
        self.kind = "folder" if isdir else places.kind_of_name(name)


def read_entry(path, name):
    try:
        st = os.stat(path)
    except OSError:
        return None
    isdir = st[0] & 0x4000 != 0
    t = st[8] if len(st) > 8 and places.real_time(st[8]) else None
    return Entry(name, path, isdir, 0 if isdir else st[6], t)


class Tab:
    def __init__(self, path):
        self.path = path
        self.back, self.forward = [], []
        self.sel = set()                 # paths
        self.cursor = None               # the path the keyboard is on
        self.anchor = None               # where a Shift range starts
        self.top = 0                     # first visible line
        self.results = None              # [Entry] of a search in subfolders
        self.query = ""


class Files(App):
    title = "Archivos"
    size = (800, 500)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        places.ensure()
        start = path or places.desktop()
        if not places.is_dir(start):
            start = places.home()
        self.tabs = [Tab(start)]
        self.tab = self.tabs[0]
        self.view = config.get("archivos_vista") or "grid"
        self.sort = config.get("archivos_orden") or "name"
        self.reverse = bool(config.get("archivos_orden_inverso"))
        self.hidden = bool(config.get("archivos_ocultos"))
        self.all = []
        self.entries = []
        self.press = None                # (pos, entry under it, was selected)
        self.band = None                 # rubber band (x0, y0, x1, y1)
        self.dragging = None             # [paths] being dragged
        self.drop = None                 # folder under a drag
        self.drag_pos = (0, 0)
        self.last_click = (0, None)
        self.hover = None
        self.typed = ("", 0)
        self.searching = 0               # id of the running search (0: none)
        self.space = None
        self.side = []
        self.crumbs = []
        self.form = ui.Form()
        self.search = self.form.add(ui.Field((0, 9, 180, 28), "", self._search_enter, placeholder="Buscar..."))
        self.load()

    # ---- the folder ----
    @property
    def path(self):
        return self.tab.path

    def load(self):
        t = self.tab
        if not places.is_dir(t.path):
            t.path = places.home()
        try:
            names = os.listdir(t.path)
        except OSError as e:
            names = []
            _wm().toast("error: " + fileops.explain(e))
        trash = t.path == places.trash()
        out = []
        for n in names:
            if n.startswith(places.ORIGINS) or n.startswith(".~"):
                continue
            if n.startswith(".") and not (self.hidden or trash):
                continue
            e = read_entry(places.join(t.path, n), n)
            if e:
                out.append(e)
        self.all = out
        sp = places.space(t.path)
        self.space = sp[1] if sp else None
        self._build_side()
        self.apply()
        self.win.set_title("Archivos - " + places.label(t.path))

    def apply(self):
        """Filter and sort what is shown."""
        t = self.tab
        if t.results is not None:
            rows = list(t.results)
        else:
            q = self.search.text.strip().lower()
            rows = [e for e in self.all if q in e.name.lower()] if q else list(self.all)
        key = self.sort

        def k(e):
            n = e.name.lower()
            if key == "size":
                return (e.size, n)
            if key == "type":
                return (KINDS.get(e.kind, ""), places.ext(e.name), n)
            if key == "date":
                return (e.mtime or 0, n)
            return n
        dirs = sorted([e for e in rows if e.isdir], key=k, reverse=self.reverse)
        files = sorted([e for e in rows if not e.isdir], key=k, reverse=self.reverse)
        self.entries = dirs + files
        here = set(e.path for e in self.entries)
        t.sel = set(p for p in t.sel if p in here)
        if t.cursor not in here:
            t.cursor = None
        t.top = max(0, min(t.top, self.max_top()))
        self.hover = None

    def folder_changed(self, folders, made=(), job=None):
        t = self.tab
        if t.path in folders or not places.is_dir(t.path) or places.trash() in folders:
            if t.results is not None:
                t.results = [e for e in t.results if fileops.exists(e.path)]
            made = [p for p in made if places.parent(p) == t.path]
            self.load()
            if made:
                t.sel = set(made)
                t.cursor = t.anchor = made[0]
                self.reveal()
        else:
            self._build_side()
        self.win.dirty = True
        _wm().dirty = True

    def go(self, path, history=True):
        path = path.rstrip("/") or "/"
        t = self.tab
        if not places.is_dir(path):
            _wm().toast("error: la carpeta no existe")
            return
        if history and path != t.path:
            t.back.append(t.path)
            del t.back[:-50]
            t.forward = []
        t.path = path
        t.sel, t.cursor, t.anchor, t.top = set(), None, None, 0
        self._end_search()
        self.load()

    def go_back(self, forward=False):
        t = self.tab
        src, dst = (t.forward, t.back) if forward else (t.back, t.forward)
        while src:
            p = src.pop()
            if places.is_dir(p) and p != t.path:
                dst.append(t.path)
                self.go(p, False)
                return

    def up(self):
        if self.path != "/":
            old = self.path
            self.go(places.parent(old))
            if old in [e.path for e in self.entries]:
                self.tab.sel = {old}
                self.tab.cursor = self.tab.anchor = old
                self.reveal()

    # ---- tabs ----
    def new_tab(self, path=None):
        t = Tab(path or self.path)
        self.tabs.insert(self.tabs.index(self.tab) + 1, t)
        self.switch(t)

    def switch(self, t):
        self.tab = t
        self.search.set(t.query)
        self.searching = 0
        self.load()

    def close_tab(self, t=None):
        t = t or self.tab
        if len(self.tabs) == 1:
            _wm().close(self.win)
            return
        i = self.tabs.index(t)
        self.tabs.remove(t)
        if t is self.tab:
            self.switch(self.tabs[min(i, len(self.tabs) - 1)])

    # ---- search ----
    def _end_search(self):
        self.searching = 0
        self.tab.results = None
        self.tab.query = ""
        self.search.set("")

    def _search_enter(self, text):
        """Enter: look in the subfolders too."""
        q = text.strip().lower()
        self.search.focus = False
        if not q:
            return
        t, root = self.tab, self.path
        t.results, t.query, t.top = [], text, 0
        self.searching += 1
        my, found, hidden = self.searching, [], self.hidden
        self.apply()

        def work():
            queue = [root]
            while queue and self.searching == my and len(found) < RESULTS_MAX:
                folder = queue.pop(0)
                try:
                    names = os.listdir(folder)
                except OSError:
                    continue
                for n in names:
                    if n.startswith(".") and not hidden:
                        continue
                    p = places.join(folder, n)
                    e = read_entry(p, p[len(root.rstrip("/")) + 1:])
                    if e is None:
                        continue
                    if e.isdir and p not in ("/dev", "/proc"):
                        queue.append(p)
                    if q in n.lower() and len(found) < RESULTS_MAX:
                        found.append(e)
                time.sleep_ms(1)

            def done():
                if self.searching == my and t is self.tab and self.win.app is self:
                    self.searching = 0
                    t.results = found
                    self.apply()
                    self.win.dirty = True
                    _wm().dirty = True
            _wm().later(done)
        _thread.start_new_thread(work, ())

    # ---- geometry ----
    def tabs_h(self):
        return TAB_H if len(self.tabs) > 1 else 0

    def area(self):
        y = TOOL_H + PATH_H + self.tabs_h() + (HEAD_H if self.view == "list" else 4)
        return pygame.Rect(SIDE_W, y, self.win.w - SIDE_W, max(20, self.win.h - STATUS_H - y))

    def cols(self):
        return max(1, (self.area().w - 16) // CELL_W) if self.view == "grid" else 1

    def line_h(self):
        return CELL_H if self.view == "grid" else ROW_H

    def lines(self):
        return max(1, self.area().h // self.line_h())

    def max_top(self):
        c = self.cols()
        return max(0, (len(self.entries) + c - 1) // c - self.lines())

    def cell(self, i):
        """The rectangle of entry i on the window (it may be out of sight)."""
        a, c = self.area(), self.cols()
        row = i // c - self.tab.top
        if self.view == "grid":
            return pygame.Rect(a.x + 8 + (i % c) * CELL_W, a.y + row * CELL_H, CELL_W - 4, CELL_H - 4)
        return pygame.Rect(a.x + 6, a.y + row * ROW_H, a.w - 18, ROW_H)

    def visible(self):
        c = self.cols()
        first = self.tab.top * c
        return range(first, min(len(self.entries), first + (self.lines() + 1) * c))

    def entry_at(self, pos):
        a = self.area()
        if pos is None or not a.collidepoint(pos):
            return None
        for i in self.visible():
            if self.cell(i).collidepoint(pos):
                return self.entries[i]
        return None

    def index(self, path):
        for i, e in enumerate(self.entries):
            if e.path == path:
                return i
        return None

    def reveal(self):
        i = self.index(self.tab.cursor)
        if i is None:
            return
        row, n = i // self.cols(), self.lines()
        self.tab.top = max(0, min(max(self.tab.top, row - n + 1), row, self.max_top()))

    def resized(self, w, h):
        self.tab.top = max(0, min(self.tab.top, self.max_top()))

    # ---- actions ----
    def selected(self):
        return [e for e in self.entries if e.path in self.tab.sel]

    def paths(self):
        return [e.path for e in self.selected()]

    def open_entry(self, e):
        if e.isdir:
            self.go(e.path)
        elif places.parent(e.path) == places.trash():
            _wm().toast("Restaura el archivo para abrirlo")
        else:
            _sfx("open")
            places.open_path(e.path)

    def open_selected(self):
        items = self.selected()
        if len(items) == 1:
            self.open_entry(items[0])
        else:
            for e in items[:6]:
                if e.isdir:
                    self.new_tab(e.path)
                else:
                    places.open_path(e.path)

    def copy(self, cut=False):
        p = self.paths()
        if p:
            clipboard.set_files(p, cut)
            _wm().toast("%d %s" % (len(p), "para mover" if cut else "copiado" if len(p) == 1 else "copiados"))

    def paste(self, folder=None):
        files, cut = clipboard.get_files()
        files = [p for p in files if fileops.exists(p)]
        if not files:
            return
        if cut:
            clipboard.set("")
        fileops.start(fileops.Job("move" if cut else "copy", files, folder or self.path))

    def duplicate(self):
        for p in self.paths():
            fileops.start(fileops.Job("copy", [p], places.parent(p)))

    def trash(self, forever=False):
        p = self.paths()
        if not p:
            return
        if forever or places.parent(p[0]) == places.trash():
            what = "«%s»" % places.basename(p[0]) if len(p) == 1 else "%d elementos" % len(p)

            def done(ok):
                if ok:
                    _sfx("trash")
                    fileops.start(fileops.Job("delete", p))
            _wm().confirm("¿Borrar para siempre %s?" % what, "No se podrá recuperar.", done)
        else:
            _sfx("trash")
            fileops.start(fileops.Job("trash", p))

    def restore(self):
        if self.paths():
            fileops.start(fileops.Job("restore", self.paths()))

    def empty_trash(self):
        items = [places.join(places.trash(), n) for n in places.trash_items()]
        if not items:
            _wm().toast("La papelera está vacía")
            return

        def done(ok):
            if ok:
                _sfx("trash")

                def work(job):
                    job.count = len(items)
                    for p in items:
                        job.check()
                        job.current = p
                        places.remove(p)
                        job.advance(0, 1)
                    places.save_trash_info({})
                    job.changed.add(places.trash())
                fileops.start(fileops.Job("delete", items, work=work, title="Vaciando la papelera"))
        _wm().confirm("¿Vaciar la papelera?", "%d elementos se borrarán para siempre." % len(items), done)

    def undo(self):
        job = fileops.undo_job()
        if job:
            _wm().toast("Deshacer: " + job.what)
            fileops.start(job)
        else:
            _wm().toast("No hay nada que deshacer")

    def _made(self, what, path):
        fileops.note(what, [("created", path)])
        self.load()
        self.tab.sel = {path}
        self.tab.cursor = self.tab.anchor = path
        self.reveal()
        self.win.dirty = True

    def new_folder(self):
        folder = self.path

        def done(name):
            name = name.strip() or "Carpeta nueva"
            why = places.check_name(name)
            if why:
                _wm().toast("error: " + why)
                return
            try:
                self._made("Nueva carpeta", places.join(folder, places.new_folder(folder, name)))
            except OSError as e:
                _wm().toast("error: " + fileops.explain(e))
        _wm().ask("Nueva carpeta", "Nombre de la carpeta:", places.unique(folder, "Carpeta nueva"), done)

    def new_document(self):
        folder = self.path

        def done(name):
            name = name.strip() or "Documento nuevo.txt"
            name = name if "." in name else name + ".txt"
            why = places.check_name(name)
            if why:
                _wm().toast("error: " + why)
                return
            try:
                self._made("Nuevo documento", places.join(folder, places.new_file(folder, name)))
            except OSError as e:
                _wm().toast("error: " + fileops.explain(e))
        _wm().ask("Nuevo documento", "Nombre del documento:", "Documento nuevo.txt", done)

    def rename(self):
        items = self.selected()
        if len(items) != 1:
            return
        path = items[0].path
        folder, old = places.parent(path), places.basename(path)
        if places.protected(path) or folder == places.trash():
            _wm().toast("error: no se puede renombrar")
            return

        def done(new):
            try:
                name = places.rename(folder, old, new)
            except (OSError, ValueError) as e:
                _wm().toast("error: " + fileops.explain(e))
                return
            if name != old:
                to = places.join(folder, name)
                fileops.note("Renombrar", [("moved", path, to)])
                fileops.refresh({folder}, [to])
        _wm().ask("Renombrar", "Nuevo nombre:", old, done)

    def properties(self):
        _wm().open(fileui.PropsWindow, self.paths() or [self.path], name="files")

    def compress(self):
        from desktop import archives
        p = self.paths()
        if p:
            archives.ask_compress(p, self.path)

    def extract_here(self, path):
        from desktop import archives
        fileops.start(archives.extract_job(path, places.parent(path)))

    def bookmarks(self):
        return [p for p in (config.get("marcadores") or []) if places.is_dir(p)]

    def bookmark(self, path, add=True):
        b = [p for p in self.bookmarks() if p != path]
        if add:
            b.append(path)
        config.set("marcadores", b)
        self._build_side()
        self.win.dirty = True

    def set_view(self, v):
        self.view = v
        config.set("archivos_vista", v)
        self.tab.top = 0
        self.reveal()

    def sort_by(self, key, reverse=None):
        self.reverse = (not self.reverse if key == self.sort else False) if reverse is None else reverse
        self.sort = key
        config.set("archivos_orden", key)
        config.set("archivos_orden_inverso", self.reverse)
        self.apply()
        self.reveal()

    def toggle_hidden(self):
        self.hidden = not self.hidden
        config.set("archivos_ocultos", self.hidden)
        self.load()

    def select_all(self):
        self.tab.sel = set(e.path for e in self.entries)

    def ask_location(self):
        def done(p):
            p = p.strip()
            if places.is_dir(p):
                self.go(p)
            elif fileops.exists(p):
                places.open_path(p)
            elif p:
                _wm().toast("error: esa ruta no existe")
        _wm().ask("Ir a la carpeta", "Ruta:", self.path, done)

    # ---- menus ----
    def menu(self, items):
        _wm().context_menu(_wm().mouse, items)

    def open_with_menu(self, e):
        from desktop import apps
        items = [(apps.label(n), lambda v=n: places.open_with(e.path, v)) for n in places.openers(e.path)]
        items += [None, ("Elegir la predeterminada...", self.properties)]
        self.menu(items)

    def item_menu(self):
        items = self.selected()
        one = items[0] if len(items) == 1 else None
        if places.parent(items[0].path) == places.trash():
            return [("Restaurar", self.restore), ("Borrar para siempre", self.trash), None,
                    ("Propiedades", self.properties)]
        out = [("Abrir", self.open_selected)]
        if one and one.isdir:
            out.append(("Abrir en una pestaña nueva", lambda: self.new_tab(one.path)))
        elif one:
            out.append(("Abrir con...", lambda: self.open_with_menu(one)))
        if one and self.tab.results is not None:
            out.append(("Abrir su carpeta", lambda: self.show_in_folder(one.path)))
        out += [None, ("Cortar", lambda: self.copy(True)), ("Copiar", self.copy)]
        if one and one.isdir and clipboard.get_files()[0]:
            out.append(("Pegar en la carpeta", lambda: self.paste(one.path)))
        out.append(("Duplicar", self.duplicate))
        if one:
            out.append(("Renombrar", self.rename))
        out.append(None)
        if one and one.kind == "archive":
            out.append(("Extraer aquí", lambda: self.extract_here(one.path)))
        out.append(("Comprimir...", self.compress))
        if one and one.isdir:
            out.append(("Añadir a marcadores", lambda: self.bookmark(one.path)))
        out += [("Enviar al Escritorio",
                 lambda: fileops.start(fileops.Job("copy", self.paths(), places.desktop()))),
                ("Mover a la papelera", self.trash), None, ("Propiedades", self.properties)]
        return out

    def show_in_folder(self, path):
        self.go(places.parent(path))
        self.tab.sel = {path}
        self.tab.cursor = self.tab.anchor = path
        self.reveal()

    def folder_menu(self):
        if self.path == places.trash():
            return [("Vaciar la papelera", self.empty_trash), ("Seleccionar todo", self.select_all), None,
                    ("Propiedades", self.properties)]
        items = [("Nueva carpeta", self.new_folder), ("Nuevo documento de texto", self.new_document), None]
        if clipboard.get_files()[0]:
            items.append(("Pegar", self.paste))
        label = fileops.undo_label()
        if label:
            items.append(("Deshacer " + label.lower(), self.undo))
        items += [("Seleccionar todo", self.select_all),
                  ("Ordenar por...", lambda: self.menu(self.sort_menu())),
                  ("Ocultar archivos ocultos" if self.hidden else "Mostrar archivos ocultos", self.toggle_hidden),
                  None, ("Abrir una terminal aquí", lambda: _wm().launch("terminal", self.path)),
                  ("Añadir a marcadores", lambda: self.bookmark(self.path)),
                  ("Propiedades", self.properties)]
        return items

    def sort_menu(self):
        return [(("• " if self.sort == k else "") + n, lambda v=k: self.sort_by(v))
                for k, n in (("name", "Nombre"), ("size", "Tamaño"), ("type", "Tipo"), ("date", "Fecha"))]

    def app_menu(self):
        return [("Nueva pestaña", self.new_tab), ("Nueva ventana", lambda: _wm().launch("files", self.path)),
                ("Ir a la ruta...", self.ask_location), ("Actualizar", self.load), None] + self.folder_menu()

    def side_menu(self, path, what):
        items = [("Abrir", lambda: self.go(path)), ("Abrir en una pestaña nueva", lambda: self.new_tab(path))]
        if what == "bookmark":
            items.append(("Quitar de marcadores", lambda: self.bookmark(path, False)))
        if path == places.trash():
            items.append(("Vaciar la papelera", self.empty_trash))
        items.append(("Propiedades", lambda: _wm().open(fileui.PropsWindow, [path], name="files")))
        return items

    # ---- side bar ----
    def _build_side(self):
        """[(kind, y, label, path, icon, fraction used)] ; y is the top of a 26 px row."""
        out = [("head", 18, "LUGARES", None, None, None)]
        y = 45
        full = bool(places.trash_items())
        for folder, icon in SIDE:
            p = places.path(folder)
            if icon == "trash" and full:
                icon = "trashfull"
            out.append(("place", y, places.label(p), p, icon, None))
            y += 28
        marks = self.bookmarks()
        if marks:
            y += 8
            out.append(("head", y, "MARCADORES", None, None, None))
            y += 20
            for p in marks[:6]:
                out.append(("bookmark", y, places.label(p), p, "bookmark", None))
                y += 28
        y += 8
        out.append(("head", y, "DISCOS", None, None, None))
        y += 20
        mounted = places.mounts()
        for p, icon in (("/disk", "disk"), ("/usb", "usb"), ("/", "system")):
            if p in mounted:
                sp = places.space(p) if p != "/" else None
                used = 1 - sp[1] / sp[0] if sp and sp[0] else None
                out.append(("drive", y, places.label(p), p, icon, used))
                y += 30
        self.side = out

    def side_at(self, pos):
        if pos is None or pos[0] >= SIDE_W:
            return None
        for row in self.side:
            if row[0] != "head" and row[1] <= pos[1] < row[1] + 27:
                return row
        return None

    # ---- drawing ----
    def draw_side(self, surf):
        h = self.win.h
        if glass.is_contrast():
            pygame.draw.rect(surf, T.WIN_BG, (0, 0, SIDE_W, h))
        else:
            tint = (20, 24, 34) if glass.is_dark() else (232, 238, 248)
            pygame.draw.rect(surf, tint, (0, 0, SIDE_W, h))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W - 1, 0), (SIDE_W - 1, h))
        head = ui.font(11, bold=True)
        for kind, y, label, path, icon, used in self.side:
            if kind == "head":
                ui.text(surf, label, 16, y, T.MUTED, head)
                continue
            active = path == self.path
            pill = (8, y, SIDE_W - 16, 27)
            if self.drop == path and self.dragging:
                ui.box(surf, pill, T.ACCENT, None, 7)
                active = None
            elif active:
                ui.box(surf, pill, T.SELECT, T.ACCENT if glass.is_contrast() else None, 7)
            elif self.hover == ("side", path):
                ui.box(surf, pill, T.BUTTON_HI, None, 7)
            fg = T.ACCENT_TEXT if active is None else T.TEXT
            surf.blit(symbol(icon, fg), (18, y + 4))
            ui.text(surf, label, 44, y + 6, fg, None, SIDE_W - 56)
            if used is not None:
                pygame.draw.rect(surf, T.DIVIDER, (44, y + 24, SIDE_W - 62, 3))
                pygame.draw.rect(surf, T.ACCENT, (44, y + 24, max(2, int((SIDE_W - 62) * used)), 3))

    def tool_buttons(self):
        """[(name, rect, enabled)] of the drawn buttons."""
        w, t = self.win.w, self.tab
        x = SIDE_W + 8
        out = [("left", pygame.Rect(x, 9, 30, 28), bool(t.back)),
               ("right", pygame.Rect(x + 32, 9, 30, 28), bool(t.forward)),
               ("up", pygame.Rect(x + 64, 9, 30, 28), t.path != "/"),
               ("menu", pygame.Rect(w - 38, 9, 30, 28), True),
               ("list" if self.view == "grid" else "grid", pygame.Rect(w - 70, 9, 30, 28), True)]
        if t.path == places.trash():
            out.append(("empty", pygame.Rect(w - 172, 9, 96, 28), bool(self.entries)))
        else:
            out.append(("plus", pygame.Rect(w - 102, 9, 30, 28), True))
        return out

    def draw_bars(self, surf):
        w = self.win.w
        pygame.draw.rect(surf, T.TITLE_BG, (SIDE_W, 0, w - SIDE_W, TOOL_H + PATH_H))
        right = w - 110
        for name, r, on in self.tool_buttons():
            if self.hover == ("tool", name) and on:
                ui.box(surf, r, T.BUTTON_HI, None, 7)
            if name == "empty":
                ui.box(surf, r, T.BUTTON_HI if self.hover == ("tool", name) else T.BUTTON, None, 7)
                ui.text(surf, "Vaciar", r.centerx, r.y + 7, T.TEXT if on else T.MUTED, None, center=True)
                right = r.x - 8
            else:
                surf.blit(symbol(name, T.TEXT if on else T.DIVIDER), (r.x + 6, r.y + 5))
        sx = SIDE_W + 112
        self.search.visible = right - sx >= 60
        self.search.rect = pygame.Rect(sx, 9, max(60, right - sx), 28)
        self.form.draw(surf)

        # where we are
        f = ui.font(12)
        p = self.path
        parts = [("Sistema", "/")]
        acc = ""
        for seg in [s for s in p.split("/") if s]:
            acc += "/" + seg
            parts.append((places.label(acc), acc))
        if p.startswith("/disk"):
            parts = parts[1:]
        widths = [min(150, ui.width(n, f) + 16) for n, _ in parts]
        while len(parts) > 2 and sum(widths) + 14 * len(parts) > w - SIDE_W - 20:
            parts.pop(1)
            widths.pop(1)
        x, y = SIDE_W + 10, TOOL_H + 2
        self.crumbs = []
        for i, (name, target) in enumerate(parts):
            r = pygame.Rect(x, y, widths[i], 22)
            last = i == len(parts) - 1
            if self.drop == target and self.dragging:
                ui.box(surf, r, T.ACCENT, None, 6)
            elif self.hover == ("crumb", target):
                ui.box(surf, r, T.BUTTON_HI, None, 6)
            elif last:
                ui.box(surf, r, T.BUTTON, None, 6)
            ui.text(surf, name, r.centerx, r.y + 4, T.TEXT if last else T.MUTED, f, r.w - 8, center=True)
            self.crumbs.append((r, target))
            x = r.right + 14
            if not last:
                surf.blit(symbol("chevron", T.MUTED, 14), (r.right, y + 4))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, TOOL_H + PATH_H - 1), (w, TOOL_H + PATH_H - 1))

        if len(self.tabs) > 1:
            y = TOOL_H + PATH_H
            pygame.draw.rect(surf, T.TITLE_BG, (SIDE_W, y, w - SIDE_W, TAB_H))
            for t, r, close in self.tab_rects():
                on = t is self.tab
                ui.box(surf, r, T.WIN_BG if on else T.BUTTON, T.DIVIDER, 7)
                ui.text(surf, places.label(t.path), r.x + 10, r.y + 5, T.TEXT if on else T.MUTED, f, r.w - 36)
                surf.blit(symbol("close", T.MUTED, 14), close.topleft)

    def tab_rects(self):
        tw = min(170, (self.win.w - SIDE_W - 12) // max(1, len(self.tabs)))
        y = TOOL_H + PATH_H
        for i, t in enumerate(self.tabs):
            r = pygame.Rect(SIDE_W + 6 + i * tw, y + 2, tw - 4, TAB_H - 3)
            yield t, r, pygame.Rect(r.right - 20, r.y + 5, 14, 14)

    def columns(self):
        """[(key, label, x, width)] of the list view."""
        a = self.area()
        right = a.right - 14
        cols = [("size", "Tamaño", 80)]
        if a.w >= 440:
            cols.append(("type", "Tipo", 112))
        if a.w >= 540 and any(e.mtime for e in self.entries):      # FAT here keeps no dates
            cols.append(("date", "Modificado", 122))
        x = right - sum(c[2] for c in cols)
        out = [("name", "Nombre", a.x + 6, x - a.x - 10)]
        for key, label, cw in cols:
            out.append((key, label, x, cw))
            x += cw
        return out

    def icon_of(self, e, size):
        if size == THUMB and e.kind == "image":
            img = _thumbs.get((e.path, e.size, e.mtime))
            if img is not None:
                return img
        return fileui.file_icon(e.kind, size, places.basename(e.path))

    def draw_items(self, surf):
        a, t = self.area(), self.tab
        f = ui.FONT()
        small = ui.font(12)
        if self.view == "list":
            y = a.y - HEAD_H
            for key, label, x, cw in self.columns():
                ui.text(surf, label, x + 8, y + 5, T.MUTED, ui.font(12, True), cw - 26)
                if key == self.sort:
                    surf.blit(symbol("sortdown" if self.reverse else "sortup", T.MUTED, 14),
                              (x + 10 + ui.width(label, ui.font(12, True)), y + 5))
            pygame.draw.line(surf, T.DIVIDER, (a.x, a.y - 1), (a.right, a.y - 1))
        cut_paths, cut = clipboard.get_files()
        for i in self.visible():
            e, r = self.entries[i], self.cell(i)
            sel = e.path in t.sel
            target = self.dragging and self.drop == e.path
            if sel or target:
                ui.box(surf, r, T.ACCENT, None, 7)
            elif self.hover == ("item", e.path):
                ui.box(surf, r, T.BUTTON, None, 7)
            elif self.view == "list" and i % 2:
                pygame.draw.rect(surf, T.TITLE_BG, r, 0, 7)
            fg = T.ACCENT_TEXT if sel or target else T.TEXT
            dim = fg if sel or target else T.MUTED
            if cut and e.path in cut_paths:
                fg = dim
            if self.view == "grid":
                img = self.icon_of(e, THUMB)
                surf.blit(img, (r.centerx - img.get_width() // 2, r.y + 4 + (THUMB - img.get_height()) // 2))
                name = e.name
                if ui.width(name, small) <= r.w - 6:
                    ui.text(surf, name, r.centerx, r.y + 64, fg, small, center=True)
                else:
                    cut_at = len(name)
                    while cut_at > 1 and ui.width(name[:cut_at], small) > r.w - 6:
                        cut_at -= 1
                    ui.text(surf, name[:cut_at], r.centerx, r.y + 64, fg, small, center=True)
                    ui.text(surf, ui.fit(name[cut_at:], r.w - 6, small), r.centerx, r.y + 79, fg, small, center=True)
            else:
                for key, _label, x, cw in self.columns():
                    if key == "name":
                        surf.blit(self.icon_of(e, 20), (x + 6, r.y + 4))
                        ui.text(surf, e.name, x + 34, r.y + 7, fg, f, cw - 36)
                        continue
                    if key == "size":
                        s = "-" if e.isdir else fileops.size_text(e.size)
                    elif key == "type":
                        s = KINDS.get(e.kind, "Archivo")
                    else:
                        s = fileui.date_text(e.mtime)
                    ui.text(surf, s, x + 8, r.y + 7, dim, small, cw - 10)
        if not self.entries:
            if self.searching:
                msg = "Buscando en las subcarpetas..."
            elif self.search.text.strip():
                msg = "Sin coincidencias. Pulsa Enter para buscar en las subcarpetas."
                if t.results is not None:
                    msg = "No se encontró nada."
            elif self.path == places.trash():
                msg = "La papelera está vacía."
            else:
                msg = "Esta carpeta está vacía."
            ui.text(surf, msg, a.centerx, a.y + 40, T.MUTED, f, a.w - 20, center=True)
        if self.band:
            x0, y0, x1, y1 = self.band
            pygame.draw.rect(surf, T.ACCENT, (min(x0, x1), min(y0, y1), abs(x1 - x0) + 1, abs(y1 - y0) + 1), 2)
        total, shown = self.max_top() + self.lines(), self.lines()
        if total > shown:
            h = max(24, a.h * shown // total)
            y = a.y + (a.h - h) * t.top // max(1, total - shown)
            pygame.draw.rect(surf, T.MUTED, (a.right - 8, y, 5, h), 0, 2)

    def draw_status(self, surf):
        w, y = self.win.w, self.win.h - STATUS_H
        pygame.draw.rect(surf, T.TITLE_BG, (SIDE_W, y, w - SIDE_W, STATUS_H))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, y), (w, y))
        f = ui.font(12)
        sel = self.selected()
        n = len(self.entries)
        if sel:
            left = "«%s»" % sel[0].name if len(sel) == 1 else "%d seleccionados" % len(sel)
            if not any(e.isdir for e in sel):
                left += ", " + fileops.size_text(sum(e.size for e in sel))
        elif self.tab.results is not None:
            left = "Buscando..." if self.searching else "%d %s" % (n, "resultado" if n == 1 else "resultados")
            if n >= RESULTS_MAX:
                left = "Primeros %d resultados" % n
        else:
            left = "1 elemento" if n == 1 else "%d elementos" % n
        right = "" if self.space is None else "%s libres" % fileops.size_text(self.space)
        rw = ui.width(right, f)
        ui.text(surf, left, SIDE_W + 12, y + 7, T.MUTED, f, w - SIDE_W - rw - 40)
        ui.text(surf, right, w - 14 - rw, y + 7, T.MUTED, f)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        self.draw_items(surf)
        self.draw_bars(surf)
        self.draw_status(surf)
        self.draw_side(surf)
        if self.dragging:
            n = len(self.dragging)
            s = places.basename(self.dragging[0]) if n == 1 else "%d elementos" % n
            if mods()[0]:
                s = "+ " + s
            x, y = self.drag_pos
            ui.box(surf, (x + 12, y + 8, min(200, ui.width(s) + 20), 24), T.BUTTON, T.ACCENT, 8)
            ui.text(surf, s, x + 22, y + 13, T.TEXT, None, 180)

    # ---- thumbnails: one per frame, only the ones in sight ----
    def tick(self, now):
        if self.view != "grid" or self.dragging or self.band:
            return False
        for i in self.visible():
            e = self.entries[i]
            key = (e.path, e.size, e.mtime)
            if e.kind != "image" or key in _thumbs or e.size > THUMB_MAX:
                continue
            _thumbs[key] = None
            if len(_thumbs) > 120:
                _thumbs.clear()
            try:
                img = pygame.image.load(e.path)
                w, h = img.get_size()
                k = min(1.0, (CELL_W - 16) / w, THUMB / h)
                _thumbs[key] = pygame.transform.smoothscale(img, (max(1, int(w * k)), max(1, int(h * k))))
            except Exception:
                pass                     # not a picture after all: it keeps its icon
            return True
        return False

    # ---- the mouse ----
    def drop_target(self, pos):
        """The folder under a drag."""
        if pos is None:
            return None
        row = self.side_at(pos)
        if row:
            return row[3]
        for r, target in self.crumbs:
            if r.collidepoint(pos):
                return target
        if len(self.tabs) > 1:
            for t, r, _c in self.tab_rects():
                if r.collidepoint(pos):
                    return t.path
        e = self.entry_at(pos)
        if e:
            return e.path if e.isdir and e.path not in self.dragging else None
        if self.area().collidepoint(pos) and self.tab.results is None:
            return self.path
        return None

    def finish_drag(self, pos):
        files, self.dragging, self.drop = self.dragging, None, None
        w = _wm()
        mx, my = w.mouse
        under = w.window_at((mx, my))
        if under is None:
            target = places.desktop()
        elif under is self.win:
            self.dragging = files
            target = self.drop_target(pos)
            self.dragging = None
        elif isinstance(under.app, Files):
            target = under.app.path
        else:
            return
        if not target:
            return
        copy = mods()[0]
        if target == places.trash():
            fileops.start(fileops.Job("trash", files))
            return
        files = [p for p in files if p != target and (copy or places.parent(p) != target)]
        if files:
            fileops.start(fileops.Job("copy" if copy else "move", files, target))

    def click_item(self, e):
        t = self.tab
        ctrl, shift = mods()
        a, b = self.index(t.anchor), self.index(e.path)
        if shift and a is not None:
            span = set(x.path for x in self.entries[min(a, b):max(a, b) + 1])
            t.sel = t.sel | span if ctrl else span
        elif ctrl:
            t.sel ^= {e.path}
            t.anchor = e.path
        else:
            if e.path not in t.sel:
                t.sel = {e.path}
            t.anchor = e.path
        t.cursor = e.path

    def mouse_down(self, ev, pos):
        t = self.tab
        px, py = pos
        if ev.button in (4, 5):
            step = 2 if self.view == "list" else 1
            t.top = max(0, min(self.max_top(), t.top + (-step if ev.button == 4 else step)))
            return True
        row = self.side_at(pos)
        if px < SIDE_W:
            self.search.focus = False
            if row:
                if ev.button == 3:
                    self.menu(self.side_menu(row[3], row[0]))
                elif ev.button == 2:
                    self.new_tab(row[3])
                else:
                    _sfx("click")
                    self.go(row[3])
            return True
        if py < TOOL_H:
            for name, r, on in self.tool_buttons():
                if r.collidepoint(pos) and on and ev.button == 1:
                    _sfx("click")
                    if name == "left":
                        self.go_back()
                    elif name == "right":
                        self.go_back(True)
                    elif name == "up":
                        self.up()
                    elif name == "menu":
                        self.menu(self.app_menu())
                    elif name in ("grid", "list"):
                        self.set_view(name)
                    elif name == "empty":
                        self.empty_trash()
                    else:
                        self.menu([("Nueva carpeta", self.new_folder),
                                   ("Nuevo documento de texto", self.new_document),
                                   ("Nueva pestaña", self.new_tab)])
                    return True
            self.form.event(ev, pos)
            return True
        self.search.focus = False
        if py < TOOL_H + PATH_H:
            for r, target in self.crumbs:
                if r.collidepoint(pos):
                    if ev.button == 2:
                        self.new_tab(target)
                    else:
                        self.go(target)
                    return True
            now = time.ticks_ms()
            if self.last_click[1] == "path" and time.ticks_diff(now, self.last_click[0]) < 450:
                self.ask_location()
            self.last_click = (now, "path")
            return True
        if py < TOOL_H + PATH_H + self.tabs_h():
            for tab, r, close in self.tab_rects():
                if r.collidepoint(pos):
                    if ev.button == 2 or close.collidepoint(pos):
                        self.close_tab(tab)
                    else:
                        self.switch(tab)
                    break
            return True
        a = self.area()
        if self.view == "list" and a.y - HEAD_H <= py < a.y:
            for key, _label, x, cw in self.columns():
                if x <= px < x + cw and ev.button == 1:
                    self.sort_by(key)
            return True
        if not a.collidepoint(pos):
            return True
        e = self.entry_at(pos)
        if ev.button == 3:
            if e:
                if e.path not in t.sel:
                    t.sel, t.cursor, t.anchor = {e.path}, e.path, e.path
                self.menu(self.item_menu())
            else:
                t.sel = set()
                self.menu(self.folder_menu())
            return True
        if ev.button == 2:
            if e and e.isdir:
                self.new_tab(e.path)
            return True
        now = time.ticks_ms()
        ctrl, shift = mods()
        if e:
            if (self.last_click[1] == e.path and time.ticks_diff(now, self.last_click[0]) < 450
                    and not (ctrl or shift)):
                self.last_click = (0, None)
                self.open_entry(e)
                return True
            self.last_click = (now, e.path)
            self.click_item(e)
            self.press = (pos, e)
        else:
            self.last_click = (0, None)
            if not (ctrl or shift):
                t.sel = set()
            self.press = (pos, None)
            self.band_base = set(t.sel)
        return True

    def mouse_move(self, pos):
        if pos is None:
            return False
        if self.press:
            (x0, y0), e = self.press
            if not (self.dragging or self.band) and abs(pos[0] - x0) + abs(pos[1] - y0) > 6:
                if e is None:
                    self.band = (x0, y0, pos[0], pos[1])
                elif e.path in self.tab.sel:
                    self.dragging = self.paths()
                    self.last_click = (0, None)
        if self.dragging:
            self.drag_pos = pos
            self.drop = self.drop_target(pos)
            return True
        if self.band:
            x0, y0 = self.band[0], self.band[1]
            self.band = (x0, y0, pos[0], pos[1])
            box = pygame.Rect(min(x0, pos[0]), min(y0, pos[1]), abs(pos[0] - x0) + 1, abs(pos[1] - y0) + 1)
            inside = set(self.entries[i].path for i in self.visible() if self.cell(i).colliderect(box))
            self.tab.sel = self.band_base | inside
            return True
        hover = None
        row = self.side_at(pos)
        if row:
            hover = ("side", row[3])
        else:
            for name, r, _on in self.tool_buttons():
                if r.collidepoint(pos):
                    hover = ("tool", name)
            for r, target in self.crumbs:
                if r.collidepoint(pos):
                    hover = ("crumb", target)
            e = self.entry_at(pos)
            if e:
                hover = ("item", e.path)
        if hover != self.hover:
            self.hover = hover
            return True
        return False

    def mouse_up(self, pos):
        press, self.press = self.press, None
        if self.dragging:
            self.finish_drag(pos)
            return True
        if self.band:
            self.band = None
            return True
        if press and press[1] and not any(mods()):
            self.tab.sel = {press[1].path}          # a plain click on one of many keeps only it
            return True
        return False

    # ---- the keyboard ----
    def move_cursor(self, delta, absolute=None):
        if not self.entries:
            return
        t = self.tab
        i = self.index(t.cursor)
        j = absolute if absolute is not None else 0 if i is None else i + delta
        e = self.entries[max(0, min(len(self.entries) - 1, j))]
        if mods()[1] and self.index(t.anchor) is not None:
            a, b = self.index(t.anchor), self.index(e.path)
            t.sel = set(x.path for x in self.entries[min(a, b):max(a, b) + 1])
        else:
            t.sel = {e.path}
            t.anchor = e.path
        t.cursor = e.path
        self.reveal()

    def key(self, ev):
        k = ev.key
        ctrl, shift = ui.ctrl(ev), ui.shift(ev)
        alt = getattr(ev, "mod", 0) & pygame.KMOD_ALT
        if self.search.focus:
            if k == pygame.K_ESCAPE:
                self._end_search()
                self.search.focus = False
                self.apply()
                return True
            old = self.search.text
            self.form.event(ev, None)
            if self.search.text != old and k not in (pygame.K_RETURN,):
                self.searching = 0
                self.tab.results = None
                self.tab.query = self.search.text
                self.tab.top = 0
                self.apply()
            return True
        if alt:
            if k == pygame.K_LEFT:
                self.go_back()
            elif k == pygame.K_RIGHT:
                self.go_back(True)
            elif k == pygame.K_UP:
                self.up()
            elif k == pygame.K_HOME:
                self.go(places.home())
            elif k == pygame.K_RETURN:
                self.properties()
            else:
                return False
            return True
        if ctrl:
            trash = self.path == places.trash()
            actions = {pygame.K_c: self.copy, pygame.K_x: lambda: self.copy(True),
                       pygame.K_v: lambda: trash or self.paste(), pygame.K_z: self.undo,
                       pygame.K_a: self.select_all, pygame.K_h: self.toggle_hidden,
                       pygame.K_t: self.new_tab, pygame.K_w: self.close_tab,
                       pygame.K_l: self.ask_location, pygame.K_n: lambda: trash or self.new_folder(),
                       pygame.K_u: lambda: trash or self.duplicate(), pygame.K_r: self.load,
                       pygame.K_d: lambda: self.bookmark(self.path),
                       pygame.K_i: self.properties,
                       pygame.K_1: lambda: self.set_view("grid"), pygame.K_2: lambda: self.set_view("list")}
            if k == pygame.K_f:
                self.search.focus = True
                return True
            if k == pygame.K_TAB:
                i = self.tabs.index(self.tab) + (-1 if shift else 1)
                self.switch(self.tabs[i % len(self.tabs)])
                return True
            if k in actions:
                actions[k]()
                return True
            return False
        c, page = self.cols(), self.cols() * self.lines()
        if k == pygame.K_UP:
            self.move_cursor(-c)
        elif k == pygame.K_DOWN:
            self.move_cursor(c)
        elif k == pygame.K_LEFT and self.view == "grid":
            self.move_cursor(-1)
        elif k == pygame.K_RIGHT and self.view == "grid":
            self.move_cursor(1)
        elif k == pygame.K_PAGEUP:
            self.move_cursor(-page)
        elif k == pygame.K_PAGEDOWN:
            self.move_cursor(page)
        elif k == pygame.K_HOME:
            self.move_cursor(0, 0)
        elif k == pygame.K_END:
            self.move_cursor(0, len(self.entries) - 1)
        elif k == pygame.K_RETURN:
            self.open_selected()
        elif k == pygame.K_DELETE:
            self.trash(shift)
        elif k == pygame.K_F2:
            self.rename()
        elif k == pygame.K_F5:
            self.load()
        elif k == pygame.K_BACKSPACE:
            self.up()
        elif k == pygame.K_ESCAPE:
            self.press = self.band = self.dragging = None
            if self.tab.results is not None or self.search.text:
                self._end_search()
                self.apply()
            else:
                self.tab.sel = set()
        elif ui.is_text_key(ev) and ev.unicode != " ":
            now = time.ticks_ms()
            s = (self.typed[0] if time.ticks_diff(now, self.typed[1]) < 900 else "") + ev.unicode.lower()
            self.typed = (s, now)
            for i, e in enumerate(self.entries):
                if e.name.lower().startswith(s):
                    self.move_cursor(0, i)
                    break
        else:
            return False
        return True

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            return self.mouse_move(pos)
        if ev.type == pygame.MOUSEBUTTONDOWN and pos is not None:
            return self.mouse_down(ev, pos)
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            return self.mouse_up(pos)
        if ev.type == pygame.KEYDOWN:
            return self.key(ev)
        return False
