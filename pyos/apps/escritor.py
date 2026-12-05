# pyos-app
# name: Escritor
# icon: escritor
# mode: window
#
# A word processor: paragraphs with a style (title, subtitle, normal), bold,
# alignment and colour. Formatting applies to the paragraph the cursor is
# in. Documents are saved like Word does: .docx (Word, LibreOffice, Google
# Docs open it), and also .pdf, .html (the web browser shows it) or .txt.
# Ctrl+F finds (F3 the next one), Ctrl+H replaces, F5 inserts the date.
# Shift+arrows/Home/End, a mouse drag, a double click (word), a triple click
# (paragraph) or Ctrl+A select text; copy, cut, paste, typing and delete act
# on the selection, and formatting applies to every paragraph it touches.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard, textsel
from desktop.wm import App as Base

STYLES = {"titulo": (32, True), "subtitulo": (24, True), "normal": (15, False)}
COLORS = [(28, 30, 36), (200, 40, 40), (40, 120, 220), (40, 150, 80), (150, 60, 190), (230, 130, 30)]
MENU_H = 28
TOOL_H = 76
STATUS_H = 26
MARGIN = 40
PAPER_MAX_W = 740
TEXT_PAD_X = 28
TEXT_PAD_Y = 10
UNDO_LIMIT = 60
SEL_COLOR = (196, 218, 252)      # the paper is always white


def new_par(text="", style="normal"):
    return {"text": text, "style": style, "bold": False, "align": "left", "color": 0}


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


class _ToolPill(ui.Widget):
    """Liquid Glass toolbar pill button with active-state highlight."""

    def __init__(self, rect, label, on_click, active_fn=None, bold=False, primary=False):
        ui.Widget.__init__(self, rect)
        self.label = label
        self.on_click = on_click
        self.active_fn = active_fn
        self.bold = bold
        self.primary = primary
        self.hover = False
        self.down = False

    def draw(self, surf):
        r = self.rect
        active = bool(self.active_fn and self.active_fn())
        if active or self.primary:
            if self.down:
                fill = tuple(max(0, c - 24) for c in T.ACCENT)
            elif self.hover and self.primary:
                fill = tuple(min(255, c + 16) for c in T.ACCENT)
            else:
                fill = T.ACCENT
            border = None
            fg = T.ACCENT_TEXT
        elif self.down:
            fill = T.SELECT
            border = T.FIELD_BORDER
            fg = T.TEXT
        elif self.hover:
            fill = T.BUTTON_HI
            border = T.FIELD_BORDER
            fg = T.TEXT
        else:
            fill = T.BUTTON
            border = T.DIVIDER
            fg = T.TEXT
        ui.box(surf, r, fill, border, 7)
        if (active or self.primary) and r.w > 10 and r.h > 8:
            hi = tuple(min(255, c + 36) for c in fill[:3])
            pygame.draw.line(surf, hi, (r.x + 6, r.y + 1), (r.right - 7, r.y + 1))
        f = ui.font(13, self.bold)
        ui.text(surf, self.label, r.centerx, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - 8, center=True)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            self.down = True
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down:
            self.down = False
            if ui.inside(self.rect, pos):
                _sfx("click")
                if self.on_click:
                    self.on_click()
            return True
        return False


_MOVE_KEYS = (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_HOME, pygame.K_END,
              pygame.K_PAGEUP, pygame.K_PAGEDOWN)


