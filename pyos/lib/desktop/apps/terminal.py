# Terminal: the Python console, in a window. Shell commands (ls, ps, ping,
# wget...) work here as at the text console; blocks ending in ':' continue
# on the next lines until an empty one. Tab completes names, attributes and
# (inside quotes) file paths; Up/Down walk the history and Ctrl+R searches
# it; Ctrl+V pastes several lines as if typed.
import os
import sys
import time
import _kernel
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App


def _alnum(c):
    """str.isalnum for one character: MicroPython's str has no isalnum."""
    return c.isalpha() or c.isdigit()

HEADER_H = 30
PAD_X = 10
PAD_Y = 6
SCROLL_W = 12
MAX_RAW_LINES = 1500
TRIM_RAW_LINES = 1000
MAX_HISTORY = 400
BLINK_MS = 550
NOTICE_MS = 1600


def CW():
    return max(1, ui.MONO().size("M")[0])     # every character of the mono font is this wide


def LH():
    return max(1, ui.MONO().get_height() + 2)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _palette():
    if getattr(T, "mode", "claro") == "contraste":
        return {
            "bg": (0, 0, 0),
            "header": (0, 0, 0),
            "divider": (255, 255, 255),
            "badge_bg": (0, 0, 0),
            "badge_bd": (255, 255, 255),
            "text": (255, 255, 255),
            "muted": (230, 230, 120),
            "prompt": (100, 255, 100),
            "cont": (255, 255, 0),
            "input": (255, 255, 255),
            "info": (160, 225, 255),
            "error": (255, 110, 110),
            "sel": (0, 90, 190),
            "cursor": (255, 255, 0),
            "track": (28, 28, 28),
            "thumb": (210, 210, 210),
            "thumb_hi": (255, 255, 0),
            "btn": (0, 0, 0),
            "btn_hi": (60, 60, 60),
            "btn_bd": (255, 255, 255),
        }
    return {
        "bg": (17, 20, 27),
        "header": (26, 30, 42),
        "divider": (48, 54, 70),
        "badge_bg": (34, 52, 46),
        "badge_bd": (64, 126, 98),
        "text": (222, 228, 238),
        "muted": (132, 142, 162),
        "prompt": (102, 224, 148),
        "cont": (248, 198, 92),
        "input": (246, 249, 255),
        "info": (134, 196, 246),
        "error": (255, 118, 118),
        "sel": (52, 92, 152),
        "cursor": (102, 224, 148),
        "track": (28, 33, 44),
        "thumb": (92, 102, 122),
        "thumb_hi": (142, 156, 182),
        "btn": (38, 44, 58),
        "btn_hi": (56, 65, 84),
        "btn_bd": (68, 78, 98),
    }


def _wrap_chunks(text, cols):
    if not text:
        return [""]
    out = []
    i = 0
    n = len(text)
    while i < n:
        out.append(text[i:i + cols])
        i += cols
    return out


