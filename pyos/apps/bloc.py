# pyos-app
# name: Bloc de notas
# icon: bloc
# mode: window
#
# Plain text editor (macOS TextEdit / Liquid Glass style): open and save files,
# undo/redo, live find and replace, word wrap, zoom, status bar and scrollbar.
# Shift+arrows/Home/End, a mouse drag, a double click (word), a triple click
# (line) or Ctrl+A select text; copy, cut, paste, typing and delete act on it.
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass, clipboard, textsel
from desktop.wm import App as Base


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


_MOVE_KEYS = (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_HOME, pygame.K_END,
              pygame.K_PAGEUP, pygame.K_PAGEDOWN)


class App(Base):
    title = "Bloc de notas"
    size = (680, 460)

    def __init__(self, win, path=None):
        Base.__init__(self, win)
        self.path = path
        self.lines = [""]
        self.row = 0
        self.col = 0
        self.top = 0
        self.left_col = 0
        self.wrap = True
        self.size_px = 13
        self.modified = False
        self.last_find = ""
        self.anchor = None             # selection start (row, col), or None
        self._mouse_sel = False
        self._clicks = textsel.Clicks()

        # Bounded undo/redo history
        self._undo = []
        self._redo = []
        self._max_undo = 60
        self._last_undo_kind = None
        self._last_undo_ms = 0

        # Cached font, layout, visual wrapping, stats, and find matches
        self._doc_ver = 0
        self._font_key = None
        self._font = None
        self._cw = 8
        self._lh = 18
        self._vis_key = None
        self._vis = [(0, 0)]
        self._cur_key = None
        self._cur_row = 0
        self._stats_ver = -1
        self._stats = (1, 0, 0)
        self._match_ver = -1
        self._match_query = ""
        self._matches = []
        self._line_hl_key = None
        self._line_hl = None
        self._scroll_to_cursor = True

        # UI geometry & widgets
        self._tb_h = 36
        self._sb_h = 26
        self._tb_buttons = []
        self._zoom_lbl_rect = None
        self._sheet_rect = pygame.Rect(8, 70, max(100, win.w - 16), max(40, win.h - 102))
        self._text_rect = pygame.Rect(20, 78, max(40, win.w - 48), max(20, win.h - 118))
        self._sb_rect = pygame.Rect(0, 0, 0, 0)
        self._sb_thumb = pygame.Rect(0, 0, 0, 0)
        self._sb_drag = False
        self._sb_drag_off = 0
        self._sb_hover = False
        self._wrap_pill_rect = pygame.Rect(0, 0, 0, 0)
        self._wrap_pill_hover = False

        # Inline Liquid Glass Find / Replace bar
        self.find_mode = None          # None | "find" | "replace"
        self._fb_rect = pygame.Rect(0, 0, 0, 0)
        self.find_field = ui.Field((0, 0, 160, 26), "", on_enter=lambda _t: self.find_next(), placeholder="Buscar...")
        self.repl_field = ui.Field((0, 0, 160, 26), "", on_enter=lambda _t: self.replace_one(), placeholder="Reemplazar por...")
        self._find_btns = []
        self._repl_btns = []
        self._layout_key = None

        self.menu = ui.MenuBar(win.w, [
            ("Archivo", [
                ("Nuevo (Ctrl+N)", self.new),
                ("Abrir... (Ctrl+O)", self.ask_open),
                ("Guardar (Ctrl+S)", self.save),
                ("Guardar como...", self.ask_save),
                None,
                ("Imprimir...", self.print),
            ]),
            ("Editar", [
                ("Deshacer (Ctrl+Z)", self.undo),
                ("Rehacer (Ctrl+Y)", self.redo),
                None,
                ("Cortar (Ctrl+X)", self.cut),
                ("Copiar (Ctrl+C)", self.copy),
                ("Pegar (Ctrl+V)", self.paste),
                ("Seleccionar todo (Ctrl+A)", self.select_all),
                ("Copiar todo", self.copy_all),
                None,
                ("Buscar... (Ctrl+F)", self.ask_find),
                ("Buscar siguiente (F3)", self.find_next),
                ("Reemplazar... (Ctrl+H)", self.ask_replace),
                None,
                ("Fecha y hora (F5)", self.insert_date),
            ]),
            ("Formato", [
                ("Ajuste de linea", self.toggle_wrap),
                None,
                ("Texto mas grande (Ctrl++)", lambda: self.zoom(2)),
                ("Texto mas pequeno (Ctrl+-)", lambda: self.zoom(-2)),
                ("Tamano normal (Ctrl+0)", lambda: self.set_zoom(13)),
            ]),
        ])

        self._sync_metrics()
        self._layout(force=True)
        if path:
            self.open(path)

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
        self.lines = [""]
        self.row = 0
        self.col = 0
        self.top = 0
        self.left_col = 0
        self.anchor = None
        self.modified = False
        self._undo.clear()
        self._redo.clear()
        self._last_undo_kind = None
        self._doc_ver += 1
        self._scroll_to_cursor = True
        self.update_title()

    def ask_open(self):
        ui.ask("Abrir", "Ruta del archivo:", self.path or "/disk/Documentos/", self.open)

    def open(self, path):
        try:
            with open(path) as f:
                data = f.read().replace("\r\n", "\n")
                self.lines = data.split("\n") if data != "" else [""]
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo abrir: %s" % e)
            return
        if not self.lines:
            self.lines = [""]
        self.path = path
        self.row = 0
        self.col = 0
        self.top = 0
        self.left_col = 0
        self.anchor = None
        self.modified = False
        self._undo.clear()
        self._redo.clear()
        self._last_undo_kind = None
        self._doc_ver += 1
        self._scroll_to_cursor = True
        self.update_title()

    def save(self):
        if not self.path:
            return self.ask_save()
        try:
            with open(self.path, "w") as f:
                f.write("\n".join(self.lines))
            self.modified = False
            _sfx("click")
            ui.toast("guardado: " + self.path)
        except OSError as e:
            _sfx("error")
            ui.toast("no se pudo guardar: %s" % e)
        self.update_title()

    def print(self):
        from pyos import printing
        name = self.path.rsplit("/", 1)[-1] if self.path else "Sin titulo"
        printing.print_from_app("\n".join(self.lines), name)

    def ask_save(self):
        ui.ask("Guardar como", "Ruta del archivo:", self.path or "/disk/Documentos/sin titulo.txt",
               lambda p: (setattr(self, "path", p), self.save()))

    def update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "Sin titulo"
        self.win.set_title(("*" if self.modified else "") + name + " - Bloc de notas")

    # ---- undo / redo ----
    def _push_undo(self, kind="edit", coalesce=False):
        now = time.ticks_ms()
        if (coalesce and self._undo and self._last_undo_kind == kind
                and time.ticks_diff(now, self._last_undo_ms) < 700):
            self._last_undo_ms = now
            return
        self._undo.append((list(self.lines), self.row, self.col, self.modified))
        if len(self._undo) > self._max_undo:
            self._undo.pop(0)
        self._redo.clear()
        self._last_undo_kind = kind
        self._last_undo_ms = now

    def undo(self):
        if not self._undo:
            return False
        self._redo.append((list(self.lines), self.row, self.col, self.modified))
        if len(self._redo) > self._max_undo:
            self._redo.pop(0)
        lines, row, col, mod = self._undo.pop()
        self.lines = lines if lines else [""]
        self.row = max(0, min(len(self.lines) - 1, row))
        self.col = max(0, min(len(self.lines[self.row]), col))
        self.modified = mod
        self.anchor = None
        self._last_undo_kind = None
        self._doc_ver += 1
        self._scroll_to_cursor = True
        self.update_title()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append((list(self.lines), self.row, self.col, self.modified))
        if len(self._undo) > self._max_undo:
            self._undo.pop(0)
        lines, row, col, mod = self._redo.pop()
        self.lines = lines if lines else [""]
        self.row = max(0, min(len(self.lines) - 1, row))
        self.col = max(0, min(len(self.lines[self.row]), col))
        self.modified = mod
        self.anchor = None
        self._last_undo_kind = None
        self._doc_ver += 1
        self._scroll_to_cursor = True
        self.update_title()
        return True

    # ---- editing ----
    def _insert_raw(self, s, kind="insert", coalesce=False):
        if not s:
            return
        if self._sel():
            self._push_undo(kind=kind, coalesce=False)     # typing over a selection: one undo step
            self._del_sel_raw()
        else:
            self.anchor = None
            self._push_undo(kind=kind, coalesce=coalesce)
        s = s.replace("\r\n", "\n")
        line = self.lines[self.row]
        parts = s.split("\n")
        rest = line[self.col:]
        self.lines[self.row] = line[:self.col] + parts[0]
        for p in parts[1:]:
            self.row += 1
            self.lines.insert(self.row, p)
        self.col = len(self.lines[self.row])
        self.lines[self.row] += rest
        self._doc_ver += 1
        self._scroll_to_cursor = True
        if not self.modified:
            self.modified = True
            self.update_title()

    def insert(self, s):
        self._insert_raw(s, kind="insert", coalesce=False)

    # ---- selection ----
    def _sel(self):
        """((r0, c0), (r1, c1)) of the selection, in order, or None."""
        a = self.anchor
        if a is None:
            return None
        a = textsel.clamp(self.lines, a)
        if a == (self.row, self.col):
            return None
        return textsel.order(a, (self.row, self.col))

    def selected_text(self):
        sel = self._sel()
        return textsel.text(self.lines, sel[0], sel[1]) if sel else ""

    def _del_sel_raw(self):
        sel = self._sel()
        self.anchor = None
        if not sel:
            return False
        (r0, c0), (r1, c1) = sel
        self.lines[r0:r1 + 1] = [self.lines[r0][:c0] + self.lines[r1][c1:]]
        self.row, self.col = r0, c0
        self._doc_ver += 1
        self._scroll_to_cursor = True
        return True

    def delete_selection(self):
        """Remove the selected text as one undo step; False if nothing is selected."""
        if not self._sel():
            return False
        self._push_undo(kind="del_sel", coalesce=False)
        self._del_sel_raw()
        if not self.modified:
            self.modified = True
            self.update_title()
        return True

    def select_all(self):
        self.anchor = (0, 0)
        self.row = len(self.lines) - 1
        self.col = len(self.lines[self.row])
        self._scroll_to_cursor = True

    def select_word(self):
        a, b = textsel.word(self.lines[self.row], self.col)
        if b > a:
            self.anchor = (self.row, a)
            self.col = b

    def select_line(self):
        self.anchor = (self.row, 0)
        if self.row + 1 < len(self.lines):
            self.row, self.col = self.row + 1, 0
        else:
            self.col = len(self.lines[self.row])

    def copy(self):
        """Ctrl+C: the selection, or the whole line when nothing is selected."""
        if self._sel():
            clipboard.set(self.selected_text())
            ui.toast("copiado")
        else:
            clipboard.set(self.lines[self.row])
            ui.toast("linea copiada")

    def cut(self):
        """Ctrl+X: the selection, or the whole line when nothing is selected."""
        if self._sel():
            clipboard.set(self.selected_text())
            self.delete_selection()
            ui.toast("cortado")
        else:
            self.cut_line()

    def copy_all(self):
        clipboard.set("\n".join(self.lines))
        ui.toast("todo copiado")

    def paste(self):
        txt = clipboard.get()
        if txt:
            self._insert_raw(txt, kind="paste", coalesce=False)

    def insert_date(self):
        t = time.localtime()
        self._insert_raw("%02d:%02d %02d/%02d/%04d" % (t[3], t[4], t[2], t[1], t[0]), kind="date", coalesce=False)

    def toggle_wrap(self):
        self.wrap = not self.wrap
        self.left_col = 0
        self._vis_key = None
        self._layout_key = None
        self._scroll_to_cursor = True

    def set_zoom(self, px):
        px = max(10, min(24, int(px)))
        if px != self.size_px:
            self.size_px = px
            self._font_key = None
            self._vis_key = None
            self._layout_key = None
            self._scroll_to_cursor = True

    def zoom(self, d):
        self.set_zoom(self.size_px + d)

    # ---- find & replace ----
    def open_find(self, mode="find"):
        self.find_mode = mode
        if self.last_find and not self.find_field.text:
            self.find_field.set(self.last_find)
        if mode == "replace" and self.find_field.text:
            self.find_field.focus = False
            self.repl_field.focus = True
        else:
            self.find_field.focus = True
            self.repl_field.focus = False
        self._layout_key = None
        self._scroll_to_cursor = True

    def close_find(self):
        self.find_mode = None
        self.find_field.focus = False
        self.repl_field.focus = False
        self._layout_key = None

    def ask_find(self):
        self.open_find("find")

    def find_next(self, backward=False):
        word = self.find_field.text if self.find_mode else self.last_find
        if self.find_mode:
            self.last_find = word
        if not word:
            return
        w_low = word.lower()
        n = len(self.lines)
        if backward:
            for k in range(n + 1):
                r = (self.row - k) % n
                end = self.col if k == 0 else len(self.lines[r])
                j = self.lines[r].lower().rfind(w_low, 0, end)
                if j >= 0:
                    self.row, self.col = r, j
                    self.anchor = None
                    self._scroll_to_cursor = True
                    return
        else:
            for k in range(n + 1):
                r = (self.row + k) % n
                start = self.col + 1 if k == 0 else 0
                j = self.lines[r].lower().find(w_low, start)
                if j >= 0:
                    self.row, self.col = r, j
                    self.anchor = None
                    self._scroll_to_cursor = True
                    return
        ui.toast('no se encontro "%s"' % word)

    def ask_replace(self):
        self.open_find("replace")

    def replace_one(self):
        old = self.find_field.text if self.find_mode else self.last_find
        new = self.repl_field.text
        if not old:
            return
        self.last_find = old
        line = self.lines[self.row]
        if line[self.col:self.col + len(old)].lower() != old.lower():
            self.find_next()
            line = self.lines[self.row]
            if line[self.col:self.col + len(old)].lower() != old.lower():
                return
        self._push_undo(kind="replace", coalesce=False)
        self.anchor = None
        self.lines[self.row] = line[:self.col] + new + line[self.col + len(old):]
        self.col += len(new)
        self._doc_ver += 1
        self._scroll_to_cursor = True
        if not self.modified:
            self.modified = True
            self.update_title()
        _sfx("click")
        self.find_next()

    def _replace_all_from_bar(self):
        old = self.find_field.text
        if not old:
            ui.toast("Escribe el texto a buscar")
            return
        self.last_find = old
        self.replace_all(old, self.repl_field.text)

    def replace_all(self, old, new):
        if not old:
            return
        count = sum(line.count(old) for line in self.lines)
        if count > 0:
            self._push_undo(kind="replace_all", coalesce=False)
            self.anchor = None
            self.lines = [line.replace(old, new) for line in self.lines]
            self.col = min(self.col, len(self.lines[self.row]))
            self._doc_ver += 1
            self._scroll_to_cursor = True
            self.modified = True
            self.update_title()
        _sfx("click")
        ui.toast("%d reemplazos" % count)

    # ---- layout: logical lines -> rows on screen ----
    def _sync_metrics(self):
        key = (self.size_px, ui.SCALE)
        if key != self._font_key:
            self._font = ui.font(self.size_px, mono=True)
            self._cw = max(5, self._font.size("M")[0])
            self._lh = self._font.get_height() + 3
            self._font_key = key
            self._vis_key = None

    def font(self):
        self._sync_metrics()
        return self._font

    def cw(self):
        self._sync_metrics()
        return self._cw

    def lh(self):
        self._sync_metrics()
        return self._lh

    def cols(self):
        self._sync_metrics()
        return max(10, self._text_rect.w // self._cw) if self.wrap else 100000

    def rows_on_screen(self):
        self._sync_metrics()
        return max(1, self._text_rect.h // self._lh)

    def visual(self):
        """[(line index, start column)] for every row shown."""
        cols = self.cols()
        out = []
        for i, line in enumerate(self.lines):
            if not line or not self.wrap:
                out.append((i, 0))
            else:
                n = len(line)
                for start in range(0, n, cols):
                    out.append((i, start))
                if n % cols == 0:
                    out.append((i, n))
        return out or [(0, 0)]

    def _get_visual(self):
        cols = self.cols()
        vkey = (self._doc_ver, self.wrap, cols)
        if vkey != self._vis_key:
            self._vis = self.visual()
            self._vis_key = vkey
            self._cur_key = None
        return self._vis

    def cursor_row(self, vis):
        if not vis:
            return 0
        cols = self.cols()
        target = self.row
        lo, hi = 0, len(vis) - 1
        first = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if vis[mid][0] < target:
                lo = mid + 1
            else:
                first = mid
                hi = mid - 1
        line_len = len(self.lines[target])
        for k in range(first, len(vis)):
            i, start = vis[k]
            if i != target:
                break
            if start <= self.col < start + cols:
                return k
            if self.col == line_len and (k + 1 == len(vis) or vis[k + 1][0] != i):
                return k
        return first

    def _get_cursor_row(self, vis):
        ckey = (self._vis_key, self.row, self.col)
        if ckey != self._cur_key:
            self._cur_row = self.cursor_row(vis)
            self._cur_key = ckey
        return self._cur_row

    def _get_stats(self):
        if self._stats_ver != self._doc_ver:
            words = 0
            chars = 0
            for line in self.lines:
                words += len(line.split())
                chars += len(line)
            self._stats = (len(self.lines), words, chars)
            self._stats_ver = self._doc_ver
        return self._stats

    def _get_matches(self):
        q = self.last_find
        if not q:
            self._match_ver = self._doc_ver
            self._match_query = ""
            self._matches = []
            return self._matches
        if self._match_ver == self._doc_ver and self._match_query == q:
            return self._matches
        ql = q.lower()
        qlen = len(ql)
        out = []
        for r, line in enumerate(self.lines):
            low = line.lower()
            pos = low.find(ql, 0)
            while pos >= 0:
                out.append((r, pos))
                if len(out) >= 2000:
                    break
                pos = low.find(ql, pos + qlen)
            if len(out) >= 2000:
                break
        self._match_ver = self._doc_ver
        self._match_query = q
        self._matches = out
        return out

    def _layout(self, force=False):
        w, h = self.win.w, self.win.h
        lkey = (w, h, self.find_mode, self.modified, self.wrap, self.size_px, ui.SCALE)
        if not force and lkey == self._layout_key:
            return
        self._layout_key = lkey
        self.menu.rect.w = w

        f = ui.FONT()
        tb_y = self.menu.rect.h
        by = tb_y + 5
        bh = 26

        # Right-side zoom group (when wide enough)
        right_edge = w - 8
        self._zoom_lbl_rect = None
        right_btns = []
        if w >= 540:
            plus_w = 26
            lbl_w = max(36, ui.width("24px", f) + 10)
            minus_w = 26
            zx = right_edge - plus_w - lbl_w - minus_w - 4
            right_btns.append(ui.Button((zx, by, minus_w, bh), "-", lambda: self.zoom(-2)))
            self._zoom_lbl_rect = pygame.Rect(zx + minus_w + 2, by, lbl_w, bh)
            right_btns.append(ui.Button((zx + minus_w + 2 + lbl_w + 2, by, plus_w, bh), "+", lambda: self.zoom(2)))
            right_edge = zx - 8

        # Left-side toolbar buttons, ordered by priority so narrow windows stay clean
        specs = [
            ("Nuevo", self.new, False),
            ("Abrir", self.ask_open, False),
            ("Guardar", self.save, self.modified),
            ("Deshacer", self.undo, False),
            ("Buscar", lambda: self.open_find("find"), self.find_mode == "find"),
            ("Reempl.", lambda: self.open_find("replace"), self.find_mode == "replace"),
            ("Ajuste", self.toggle_wrap, self.wrap),
        ]
        btns = []
        x = 8
        for label, cb, prim in specs:
            bw = max(46, ui.width(label, f) + 16)
            if x + bw > right_edge:
                break
            btns.append(ui.Button((x, by, bw, bh), label, cb, primary=prim))
            x += bw + 5
        btns.extend(right_btns)
        self._tb_buttons = btns

        # Find / Replace bar geometry
        top_y = tb_y + self._tb_h + 6
        if self.find_mode in ("find", "replace"):
            fb_y = tb_y + self._tb_h + 4
            fb_h = 34 if self.find_mode == "find" else 68
            fb_w = max(180, w - 16)
            self._fb_rect = pygame.Rect(8, fb_y, fb_w, fb_h)
            ry = fb_y + 4
            close_w, nav_w, count_w = 26, 26, 52
            fw = max(60, fb_w - 16 - count_w - nav_w * 2 - close_w - 18)
            self.find_field.rect = pygame.Rect(14, ry, fw, 26)
            bx = self.find_field.rect.right + count_w + 8
            self._find_btns = [
                ui.Button((bx, ry, nav_w, 26), "<", lambda: self.find_next(True)),
                ui.Button((bx + nav_w + 4, ry, nav_w, 26), ">", lambda: self.find_next(False)),
                ui.Button((self._fb_rect.right - close_w - 6, ry, close_w, 26), "X", self.close_find),
            ]
            if self.find_mode == "replace":
                ry2 = fb_y + 38
                b2_w = max(56, ui.width("Todo", f) + 14)
                b1_w = max(66, ui.width("Reempl.", f) + 16)
                rw = max(60, fb_w - 16 - b1_w - b2_w - 14)
                self.repl_field.rect = pygame.Rect(14, ry2, rw, 26)
                self._repl_btns = [
                    ui.Button((self.repl_field.rect.right + 6, ry2, b1_w, 26), "Reempl.", self.replace_one),
                    ui.Button((self.repl_field.rect.right + 6 + b1_w + 4, ry2, b2_w, 26), "Todo", self._replace_all_from_bar, primary=True),
                ]
            else:
                self._repl_btns = []
            top_y = fb_y + fb_h + 6
        else:
            self._fb_rect = pygame.Rect(0, 0, 0, 0)
            self._find_btns = []
            self._repl_btns = []

        bot_y = h - self._sb_h - 6
        self._sheet_rect = pygame.Rect(8, top_y, max(100, w - 16), max(40, bot_y - top_y))
        pad_x, pad_y = 12, 8
        self._text_rect = pygame.Rect(
            self._sheet_rect.x + pad_x,
            self._sheet_rect.y + pad_y,
            max(40, self._sheet_rect.w - pad_x * 2 - 12),
            max(20, self._sheet_rect.h - pad_y * 2),
        )
        self._sb_rect = pygame.Rect(
            self._sheet_rect.right - 11,
            self._sheet_rect.y + 6,
            6,
            max(16, self._sheet_rect.h - 12),
        )
        self._vis_key = None

    def resized(self, w, h):
        self.menu.rect.w = w
        self._layout_key = None
        self._vis_key = None
        self._scroll_to_cursor = True
        self._layout()

    def _get_line_highlight(self, w, h):
        mode = getattr(T, "mode", "claro")
        key = (mode, tuple(T.ACCENT), w, h)
        if key != self._line_hl_key or self._line_hl is None:
            s = pygame.Surface((w, h), SRCALPHA)
            s.fill((0, 0, 0, 0))
            alpha = 26 if glass.is_dark() else 18
            s.fill(tuple(T.ACCENT[:3]) + (alpha,))
            self._line_hl = s
            self._line_hl_key = key
        return self._line_hl

    # ---- drawing ----
    def draw(self, surf):
        self._sync_metrics()
        self._layout()
        w, h = self.win.w, self.win.h
        f, lh, cw = self._font, self._lh, self._cw
        contrast = glass.is_contrast()

        surf.fill(T.WIN_BG)

        # Editor Liquid Glass sheet
        sr = self._sheet_rect
        tr = self._text_rect
        ui.box(surf, sr, T.FIELD, T.FIELD_BORDER, 10)

        vis = self._get_visual()
        cur = self._get_cursor_row(vis)
        n = self.rows_on_screen()
        max_top = max(0, len(vis) - n)
        if self._scroll_to_cursor:
            self.top = min(self.top, cur)
            self.top = max(self.top, cur - n + 1)
            self._scroll_to_cursor = False
        self.top = max(0, min(max_top, self.top))

        vis_cols = max(1, tr.w // cw)
        if not self.wrap:
            if self.col < self.left_col:
                self.left_col = self.col
            elif self.col >= self.left_col + vis_cols:
                self.left_col = self.col - vis_cols + 1
        else:
            self.left_col = 0

        # Active line subtle Liquid Glass highlight
        if self.top <= cur < self.top + n:
            hy = tr.y + (cur - self.top) * lh
            if not contrast:
                hl = self._get_line_highlight(sr.w - 16, lh)
                surf.blit(hl, (sr.x + 8, hy))
            pygame.draw.rect(surf, T.ACCENT, (sr.x + 4, hy + 2, 3, max(4, lh - 4)), 0, 2)

        # Match highlights (only when Find bar is open and query non-empty)
        q = self.last_find if self.find_mode else ""
        qlen = len(q)
        matches = self._get_matches() if q else []
        match_by_row = None
        if matches:
            match_by_row = {}
            for mr, mc in matches:
                lst = match_by_row.get(mr)
                if lst is None:
                    match_by_row[mr] = [mc]
                else:
                    lst.append(mc)

        # Visible text rows & caret
        sel = self._sel()
        editor_focused = not (self.find_mode and (self.find_field.focus or self.repl_field.focus))
        for k in range(n):
            j = self.top + k
            if j >= len(vis):
                break
            i, start = vis[j]
            line = self.lines[i]
            view_start = start + (self.left_col if not self.wrap else 0)
            row_y = tr.y + k * lh
            slice_end = view_start + vis_cols + 2
            chunk = line[view_start:slice_end]

            if sel:
                last = j + 1 >= len(vis) or vis[j + 1][0] != i
                row_end = len(line) if last else vis[j + 1][1]
                sp = textsel.span(view_start, row_end, sel, i, len(line), last)
                if sp:
                    s0, s1, brk = sp
                    sx0 = tr.x + ui.width(line[view_start:s0], f)
                    sx1 = tr.x + ui.width(line[view_start:s1], f) + (cw // 2 if brk else 0)
                    sx0, sx1 = max(tr.x, sx0), min(tr.right, sx1)
                    if sx1 > sx0:
                        pygame.draw.rect(surf, T.SELECT, (sx0, row_y, sx1 - sx0, lh - 1))

            active_slices = []
            if match_by_row and i in match_by_row:
                for mc in match_by_row[i]:
                    me = mc + qlen
                    if me <= view_start or mc >= slice_end:
                        continue
                    hs = max(0, mc - view_start)
                    he = min(len(chunk), me - view_start)
                    if he > hs:
                        hx = tr.x + ui.width(chunk[:hs], f)
                        hw = max(4, ui.width(chunk[hs:he], f))
                        hw = min(hw, tr.right - hx)
                        if hw > 0:
                            active_m = (i == self.row and mc == self.col)
                            hl_col = T.ACCENT if active_m else T.SELECT
                            pygame.draw.rect(surf, hl_col, (hx - 1, row_y, hw + 2, lh - 2), 0, 4)
                            if active_m:
                                active_slices.append((hx, chunk[hs:he]))

            if chunk:
                img = ui.render(chunk, T.TEXT, f)
                surf.blit(img, (tr.x, row_y + 1), (0, 0, min(img.get_width(), tr.w), img.get_height()))
                for hx, seg in active_slices:
                    aimg = ui.render(seg, T.ACCENT_TEXT, f)
                    aw = min(aimg.get_width(), max(0, tr.right - hx))
                    if aw > 0:
                        surf.blit(aimg, (hx, row_y + 1), (0, 0, aw, aimg.get_height()))

            if j == cur and self.col >= view_start:
                cx = tr.x + ui.width(line[view_start:self.col], f)
                if tr.x <= cx <= tr.right:
                    caret_col = (T.TEXT if contrast else T.ACCENT) if editor_focused else T.MUTED
                    pygame.draw.line(surf, caret_col, (cx, row_y + 1), (cx, row_y + lh - 3), 2)

        # Vertical macOS pill scrollbar
        if len(vis) > n:
            sbr = self._sb_rect
            track_h = max(12, sbr.h)
            th = max(20, track_h * n // len(vis))
            ty = sbr.y + (track_h - th) * self.top // max(1, len(vis) - n)
            self._sb_thumb = pygame.Rect(sbr.x, ty, sbr.w, th)
            thumb_col = T.ACCENT if self._sb_drag else (T.TEXT if self._sb_hover else T.MUTED)
            pygame.draw.rect(surf, thumb_col, self._sb_thumb, 0, 3)
        else:
            self._sb_thumb = pygame.Rect(0, 0, 0, 0)

        # Liquid Glass toolbar
        tb_y = self.menu.rect.h
        pygame.draw.rect(surf, T.TITLE_BG, (0, tb_y, w, self._tb_h))
        if not contrast:
            surf.blit(glass.panel(w, self._tb_h, radius=0, alpha=145, border=False), (0, tb_y))
        pygame.draw.line(surf, T.DIVIDER, (0, tb_y + self._tb_h - 1), (w, tb_y + self._tb_h - 1))
        for btn in self._tb_buttons:
            btn.draw(surf)
        if self._zoom_lbl_rect is not None:
            zr = self._zoom_lbl_rect
            sf = ui.FONT()
            ui.text(surf, "%dpx" % self.size_px, zr.centerx, zr.y + (zr.h - sf.get_height()) // 2, T.MUTED, sf, center=True)

        # Inline Find / Replace bar
        if self.find_mode:
            ui.box(surf, self._fb_rect, T.TITLE_BG, T.FIELD_BORDER if contrast else T.DIVIDER, 10)
            self.find_field.draw(surf)
            sf = ui.FONT()
            q_now = self.find_field.text
            if q_now:
                ms = self._get_matches()
                idx = 0
                for mi, (mr, mc) in enumerate(ms):
                    if mr == self.row and mc == self.col:
                        idx = mi + 1
                        break
                    if mr > self.row or (mr == self.row and mc > self.col):
                        break
                badge = "%d/%d" % (idx, len(ms)) if ms else "0/0"
                bcol = T.RED if not ms else T.MUTED
            else:
                badge, bcol = "", T.MUTED
            if badge:
                ui.text(surf, badge, self.find_field.rect.right + 8,
                        self.find_field.rect.y + (26 - sf.get_height()) // 2, bcol, sf, max_w=46)
            for btn in self._find_btns:
                btn.draw(surf)
            if self.find_mode == "replace":
                self.repl_field.draw(surf)
                for btn in self._repl_btns:
                    btn.draw(surf)

        # Sleek Liquid Glass status bar
        sb_y = h - self._sb_h
        pygame.draw.rect(surf, T.TITLE_BG, (0, sb_y, w, self._sb_h))
        pygame.draw.line(surf, T.DIVIDER, (0, sb_y), (w, sb_y))
        sf = ui.FONT()
        ty = sb_y + (self._sb_h - sf.get_height()) // 2

        # Wrap toggle pill on right
        wrap_lbl = "Ajuste" if self.wrap else "Sin ajuste"
        ww = max(58, ui.width(wrap_lbl, sf) + 16)
        self._wrap_pill_rect = pygame.Rect(w - ww - 8, sb_y + 3, ww, self._sb_h - 6)
        pill_bg = T.BUTTON_HI if self._wrap_pill_hover else T.BUTTON
        ui.box(surf, self._wrap_pill_rect, pill_bg, T.FIELD_BORDER if contrast else None, 6)
        ui.text(surf, wrap_lbl, self._wrap_pill_rect.centerx, ty, T.TEXT, sf, center=True)

        # Modified status dot + label
        dot_col = T.YELLOW if self.modified else T.GREEN
        pygame.draw.circle(surf, dot_col, (16, sb_y + self._sb_h // 2), 4)
        mod_txt = "Modificado" if self.modified else ("Guardado" if self.path else "Nuevo")
        x = 26
        x += ui.text(surf, mod_txt, x, ty, T.TEXT if self.modified else T.MUTED, sf) + 12

        # Cursor position & counts
        n_lin, n_pal, n_car = self._get_stats()
        pos_str = "Ln %d, Col %d" % (self.row + 1, self.col + 1)
        if sel:
            pos_str += "  (%d sel.)" % len(self.selected_text())
        x += ui.text(surf, pos_str, x, ty, T.TEXT, sf) + 14

        avail = self._wrap_pill_rect.x - x - 8
        if avail > 60:
            stats_full = "%d lin  %d pal  %d car" % (n_lin, n_pal, n_car)
            stats_short = "%d pal  %d car" % (n_pal, n_car)
            shown = stats_full if ui.width(stats_full, sf) <= avail else stats_short
            ui.text(surf, shown, x, ty, T.MUTED, sf, max_w=avail)

        self.menu.draw(surf)

    # ---- events ----
    def _pos_to_cursor(self, pos):
        vis = self._get_visual()
        lh = self._lh
        tr = self._text_rect
        j = max(0, min(len(vis) - 1, self.top + max(0, pos[1] - tr.y) // lh))
        i, start = vis[j]
        line = self.lines[i]
        view_start = start + (self.left_col if not self.wrap else 0)
        cols = self.cols()
        seg = line[view_start:view_start + cols]
        rel_x = max(0, pos[0] - tr.x)
        f = self._font
        col_off = 0
        for idx in range(len(seg)):
            w_next = ui.width(seg[:idx + 1], f)
            w_prev = ui.width(seg[:idx], f) if idx else 0
            if rel_x < (w_prev + w_next) // 2:
                break
            col_off = idx + 1
        return i, min(len(line), view_start + col_off)

    def event(self, ev, pos):
        if self.menu.event(ev, pos):
            return True

        self._sync_metrics()
        self._layout()

        # Selecting text with the mouse held down
        if self._mouse_sel:
            if ev.type == pygame.MOUSEMOTION and pos:
                tr = self._text_rect
                if pos[1] < tr.y and self.top > 0:
                    self.top -= 1
                elif pos[1] >= tr.bottom:
                    max_top = max(0, len(self._get_visual()) - self.rows_on_screen())
                    self.top = min(max_top, self.top + 1)
                cell = self._pos_to_cursor(pos)
                if cell != (self.row, self.col):
                    self.row, self.col = cell
                    return True
                return False
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._mouse_sel = False
                if self.anchor == (self.row, self.col):
                    self.anchor = None
                return True

        # Active scrollbar dragging
        if self._sb_drag:
            if ev.type == pygame.MOUSEMOTION and pos:
                vis = self._get_visual()
                n = self.rows_on_screen()
                max_top = max(0, len(vis) - n)
                denom = max(1, self._sb_rect.h - self._sb_thumb.h)
                rel = max(0, min(denom, pos[1] - self._sb_drag_off - self._sb_rect.y))
                self.top = round(rel * max_top / denom) if max_top else 0
                self._scroll_to_cursor = False
                return True
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._sb_drag = False
                return True

        # Toolbar & status bar hover / clicks
        used_tb = False
        for btn in self._tb_buttons:
            if btn.event(ev, pos):
                used_tb = True
                if ev.type != pygame.MOUSEMOTION:
                    return True
        if used_tb:
            return True

        if ev.type == pygame.MOUSEMOTION:
            changed = False
            nh_wrap = ui.inside(self._wrap_pill_rect, pos)
            if nh_wrap != self._wrap_pill_hover:
                self._wrap_pill_hover = nh_wrap
                changed = True
            nh_sb = self._sb_thumb.w > 0 and self._sb_thumb.collidepoint(pos) if pos else False
            if nh_sb != self._sb_hover:
                self._sb_hover = nh_sb
                changed = True
            if self.find_mode:
                for btn in self._find_btns + self._repl_btns:
                    if btn.event(ev, pos):
                        changed = True
            return changed

        # Find / Replace bar events
        if self.find_mode:
            if ev.type == pygame.KEYDOWN:
                k, c = ev.key, ui.ctrl(ev)
                if k == pygame.K_ESCAPE:
                    self.close_find()
                    return True
                if c and k == pygame.K_f:
                    self.open_find("find")
                    return True
                if c and k == pygame.K_h:
                    self.open_find("replace")
                    return True
                if k == pygame.K_F3:
                    self.find_next(ui.shift(ev))
                    return True
                if k == pygame.K_TAB and self.find_mode == "replace" and (self.find_field.focus or self.repl_field.focus):
                    self.find_field.focus = not self.find_field.focus
                    self.repl_field.focus = not self.find_field.focus
                    return True
                if self.find_field.focus:
                    if k == pygame.K_RETURN:
                        self.last_find = self.find_field.text
                        self.find_next(ui.shift(ev))
                        return True
                    prev = self.find_field.text
                    if self.find_field.event(ev, pos):
                        if self.find_field.text != prev:
                            self.last_find = self.find_field.text
                            if self.last_find:
                                self._jump_nearest_match()
                        return True
                if self.repl_field.focus:
                    if self.repl_field.event(ev, pos):
                        return True
            if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                for btn in self._find_btns + self._repl_btns:
                    if btn.event(ev, pos):
                        return True
                if self.find_field.event(ev, pos):
                    if ev.type == pygame.MOUSEBUTTONDOWN:
                        self.repl_field.focus = False
                    return True
                if self.find_mode == "replace" and self.repl_field.event(ev, pos):
                    if ev.type == pygame.MOUSEBUTTONDOWN:
                        self.find_field.focus = False
                    return True
                if pos and self._fb_rect.collidepoint(pos):
                    return True

        # Mouse interactions on status bar, scrollbar, and editor sheet
        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            if ev.button == 1 and ui.inside(self._wrap_pill_rect, pos):
                _sfx("click")
                self.toggle_wrap()
                return True
            if ev.button in (4, 5) and self._sheet_rect.collidepoint(pos):
                vis = self._get_visual()
                max_top = max(0, len(vis) - self.rows_on_screen())
                self.top = max(0, min(max_top, self.top + (-3 if ev.button == 4 else 3)))
                self._scroll_to_cursor = False
                return True
            if ev.button == 1 and self._sb_thumb.w > 0 and self._sb_rect.inflate(6, 0).collidepoint(pos):
                vis = self._get_visual()
                n = self.rows_on_screen()
                max_top = max(0, len(vis) - n)
                if self._sb_thumb.collidepoint(pos):
                    self._sb_drag = True
                    self._sb_drag_off = pos[1] - self._sb_thumb.y
                elif pos[1] < self._sb_thumb.y:
                    self.top = max(0, self.top - n)
                else:
                    self.top = min(max_top, self.top + n)
                self._scroll_to_cursor = False
                return True
            if ev.button == 1 and self._sheet_rect.collidepoint(pos):
                self.find_field.focus = False
                self.repl_field.focus = False
                cell = self._pos_to_cursor(pos)
                if ui.shift(ev):
                    if self.anchor is None:
                        self.anchor = (self.row, self.col)
                    self.row, self.col = cell
                else:
                    clicks = self._clicks.click(cell)
                    self.row, self.col = cell
                    self.anchor = None
                    if clicks == 2:
                        self.select_word()
                    elif clicks == 3:
                        self.select_line()
                    else:
                        self.anchor = cell
                        self._mouse_sel = True
                self._last_undo_kind = None
                self._scroll_to_cursor = True
                return True

        if ev.type != pygame.KEYDOWN:
            return False

        k, c = ev.key, ui.ctrl(ev)
        if k in _MOVE_KEYS:
            if ui.shift(ev):
                if self.anchor is None:
                    self.anchor = (self.row, self.col)
            else:
                sel = self._sel()
                self.anchor = None
                if sel and k in (pygame.K_LEFT, pygame.K_RIGHT) and not c:
                    self.row, self.col = sel[0] if k == pygame.K_LEFT else sel[1]
                    self._scroll_to_cursor = True
                    return True      # an arrow drops the selection at its edge
        line = self.lines[self.row]
        if c and k == pygame.K_s:
            self.save()
        elif c and k == pygame.K_o:
            self.ask_open()
        elif c and k == pygame.K_n:
            self.new()
        elif c and k == pygame.K_z:
            if ui.shift(ev):
                self.redo()
            else:
                self.undo()
        elif c and k == pygame.K_y:
            self.redo()
        elif c and k == pygame.K_f:
            self.open_find("find")
        elif c and k == pygame.K_h:
            self.open_find("replace")
        elif c and k == pygame.K_v:
            self.paste()
        elif c and k == pygame.K_a:
            self.select_all()
        elif c and k == pygame.K_c:
            self.copy()
        elif c and k == pygame.K_x:
            self.cut()
        elif c and k in (pygame.K_EQUALS, pygame.K_PLUS):
            self.zoom(2)
        elif c and k == pygame.K_MINUS:
            self.zoom(-2)
        elif c and k == pygame.K_0:
            self.set_zoom(13)
        elif k == pygame.K_F3:
            self.find_next(ui.shift(ev))
        elif k == pygame.K_F5:
            self.insert_date()
        elif k == pygame.K_RETURN:
            self._insert_raw("\n", kind="newline", coalesce=False)
        elif k == pygame.K_TAB:
            self._insert_raw("    ", kind="tab", coalesce=False)
        elif k in (pygame.K_BACKSPACE, pygame.K_DELETE) and self.delete_selection():
            pass
        elif k == pygame.K_BACKSPACE:
            if self.col:
                self._push_undo(kind="bs", coalesce=True)
                self.lines[self.row] = line[:self.col - 1] + line[self.col:]
                self.col -= 1
                self._doc_ver += 1
                if not self.modified:
                    self.modified = True
                    self.update_title()
            elif self.row:
                self._push_undo(kind="bs_line", coalesce=False)
                self.col = len(self.lines[self.row - 1])
                self.lines[self.row - 1] += line
                del self.lines[self.row]
                self.row -= 1
                self._doc_ver += 1
                if not self.modified:
                    self.modified = True
                    self.update_title()
        elif k == pygame.K_DELETE:
            if self.col < len(line):
                self._push_undo(kind="del", coalesce=True)
                self.lines[self.row] = line[:self.col] + line[self.col + 1:]
                self._doc_ver += 1
                if not self.modified:
                    self.modified = True
                    self.update_title()
            elif self.row + 1 < len(self.lines):
                self._push_undo(kind="del_line", coalesce=False)
                self.lines[self.row] += self.lines.pop(self.row + 1)
                self._doc_ver += 1
                if not self.modified:
                    self.modified = True
                    self.update_title()
        elif k == pygame.K_LEFT:
            if self.col:
                self.col -= 1
            elif self.row:
                self.row -= 1
                self.col = len(self.lines[self.row])
        elif k == pygame.K_RIGHT:
            if self.col < len(line):
                self.col += 1
            elif self.row + 1 < len(self.lines):
                self.row += 1
                self.col = 0
        elif k == pygame.K_UP:
            self.row = max(0, self.row - 1)
        elif k == pygame.K_DOWN:
            self.row = min(len(self.lines) - 1, self.row + 1)
        elif k == pygame.K_HOME:
            if c:
                self.row = 0
            self.col = 0
        elif k == pygame.K_END:
            if c:
                self.row = len(self.lines) - 1
            self.col = len(self.lines[self.row])
        elif k == pygame.K_PAGEUP:
            self.row = max(0, self.row - self.rows_on_screen())
        elif k == pygame.K_PAGEDOWN:
            self.row = min(len(self.lines) - 1, self.row + self.rows_on_screen())
        elif ui.is_text_key(ev):
            self._insert_raw(ev.unicode, kind="type", coalesce=(ev.unicode != " "))
        else:
            return False

        self.col = min(self.col, len(self.lines[self.row]))
        self._scroll_to_cursor = True
        return True

    def _jump_nearest_match(self):
        ms = self._get_matches()
        if not ms:
            return
        for mr, mc in ms:
            if mr > self.row or (mr == self.row and mc >= self.col):
                self.row, self.col = mr, mc
                self._scroll_to_cursor = True
                return
        self.row, self.col = ms[0]
        self._scroll_to_cursor = True

    def cut_line(self):
        """Ctrl+X: the line goes to the clipboard and out of the text."""
        clipboard.set(self.lines[self.row] + "\n")
        self._push_undo(kind="cut", coalesce=False)
        self.anchor = None
        if len(self.lines) > 1:
            del self.lines[self.row]
            self.row = min(self.row, len(self.lines) - 1)
        else:
            self.lines[0] = ""
        self.col = 0
        self._doc_ver += 1
        if not self.modified:
            self.modified = True
            self.update_title()
        self._scroll_to_cursor = True
        ui.toast("linea cortada")

    def close(self):
        if self.modified and self.path:
            self.save()
        if self.modified and not getattr(self, "_force_close", False):
            from desktop import wm

            def answer(discard):
                if discard:
                    self._force_close = True
                    wm.wm.close(self.win)
            ui.confirm("Documento sin guardar", "El texto no se ha guardado. Cerrar sin guardar?", answer)
            return False
        return True
