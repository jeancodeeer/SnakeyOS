# Files: browse folders, open files with the right app, create folders and
# documents, rename, copy, duplicate, move (also across disks) and paste,
# send to the trash and restore from it, sort by name, size, type or date,
# search in subfolders, show hidden files and properties. Right-click for a menu.
import os
import time
import pygame
from desktop import theme as T, ui, icons, places, glass
from desktop.wm import App
from desktop.deskicons import KIND_ICON

SIDE_W = 172
ROW_H = 30
TOOLBAR_H = 46
CRUMB_H = 28
LIST_Y = TOOLBAR_H + CRUMB_H
STATUS_H = 28

SIDE = [("Escritorio", "Escritorio"), ("Documentos", "Documentos"), ("Descargas", "Descargas"),
        ("Imagenes", "Imagenes"), ("Musica", "Musica"), ("Papelera", ".Papelera")]
ROOTS = [("Disco", "/disk"), ("USB", "/usb"), ("Sistema", "/")]

_KIND_LABELS = {
    "folder": "Carpeta",
    "image": "Imagen",
    "sound": "Audio",
    "video": "Video",
    "web": "Web",
    "app": "Aplicacion",
    "python": "Python",
    "sheet": "Hoja",
    "document": "Documento",
    "slides": "Presentacion",
    "pdf": "PDF",
    "exe": "Programa",
    "text": "Texto",
}


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _fmt_size(n):
    if n < 1024:
        return "%d B" % n
    if n < 1 << 20:
        return "%.1f KB" % (n / 1024)
    return "%.1f MB" % (n / 1048576)


_size = _fmt_size