class Terminal(App):
    title = "Terminal"
    icon = "terminal"
    size = (680, 420)

    def __init__(self, win, cwd=None, path=None):
        App.__init__(self, win)
        self._raw = []          # [(kind, logical_line), ...]
        self.lines = []         # wrapped display lines (kept in sync with cols)
        self._kinds = []        # parallel line kinds for palette colouring
        self._sync_len = 0
        self._wrapped_cols = 0

        self.input = ""
        self.cursor = 0
        self.block = []
        self.history = []
        self.hpos = 0
        self._draft = ""
        self.top = None
        self._rsearch = None    # (query, index in history) while Ctrl+R searches

        self._scale = None
        self._cw = 8
        self._lh = 16
        self._mono = None
        self._hdr_font = None
        self._sync_metrics()

        self._bg_key = None
        self._bg_surf = None
        self._in_cache_key = None
        self._in_wrapped = [""]

        self._sel_anchor = None
        self._sel_end = None
        self._selecting = False
        self._scroll_drag = None
        self._hover_btn = None
        self._hover_scroll = False

        self._blink_on = True
        self._blink_t0 = time.ticks_ms()
        self._notice = ""
        self._notice_t0 = 0

        self._btn_clear = pygame.Rect(0, 5, 58, 20)
        self._btn_copy = pygame.Rect(0, 5, 54, 20)
        self._layout_header()

        self.ns = {"__name__": "__main__"}
        import kernel.shell  # noqa: F401
        exec("from kernel.shell import *", self.ns)

        start_dir = cwd if cwd is not None else path
        if start_dir:
            try:
                os.chdir(start_dir)
            except OSError as e:
                self.out("cd: %s" % e, kind="error")

        self._cwd = self._read_cwd()
        self.out("PyKernel terminal - Python %s. Escribe help para ver los comandos." % sys.version.split()[0], kind="info")
        self.out("", kind="out")

    def _read_cwd(self):
        try:
            return os.getcwd() or "/"
        except Exception:
            return "/"

    def _sync_metrics(self):
        sc = getattr(ui, "SCALE", 1.0)
        if sc != self._scale or self._mono is None:
            self._scale = sc
            self._mono = ui.MONO()
            self._hdr_font = ui.font(11)
            self._cw = max(1, self._mono.size("M")[0])
            self._lh = max(1, self._mono.get_height() + 2)
            self._bg_key = None
            self._in_cache_key = None

    def _layout_header(self):
        w = max(200, self.win.w)
        self._btn_copy = pygame.Rect(w - 64, 5, 54, 20)
        self._btn_clear = pygame.Rect(self._btn_copy.x - 64, 5, 58, 20)

    def prompt(self):
        return "... " if self.block else ">>> "

    def cols(self):
        self._sync_metrics()
        return max(10, (self.win.w - PAD_X * 2 - SCROLL_W) // self._cw)

    def rows(self):
        self._sync_metrics()
        return max(2, (self.win.h - HEADER_H - PAD_Y * 2) // self._lh)

    def _classify(self, line, kind=None):
        if kind is not None:
            return kind
        if line.startswith(">>> "):
            return "prompt"
        if line.startswith("... "):
            return "cont"
        if line.startswith("Traceback ") or "Error:" in line or "Exception:" in line:
            return "error"
        return "out"

    def _append_wrapped(self, kind, line, cols):
        chunks = _wrap_chunks(line, cols)
        for idx, ch in enumerate(chunks):
            self.lines.append(ch)
            if idx == 0:
                self._kinds.append(kind)
            else:
                self._kinds.append("cmd_cont" if kind in ("prompt", "cont") else kind)

    def _rewrap(self):
        cols = self.cols()
        self.lines = []
        self._kinds = []
        for kind, line in self._raw:
            self._append_wrapped(kind, line, cols)
        self._wrapped_cols = cols
        self._sync_len = len(self.lines)
        self._in_cache_key = None

    def _ensure_wrapped(self):
        cols = self.cols()
        if len(self.lines) != self._sync_len:
            if not self.lines:
                self._raw = []
                self._kinds = []
                self._sync_len = 0
                self._wrapped_cols = cols
                return
            self._raw = [(self._classify(s), s) for s in self.lines]
            self._rewrap()
            return
        if self._wrapped_cols != cols:
            self._rewrap()

    def _wrapped_input(self):
        p = self.prompt()
        cols = self.cols()
        key = (p, self.input, cols)
        if self._in_cache_key != key:
            full = p + self.input
            chunks = _wrap_chunks(full, cols)
            if len(full) > 0 and len(full) % cols == 0:
                chunks.append("")
            self._in_wrapped = chunks
            self._in_cache_key = key
        return self._in_wrapped

    def _total_rows(self):
        return len(self.lines) + len(self._wrapped_input())

    def _clamp_scroll(self):
        if self.top is None:
            return
        max_top = max(0, self._total_rows() - self.rows())
        if self.top >= max_top:
            self.top = None
        elif self.top < 0:
            self.top = 0

    def out(self, s, kind=None):
        cols = self.cols()
        self._ensure_wrapped()
        trimmed = False
        for line in s.replace("\r", "").split("\n"):
            k = self._classify(line, kind)
            self._raw.append((k, line))
            if len(self._raw) > MAX_RAW_LINES:
                self._raw = self._raw[-TRIM_RAW_LINES:]
                trimmed = True
            elif not trimmed:
                self._append_wrapped(k, line, cols)
        if trimmed:
            self._rewrap()
        else:
            self._wrapped_cols = cols
            self._sync_len = len(self.lines)
        self._clamp_scroll()

    def clear(self):
        self._raw = []
        self.lines = []
        self._kinds = []
        self._sync_len = 0
        self.top = None
        self._clear_selection()

    def _set_notice(self, msg):
        self._notice = msg
        self._notice_t0 = time.ticks_ms()

    def _reset_blink(self):
        self._blink_on = True
        self._blink_t0 = time.ticks_ms()

    def _clear_selection(self):
        self._sel_anchor = None
        self._sel_end = None
        self._selecting = False

    def _norm_sel(self):
        if self._sel_anchor is None or self._sel_end is None:
            return None
        if self._sel_anchor == self._sel_end:
            return None
        a, b = self._sel_anchor, self._sel_end
        if a > b:
            a, b = b, a
        return a[0], a[1], b[0], b[1]

    def _has_selection(self):
        return self._norm_sel() is not None

    def _selected_text(self):
        sel = self._norm_sel()
        if not sel:
            return ""
        r0, c0, r1, c1 = sel
        in_lines = self._wrapped_input()
        total = len(self.lines) + len(in_lines)
        if total == 0:
            return ""
        r0 = max(0, min(total - 1, r0))
        r1 = max(0, min(total - 1, r1))
        parts = []
        base = len(self.lines)
        for r in range(r0, r1 + 1):
            line = self.lines[r] if r < base else in_lines[r - base]
            sc = c0 if r == r0 else 0
            ec = c1 if r == r1 else len(line)
            sc = max(0, min(len(line), sc))
            ec = max(0, min(len(line), ec))
            parts.append(line[sc:ec])
        return "\n".join(parts)

    def _copy_action(self):
        txt = self._selected_text()
        if not txt:
            if self._raw:
                txt = "\n".join(line for _, line in self._raw)
            elif self.input:
                txt = self.input
        if txt:
            clipboard.set(txt)
            self._set_notice("Copiado")
        else:
            self._set_notice("Vacio")

    def _scroll_by(self, delta):
        vis = self.rows()
        total = self._total_rows()
        max_top = max(0, total - vis)
        if max_top == 0:
            self.top = None
            return
        cur = max_top if self.top is None else min(max_top, max(0, self.top))
        nxt = max(0, cur + delta)
        self.top = None if nxt >= max_top else nxt

    def _scrollbar_geom(self):
        vis = self.rows()
        total = self._total_rows()
        if total <= vis:
            return None
        track_h = max(16, self.win.h - HEADER_H - PAD_Y * 2)
        track = pygame.Rect(self.win.w - 8, HEADER_H + PAD_Y, 4, track_h)
        thumb_h = max(22, track_h * vis // total)
        max_top = max(1, total - vis)
        top_val = max_top if self.top is None else min(max_top, max(0, self.top))
        thumb_y = track.y + (track_h - thumb_h) * top_val // max_top
        thumb = pygame.Rect(track.x, thumb_y, 4, thumb_h)
        return track, thumb, max_top

    def _pos_to_cell(self, pos):
        px, py = pos
        vis = self.rows()
        in_lines = self._wrapped_input()
        total = len(self.lines) + len(in_lines)
        max_top = max(0, total - vis)
        start = max_top if self.top is None else min(max_top, max(0, self.top))
        rel_r = max(0, min(vis - 1, (py - HEADER_H - PAD_Y) // self._lh))
        abs_r = max(0, min(max(0, total - 1), start + rel_r))
        base = len(self.lines)
        line = self.lines[abs_r] if abs_r < base else in_lines[abs_r - base]
        col = max(0, min(len(line), (px - PAD_X + self._cw // 2) // self._cw))
        return abs_r, col

    def _ensure_bg(self):
        w, h = max(1, self.win.w), max(1, self.win.h)
        mode = getattr(T, "mode", "claro")
        key = (w, h, mode, self._scale)
        if self._bg_key == key and self._bg_surf is not None:
            return self._bg_surf
        pal = _palette()
        surf = pygame.Surface((w, h))
        surf.fill(pal["bg"])
        if mode == "contraste":
            pygame.draw.rect(surf, pal["header"], (0, 0, w, HEADER_H))
            pygame.draw.line(surf, pal["divider"], (0, HEADER_H - 1), (w, HEADER_H - 1))
        else:
            hdr = glass.panel(w, HEADER_H, radius=0, alpha=215, tint=pal["header"], border=False)
            surf.blit(hdr, (0, 0))
            sheen = glass.panel(w, 16, radius=0, alpha=12, tint=(255, 255, 255), border=False)
            surf.blit(sheen, (0, HEADER_H))
            pygame.draw.line(surf, pal["divider"], (0, HEADER_H - 1), (w, HEADER_H - 1))
        self._bg_key = key
        self._bg_surf = surf
        return surf

    def resized(self, w, h):
        self._sync_metrics()
        self._layout_header()
        self._bg_key = None
        if self.cols() != self._wrapped_cols:
            self._rewrap()
            self._clear_selection()
        self._clamp_scroll()

    def tick(self, now_ms):
        dirty = False
        if self._notice and time.ticks_diff(now_ms, self._notice_t0) >= NOTICE_MS:
            self._notice = ""
            dirty = True
        focused = True
        try:
            from desktop import wm
            if wm.wm is not None:
                focused = (wm.wm.top() is self.win) and not self.win.minimized
        except Exception:
            pass
        if not focused:
            if not self._blink_on:
                self._blink_on = True
                dirty = True
            return dirty
        # Only blink when live cursor is visible in viewport
        vis = self.rows()
        in_lines = self._wrapped_input()
        total = len(self.lines) + len(in_lines)
        max_top = max(0, total - vis)
        start = max_top if self.top is None else min(max_top, max(0, self.top))
        full_pos = len(self.prompt()) + self.cursor
        cur_abs_r = len(self.lines) + full_pos // self.cols()
        if start <= cur_abs_r < start + vis:
            if time.ticks_diff(now_ms, self._blink_t0) >= BLINK_MS:
                self._blink_on = not self._blink_on
                self._blink_t0 = now_ms
                dirty = True
        return dirty

    def _draw_header(self, surf, pal):
        w = self.win.w
        hf = self._hdr_font
        hy = (HEADER_H - hf.get_height()) // 2

        # Terminal ">_" badge
        badge = pygame.Rect(PAD_X, 5, 24, 20)
        ui.box(surf, badge, pal["badge_bg"], pal["badge_bd"], 6)
        ui.text(surf, ">_", badge.centerx, hy, pal["prompt"], hf, center=True)

        # Header buttons (right side)
        for key, rect, label in (("clear", self._btn_clear, "Limpiar"), ("copy", self._btn_copy, "Copiar")):
            fill = pal["btn_hi"] if self._hover_btn == key else pal["btn"]
            ui.box(surf, rect, fill, pal["btn_bd"], 6)
            ui.text(surf, label, rect.centerx, hy, pal["text"], hf, center=True)

        # Left status: cwd + optional block/notice pill + optional shortcut hint
        x = badge.right + 8
        right_limit = self._btn_clear.x - 10

        hint = "Ctrl+L Limpiar  ·  Ctrl+C Copiar"
        hint_w = ui.width(hint, hf) if w >= 540 else 0
        if hint_w and right_limit - x > hint_w + 150:
            ui.text(surf, hint, right_limit - hint_w, hy, pal["muted"], hf)
            right_limit -= hint_w + 12

        if self._notice:
            nw = ui.width(self._notice, hf) + 14
            if right_limit - x > nw + 60:
                nr = pygame.Rect(right_limit - nw, 5, nw, 20)
                ui.box(surf, nr, pal["badge_bg"], pal["badge_bd"], 6)
                ui.text(surf, self._notice, nr.centerx, hy, pal["prompt"], hf, center=True)
                right_limit -= nw + 8
        elif self.block and right_limit - x > 140:
            bw = 56
            br = pygame.Rect(right_limit - bw, 5, bw, 20)
            ui.box(surf, br, pal["btn"], pal["cont"], 6)
            ui.text(surf, "bloque", br.centerx, hy, pal["cont"], hf, center=True)
            right_limit -= bw + 8

        if right_limit > x + 16:
            ui.text(surf, self._cwd, x, hy, pal["text"], hf, max_w=right_limit - x)

    def _draw_line(self, surf, text, kind, x, y, pal):
        if not text:
            return
        mf = self._mono
        if kind == "prompt" and text.startswith(">>> "):
            ui.text(surf, ">>> ", x, y, pal["prompt"], mf)
            if len(text) > 4:
                ui.text(surf, text[4:], x + 4 * self._cw, y, pal["input"], mf)
            return
        if kind == "cont" and text.startswith("... "):
            ui.text(surf, "... ", x, y, pal["cont"], mf)
            if len(text) > 4:
                ui.text(surf, text[4:], x + 4 * self._cw, y, pal["input"], mf)
            return
        if kind == "cmd_cont":
            col = pal["input"]
        elif kind == "info":
            col = pal["info"]
        elif kind == "error":
            col = pal["error"]
        else:
            col = pal["text"]
        ui.text(surf, text, x, y, col, mf)

    def draw(self, surf):
        self._sync_metrics()
        self._ensure_wrapped()
        pal = _palette()

        bg = self._ensure_bg()
        surf.blit(bg, (0, 0))
        self._draw_header(surf, pal)

        cols = self.cols()
        vis = self.rows()
        in_lines = self._wrapped_input()
        base = len(self.lines)
        total = base + len(in_lines)
        max_top = max(0, total - vis)
        start = max_top if self.top is None else min(max_top, max(0, self.top))

        sel = self._norm_sel()
        cw, lh = self._cw, self._lh
        y0 = HEADER_H + PAD_Y
        prompt_kind = "cont" if self.block else "prompt"

        for i in range(vis):
            abs_r = start + i
            if abs_r >= total:
                break
            if abs_r < base:
                line = self.lines[abs_r]
                kind = self._kinds[abs_r]
            else:
                in_idx = abs_r - base
                line = in_lines[in_idx]
                kind = prompt_kind if in_idx == 0 else "cmd_cont"
            y = y0 + i * lh

            if sel is not None:
                r0, c0, r1, c1 = sel
                if r0 <= abs_r <= r1:
                    sc = c0 if abs_r == r0 else 0
                    ec = c1 if abs_r == r1 else len(line)
                    sc = max(0, min(len(line), sc))
                    ec = max(0, min(len(line), ec))
                    span = ec - sc
                    if span <= 0 and abs_r < r1:
                        span = 1
                    if span > 0:
                        pygame.draw.rect(surf, pal["sel"], (PAD_X + sc * cw, y, span * cw, lh), 0, 2)

            self._draw_line(surf, line, kind, PAD_X, y, pal)

        # Blinking beam cursor on active input position
        if self._blink_on:
            full_pos = len(self.prompt()) + self.cursor
            cur_abs_r = base + full_pos // cols
            if start <= cur_abs_r < start + vis:
                cur_col = full_pos % cols
                cy = y0 + (cur_abs_r - start) * lh
                cx = PAD_X + cur_col * cw
                pygame.draw.rect(surf, pal["cursor"], (cx, cy + 1, 2, max(4, lh - 3)), 0, 1)

        # Custom thin pill scrollbar
        sb = self._scrollbar_geom()
        if sb is not None:
            track, thumb, _ = sb
            pygame.draw.rect(surf, pal["track"], track, 0, 2)
            tcol = pal["thumb_hi"] if (self._hover_scroll or self._scroll_drag) else pal["thumb"]
            pygame.draw.rect(surf, tcol, thumb, 0, 2)

    def run(self, source):
        chunks = []
        old = _kernel.stdout_hook(chunks.append)
        had_err = False
        try:
            try:
                code = compile(source, "<terminal>", "eval")
                result = eval(code, self.ns)
                if result is not None:
                    self.ns["_"] = result
                    print(repr(result))
            except SyntaxError:
                exec(compile(source, "<terminal>", "exec"), self.ns)
        except SystemExit:
            if self.win:
                try:
                    __import__("desktop.wm").wm.wm.close(self.win)
                except Exception:
                    pass
        except BaseException as e:
            had_err = True
            sys.print_exception(e)
        finally:
            _kernel.stdout_hook(old)
        text = b"".join(chunks).decode("utf-8", "replace")
        if text.endswith("\n"):
            text = text[:-1]
        if text:
            self.out(_strip_ansi(text), kind="error" if had_err else None)

    def submit(self):
        line = self.input
        self.out(self.prompt() + line, kind="cont" if self.block else "prompt")
        self.input = ""
        self.cursor = 0
        self.top = None
        self._draft = ""
        self._clear_selection()
        if line.strip():
            if not self.history or self.history[-1] != line:
                self.history.append(line)
                if len(self.history) > MAX_HISTORY:
                    self.history = self.history[-MAX_HISTORY:]
        self.hpos = len(self.history)
        if self.block:
            if line.strip():
                self.block.append(line)
                return
            source = "\n".join(self.block)
            self.block = []
            self.run(source)
            self._cwd = self._read_cwd()
            return
        if line.rstrip().endswith(":"):
            self.block = [line]
            return
        if line.strip() in ("cls", "clear"):
            self.clear()
            return
        if line.strip():
            self.run(line)
            self._cwd = self._read_cwd()

    def _word_left(self):
        i = self.cursor
        s = self.input
        while i > 0 and s[i - 1] == " ":
            i -= 1
        while i > 0 and s[i - 1] != " ":
            i -= 1
        return i

    def _word_right(self):
        i = self.cursor
        s = self.input
        n = len(s)
        while i < n and s[i] == " ":
            i += 1
        while i < n and s[i] != " ":
            i += 1
        return i

    # ---- Tab completion and history search ----
    def _open_quote(self, left):
        """Index of the quote that opens the string the cursor is in, or -1."""
        q, at, i = None, -1, 0
        while i < len(left):
            ch = left[i]
            if q:
                if ch == "\\":
                    i += 1
                elif ch == q:
                    q = None
            elif ch in "\"'":
                q, at = ch, i
            elif ch == "#":
                break
            i += 1
        return at if q else -1

    def _candidates(self, left):
        """(the text being completed, [completions]) for the text left of the cursor."""
        qi = self._open_quote(left)
        if qi >= 0:                                       # a path inside a string
            token = left[qi + 1:]
            if "/" in token:
                folder, stem = token.rsplit("/", 1)
                where = folder or "/"
            else:
                folder, stem, where = None, token, "."
            try:
                names = os.listdir(where)
            except OSError:
                return token, []
            out = []
            for n in sorted(names):
                if n.startswith(stem) and (stem.startswith(".") or not n.startswith(".")):
                    full = (where.rstrip("/") + "/" + n) if where != "." else n
                    try:
                        is_dir = (os.stat(full)[0] & 0x4000) != 0
                    except OSError:
                        is_dir = False
                    out.append(n + "/" if is_dir else n)
            return stem, out
        i = len(left)
        while i > 0 and (_alnum(left[i - 1]) or left[i - 1] in "_."):
            i -= 1
        word = left[i:]
        if not word or word[0].isdigit():
            return word, None
        import builtins
        if "." in word:
            parts = word.split(".")
            stem = parts.pop()
            try:
                obj = self.ns[parts[0]] if parts[0] in self.ns else getattr(builtins, parts[0])
                for part in parts[1:]:
                    obj = getattr(obj, part)
                names = dir(obj)
            except Exception:
                return stem, []
        else:
            stem = word
            names = list(self.ns) + dir(builtins) + list(_KEYWORDS)
        return stem, sorted(set(n for n in names if n.startswith(stem) and (stem.startswith("_") or not n.startswith("_"))))

    def complete(self):
        left = self.input[:self.cursor]
        stem, found = self._candidates(left)
        if found is None:                                 # nothing to complete: indent
            self._insert(" " * (4 - len(left) % 4))
            return
        if not found:
            _sfx("error")
            return
        common = found[0]
        for name in found:
            while not name.startswith(common):
                common = common[:-1]
        if len(common) > len(stem):
            self._insert(common[len(stem):])
        elif len(found) > 1:
            self.out(self.prompt() + self.input, kind="cont" if self.block else "prompt")
            width = max(len(n) for n in found) + 2
            per = max(1, self.cols() // width)
            shown = found[:120]
            for k in range(0, len(shown), per):
                self.out("".join(n + " " * (width - len(n)) for n in shown[k:k + per]).rstrip(), kind="info")
            if len(found) > len(shown):
                self.out("... y %d mas" % (len(found) - len(shown)), kind="info")

    def reverse_search(self):
        """Ctrl+R: the newest history line containing the text typed (again: older ones)."""
        if self._rsearch is None:
            query, start = self.input, len(self.history) - 1
        else:
            query, idx = self._rsearch
            start = idx - 1
        for i in range(min(start, len(self.history) - 1), -1, -1):
            if query in self.history[i]:
                self._rsearch = (query, i)
                self.input = self.history[i]
                self.cursor = len(self.input)
                self.hpos = i
                self._set_notice("Historial: %s" % (query or "todo"))
                return
        _sfx("error")
        self._set_notice("Sin coincidencias: %s" % query)

    def paste(self, text):
        """Pasted text: every line but the last runs as if typed and Enter pressed."""
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for line in lines[:-1]:
            self._insert(line.replace("\t", "    "))
            self.submit()
        self._insert(lines[-1].replace("\t", "    "))

    def _insert(self, s):
        if not s:
            return
        self._clear_selection()
        self.input = self.input[:self.cursor] + s + self.input[self.cursor:]
        self.cursor += len(s)
        self.top = None

    def event(self, ev, pos):
        mw = getattr(pygame, "MOUSEWHEEL", None)
        if mw is not None and ev.type == mw:
            dy = getattr(ev, "y", 0)
            if dy:
                self._scroll_by(-3 * dy)
                return True

        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button in (4, 5):
                self._scroll_by(-3 if ev.button == 4 else 3)
                return True
            if ev.button == 1 and pos is not None:
                if pos[1] < HEADER_H:
                    if self._btn_clear.collidepoint(pos):
                        _sfx("click")
                        self.clear()
                        self._set_notice("Limpiado")
                        return True
                    if self._btn_copy.collidepoint(pos):
                        _sfx("click")
                        self._copy_action()
                        return True
                    return False

                sb = self._scrollbar_geom()
                if sb is not None and pos[0] >= self.win.w - 14:
                    track, thumb, max_top = sb
                    if thumb.y - 4 <= pos[1] <= thumb.bottom + 4:
                        cur_top = max_top if self.top is None else min(max_top, max(0, self.top))
                        self._scroll_drag = (pos[1], cur_top)
                    else:
                        rel = max(0.0, min(1.0, (pos[1] - track.y - thumb.h // 2) / max(1, track.h - thumb.h)))
                        nxt = int(round(rel * max_top))
                        self.top = None if nxt >= max_top else nxt
                        self._scroll_drag = (pos[1], max_top if self.top is None else self.top)
                    return True

                cell = self._pos_to_cell(pos)
                self._sel_anchor = cell
                self._sel_end = cell
                self._selecting = True
                return True

        if ev.type == pygame.MOUSEMOTION and pos is not None:
            if self._scroll_drag is not None:
                sb = self._scrollbar_geom()
                if sb is not None:
                    track, thumb, max_top = sb
                    y0, top0 = self._scroll_drag
                    span = max(1, track.h - thumb.h)
                    delta = int(round((pos[1] - y0) * max_top / span))
                    nxt = max(0, min(max_top, top0 + delta))
                    self.top = None if nxt >= max_top else nxt
                    return True
            if self._selecting:
                cell = self._pos_to_cell(pos)
                if cell != self._sel_end:
                    self._sel_end = cell
                    return True
                return False

            nh = None
            if pos[1] < HEADER_H:
                if self._btn_clear.collidepoint(pos):
                    nh = "clear"
                elif self._btn_copy.collidepoint(pos):
                    nh = "copy"
            ns = self._scrollbar_geom() is not None and pos[1] >= HEADER_H and pos[0] >= self.win.w - 14
            if nh != self._hover_btn or ns != self._hover_scroll:
                self._hover_btn = nh
                self._hover_scroll = ns
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self._scroll_drag is not None:
                self._scroll_drag = None
                return True
            if self._selecting:
                self._selecting = False
                if self._sel_anchor == self._sel_end:
                    abs_r, col = self._sel_anchor
                    self._clear_selection()
                    if pos is not None and pos[1] >= HEADER_H:
                        base = len(self.lines)
                        if abs_r >= base:
                            full_pos = (abs_r - base) * self.cols() + col
                            self.cursor = max(0, min(len(self.input), full_pos - len(self.prompt())))
                            self._reset_blink()
                return True

        if ev.type != pygame.KEYDOWN:
            return False

        k = ev.key
        c = ui.ctrl(ev)
        if self._rsearch is not None and not (c and k == pygame.K_r):
            self._rsearch = None

        if c and k == pygame.K_r:
            self.reverse_search()
        elif k == pygame.K_RETURN or k == getattr(pygame, "K_KP_ENTER", -1):
            self.submit()
        elif k == pygame.K_BACKSPACE:
            self._clear_selection()
            if self.cursor:
                self.input = self.input[:self.cursor - 1] + self.input[self.cursor:]
                self.cursor -= 1
                self.top = None
        elif k == pygame.K_DELETE:
            self._clear_selection()
            if self.cursor < len(self.input):
                self.input = self.input[:self.cursor] + self.input[self.cursor + 1:]
                self.top = None
        elif k == pygame.K_LEFT:
            self._clear_selection()
            self.cursor = self._word_left() if c else max(0, self.cursor - 1)
            self.top = None
        elif k == pygame.K_RIGHT:
            self._clear_selection()
            self.cursor = self._word_right() if c else min(len(self.input), self.cursor + 1)
            self.top = None
        elif k == pygame.K_HOME:
            if c:
                self.top = 0
            else:
                self.cursor = 0
                self.top = None
        elif k == pygame.K_END:
            if c:
                self.top = None
            else:
                self.cursor = len(self.input)
                self.top = None
        elif k == pygame.K_PAGEUP:
            self._scroll_by(-max(1, self.rows() - 1))
        elif k == pygame.K_PAGEDOWN:
            self._scroll_by(max(1, self.rows() - 1))
        elif k == pygame.K_UP:
            if self.history:
                if self.hpos == len(self.history):
                    self._draft = self.input
                self.hpos = max(0, self.hpos - 1)
                self.input = self.history[self.hpos]
                self.cursor = len(self.input)
                self.top = None
                self._clear_selection()
        elif k == pygame.K_DOWN:
            if self.history:
                self.hpos = min(len(self.history), self.hpos + 1)
                self.input = self.history[self.hpos] if self.hpos < len(self.history) else self._draft
                self.cursor = len(self.input)
                self.top = None
                self._clear_selection()
        elif k == pygame.K_TAB:
            self.complete()
        elif c and k == pygame.K_c:
            if self._has_selection():
                clipboard.set(self._selected_text())
                self._set_notice("Copiado")
                self._clear_selection()
            else:
                self.out(self.prompt() + self.input + "^C", kind="cont" if self.block else "prompt")
                self.input = ""
                self.cursor = 0
                self.block = []
                self._draft = ""
                self.hpos = len(self.history)
                self.top = None
                self._clear_selection()
        elif c and k == pygame.K_v:
            self.paste(clipboard.get())
        elif c and k == pygame.K_l:
            self.clear()
        elif c and k == pygame.K_a:
            self.cursor = 0
        elif c and k == pygame.K_e:
            self.cursor = len(self.input)
        elif c and k == pygame.K_u:
            self._clear_selection()
            self.input = self.input[self.cursor:]
            self.cursor = 0
            self.top = None
        elif c and k == pygame.K_k:
            self._clear_selection()
            self.input = self.input[:self.cursor]
            self.top = None
        elif c and k == pygame.K_w:
            self._clear_selection()
            nl = self._word_left()
            self.input = self.input[:nl] + self.input[self.cursor:]
            self.cursor = nl
            self.top = None
        elif ev.unicode and ord(ev.unicode[0]) >= 32 and not c:
            self._insert(ev.unicode)
        else:
            return False

        self._reset_blink()
        return True


_KEYWORDS = ("False", "None", "True", "and", "as", "assert", "async", "await", "break", "class",
             "continue", "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
             "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise",
             "return", "try", "while", "with", "yield")


def _strip_ansi(s):
    out, i = [], 0
    while i < len(s):
        if s[i] == "\x1b" and i + 1 < len(s) and s[i + 1] == "[":
            j = i + 2
            while j < len(s) and not s[j].isalpha():
                j += 1
            i = j + 1
            continue
        out.append(s[i])
        i += 1
    return "".join(out)
