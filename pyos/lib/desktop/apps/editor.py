# Editor: a macOS Liquid Glass code and text editor.
# Ctrl+S saves, Ctrl+O opens the bar path, Ctrl+F finds, Ctrl+G goes to line,
# Ctrl+Z/Ctrl+Y undo and redo, Ctrl+H replaces, F5 runs a .py file and shows
# its output below. Several files in tabs, a folder panel, and unsaved text is
# kept aside every few seconds so it survives a crash.
import os
import time
import _thread
import pygame
from kernel import sh, thread
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App

_CW_SCALE = None
_CW_VAL = 8
_LH_VAL = 16


def CW():
    global _CW_SCALE, _CW_VAL, _LH_VAL
    sc = getattr(ui, "SCALE", 1.0)
    if _CW_SCALE != sc:
        f = ui.MONO()
        _CW_VAL = max(5, f.size("M")[0])
        _LH_VAL = max(12, f.get_height() + 2)
        _CW_SCALE = sc
    return _CW_VAL


def LH():
    if _CW_SCALE != getattr(ui, "SCALE", 1.0):
        CW()
    return _LH_VAL


KEYWORDS = set(
    "and as assert async await break class continue def del elif else except finally for from global "
    "if import in is lambda nonlocal not or pass raise return try while with yield True False None".split()
)

BUILTINS = set(
    "abs all any bin bool bytes callable chr dict dir divmod enumerate eval filter float format "
    "getattr globals hasattr hash hex id input int isinstance issubclass iter len list locals map "
    "max min next object oct open ord pow print range repr reversed round set setattr slice sorted "
    "str sum super tuple type vars zip self cls Exception OSError ValueError TypeError KeyError IndexError".split()
)

SYNTAX_PALETTES = {
    "claro": {
        "kw": (155, 35, 147),
        "builtin": (52, 102, 168),
        "defname": (15, 104, 160),
        "str": (184, 62, 24),
        "num": (24, 108, 168),
        "comment": (94, 112, 118),
        "deco": (132, 86, 18),
        "op": (92, 98, 112),
        "text": (24, 26, 32),
        "gutter_bg": (242, 245, 250),
        "gutter_hi": (228, 236, 248),
        "line_hi": (239, 245, 253),
        "match": (255, 238, 158),
        "match_cur": (255, 206, 92),
    },
    "oscuro": {
        "kw": (252, 95, 163),
        "builtin": (103, 183, 255),
        "defname": (93, 216, 255),
        "str": (252, 160, 102),
        "num": (208, 191, 105),
        "comment": (122, 136, 146),
        "deco": (226, 178, 92),
        "op": (162, 170, 188),
        "text": (232, 236, 244),
        "gutter_bg": (32, 35, 45),
        "gutter_hi": (46, 52, 68),
        "line_hi": (48, 53, 66),
        "match": (96, 82, 34),
        "match_cur": (144, 108, 32),
    },
    "contraste": {
        "kw": (255, 255, 0),
        "builtin": (0, 255, 255),
        "defname": (120, 235, 255),
        "str": (110, 255, 110),
        "num": (255, 170, 255),
        "comment": (192, 192, 192),
        "deco": (255, 210, 90),
        "op": (220, 220, 255),
        "text": (255, 255, 255),
        "gutter_bg": (10, 10, 10),
        "gutter_hi": (36, 36, 36),
        "line_hi": (26, 26, 46),
        "match": (110, 110, 0),
        "match_cur": (180, 140, 0),
    },
}

_PY_CLUES = ("def ", "class ", "import ", "from ", "if __name__", "elif ", "try:", "except", "print(", "return ")


def _plain(text):
    """Without the terminal colour codes."""
    parts = text.split("\x1b[")
    return parts[0] + "".join([p[p.find("m") + 1:] for p in parts[1:]])


def _alnum(ch):                          # MicroPython has no str.isalnum
    return ch.isalpha() or ch.isdigit()


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _toast(msg):
    try:
        ui.toast(msg)
    except Exception:
        pass


RECOVERY = "/disk/.editor"
TAB_H = 28
TREE_W = 180
OUT_H = 150
# what belongs to one open file
DOC = ("path", "lines", "row", "col", "top", "left", "modified", "_undo", "_redo", "anchor", "_auto_py", "status", "typed", "saved_typed")


def _recovery_file(path):
    return RECOVERY + "/" + (path or "sin-nombre").strip("/").replace("/", "%")


