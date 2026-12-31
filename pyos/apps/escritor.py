# pyos-app
# name: Escritor
# icon: escritor
# mode: window
#
# A word processor with pages as they will be printed: character formats
# (bold, italic, underline, strike, size, colour, highlight), paragraph
# styles, lists, tables, pictures, find and replace, undo. It opens and
# saves .docx (Word, LibreOffice), .html and .txt, and exports to PDF. The
# document model and the page layout are in office/richtext.py.
import time
import pygame
from desktop import theme as T, ui, clipboard
from desktop.wm import App as Base
from office import files, fonts, shell, docx, webdoc, pdfout
from office.richtext import (Editor, View, Page, STYLES, STYLE_ORDER, PLAIN, B, I, U, S, SIZE, COLOR, HL, FAM,
                             load_picture)
from office.shell import ToolButton, sfx

MENU_H, ROW_H, STATUS_H, FIND_H = 28, 34, 26, 40
SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72)
COLORS = (None, (0, 0, 0), (96, 104, 120), (200, 30, 30), (230, 120, 20), (180, 140, 0), (30, 140, 60),
          (0, 130, 140), (30, 90, 200), (90, 60, 190), (170, 40, 130), (255, 255, 255))
MARKS = (None, (255, 242, 80), (160, 240, 150), (150, 232, 248), (250, 180, 232), (255, 190, 120),
         (214, 218, 228), (255, 140, 140))
TYPES = ("docx", "html", "htm", "txt", "pdf")
FOLDER = "/disk/Documentos"