class App(Base):
    title = "Escritor"
    size = (760, 540)

    def __init__(self, win, path=None):
        Base.__init__(self, win)
        self.path = path
        self.pars = [new_par("Titulo del documento", "titulo"), new_par("Escribe aqui.")]
        self.p, self.col = 1, len(self.pars[1]["text"])
        self.scroll = 0.0
        self.target_scroll = 0.0
        self.modified = False
        self.anchor = None             # selection start (paragraph, col), or None
        self._mouse_sel = False
        self._clicks = textsel.Clicks()

        self._undo = []
        self._redo = []
        self._burst_kind = None
        self._burst_ms = 0

        self._wrap_cache = {}
        self._layout_snap = None
        self._layout_rows = []
        self._layout_total = 0
        self._word_count = 0
        self._char_count = 0
        self._last_size = (win.w, win.h)
        self._page_surf = None
        self._sb_drag = False
        self._sb_hover = False
        self._dividers = []
        self.swatch_x = 400
        self.swatch_y = 40

        self.menu = ui.MenuBar(win.w, [
            ("Archivo", [("Nuevo (Ctrl+N)", self.new), ("Abrir... (Ctrl+O)", self.ask_open),
                         ("Guardar (Ctrl+S)", self.save), ("Guardar como...", self.ask_save), None,
                         ("Exportar a PDF", lambda: self.export("pdf")),
                         ("Exportar a Word (.docx)", lambda: self.export("docx")), None,
                         ("Ver en el navegador", self.preview), ("Imprimir...", self.print)]),
            ("Editar", [("Deshacer (Ctrl+Z)", self.undo), ("Rehacer (Ctrl+Y)", self.redo), None,
                        ("Cortar (Ctrl+X)", self.cut), ("Copiar (Ctrl+C)", self.copy),
                        ("Seleccionar todo (Ctrl+A)", self.select_all),
                        ("Copiar el parrafo", lambda: clipboard.set(self.cur()["text"])),
                        ("Copiar todo el texto", lambda: clipboard.set(self.plain())),
                        ("Pegar (Ctrl+V)", self.paste), None,
                        ("Buscar... (Ctrl+F)", self.ask_find),
                        ("Buscar siguiente (F3)", self.find_next),
                        ("Reemplazar... (Ctrl+H)", self.ask_replace), None,
                        ("Insertar fecha y hora (F5)", self.insert_date),
                        ("Contar palabras", self.show_counts)]),
            ("Formato", [("Titulo (Ctrl+1)", lambda: self.set("style", "titulo")),
                         ("Subtitulo (Ctrl+2)", lambda: self.set("style", "subtitulo")),
                         ("Normal (Ctrl+3)", lambda: self.set("style", "normal")), None,
                         ("Negrita (Ctrl+B)", self.toggle_bold), None,
                         ("Alinear a la izquierda", lambda: self.set("align", "left")),
                         ("Centrar", lambda: self.set("align", "center")),
                         ("Alinear a la derecha", lambda: self.set("align", "right"))]),
        ], height=MENU_H)

        self.form = ui.Form()
        self._build_toolbar()
        if path:
            self.open(path)
        else:
            self._invalidate_layout()

    # ---- geometry & toolbar ----
    def _build_toolbar(self):
        self.form = ui.Form()
        self._dividers = []
        w = self.win.w
        compact = w < 600
        y, bh = 37, 30
        x = 10
        sw = (58, 72, 58) if compact else (66, 80, 66)
        gap = 4 if compact else 5

        for label, key, bw in (("Titulo", "titulo", sw[0]),
                               ("Subtitulo", "subtitulo", sw[1]),
                               ("Normal", "normal", sw[2])):
            self.form.add(_ToolPill(
                (x, y, bw, bh), label,
                lambda k=key: self.set("style", k),
                active_fn=lambda k=key: self.cur()["style"] == k,
            ))
            x += bw + gap

        self._dividers.append(x + 2)
        x += 8

        self.form.add(_ToolPill(
            (x, y, 32, bh), "N", self.toggle_bold,
            active_fn=lambda: bool(self.cur()["bold"]), bold=True,
        ))
        x += 32 + gap

        self._dividers.append(x + 2)
        x += 8

        for label, align in (("←", "left"), ("↔", "center"), ("→", "right")):
            self.form.add(_ToolPill(
                (x, y, 30, bh), label,
                lambda a=align: self.set("align", a),
                active_fn=lambda a=align: self.cur()["align"] == a,
            ))
            x += 30 + gap

        self._dividers.append(x + 2)
        x += 10
        self.swatch_x = x
        self.swatch_y = y + 3

        sw_end = self.swatch_x + len(COLORS) * 26
        if w - sw_end >= 122:
            self.form.add(_ToolPill((w - 86, y, 76, bh), "Guardar", self.save, primary=True))
            self.form.add(_ToolPill((w - 124, y, 32, bh), "↶", self.undo))
        elif w - sw_end >= 44:
            self.form.add(_ToolPill((w - 42, y, 32, bh), "↶", self.undo))

    def _paper_rect(self):
        desk_h = max(80, self.win.h - TOOL_H - STATUS_H)
        pw = max(220, min(self.win.w - MARGIN, PAPER_MAX_W))
        px = (self.win.w - pw) // 2
        py = TOOL_H + 8
        ph = max(60, desk_h - 14)
        return pygame.Rect(px, py, pw, ph)

    def _viewport_rect(self, page=None):
        page = page or self._paper_rect()
        return pygame.Rect(page.x + 2, page.y + 6, max(40, page.w - 4), max(30, page.h - 12))

    def _sync_size(self):
        cur = (self.win.w, self.win.h)
        if cur != self._last_size:
            self.resized(cur[0], cur[1])

    def resized(self, w, h):
        self._last_size = (w, h)
        self.menu.rect.w = w
        self._build_toolbar()
        self._page_surf = None
        self._layout_snap = None
        self._clamp_scroll()

    # ---- document & undo ----
    def _clamp_cursor(self):
        if not self.pars:
            self.pars = [new_par()]
        self.p = max(0, min(self.p, len(self.pars) - 1))
        t = self.pars[self.p]["text"]
        self.col = max(0, min(self.col, len(t)))

    def cur(self):
        self._clamp_cursor()
        return self.pars[self.p]

    def _snapshot(self):
        self._clamp_cursor()
        return ([dict(p) for p in self.pars], self.p, self.col)

    def _restore(self, snap):
        pars, p, col = snap
        self.pars = [dict(par) for par in pars] or [new_par()]
        self.p = max(0, min(p, len(self.pars) - 1))
        self.col = max(0, min(col, len(self.pars[self.p]["text"])))
        self.anchor = None
        self._burst_kind = None
        self._invalidate_layout()
        self.touch()
        self._ensure_cursor_visible()

    def _push_undo(self, burst_kind=None):
        now = time.ticks_ms()
        if burst_kind and burst_kind == self._burst_kind and time.ticks_diff(now, self._burst_ms) < 700:
            self._burst_ms = now
            return
        self._burst_kind = burst_kind
        self._burst_ms = now
        snap = self._snapshot()
        if not self._undo or self._undo[-1] != snap:
            self._undo.append(snap)
            if len(self._undo) > UNDO_LIMIT:
                del self._undo[0]
        self._redo.clear()

    def undo(self):
        if not self._undo:
            return
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())

    def redo(self):
        if not self._redo:
            return
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())

    def set(self, key, value):
        """Format the cursor's paragraph, or every paragraph the selection touches."""
        sel = self._sel()
        if sel:
            rows = range(sel[0][0], sel[1][0] + 1)
        else:
            self._clamp_cursor()
            rows = (self.p,)
        targets = [self.pars[i] for i in rows if self.pars[i].get(key) != value]
        if not targets:
            return
        self._push_undo()
        for par in targets:
            par[key] = value
        self._invalidate_layout()
        self.touch()
        self._ensure_cursor_visible()

    def toggle_bold(self):
        self.set("bold", not self.cur()["bold"])

    def touch(self):
        if not self.modified:
            self.modified = True
            self.update_title()

    def plain(self):
        return "\n\n".join(p["text"] for p in self.pars)

    def paste(self):
        text = clipboard.get()
        if not text:
            return
        self._push_undo()
        self._del_sel_raw()
        pieces = text.replace("\r\n", "\n").split("\n")
        for k, piece in enumerate(pieces):
            if k:
                self._split_raw()
            self._insert_raw(piece)
        self._invalidate_layout()
        self.touch()
        self._ensure_cursor_visible()

    def _insert_raw(self, s):
        par = self.cur()
        t = par["text"]
        par["text"] = t[:self.col] + s + t[self.col:]
        self.col += len(s)

    def insert(self, s):
        if not s:
            return
        burst = None if s in (" ", "\t", "\n") or len(s) > 1 else "type"
        if self._sel():
            self._push_undo()                   # typing over a selection: one undo step
            self._del_sel_raw()
            self._burst_kind = burst
            self._burst_ms = time.ticks_ms()
        else:
            self.anchor = None
            self._push_undo(burst)
        self._insert_raw(s)
        self._invalidate_layout()
        self.touch()
        self._ensure_cursor_visible()

    def _split_raw(self):
        par = self.cur()
        t = par["text"]
        after = new_par(t[self.col:])
        after["align"], after["color"] = par["align"], par["color"]
        par["text"] = t[:self.col]
        self.pars.insert(self.p + 1, after)
        self.p, self.col = self.p + 1, 0

    def split(self):
        self._push_undo()
        self._del_sel_raw()
        self._split_raw()
        self._invalidate_layout()
        self.touch()
        self._ensure_cursor_visible()

    # ---- selection ----
    def _texts(self):
        return [par["text"] for par in self.pars]

    def _sel(self):
        """((p0, c0), (p1, c1)) of the selection, in order, or None."""
        a = self.anchor
        if a is None:
            return None
        self._clamp_cursor()
        a = textsel.clamp(self._texts(), a)
        if a == (self.p, self.col):
            return None
        return textsel.order(a, (self.p, self.col))

    def selected_text(self):
        """The selection; paragraphs joined with newlines (as paste splits them)."""
        sel = self._sel()
        return textsel.text(self._texts(), sel[0], sel[1]) if sel else ""

    def _del_sel_raw(self):
        sel = self._sel()
        self.anchor = None
        if not sel:
            return False
        (p0, c0), (p1, c1) = sel
        first = self.pars[p0]
        first["text"] = first["text"][:c0] + self.pars[p1]["text"][c1:]
        del self.pars[p0 + 1:p1 + 1]
        self.p, self.col = p0, c0
        self._invalidate_layout()
        return True

    def delete_selection(self):
        """Remove the selected text as one undo step; False if nothing is selected."""
        if not self._sel():
            return False
        self._push_undo()
        self._del_sel_raw()
        self.touch()
        self._ensure_cursor_visible()
        return True

    def select_all(self):
        self.anchor = (0, 0)
        self.p = len(self.pars) - 1
        self.col = len(self.pars[self.p]["text"])
        self._burst_kind = None
        self._ensure_cursor_visible()

    def copy(self):
        """Ctrl+C: the selection, or all the text when nothing is selected."""
        if self._sel():
            clipboard.set(self.selected_text())
            ui.toast("copiado")
        else:
            clipboard.set(self.plain())
            ui.toast("todo el texto copiado")

    def cut(self):
        if self._sel():
            clipboard.set(self.selected_text())
            self.delete_selection()
            ui.toast("cortado")

    # ---- find and replace ----
    def ask_find(self):
        ui.ask("Buscar", "Texto a buscar:", getattr(self, "_find", ""), self._do_find)

    def _do_find(self, q):
        self._find = q or ""
        self.find_next()

    def _matches(self, q):
        q = q.lower()
        out = []
        for i, par in enumerate(self.pars):
            t = par["text"].lower()
            j = t.find(q)
            while j >= 0:
                out.append((i, j))
                j = t.find(q, j + max(1, len(q)))
        return out

    def find_next(self):
        q = getattr(self, "_find", "")
        if not q:
            self.ask_find()
            return
        hits = self._matches(q)
        if not hits:
            _sfx("error")
            ui.toast('no se encontro "%s"' % q)
            return
        cur = (self.p, self.col)
        nxt = [h for h in hits if h >= cur and h != (self.p, self.col - len(q))]
        i, j = nxt[0] if nxt else hits[0]
        self.p, self.col = i, j + len(q)
        self.anchor = (i, j)                    # the match is selected: typing replaces it
        self._burst_kind = None
        self._ensure_cursor_visible()
        ui.toast('"%s": %d de %d' % (q, hits.index((i, j)) + 1, len(hits)))

    def ask_replace(self):
        def with_find(q):
            if not q:
                return
            self._find = q

            def with_repl(r):
                n = 0
                low = q.lower()
                for par in self.pars:
                    t = par["text"]
                    if low not in t.lower():
                        continue
                    if n == 0:
                        self._push_undo()
                        self.anchor = None
                    out, k, tl = [], 0, t.lower()
                    j = tl.find(low)
                    while j >= 0:
                        out.append(t[k:j])
                        out.append(r)
                        k = j + len(q)
                        n += 1
                        j = tl.find(low, k)
                    out.append(t[k:])
                    par["text"] = "".join(out)
                if not n:
                    _sfx("error")
                    ui.toast('no se encontro "%s"' % q)
                    return
                self.col = min(self.col, len(self.cur()["text"]))
                self._invalidate_layout()
                self.touch()
                ui.toast("%d reemplazos" % n)
            ui.ask("Reemplazar", 'Reemplazar todas las veces "%s" por:' % q[:40], "", with_repl)
        ui.ask("Reemplazar", "Texto a buscar:", getattr(self, "_find", ""), with_find)

    def insert_date(self):
        import time
        t = time.localtime()
        self.insert("%02d/%02d/%04d %02d:%02d" % (t[2], t[1], t[0], t[3], t[4]))

    def show_counts(self):
        text = self.plain()
        words = len(text.split())
        ui.toast("%d palabras, %d caracteres, %d parrafos" % (words, len(text) - 2 * (len(self.pars) - 1),
                                                                len(self.pars)))

    # ---- files ----
    def new(self):
        if self.modified and not getattr(self, "_discard", False):
            def answer(ok):
                if ok:
                    self._discard = True
                    self.new()
                    self._discard = False
            ui.confirm("Documento nuevo", "Hay cambios sin guardar. Descartarlos?", answer)
            return
        self.path = None
        self.pars = [new_par()]
        self.p = self.col = 0
        self.anchor = None
        self.scroll = self.target_scroll = 0.0
        self.modified = False
        self._undo.clear()
        self._redo.clear()
        self._burst_kind = None
        self._invalidate_layout()
        self.update_title()

    def update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "Documento"
        self.win.set_title(("*" if self.modified else "") + name + " - Escritor")

    def html(self):
        out = ["<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>%s</title></head><body>" %
               _esc(self.pars[0]["text"] if self.pars else "")]
        for par in self.pars:
            tag = {"titulo": "h1", "subtitulo": "h2"}.get(par["style"], "p")
            ci = par.get("color", 0)
            col = COLORS[ci] if 0 <= ci < len(COLORS) else COLORS[0]
            css = "text-align:%s;color:#%02x%02x%02x" % ((par["align"],) + col)
            if par["bold"] and tag == "p":
                css += ";font-weight:bold"
            out.append('<%s style="%s">%s</%s>' % (tag, css, _esc(par["text"]), tag))
        return "\n".join(out) + "\n</body></html>\n"

    # ---- files: .docx like Word, and .pdf, .html, .txt ----
    def office_pars(self):
        """The paragraphs with real colours, as office/word.py wants them."""
        out = []
        for par in self.pars:
            ci = par.get("color", 0)
            col = COLORS[ci] if 0 <= ci < len(COLORS) else COLORS[0]
            out.append(dict(par, color=col))
        return out

    def write(self, path):
        from office import word, files
        kind = files.ext(path)
        title = path.rsplit("/", 1)[-1]
        if kind == "docx":
            data = word.to_docx(self.office_pars(), title)
        elif kind == "pdf":
            data = word.to_pdf(self.office_pars(), title)
        elif kind == "txt":
            data = word.to_text(self.pars)
        else:
            data = self.html()
        files.write(path, data)

    def save(self):
        if not self.path:
            return self.ask_save()
        try:
            self.write(self.path)
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo guardar: %s" % e)
            return
        _sfx("click")
        self.modified = False
        self.update_title()
        ui.toast("guardado: " + self.path)

    def ask_save(self):
        def chosen(p):
            from office import files
            if files.ext(p) not in ("docx", "pdf", "html", "htm", "txt"):
                p = files.with_ext(p, "docx")
            self.path = p
            self.save()
        ui.ask("Guardar como", "Ruta (.docx, .pdf, .html o .txt):", self.path or "/disk/Documentos/documento.docx",
               chosen)

    def export(self, kind):
        from office import files
        path = files.with_ext(self.path or "/disk/Documentos/documento", kind)
        try:
            self.write(path)
            _sfx("click")
            ui.toast("exportado: " + path)
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo exportar: %s" % e)

    def ask_open(self):
        ui.ask("Abrir", "Ruta del documento:", self.path or "/disk/Documentos/", self.open)

    def open(self, path):
        from office import files
        if files.ext(path) == "docx":
            try:
                from office import word
                pars = word.from_docx(files.read(path))
            except (OSError, ValueError) as e:
                _sfx("error")
                ui.toast("no se pudo abrir: %s" % e)
                return
            for par in pars:
                rgb = par["color"]
                par["color"] = min(range(len(COLORS)), key=lambda i: sum((a - b) ** 2 for a, b in zip(COLORS[i], rgb)))
            self.pars = pars or [new_par()]
            self.path, self.p, self.col, self.modified = path, 0, 0, False
            self.anchor = None
            self.scroll = self.target_scroll = 0.0
            self._undo.clear()
            self._redo.clear()
            self._burst_kind = None
            self._invalidate_layout()
            self.update_title()
            return
        try:
            with open(path) as f:
                text = f.read()
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo abrir: %s" % e)
            return
        pars = []
        if path.endswith((".html", ".htm")):
            from browser import html
            doc = html.parse(text)
            for node in doc.iter():
                if node.tag in ("h1", "h2", "h3", "p", "li"):
                    par = new_par(" ".join(node.text_content().split()),
                                  {"h1": "titulo", "h2": "subtitulo", "h3": "subtitulo"}.get(node.tag, "normal"))
                    style = node.attrs.get("style", "").lower()
                    for a in ("center", "right"):
                        if "text-align:" + a in style.replace(" ", ""):
                            par["align"] = a
                    par["bold"] = "bold" in style
                    for i, c in enumerate(COLORS):
                        if "#%02x%02x%02x" % c in style:
                            par["color"] = i
                    pars.append(par)
        else:
            pars = [new_par(p) for p in text.replace("\r\n", "\n").split("\n")]
        self.pars = pars or [new_par()]
        self.path, self.p, self.col, self.modified = path, 0, 0, False
        self.anchor = None
        self.scroll = self.target_scroll = 0.0
        self._undo.clear()
        self._redo.clear()
        self._burst_kind = None
        self._invalidate_layout()
        self.update_title()

    def print(self):
        from pyos import printing
        name = self.path.rsplit("/", 1)[-1] if self.path else "Documento"
        _sfx("click")
        printing.print_from_app("\n\n".join(par["text"] for par in self.pars), name)

    def preview(self):
        if not self.path:
            ui.toast("guarda el documento primero")
            return
        from office import files
        page = files.with_ext(self.path, "html")
        try:
            self.write(page)
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo exportar vista previa: %s" % e)
            return
        _sfx("click")
        from desktop import wm
        wm.wm.launch("browser", "file://" + page)

    # ---- layout & caching ----
    def font(self, par):
        size, bold = STYLES.get(par.get("style", "normal"), STYLES["normal"])
        return ui.font(size, bold or bool(par.get("bold")))

    def _invalidate_layout(self):
        self._layout_snap = None

    def _wrap_width(self):
        vp = self._viewport_rect()
        return max(120, vp.w - 2 * TEXT_PAD_X)

    def _wrapped_lines(self, par, width):
        text = par["text"]
        if not text:
            return [""]
        style = par.get("style", "normal")
        bold = bool(par.get("bold"))
        key = (text, style, bold, width, ui.SCALE)
        lines = self._wrap_cache.get(key)
        if lines is None:
            if len(self._wrap_cache) > 256:
                self._wrap_cache.clear()
            lines = ui.wrap(text, width, self.font(par))
            self._wrap_cache[key] = lines
        return lines

    def layout(self):
        """[(paragraph index, start, line text, x, y, font)] for the whole document."""
        width = self._wrap_width()
        snap = (width, ui.SCALE, tuple(
            (p["text"], p["style"], bool(p["bold"]), p["align"]) for p in self.pars
        ))
        if snap == self._layout_snap:
            return self._layout_rows, self._layout_total

        out = []
        y = 0
        words = 0
        chars = 0
        for i, par in enumerate(self.pars):
            f = self.font(par)
            lines = self._wrapped_lines(par, width)
            fh = f.get_height()
            align = par.get("align", "left")
            text = par["text"]
            words += len(text.split()) if text else 0
            chars += len(text)
            start = 0
            for line in lines:
                lw = ui.width(line, f)
                if align == "center":
                    x = TEXT_PAD_X + (width - lw) // 2
                elif align == "right":
                    x = TEXT_PAD_X + width - lw
                else:
                    x = TEXT_PAD_X
                out.append((i, start, line, x, y, f))
                start += len(line) + 1
                y += fh + 4
            y += 10 if par.get("style", "normal") == "normal" else 14

        self._layout_snap = snap
        self._layout_rows = out
        self._layout_total = y
        self._word_count = words
        self._char_count = chars
        return out, y

    def cursor_xy(self, rows):
        self._clamp_cursor()
        for k, (i, start, line, x, y, f) in enumerate(rows):
            nxt = rows[k + 1] if k + 1 < len(rows) else None
            last_of_par = nxt is None or nxt[0] != i
            if i == self.p and start <= self.col and (self.col <= start + len(line) or last_of_par):
                prefix = line[:max(0, self.col - start)]
                return x + ui.width(prefix, f), y, f.get_height()
        return TEXT_PAD_X, 0, 16

    def _max_scroll(self, total=None, vp=None):
        vp = vp or self._viewport_rect()
        if total is None:
            _, total = self.layout()
        view_h = max(20, vp.h - 2 * TEXT_PAD_Y)
        return max(0, total - view_h)

    def _clamp_scroll(self):
        ms = self._max_scroll()
        self.target_scroll = max(0.0, min(float(ms), self.target_scroll))
        self.scroll = max(0.0, min(float(ms), self.scroll))

    def _ensure_cursor_visible(self):
        rows, total = self.layout()
        vp = self._viewport_rect()
        view_h = max(20, vp.h - 2 * TEXT_PAD_Y)
        _, cy, ch = self.cursor_xy(rows)
        if cy + ch > self.target_scroll + view_h:
            self.target_scroll = float(cy + ch - view_h)
        elif cy < self.target_scroll:
            self.target_scroll = float(cy)
        self._clamp_scroll()

    def _scrollbar_geom(self, total, vp):
        view_h = max(20, vp.h - 2 * TEXT_PAD_Y)
        if total <= view_h:
            return None
        track = pygame.Rect(vp.right - 9, vp.y + 6, 5, max(20, vp.h - 12))
        thumb_h = max(24, int(track.h * view_h / total))
        ms = max(1, total - view_h)
        ratio = min(1.0, max(0.0, self.scroll / ms))
        thumb_y = track.y + int((track.h - thumb_h) * ratio)
        thumb = pygame.Rect(track.x, thumb_y, track.w, thumb_h)
        return track, thumb, ms

    def _scroll_from_y(self, y, total, vp):
        geom = self._scrollbar_geom(total, vp)
        if not geom:
            return
        track, thumb, ms = geom
        span = max(1, track.h - thumb.h)
        frac = max(0.0, min(1.0, (y - track.y - thumb.h // 2) / span))
        self.target_scroll = self.scroll = frac * ms

    # ---- tick ----
    def tick(self, now_ms):
        diff = self.target_scroll - self.scroll
        if abs(diff) <= 0.6:
            if self.scroll != self.target_scroll:
                self.scroll = self.target_scroll
                return True
            return False
        self.scroll += diff * 0.35
        return True

    # ---- drawing ----
    def _desk_color(self):
        mode = getattr(T, "mode", "claro")
        if mode == "contraste":
            return T.WIN_BG
        if mode == "oscuro":
            return (21, 23, 30)
        return (232, 236, 244)

    def draw(self, surf):
        self._sync_size()
        surf.fill(self._desk_color())

        # Document paper sheet
        page = self._paper_rect()
        vp = self._viewport_rect(page)
        mode = getattr(T, "mode", "claro")
        if mode != "contraste":
            sh_col = (12, 14, 20) if mode == "oscuro" else (210, 216, 228)
            pygame.draw.rect(surf, sh_col, (page.x + 2, page.y + 3, page.w, page.h), 0, 8)
        border_col = T.FIELD_BORDER if mode != "claro" else (206, 212, 224)
        ui.box(surf, page, (255, 255, 255), border_col, 8)

        rows, total = self.layout()
        self._clamp_scroll()
        cx, cy, ch = self.cursor_xy(rows)

        if self._page_surf is None or self._page_surf.get_size() != vp.size:
            self._page_surf = pygame.Surface(vp.size)
        ps = self._page_surf
        ps.fill((255, 255, 255))

        scroll_i = int(round(self.scroll))
        oy = TEXT_PAD_Y - scroll_i
        view_h = vp.h

        # Selection behind the text
        sel = self._sel()
        if sel:
            for k, (i, start, line, x, y, f) in enumerate(rows):
                ly = oy + y
                fh = f.get_height()
                if i < sel[0][0] or i > sel[1][0] or ly + fh < 0 or ly >= view_h:
                    continue
                nxt = rows[k + 1] if k + 1 < len(rows) else None
                last = nxt is None or nxt[0] != i
                text = self.pars[i]["text"]
                sp = textsel.span(start, len(text) if last else nxt[1], sel, i, len(text), last)
                if sp:
                    s0, s1, brk = sp
                    a = max(0, min(len(line), s0 - start))
                    b = max(0, min(len(line), s1 - start))
                    if not last and s1 > start + len(line):
                        brk = True              # the space where the line wraps
                    x0 = x + ui.width(line[:a], f)
                    x1 = x + ui.width(line[:b], f) + (6 if brk else 0)
                    if x1 > x0:
                        pygame.draw.rect(ps, SEL_COLOR, (x0, ly, x1 - x0, fh + 2))

        # Subtle active-paragraph indicator in left margin
        cur_top, cur_bot = None, None
        for i, start, line, x, y, f in rows:
            ly = oy + y
            fh = f.get_height()
            if i == self.p:
                if cur_top is None:
                    cur_top = ly
                cur_bot = ly + fh
            if ly + fh >= 0 and ly < view_h:
                ci = self.pars[i].get("color", 0)
                col = COLORS[ci] if 0 <= ci < len(COLORS) else COLORS[0]
                ui.text(ps, line, x, ly, col, f)

        if cur_top is not None and cur_bot >= 0 and cur_top < view_h:
            pygame.draw.rect(ps, T.SELECT, (10, cur_top + 2, 3, max(10, cur_bot - cur_top - 4)), 0, 2)

        # Crisp text cursor
        cy_s = oy + cy
        if cy_s + ch >= 0 and cy_s < view_h:
            pygame.draw.line(ps, T.ACCENT, (cx, cy_s), (cx, cy_s + ch), 2)

        surf.blit(ps, vp.topleft)

        # Pill scrollbar when document overflows viewport
        sb = self._scrollbar_geom(total, vp)
        if sb:
            track, thumb, _ = sb
            if self._sb_hover or self._sb_drag:
                pygame.draw.rect(surf, (236, 240, 246), track, 0, 3)
            sb_col = T.ACCENT if self._sb_drag else ((120, 128, 144) if self._sb_hover else (172, 178, 190))
            pygame.draw.rect(surf, sb_col, thumb, 0, 3)

        # Liquid Glass toolbar & MenuBar (drawn after paper so menus/rims sit cleanly on top)
        tb = glass.panel(self.win.w, TOOL_H - MENU_H, radius=0, alpha=210)
        surf.blit(tb, (0, MENU_H))
        pygame.draw.line(surf, T.DIVIDER, (0, TOOL_H - 1), (self.win.w, TOOL_H - 1))
        for dx in self._dividers:
            pygame.draw.line(surf, T.DIVIDER, (dx, 39), (dx, 65))
        self.form.draw(surf)

        cur_color = self.cur().get("color", 0)
        for i, c in enumerate(COLORS):
            r = pygame.Rect(self.swatch_x + i * 26, self.swatch_y, 22, 22)
            if i == cur_color:
                pygame.draw.rect(surf, T.ACCENT, r.inflate(4, 4), 0, 13)
                pygame.draw.rect(surf, (255, 255, 255), r.inflate(1, 1), 0, 11)
            pygame.draw.rect(surf, c, r, 0, 11)
            if i == cur_color:
                pygame.draw.rect(surf, (255, 255, 255), r.inflate(-10, -10), 0, 6)

        self.menu.rect.w = self.win.w
        self.menu.draw(surf)

        # Liquid Glass status bar
        sy = self.win.h - STATUS_H
        sb_panel = glass.panel(self.win.w, STATUS_H, radius=0, alpha=210)
        surf.blit(sb_panel, (0, sy))
        pygame.draw.line(surf, T.DIVIDER, (0, sy), (self.win.w, sy))

        sf = ui.font(12)
        par = self.cur()
        style = {"titulo": "Titulo", "subtitulo": "Subtitulo", "normal": "Normal"}.get(par["style"], "Normal")
        align = {"left": "Izq.", "center": "Centro", "right": "Der."}.get(par["align"], "Izq.")
        left_txt = "%d palabras  ·  %d caracteres  ·  Parrafo %d/%d  ·  %s%s  ·  %s" % (
            self._word_count, self._char_count, self.p + 1, len(self.pars),
            style, ", Negrita" if par["bold"] else "", align,
        )
        if sel:
            left_txt = "%d caracteres seleccionados  ·  " % len(self.selected_text()) + left_txt
        right_txt = ("* Sin guardar" if self.modified else "Guardado") if self.path else ("* Borrador" if self.modified else "Nuevo")
        rw = ui.width(right_txt, sf) + 18
        ty = sy + (STATUS_H - sf.get_height()) // 2
        ui.text(surf, left_txt, 12, ty, T.MUTED, sf, max_w=max(60, self.win.w - rw - 20))
        ui.text(surf, right_txt, self.win.w - rw + 6, ty, T.ACCENT if self.modified else T.MUTED, sf)

    # ---- events ----
    def _move_vertical(self, step):
        rows, _ = self.layout()
        cx, _, _ = self.cursor_xy(rows)
        cur_k = 0
        for k, (i, start, line, x, y, f) in enumerate(rows):
            nxt = rows[k + 1] if k + 1 < len(rows) else None
            last_of_par = nxt is None or nxt[0] != i
            if i == self.p and start <= self.col and (self.col <= start + len(line) or last_of_par):
                cur_k = k
                break
        nk = max(0, min(len(rows) - 1, cur_k + step))
        i, start, line, x, _, f = rows[nk]
        k = 0
        while k < len(line):
            w0 = ui.width(line[:k], f)
            w1 = ui.width(line[:k + 1], f)
            if (w0 + w1) // 2 >= cx - x:
                break
            k += 1
        self.p, self.col = i, min(start + k, len(self.pars[i]["text"]))
        self._ensure_cursor_visible()

    def _hit(self, pos):
        """The (paragraph, col) under a point of the window, or None."""
        rows, _ = self.layout()
        if not rows:
            return None
        vp = self._viewport_rect()
        y = pos[1] - (vp.y + TEXT_PAD_Y) + int(round(self.scroll))
        best = rows[0]
        for row in rows:
            if row[4] <= y:
                best = row
        i, start, line, x, _, f = best
        k = 0
        while k < len(line):
            w0 = ui.width(line[:k], f)
            w1 = ui.width(line[:k + 1], f)
            if (w0 + w1) // 2 >= pos[0] - vp.x - x:
                break
            k += 1
        return i, min(start + k, len(self.pars[i]["text"]))

    def event(self, ev, pos):
        if self.menu.event(ev, pos):
            return True

        # Selecting text with the mouse held down
        if self._mouse_sel:
            if ev.type == pygame.MOUSEMOTION and pos:
                vp = self._viewport_rect()
                if pos[1] < vp.y:
                    self.target_scroll = max(0.0, self.target_scroll - 18)
                elif pos[1] >= vp.bottom:
                    self.target_scroll = min(float(self._max_scroll(vp=vp)), self.target_scroll + 18)
                cell = self._hit(pos)
                if cell and cell != (self.p, self.col):
                    self.p, self.col = cell
                return True
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._mouse_sel = False
                if self.anchor == (self.p, self.col):
                    self.anchor = None
                return True

        if ev.type == pygame.MOUSEMOTION:
            used = self.form.event(ev, pos)
            vp = self._viewport_rect()
            _, total = self.layout()
            if self._sb_drag:
                if pos:
                    self._scroll_from_y(pos[1], total, vp)
                return True
            geom = self._scrollbar_geom(total, vp)
            nh = bool(geom and pos and geom[0].inflate(10, 0).collidepoint(pos))
            if nh != self._sb_hover:
                self._sb_hover = nh
                used = True
            return used

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self._sb_drag:
                self._sb_drag = False
                return True
            if self.form.event(ev, pos):
                return True

        if pos and pos[1] < TOOL_H and self.form.event(ev, pos):
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN and pos and pos[1] < TOOL_H and ev.button == 1:
            for i in range(len(COLORS)):
                if pygame.Rect(self.swatch_x + i * 26 - 2, self.swatch_y - 2, 26, 26).collidepoint(pos):
                    _sfx("click")
                    self.set("color", i)
                    return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            page = self._paper_rect()
            vp = self._viewport_rect(page)
            rows, total = self.layout()
            if ev.button in (4, 5):
                step = -48 if ev.button == 4 else 48
                ms = self._max_scroll(total, vp)
                self.target_scroll = max(0.0, min(float(ms), self.target_scroll + step))
                return True

            if ev.button == 1:
                geom = self._scrollbar_geom(total, vp)
                if geom and geom[0].inflate(10, 0).collidepoint(pos):
                    self._sb_drag = True
                    self._scroll_from_y(pos[1], total, vp)
                    return True

                if page.collidepoint(pos):
                    cell = self._hit(pos)
                    if cell:
                        if ui.shift(ev):
                            if self.anchor is None:
                                self.anchor = (self.p, self.col)
                            self.p, self.col = cell
                        else:
                            clicks = self._clicks.click(cell)
                            self.p, self.col = cell
                            self.anchor = None
                            text = self.pars[self.p]["text"]
                            if clicks == 2:
                                a, b = textsel.word(text, self.col)
                                if b > a:
                                    self.anchor, self.col = (self.p, a), b
                            elif clicks == 3:
                                self.anchor, self.col = (self.p, 0), len(text)
                            else:
                                self.anchor = cell
                                self._mouse_sel = True
                        self._burst_kind = None
                    return True

        if ev.type != pygame.KEYDOWN:
            return False

        k, c, sh = ev.key, ui.ctrl(ev), ui.shift(ev)
        if k in _MOVE_KEYS:
            if sh:
                if self.anchor is None:
                    self.anchor = (self.p, self.col)
            else:
                sel = self._sel()
                self.anchor = None
                if sel and k in (pygame.K_LEFT, pygame.K_RIGHT) and not c:
                    self.p, self.col = sel[0] if k == pygame.K_LEFT else sel[1]
                    self._burst_kind = None
                    self._ensure_cursor_visible()
                    return True      # an arrow drops the selection at its edge
        par = self.cur()
        text = par["text"]

        if c and k == pygame.K_z:
            if sh:
                self.redo()
            else:
                self.undo()
        elif c and k == pygame.K_y:
            self.redo()
        elif c and k == pygame.K_s:
            if sh:
                self.ask_save()
            else:
                self.save()
        elif c and k == pygame.K_o:
            self.ask_open()
        elif c and k == pygame.K_n:
            self.new()
        elif c and k == pygame.K_f:
            self.ask_find()
        elif c and k == pygame.K_h:
            self.ask_replace()
        elif k == pygame.K_F3:
            self.find_next()
        elif k == pygame.K_F5:
            self.insert_date()
        elif c and k == pygame.K_b:
            self.toggle_bold()
        elif c and k == pygame.K_v:
            self.paste()
        elif c and k == pygame.K_c:
            self.copy()
        elif c and k == pygame.K_x:
            self.cut()
        elif c and k == pygame.K_a:
            self.select_all()
        elif c and k == pygame.K_1:
            self.set("style", "titulo")
        elif c and k == pygame.K_2:
            self.set("style", "subtitulo")
        elif c and k == pygame.K_3:
            self.set("style", "normal")
        elif c and k == pygame.K_l:
            self.set("align", "left")
        elif c and k == pygame.K_e:
            self.set("align", "center")
        elif c and k == pygame.K_r:
            self.set("align", "right")
        elif c and k == pygame.K_HOME:
            self.p, self.col = 0, 0
            self._burst_kind = None
            self._ensure_cursor_visible()
        elif c and k == pygame.K_END:
            self.p = len(self.pars) - 1
            self.col = len(self.pars[self.p]["text"])
            self._burst_kind = None
            self._ensure_cursor_visible()
        elif k == pygame.K_RETURN:
            self.split()
        elif k in (pygame.K_BACKSPACE, pygame.K_DELETE) and self.delete_selection():
            pass
        elif k == pygame.K_BACKSPACE:
            if self.col:
                self._push_undo("bs")
                par["text"] = text[:self.col - 1] + text[self.col:]
                self.col -= 1
                self._invalidate_layout()
                self.touch()
            elif self.p:
                self._push_undo()
                self.p -= 1
                self.col = len(self.cur()["text"])
                self.cur()["text"] += self.pars.pop(self.p + 1)["text"]
                self._invalidate_layout()
                self.touch()
            self._ensure_cursor_visible()
        elif k == pygame.K_DELETE:
            if self.col < len(text):
                self._push_undo("del")
                par["text"] = text[:self.col] + text[self.col + 1:]
                self._invalidate_layout()
                self.touch()
            elif self.p + 1 < len(self.pars):
                self._push_undo()
                par["text"] += self.pars.pop(self.p + 1)["text"]
                self._invalidate_layout()
                self.touch()
            self._ensure_cursor_visible()
        elif k == pygame.K_LEFT:
            self._burst_kind = None
            if self.col:
                self.col -= 1
            elif self.p:
                self.p -= 1
                self.col = len(self.cur()["text"])
            self._ensure_cursor_visible()
        elif k == pygame.K_RIGHT:
            self._burst_kind = None
            if self.col < len(text):
                self.col += 1
            elif self.p + 1 < len(self.pars):
                self.p, self.col = self.p + 1, 0
            self._ensure_cursor_visible()
        elif k == pygame.K_UP:
            self._burst_kind = None
            self._move_vertical(-1)
        elif k == pygame.K_DOWN:
            self._burst_kind = None
            self._move_vertical(1)
        elif k == pygame.K_PAGEUP:
            self._burst_kind = None
            self._move_vertical(-10)
        elif k == pygame.K_PAGEDOWN:
            self._burst_kind = None
            self._move_vertical(10)
        elif k == pygame.K_HOME:
            self._burst_kind = None
            self.col = 0
            self._ensure_cursor_visible()
        elif k == pygame.K_END:
            self._burst_kind = None
            self.col = len(text)
            self._ensure_cursor_visible()
        elif ui.is_text_key(ev):
            self.insert(ev.unicode)
        else:
            return False
        return True

    def close(self):
        if self.modified and self.path:
            self.save()
        if self.modified and not getattr(self, "_force_close", False):
            from desktop import wm

            def answer(discard):
                if discard:
                    self._force_close = True
                    wm.wm.close(self.win)
            ui.confirm("Documento sin guardar", "El documento nuevo no se ha guardado. Cerrar sin guardar?", answer)
            return False
        return True


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
