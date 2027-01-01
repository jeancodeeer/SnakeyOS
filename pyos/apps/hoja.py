# pyos-app
# name: Hoja de cálculo
# icon: sheet
# mode: window
#
# A spreadsheet like Excel or Calc: formulas (office/calc.py), ranges,
# copy and fill with relative references, formats, column widths, frozen
# rows, sort, filter, charts, several sheets, undo. It opens and saves
# .xlsx and .csv and exports to PDF.
import time
import pygame
from desktop import theme as T, ui, clipboard
from desktop.wm import App as Base
from office import files, shell, excel, calc, fonts
from office.shell import ToolButton, sfx

COLS, ROWS = 26, 200
CW, RH, ROW_W = 96, 24, 46
TB_H, FB_H, TAB_H, ST_H = 38, 34, 26, 22
FOLDER = "/disk/Documentos"
TEXT_COLORS = (None, (200, 30, 30), (230, 120, 20), (30, 140, 60), (30, 90, 200), (140, 50, 170), (110, 116, 130),
               (255, 255, 255))
FILLS = (None, (255, 242, 150), (200, 240, 200), (200, 228, 255), (245, 205, 235), (255, 215, 180), (222, 226, 236),
         (40, 70, 130))
FORMATS = (("General", None), ("Entero", "int"), ("2 decimales", "dec"), ("1.234,56", "thousands"),
           ("Moneda €", "money"), ("Porcentaje", "percent"), ("Fecha", "date"))
SERIES = ((66, 118, 220), (240, 140, 50), (80, 170, 90), (200, 70, 80), (140, 100, 200), (60, 170, 180),
          (220, 180, 50), (150, 150, 160))