class Files(App):
    title = "Archivos"
    size = (760, 480)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        places.ensure()
        start = path or places.desktop()
        if not places.is_dir(start):
            start = places.home()
        self.path = start
        self._all = []                 # (name, is_dir, size, icon_name, size_str, kind_label)
        self.entries = []              # (name, is_dir, size) filtered view
        self._meta = {}                # name -> (icon_name, size_str, kind_label)
        self._crumbs = []              # [(label, target_path, pygame.Rect), ...]
        self.selected = None
        self.top = 0
        self.hover_row = -1
        self.side_hover = None
        self.crumb_hover = -1
        self.history = []
        self.clipboard = None          # (path, cut?)
        self.last_click = (0, None)
        self.last_crumb_click = 0
        self.sort_by = "name"          # name | size | kind | date
        self.show_hidden = False
        self.deep = None               # the query of a search in subfolders, or None

        self.form = ui.Form()
        self.btn_back = self.form.add(ui.Button((0, 9, 30, 28), "←", self.back))
        self.btn_up = self.form.add(ui.Button((0, 9, 30, 28), "↑", self.up))
        self.btn_refresh = self.form.add(ui.Button((0, 9, 30, 28), "↻", self.refresh))
        self.search = self.form.add(ui.Field((0, 9, 180, 28), "", self._on_search_enter, placeholder="Buscar..."))
        self.btn_trash = self.form.add(ui.Button((0, 9, 72, 28), "Papelera", self.trash_selected))
        self.btn_new = self.form.add(ui.Button((0, 9, 98, 28), "+ Carpeta", self.new_folder, primary=True))
        self._last_query = ""
        self.layout()
        self.load()

    # ---- layout & navigation ----
    def layout(self):
        w = self.win.w
        x = SIDE_W + 10
        self.btn_back.rect.topleft = (x, 9)
        self.btn_up.rect.topleft = (x + 34, 9)
        self.btn_refresh.rect.topleft = (x + 68, 9)

        right = w - 10
        self.btn_new.rect.topleft = (right - self.btn_new.rect.w, 9)
        self.btn_trash.rect.topleft = (self.btn_new.rect.x - 6 - self.btn_trash.rect.w, 9)

        sx = self.btn_refresh.rect.right + 8
        sw = self.btn_trash.rect.x - 8 - sx
        self.search.visible = sw >= 48
        self.search.rect = pygame.Rect(sx, 9, max(48, sw), 28)
        self._build_crumbs()

    def resized(self, w, h):
        self.layout()
        max_top = max(0, len(self.entries) - self.rows())
        if self.top > max_top:
            self.top = max_top

    def _build_crumbs(self):
        f = ui.font(12)
        p = self.path or "/"
        parts = [seg for seg in p.split("/") if seg]
        segs = [("/", "/")]
        acc = ""
        for seg in parts:
            acc += "/" + seg
            label = "Disco" if acc == "/disk" else ("USB" if acc == "/usb" else seg)
            segs.append((label, acc))

        max_w = max(80, self.win.w - SIDE_W - 24)
        widths = [min(160, ui.width(lbl, f) + 18) for lbl, _ in segs]
        sep_w = 12
        total = sum(widths) + sep_w * max(0, len(segs) - 1)
        if total > max_w and len(segs) > 2:
            # Collapse leading intermediate segments while keeping root and current folder
            kept = [segs[0], ("…", None)] + segs[2:]
            kw = [widths[0], 26] + widths[2:]
            while len(kept) > 3 and sum(kw) + sep_w * (len(kept) - 1) > max_w:
                kept.pop(2)
                kw.pop(2)
            segs, widths = kept, kw

        crumbs = []
        cx = SIDE_W + 10
        cy = TOOLBAR_H + 4
        for idx, (lbl, target) in enumerate(segs):
            cw = widths[idx]
            crumbs.append((lbl, target, pygame.Rect(cx, cy, cw, 20)))
            cx += cw + sep_w
        self._crumbs = crumbs
        self.crumb_hover = -1

    def load(self, keep_selection=False):
        prev_name = None
        if keep_selection and self.selected is not None and 0 <= self.selected < len(self.entries):
            prev_name = self.entries[self.selected][0]
        if not places.is_dir(self.path):
            self.path = places.home()
        try:
            names = sorted(os.listdir(self.path), key=lambda s: s.lower())
        except OSError:
            names = []

        dirs, files = [], []
        meta = {}
        in_trash = self.path == places.trash()
        self.deep = None
        if self.search.text.strip() and getattr(self, "_deep_pending", False):
            names = self._walk(self.search.text.strip().lower())
            self.deep = self.search.text.strip()
        self._deep_pending = False
        stamps = {}
        for n in names:
            base = n.rsplit("/", 1)[-1]
            if base.startswith(".") and not in_trash and not self.show_hidden:
                continue
            full = places.join(self.path, n)
            is_dir = places.is_dir(full)
            try:
                st = os.stat(full)
                stamps[n] = st[8]
            except OSError:
                st = None
                stamps[n] = 0
            if is_dir:
                size = 0
                kind = "folder"
                size_str = "carpeta"
            else:
                size = st[6] if st else 0
                kind = places.kind(full)
                size_str = _fmt_size(size)
            icon_name = KIND_ICON.get(kind, "notes")
            kind_label = _KIND_LABELS.get(kind, "Archivo")
            meta[n] = (icon_name, size_str, kind_label)
            row = (n, is_dir, size)
            if is_dir:
                dirs.append(row)
            else:
                files.append(row)

        key = None
        if self.sort_by == "size":
            key = lambda row: -row[2]
        elif self.sort_by == "kind":
            key = lambda row: (meta[row[0]][2], row[0].lower())
        elif self.sort_by == "date":
            key = lambda row: -stamps.get(row[0], 0)
        if key:
            dirs.sort(key=key)
            files.sort(key=key)
        self._stamps = stamps
        self._all = dirs + files
        self._meta = meta
        self._apply_filter(prev_name)
        self._build_crumbs()
        self.win.set_title("Archivos - " + self.path)

    def _apply_filter(self, keep_name=None):
        q = self.search.text.strip().lower()
        self._last_query = self.search.text
        if self.deep is not None and q != self.deep.lower():
            self.deep = None                       # the query changed: back to this folder
            self._last_query = self.search.text
            self.load()
            return
        if self.deep is not None:
            self.entries = list(self._all)
        elif q:
            self.entries = [row for row in self._all if q in row[0].lower()]
        else:
            self.entries = list(self._all)
        self.selected = None
        if keep_name:
            for idx, row in enumerate(self.entries):
                if row[0] == keep_name:
                    self.selected = idx
                    break
        self.top = 0
        self.hover_row = -1

    def refresh(self):
        self.load(keep_selection=True)

    def go(self, path, record_history=True):
        path = path.rstrip("/") or "/"
        if places.is_dir(path):
            if record_history and path != self.path:
                self.history.append(self.path)
                if len(self.history) > 50:
                    self.history.pop(0)
            self.path = path
            if self.search.text:
                self.search.set("")
            self.load()
        else:
            _sfx("open")
            places.open_path(path)

    def back(self):
        while self.history:
            prev = self.history.pop()
            if places.is_dir(prev) and prev != self.path:
                self.go(prev, record_history=False)
                return

    def up(self):
        parent = self.path.rsplit("/", 1)[0] or "/"
        if parent != self.path:
            self.go(parent)

    def full(self, i):
        return places.join(self.path, self.entries[i][0])

    # ---- actions ----
    def wm(self):
        from desktop import wm
        return wm.wm

    def new_folder(self):
        self.wm().ask("Nueva carpeta", "Nombre de la carpeta:", "Carpeta nueva",
                      lambda name: (places.new_folder(self.path, (name or "").strip() or "Carpeta nueva"), self.load()))

    def new_document(self):
        def done(name):
            name = (name or "").strip() or "Documento nuevo.txt"
            places.new_file(self.path, name if "." in name else name + ".txt")
            self.load()
        self.wm().ask("Nuevo documento", "Nombre del documento:", "Documento nuevo.txt", done)

    def rename(self, i):
        if i is None or not (0 <= i < len(self.entries)):
            return
        name = self.entries[i][0]
        self.wm().ask("Renombrar", "Nuevo nombre para “%s”:" % name, name,
                      lambda new: new and new.strip() and (places.rename(self.path, name, new), self.load(True)))

    def trash(self, i):
        if i is None or not (0 <= i < len(self.entries)):
            return
        name = self.entries[i][0]
        target = self.full(i)
        if self.path == places.trash():
            def _do_delete(ok):
                if ok:
                    try:
                        places.remove(target)
                        _sfx("trash")
                    except OSError as e:
                        self.wm().toast("Error: %s" % e)
                    self.load()
            self.wm().confirm("Borrar para siempre", "“%s” se borrara y no se podra recuperar." % name, _do_delete)
        else:
            try:
                places.to_trash(target)
                _sfx("trash")
            except OSError as e:
                self.wm().toast("Error: %s" % e)
            self.load()

    def trash_selected(self):
        if self.selected is not None and 0 <= self.selected < len(self.entries):
            self.trash(self.selected)
        else:
            self.go(places.trash())

    def copy(self, i, cut=False):
        if i is None or not (0 <= i < len(self.entries)):
            return
        self.clipboard = (self.full(i), cut)
        _sfx("click")
        self.wm().toast(("cortado: " if cut else "copiado: ") + self.entries[i][0])

    def paste(self):
        if not self.clipboard:
            return
        src, cut = self.clipboard
        try:
            if cut:
                places.move(src, self.path)
                self.clipboard = None
            else:
                places.copy(src, self.path)
            _sfx("click")
        except OSError as e:
            self.wm().toast("No se pudo pegar: %s" % e)
        self.load()

    def duplicate(self, i):
        if i is None or not (0 <= i < len(self.entries)):
            return
        try:
            name = places.copy(self.full(i), self.full(i).rsplit("/", 1)[0] or "/")
            _sfx("click")
            self.load()
            for idx, row in enumerate(self.entries):
                if row[0] == name:
                    self.selected = idx
                    self._keep_selected_visible()
        except OSError as e:
            self.wm().toast("No se pudo duplicar: %s" % e)

    def restore(self, i):
        if i is None or not (0 <= i < len(self.entries)):
            return
        try:
            dst = places.restore(self.entries[i][0])
            _sfx("click")
            self.wm().toast("restaurado en " + (dst.rsplit("/", 1)[0] or "/"))
        except OSError as e:
            self.wm().toast("No se pudo restaurar: %s" % e)
        self.load()

    def set_sort(self, how):
        self.sort_by = how
        self.load(keep_selection=True)

    def toggle_hidden(self):
        self.show_hidden = not self.show_hidden
        self.load(keep_selection=True)
        self.wm().toast("archivos ocultos: " + ("visibles" if self.show_hidden else "ocultos"))

    def _walk(self, q, limit=400):
        """Names (relative to this folder) in it and its subfolders that contain q."""
        out, todo, seen = [], [""], 0
        while todo and len(out) < limit and seen < 4000:
            rel = todo.pop(0)
            folder = places.join(self.path, rel) if rel else self.path
            try:
                names = sorted(os.listdir(folder), key=lambda s: s.lower())
            except OSError:
                continue
            for n in names:
                seen += 1
                if n.startswith(".") and not self.show_hidden:
                    continue
                r = rel + "/" + n if rel else n
                if q in n.lower():
                    out.append(r)
                if places.is_dir(places.join(folder, n)) and not (self.path == "/" and r in ("dev", "proc")):
                    todo.append(r)
        return out

    def deep_search(self):
        q = self.search.text.strip()
        if not q:
            self.wm().ask("Buscar en subcarpetas", "Nombre (o parte) a buscar:", "",
                          lambda s: s and s.strip() and (self.search.set(s.strip()), self.deep_search()))
            return
        self._deep_pending = True
        self.load()
        self.wm().toast("%d resultados para “%s”" % (len(self.entries), q))

    def properties(self, i=None):
        target = self.full(i) if i is not None and 0 <= i < len(self.entries) else self.path
        self.wm().open(Properties, target, name="files")

    def to_desktop(self, i):
        if i is None or not (0 <= i < len(self.entries)):
            return
        try:
            places.copy(self.full(i), places.desktop())
            self.wm().icons.reload()
            _sfx("click")
            self.wm().toast("copiado al Escritorio")
        except OSError as e:
            self.wm().toast("Error: %s" % e)

    def _go_prompt(self):
        self.wm().ask("Ir a la carpeta", "Ruta:", self.path,
                      lambda p: p and p.strip() and self.go(p.strip()))

    def _on_search_enter(self, _text):
        self.search.focus = False
        if self.entries:
            idx = self.selected if self.selected is not None else 0
            self.go(self.full(idx))

    def item_menu(self, i):
        in_trash = self.path == places.trash()
        items = [("Abrir", lambda: self.go(self.full(i))), ("Renombrar (F2)", lambda: self.rename(i)),
                 ("Copiar (Ctrl+C)", lambda: self.copy(i)), ("Cortar (Ctrl+X)", lambda: self.copy(i, True)),
                 ("Duplicar (Ctrl+D)", lambda: self.duplicate(i)),
                 ("Enviar al Escritorio", lambda: self.to_desktop(i)), None,
                 ("Propiedades (Alt+Enter)", lambda: self.properties(i)), None,
                 ("Borrar para siempre" if in_trash else "Mover a la papelera", lambda: self.trash(i))]
        if in_trash:
            items.insert(0, ("Restaurar", lambda: self.restore(i)))
        name, is_dir = self.entries[i][0], self.entries[i][1]
        if name.endswith(".py"):
            items.insert(1, ("Editar el codigo", lambda: (_sfx("open"), self.wm().launch("editor", self.full(i)))))
        elif not is_dir and places.kind(self.full(i)) in ("text", "web", "python"):
            items.insert(1, ("Abrir con el Editor", lambda: (_sfx("open"), self.wm().launch("editor", self.full(i)))))
        if self.deep is not None and "/" in name:
            items.insert(1, ("Abrir la carpeta que lo contiene",
                             lambda: self.go(self.full(i).rsplit("/", 1)[0] or "/")))
        return items

    def folder_menu(self):
        items = [("Nueva carpeta", self.new_folder), ("Nuevo documento de texto", self.new_document)]
        if self.clipboard:
            items.append(("Pegar", self.paste))
        mark = lambda how: "• " if self.sort_by == how else "   "
        items += [None, (mark("name") + "Ordenar por nombre", lambda: self.set_sort("name")),
                  (mark("size") + "Ordenar por tamano", lambda: self.set_sort("size")),
                  (mark("kind") + "Ordenar por tipo", lambda: self.set_sort("kind")),
                  (mark("date") + "Ordenar por fecha", lambda: self.set_sort("date")),
                  ("Ocultar archivos ocultos" if self.show_hidden else "Mostrar archivos ocultos (Ctrl+H)",
                   self.toggle_hidden),
                  None, ("Buscar en subcarpetas...", self.deep_search),
                  ("Abrir una terminal aqui", lambda: (_sfx("open"), self.wm().launch("terminal", self.path))),
                  ("Ir a ruta...", self._go_prompt), ("Propiedades", self.properties),
                  ("Actualizar", self.refresh)]
        if self.path == places.trash():
            items.append(("Vaciar la papelera", lambda: self.wm().confirm(
                "Vaciar la papelera", "Se borrara todo lo que hay en la papelera.",
                lambda ok: ok and (places.empty_trash(), _sfx("trash"), self.load()))))
        return items

    # ---- sidebar geometry (shared by draw, hover, and tour.py click targets) ----
    def _side_layout(self):
        out = []
        yy = 18
        out.append(("hdr", "LUGARES", None, yy))
        yy = 48
        for label, rel in SIDE:
            out.append(("item", label, rel, yy))
            yy += 28
        yy += 8
        out.append(("hdr", "DISCOS", None, yy))
        yy += 24
        for label, rel in ROOTS:
            out.append(("item", label, rel, yy))
            yy += 28
        return out

    # ---- drawing ----
    def rows(self):
        return max(1, (self.win.h - LIST_Y - STATUS_H - 6) // ROW_H)

    def _draw_sidebar(self, surf):
        if glass.is_contrast():
            pygame.draw.rect(surf, T.WIN_BG, (0, 0, SIDE_W, self.win.h))
        else:
            tint = (20, 24, 34, 195) if glass.is_dark() else (232, 238, 248, 210)
            surf.blit(glass.panel(SIDE_W, self.win.h, radius=0, alpha=tint[3], tint=tint, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W - 1, 0), (SIDE_W - 1, self.win.h))

        f, fb = ui.FONT(), ui.font(11, bold=True)
        for kind, label, rel, yy in self._side_layout():
            if kind == "hdr":
                ui.text(surf, label, 16, yy, T.MUTED, fb)
                continue
            target = rel if rel.startswith("/") else places.path(rel)
            active = self.path == target
            hovered = self.side_hover == rel
            pill = (10, yy - 3, SIDE_W - 20, 26)
            if active:
                ui.box(surf, pill, T.SELECT, T.ACCENT if glass.is_contrast() else None, 8)
            elif hovered:
                ui.box(surf, pill, T.BUTTON_HI, None, 8)
            icon_name = "trash" if rel == ".Papelera" else "folder"
            surf.blit(icons.icon(icon_name, 18, label), (18, yy))
            ui.text(surf, label, 44, yy + 2, T.TEXT, f, SIDE_W - 56)

    def _draw_toolbar_and_crumbs(self, surf):
        cw = max(1, self.win.w - SIDE_W)
        if glass.is_contrast():
            pygame.draw.rect(surf, T.TITLE_BG, (SIDE_W, 0, cw, TOOLBAR_H + CRUMB_H))
        else:
            surf.blit(glass.panel(cw, TOOLBAR_H, radius=0, alpha=165, border=False), (SIDE_W, 0))
            surf.blit(glass.panel(cw, CRUMB_H, radius=0, alpha=110, border=False), (SIDE_W, TOOLBAR_H))

        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, TOOLBAR_H - 1), (self.win.w, TOOLBAR_H - 1))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, LIST_Y - 1), (self.win.w, LIST_Y - 1))

        self.form.draw(surf)

        # Breadcrumb path bar
        fc = ui.font(12)
        sep_col = T.MUTED
        for idx, (lbl, target, r) in enumerate(self._crumbs):
            is_last = idx == len(self._crumbs) - 1
            if target is not None and idx == self.crumb_hover:
                ui.box(surf, r, T.BUTTON_HI, T.DIVIDER if glass.is_contrast() else None, 6)
            elif is_last:
                ui.box(surf, r, T.SELECT if glass.is_contrast() else T.BUTTON, None, 6)
            fg = T.TEXT if (is_last or idx == self.crumb_hover) else T.MUTED
            ui.text(surf, lbl, r.centerx, r.y + (r.h - fc.get_height()) // 2, fg, fc, r.w - 8, center=True)
            if not is_last:
                ui.text(surf, "›", r.right + 3, r.y + (r.h - fc.get_height()) // 2, sep_col, fc)

    def _draw_list(self, surf):
        f = ui.FONT()
        x0 = SIDE_W + 10
        y0 = LIST_Y + 4
        n = self.rows()
        scroll_pad = 12 if len(self.entries) > n else 0
        row_w = max(40, self.win.w - x0 - 10 - scroll_pad)
        for k in range(n):
            j = self.top + k
            if j >= len(self.entries):
                break
            name, is_dir, _size_val = self.entries[j]
            icon_name, size_str, _kind_lbl = self._meta.get(name, ("notes", "", "Archivo"))
            y = y0 + k * ROW_H
            chosen = j == self.selected
            if chosen:
                ui.box(surf, (x0, y + 1, row_w, ROW_H - 2), T.ACCENT, None, 8)
            elif j == self.hover_row:
                ui.box(surf, (x0, y + 1, row_w, ROW_H - 2), T.BUTTON, None, 8)

            color = T.ACCENT_TEXT if chosen else T.TEXT
            info_color = T.ACCENT_TEXT if chosen else T.MUTED
            surf.blit(icons.icon(icon_name, 22, name), (x0 + 8, y + 4))
            info_w = ui.width(size_str, f)
            ui.text(surf, name, x0 + 38, y + 7, color, f, max(40, row_w - 54 - info_w))
            ui.text(surf, size_str, x0 + row_w - 10 - info_w, y + 7, info_color, f)

        if len(self.entries) > n:
            track_h = max(12, n * ROW_H - 8)
            thumb_h = max(20, track_h * n // len(self.entries))
            max_top = max(1, len(self.entries) - n)
            thumb_y = y0 + 4 + (track_h - thumb_h) * self.top // max_top
            pygame.draw.rect(surf, T.MUTED, (self.win.w - 8, thumb_y, 4, thumb_h), 0, 2)

        if not self.entries:
            msg = ("No hay coincidencias para “%s”" % self.search.text.strip()) if self.search.text.strip() \
                else "Carpeta vacia - clic derecho para crear algo"
            ui.text(surf, msg, x0 + 10, y0 + 14, T.MUTED, f, max(60, self.win.w - x0 - 24))

    def _draw_status(self, surf):
        cw = max(1, self.win.w - SIDE_W)
        sy = self.win.h - STATUS_H
        if glass.is_contrast():
            pygame.draw.rect(surf, T.TITLE_BG, (SIDE_W, sy, cw, STATUS_H))
        else:
            surf.blit(glass.panel(cw, STATUS_H, radius=0, alpha=140, border=False), (SIDE_W, sy))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, sy), (self.win.w, sy))

        fs = ui.font(12)
        total = len(self._all)
        shown = len(self.entries)
        if self.deep is not None:
            left = "%d resultados en subcarpetas para “%s”" % (shown, self.deep)
        elif self.search.text.strip() and shown != total:
            left = "%d de %d elementos" % (shown, total)
        else:
            left = "%d elemento" % shown if shown == 1 else "%d elementos" % shown
        if self.clipboard:
            clip_name = self.clipboard[0].rsplit("/", 1)[-1]
            left += "  •  Portapapeles: " + clip_name

        right = ""
        if self.selected is not None and 0 <= self.selected < len(self.entries):
            sname = self.entries[self.selected][0]
            _ic, s_size, s_kind = self._meta.get(sname, ("notes", "", "Archivo"))
            right = s_kind if s_size == "carpeta" else "%s  •  %s" % (s_kind, s_size)

        rw = ui.width(right, fs) + 18 if right else 0
        ty = sy + (STATUS_H - fs.get_height()) // 2
        ui.text(surf, left, SIDE_W + 14, ty, T.MUTED, fs, max(40, cw - 28 - rw))
        if right:
            ui.text(surf, right, self.win.w - 14 - ui.width(right, fs), ty, T.MUTED, fs)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        self._draw_sidebar(surf)
        self._draw_toolbar_and_crumbs(surf)
        self._draw_list(surf)
        self._draw_status(surf)

    # ---- events ----
    def _side_hit(self, y):
        for kind, _label, rel, yy in self._side_layout():
            if kind == "item" and yy - 3 <= y < yy + 25:
                return rel
        return None

    def side_click(self, y):
        rel = self._side_hit(y)
        if rel is not None:
            _sfx("click")
            self.go(rel if rel.startswith("/") else places.path(rel))
            return True
        return False

    def _keep_selected_visible(self):
        if self.selected is None:
            return
        n = self.rows()
        self.top = min(self.top, self.selected)
        self.top = max(self.top, self.selected - n + 1)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            changed = self.form.event(ev, pos)
            new_side = None
            new_crumb = -1
            new_row = -1
            if pos is not None:
                px, py = pos
                if px < SIDE_W:
                    new_side = self._side_hit(py)
                elif TOOLBAR_H <= py < LIST_Y:
                    for idx, (_lbl, target, r) in enumerate(self._crumbs):
                        if target is not None and r.collidepoint(pos):
                            new_crumb = idx
                            break
                elif LIST_Y + 4 <= py < self.win.h - STATUS_H:
                    j = self.top + (py - (LIST_Y + 4)) // ROW_H
                    if 0 <= j < len(self.entries):
                        new_row = j
            if new_side != self.side_hover or new_crumb != self.crumb_hover or new_row != self.hover_row:
                self.side_hover = new_side
                self.crumb_hover = new_crumb
                self.hover_row = new_row
                changed = True
            return changed

        if ev.type == pygame.MOUSEBUTTONDOWN and pos is not None:
            px, py = pos
            if px < SIDE_W:
                self.search.focus = False
                return ev.button == 1 and self.side_click(py)
            if py < TOOLBAR_H:
                used = self.form.event(ev, pos)
                if self.search.text != self._last_query:
                    self._apply_filter()
                return used
            self.search.focus = False
            if py < LIST_Y:
                if ev.button == 1:
                    for _lbl, target, r in self._crumbs:
                        if target is not None and r.collidepoint(pos):
                            _sfx("click")
                            self.go(target)
                            return True
                    now = time.ticks_ms()
                    if time.ticks_diff(now, self.last_crumb_click) < 450:
                        self.last_crumb_click = 0
                        self._go_prompt()
                    else:
                        self.last_crumb_click = now
                    return True
                return False
            if py >= self.win.h - STATUS_H:
                return False

            if ev.button in (4, 5):
                step = -3 if ev.button == 4 else 3
                self.top = max(0, min(max(0, len(self.entries) - self.rows()), self.top + step))
                return True

            j = self.top + (py - (LIST_Y + 4)) // ROW_H
            hit = j if 0 <= j < len(self.entries) and py >= LIST_Y + 4 else None
            if ev.button == 3:
                self.selected = hit
                self.wm().context_menu(pygame.mouse.get_pos(), self.item_menu(hit) if hit is not None else self.folder_menu())
                return True
            if ev.button == 1:
                now = time.ticks_ms()
                if hit is not None and self.last_click[1] == hit and time.ticks_diff(now, self.last_click[0]) < 450:
                    self.last_click = (0, None)
                    self.go(self.full(hit))
                else:
                    self.last_click = (now, hit)
                    self.selected = hit
                    if hit is not None:
                        _sfx("click")
                return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if self.search.focus:
                if k in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", -1)) and self.search.text.strip() \
                        and not self.entries and self.deep is None:
                    self.deep_search()                 # nothing here: look in the subfolders
                    return True
                if k == pygame.K_ESCAPE:
                    if self.search.text:
                        self.search.set("")
                        self._apply_filter()
                    self.search.focus = False
                    return True
                used = self.form.event(ev, pos)
                if self.search.text != self._last_query:
                    self._apply_filter()
                return used

            if ui.ctrl(ev) and k == pygame.K_f and not ui.shift(ev):
                self.search.focus = True
                return True
            if ui.ctrl(ev) and k == pygame.K_l:
                self._go_prompt()
                return True
            if ui.ctrl(ev) and k == pygame.K_n:
                self.new_folder()
                return True
            if ui.ctrl(ev) and k == pygame.K_v:
                self.paste()
                return True
            if ui.ctrl(ev) and k == pygame.K_h:
                self.toggle_hidden()
                return True
            if ui.ctrl(ev) and ui.shift(ev) and k == pygame.K_f:
                self.deep_search()
                return True
            if k == pygame.K_F5:
                self.refresh()
                return True
            if k == pygame.K_BACKSPACE:
                self.up()
                return True
            if getattr(ev, "mod", 0) & pygame.KMOD_ALT:
                if k == pygame.K_LEFT:
                    self.back()
                    return True
                if k == pygame.K_UP:
                    self.up()
                    return True

            if k in (pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP, pygame.K_PAGEDOWN, pygame.K_HOME, pygame.K_END) and self.entries:
                cur = -1 if self.selected is None else self.selected
                if k == pygame.K_UP:
                    cur = 0 if self.selected is None else cur - 1
                elif k == pygame.K_DOWN:
                    cur = cur + 1
                elif k == pygame.K_PAGEUP:
                    cur = (0 if self.selected is None else cur) - self.rows()
                elif k == pygame.K_PAGEDOWN:
                    cur = (0 if self.selected is None else cur) + self.rows()
                elif k == pygame.K_HOME:
                    cur = 0
                elif k == pygame.K_END:
                    cur = len(self.entries) - 1
                self.selected = max(0, min(len(self.entries) - 1, cur))
                self._keep_selected_visible()
                return True

            if self.selected is not None and 0 <= self.selected < len(self.entries):
                if k in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", pygame.K_RETURN)):
                    if getattr(ev, "mod", 0) & pygame.KMOD_ALT:
                        self.properties(self.selected)
                    else:
                        self.go(self.full(self.selected))
                    return True
                if k == pygame.K_DELETE:
                    self.trash(self.selected)
                    return True
                if k == pygame.K_F2:
                    self.rename(self.selected)
                    return True
                if ui.ctrl(ev) and k in (pygame.K_c, pygame.K_x):
                    self.copy(self.selected, k == pygame.K_x)
                    return True
                if ui.ctrl(ev) and k == pygame.K_d:
                    self.duplicate(self.selected)
                    return True

        return self.form.event(ev, pos)


def _tree_size(path, budget):
    """(bytes, files, folders) under path, stopping after budget[0] entries."""
    total = files = folders = 0
    try:
        names = os.listdir(path)
    except OSError:
        return 0, 0, 0
    for n in names:
        if budget[0] <= 0:
            break
        budget[0] -= 1
        full = places.join(path, n)
        if places.is_dir(full):
            folders += 1
            b, f, d = _tree_size(full, budget)
            total += b
            files += f
            folders += d
        else:
            files += 1
            try:
                total += os.stat(full)[6]
            except OSError:
                pass
    return total, files, folders


def _when(secs):
    try:
        t = time.localtime(secs)
        return "%02d/%02d/%04d %02d:%02d" % (t[2], t[1], t[0], t[3], t[4])
    except Exception:
        return "-"


class Properties(App):
    """A small window with what a file or folder is: kind, size, place, dates."""
    title = "Propiedades"
    size = (400, 250)

    def __init__(self, win, path):
        App.__init__(self, win)
        self.path = path
        name = path.rstrip("/").rsplit("/", 1)[-1] or "/"
        win.set_title("Propiedades - " + name)
        rows = [("Nombre", name), ("Ubicacion", path.rsplit("/", 1)[0] or "/")]
        is_dir = places.is_dir(path)
        try:
            st = os.stat(path)
        except OSError:
            st = None
        if is_dir:
            budget = [3000]
            size, files, folders = _tree_size(path, budget)
            rows.append(("Tipo", "Carpeta"))
            more = "" if budget[0] > 0 else " (o mas)"
            rows.append(("Contiene", "%d archivos, %d carpetas%s" % (files, folders, more)))
            rows.append(("Tamano", "%s (%d bytes)" % (_fmt_size(size), size)))
        else:
            size = st[6] if st else 0
            rows.append(("Tipo", _KIND_LABELS.get(places.kind(path), "Archivo") +
                         (" (.%s)" % name.rsplit(".", 1)[-1].lower() if "." in name else "")))
            rows.append(("Tamano", "%s (%d bytes)" % (_fmt_size(size), size)))
        if st and st[8]:
            rows.append(("Modificado", _when(st[8])))
        if self.path.startswith(places.trash() + "/"):
            was = places.origin(name)
            if was:
                rows.append(("Estaba en", was.rsplit("/", 1)[0] or "/"))
        self.rows = rows
        self.form = ui.Form()
        self.form.add(ui.Button((0, 0, 90, 30), "Cerrar", self._close, primary=True))
        self.form.add(ui.Button((0, 0, 110, 30), "Copiar ruta", self._copy_path))
        self.resized(win.w, win.h)

    def _close(self):
        from desktop import wm
        wm.wm.close(self.win)

    def _copy_path(self):
        from desktop import clipboard
        clipboard.set(self.path)
        ui.toast("ruta copiada")

    def resized(self, w, h):
        close, copy = self.form.widgets
        close.rect.topleft = (w - 16 - close.rect.w, h - 46)
        copy.rect.topleft = (close.rect.x - 10 - copy.rect.w, h - 46)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        kind = "folder" if places.is_dir(self.path) else KIND_ICON.get(places.kind(self.path), "notes")
        surf.blit(icons.icon(kind, 40, self.rows[0][1]), (18, 16))
        ui.text(surf, self.rows[0][1], 70, 26, T.TEXT, ui.font(15, bold=True), self.win.w - 86)
        y = 70
        f, fb = ui.FONT(), ui.font(13, bold=True)
        for label, value in self.rows[1:]:
            ui.text(surf, label, 18, y, T.MUTED, fb, 100)
            ui.text(surf, value, 124, y, T.TEXT, f, self.win.w - 140)
            y += 24
        self.form.draw(surf)

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_RETURN):
            self._close()
            return True
        return self.form.event(ev, pos)