class Editor(App):
    title = "Editor"
    size = (700, 460)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        self.path = path
        self.lines = [""]
        self.row = self.col = 0
        self.top = 0
        self.left = 0
        self.modified = False
        self.status = "Listo"
        self.find = ""

        self.bar = ui.Field((10, 7, 360, 26), path or "/disk/nuevo.txt", self.open_path, placeholder="/disk/archivo.py")
        self.btn_open = ui.Button((0, 7, 56, 26), "Abrir", lambda: self.open_path(self.bar.text.strip()))
        self.btn_save = ui.Button((0, 7, 68, 26), "Guardar", self.save)
        self.btn_find = ui.Button((0, 7, 64, 26), "Buscar", self._toggle_find)
        self.btn_run = ui.Button((0, 7, 68, 26), "Ejecutar", self.run)

        self.subbar = None  # None | "find" | "goto"
        self.find_field = ui.Field((0, 0, 220, 24), "", self._on_find_enter, placeholder="Buscar texto...")
        self.goto_field = ui.Field((0, 0, 140, 24), "", self._on_goto_enter, placeholder="Línea (ej. 25 o 25:4)")
        self.btn_find_prev = ui.Button((0, 0, 26, 24), "^", lambda: self._find_next(backward=True))
        self.btn_find_next = ui.Button((0, 0, 26, 24), "v", lambda: self._find_next(backward=False))
        self.btn_goto_ok = ui.Button((0, 0, 42, 24), "Ir", lambda: self._on_goto_enter(self.goto_field.text), primary=True)
        self.btn_sub_close = ui.Button((0, 0, 26, 24), "x", self._close_subbar)

        self._tok_cache = {}
        self._cache_sig = None
        self._auto_py = None
        self._find_matches = []
        self._find_cur = -1
        self._matches_dirty = True
        self._follow_cursor = True
        self._undo = []
        self._redo = []
        self.anchor = None               # selection: from here to the cursor
        self.typed = 0                   # edits so far (for autosave)
        self.saved_typed = 0
        self._saved_at = 0
        self._selecting = False
        self.docs = [None]               # the current one lives in self
        self.cur = 0
        self.tree = None                 # folder shown in the side panel
        self.tree_items = []
        self.tree_top = 0
        self.output = None               # lines of the last run, None: hidden
        self.out_top = 0
        self.running = None              # thread of the program being run
        self._pending = []
        self._dragging_sb = False
        self._sb_track = None

        self._toolbar_h = 40
        self._subbar_h = 34
        self._status_h = 24
        self._gutter_w = 50
        self.btn_tree = ui.Button((0, 7, 70, 26), "Carpeta", self.toggle_tree)
        self._layout()
        if path:
            self.load(path)
        else:
            self._recover(None)

    # ---- layout & metrics ----

    def _body_y(self):
        return self._toolbar_h + TAB_H + (self._subbar_h if self.subbar else 0)

    def _ox(self):
        return TREE_W if self.tree and self.win.w > TREE_W + 260 else 0

    def _end_y(self):
        """Where the text area ends (above the output panel and the status bar)."""
        return self.win.h - self._status_h - (OUT_H if self.output is not None else 0)

    def _compute_gutter_w(self):
        digits = max(3, len(str(len(self.lines))))
        return 14 + digits * CW() + 10

    def _layout(self):
        w = max(200, self.win.w)
        pad = 8
        bh = 26
        by = 7

        # Toolbar buttons collapse smoothly on narrow windows
        show_open = w >= 520
        show_run = w >= 450
        show_find = w >= 360
        btns = []
        if show_open:
            self.btn_open.label = "Abrir"
            self.btn_open.rect.w = 54
            btns.append(self.btn_open)
        self.btn_save.label = "Guardar" if w >= 310 else "G"
        self.btn_save.rect.w = 68 if w >= 310 else 30
        btns.append(self.btn_save)
        if show_find:
            self.btn_find.label = "Buscar" if w >= 410 else "F"
            self.btn_find.rect.w = 62 if w >= 410 else 28
            btns.append(self.btn_find)
        if show_run:
            self.btn_run.label = "Ejecutar" if w >= 590 else "Run"
            self.btn_run.rect.w = 68 if w >= 590 else 44
            btns.append(self.btn_run)

        for b in (self.btn_open, self.btn_save, self.btn_find, self.btn_run):
            b.visible = b in btns

        rx = w - pad
        for b in reversed(btns):
            b.rect.x = rx - b.rect.w
            b.rect.y = by
            b.rect.h = bh
            rx = b.rect.x - 6

        self.btn_tree.rect = pygame.Rect(pad, by, 70, bh)
        self.bar.rect = pygame.Rect(pad + 76, by, max(80, rx - pad - 76), bh)

        # Subbar layout
        sy = self._toolbar_h + TAB_H + 5
        self.btn_sub_close.rect = pygame.Rect(w - pad - 26, sy, 26, 24)
        if self.subbar == "find":
            self.btn_find_next.rect = pygame.Rect(self.btn_sub_close.rect.x - 32, sy, 26, 24)
            self.btn_find_prev.rect = pygame.Rect(self.btn_find_next.rect.x - 30, sy, 26, 24)
            fw = max(90, self.btn_find_prev.rect.x - 130)
            self.find_field.rect = pygame.Rect(68, sy, fw, 24)
        elif self.subbar == "goto":
            self.btn_goto_ok.rect = pygame.Rect(self.btn_sub_close.rect.x - 48, sy, 42, 24)
            gw = min(180, max(80, self.btn_goto_ok.rect.x - 96))
            self.goto_field.rect = pygame.Rect(88, sy, gw, 24)

        self._gutter_w = self._compute_gutter_w()

    def resized(self, w, h):
        self._layout()
        self._follow_cursor = True

    def rows(self):
        avail = self._end_y() - self._body_y() - 6
        return max(1, avail // LH())

    def cols(self):
        gw = self._compute_gutter_w()
        sb = 10 if len(self.lines) > self.rows() else 0
        avail = self.win.w - self._ox() - gw - 12 - sb
        return max(1, avail // CW())

    # ---- file I/O ----

    def load(self, path):
        try:
            with open(path) as f:
                self.lines = f.read().replace("\r\n", "\n").split("\n")
            if not self.lines:
                self.lines = [""]
            self.path = path
            self.bar.set(path)
            self.row = self.col = self.top = self.left = 0
            self.modified = False
            self._undo.clear()
            self._redo.clear()
            self.anchor = None
            self._tok_cache.clear()
            self._auto_py = None
            self._matches_dirty = True
            self._follow_cursor = True
            self._layout()
            self.status = "abierto %s (%d líneas)" % (path, len(self.lines))
            self._recover(path)
        except (OSError, UnicodeError) as e:
            _sfx("error")
            self.path, self.lines = None, [""]
            self.status = "no se pudo abrir: %s" % e
        self.win.set_title("Editor - " + (self.path or "sin nombre"))

    def open_path(self, path):
        path = (path or "").strip()
        if not path:
            return
        self.bar.focus = False
        for i in range(len(self.docs)):
            d = self.docs[i]
            if (self.path if i == self.cur else d["path"]) == path:
                self.switch(i)
                return
        if self.path or self.modified or len(self.lines) > 1 or self.lines[0]:
            self.new_tab()
        self.load(path)

    def _stash(self):
        self.docs[self.cur] = {k: getattr(self, k) for k in DOC}

    def _show(self, i):
        self.cur = i
        for k, v in self.docs[i].items():
            setattr(self, k, v)
        self.bar.set(self.path or "/disk/nuevo.txt")
        self._tok_cache.clear()
        self._matches_dirty = True
        self._follow_cursor = True
        self.win.set_title("Editor - " + (self.path or "sin nombre"))

    def switch(self, i):
        if i != self.cur:
            self._autosave()
            self._stash()
            self._show(i)

    def new_tab(self):
        self._autosave()
        self._stash()
        self.docs.append({"path": None, "lines": [""], "row": 0, "col": 0, "top": 0, "left": 0, "modified": False,
                          "_undo": [], "_redo": [], "anchor": None, "_auto_py": None, "status": "Listo", "typed": 0,
                          "saved_typed": 0})
        self._show(len(self.docs) - 1)

    def close_tab(self, i=None, force=False):
        self.switch(self.cur if i is None else i)
        if self.modified and not force:
            self._ask_unsaved(lambda: self.close_tab(None, True))
            return
        self._forget()
        if len(self.docs) == 1:
            self.new_tab()
            del self.docs[0]
            self.cur = 0
        else:
            del self.docs[self.cur]
            self._show(min(self.cur, len(self.docs) - 1))

    def _ask_unsaved(self, then):
        from desktop import wm
        from desktop.dialog import Dialog
        name = (self.path or "sin nombre").rsplit("/", 1)[-1]

        def done(choice):
            if choice == "save":
                self.save()
                if not self.modified:
                    then()
            elif choice == "drop":
                self.modified = False
                self._forget()
                then()
        wm.wm.dialog = Dialog(wm.wm, "Cambios sin guardar", "¿Guardar los cambios de %s?" % name, None,
                              (("Cancelar", False), ("Descartar", "drop"), ("Guardar", "save")), done)
        wm.wm.dirty = True

    def _forget(self):
        try:
            os.remove(_recovery_file(self.path))
        except OSError:
            pass

    def _autosave(self):
        if not self.modified or self.typed == self.saved_typed:
            return
        self.saved_typed = self.typed
        try:
            try:
                os.mkdir(RECOVERY)
            except OSError:
                pass
            with open(_recovery_file(self.path), "w") as f:
                f.write("\n".join(self.lines))
        except OSError:
            pass

    def _recover(self, path):
        try:
            with open(_recovery_file(path)) as f:
                text = f.read()
        except OSError:
            return
        if text != "\n".join(self.lines):
            self.lines = text.split("\n")
            self.modified = True
            self.status = "recuperado: cambios que no se guardaron"

    def toggle_tree(self):
        if self.tree:
            self.tree = None
        else:
            d = (self.path or "").rsplit("/", 1)[0]
            self.browse(d or "/disk")
        self._follow_cursor = True

    def browse(self, folder):
        try:
            found = [(e[0], e[1] & 0x4000) for e in os.ilistdir(folder) if not e[0].startswith(".")]
        except OSError as e:
            self.status = "no se pudo abrir la carpeta: %s" % e
            return
        found.sort(key=lambda e: (not e[1], e[0].lower()))
        self.tree, self.tree_top = folder, 0
        self.tree_items = ([("..", 1)] if folder != "/" else []) + found

    def tree_click(self, y):
        i = self.tree_top + (y - self._toolbar_h - 26) // 22
        if y >= self._toolbar_h + 26 and 0 <= i < len(self.tree_items):
            name, isdir = self.tree_items[i]
            if name == "..":
                self.browse(self.tree.rsplit("/", 1)[0] or "/")
            else:
                full = self.tree.rstrip("/") + "/" + name
                self.browse(full) if isdir else self.open_path(full)

    # ---- selection ----

    def selection(self):
        """((row, col), (row, col)) in order, or None."""
        if self.anchor is None or self.anchor == (self.row, self.col):
            return None
        r = min(self.anchor[0], len(self.lines) - 1)
        a = (r, min(self.anchor[1], len(self.lines[r])))
        b = (self.row, self.col)
        return (a, b) if a < b else (b, a)

    def selected_text(self):
        sel = self.selection()
        if not sel:
            return ""
        (r0, c0), (r1, c1) = sel
        if r0 == r1:
            return self.lines[r0][c0:c1]
        return "\n".join([self.lines[r0][c0:]] + self.lines[r0 + 1:r1] + [self.lines[r1][:c1]])

    def delete_selection(self):
        sel = self.selection()
        self.anchor = None
        if not sel:
            return False
        (r0, c0), (r1, c1) = sel
        self._push_undo(r0, self.lines[r0:r1 + 1], 1)
        self.lines[r0:r1 + 1] = [self.lines[r0][:c0] + self.lines[r1][c1:]]
        self.row, self.col = r0, c0
        self.modified = True
        self._follow_cursor = True
        self._invalidate_from(r0)
        return True

    def replace_all(self):
        from desktop import wm
        old = self.find_field.text or self.find or self.selected_text()
        if not old or "\n" in old:
            self._open_find()
            self.status = "escribe qué buscar y pulsa Ctrl+H"
            return

        def done(new):
            count = sum([ln.count(old) for ln in self.lines])
            if count:
                self._push_undo(0, self.lines[:], len(self.lines))
                self.lines = [ln.replace(old, new) for ln in self.lines]
                self.col = min(self.col, len(self.lines[self.row]))
                self.modified = True
                self._tok_cache.clear()
                self._matches_dirty = True
            self.status = "%d reemplazos" % count
            self.redraw()
        wm.wm.ask("Reemplazar todo", "Sustituir «%s» por:" % old[:30], "", done)

    # ---- running ----

    def tick(self, now_ms):
        dirty = False
        if self._pending:
            chunks, self._pending = self._pending, []
            parts = "".join(chunks).replace("\r", "").split("\n")
            self.output[-1] += parts[0]
            self.output += parts[1:]
            del self.output[:-500]
            self.out_top = max(0, len(self.output) - (OUT_H - 30) // LH())
            dirty = True
        if self.running is not None and self.running[1]:
            self.running = None
            dirty = True
        if time.ticks_diff(now_ms, self._saved_at) > 3000:
            self._saved_at = now_ms
            self._autosave()
        return dirty

    def stop(self):
        if self.running and not self.running[1] and self.running[0] is not None:
            thread.interrupt(self.running[0])

    def save(self):
        path = self.bar.text.strip() or self.path
        if not path:
            _sfx("error")
            self.status = "indica una ruta para guardar"
            _toast("Indica una ruta para guardar")
            return
        try:
            with open(path + ".tmp", "w") as f:
                f.write("\n".join(self.lines))
            try:
                os.rename(path + ".tmp", path)
            except OSError:
                os.remove(path)
                os.rename(path + ".tmp", path)
            self._forget()
            old_py = self._is_python()
            self.path = path
            self.bar.set(path)
            self.modified = False
            if old_py != self._is_python():
                self._tok_cache.clear()
            self.status = "guardado %s" % path
            self.win.set_title("Editor - " + path)
            _sfx("click")
            name = path.rsplit("/", 1)[-1] or path
            _toast("Guardado: " + name)
        except OSError as e:
            _sfx("error")
            self.status = "no se pudo guardar: %s" % e
            _toast("Error al guardar: %s" % e)

    # ---- syntax highlighting & per-line cache ----

    def _is_python(self):
        if self.path:
            return self.path.endswith(".py")
        bar_p = self.bar.text.strip()
        if bar_p.endswith(".py"):
            return True
        if self._auto_py is None:
            found = False
            limit = min(25, len(self.lines))
            for i in range(limit):
                s = self.lines[i].lstrip()
                if not s:
                    continue
                if s.startswith("#") or any(s.startswith(c) for c in _PY_CLUES) or "def " in s or "import " in s:
                    found = True
                    break
            self._auto_py = found
        return self._auto_py

    def _invalidate_line(self, row):
        self._tok_cache.pop(row, None)
        if row < 25:
            self._auto_py = None
        self._matches_dirty = True

    def _invalidate_from(self, row):
        if self._tok_cache:
            for k in [k for k in self._tok_cache if k >= row]:
                del self._tok_cache[k]
        if row < 25:
            self._auto_py = None
        self._matches_dirty = True

    def _tokenize_python(self, line, pal):
        """Return [(start_col, text_slice, color), ...] for one full Python line."""
        tokens = []
        i, n = 0, len(line)
        prev_word = ""
        kw_c = pal["kw"]
        bi_c = pal["builtin"]
        def_c = pal["defname"]
        str_c = pal["str"]
        num_c = pal["num"]
        com_c = pal["comment"]
        deco_c = pal["deco"]
        op_c = pal["op"]
        txt_c = pal["text"]

        while i < n:
            ch = line[i]
            if ch == " " or ch == "\t":
                j = i + 1
                while j < n and (line[j] == " " or line[j] == "\t"):
                    j += 1
                i = j
                continue
            if ch == "#":
                tokens.append((i, line[i:], com_c))
                break
            # String prefixes like f"...", r'...', b"..."
            if ch in "fFrRbBuU" and i + 1 < n and line[i + 1] in "'\"":
                q = line[i + 1]
                j = i + 2
                while j < n and line[j] != q:
                    j += 2 if line[j] == "\\" else 1
                j = min(n, j + 1)
                tokens.append((i, line[i:j], str_c))
                prev_word = ""
                i = j
                continue
            if ch in "'\"":
                j = i + 1
                while j < n and line[j] != ch:
                    j += 2 if line[j] == "\\" else 1
                j = min(n, j + 1)
                tokens.append((i, line[i:j], str_c))
                prev_word = ""
                i = j
                continue
            if ch == "@":
                j = i + 1
                while j < n and (_alnum(line[j]) or line[j] in "_."):
                    j += 1
                tokens.append((i, line[i:j], deco_c))
                prev_word = ""
                i = j
                continue
            if ch.isdigit():
                j = i + 1
                while j < n and (_alnum(line[j]) or line[j] in "._"):
                    j += 1
                tokens.append((i, line[i:j], num_c))
                prev_word = ""
                i = j
                continue
            if ch.isalpha() or ch == "_":
                j = i + 1
                while j < n and (_alnum(line[j]) or line[j] == "_"):
                    j += 1
                word = line[i:j]
                if word in KEYWORDS:
                    color = kw_c
                elif prev_word in ("def", "class"):
                    color = def_c
                elif word in BUILTINS:
                    color = bi_c
                else:
                    color = txt_c
                tokens.append((i, word, color))
                prev_word = word
                i = j
                continue
            j = i + 1
            while j < n and not (_alnum(line[j]) or line[j] in "_#'\"@ \t"):
                j += 1
            tokens.append((i, line[i:j], op_c))
            prev_word = ""
            i = j
        return tokens

    # ---- undo ----

    def _push_undo(self, r0, old_slice, new_count):
        self._undo.append((r0, old_slice, new_count, self.row, self.col))
        self._redo.clear()
        self.typed += 1
        if len(self._undo) > 200:
            del self._undo[0]

    def _do_undo(self, redo=False):
        src, dst = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not src:
            self.status = "nada que rehacer" if redo else "nada que deshacer"
            return True
        r0, old_slice, new_count, old_row, old_col = src.pop()
        dst.append((r0, self.lines[r0:r0 + new_count], len(old_slice), self.row, self.col))
        self.lines[r0:r0 + new_count] = old_slice
        if not self.lines:
            self.lines = [""]
        self.row = max(0, min(len(self.lines) - 1, old_row))
        self.col = max(0, min(len(self.lines[self.row]), old_col))
        self.anchor = None
        self.modified = True
        self.typed += 1
        self._follow_cursor = True
        self._invalidate_from(r0)
        self.status = "rehecho" if redo else "deshecho"
        return True

    # ---- drawing ----

    def _draw_toolbar(self, surf, pal, mode):
        w, th = self.win.w, self._toolbar_h
        if mode == "contraste":
            pygame.draw.rect(surf, T.TITLE_BG, (0, 0, w, th))
        else:
            pygame.draw.rect(surf, T.TITLE_BG, (0, 0, w, th))
            surf.blit(glass.panel(w, th, radius=0, alpha=150, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, th - 1), (w, th - 1))

        self.btn_save.primary = self.modified
        self.btn_find.primary = self.subbar == "find"
        self.btn_tree.primary = bool(self.tree)
        self.btn_tree.draw(surf)
        self.bar.draw(surf)
        self._draw_tabs(surf)
        for b in (self.btn_open, self.btn_save, self.btn_find, self.btn_run):
            if b.visible:
                b.draw(surf)

    def _tab_rects(self):
        w = min(170, (self.win.w - 40) // len(self.docs))
        return [pygame.Rect(4 + i * w, self._toolbar_h + 2, w - 3, TAB_H - 2) for i in range(len(self.docs))]

    def _plus_rect(self):
        return pygame.Rect(self._tab_rects()[-1].right + 6, self._toolbar_h + 4, 22, 20)

    def _draw_tabs(self, surf):
        y = self._toolbar_h
        pygame.draw.rect(surf, T.TITLE_BG, (0, y, self.win.w, TAB_H))
        f = ui.font(12)
        for i, r in enumerate(self._tab_rects()):
            on = i == self.cur
            path = self.path if on else self.docs[i]["path"]
            mod = self.modified if on else self.docs[i]["modified"]
            pygame.draw.rect(surf, T.FIELD if on else T.WIN_BG, r, 0, 6)
            pygame.draw.rect(surf, T.ACCENT if on else T.WIN_BORDER, r, 1, 6)
            name = (path or "sin nombre").rsplit("/", 1)[-1]
            ui.text(surf, ("• " if mod else "") + name, r.x + 9, r.y + (r.h - f.get_height()) // 2, T.TEXT, f,
                    max_w=r.w - 30)
            x, cy = r.right - 12, r.centery
            pygame.draw.line(surf, T.MUTED, (x - 3, cy - 3), (x + 3, cy + 3))
            pygame.draw.line(surf, T.MUTED, (x - 3, cy + 3), (x + 3, cy - 3))
        p = self._plus_rect()
        pygame.draw.line(surf, T.TEXT, (p.centerx - 5, p.centery), (p.centerx + 5, p.centery), 2)
        pygame.draw.line(surf, T.TEXT, (p.centerx, p.centery - 5), (p.centerx, p.centery + 5), 2)
        pygame.draw.line(surf, T.DIVIDER, (0, y + TAB_H - 1), (self.win.w, y + TAB_H - 1))

    def _draw_side(self, surf):
        f = ui.font(12)
        if self._ox():
            y0 = self._body_y()
            pygame.draw.rect(surf, T.WIN_BG, (0, y0, TREE_W, self._end_y() - y0))
            pygame.draw.line(surf, T.DIVIDER, (TREE_W - 1, y0), (TREE_W - 1, self._end_y()))
            # the list starts below the toolbar and tabs, wherever the find bar is
            y = y0 + 4
            ui.text(surf, self.tree, 8, y, T.MUTED, f, max_w=TREE_W - 16)
            y += 22
            for name, isdir in self.tree_items[self.tree_top:]:
                if y + 20 > self._end_y():
                    break
                full = self.tree.rstrip("/") + "/" + name
                if full == self.path:
                    pygame.draw.rect(surf, T.WIN_BORDER, (4, y - 2, TREE_W - 10, 20), 0, 4)
                ui.text(surf, name + ("/" if isdir else ""), 12 if isdir else 20, y,
                        T.ACCENT if isdir else T.TEXT, f, max_w=TREE_W - 26)
                y += 22
        if self.output is not None:
            y = self._end_y()
            pygame.draw.rect(surf, T.WIN_BG, (0, y, self.win.w, OUT_H))
            pygame.draw.line(surf, T.DIVIDER, (0, y), (self.win.w, y))
            state = "ejecutando... (Ctrl+C detiene)" if self.running else "terminado"
            ui.text(surf, "Salida - " + state, 10, y + 5, T.MUTED, f)
            ui.text(surf, "Cerrar", self.win.w - 56, y + 5, T.ACCENT, f)
            mono = ui.MONO()
            for i, ln in enumerate(self.output[self.out_top:self.out_top + (OUT_H - 30) // LH()]):
                ui.text(surf, ln, 10, y + 26 + i * LH(), T.TEXT, mono)

    def _draw_subbar(self, surf, pal):
        if not self.subbar:
            return
        y0 = self._toolbar_h + TAB_H
        w, sh = self.win.w, self._subbar_h
        pygame.draw.rect(surf, T.TITLE_BG, (0, y0, w, sh))
        pygame.draw.line(surf, T.DIVIDER, (0, y0 + sh - 1), (w, y0 + sh - 1))
        f = ui.FONT()
        ty = y0 + (sh - f.get_height()) // 2
        if self.subbar == "find":
            ui.text(surf, "Buscar:", 10, ty, T.TEXT, f)
            self.find_field.draw(surf)
            self._ensure_matches()
            if self.find_field.text:
                if self._find_matches:
                    idx = self._find_cur + 1 if 0 <= self._find_cur < len(self._find_matches) else 1
                    cnt = "%d/%d" % (idx, len(self._find_matches))
                    ccol = T.TEXT
                else:
                    cnt = "0/0"
                    ccol = T.RED
                cx = self.find_field.rect.right + 8
                max_cw = max(0, self.btn_find_prev.rect.x - cx - 4)
                if max_cw > 18:
                    ui.text(surf, cnt, cx, ty, ccol, f, max_w=max_cw)
            self.btn_find_prev.draw(surf)
            self.btn_find_next.draw(surf)
            self.btn_sub_close.draw(surf)
        elif self.subbar == "goto":
            ui.text(surf, "Ir a línea:", 10, ty, T.TEXT, f)
            self.goto_field.draw(surf)
            hx = self.goto_field.rect.right + 10
            max_hw = max(0, self.btn_goto_ok.rect.x - hx - 6)
            if max_hw > 36:
                ui.text(surf, "1..%d" % len(self.lines), hx, ty, T.MUTED, f, max_w=max_hw)
            self.btn_goto_ok.draw(surf)
            self.btn_sub_close.draw(surf)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        mode = getattr(T, "mode", "claro")
        pal = SYNTAX_PALETTES.get(mode, SYNTAX_PALETTES["claro"])
        scale = getattr(ui, "SCALE", 1.0)
        is_py = self._is_python()
        cw, lh = CW(), LH()

        sig = (is_py, mode, scale)
        if sig != self._cache_sig:
            self._tok_cache.clear()
            self._cache_sig = sig

        new_gw = self._compute_gutter_w()
        if new_gw != self._gutter_w:
            self._gutter_w = new_gw
        gw = self._gutter_w
        ox = self._ox()

        self._draw_toolbar(surf, pal, mode)
        self._draw_subbar(surf, pal)

        y0 = self._body_y()
        status_y = self._end_y()
        body_h = max(lh, status_y - y0)
        vis_rows = self.rows()
        vis_cols = self.cols()

        if self._follow_cursor:
            if self.row < self.top:
                self.top = self.row
            elif self.row >= self.top + vis_rows:
                self.top = self.row - vis_rows + 1
            if self.col < self.left:
                self.left = self.col
            elif self.col >= self.left + vis_cols:
                self.left = self.col - vis_cols + 1
        max_top = max(0, len(self.lines) - vis_rows)
        self.top = max(0, min(self.top, max_top))
        self.left = max(0, self.left)

        # Body backgrounds: gutter + code area
        sb_needed = len(self.lines) > vis_rows
        sb_w = 10 if sb_needed else 0
        code_area_w = max(1, self.win.w - ox - gw - sb_w)
        pygame.draw.rect(surf, pal["gutter_bg"], (ox, y0, gw, body_h))
        pygame.draw.rect(surf, T.FIELD, (ox + gw, y0, self.win.w - ox - gw, body_h))
        pygame.draw.line(surf, T.DIVIDER, (ox + gw - 1, y0), (ox + gw - 1, status_y - 1))

        # Subtle active-line highlight across gutter + code area
        if self.top <= self.row < self.top + vis_rows:
            ay = y0 + 3 + (self.row - self.top) * lh
            if ay + lh <= status_y:
                pygame.draw.rect(surf, pal["gutter_hi"], (ox, ay, gw - 1, lh))
                pygame.draw.rect(surf, pal["line_hi"], (ox + gw, ay, code_area_w, lh))

        mono = ui.MONO()
        code_x = ox + gw + 8
        right_col = self.left + vis_cols
        query = self.find_field.text if (self.subbar == "find" and self.find_field.text) else (self.find if self.subbar == "find" else "")
        qlen = len(query)
        cur_match = self._find_matches[self._find_cur] if (query and 0 <= self._find_cur < len(self._find_matches)) else None

        if len(self._tok_cache) > max(400, vis_rows * 4):
            self._tok_cache.clear()

        for i in range(vis_rows):
            n = self.top + i
            if n >= len(self.lines):
                break
            y = y0 + 3 + i * lh
            if y + lh > status_y:
                break

            # Line number (right-aligned inside gutter)
            num_s = str(n + 1)
            num_col = T.ACCENT if n == self.row else T.MUTED
            nx = ox + gw - 10 - len(num_s) * cw
            ui.text(surf, num_s, nx, y, num_col, mono)

            raw = self.lines[n]
            sel = self.selection()
            if sel and sel[0][0] <= n <= sel[1][0]:
                c0 = sel[0][1] if n == sel[0][0] else 0
                c1 = sel[1][1] if n == sel[1][0] else len(raw) + 1
                c0, c1 = max(c0, self.left), min(c1, right_col)
                if c1 > c0:
                    pygame.draw.rect(surf, pal["match"], (code_x + (c0 - self.left) * cw, y, (c1 - c0) * cw, lh))

            # Highlight find matches on this visible line
            if qlen:
                pos = 0
                while True:
                    idx = raw.find(query, pos)
                    if idx < 0:
                        break
                    m0 = max(self.left, idx)
                    m1 = min(right_col, idx + qlen)
                    if m1 > m0:
                        mx = code_x + (m0 - self.left) * cw
                        mw = (m1 - m0) * cw
                        mcol = pal["match_cur"] if cur_match == (n, idx) else pal["match"]
                        pygame.draw.rect(surf, mcol, (mx, y, mw, lh - 1))
                    pos = idx + max(1, qlen)

            if not raw or self.left >= len(raw):
                continue

            if is_py:
                entry = self._tok_cache.get(n)
                if entry is None or entry[0] != raw:
                    tokens = self._tokenize_python(raw, pal)
                    self._tok_cache[n] = (raw, tokens)
                else:
                    tokens = entry[1]
                for start, tok_s, col in tokens:
                    end = start + len(tok_s)
                    if end <= self.left:
                        continue
                    if start >= right_col:
                        break
                    s0 = max(0, self.left - start)
                    s1 = min(len(tok_s), right_col - start)
                    if s1 > s0:
                        ui.text(surf, tok_s[s0:s1], code_x + (start + s0 - self.left) * cw, y, col, mono)
            else:
                ui.text(surf, raw[self.left:right_col], code_x, y, pal["text"], mono)

        # Cursor
        editor_focused = not (self.bar.focus or (self.subbar == "find" and self.find_field.focus) or (self.subbar == "goto" and self.goto_field.focus))
        if self.top <= self.row < self.top + vis_rows and self.left <= self.col <= right_col:
            cy = y0 + 3 + (self.row - self.top) * lh
            cx = code_x + (self.col - self.left) * cw
            if cy + lh <= status_y:
                cur_col = T.ACCENT if editor_focused else T.MUTED
                pygame.draw.line(surf, cur_col, (cx, cy + 1), (cx, cy + lh - 3), 2 if editor_focused else 1)

        # Sleek scrollbar
        if sb_needed:
            track = pygame.Rect(self.win.w - 8, y0 + 4, 5, max(12, body_h - 8))
            self._sb_track = track
            total = len(self.lines)
            thumb_h = max(20, track.h * vis_rows // total)
            thumb_y = track.y + (track.h - thumb_h) * self.top // max(1, total - vis_rows)
            thumb_col = T.ACCENT if self._dragging_sb else T.MUTED
            pygame.draw.rect(surf, thumb_col, (track.x, thumb_y, track.w, thumb_h), 0, 2)
        else:
            self._sb_track = None

        self._draw_side(surf)
        self._draw_status(surf, self.win.h - self._status_h, pal)

    def _draw_status(self, surf, sy, pal):
        w, sh = self.win.w, self._status_h
        pygame.draw.rect(surf, T.TITLE_BG, (0, sy, w, sh))
        pygame.draw.line(surf, T.DIVIDER, (0, sy), (w, sy))
        f = ui.FONT()
        ty = sy + (sh - f.get_height()) // 2

        # Right side: cursor Ln/Col + shortcuts hint
        pos_s = "Ln %d, Col %d" % (self.row + 1, self.col + 1)
        pos_w = ui.width(pos_s, f)
        rx = w - 10 - pos_w
        ui.text(surf, pos_s, rx, ty, T.TEXT, f)

        if w >= 540:
            hint = "Ctrl+S Guardar  Ctrl+F Buscar  Ctrl+H Reemplazar  F5 Ejecutar"
            hw = ui.width(hint, f)
            if rx - hw > 210:
                rx -= hw + 16
                ui.text(surf, hint, rx, ty, T.MUTED, f)
                pygame.draw.line(surf, T.DIVIDER, (rx - 8, sy + 5), (rx - 8, sy + sh - 5))
                rx -= 12

        # Left side: modified dot + file name/path + status message
        lx = 10
        if self.modified:
            pygame.draw.circle(surf, T.YELLOW, (lx + 4, sy + sh // 2), 4)
            lx += 13

        label = self.path or "sin nombre"
        if len(label) > 26:
            label = "..." + label[-23:]
        left_s = "%s  |  %s" % (label, self.status) if self.status else label
        max_lw = max(20, rx - lx - 10)
        ui.text(surf, left_s, lx, ty, T.MUTED, f, max_w=max_lw)

    # ---- editing helpers ----

    def _insert(self, s):
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        self.delete_selection()
        line = self.lines[self.row]
        parts = s.split("\n")
        r0 = self.row
        old_line = line
        if len(parts) == 1:
            self._push_undo(r0, [old_line], 1)
            self.lines[r0] = line[:self.col] + s + line[self.col:]
            self.col += len(s)
            self._invalidate_line(r0)
        else:
            self._push_undo(r0, [old_line], len(parts))
            rest = line[self.col:]
            self.lines[r0] = line[:self.col] + parts[0]
            for p in parts[1:]:
                self.row += 1
                self.lines.insert(self.row, p)
            self.col = len(self.lines[self.row])
            self.lines[self.row] += rest
            self._invalidate_from(r0)
        self.modified = True
        self._follow_cursor = True

    def _unfocus_bars(self):
        self.bar.focus = False
        self.find_field.focus = False
        self.goto_field.focus = False

    def _toggle_find(self):
        if self.subbar == "find":
            self._close_subbar()
        else:
            self._open_find()

    def _open_find(self):
        self._unfocus_bars()
        self.subbar = "find"
        if not self.find_field.text and self.find:
            self.find_field.set(self.find)
        self.find_field.focus = True
        self._matches_dirty = True
        self._layout()

    def _open_goto(self):
        self._unfocus_bars()
        self.subbar = "goto"
        self.goto_field.set("")
        self.goto_field.focus = True
        self._layout()

    def _close_subbar(self):
        self.subbar = None
        self.find_field.focus = False
        self.goto_field.focus = False
        self._layout()

    def _on_find_enter(self, text):
        self.find = text
        self._matches_dirty = True
        self._find_next(backward=False)

    def _on_goto_enter(self, text):
        raw = (text or "").strip().replace(",", ":")
        if not raw:
            self._close_subbar()
            return
        parts = raw.split(":", 1)
        try:
            ln = int(parts[0])
        except ValueError:
            _sfx("error")
            self.status = "número de línea inválido: " + raw
            return
        col = 1
        if len(parts) > 1 and parts[1].strip():
            try:
                col = int(parts[1].strip())
            except ValueError:
                col = 1
        self.row = max(0, min(len(self.lines) - 1, ln - 1))
        self.col = max(0, min(len(self.lines[self.row]), col - 1))
        self.top = max(0, min(max(0, len(self.lines) - self.rows()), self.row - self.rows() // 3))
        self._follow_cursor = True
        self.status = "línea %d, col %d" % (self.row + 1, self.col + 1)
        self._close_subbar()

    def _ensure_matches(self):
        if not self._matches_dirty:
            return
        self._matches_dirty = False
        q = self.find_field.text if self.subbar == "find" else self.find
        self._find_matches = []
        self._find_cur = -1
        if not q:
            return
        qlen = max(1, len(q))
        for r, line in enumerate(self.lines):
            pos = 0
            while True:
                j = line.find(q, pos)
                if j < 0:
                    break
                self._find_matches.append((r, j))
                pos = j + qlen
        if self._find_matches:
            cur = (self.row, self.col)
            for idx, m in enumerate(self._find_matches):
                if m >= cur:
                    self._find_cur = idx
                    break
            else:
                self._find_cur = 0

    def _find_next(self, backward=False):
        if self.subbar == "find" and self.find_field.text:
            word = self.find_field.text
        elif self.find:
            word = self.find
        elif self.bar.text and not self.bar.text.startswith("/"):
            word = self.bar.text
        else:
            word = ""
        if not word:
            self.status = "escribe el texto a buscar"
            return
        if word != self.find:
            self.find = word
            self._matches_dirty = True
        self._ensure_matches()
        if not self._find_matches:
            self.status = "no encontrado: " + word
            return
        cur = (self.row, self.col)
        matches = self._find_matches
        if backward:
            picked = len(matches) - 1
            for idx in range(len(matches) - 1, -1, -1):
                if matches[idx] < cur:
                    picked = idx
                    break
        else:
            picked = 0
            for idx, m in enumerate(matches):
                if m > cur:
                    picked = idx
                    break
        self._find_cur = picked
        self.row, self.col = matches[picked]
        self._follow_cursor = True
        self.status = "coincidencia %d/%d (línea %d)" % (picked + 1, len(matches), self.row + 1)

    def _scroll_to_sb_y(self, py):
        if not self._sb_track:
            return
        t = self._sb_track
        max_top = max(0, len(self.lines) - self.rows())
        ratio = max(0.0, min(1.0, (py - t.y) / max(1, t.h)))
        self.top = int(round(ratio * max_top))
        self._follow_cursor = False

    # ---- events ----

    def _toolbar_and_subbar_mouse(self, ev, pos):
        for b in (self.btn_open, self.btn_save, self.btn_find, self.btn_run):
            if b.visible and b.event(ev, pos):
                return True
        if self.subbar == "find":
            for w in (self.btn_find_prev, self.btn_find_next, self.btn_sub_close, self.find_field):
                if w.event(ev, pos):
                    if w is self.find_field and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                        self.bar.focus = False
                        self.goto_field.focus = False
                    return True
        elif self.subbar == "goto":
            for w in (self.btn_goto_ok, self.btn_sub_close, self.goto_field):
                if w.event(ev, pos):
                    if w is self.goto_field and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                        self.bar.focus = False
                        self.find_field.focus = False
                    return True
        return False

    def _text_cell(self, pos):
        row = max(0, min(len(self.lines) - 1, self.top + max(0, pos[1] - self._body_y() - 3) // LH()))
        x = pos[0] - self._ox()
        if x < self._gutter_w:
            return row, 0
        cw = CW()
        return row, min(len(self.lines[row]), self.left + max(0, (x - self._gutter_w - 8 + cw // 2) // cw))

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            if self._selecting:
                self.row, self.col = self._text_cell(pos)
                self._follow_cursor = True
                return True
            if self._dragging_sb:
                self._scroll_to_sb_y(pos[1])
                return True
            return self._toolbar_and_subbar_mouse(ev, pos)

        if ev.type == pygame.MOUSEBUTTONUP:
            if ev.button == 1 and self._selecting:
                self._selecting = False
                return True
            if ev.button == 1 and self._dragging_sb:
                self._dragging_sb = False
                return True
            return self._toolbar_and_subbar_mouse(ev, pos)

        if ev.type == pygame.MOUSEBUTTONDOWN:
            if self._toolbar_and_subbar_mouse(ev, pos):
                return True
            if ev.button == 1:
                if self.btn_tree.event(ev, pos):
                    return True
                if self._toolbar_h <= pos[1] < self._toolbar_h + TAB_H:
                    if self._plus_rect().collidepoint(pos):
                        self.new_tab()
                    for i, r in enumerate(self._tab_rects()):
                        if r.collidepoint(pos):
                            self.close_tab(i) if pos[0] > r.right - 22 else self.switch(i)
                            break
                    return True
                if self.output is not None and self._end_y() <= pos[1] < self.win.h - self._status_h:
                    if pos[1] < self._end_y() + 24 and pos[0] > self.win.w - 66:
                        self.stop()
                        self.output = None
                    return True
                if pos[0] < self._ox() and self._body_y() <= pos[1] < self._end_y():
                    self.tree_click(pos[1] - (self._body_y() - self._toolbar_h) + 0)
                    return True
            if self.bar.event(ev, pos):
                if self.bar.focus:
                    self.find_field.focus = False
                    self.goto_field.focus = False
                return True
            y0 = self._body_y()
            status_y = self._end_y()
            if ev.button in (4, 5) and self.output is not None and pos[1] >= status_y:
                self.out_top = max(0, min(len(self.output) - 1, self.out_top + (-3 if ev.button == 4 else 3)))
                return True
            if ev.button in (4, 5) and pos[0] < self._ox():
                self.tree_top = max(0, min(len(self.tree_items) - 1, self.tree_top + (-3 if ev.button == 4 else 3)))
                return True
            if ev.button in (4, 5):
                max_top = max(0, len(self.lines) - self.rows())
                step = -3 if ev.button == 4 else 3
                self.top = max(0, min(max_top, self.top + step))
                self._follow_cursor = False
                return True
            if ev.button == 1 and y0 <= pos[1] < status_y:
                self._unfocus_bars()
                if self._sb_track and pos[0] >= self._sb_track.x - 4:
                    self._dragging_sb = True
                    self._scroll_to_sb_y(pos[1])
                    return True
                self.row, self.col = self._text_cell(pos)
                self.anchor = (self.row, self.col)
                self._selecting = True
                self._follow_cursor = True
                return True
            return False

        if ev.type != pygame.KEYDOWN:
            return False

        k, c, sh = ev.key, ui.ctrl(ev), ui.shift(ev)

        # Global shortcuts work even when a bar field is focused
        if k == pygame.K_ESCAPE:
            if self.subbar:
                self._close_subbar()
                return True
            if self.bar.focus:
                self.bar.focus = False
                return True
            return False
        if c and k == pygame.K_s:
            self.save()
            return True
        if c and k == pygame.K_n:
            self.new_tab()
            return True
        if c and k == pygame.K_w:
            self.close_tab()
            return True
        if c and k == pygame.K_h:
            self.replace_all()
            return True
        if c and k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.switch((self.cur + (1 if k == pygame.K_PAGEDOWN else -1)) % len(self.docs))
            return True
        if c and k == pygame.K_c and self.running:
            self.stop()
            return True
        if c and k == pygame.K_o:
            self.open_path(self.bar.text.strip())
            return True
        if c and k == pygame.K_f:
            if self.subbar == "find" and (self.find_field.text or self.find):
                self._find_next(backward=sh)
            else:
                self._open_find()
            return True
        if c and k == pygame.K_g:
            self._open_goto()
            return True
        if c and k == pygame.K_l:
            self._unfocus_bars()
            self.bar.focus = True
            self.bar.cursor = len(self.bar.text)
            return True
        if k == pygame.K_F3:
            self._find_next(backward=sh)
            return True
        if k == pygame.K_F5:
            self.run()
            return True

        # Active subbar / toolbar field input
        if self.bar.focus:
            return self.bar.event(ev, pos)
        if self.subbar == "find" and self.find_field.focus:
            if k == pygame.K_RETURN:
                self.find = self.find_field.text
                self._matches_dirty = True
                self._find_next(backward=sh)
                return True
            before = self.find_field.text
            used = self.find_field.event(ev, pos)
            if self.find_field.text != before:
                self.find = self.find_field.text
                self._matches_dirty = True
                self._ensure_matches()
                if self._find_matches:
                    self.row, self.col = self._find_matches[self._find_cur if self._find_cur >= 0 else 0]
                    self._follow_cursor = True
            return used
        if self.subbar == "goto" and self.goto_field.focus:
            return self.goto_field.event(ev, pos)

        # Editor area key handling
        moves = (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END,
                 pygame.K_PAGEUP, pygame.K_PAGEDOWN)
        if k in moves:
            if not sh:
                self.anchor = None
            elif self.anchor is None:
                self.anchor = (self.row, self.col)
        sel = self.selection()
        if sel and (k in (pygame.K_BACKSPACE, pygame.K_DELETE)):
            self.delete_selection()
            return True
        if sel and k == pygame.K_TAB:
            r0, r1 = sel[0][0], sel[1][0] - (1 if sel[1][1] == 0 else 0)
            old = self.lines[r0:r1 + 1]
            self._push_undo(r0, old, len(old))
            new = [ln[min(4, len(ln) - len(ln.lstrip(" "))):] for ln in old] if sh else ["    " + ln for ln in old]
            self.lines[r0:r1 + 1] = new
            self.anchor, self.row, self.col = (r0, 0), r1, len(new[-1])
            self.modified = True
            self._invalidate_from(r0)
            return True
        line = self.lines[self.row]
        if c and k == pygame.K_a:
            self.anchor = (0, 0)
            self.row = len(self.lines) - 1
            self.col = len(self.lines[self.row])
        elif c and k == pygame.K_z:
            return self._do_undo(sh)
        elif c and k == pygame.K_y:
            return self._do_undo(True)
        elif c and k == pygame.K_c:
            clipboard.set(self.selected_text() or line)
            self.status = "selección copiada" if sel else "línea copiada"
        elif c and k == pygame.K_x and sel:
            clipboard.set(self.selected_text())
            self.delete_selection()
        elif c and k == pygame.K_x:
            clipboard.set(line)
            if len(self.lines) > 1:
                self._push_undo(self.row, [line], 0)
                r0 = self.row
                del self.lines[self.row]
                self.row = min(self.row, len(self.lines) - 1)
                self._invalidate_from(r0)
            else:
                self._push_undo(0, [line], 1)
                self.lines[0] = ""
                self._invalidate_line(0)
            self.col = 0
            self.modified = True
            self._follow_cursor = True
            self.status = "línea cortada"
        elif c and k == pygame.K_v:
            txt = clipboard.get()
            if txt:
                self._insert(txt)
        elif c and k == pygame.K_HOME:
            self.row = 0
            self.col = 0
            self._follow_cursor = True
        elif c and k == pygame.K_END:
            self.row = len(self.lines) - 1
            self.col = len(self.lines[self.row])
            self._follow_cursor = True
        elif c and k == pygame.K_LEFT:
            if self.col == 0 and self.row > 0:
                self.row -= 1
                self.col = len(self.lines[self.row])
            else:
                j = self.col
                while j > 0 and not (_alnum(line[j - 1]) or line[j - 1] == "_"):
                    j -= 1
                while j > 0 and (_alnum(line[j - 1]) or line[j - 1] == "_"):
                    j -= 1
                self.col = j
            self._follow_cursor = True
        elif c and k == pygame.K_RIGHT:
            if self.col >= len(line) and self.row + 1 < len(self.lines):
                self.row += 1
                self.col = 0
            else:
                j, n = self.col, len(line)
                while j < n and (_alnum(line[j]) or line[j] == "_"):
                    j += 1
                while j < n and not (_alnum(line[j]) or line[j] == "_"):
                    j += 1
                self.col = j
            self._follow_cursor = True
        elif k == pygame.K_RETURN:
            indent = min(self.col, len(line) - len(line.lstrip(" ")))
            if self._is_python() and line[:self.col].rstrip().endswith(":"):
                indent += 4
            self._insert("\n" + " " * indent)
        elif k == pygame.K_BACKSPACE:
            if self.col:
                self._push_undo(self.row, [line], 1)
                self.lines[self.row] = line[:self.col - 1] + line[self.col:]
                self.col -= 1
                self.modified = True
                self._invalidate_line(self.row)
            elif self.row:
                prev = self.lines[self.row - 1]
                self._push_undo(self.row - 1, [prev, line], 1)
                self.col = len(prev)
                self.lines[self.row - 1] = prev + line
                del self.lines[self.row]
                self.row -= 1
                self.modified = True
                self._invalidate_from(self.row)
            self._follow_cursor = True
        elif k == pygame.K_DELETE:
            if self.col < len(line):
                self._push_undo(self.row, [line], 1)
                self.lines[self.row] = line[:self.col] + line[self.col + 1:]
                self.modified = True
                self._invalidate_line(self.row)
            elif self.row + 1 < len(self.lines):
                nxt = self.lines[self.row + 1]
                self._push_undo(self.row, [line, nxt], 1)
                self.lines[self.row] = line + self.lines.pop(self.row + 1)
                self.modified = True
                self._invalidate_from(self.row)
            self._follow_cursor = True
        elif k == pygame.K_TAB:
            if sh:
                lead = len(line) - len(line.lstrip(" "))
                drop = min(4, lead)
                if drop:
                    self._push_undo(self.row, [line], 1)
                    self.lines[self.row] = line[drop:]
                    self.col = max(0, self.col - drop)
                    self.modified = True
                    self._invalidate_line(self.row)
            else:
                self._insert("    ")
            self._follow_cursor = True
        elif k == pygame.K_UP:
            self.row = max(0, self.row - 1)
            self._follow_cursor = True
        elif k == pygame.K_DOWN:
            self.row = min(len(self.lines) - 1, self.row + 1)
            self._follow_cursor = True
        elif k == pygame.K_PAGEUP:
            self.row = max(0, self.row - self.rows())
            self._follow_cursor = True
        elif k == pygame.K_PAGEDOWN:
            self.row = min(len(self.lines) - 1, self.row + self.rows())
            self._follow_cursor = True
        elif k == pygame.K_LEFT:
            if self.col:
                self.col -= 1
            elif self.row:
                self.row -= 1
                self.col = len(self.lines[self.row])
            self._follow_cursor = True
        elif k == pygame.K_RIGHT:
            if self.col < len(line):
                self.col += 1
            elif self.row + 1 < len(self.lines):
                self.row += 1
                self.col = 0
            self._follow_cursor = True
        elif k == pygame.K_HOME:
            lead = len(line) - len(line.lstrip(" "))
            self.col = lead if self.col != lead and lead < len(line) else 0
            self._follow_cursor = True
        elif k == pygame.K_END:
            self.col = len(line)
            self._follow_cursor = True
        elif ev.unicode and ord(ev.unicode[0]) >= 32 and not c:
            self._insert(ev.unicode)
        else:
            return False
        self.col = min(self.col, len(self.lines[self.row]))
        return True

    def run(self):
        if self.running:
            self.status = "ya se está ejecutando (Ctrl+C lo detiene)"
            return
        if self.modified:
            self.save()
        if not self.path or not self.path.endswith(".py") or self.modified:
            _sfx("error")
            self.status = "solo se ejecutan archivos .py guardados"
            return
        path, source = self.path, "\n".join(self.lines)
        self.output, self.out_top, self._pending = [""], 0, []
        state = self.running = [None, False]     # [thread id, finished]
        sh.install()

        def out(data):
            self._pending.append(sh.dec(bytes(data)) if not isinstance(data, str) else data)
            while len(self._pending) > 100:
                time.sleep_ms(20)

        def no_input(prompt=""):
            out(prompt)
            raise OSError("este programa pide datos: ejecútalo en la Terminal")

        def work():
            state[0] = _thread.get_ident()
            try:
                os.chdir(path.rsplit("/", 1)[0] or "/")
                sh.with_input(no_input, sh.with_output, out, exec, compile(source, path, "exec"),
                              {"__name__": "__main__", "__file__": path})
                out("\n[terminó bien]")
            except KeyboardInterrupt:
                out("\n[detenido]")
            except SystemExit:
                out("\n[terminó]")
            except BaseException as e:
                from kernel import errors
                out("\n" + _plain(errors.format(e)))
            finally:
                state[1] = True
        thread.start(work, name="editor-run", stack=96 * 1024)
        _sfx("open")
        self.status = "ejecutando " + path

    def close(self):
        self.stop()
        self._stash()
        for i, d in enumerate(self.docs):
            if d["modified"]:
                from desktop import wm
                self._show(i)
                self._ask_unsaved(lambda: wm.wm.later(lambda: wm.wm.close(self.win)))
                return False
        return True