class App(Base):
    title = "Escritor"
    size = (900, 660)

    def __init__(self, win, path=None):
        Base.__init__(self, win)
        self.ed = Editor()
        self.page = Page()
        self.view = View(self.ed, self.page)
        self.path = None
        self.saved = self.ed.changed          # ed.changed when last saved
        self.zoom = 1.0
        self.scroll = self.hscroll = 0
        self.follow = True
        self.drag = None                      # "text" | "bar" | ("image", ..) | ("column", ..)
        self.last_click = (0, -1, -1, 0)
        self.hint = ""
        self.popup = None                     # (title, index, colours, rect)
        self.finding = False
        self.frag = None                      # (plain text, rich fragment) of the last copy
        self.closing = False
        self.backup, orphan = shell.recovery_slot("escritor", "docx")
        self.backed = self.ed.changed
        self.backup_at = 0
        self.built = None
        self.paper = None
        self.menu = ui.MenuBar(win.w, [
            ("Archivo", [("Nuevo  (Ctrl+N)", self.new), ("Abrir…  (Ctrl+O)", self.ask_open),
                         ("Guardar  (Ctrl+S)", self.save), ("Guardar como…", self.ask_save), None,
                         ("Exportar a PDF", lambda: self.export("pdf")),
                         ("Exportar a HTML", lambda: self.export("html")),
                         ("Ver en el navegador", self.preview), ("Imprimir…", self.print)]),
            ("Editar", [("Deshacer  (Ctrl+Z)", self.undo), ("Rehacer  (Ctrl+Y)", self.redo), None,
                        ("Cortar  (Ctrl+X)", self.cut), ("Copiar  (Ctrl+C)", self.copy),
                        ("Pegar  (Ctrl+V)", self.paste), ("Seleccionar todo  (Ctrl+A)", self.ed.select_all), None,
                        ("Buscar y reemplazar  (Ctrl+F)", self.open_find)]),
            ("Insertar", [("Imagen…", self.ask_image), ("Tabla 2 × 2", lambda: self.table(2, 2)),
                          ("Tabla 3 × 3", lambda: self.table(3, 3)), ("Tabla 5 × 4", lambda: self.table(5, 4)),
                          ("Salto de página  (Ctrl+Intro)", self.ed.page_break),
                          ("Fecha de hoy", self.insert_date)]),
            ("Formato", [(STYLES[k][0], lambda k=k: self.ed.set_style(k)) for k in STYLE_ORDER] +
             [None, ("Letra de máquina", lambda: self.ed.set_fmt(FAM, None if self.ed.fmt()[FAM] else "mono")),
              ("Quitar formato", self.ed.clear_fmt)]),
            ("Tabla", [("Insertar fila encima", lambda: self.ed.table_op("row_above")),
                       ("Insertar fila debajo", lambda: self.ed.table_op("row_below")),
                       ("Insertar columna a la izquierda", lambda: self.ed.table_op("col_left")),
                       ("Insertar columna a la derecha", lambda: self.ed.table_op("col_right")), None,
                       ("Eliminar fila", lambda: self.ed.table_op("row_delete")),
                       ("Eliminar columna", lambda: self.ed.table_op("col_delete")),
                       ("Eliminar tabla", lambda: self.ed.table_op("delete")), None,
                       ("Fila de encabezado sí / no", lambda: self.ed.table_op("header"))]),
        ], height=MENU_H)
        self.build()
        if path:
            self.load(path)
        elif orphan:
            ui.confirm("Recuperar documento", "Hay un documento que no se llegó a guardar. ¿Abrirlo?",
                       lambda yes: self.recover(orphan, yes))
        self.update_title()

    # the paragraphs, for scripts and tests
    @property
    def pars(self):
        return self.ed.pars

    @property
    def modified(self):
        return self.ed.changed != self.saved

    # ---- the toolbar ----
    def build(self):
        ed = self.ed
        self.bar = ui.Form()
        self.seps = []
        x, y = 8, MENU_H + 3

        def add(w, on_click, **kw):
            nonlocal x
            b = self.bar.add(ToolButton((x, y, w, 28), lambda: (on_click(), self.after()), **kw))
            x += w + 2
            return b

        def sep():
            nonlocal x
            self.seps.append((x + 3, y + 4))
            x += 9

        add(30, self.new, icon_name="new", hint="Nuevo (Ctrl+N)")
        add(30, self.ask_open, icon_name="open", hint="Abrir (Ctrl+O)")
        add(30, self.save, icon_name="save", hint="Guardar (Ctrl+S)")
        add(42, lambda: self.export("pdf"), label="PDF", hint="Exportar a PDF")
        sep()
        add(30, self.undo, icon_name="undo", hint="Deshacer (Ctrl+Z)")
        add(30, self.redo, icon_name="redo", hint="Rehacer (Ctrl+Y)")
        sep()
        self.style_button = add(128, self.style_menu, hint="Estilo del párrafo")
        add(26, lambda: self.grow(-1), label="-", hint="Letra más pequeña")
        self.size_button = add(34, self.size_menu, hint="Tamaño de letra")
        add(26, lambda: self.grow(1), label="+", hint="Letra más grande")
        x, y = 8, MENU_H + 3 + ROW_H - 2
        for label, index, name in (("N", B, "Negrita (Ctrl+B)"), ("I", I, "Cursiva (Ctrl+I)"),
                                   ("S", U, "Subrayado (Ctrl+U)"), ("abc", S, "Tachado")):
            add(30, lambda i=index: ed.toggle(i), label=label, style="BIUS"[index], hint=name,
                active=lambda i=index: ed.look()[1] if i == B else ed.look()[2] if i == I else ed.fmt()[i])
        add(30, lambda: self.open_popup("Color del texto", COLOR, COLORS), label="A", style="B",
            swatch=lambda: ed.look()[4], hint="Color del texto")
        add(30, lambda: self.open_popup("Resaltado", HL, MARKS), label="ab", swatch=lambda: ed.fmt()[HL],
            hint="Resaltar")
        sep()
        for name, hint in (("left", "Alinear a la izquierda (Ctrl+L)"), ("center", "Centrar (Ctrl+E)"),
                           ("right", "Alinear a la derecha (Ctrl+R)"), ("justify", "Justificar (Ctrl+J)")):
            add(30, lambda a=name: ed.set_par(align=a), icon_name=name, hint=hint,
                active=lambda a=name: ed.cur()["align"] == a)
        sep()
        add(30, lambda: ed.toggle_list("bullet"), icon_name="bullets", hint="Lista con viñetas",
            active=lambda: ed.cur()["list"] == "bullet")
        add(30, lambda: ed.toggle_list("number"), icon_name="numbers", hint="Lista numerada",
            active=lambda: ed.cur()["list"] == "number")
        add(30, lambda: ed.indent(-1), icon_name="outdent", hint="Menos sangría")
        add(30, lambda: ed.indent(1), icon_name="indent", hint="Más sangría")
        sep()
        add(30, self.ask_image, icon_name="image", hint="Insertar imagen")
        add(30, lambda: self.table(3, 3), icon_name="table", hint="Insertar tabla")
        add(30, ed.page_break, icon_name="break", hint="Salto de página")
        add(30, self.open_find, icon_name="find", hint="Buscar y reemplazar (Ctrl+F)")

        self.find_form = ui.Form()
        fy = MENU_H + 2 * ROW_H + 4
        old = self.built
        self.find_field = self.find_form.add(ui.Field((8, fy, 180, 30), old[0] if old else "",
                                                      lambda s: self.find(), placeholder="Buscar"))
        self.replace_field = self.find_form.add(ui.Field((196, fy, 180, 30), old[1] if old else "",
                                                         lambda s: self.replace(), placeholder="Reemplazar por"))
        x = 384
        for label, w, fn in (("Anterior", 74, lambda: self.find(False)), ("Siguiente", 82, self.find),
                             ("Reemplazar", 94, self.replace), ("Todo", 52, self.replace_all),
                             ("×", 30, self.close_find)):
            self.find_form.add(ui.Button((x, fy, w, 30), label, fn))
            x += w + 4

    # ---- geometry ----
    def viewport(self):
        top = MENU_H + 2 * ROW_H + 4 + (FIND_H if self.finding else 0)
        return pygame.Rect(0, top, self.win.w, max(40, self.win.h - top - STATUS_H))

    def geometry(self):
        """(viewport, pixels per point, x and y of the document's origin)."""
        vp = self.viewport()
        fit = min(1.35, max(0.4, (vp.w - 44) / self.page.w))
        z = fit * self.zoom
        wide = int(self.page.w * z)
        self.hscroll = max(0, min(self.hscroll, wide + 24 - vp.w))
        ox = vp.x + (vp.w - 12 - wide) // 2 if wide + 24 <= vp.w else vp.x + 10 - self.hscroll
        self.view.z = z
        return vp, z, ox, vp.y + 12 - self.scroll

    def max_scroll(self):
        vp = self.viewport()
        self.view.update()
        return max(0, int(self.view.pages * self.page.step() * self.view.z) + 12 - vp.h)

    def show_caret(self):
        vp, z, ox, oy = self.geometry()
        x, y, h = self.view.caret()
        top, bottom = oy + y * z - vp.y, oy + (y + h) * z - vp.y
        if bottom > vp.h - 8:
            self.scroll += int(bottom - vp.h + 8)
        elif top < 8:
            self.scroll += int(top - 8)
        if self.page.w * z + 24 > vp.w:
            px = ox + x * z
            if px > vp.w - 30:
                self.hscroll += int(px - vp.w + 80)
            elif px < 20:
                self.hscroll += int(px - 80)
        self.scroll = max(0, min(self.scroll, self.max_scroll()))

    def scrollbar(self):
        vp = self.viewport()
        most = self.max_scroll()
        if not most:
            return None
        track = pygame.Rect(vp.right - 11, vp.y + 3, 8, vp.h - 6)
        h = max(30, track.h * vp.h // (vp.h + most))
        return track, pygame.Rect(track.x, track.y + (track.h - h) * self.scroll // most, 8, h)

    # ---- after a change ----
    def after(self):
        self.follow = True
        self.view.want_x = None
        self.update_title()
        self.win.dirty = True

    def update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "Documento sin título"
        title = ("• " if self.modified else "") + name + " - Escritor"
        if title != getattr(self, "shown_title", None):
            self.shown_title = title
            self.win.set_title(title)

    def undo(self):
        self.ed.undo()

    def redo(self):
        self.ed.redo()

    # ---- editing commands ----
    def copy(self):
        if not self.ed.sel():
            return
        text = self.ed.text_of()
        clipboard.set(text)
        self.frag = (text, self.ed.fragment())

    def cut(self):
        if self.ed.sel():
            self.copy()
            self.ed.backspace()

    def paste(self):
        text = clipboard.get()
        if self.frag and self.frag[0] == text:
            self.ed.paste(self.frag[1])
        elif text:
            self.ed.insert(text, "paste")

    def insert_date(self):
        t = time.localtime()
        self.ed.insert("%02d/%02d/%04d" % (t[2], t[1], t[0]))
        self.after()

    def grow(self, d):
        size = self.ed.look()[3]
        if d > 0:
            bigger = [s for s in SIZES if s > size]
            self.ed.set_fmt(SIZE, bigger[0] if bigger else SIZES[-1])
        else:
            smaller = [s for s in SIZES if s < size]
            self.ed.set_fmt(SIZE, smaller[-1] if smaller else SIZES[0])

    def drop(self, button, items):
        from desktop import wm
        ox, oy = self.win.client_origin()
        wm.wm.context_menu((ox + button.rect.x, oy + button.rect.bottom + 2), items)

    def style_menu(self):
        self.drop(self.style_button, [(STYLES[k][0], lambda k=k: (self.ed.set_style(k), self.after()))
                                      for k in STYLE_ORDER])

    def size_menu(self):
        self.drop(self.size_button, [(str(s), lambda s=s: (self.ed.set_fmt(SIZE, s), self.after())) for s in SIZES])

    def open_popup(self, title, index, colors):
        rows = (len(colors) + 3) // 4
        self.popup = (title, index, colors,
                      pygame.Rect(150 if index == HL else 120, MENU_H + 2 * ROW_H, 4 * 30 + 12, rows * 30 + 34))

    def table(self, rows, cols):
        if self.ed.insert_table(rows, cols) is False:
            ui.toast("el cursor ya está dentro de una tabla")
        self.after()

    def ask_image(self):
        ui.ask("Insertar imagen", "Ruta de la imagen (PNG, JPG, BMP, GIF, WebP):", "/disk/Imagenes/",
               self.add_image)

    def add_image(self, path):
        try:
            data = files.read(path)
            image = {"data": data, "ext": files.ext(path).replace("jpeg", "jpg"), "name": path}
            w, h = load_picture(image).get_size()
        except Exception as e:
            sfx("error")
            ui.toast("no se pudo insertar la imagen: %s" % e)
            return
        k = min(1.0, 451 / (w * 0.75), 500 / (h * 0.75))
        image["w"], image["h"] = w * 0.75 * k, h * 0.75 * k
        self.ed.insert_image(image)
        self.after()

    # ---- find and replace ----
    def open_find(self):
        self.finding = True
        chosen = self.ed.text_of()
        if chosen and "\n" not in chosen:
            self.find_field.set(chosen)
        self.find_field.focus, self.replace_field.focus = True, False
        self.win.dirty = True

    def close_find(self):
        self.finding = False
        self.find_field.focus = self.replace_field.focus = False
        self.after()

    def find(self, forward=True):
        if not self.ed.find(self.find_field.text, forward=forward):
            ui.toast("no se encontró «%s»" % self.find_field.text)
        self.after()

    def replace(self):
        self.ed.replace(self.find_field.text, self.replace_field.text)
        self.after()

    def replace_all(self):
        n = self.ed.replace_all(self.find_field.text, self.replace_field.text)
        ui.toast("%d reemplazo%s" % (n, "" if n == 1 else "s"))
        self.after()

    # ---- files ----
    def data_for(self, path):
        kind = files.ext(path)
        title = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        ed = self.ed
        if kind == "docx":
            return docx.save(ed.pars, ed.tables, title)
        if kind == "pdf":
            return pdfout.save(ed.pars, ed.tables, title)
        if kind == "txt":
            return webdoc.to_text(ed.pars, ed.tables)
        return webdoc.to_html(ed.pars, ed.tables, title)

    def write(self, path):
        files.write(path, self.data_for(path))

    def save(self, then=None):
        if not self.path:
            return self.ask_save(then)
        try:
            self.write(self.path)
        except (OSError, MemoryError) as e:
            sfx("error")
            ui.toast("no se pudo guardar: %s" % e)
            return False
        self.saved = self.ed.changed
        self.drop_backup()
        self.update_title()
        ui.toast("guardado: " + self.path)
        if then:
            then()
        return True

    def ask_save(self, then=None):
        def chosen(p):
            p = p.strip()
            if not p or p.endswith("/"):
                return
            if "/" not in p:
                p = FOLDER + "/" + p
            if files.ext(p) not in TYPES:
                p += ".docx"
            if files.ext(p) == "pdf":               # a PDF cannot be opened again: it is an export
                return self.export("pdf", p)

            def go():
                self.path = p
                self.save(then)
            if files.exists(p) and p != self.path:
                ui.confirm("Reemplazar archivo", "«%s» ya existe. ¿Reemplazarlo?" % p.rsplit("/", 1)[-1],
                           lambda yes: yes and go())
            else:
                go()
        ui.ask("Guardar como", "Ruta (.docx, .html o .txt):", self.path or FOLDER + "/documento.docx", chosen)

    def export(self, kind, path=None):
        path = path or files.with_ext(self.path or FOLDER + "/documento", kind)
        try:
            self.write(path)
        except (OSError, MemoryError) as e:
            sfx("error")
            ui.toast("no se pudo exportar: %s" % e)
            return False
        ui.toast("exportado: " + path)
        return True

    def guard(self, then):
        """Run then() now, or after asking about unsaved changes."""
        if not self.modified:
            return then()
        name = self.path.rsplit("/", 1)[-1] if self.path else "Documento sin título"
        shell.ask_unsaved(name, lambda: self.save(then), then)

    def set_document(self, pars, tables, path):
        self.ed.reset(pars, tables)
        self.path = path
        self.saved = self.backed = self.ed.changed
        self.scroll = self.hscroll = 0
        self.follow = False
        self.drop_backup()
        self.update_title()
        self.win.dirty = True

    def new(self):
        self.guard(lambda: self.set_document(None, None, None))

    def ask_open(self):
        self.guard(lambda: ui.ask("Abrir", "Ruta del documento (.docx, .html, .txt):",
                                  self.path or FOLDER + "/", self.load))

    def open(self, path):
        self.guard(lambda: self.load(path))

    def read_file(self, path):
        data = files.read(path)
        kind = files.ext(path)
        if kind == "docx":
            return docx.load(data)
        if kind == "pdf":
            raise ValueError("los PDF no se pueden editar")
        if data[:2] == b"PK" or b"\0" in data[:2000]:
            raise ValueError("no es un documento de texto")
        try:
            text = data.decode()
        except UnicodeError:
            text = "".join([chr(c) for c in data])          # an old Latin-1 file
        if kind in ("html", "htm"):
            return webdoc.from_html(text)
        return webdoc.from_text(text)

    def load(self, path):
        try:
            pars, tables = self.read_file(path)
        except Exception as e:
            sfx("error")
            ui.toast("no se pudo abrir: %s" % e)
            return False
        self.set_document(pars, tables, path)
        return True

    def recover(self, orphan, yes):
        if yes:
            try:
                pars, tables = docx.load(files.read(orphan))
            except Exception as e:
                ui.toast("no se pudo recuperar: %s" % e)
                return
            self.set_document(pars, tables, None)
            self.ed.changed += 1                      # it is still not saved anywhere
            self.update_title()
        shell.release(orphan)

    def drop_backup(self):
        try:
            import os
            os.remove(self.backup)
        except OSError:
            pass

    def preview(self):
        path = files.with_ext(self.path or FOLDER + "/vista-previa", "html")
        if path == self.path or self.export("html", path):
            from desktop import wm
            wm.wm.launch("browser", "file://" + path)

    def print(self):
        from pyos import printing
        name = self.path.rsplit("/", 1)[-1] if self.path else "Documento"
        printing.print_from_app(webdoc.to_text(self.ed.pars, self.ed.tables), name)

    def close(self):
        if self.closing or not self.modified:
            shell.release(self.backup)
            return True

        def leave():
            self.closing = True
            from desktop import wm
            wm.wm.close(self.win)
        self.guard(leave)
        return False

    # ---- drawing ----
    def resized(self, w, h):
        self.menu.rect.w = w
        self.follow = True

    def tick(self, now_ms):
        if self.ed.changed != self.backed and self.modified and time.ticks_diff(now_ms, self.backup_at) > 15000:
            self.backup_at, self.backed = now_ms, self.ed.changed
            try:
                files.write(self.backup, docx.save(self.ed.pars, self.ed.tables, "recuperado"))
            except (OSError, MemoryError):
                pass
        return False

    def draw(self, surf):
        dark = sum(T.WIN_BG[:3]) < 384
        surf.fill(T.WIN_BG)
        vp, z, ox, oy = self.geometry()
        if self.follow:
            self.follow = False
            self.show_caret()
            vp, z, ox, oy = self.geometry()
        else:
            self.scroll = max(0, min(self.scroll, self.max_scroll()))
            oy = vp.y + 12 - self.scroll
        self.view.update()
        rect = pygame.draw.rect
        if self.paper is None or self.paper.get_size() != vp.size:
            self.paper = pygame.Surface(vp.size)       # what is outside the page area is cut off
        screen, surf = surf, self.paper
        area, vp = vp, surf.get_rect()
        ox, oy = ox - area.x, oy - area.y
        surf.fill((38, 40, 48) if dark else (212, 216, 224))
        w, h = int(self.page.w * z), int(self.page.h * z)
        for k in range(self.view.pages):
            y = oy + int(k * self.page.step() * z)
            if y + h < vp.y or y > vp.bottom:
                continue
            rect(surf, (20, 22, 28) if dark else (180, 184, 196), (ox + 3, y + 3, w, h))
            rect(surf, (255, 255, 255), (ox, y, w, h))
        self.view.draw(surf, ox, oy)
        if self.ed.pars == [] or (len(self.ed.pars) == 1 and not self.ed.pars[0]["text"]
                                  and not self.ed.pars[0]["image"]):
            f = fonts.face("sans", False, True, 11 * z * fonts.SCALE)
            fonts.draw(surf, "Empieza a escribir…", ox + (self.page.left + 4) * z,
                       oy + (self.page.top + 11) * z, f, (160, 166, 178))
        screen.blit(surf, area.topleft)
        surf = screen
        sb = self.scrollbar()
        if sb:
            ui.box(surf, sb[1], (120, 126, 140), None, 4)

        self.menu.draw(surf)
        self.style_button.label = STYLES.get(self.ed.cur()["style"], STYLES["normal"])[0]
        size = self.ed.look()[3]
        self.size_button.label = "%d" % size if size == int(size) else "%.1f" % size
        for b in (self.style_button, self.size_button):
            ui.box(surf, b.rect, T.FIELD, T.FIELD_BORDER, 6)
        self.bar.draw(surf)
        r = self.style_button.rect
        pygame.draw.polygon(surf, T.MUTED, [(r.right - 14, r.y + 12), (r.right - 6, r.y + 12), (r.right - 10, r.y + 17)])
        for x, y in self.seps:
            pygame.draw.line(surf, T.DIVIDER, (x, y), (x, y + 20))
        pygame.draw.line(surf, T.DIVIDER, (0, MENU_H + 2 * ROW_H + 2), (self.win.w, MENU_H + 2 * ROW_H + 2))
        if self.finding:
            self.find_form.draw(surf)

        sy = self.win.h - STATUS_H
        rect(surf, T.TITLE_BG, (0, sy, self.win.w, STATUS_H))
        pygame.draw.line(surf, T.DIVIDER, (0, sy), (self.win.w, sy))
        f = ui.font(12)
        cx, cy, ch = self.view.caret()
        words, chars = self.ed.counts()
        if self.ed.sel():
            picked = self.ed.text_of()
            count = "%d de %d palabras" % (len(picked.split()), words)
        else:
            count = "%d palabra%s · %d caracteres" % (words, "" if words == 1 else "s", chars)
        left = "Página %d de %d  ·  %s" % (int(cy // self.page.step()) + 1, self.view.pages, count)
        ui.text(surf, self.hint or left, 10, sy + 6, T.MUTED, f, self.win.w - 130)
        ui.text(surf, "-   %d %%   +" % int(self.zoom * 100 + 0.5), self.win.w - 58, sy + 6, T.MUTED, f, center=True)

        if self.popup:
            title, index, colors, r = self.popup
            ui.box(surf, r, T.WIN_BG, T.FIELD_BORDER, 8)
            ui.text(surf, title, r.x + 8, r.y + 7, T.TEXT, f)
            for k, c in enumerate(colors):
                box = (r.x + 8 + (k % 4) * 30, r.y + 28 + (k // 4) * 30, 24, 24)
                rect(surf, c or (255, 255, 255), box, 0, 5)
                rect(surf, T.FIELD_BORDER, box, 1, 5)
                if c is None:
                    pygame.draw.line(surf, (210, 40, 40), (box[0] + 4, box[1] + 19), (box[0] + 19, box[1] + 4), 2)

    # ---- input ----
    def set_zoom(self, d):
        self.zoom = max(0.5, min(2.0, round((self.zoom + d) * 10) / 10))
        self.follow = True

    def doc_point(self, pos):
        vp, z, ox, oy = self.geometry()
        return (pos[0] - ox) / z, (pos[1] - oy) / z

    def column_edge(self, x, y):
        """(table id, column) whose right edge is under the point."""
        for tid, r, c, cx, cy, w, h in self.view.cells:
            if cy <= y < cy + h and abs(x - cx - w) < 4 and c + 1 < len(self.ed.tables[tid]["cols"]):
                return tid, c
        return None

    def mouse_down(self, pos):
        ed = self.ed
        vp = self.viewport()
        sb = self.scrollbar()
        if sb and sb[0].inflate(8, 0).collidepoint(pos):
            self.drag = ("bar",)
            return self.mouse_move(pos)
        if not vp.collidepoint(pos):
            return False
        self.find_field.focus = self.replace_field.focus = False
        x, y = self.doc_point(pos)
        self.view.update()
        edge = self.column_edge(x, y)
        if edge:
            ed.step()
            self.drag = ("column", edge[0], edge[1], x, list(ed.tables[edge[0]]["cols"]))
            return True
        par = ed.cur()
        if par["image"]:                                # the handle of the chosen picture
            seg = self.view.by_par[ed.p][0]
            ln = par["_l"][3][0]
            if abs(x - seg.x - ln.x - ln.w) < 8 and abs(y - seg.y - ln.h) < 8:
                ed.step()
                self.drag = ("image", ed.p, ln.w, ln.h, x)
                return True
        p, c = self.view.hit(x, y)
        now = time.ticks_ms()
        t, lp, lc, n = self.last_click
        n = n + 1 if time.ticks_diff(now, t) < 450 and lp == p and abs(lc - c) < 2 else 1
        self.last_click = (now, p, c, n)
        self.view.want_x = None
        ed.go(p, c, pygame.key.get_mods() & pygame.KMOD_SHIFT)
        if n == 2:
            ed.select_word()
        elif n >= 3:
            ed.select(p, 0, len(ed.pars[p]["text"]))
        else:
            self.drag = ("text",)
        return True

    def mouse_move(self, pos):
        ed, drag = self.ed, self.drag
        kind = drag[0]
        if kind == "bar":
            vp = self.viewport()
            most = self.max_scroll()
            self.scroll = max(0, min(most, int((pos[1] - vp.y - 20) * most / max(1, vp.h - 40))))
            return True
        x, y = self.doc_point(pos)
        if kind == "text":
            p, c = self.view.hit(x, y)
            if (p, c) != (ed.p, ed.c):
                ed.go(p, c, True)
                self.follow = True
        elif kind == "column":
            _, tid, col, x0, cols = drag
            width = self.page.w - self.page.left - self.page.right
            d = (x - x0) * sum(cols) / width
            least = sum(cols) * 30 / width
            d = max(least - cols[col], min(cols[col + 1] - least, d))
            new = list(cols)
            new[col] += d
            new[col + 1] -= d
            ed.tables[tid] = dict(ed.tables[tid], cols=new)
            ed.touch()
        elif kind == "image":
            _, p, w, h, x0 = drag
            factor = max(24, min(451, w + (x - x0) * (2 if ed.pars[p]["align"] == "center" else 1))) / w
            par = ed.own(p)
            par["image"] = dict(par["image"], w=w * factor, h=h * factor)
            ed.touch()
        self.update_title()
        return True

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            used = self.key(ev)
            if used:
                self.update_title()
            return used
        if ev.type == pygame.MOUSEWHEEL:
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_CTRL:
                self.set_zoom(0.1 * ev.y)
            elif mods & pygame.KMOD_SHIFT:
                self.hscroll = max(0, self.hscroll - ev.y * 60)
            else:
                self.scroll = max(0, min(self.max_scroll(), self.scroll - ev.y * 60))
            return True
        if ev.type == pygame.MOUSEBUTTONUP:
            if ev.button == 1:
                self.drag = None
            return self.finding and self.find_form.event(ev, pos)
        if ev.type == pygame.MOUSEMOTION:
            if self.drag and pos:
                return self.mouse_move(pos)
            used = self.menu.event(ev, pos)
            used = self.bar.event(ev, pos) or used
            if self.finding:
                used = self.find_form.event(ev, pos) or used
            hint = next((b.hint for b in self.bar.widgets if b.hover), "")
            used = used or hint != self.hint
            self.hint = hint
            return used
        if ev.type != pygame.MOUSEBUTTONDOWN or pos is None:
            return False
        if self.popup:
            title, index, colors, r = self.popup
            self.popup = None
            if r.collidepoint(pos):
                k = (pos[1] - r.y - 28) // 30 * 4 + (pos[0] - r.x - 8) // 30
                if pos[1] >= r.y + 28 and 0 <= k < len(colors):
                    self.ed.set_fmt(index, colors[k])
                    self.after()
            return True
        if ev.button == 3 and self.viewport().collidepoint(pos):
            return self.context(pos)
        if ev.button != 1:
            return False
        if self.menu.event(ev, pos) or self.bar.event(ev, pos):
            return True
        if self.finding and self.find_form.event(ev, pos):
            return True
        if pos[1] >= self.win.h - STATUS_H:
            if pos[0] > self.win.w - 110:
                self.set_zoom(-0.1 if pos[0] < self.win.w - 58 else 0.1)
                return True
            return False
        used = self.mouse_down(pos)
        self.update_title()
        return used

    def context(self, pos):
        from desktop import wm
        if not self.ed.sel():
            x, y = self.doc_point(pos)
            self.ed.go(*self.view.hit(x, y))
        items = [("Cortar", lambda: (self.cut(), self.after())), ("Copiar", self.copy),
                 ("Pegar", lambda: (self.paste(), self.after())), None,
                 ("Seleccionar todo", lambda: (self.ed.select_all(), self.after()))]
        if self.ed.cur()["cell"]:
            items += [None] + [(label, lambda op=op: (self.ed.table_op(op), self.after())) for label, op in (
                ("Fila encima", "row_above"), ("Fila debajo", "row_below"), ("Columna a la izquierda", "col_left"),
                ("Columna a la derecha", "col_right"), ("Eliminar fila", "row_delete"),
                ("Eliminar columna", "col_delete"), ("Eliminar tabla", "delete"))]
        wm.wm.context_menu(wm.wm.mouse, items)
        return True

    def key(self, ev):
        k, ed = ev.key, self.ed
        ctrl, shift = ui.ctrl(ev), ui.shift(ev)
        if self.popup and k == pygame.K_ESCAPE:
            self.popup = None
            return True
        if self.finding:
            if k == pygame.K_ESCAPE:
                self.close_find()
                return True
            if (self.find_field.focus or self.replace_field.focus) and not (ctrl and k in (pygame.K_s, pygame.K_f)):
                return self.find_form.event(ev, None)
        if ctrl:
            commands = {pygame.K_n: self.new, pygame.K_o: self.ask_open,
                        pygame.K_s: self.ask_save if shift else self.save, pygame.K_z: self.redo if shift else self.undo,
                        pygame.K_y: self.redo, pygame.K_a: ed.select_all, pygame.K_c: self.copy,
                        pygame.K_x: self.cut, pygame.K_v: self.paste, pygame.K_f: self.open_find,
                        pygame.K_h: self.open_find, pygame.K_p: self.print,
                        pygame.K_b: lambda: ed.toggle(B), pygame.K_i: lambda: ed.toggle(I),
                        pygame.K_u: lambda: ed.toggle(U),
                        pygame.K_l: lambda: ed.set_par(align="left"), pygame.K_e: lambda: ed.set_par(align="center"),
                        pygame.K_r: lambda: ed.set_par(align="right"),
                        pygame.K_j: lambda: ed.set_par(align="justify"),
                        pygame.K_0: lambda: ed.set_style("normal"), pygame.K_1: lambda: ed.set_style("h1"),
                        pygame.K_2: lambda: ed.set_style("h2"), pygame.K_3: lambda: ed.set_style("h3"),
                        pygame.K_RETURN: ed.page_break}
            if k in commands:
                commands[k]()
                if k not in (pygame.K_c, pygame.K_f, pygame.K_h):
                    self.after()
                return True
        view = self.view
        view.update()
        if k in (pygame.K_UP, pygame.K_DOWN):
            view.vertical(-1 if k == pygame.K_UP else 1, shift)
        elif k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            view.vertical(-1 if k == pygame.K_PAGEUP else 1, shift, self.viewport().h / view.z * 0.9)
        else:
            view.want_x = None
            if k == pygame.K_LEFT:
                ed.left(shift, ctrl)
            elif k == pygame.K_RIGHT:
                ed.right(shift, ctrl)
            elif k == pygame.K_HOME:
                ed.go(0, 0, shift) if ctrl else view.home(shift)
            elif k == pygame.K_END:
                ed.go(len(ed.pars) - 1, len(ed.pars[-1]["text"]), shift) if ctrl else view.to_end(shift)
            elif k == pygame.K_BACKSPACE:
                ed.backspace(ctrl)
            elif k == pygame.K_DELETE:
                ed.delete(ctrl)
            elif k == pygame.K_RETURN:
                ed.soft_break() if shift else ed.enter()
            elif k == pygame.K_TAB:
                if ed.cur()["cell"]:
                    ed.next_cell(-1 if shift else 1)
                elif ed.cur()["list"] or ed.sel():
                    ed.indent(-1 if shift else 1)
                elif not shift:
                    ed.insert("\t")
            elif k == pygame.K_ESCAPE:
                ed.anchor = None
            elif ui.is_text_key(ev):
                ed.insert(ev.unicode)
            else:
                return False
        self.follow = True
        return True
