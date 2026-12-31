# Terminal: a shell (kernel/sh.py) that also runs Python, in a window with tabs.
# Commands run in a thread of their own, so the desktop stays alive and Ctrl+C
# really stops them. Output is ANSI text with a scrollback, selection and search.
import os
import sys
import time
import _thread
import pygame
from desktop import theme as T, ui, clipboard
from desktop.wm import App
from kernel import sh, thread

TABS_H = 30
PAD = 8
MAX_LINES = 2000
MAX_PENDING = 120
MAX_HISTORY = 500
BLINK_MS = 550
CONFIG = "/disk/.terminal"
HISTFILE = "/disk/.sh_history"
DEF_PS1 = "\\e[1;32m\\u@\\h\\e[0m:\\e[1;34m\\w\\e[0m\\$ "

# name: (background, text, cursor, selection, the 8 colours, the 8 bright ones)
SCHEMES = {
    "Menta": ((24, 28, 30), (220, 226, 228), (135, 207, 62), (62, 92, 60),
              ((40, 44, 48), (235, 90, 90), (135, 207, 62), (222, 190, 80), (90, 160, 235), (190, 130, 220), (70, 195, 195), (205, 210, 212)),
              ((120, 128, 132), (255, 125, 125), (170, 232, 100), (245, 218, 110), (130, 190, 255), (220, 165, 245), (110, 225, 225), (255, 255, 255))),
    "Clara": ((250, 250, 248), (36, 40, 44), (40, 120, 40), (180, 212, 250),
              ((30, 30, 30), (178, 30, 30), (40, 120, 30), (140, 100, 0), (30, 80, 180), (130, 50, 150), (0, 115, 125), (90, 90, 90)),
              ((100, 100, 100), (200, 40, 40), (35, 135, 40), (150, 110, 0), (25, 95, 210), (150, 60, 170), (0, 130, 140), (30, 30, 30))),
    "Solarizada": ((0, 43, 54), (147, 161, 161), (181, 137, 0), (20, 78, 92),
                   ((7, 54, 66), (220, 50, 47), (133, 153, 0), (181, 137, 0), (38, 139, 210), (211, 54, 130), (42, 161, 152), (238, 232, 213)),
                   ((88, 110, 117), (203, 75, 22), (133, 153, 0), (181, 137, 0), (38, 139, 210), (108, 113, 196), (42, 161, 152), (253, 246, 227))),
    "Matrix": ((0, 8, 0), (80, 230, 110), (180, 255, 180), (20, 80, 30),
               ((0, 30, 0), (255, 110, 90), (80, 230, 110), (200, 230, 90), (90, 200, 160), (150, 220, 130), (110, 240, 190), (190, 255, 200)),
               ((60, 130, 70), (255, 140, 110), (140, 255, 160), (230, 255, 120), (130, 230, 200), (180, 250, 160), (150, 255, 220), (235, 255, 235))),
}
PLAIN = (-1, False, False)       # colour index (-1: default), bold, reverse


def _split_ansi(text, attr=PLAIN):
    """[(chunk, attr)] for a string with SGR escapes; other escapes are dropped."""
    out = []
    fg, bold, rev = attr
    i, n = 0, len(text)
    while i < n:
        j = text.find("\x1b", i)
        if j < 0:
            out.append((text[i:], (fg, bold, rev)))
            break
        if j > i:
            out.append((text[i:j], (fg, bold, rev)))
        if text[j + 1:j + 2] != "[":
            i = j + 2
            continue
        k = j + 2
        while k < n and not text[k].isalpha():
            k += 1
        if text[k:k + 1] == "m":
            for code in text[j + 2:k].split(";"):
                c = int(code) if code.isdigit() else 0
                if c == 0:
                    fg, bold, rev = PLAIN
                elif c == 1:
                    bold = True
                elif c == 7:
                    rev = True
                elif 30 <= c <= 37:
                    fg = c - 30
                elif 90 <= c <= 97:
                    fg = c - 82
                elif c == 39:
                    fg = -1
        i = k + 1
    return out, (fg, bold, rev)