class App(Base):
    title = "Hoja de cálculo"
    size = (900, 620)

    def __init__(self, win, path=None):
        Base.__init__(self, win)
        self.book = calc.Book()
        self.path = None
        self.tab = 0
        self.cur = (0, 0)                 # the active cell
        self.anchor = (0, 0)              # the other corner of the selection
        self.scroll_c = self.scroll_r = 0
        self.editing = None               # the text being typed
        self.caret = 0
        self.full_edit = False            # F2 or double click: arrows move inside the text
        self.changes = self.saved = self.backed = 0
        self.backup_at = 0
        self.undo_steps, self.redo_steps = [], []
        self.clip = None                  # (text, origin, cells, formats, cut)
        self.drag = None
        self.popup = None                 # ("fg" | "bg") colour choice
        self.chart = None                 # "bar" | "line" | "pie"
        self.last_click = (0, None)
        self.closing = False
        self.hint = ""
        self.backup, orphan = shell.recovery_slot("hoja", "xlsx")
        self.build()
        if path:
            self.load(path)
        elif orphan:
            ui.confirm("Recuperar hoja", "Hay una hoja que no se llegó a guardar. ¿Abrirla?",
                       lambda yes: self.recover(orphan, yes))
        self.update_title()

    @property
    def sheet(self):
        return self.book.sheets[self.tab]

    @property
    def cells(self):
        return self.sheet.cells

    @property
    def modified(self):
        return self.changes != self.saved

    def value(self, c, r):
        return self.book.value(c, r, self.tab)

    # ---- toolbar ----
    def build(self):
        self.bar = ui.Form()
        x = 6

        def add(w, fn, **kw):
            nonlocal x
            b = self.bar.add(ToolButton((x, 5, w, 28), fn, **kw))
            x += w + 2
            return b

        add(28, self.new, icon_name="new", hint="Nuevo (Ctrl+N)")
        add(28, self.ask_open, icon_name="open", hint="Abrir (Ctrl+O)")
        add(28, self.save, icon_name="save", hint="Guardar (Ctrl+S)")
        add(36, self.export_pdf, label="PDF", hint="Exportar a PDF")
        x += 8
        add(28, self.undo, icon_name="undo", hint="Deshacer (Ctrl+Z)")
        add(28, self.redo, icon_name="redo", hint="Rehacer (Ctrl+Y)")
        x += 8
        add(26, lambda: self.toggle("b"), label="N", style="B", hint="Negrita (Ctrl+B)",
            active=lambda: self.fmt().get("b"))
        add(26, lambda: self.toggle("i"), label="I", style="I", hint="Cursiva (Ctrl+I)",
            active=lambda: self.fmt().get("i"))
        add(26, lambda: self.open_popup("fg"), label="A", style="B", hint="Color del texto",
            swatch=lambda: self.fmt().get("fg") or T.TEXT)
        add(26, lambda: self.open_popup("bg"), label="ab", hint="Color de relleno",
            swatch=lambda: self.fmt().get("bg"))
        for al, name, hint in (("l", "left", "Izquierda"), ("c", "center", "Centrar"), ("r", "right", "Derecha")):
            add(28, lambda a=al: self.set_fmt("al", a), icon_name=name, hint=hint,
                active=lambda a=al: self.fmt().get("al") == a)
        self.format_button = add(64, self.format_menu, label="123", hint="Formato de número")
        x += 8
        add(28, self.autosum, icon_name="sum", hint="Autosuma")
        add(34, lambda: self.sort(False), label="A-Z", hint="Ordenar de menor a mayor por la columna activa")
        add(34, lambda: self.sort(True), label="Z-A", hint="Ordenar de mayor a menor por la columna activa")
        self.filter_button = add(48, self.filter_menu, label="Filtro", hint="Mostrar solo algunas filas",
                                 active=lambda: bool(self.sheet.hidden))
        self.chart_button = add(56, self.chart_menu, label="Gráfico", hint="Gráfico de la selección")

    # ---- the selection ----
    def rect_sel(self):
        (a, b), (c, d) = self.cur, self.anchor
        return min(a, c), min(b, d), max(a, c), max(b, d)

    def chosen(self):
        c0, r0, c1, r1 = self.rect_sel()
        return [(c, r) for r in range(r0, r1 + 1) if r not in self.sheet.hidden for c in range(c0, c1 + 1)]

    def select(self, c, r, extend=False):
        self.cur = (max(0, min(c, 199)), max(0, min(r, 9999)))
        if not extend:
            self.anchor = self.cur
        self.show_cell()
        self.win.dirty = True

    def move(self, dc, dr, extend=False):
        c, r = self.cur
        r2 = r + dr
        while dr and r2 in self.sheet.hidden:
            r2 += 1 if dr > 0 else -1
        self.select(c + dc, r2 if r2 >= 0 else r, extend)

    # ---- geometry ----
    def grid(self):
        top = TB_H + FB_H
        return pygame.Rect(0, top, self.win.w, max(2 * RH, self.win.h - top - TAB_H - ST_H))

    def width(self, c):
        return self.sheet.widths.get(c, CW)

    def columns(self):
        """[(column, x, width)] on the screen."""
        out, x, c = [], ROW_W, self.scroll_c
        while x < self.win.w and c < 200:
            w = self.width(c)
            out.append((c, x, w))
            x += w
            c += 1
        return out

    def rows(self):
        """[(row, y)] on the screen: the frozen ones first."""
        g = self.grid()
        out, y = [], g.y + RH
        freeze = self.sheet.freeze
        for r in range(freeze):
            out.append((r, y))
            y += RH
        r = max(freeze, self.scroll_r)
        while y < g.bottom and r < 10000:
            if r not in self.sheet.hidden:
                out.append((r, y))
                y += RH
            r += 1
        return out

    def show_cell(self):
        c, r = self.cur
        if c < self.scroll_c:
            self.scroll_c = c
        else:
            while self.scroll_c < c and ROW_W + sum(self.width(k) for k in range(self.scroll_c, c + 1)) > self.win.w:
                self.scroll_c += 1
        freeze = self.sheet.freeze
        if r >= freeze:
            fit = max(1, (self.grid().h - RH) // RH - freeze)
            top = max(self.scroll_r, freeze)
            if r < top:
                self.scroll_r = r
            else:
                shown, k = 0, r
                while k >= top and shown < fit:
                    shown += k not in self.sheet.hidden
                    k -= 1
                if k >= top:
                    self.scroll_r = k + 1

    def cell_at(self, pos):
        c = r = None
        for col, x, w in self.columns():
            if x <= pos[0] < x + w:
                c = col
        for row, y in self.rows():
            if y <= pos[1] < y + RH:
                r = row
        return c, r

    def cell_rect(self, c, r):
        x = next((x for col, x, w in self.columns() if col == c), None)
        y = next((y for row, y in self.rows() if row == r), None)
        return None if x is None or y is None else pygame.Rect(x, y, self.width(c), RH)

    # ---- changes and undo ----
    def step(self):
        self.undo_steps.append((self.tab, [s.copy() for s in self.book.sheets]))
        if len(self.undo_steps) > 60:
            del self.undo_steps[0]
        self.redo_steps = []

    def changed(self):
        self.changes += 1
        self.book.dirty()
        self.update_title()
        self.win.dirty = True

    def history(self, source, target):
        self.editing = None
        if not source:
            return
        target.append((self.tab, [s.copy() for s in self.book.sheets]))
        self.tab, self.book.sheets = source.pop()
        self.changed()

    def undo(self):
        self.history(self.undo_steps, self.redo_steps)

    def redo(self):
        self.history(self.redo_steps, self.undo_steps)

    def put(self, p, raw):
        if raw:
            self.cells[p] = raw
        else:
            self.cells.pop(p, None)

    def set_cell(self, c, r, raw):
        if raw != self.cells.get((c, r), ""):
            self.step()
            self.put((c, r), raw)
            self.changed()

    def commit(self):
        if self.editing is None:
            return
        raw, self.editing = self.editing, None
        if raw.startswith("="):                      # close what was left open
            raw += ")" * max(0, raw.count("(") - raw.count(")"))
        self.set_cell(self.cur[0], self.cur[1], raw)
        self.win.dirty = True

    def edit(self, text=None, full=False):
        c, r = self.cur
        self.anchor = self.cur
        self.editing = self.cells.get((c, r), "") if text is None else text
        self.caret = len(self.editing)
        self.full_edit = full
        self.win.dirty = True

    def fmt(self):
        return self.sheet.fmt.get(self.cur) or {}

    def set_fmt(self, key, value):
        self.commit()
        self.step()
        for p in self.chosen():
            f = dict(self.sheet.fmt.get(p) or {})
            if value:
                f[key] = value
            else:
                f.pop(key, None)
            if f:
                self.sheet.fmt[p] = f
            else:
                self.sheet.fmt.pop(p, None)
        self.changed()

    def toggle(self, key):
        self.set_fmt(key, not self.fmt().get(key))

    def clear(self):
        self.step()
        for p in self.chosen():
            self.cells.pop(p, None)
        self.changed()

    # -- copy, paste, fill --
    def copy(self, cut=False):
        c0, r0, c1, r1 = self.rect_sel()
        rows = [r for r in range(r0, r1 + 1) if r not in self.sheet.hidden]
        lines = []
        for r in rows:
            lines.append("\t".join([calc.show(self.value(c, r), self.sheet.fmt.get((c, r))) for c in range(c0, c1 + 1)]))
        text = "\n".join(lines)
        clipboard.set(text)
        block = [[(self.cells.get((c, r), ""), self.sheet.fmt.get((c, r)), (c, r)) for c in range(c0, c1 + 1)]
                 for r in rows]
        self.clip = (text, block, (self.tab, c0, r0, c1, r1) if cut else None)

    def paste(self):
        text = clipboard.get()
        if self.clip and self.clip[0] == text:
            block, cut = self.clip[1], self.clip[2]
        else:
            if not text:
                return
            block, cut = [[(s, None, None) for s in line.split("\t")] for line in text.rstrip("\n").split("\n")], None
        self.step()
        c0, r0, c1, r1 = self.rect_sel()
        h, w = len(block), max(len(row) for row in block)
        if cut:
            sh = self.book.sheets[cut[0]]
            for r in range(cut[2], cut[4] + 1):
                for c in range(cut[1], cut[3] + 1):
                    sh.cells.pop((c, r), None)
                    sh.fmt.pop((c, r), None)
        high = max(h, r1 - r0 + 1) if (r1 - r0 + 1) % h == 0 else h     # a small block fills a big selection
        wide = max(w, c1 - c0 + 1) if (c1 - c0 + 1) % w == 0 else w
        for j in range(high):
            row = block[j % h]
            for i in range(wide):
                raw, f, src = row[i % w] if i % w < len(row) else ("", None, None)
                p = (c0 + i, r0 + j)
                if raw.startswith("=") and src and not cut:
                    raw = calc.moved(raw, p[0] - src[0], p[1] - src[1])
                self.put(p, raw)
                if src:
                    if f:
                        self.sheet.fmt[p] = f
                    else:
                        self.sheet.fmt.pop(p, None)
        self.anchor, self.cur = (c0, r0), (c0 + wide - 1, r0 + high - 1)
        if cut:
            self.clip = None
        self.changed()

    def fill(self, source, to):
        """Repeat the block `source` over `to` (the fill handle, Ctrl+D, Ctrl+R)."""
        c0, r0, c1, r1 = source
        h, w = r1 - r0 + 1, c1 - c0 + 1
        down = to[3] > r1
        self.step()
        for r in range(to[1], to[3] + 1):
            for c in range(to[0], to[2] + 1):
                if c0 <= c <= c1 and r0 <= r <= r1:
                    continue
                src = (c0 + (c - c0) % w, r0 + (r - r0) % h)
                raw = self.cells.get(src, "")
                if raw.startswith("="):
                    raw = calc.moved(raw, c - src[0], r - src[1])
                else:                                      # 1, 2 -> 3, 4...
                    line = [calc.literal(self.cells.get((c, k) if down else (k, r), ""))
                            for k in (range(r0, r1 + 1) if down else range(c0, c1 + 1))]
                    if len(line) > 1 and all([isinstance(v, (int, float)) for v in line]):
                        d = line[-1] - line[-2]
                        if all([line[k + 1] - line[k] == d for k in range(len(line) - 1)]):
                            n = (r - r0) if down else (c - c0)
                            raw = "%.10g" % (line[0] + d * n)
                self.put((c, r), raw)
                f = self.sheet.fmt.get(src)
                if f:
                    self.sheet.fmt[(c, r)] = f
        self.anchor, self.cur = (to[0], to[1]), (to[2], to[3])
        self.changed()

    def fill_key(self, down):
        c0, r0, c1, r1 = self.rect_sel()
        if down and r1 > r0:
            self.fill((c0, r0, c1, r0), (c0, r0, c1, r1))
        elif not down and c1 > c0:
            self.fill((c0, r0, c0, r1), (c0, r0, c1, r1))

    # -- rows and columns --
    def reshape(self, axis, at, delta):
        """Insert (delta 1) or delete (-1) a column (axis 0) or row (axis 1); formulas follow."""
        self.commit()
        self.step()
        name = self.sheet.name.lower()

        def shift(k):
            if delta < 0 and k == at:
                return None
            return k + delta if k >= at else k

        for sh in self.book.sheets:
            mine = sh is self.sheet

            def ref(c, r, cf, rf, other, mine=mine):
                if (other.lower() != name) if other else not mine:
                    return c, r
                k = shift(c if axis == 0 else r)
                return None if k is None else (k, r) if axis == 0 else (c, k)

            for p, raw in list(sh.cells.items()):
                if raw.startswith("="):
                    sh.cells[p] = calc.rewrite(raw, ref)
        for table in (self.sheet.cells, self.sheet.fmt):
            old = dict(table)
            table.clear()
            for (c, r), v in old.items():
                k = shift(c if axis == 0 else r)
                if k is not None:
                    table[(k, r) if axis == 0 else (c, k)] = v
        if axis == 0:
            old = dict(self.sheet.widths)
            self.sheet.widths = {shift(c): w for c, w in old.items() if shift(c) is not None}
        self.sheet.hidden = set()
        self.changed()

    # -- sort, filter, sum --
    def region(self):
        """The selection, or the block of data around the active cell."""
        c0, r0, c1, r1 = self.rect_sel()
        if (c0, r0) != (c1, r1):
            return c0, r0, c1, r1
        c, r = self.cur

        def row_has(y, a, b):
            return any((x, y) in self.cells for x in range(a, b + 1))

        def col_has(x, a, b):
            return any((x, y) in self.cells for y in range(a, b + 1))
        c0 = c1 = c
        r0 = r1 = r
        grew = True
        while grew:
            grew = False
            if c0 > 0 and col_has(c0 - 1, r0, r1):
                c0, grew = c0 - 1, True
            if col_has(c1 + 1, r0, r1):
                c1, grew = c1 + 1, True
            if r0 > 0 and row_has(r0 - 1, c0, c1):
                r0, grew = r0 - 1, True
            if row_has(r1 + 1, c0, c1):
                r1, grew = r1 + 1, True
        return c0, r0, c1, r1

    def has_header(self, box):
        c0, r0, c1, r1 = box
        if r1 == r0:
            return False
        first = [self.value(c, r0) for c in range(c0, c1 + 1)]
        second = [self.value(c, r0 + 1) for c in range(c0, c1 + 1)]
        return all([isinstance(v, str) for v in first]) and (
            any([isinstance(v, (int, float)) for v in second]) or self.sheet.freeze > r0
            or bool((self.sheet.fmt.get((c0, r0)) or {}).get("b")))

    def sort(self, reverse):
        self.commit()
        c0, r0, c1, r1 = self.region()
        key_col = max(c0, min(self.cur[0], c1))
        if self.has_header((c0, r0, c1, r1)):
            r0 += 1
        if self.cur == self.anchor:                  # a totals row at the bottom stays there
            while r1 > r0 and any([":" in self.cells.get((c, r1), "") and self.cells[(c, r1)][:1] == "="
                                   for c in range(c0, c1 + 1)]):
                r1 -= 1
        if r1 <= r0:
            return ui.toast("selecciona al menos dos filas con datos")

        def key(r):
            v = self.value(key_col, r)
            return (1, str(v).lower()) if isinstance(v, str) else (0, v)

        filled = sorted([r for r in range(r0, r1 + 1) if self.value(key_col, r) != ""], key=key, reverse=reverse)
        order = filled + [r for r in range(r0, r1 + 1) if self.value(key_col, r) == ""]
        self.step()
        rows = [[(self.cells.get((c, r), ""), self.sheet.fmt.get((c, r)), r) for c in range(c0, c1 + 1)] for r in order]
        for j, row in enumerate(rows):
            for i, (raw, f, old) in enumerate(row):
                p = (c0 + i, r0 + j)
                if raw.startswith("="):
                    raw = calc.moved(raw, 0, r0 + j - old)
                self.put(p, raw)
                if f:
                    self.sheet.fmt[p] = f
                else:
                    self.sheet.fmt.pop(p, None)
        self.changed()

    def filter_menu(self):
        self.commit()
        col = self.cur[0]
        box = self.region()
        c0, r0, c1, r1 = box
        first = r0 + 1 if self.has_header(box) else r0
        seen = []
        for r in range(first, r1 + 1):
            s = calc.show(self.value(col, r), self.sheet.fmt.get((col, r)))
            if s not in seen:
                seen.append(s)

        def only(wanted):
            self.sheet.hidden = set() if wanted is None else {
                r for r in range(first, r1 + 1)
                if calc.show(self.value(col, r), self.sheet.fmt.get((col, r))) != wanted}
            self.scroll_r = 0
            self.select(col, r0)

        items = [("Mostrar todas las filas", lambda: only(None))]
        if seen:
            items.append(None)
            items += [("Solo «%s»" % (s[:24] or "vacías"), lambda s=s: only(s)) for s in sorted(seen)[:16]]
        self.drop(self.filter_button, items)

    def autosum(self):
        self.commit()
        c0, r0, c1, r1 = self.rect_sel()
        if r1 > r0 or c1 > c0:                             # sums under each selected column
            if r1 == r0:
                self.set_cell(c1 + 1, r0, "=SUM(%s:%s)" % (calc.cell_name(c0, r0), calc.cell_name(c1, r0)))
                return self.select(c1 + 1, r0)
            self.step()
            for c in range(c0, c1 + 1):
                if any([isinstance(self.value(c, r), (int, float)) for r in range(r0, r1 + 1)]):
                    self.put((c, r1 + 1), "=SUM(%s:%s)" % (calc.cell_name(c, r0), calc.cell_name(c, r1)))
            self.changed()
            return self.select(c0, r1 + 1)
        c, r = self.cur
        k = r
        while k and isinstance(self.value(c, k - 1), (int, float)):
            k -= 1
        if k < r:
            return self.edit("=SUM(%s:%s)" % (calc.cell_name(c, k), calc.cell_name(c, r - 1)))
        k = c
        while k and isinstance(self.value(k - 1, r), (int, float)):
            k -= 1
        self.edit("=SUM(%s:%s)" % (calc.cell_name(k, r), calc.cell_name(c - 1, r)) if k < c else "=SUM(")

    # -- sheets --
    def go_tab(self, k):
        self.commit()
        self.tab = k
        self.scroll_c = self.scroll_r = 0
        self.select(0, 0)

    def add_sheet(self):
        self.commit()
        n = len(self.book.sheets) + 1
        while any([s.name == "Hoja%d" % n for s in self.book.sheets]):
            n += 1
        self.step()
        self.book.sheets.append(calc.Sheet("Hoja%d" % n))
        self.changed()
        self.go_tab(len(self.book.sheets) - 1)

    def rename_sheet(self):
        def done(name):
            name = "".join([ch for ch in name.strip() if ch not in "[]:*?/\\!'"])[:31]
            if not name or any([s.name.lower() == name.lower() and s is not self.sheet for s in self.book.sheets]):
                return ui.toast("ese nombre no vale o ya existe")
            old = self.sheet.name
            self.step()
            for sh in self.book.sheets:
                for p, raw in list(sh.cells.items()):
                    if raw.startswith("=") and "!" in raw:
                        for q in (old, "'%s'" % old):
                            raw = raw.replace(q + "!", ("'%s'!" % name) if " " in name else name + "!")
                        sh.cells[p] = raw
            self.sheet.name = name
            self.changed()
        ui.ask("Cambiar nombre", "Nombre de la hoja:", self.sheet.name, done)

    def delete_sheet(self):
        if len(self.book.sheets) == 1:
            return ui.toast("el libro necesita al menos una hoja")

        def done(yes):
            if yes:
                self.step()
                del self.book.sheets[self.tab]
                self.changed()
                self.go_tab(max(0, self.tab - 1))
        ui.confirm("Eliminar hoja", "¿Eliminar «%s» y todo su contenido?" % self.sheet.name, done)

    def tabs(self):
        """[(index or None for "+", rect)]"""
        y, x, out = self.win.h - ST_H - TAB_H, 8, []
        for k, sh in enumerate(self.book.sheets):
            w = ui.width(sh.name, ui.font(12)) + 24
            out.append((k, pygame.Rect(x, y + 2, w, TAB_H - 4)))
            x += w + 3
        out.append((None, pygame.Rect(x, y + 2, 26, TAB_H - 4)))
        return out

    # -- files --
    def update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "Libro sin título"
        title = ("• " if self.modified else "") + name + " - Hoja de cálculo"
        if title != getattr(self, "shown_title", None):
            self.shown_title = title
            self.win.set_title(title)

    def data_for(self, path):
        kind = files.ext(path)
        if kind == "csv":
            return excel.to_csv(self.book, self.tab)
        if kind == "pdf":
            return excel.to_pdf(self.book, self.tab, path.rsplit("/", 1)[-1])
        return excel.save(self.book)

    def write(self, path):
        files.write(path, self.data_for(path))

    def save(self, then=None):
        self.commit()
        if not self.path:
            return self.ask_save(then)
        try:
            self.write(self.path)
        except (OSError, MemoryError) as e:
            sfx("error")
            return ui.toast("no se pudo guardar: %s" % e)
        self.saved = self.changes
        self.drop_backup()
        self.update_title()
        ui.toast("guardado: " + self.path)
        if then:
            then()
        return True

    def ask_save(self, then=None):
        self.commit()

        def chosen(p):
            p = p.strip()
            if not p or p.endswith("/"):
                return
            if "/" not in p:
                p = FOLDER + "/" + p
            if files.ext(p) not in ("xlsx", "csv", "pdf"):
                p += ".xlsx"
            if files.ext(p) == "pdf":
                return self.export_pdf(p)

            def go():
                self.path = p
                self.save(then)
            if files.ext(p) == "csv" and len(self.book.sheets) > 1:
                ui.toast("CSV solo guarda la hoja visible")
            if files.exists(p) and p != self.path:
                ui.confirm("Reemplazar archivo", "«%s» ya existe. ¿Reemplazarlo?" % p.rsplit("/", 1)[-1],
                           lambda yes: yes and go())
            else:
                go()
        ui.ask("Guardar como", "Ruta (.xlsx, .csv o .pdf):", self.path or FOLDER + "/hoja.xlsx", chosen)

    def export_pdf(self, path=None):
        self.commit()
        path = path or files.with_ext(self.path or FOLDER + "/hoja", "pdf")
        try:
            self.write(path)
        except (OSError, MemoryError) as e:
            return ui.toast("no se pudo exportar: %s" % e)
        ui.toast("exportado: " + path)

    def guard(self, then):
        self.commit()
        if not self.modified:
            return then()
        name = self.path.rsplit("/", 1)[-1] if self.path else "Libro sin título"
        shell.ask_unsaved(name, lambda: self.save(then), then)

    def set_book(self, book, path):
        self.book, self.path = book, path
        self.tab = 0
        self.editing = self.chart = None
        self.undo_steps, self.redo_steps = [], []
        self.saved = self.backed = self.changes
        self.scroll_c = self.scroll_r = 0
        self.cur = self.anchor = (0, 0)
        self.drop_backup()
        self.update_title()
        self.win.dirty = True

    def new(self):
        self.guard(lambda: self.set_book(calc.Book(), None))

    def read(self, path):
        data = files.read(path)
        if files.ext(path) == "xlsx":
            return excel.load(data)
        if data[:2] == b"PK" or b"\0" in data[:2000]:
            raise ValueError("no es un libro .xlsx ni un .csv")
        try:
            text = data.decode()
        except UnicodeError:
            text = "".join([chr(c) for c in data])
        return excel.from_csv(text)

    def load(self, path):
        try:
            book = self.read(path)
        except Exception as e:
            sfx("error")
            ui.toast("no se pudo abrir: %s" % e)
            return False
        self.set_book(book, path)
        return True

    def ask_open(self):
        self.guard(lambda: ui.ask("Abrir", "Ruta (.xlsx o .csv):", self.path or FOLDER + "/", self.load))

    def open(self, path):
        self.guard(lambda: self.load(path))

    def recover(self, orphan, yes):
        if yes:
            try:
                book = excel.load(files.read(orphan))
            except Exception as e:
                return ui.toast("no se pudo recuperar: %s" % e)
            self.set_book(book, None)
            self.changes += 1
            self.update_title()
        shell.release(orphan)

    def drop_backup(self):
        try:
            import os
            os.remove(self.backup)
        except OSError:
            pass

    def tick(self, now_ms):
        if self.changes != self.backed and self.modified and time.ticks_diff(now_ms, self.backup_at) > 15000:
            self.backup_at, self.backed = now_ms, self.changes
            try:
                files.write(self.backup, excel.save(self.book))
            except (OSError, MemoryError):
                pass
        return False

    def close(self):
        if self.editing is not None:
            self.commit()
        if self.closing or not self.modified:
            shell.release(self.backup)
            return True

        def leave():
            self.closing = True
            from desktop import wm
            wm.wm.close(self.win)
        self.guard(leave)
        return False

    # ---- menus ----
    def drop(self, button, items):
        from desktop import wm
        ox, oy = self.win.client_origin()
        wm.wm.context_menu((ox + button.rect.x, oy + button.rect.bottom + 2), items)

    def format_menu(self):
        self.drop(self.format_button, [(label, lambda k=kind: self.set_fmt("num", k)) for label, kind in FORMATS])

    def chart_menu(self):
        def show(kind):
            self.commit()
            self.chart = kind
            if not self.chart_data()[1]:
                self.chart = None
                ui.toast("selecciona las celdas con los números")
            self.win.dirty = True
        self.drop(self.chart_button, [("Barras", lambda: show("bar")), ("Líneas", lambda: show("line")),
                                      ("Circular", lambda: show("pie"))])

    def open_popup(self, which):
        self.popup = which

    def popup_rect(self):
        b = self.bar.widgets[9 if self.popup == "fg" else 10].rect
        return pygame.Rect(b.x, TB_H - 2, 4 * 30 + 12, 2 * 30 + 12)

    def context(self, pos):
        from desktop import wm
        c, r = self.cur
        wm.wm.context_menu(wm.wm.mouse, [
            ("Cortar", lambda: self.copy(True)), ("Copiar", self.copy), ("Pegar", self.paste),
            ("Borrar contenido", self.clear), None,
            ("Insertar fila encima", lambda: self.reshape(1, r, 1)),
            ("Insertar columna a la izquierda", lambda: self.reshape(0, c, 1)),
            ("Eliminar fila", lambda: self.reshape(1, r, -1)),
            ("Eliminar columna", lambda: self.reshape(0, c, -1)), None,
            ("Inmovilizar filas superiores" if not self.sheet.freeze else "Liberar filas",
             self.toggle_freeze)])

    def toggle_freeze(self):
        self.step()
        self.sheet.freeze = 0 if self.sheet.freeze else min(10, max(1, self.cur[1]))
        self.scroll_r = 0
        self.changed()

    # ---- charts ----
    def chart_data(self):
        """(labels, [(name, values)]) from the selection or the data around the cursor."""
        box = self.region()
        c0, r0, c1, r1 = box
        if self.has_header(box):
            names = [calc.show(self.value(c, r0)) for c in range(c0, c1 + 1)]
            r0 += 1
        else:
            names = [calc.col_name(c) for c in range(c0, c1 + 1)]
        rows = [r for r in range(r0, r1 + 1) if r not in self.sheet.hidden][:40]
        labels = [str(k + 1) for k in range(len(rows))]
        cols = list(range(c0, c1 + 1))
        if len(cols) > 1 and any([isinstance(self.value(c0, r), str) and self.value(c0, r) for r in rows]):
            labels = [calc.show(self.value(c0, r), self.sheet.fmt.get((c0, r))) for r in rows]
            cols = cols[1:]
        series = []
        for c in cols[:8]:
            values = [self.value(c, r) for r in rows]
            if any([isinstance(v, (int, float)) for v in values]):
                series.append((names[c - c0], [v if isinstance(v, (int, float)) else 0 for v in values]))
        return labels, series

    def chart_rect(self):
        g = self.grid()
        return pygame.Rect(30, g.y + 10, self.win.w - 60, g.h - 16)

    def draw_chart(self, surf):
        r = self.chart_rect()
        ui.box(surf, r, T.FIELD, T.FIELD_BORDER, 10)
        labels, series = self.chart_data()
        f = ui.font(11)
        ui.text(surf, "×", r.right - 20, r.y + 6, T.TEXT, ui.font(15, True))
        if not series:
            return
        if self.chart == "pie":
            values = [max(0, v) for v in series[0][1]]
            total = sum(values) or 1
            cx, cy, rad = r.x + r.w // 3, r.centery, max(20, min(r.w // 3, r.h // 2) - 20)
            import math
            angle = -math.pi / 2
            for k, v in enumerate(values):
                end = angle + 2 * math.pi * v / total
                n = max(2, int((end - angle) * rad / 6))
                pts = [(cx, cy)] + [(cx + rad * math.cos(angle + (end - angle) * i / n),
                                     cy + rad * math.sin(angle + (end - angle) * i / n)) for i in range(n + 1)]
                if v:
                    pygame.draw.polygon(surf, SERIES[k % 8], pts)
                angle = end
                y = r.y + 30 + k * 18
                if y < r.bottom - 14:
                    pygame.draw.rect(surf, SERIES[k % 8], (r.x + r.w * 2 // 3, y, 11, 11))
                    ui.text(surf, "%s: %.10g (%d %%)" % (labels[k], values[k], int(100 * v / total + 0.5)),
                            r.x + r.w * 2 // 3 + 17, y - 1, T.TEXT, f, r.w // 3 - 24)
            ui.text(surf, series[0][0], r.x + 14, r.y + 8, T.TEXT, ui.font(13, True))
            return
        low = min([0] + [min(s[1]) for s in series])
        high = max([0] + [max(s[1]) for s in series])
        if high == low:
            high = low + 1
        x = r.x + 14
        for k, (name, _) in enumerate(series):
            pygame.draw.rect(surf, SERIES[k], (x, r.y + 11, 11, 11))
            ui.text(surf, name, x + 16, r.y + 10, T.TEXT, f, 140)
            x += min(160, ui.width(name, f) + 36)
        plot = pygame.Rect(r.x + 62, r.y + 36, r.w - 76, r.h - 62)

        def py(v):
            return plot.bottom - int((v - low) * plot.h / (high - low))

        for i in range(5):
            v = low + (high - low) * i / 4
            pygame.draw.line(surf, T.DIVIDER, (plot.x, py(v)), (plot.right, py(v)))
            ui.text(surf, "%.6g" % v, r.x + 8, py(v) - 7, T.MUTED, f, 52)
        n = len(labels)
        slot = plot.w / max(1, n)
        for i, label in enumerate(labels):
            ui.text(surf, label, int(plot.x + slot * (i + 0.5)), plot.bottom + 5, T.MUTED, f,
                    max(12, int(slot) - 4), center=True)
        for k, (_, values) in enumerate(series):
            if self.chart == "bar":
                bw = max(2, int(slot * 0.8 / len(series)))
                for i, v in enumerate(values):
                    a, b = sorted((py(v), py(0)))
                    pygame.draw.rect(surf, SERIES[k], (int(plot.x + slot * (i + 0.1)) + k * bw, a, bw - 1, max(1, b - a)))
            else:
                pts = [(int(plot.x + slot * (i + 0.5)), py(v)) for i, v in enumerate(values)]
                if len(pts) > 1:
                    pygame.draw.lines(surf, SERIES[k], False, pts, 2)
                for p in pts:
                    pygame.draw.circle(surf, SERIES[k], p, 3)

    # ---- drawing ----
    def draw(self, surf):
        line, rect = pygame.draw.line, pygame.draw.rect
        surf.fill(T.WIN_BG)
        self.bar.draw(surf)
        f, bold = ui.font(13), ui.font(13, True)
        small = ui.font(12)

        y = TB_H
        ui.box(surf, (6, y + 3, 66, 27), T.FIELD, T.FIELD_BORDER, 6)
        c0, r0, c1, r1 = self.rect_sel()
        name = calc.cell_name(c0, r0) + (":" + calc.cell_name(c1, r1) if (c0, r0) != (c1, r1) else "")
        ui.text(surf, name, 39, y + 9, T.TEXT, small, 60, center=True)
        bar = pygame.Rect(78, y + 3, self.win.w - 84, 27)
        ui.box(surf, bar, T.FIELD, T.ACCENT if self.editing is not None else T.FIELD_BORDER, 6)
        shown = self.editing if self.editing is not None else self.cells.get(self.cur, "")
        ui.text(surf, shown, bar.x + 8, bar.y + 6, T.TEXT, f, bar.w - 16)

        g = self.grid()
        columns, rows = self.columns(), self.rows()
        rect(surf, T.FIELD, g)
        head, head_on = T.TITLE_BG, T.SELECT
        rect(surf, head, (0, g.y, self.win.w, RH))
        rect(surf, head, (0, g.y, ROW_W, g.h))
        for c, x, w in columns:
            if c0 <= c <= c1:
                rect(surf, head_on, (x, g.y, w, RH))
            ui.text(surf, calc.col_name(c), x + w // 2, g.y + 5, T.TEXT, small, center=True)
            line(surf, T.DIVIDER, (x + w - 1, g.y), (x + w - 1, g.bottom))
        for r, y in rows:
            if r0 <= r <= r1:
                rect(surf, head_on, (0, y, ROW_W, RH))
            ui.text(surf, str(r + 1), ROW_W // 2, y + 5, T.TEXT, small, center=True)
            line(surf, T.DIVIDER, (0, y + RH - 1), (self.win.w, y + RH - 1))
        line(surf, T.DIVIDER, (ROW_W - 1, g.y), (ROW_W - 1, g.bottom))
        line(surf, T.DIVIDER, (0, g.y + RH - 1), (self.win.w, g.y + RH - 1))

        dark = sum(T.FIELD[:3]) < 384
        for r, y in rows:
            for c, x, w in columns:
                fmt = self.sheet.fmt.get((c, r)) or {}
                chosen = c0 <= c <= c1 and r0 <= r <= r1 and (c, r) != self.cur
                if fmt.get("bg") or chosen:
                    fill = fmt.get("bg") or T.SELECT
                    if fmt.get("bg") and chosen:
                        fill = tuple((a + b) // 2 for a, b in zip(fill[:3], T.SELECT[:3]))
                    rect(surf, fill, (x, y, w - 1, RH - 1))
                if (c, r) not in self.cells or y >= g.bottom:
                    continue
                v = self.value(c, r)
                s = calc.show(v, fmt)
                color = fmt.get("fg") or T.TEXT
                if fmt.get("bg") and not fmt.get("fg") and (sum(fmt["bg"]) > 420) == dark:
                    color = (20, 22, 28) if dark else (255, 255, 255)
                if isinstance(v, calc.Err):
                    color = (220, 70, 70)
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                if fmt.get("i"):
                    face = fonts.face("sans", bool(fmt.get("b")), True, 13)
                    tw = face.width(s)
                else:
                    face = None
                    ff = bold if fmt.get("b") else f
                    tw = ui.width(s, ff)
                room = w - 10
                if tw > room:
                    if num:
                        s, tw = "###", ui.width("###", f)
                    else:                                    # long text runs over empty neighbours
                        k = c + 1
                        while tw > room and k < 200 and (k, r) not in self.cells:
                            room += self.width(k)
                            rect(surf, fmt.get("bg") or T.FIELD, (x + w - 1 + room - w - self.width(k) + 10, y,
                                                                  self.width(k) - 1, RH - 1))
                            k += 1
                al = fmt.get("al") or ("r" if num else "c" if isinstance(v, (bool, calc.Err)) else "l")
                tx = x + 5 if al == "l" else x + w - 6 - tw if al == "r" else x + (w - tw) // 2
                if face:
                    while s and face.width(s) > room:
                        s = s[:-1]
                    fonts.draw(surf, s, max(x + 3, tx), y + 17, face, color)
                else:
                    ui.text(surf, s, max(x + 3, int(tx)), y + 4, color, ff if not isinstance(s, str) or s != "###" else f,
                            room)
        if self.sheet.freeze:
            y = g.y + RH + self.sheet.freeze * RH - 1
            line(surf, T.MUTED, (0, y), (self.win.w, y), 2)

        a, b = self.cell_rect(c0, r0), self.cell_rect(c1, r1)
        cur = self.cell_rect(*self.cur)
        if a or b:
            a = a or pygame.Rect(ROW_W, g.y + RH, 0, 0)
            b = b or pygame.Rect(self.win.w, g.bottom, 0, 0)
            box = pygame.Rect(a.x - 1, a.y - 1, b.right - a.x + 1, b.bottom - a.y + 1)
            rect(surf, T.ACCENT, box, 2 if (c0, r0) != (c1, r1) else 1)
            if self.editing is None:
                rect(surf, T.ACCENT, (box.right - 4, box.bottom - 4, 7, 7))
        if cur:
            if self.editing is None:
                rect(surf, T.ACCENT, cur.inflate(2, 2), 2)
            else:
                w = max(cur.w, ui.width(self.editing, f) + 18)
                w = min(w, self.win.w - cur.x - 2)
                rect(surf, T.FIELD, (cur.x, cur.y, w, cur.h))
                rect(surf, T.ACCENT, (cur.x - 1, cur.y - 1, w + 2, cur.h + 2), 2)
                before = ui.width(self.editing[:self.caret], f)
                text = self.editing
                while before > w - 12 and text:
                    before -= ui.width(text[0], f)
                    text = text[1:]
                ui.text(surf, text, cur.x + 5, cur.y + 4, T.TEXT, f, w - 8)
                line(surf, T.ACCENT, (cur.x + 5 + before, cur.y + 4), (cur.x + 5 + before, cur.bottom - 5), 2)

        ty = self.win.h - ST_H - TAB_H
        rect(surf, T.WIN_BG, (0, ty, self.win.w, TAB_H + ST_H))
        line(surf, T.DIVIDER, (0, ty), (self.win.w, ty))
        for k, r in self.tabs():
            on = k == self.tab
            ui.box(surf, r, T.FIELD if on else T.BUTTON, T.ACCENT if on else T.FIELD_BORDER, 6)
            ui.text(surf, "+" if k is None else self.book.sheets[k].name, r.centerx, r.y + 3, T.TEXT, small,
                    center=True)
        ui.text(surf, self.hint or self.summary(), 10, self.win.h - ST_H + 4, T.MUTED, small, self.win.w - 20)

        if self.chart:
            self.draw_chart(surf)
        if self.popup:
            r = self.popup_rect()
            ui.box(surf, r, T.WIN_BG, T.FIELD_BORDER, 8)
            for k, color in enumerate(TEXT_COLORS if self.popup == "fg" else FILLS):
                box = (r.x + 8 + (k % 4) * 30, r.y + 8 + (k // 4) * 30, 24, 24)
                rect(surf, color or T.FIELD, box, 0, 5)
                rect(surf, T.FIELD_BORDER, box, 1, 5)
                if color is None:
                    line(surf, (210, 40, 40), (box[0] + 4, box[1] + 19), (box[0] + 19, box[1] + 4), 2)

    def summary(self):
        cells = self.chosen()
        if len(cells) < 2:
            cells = list(self.cells)
            label = "Hoja"
        else:
            label = "Selección"
        count, total, numbers = 0, 0, 0
        for p in cells[:5000]:
            if p in self.cells:
                count += 1
                v = self.value(*p)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    total += v
                    numbers += 1
        out = "%s: %d celdas con datos" % (label, count)
        if numbers and label == "Selección":
            out += "  ·  Suma: %.10g  ·  Promedio: %.6g" % (total, total / numbers)
        if self.sheet.hidden:
            out += "  ·  %d filas ocultas por el filtro" % len(self.sheet.hidden)
        return out

    # ---- input ----
    def pointing(self):
        """Editing a formula where a clicked cell can be written."""
        t = self.editing
        return t is not None and t.startswith("=") and (self.caret == 0 or t[self.caret - 1] in "=(+-*/^,;:&<> ")

    def type_in(self, s):
        self.editing = self.editing[:self.caret] + s + self.editing[self.caret:]
        self.caret += len(s)

    def mouse_down(self, pos, button):
        if self.popup:
            r = self.popup_rect()
            which, self.popup = self.popup, None
            if r.collidepoint(pos):
                k = (pos[1] - r.y - 8) // 30 * 4 + (pos[0] - r.x - 8) // 30
                if 0 <= k < 8:
                    self.set_fmt(which, (TEXT_COLORS if which == "fg" else FILLS)[k])
            return True
        if self.chart:
            r = self.chart_rect()
            if not r.collidepoint(pos) or (pos[0] > r.right - 30 and pos[1] < r.y + 30):
                self.chart = None
            return True
        if button == 1 and pos[1] < TB_H:
            self.commit()
            return self.bar.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1), pos)
        g = self.grid()
        if pos[1] >= g.bottom:
            for k, r in self.tabs():
                if r.collidepoint(pos):
                    if k is None:
                        self.add_sheet()
                    else:
                        self.go_tab(k)
                        if button == 3:
                            from desktop import wm
                            wm.wm.context_menu(wm.wm.mouse, [("Cambiar nombre…", self.rename_sheet),
                                                             ("Eliminar hoja", self.delete_sheet)])
            return True
        if pos[1] < g.y:
            if pos[0] > 78:
                if self.editing is None:
                    self.edit(full=True)
            return True
        if g.y <= pos[1] < g.y + RH:                         # column headers: resize or select
            self.commit()
            for c, x, w in self.columns():
                if abs(pos[0] - (x + w)) <= 4:
                    self.step()
                    self.drag = ("width", c, pos[0], w)
                    return True
                if x <= pos[0] < x + w:
                    self.anchor, self.cur = (c, max(0, self.sheet.used()[1] - 1)), (c, 0)
                    if button == 3:
                        self.context(pos)
            return True
        c, r = self.cell_at(pos)
        if pos[0] < ROW_W and r is not None:
            self.commit()
            self.anchor, self.cur = (max(0, self.sheet.used()[0] - 1), r), (0, r)
            if button == 3:
                self.context(pos)
            return True
        if c is None or r is None:
            return True
        if self.pointing():
            self.drag = ("point", c, r, self.caret)
            self.type_in(calc.cell_name(c, r))
            return True
        s = self.rect_sel()
        corner = self.cell_rect(s[2], s[3])
        if button == 1 and self.editing is None and corner and abs(pos[0] - corner.right) <= 5 \
                and abs(pos[1] - corner.bottom) <= 5:
            self.drag = ("fill", s)
            return True
        self.commit()
        if button == 3:
            c0, r0, c1, r1 = self.rect_sel()
            if not (c0 <= c <= c1 and r0 <= r <= r1):
                self.select(c, r)
            self.context(pos)
            return True
        now = time.ticks_ms()
        double = self.last_click[1] == (c, r) and time.ticks_diff(now, self.last_click[0]) < 450
        self.last_click = (now, (c, r))
        self.select(c, r, pygame.key.get_mods() & pygame.KMOD_SHIFT)
        if double:
            self.edit(full=True)
        else:
            self.drag = ("select",)
        return True

    def mouse_move(self, pos):
        drag = self.drag
        if drag[0] == "width":
            _, c, x0, w = drag
            self.sheet.widths[c] = max(24, min(500, w + pos[0] - x0))
            self.changes += 1
            return True
        c, r = self.cell_at(pos)
        if c is None or r is None:
            return False
        if drag[0] == "select" and (c, r) != self.cur:
            self.anchor, self.cur = self.anchor, (c, r)
        elif drag[0] == "point":
            _, c0, r0, at = drag
            s = calc.cell_name(c0, r0) + (":" + calc.cell_name(c, r) if (c, r) != (c0, r0) else "")
            end = at
            while end < len(self.editing) and (self.editing[end].isalnum() or self.editing[end] in ":$"):
                end += 1
            self.editing = self.editing[:at] + s + self.editing[end:]
            self.caret = at + len(s)
        elif drag[0] == "fill":
            c0, r0, c1, r1 = drag[1]
            if r > r1:
                self.anchor, self.cur = (c0, r0), (c1, r)
            elif c > c1:
                self.anchor, self.cur = (c0, r0), (c, r1)
        return True

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            used = self.key(ev)
            self.update_title()
            return used
        if ev.type == pygame.MOUSEWHEEL:
            if pygame.key.get_mods() & pygame.KMOD_SHIFT:
                self.scroll_c = max(0, min(190, self.scroll_c - ev.y))
            else:
                self.scroll_r = max(0, min(max(0, self.sheet.used()[1] + ROWS), self.scroll_r - 3 * ev.y))
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            drag, self.drag = self.drag, None
            if drag and drag[0] == "fill":
                to = self.rect_sel()
                if to != drag[1]:
                    self.fill(drag[1], to)
            return True
        if ev.type == pygame.MOUSEMOTION:
            if self.drag and pos:
                return self.mouse_move(pos)
            used = self.bar.event(ev, pos)
            hint = next((b.hint for b in self.bar.widgets if b.hover), "")
            used = used or hint != self.hint
            self.hint = hint
            return used
        if ev.type == pygame.MOUSEBUTTONDOWN and pos and ev.button in (1, 3):
            used = self.mouse_down(pos, ev.button)
            self.update_title()
            return used
        return False

    def key(self, ev):
        k, ctrl, shift = ev.key, ui.ctrl(ev), ui.shift(ev)
        if k == pygame.K_ESCAPE:
            self.editing = self.chart = self.popup = None
            return True
        if self.editing is not None:
            arrows = {pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1), pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0)}
            t, i = self.editing, self.caret
            if k == pygame.K_RETURN:
                self.commit()
                self.move(0, -1 if shift else 1)
            elif k == pygame.K_TAB:
                self.commit()
                self.move(-1 if shift else 1, 0)
            elif k in arrows and not self.full_edit:
                self.commit()
                self.move(*arrows[k])
            elif k == pygame.K_LEFT:
                self.caret = max(0, i - 1)
            elif k == pygame.K_RIGHT:
                self.caret = min(len(t), i + 1)
            elif k == pygame.K_HOME:
                self.caret = 0
            elif k == pygame.K_END:
                self.caret = len(t)
            elif k == pygame.K_F2:
                self.full_edit = not self.full_edit
            elif k == pygame.K_BACKSPACE:
                self.editing, self.caret = t[:max(0, i - 1)] + t[i:], max(0, i - 1)
            elif k == pygame.K_DELETE:
                self.editing = t[:i] + t[i + 1:]
            elif ctrl and k == pygame.K_v:
                self.type_in(clipboard.get().split("\n")[0])
            elif ctrl and k == pygame.K_s:
                self.commit()
                self.save()
            elif ui.is_text_key(ev):
                self.type_in(ev.unicode)
            else:
                return False
            return True
        if ctrl:
            commands = {pygame.K_s: self.ask_save if shift else self.save, pygame.K_o: self.ask_open,
                        pygame.K_n: self.new, pygame.K_z: self.undo, pygame.K_y: self.redo, pygame.K_c: self.copy,
                        pygame.K_x: lambda: self.copy(True), pygame.K_v: self.paste,
                        pygame.K_b: lambda: self.toggle("b"), pygame.K_i: lambda: self.toggle("i"),
                        pygame.K_d: lambda: self.fill_key(True), pygame.K_r: lambda: self.fill_key(False)}
            if k in commands:
                commands[k]()
                return True
            if k == pygame.K_a:
                c, r = self.sheet.used()
                self.anchor, self.cur = (max(0, c - 1), max(0, r - 1)), (0, 0)
                return True
            if k == pygame.K_HOME:
                self.select(0, 0, shift)
                return True
            if k == pygame.K_END:
                c, r = self.sheet.used()
                self.select(c - 1, r - 1, shift)
                return True
        page = max(1, self.grid().h // RH - 2)
        moves = {pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1), pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0),
                 pygame.K_PAGEUP: (0, -page), pygame.K_PAGEDOWN: (0, page)}
        if k in moves:
            self.move(moves[k][0], moves[k][1], shift)
        elif k == pygame.K_RETURN:
            self.move(0, -1 if shift else 1)
        elif k == pygame.K_TAB:
            self.move(-1 if shift else 1, 0)
        elif k == pygame.K_HOME:
            self.select(0, self.cur[1], shift)
        elif k in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.clear()
        elif k == pygame.K_F2:
            self.edit(full=True)
        elif ui.is_text_key(ev):
            self.edit(ev.unicode)
        else:
            return False
        return True