def _wrap(runs, cols):
    rows, row, used = [], [], 0
    for text, attr in runs:
        while text:
            room = cols - used
            if room <= 0:
                rows.append(row)
                row, used, room = [], 0, cols
            row.append((text[:room], attr))
            used += len(text[:room])
            text = text[room:]
    rows.append(row)
    return rows


def _plain(row):
    return "".join([t for t, _ in row])


def _load_config():
    cfg = {"scheme": "Menta", "size": 13}
    try:
        with open(CONFIG) as f:
            for ln in f.read().split("\n"):
                k, _, v = ln.partition("=")
                if k == "scheme" and v in SCHEMES:
                    cfg[k] = v
                elif k == "size" and v.isdigit():
                    cfg[k] = min(24, max(10, int(v)))
    except OSError:
        pass
    return cfg


def _load_history():
    try:
        with open(HISTFILE) as f:
            return [ln for ln in f.read().split("\n") if ln][-MAX_HISTORY:]
    except OSError:
        return []


class Session(sh.Tty):
    """One tab: its shell, its screen and the line being typed."""
    graphical = True

    def __init__(self, app, cwd=None):
        self.app = app
        self.lines = []                  # finished logical lines: [(runs, number of rows)]
        self.rows_ = []                  # the same, wrapped
        self.cur = []
        self.attr = PLAIN
        self.cr = False
        self.pending = []
        self.lock = _thread.allocate_lock()
        self.cols = 80
        self.rows = 24
        self.input, self.pos = "", 0
        self.block = []
        self.queue = []                  # pasted lines waiting their turn
        self.after = ""                  # ... and the unfinished last one
        self.top = None                  # first visible row, None: follow the end
        self.busy = False
        self.tid = None
        self.reading = None              # (prompt, hidden) while a command asks for a line
        self.answer = None
        self.eof = False
        self.hpos = 0
        self.draft = ""
        self.search = None               # Ctrl+R: [text typed, index in history]
        self.ns = {"__name__": "__main__"}
        exec("from kernel.shell import *", self.ns)
        sh.install()
        self.shell = sh.Shell(self, self.ns, cwd=cwd)
        self.shell.env.setdefault("PS1", DEF_PS1)
        self.shell.history = app.history
        self.shell.load_rc()
        self.hpos = len(app.history)

    # -- the tty the shell writes to (any thread) --
    def write(self, data):
        if not isinstance(data, str):
            data = sh.dec(bytes(data))
        with self.lock:
            self.pending.append(data)
        while len(self.pending) > MAX_PENDING and _thread.get_ident() == self.tid:
            time.sleep_ms(20)            # `yes` waits for the screen

    def readline(self, prompt="", hide=False):
        self.eof, self.answer = False, None
        self.reading = (prompt, hide)
        self.input, self.pos = "", 0
        self.app.dirty = True
        try:
            while self.answer is None:
                if self.eof:
                    raise EOFError()
                time.sleep_ms(30)
            return self.answer
        finally:
            self.reading = None

    def clear(self):
        with self.lock:
            self.pending.append(None)

    def open_editor(self, path):
        from desktop import wm
        wm.wm.later(lambda: wm.wm.launch("editor", path))

    # -- screen (desktop thread only) --
    def drain(self):
        if not self.pending:
            return False
        with self.lock:
            chunks, self.pending = self.pending, []
        for data in chunks:
            if data is None or "\x1b[2J" in data:
                self.lines, self.rows_, self.cur, self.top = [], [], [], None
                continue
            parts = data.replace("\r\n", "\n").split("\n")
            for k, part in enumerate(parts):
                if k:
                    self.newline()
                for m, seg in enumerate(part.split("\r")):
                    if m:
                        self.cr = True
                    if seg:
                        if self.cr:
                            self.cur, self.cr = [], False
                        if "\t" in seg:
                            seg = seg.replace("\t", "    ")
                        runs, self.attr = _split_ansi(seg, self.attr)
                        self.cur += runs
        return True

    def newline(self):
        rows = _wrap(self.cur, self.cols)
        self.lines.append((self.cur, len(rows)))
        self.rows_ += rows
        self.cur, self.cr = [], False
        if len(self.lines) > MAX_LINES:
            cut = sum([n for _, n in self.lines[:200]])
            del self.lines[:200]
            del self.rows_[:cut]
            if self.top is not None:
                self.top = max(0, self.top - cut)

    def rewrap(self, cols):
        if cols == self.cols:
            return
        self.cols = cols
        lines, self.lines, self.rows_ = self.lines, [], []
        for runs, _ in lines:
            rows = _wrap(runs, cols)
            self.lines.append((runs, len(rows)))
            self.rows_ += rows
        self.top = None

    def prompt(self):
        if self.reading:
            return self.reading[0]
        if self.search is not None:
            return "(búsqueda) '%s': " % self.search[0]
        if self.block:
            return "> "
        s = self.shell
        cwd, home = s.cwd, s.home()
        if cwd == home or cwd.startswith(home.rstrip("/") + "/"):
            cwd = "~" + cwd[len(home.rstrip("/")):]
        p = s.env.get("PS1", DEF_PS1)
        for k, v in (("\\e", "\x1b"), ("\\u", s.env.get("USER", "root")), ("\\h", s.env.get("HOSTNAME", "snakey")),
                     ("\\w", cwd), ("\\W", cwd.rsplit("/", 1)[-1] or "/"), ("\\$", "$")):
            p = p.replace(k, v)
        return p

    def live(self):
        """The rows after the finished ones, and where the cursor is in them."""
        runs = list(self.cur)
        if self.busy and not self.reading:
            return _wrap(runs, self.cols) if runs else [], None
        head, _ = _split_ansi(self.prompt())
        runs += head
        start = sum([len(t) for t, _ in runs])
        text = self.input
        if self.reading and self.reading[1]:
            text = ""
        runs.append((text, PLAIN))
        rows = _wrap(runs, self.cols)
        at = start + (self.pos if text else 0)
        while at // self.cols >= len(rows):
            rows.append([])
        return rows, (at // self.cols, at % self.cols)

    def echo(self, extra=""):
        """Leave the prompt and what was typed in the scrollback."""
        self.drain()
        head, _ = _split_ansi(self.prompt())
        text = "" if self.reading and self.reading[1] else self.input
        self.cur += head + [(text + extra, PLAIN)]
        self.newline()

    # -- running --
    def start(self, line):
        self.busy = True
        self.tid = None
        thread.start(lambda: self.work(line), name="terminal", stack=96 * 1024)

    def work(self, line):
        self.tid = _thread.get_ident()
        s = self.shell
        try:
            try:
                os.chdir(s.cwd)
                code = sh.classify(line, self.ns, s)
                if code is not None:
                    s.run(code)
                else:
                    sh.with_input(self.readline, sh.with_output, self.write, self.python, line)
                    if os.getcwd() != s.cwd:
                        s.cwd = s.env["PWD"] = os.getcwd()
            except KeyboardInterrupt:
                s.last = 130
                self.write("^C\n")
            except SystemExit:
                self.app.closing.append(self)
            except BaseException as e:
                from kernel import errors
                self.write("\x1b[31m%s\x1b[0m\n" % errors.format(e))
            done = s.reap()
            if done:
                self.write(done)
        except KeyboardInterrupt:          # a second Ctrl+C while reporting the first
            pass
        finally:
            self.busy = False
            self.tid = None
            self.app.dirty = True

    def python(self, source):
        try:
            try:
                value = eval(compile(source, "<terminal>", "eval"), self.ns)
                if value is not None:
                    self.ns["_"] = value
                    text = repr(value)
                    if text:
                        print(text)
                self.shell.last = 0
            except SyntaxError:
                exec(compile(source, "<terminal>", "exec"), self.ns)
                self.shell.last = 0
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:
            from kernel import errors
            self.shell.last = 1
            self.write("\x1b[31m%s\x1b[0m\n" % errors.format(e))

    def interrupt(self):
        self.queue, self.after = [], ""
        if self.busy:
            if self.tid is not None:
                thread.interrupt(self.tid)
        else:
            self.echo("^C")
            self.input, self.pos, self.block, self.search = "", 0, [], None
            self.hpos = len(self.app.history)

    def submit(self):
        line = self.input
        if self.reading:
            self.echo()
            self.input, self.pos = "", 0
            self.answer = line
            return
        if self.busy:
            return
        if not self.block and line.lstrip().startswith("!"):
            new = sh.recall(line, self.app.history)
            if new is None:
                self.echo()
                self.write("sh: no está en el historial\n")
                self.input, self.pos = "", 0
                return
            line = self.input = new
        self.echo()
        self.input, self.pos, self.top = "", 0, None
        if line.strip():
            self.app.remember(line)
        self.hpos = len(self.app.history)
        if self.block:
            python = self.block[0].rstrip().endswith(":")
            self.block.append(line)
            if python and line.strip():
                return
            source = "\n".join(self.block)
            if not python and sh.incomplete(source):
                return
            self.block = []
            self.start(source)
        elif not line.strip():
            return
        elif line.rstrip().endswith(":") or (sh.classify(line, self.ns, self.shell) is not None and sh.incomplete(line)):
            self.block = [line]
        else:
            self.start(line)


class Terminal(App):
    title = "Terminal"
    icon = "terminal"
    size = (760, 480)

    def __init__(self, win, cwd=None, path=None):
        App.__init__(self, win)
        cfg = _load_config()
        self.scheme, self.fsize = cfg["scheme"], cfg["size"]
        self.history = _load_history()
        self.dirty = True
        self.closing = []
        self.sel = None                  # [(row, col), (row, col)]
        self.dragging = False
        self.blink = True
        self.blink_t = 0
        self.last_click = 0
        start = cwd or path
        if start and not sh.isdir(start):
            start = None
        self.tabs = [Session(self, start)]
        self.tab = 0
        self.tabs[0].write("\x1b[1;32mTerminal de SnakeyOS\x1b[0m  -  Python %s\nEscribe \x1b[1mhelp\x1b[0m para ver las órdenes. También puedes escribir Python.\n"
                           % ".".join([str(v) for v in sys.implementation[1][:3]]))

    @property
    def s(self):
        return self.tabs[self.tab]

    def remember(self, line):
        h = self.history
        if h and h[-1] == line:
            return
        h.append(line)
        del h[:-MAX_HISTORY]
        try:
            with open(HISTFILE, "a") as f:
                f.write(line.replace("\n", " ") + "\n")
        except OSError:
            pass

    def save_config(self):
        try:
            with open(CONFIG, "w") as f:
                f.write("scheme=%s\nsize=%d\n" % (self.scheme, self.fsize))
        except OSError:
            pass

    # -- tabs --
    def new_tab(self):
        if len(self.tabs) >= 8:
            return
        self.tabs.append(Session(self, self.s.shell.cwd))
        self.tab = len(self.tabs) - 1
        self.sel = None
        self.dirty = True

    def close_tab(self, k, window=True):
        s = self.tabs[k]
        s.interrupt() if s.busy else None
        if len(self.tabs) == 1:
            if window:
                from desktop import wm
                wm.wm.later(lambda: wm.wm.close(self.win))
            return
        del self.tabs[k]
        self.tab = min(self.tab, len(self.tabs) - 1)
        self.sel = None
        self.dirty = True

    def close(self):
        for s in self.tabs:
            if s.busy:
                s.interrupt()
        return True

    # -- geometry --
    def font(self):
        return ui.font(self.fsize, mono=True)

    def metrics(self):
        f = self.font()
        cw, lh = max(1, f.size("M")[0]), f.get_height() + 2
        cols = max(20, (self.win.w - PAD * 2 - 8) // cw)
        rows = max(3, (self.win.h - TABS_H - PAD) // lh)
        return cw, lh, cols, rows

    def view(self):
        """(row count, first visible row, live rows, cursor)."""
        s = self.s
        _, _, cols, rows = self.metrics()
        s.rewrap(cols)
        s.rows = rows
        live, cur = s.live()
        total = len(s.rows_) + len(live)
        last = max(0, total - rows)
        if s.top is not None and s.top >= last:
            s.top = None
        return total, last if s.top is None else max(0, s.top), live, cur

    def row(self, i, live):
        n = len(self.s.rows_)
        return self.s.rows_[i] if i < n else live[i - n]

    def scroll(self, delta):
        total, start, _, _ = self.view()
        last = max(0, total - self.metrics()[3])
        new = max(0, start + delta)
        self.s.top = None if new >= last else new
        self.dirty = True

    def tick(self, now_ms):
        dirty, self.dirty = self.dirty, False
        while self.closing:
            s = self.closing.pop()
            if s in self.tabs:
                self.close_tab(self.tabs.index(s))
                dirty = True
        for s in self.tabs:
            if s.drain():
                dirty = dirty or s is self.s
        s = self.s
        if not s.busy and s.queue and not s.reading:
            s.input = s.queue.pop(0)
            s.submit()
            dirty = True
        elif not s.busy and s.after:
            s.input, s.pos, s.after = s.after, len(s.after), ""
            dirty = True
        if time.ticks_diff(now_ms, self.blink_t) >= BLINK_MS:
            self.blink, self.blink_t = not self.blink, now_ms
            dirty = True
        return dirty

    # -- drawing --
    def tab_rects(self):
        w = min(150, (self.win.w - 140) // len(self.tabs))
        return [pygame.Rect(4 + i * w, 4, w - 3, TABS_H - 4) for i in range(len(self.tabs))]

    def buttons(self):
        rects = self.tab_rects()
        plus = pygame.Rect(rects[-1].right + 6, 6, 22, 20)
        menu = pygame.Rect(self.win.w - 32, 6, 24, 20)
        return plus, menu

    def title_of(self, s):
        cwd = s.shell.cwd
        return "%s%s" % ("● " if s.busy else "", cwd.rsplit("/", 1)[-1] or "/")

    def draw(self, surf):
        bg, fg, cursor, selc, normal, bright = SCHEMES[self.scheme]
        cw, lh, cols, rows = self.metrics()
        total, start, live, cur = self.view()
        surf.fill(bg)
        surf.fill(T.WIN_BG, (0, 0, self.win.w, TABS_H))
        small = ui.font(12)
        ty = (TABS_H - small.get_height()) // 2 + 1
        for i, r in enumerate(self.tab_rects()):
            on = i == self.tab
            pygame.draw.rect(surf, bg if on else T.WIN_BG, r, 0, 6)
            if not on:
                pygame.draw.rect(surf, T.WIN_BORDER, r, 1, 6)
            ui.text(surf, self.title_of(self.tabs[i]), r.x + 9, ty, fg if on else T.TEXT, small, max_w=r.w - 30)
            c = fg if on else T.TEXT
            x, y = r.right - 12, r.centery
            pygame.draw.line(surf, c, (x - 3, y - 3), (x + 3, y + 3))
            pygame.draw.line(surf, c, (x - 3, y + 3), (x + 3, y - 3))
        plus, menu = self.buttons()
        c = T.TEXT
        pygame.draw.line(surf, c, (plus.centerx - 5, plus.centery), (plus.centerx + 5, plus.centery), 2)
        pygame.draw.line(surf, c, (plus.centerx, plus.centery - 5), (plus.centerx, plus.centery + 5), 2)
        for dy in (-5, 0, 5):
            pygame.draw.line(surf, c, (menu.x + 4, menu.centery + dy), (menu.right - 4, menu.centery + dy), 2)

        f = self.font()
        a, b = sorted(self.sel) if self.sel else ((0, 0), (0, 0))
        y = TABS_H + 4
        for i in range(start, min(total, start + rows)):
            row = self.row(i, live)
            if a != b and a[0] <= i <= b[0]:
                x0 = a[1] if i == a[0] else 0
                x1 = b[1] if i == b[0] else len(_plain(row)) + 1
                if x1 > x0:
                    surf.fill(selc, (PAD + x0 * cw, y, (x1 - x0) * cw, lh))
            x = PAD
            for text, (color, bold, rev) in row:
                col = fg if color < 0 else (bright if bold or color > 7 else normal)[color & 7]
                face = ui.font(self.fsize, bold, True) if bold else f
                if rev:
                    surf.fill(col, (x, y, len(text) * cw, lh))
                    col = bg
                ui.text(surf, text, x, y + 1, col, face)
                x += len(text) * cw
            y += lh
        if cur is not None:
            i = len(self.s.rows_) + cur[0]
            if start <= i < start + rows:
                cx, cy = PAD + cur[1] * cw, TABS_H + 4 + (i - start) * lh
                if self.blink:
                    surf.fill(cursor, (cx, cy + 1, 2, lh - 2))
        if total > rows:
            h = self.win.h - TABS_H - 8
            th = max(24, h * rows // total)
            ty = TABS_H + 4 + (h - th) * start // max(1, total - rows)
            pygame.draw.rect(surf, selc, (self.win.w - 7, ty, 4, th), 0, 2)

    # -- clipboard and menu --
    def selected(self):
        if not self.sel:
            return ""
        a, b = sorted(self.sel)
        total, _, live, _ = self.view()
        out = []
        for i in range(a[0], min(b[0] + 1, total)):
            text = _plain(self.row(i, live))
            out.append(text[a[1] if i == a[0] else 0:b[1] if i == b[0] else len(text)])
        return "\n".join(out)

    def copy(self):
        text = self.selected()
        if text:
            clipboard.set(text)

    def paste(self):
        """Lines before a newline are run one after another; the rest stays typed."""
        parts = clipboard.get().replace("\r", "").split("\n")
        s = self.s
        self.insert(parts[0])
        if len(parts) > 1 and not (s.busy and not s.reading):
            s.submit()
            s.queue, s.after = parts[1:-1], parts[-1]

    def zoom(self, d):
        self.fsize = 13 if d == 0 else min(24, max(10, self.fsize + d))
        self.sel = None
        self.save_config()
        self.dirty = True

    def set_scheme(self, name):
        self.scheme = name
        self.save_config()
        self.dirty = True

    def clear_screen(self):
        s = self.s
        s.lines, s.rows_, s.cur, s.top = [], [], [], None
        self.sel = None
        self.dirty = True

    def open_menu(self, pos):
        from desktop import wm
        items = [("Copiar   Ctrl+Mayús+C", self.copy), ("Pegar   Ctrl+V", self.paste),
                 ("Limpiar   Ctrl+L", self.clear_screen), None,
                 ("Nueva pestaña   Ctrl+Mayús+T", self.new_tab),
                 ("Cerrar pestaña   Ctrl+Mayús+W", lambda: self.close_tab(self.tab)), None,
                 ("Letra más grande   Ctrl++", lambda: self.zoom(1)),
                 ("Letra más pequeña   Ctrl+-", lambda: self.zoom(-1)), None]
        for name in SCHEMES:
            items.append((("• " if name == self.scheme else "   ") + "Colores: " + name,
                          lambda n=name: self.set_scheme(n)))
        wm.wm.context_menu((self.win.x + pos[0], self.win.y + pos[1]), items)

    # -- input --
    def insert(self, text):
        s = self.s
        if s.busy and not s.reading:
            return
        if s.search is not None:
            s.search[0] += text
            self.find_history(len(self.history) - 1)
            return
        s.input = s.input[:s.pos] + text + s.input[s.pos:]
        s.pos += len(text)
        s.top = None
        self.sel = None

    def find_history(self, frm):
        s = self.s
        for i in range(frm, -1, -1):
            if s.search[0] in self.history[i]:
                s.search[1] = i
                s.input = self.history[i]
                s.pos = len(s.input)
                return

    def complete(self):
        s = self.s
        if s.busy:
            return
        if not s.input[:s.pos].strip():
            self.insert("    ")
            return
        start, hits = sh.complete(s.input[:s.pos], s.shell)
        if not hits:
            return
        word = s.input[start:s.pos]
        new = hits[0] if len(hits) == 1 else sh.common(hits)
        if len(new) > len(word):
            s.input = s.input[:start] + new + s.input[s.pos:]
            s.pos = start + len(new)
        elif len(hits) > 1:
            s.echo()
            names = [h.rstrip().rstrip("/").rsplit("/", 1)[-1] + ("/" if h.endswith("/") else "") for h in hits[:120]]
            wide = max([len(n) for n in names]) + 2
            per = max(1, s.cols // wide)
            for i in range(0, len(names), per):
                s.write("".join([n + " " * (wide - len(n)) for n in names[i:i + per]]) + "\n")

    def cell(self, pos):
        cw, lh, cols, rows = self.metrics()
        total, start, live, _ = self.view()
        r = max(0, min(total - 1, start + (pos[1] - TABS_H - 4) // lh))
        c = max(0, min(len(_plain(self.row(r, live))) if total else 0, (pos[0] - PAD + cw // 2) // cw))
        return r, c

    def word_at(self, cell):
        total, _, live, _ = self.view()
        text = _plain(self.row(cell[0], live))
        a = b = min(cell[1], len(text))
        while a > 0 and text[a - 1] not in " \"'":
            a -= 1
        while b < len(text) and text[b] not in " \"'":
            b += 1
        return [(cell[0], a), (cell[0], b)]

    def event(self, ev, pos):
        if ev.type == getattr(pygame, "MOUSEWHEEL", -99):
            self.scroll(-3 * ev.y)
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button in (4, 5):
                self.scroll(-3 if ev.button == 4 else 3)
                return True
            if pos is None:
                return False
            if pos[1] < TABS_H and ev.button == 1:
                plus, menu = self.buttons()
                if plus.collidepoint(pos):
                    self.new_tab()
                elif menu.collidepoint(pos):
                    self.open_menu((menu.x, menu.bottom))
                for i, r in enumerate(self.tab_rects()):
                    if r.collidepoint(pos):
                        if pos[0] > r.right - 22:
                            self.close_tab(i)
                        else:
                            self.tab, self.sel = i, None
                        break
                self.dirty = True
                return True
            if ev.button == 3:
                self.open_menu(pos)
                return True
            if ev.button == 2:
                self.paste()
                return True
            if ev.button == 1:
                cell = self.cell(pos)
                now = time.ticks_ms()
                if time.ticks_diff(now, self.last_click) < 350 and self.sel and self.sel[0] == cell:
                    self.sel = self.word_at(cell)
                    self.copy()
                else:
                    self.sel = [cell, cell]
                    self.dragging = True
                self.last_click = now
                self.dirty = True
                return True
        if ev.type == pygame.MOUSEMOTION and self.dragging and pos is not None:
            if pos[1] < TABS_H:
                self.scroll(-1)
            elif pos[1] > self.win.h - 6:
                self.scroll(1)
            self.sel[1] = self.cell(pos)
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.dragging:
            self.dragging = False
            return True
        if ev.type != pygame.KEYDOWN:
            return False
        return self.key(ev)

    def key(self, ev):
        k, c, sft = ev.key, ui.ctrl(ev), ui.shift(ev)
        s = self.s
        self.blink, self.blink_t = True, time.ticks_ms()
        locked = s.busy and not s.reading
        if c and sft and k == pygame.K_t:
            self.new_tab()
        elif c and sft and k == pygame.K_w:
            self.close_tab(self.tab)
        elif c and k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.tab = (self.tab + (1 if k == pygame.K_PAGEDOWN else -1)) % len(self.tabs)
            self.sel = None
        elif c and (ev.unicode in ("+", "=") or k in (pygame.K_PLUS, pygame.K_EQUALS)):
            self.zoom(1)
        elif c and (ev.unicode == "-" or k == pygame.K_MINUS):
            self.zoom(-1)
        elif c and k == pygame.K_0:
            self.zoom(0)
        elif c and k == pygame.K_c:
            if sft or (self.sel and self.sel[0] != self.sel[1]):
                self.copy()
                self.sel = None
            else:
                s.interrupt()
        elif c and k == pygame.K_v:
            self.paste()
        elif c and k == pygame.K_l:
            self.clear_screen()
        elif c and k == pygame.K_d:
            if s.reading:
                s.eof = True
            elif not s.busy and not s.input:
                self.close_tab(self.tab)
        elif k == pygame.K_PAGEUP:
            self.scroll(-(s.rows - 1))
        elif k == pygame.K_PAGEDOWN:
            self.scroll(s.rows - 1)
        elif locked:
            return False
        elif k in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", -1)):
            s.search = None
            s.submit()
        elif c and k == pygame.K_r and not s.reading:
            if s.search is None:
                s.search = ["", len(self.history)]
            else:
                self.find_history(s.search[1] - 1)
        elif k == pygame.K_ESCAPE:
            if s.search is not None:
                s.search = None
            else:
                s.input, s.pos = "", 0
        elif k == pygame.K_BACKSPACE:
            if s.search is not None:
                s.search[0] = s.search[0][:-1]
                self.find_history(len(self.history) - 1)
            elif s.pos:
                s.input = s.input[:s.pos - 1] + s.input[s.pos:]
                s.pos -= 1
        elif k == pygame.K_TAB:
            self.complete()
        elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END) or (c and k in (pygame.K_a, pygame.K_e)):
            s.search = None
            if k == pygame.K_HOME or k == pygame.K_a:
                s.pos = 0
            elif k == pygame.K_END or k == pygame.K_e:
                s.pos = len(s.input)
            else:
                d = -1 if k == pygame.K_LEFT else 1
                p = s.pos + d
                while c and 0 < p < len(s.input) and not (s.input[p - 1] == " " and s.input[p] != " "):
                    p += d
                s.pos = max(0, min(len(s.input), p))
        elif k == pygame.K_DELETE:
            s.input = s.input[:s.pos] + s.input[s.pos + 1:]
        elif k in (pygame.K_UP, pygame.K_DOWN) and not s.reading:
            h = self.history
            s.search = None
            if s.hpos >= len(h):
                s.draft, s.hpos = s.input, len(h)
            s.hpos = max(0, min(len(h), s.hpos + (-1 if k == pygame.K_UP else 1)))
            s.input = h[s.hpos] if s.hpos < len(h) else s.draft
            s.pos = len(s.input)
        elif c and k == pygame.K_u:
            s.input, s.pos = s.input[s.pos:], 0
        elif c and k == pygame.K_k:
            s.input = s.input[:s.pos]
        elif c and k == pygame.K_w:
            p = s.pos
            while p and s.input[p - 1] == " ":
                p -= 1
            while p and s.input[p - 1] != " ":
                p -= 1
            s.input, s.pos = s.input[:p] + s.input[s.pos:], p
        elif ev.unicode and ord(ev.unicode[0]) >= 32 and not c:
            self.insert(ev.unicode)
        else:
            return False
        s.top = None
        return True
