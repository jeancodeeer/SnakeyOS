# pyos-app
# name: Notas
# icon: notes
# mode: window
#
# Sticky notes (macOS Stickies / Notes Liquid Glass style).
# Each note is stored as a plain .txt file in /disk/Notas; changes are saved
# automatically as you type, with optional per-note theme metadata in .notas_meta.json.
import json
import os
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App as Base

FOLDER = "/disk/Notas"
META_FILE = FOLDER + "/.notas_meta.json"
COLORS = [(255, 241, 150), (190, 235, 255), (205, 245, 195), (255, 210, 225)]

THEME_KEYS = ("yellow", "blue", "mint", "rose", "graphite")
THEMES = {
    "yellow": {
        "label": "Amarillo",
        "swatch": (248, 204, 42),
        "claro": {
            "paper": (255, 245, 182), "header": (252, 234, 140), "border": (230, 208, 114),
            "fg": (56, 44, 14), "muted": (134, 112, 52), "cursor": (180, 126, 12), "sel": (242, 216, 116),
        },
        "oscuro": {
            "paper": (64, 56, 28), "header": (82, 70, 34), "border": (118, 100, 48),
            "fg": (252, 240, 188), "muted": (196, 176, 114), "cursor": (252, 212, 68), "sel": (106, 90, 42),
        },
        "contraste": {
            "paper": (0, 0, 0), "header": (26, 24, 0), "border": (255, 230, 0),
            "fg": (255, 255, 180), "muted": (235, 225, 110), "cursor": (255, 230, 0), "sel": (64, 58, 0),
        },
    },
    "blue": {
        "label": "Azul",
        "swatch": (78, 162, 246),
        "claro": {
            "paper": (218, 240, 255), "header": (190, 225, 252), "border": (158, 200, 236),
            "fg": (18, 46, 78), "muted": (74, 114, 152), "cursor": (24, 102, 196), "sel": (176, 214, 248),
        },
        "oscuro": {
            "paper": (26, 46, 70), "header": (34, 60, 90), "border": (62, 100, 144),
            "fg": (216, 238, 255), "muted": (138, 178, 220), "cursor": (110, 190, 255), "sel": (48, 84, 128),
        },
        "contraste": {
            "paper": (0, 0, 0), "header": (0, 20, 38), "border": (100, 200, 255),
            "fg": (235, 248, 255), "muted": (150, 215, 255), "cursor": (100, 200, 255), "sel": (0, 56, 98),
        },
    },
    "mint": {
        "label": "Menta",
        "swatch": (68, 196, 122),
        "claro": {
            "paper": (216, 246, 224), "header": (186, 236, 200), "border": (154, 212, 172),
            "fg": (18, 58, 34), "muted": (68, 124, 88), "cursor": (24, 142, 74), "sel": (174, 228, 190),
        },
        "oscuro": {
            "paper": (24, 56, 40), "header": (32, 72, 52), "border": (58, 114, 84),
            "fg": (214, 246, 224), "muted": (132, 192, 156), "cursor": (94, 224, 146), "sel": (44, 96, 68),
        },
        "contraste": {
            "paper": (0, 0, 0), "header": (0, 24, 14), "border": (90, 255, 160),
            "fg": (230, 255, 240), "muted": (140, 240, 185), "cursor": (90, 255, 160), "sel": (0, 68, 38),
        },
    },
    "rose": {
        "label": "Rosa",
        "swatch": (240, 108, 154),
        "claro": {
            "paper": (255, 224, 236), "header": (252, 198, 218), "border": (230, 170, 192),
            "fg": (72, 22, 42), "muted": (142, 74, 100), "cursor": (196, 48, 104), "sel": (246, 186, 210),
        },
        "oscuro": {
            "paper": (66, 32, 46), "header": (84, 40, 58), "border": (130, 66, 90),
            "fg": (255, 224, 236), "muted": (208, 144, 168), "cursor": (255, 134, 178), "sel": (110, 52, 76),
        },
        "contraste": {
            "paper": (0, 0, 0), "header": (30, 0, 16), "border": (255, 130, 180),
            "fg": (255, 235, 245), "muted": (255, 170, 205), "cursor": (255, 130, 180), "sel": (78, 0, 42),
        },
    },
    "graphite": {
        "label": "Grafito",
        "swatch": (132, 140, 158),
        "claro": {
            "paper": (240, 242, 248), "header": (224, 228, 238), "border": (196, 202, 216),
            "fg": (28, 32, 42), "muted": (102, 108, 124), "cursor": (30, 79, 140), "sel": (204, 216, 238),
        },
        "oscuro": {
            "paper": (40, 44, 54), "header": (52, 56, 68), "border": (82, 88, 104),
            "fg": (232, 236, 246), "muted": (152, 158, 176), "cursor": (132, 178, 252), "sel": (68, 78, 104),
        },
        "contraste": {
            "paper": (0, 0, 0), "header": (22, 22, 22), "border": (255, 255, 255),
            "fg": (255, 255, 255), "muted": (210, 210, 210), "cursor": (255, 255, 0), "sel": (64, 64, 64),
        },
    },
}

SB_ROW_H = 48
SB_ROW_GAP = 4
SB_STRIDE = SB_ROW_H + SB_ROW_GAP


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _first_line(path):
    try:
        with open(path) as f:
            return f.readline()
    except OSError:
        return ""


def _summarize(text):
    """Compute (title, snippet, words, chars, lines_count) for a note."""
    lines = text.split("\n")
    title = ""
    snippet = ""
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if not title:
            title = s
        elif not snippet:
            snippet = s
            break
    words = len(text.split()) if text.strip() else 0
    chars = len(text)
    if not title:
        title = "(Nota vacía)"
    if not snippet:
        snippet = "%d pal." % words if words else "Sin contenido"
    return title, snippet, words, chars, len(lines)


def _wrap_text(text, max_w, f):
    """Wrap text into [(start, end, seg, is_para_end), ...] covering all indices [0..len(text)]."""
    max_w = max(24, int(max_w))
    vis = []
    pos = 0
    total = len(text)
    while True:
        nl = text.find("\n", pos)
        p_end = total if nl == -1 else nl
        para = text[pos:p_end]
        if not para:
            vis.append((pos, pos, "", True))
        else:
            i = 0
            n = len(para)
            while i < n:
                j = i
                last_fit = i
                nxt = n
                while j < n:
                    sp = para.find(" ", j)
                    nxt = (sp + 1) if sp != -1 else n
                    if ui.width(para[i:nxt], f) <= max_w:
                        last_fit = nxt
                        j = nxt
                    else:
                        break
                if last_fit > i:
                    end = last_fit
                else:
                    lo, hi = i + 1, nxt
                    best = i + 1
                    while lo <= hi:
                        mid = (lo + hi) // 2
                        if ui.width(para[i:mid], f) <= max_w:
                            best = mid
                            lo = mid + 1
                        else:
                            hi = mid - 1
                    end = best
                vis.append((pos + i, pos + end, para[i:end], end == n))
                i = end
        if nl == -1:
            break
        pos = nl + 1
    return vis


class App(Base):
    title = "Notas"
    size = (680, 460)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self._ensure_folder()
        self._meta = self._load_meta()

        files = sorted(
            n for n in os.listdir(FOLDER)
            if n.endswith(".txt") and not n.startswith(".")
        )
        self.notes = files or [self.new_name()]
        self._cache = {}
        for i, name in enumerate(self.notes):
            txt = self._read_disk(name)
            self._cache[name] = {
                "text": txt,
                "lower": txt.lower(),
                "summary": _summarize(txt),
            }
            if name not in self._meta["colors"]:
                self._meta["colors"][name] = THEME_KEYS[i % len(THEME_KEYS)]

        last_name = self._meta.get("last")
        self.current = self.notes.index(last_name) if last_name in self.notes else 0
        self.text = self.load()
        self.cursor = len(self.text)
        self._sel_all = False
        self._editor_focus = True

        # Versioned caches to eliminate per-frame wrap / stats / filter work
        self._text_ver = 1
        self._wrap_key = None
        self._vis = []
        self._stats_ver = -1
        self._stats = (0, 0, 1)
        self._filter_ver = -1
        self._filtered = list(range(len(self.notes)))
        self._list_ver = 0

        # Smooth scroll state (editor & sidebar)
        self._ed_scroll = 0.0
        self._ed_target = 0.0
        self._sb_scroll = 0.0
        self._sb_target = 0.0
        self._last_tick_ms = None
        self._sb_drag = False
        self._sb_drag_off = 0
        self._ed_drag = False
        self._ed_drag_off = 0

        # Undo / redo per note & delete confirmation / undo banner
        self._undo = []
        self._redo = []
        self._max_undo = 50
        self._last_undo_kind = None
        self._last_undo_ms = 0
        self._confirm_delete = False
        self._undo_del = None
        self._undo_del_ms = 0
        self._saved_flash_ms = None
        self._save_err = False

        # Hover state
        self._hover_row = -1
        self._hover_swatch = -1
        self._hover_clear = False
        self._hover_banner_btn = None
        self._hover_ed_sb = False
        self._hover_empty_reset = False

        # Widgets
        self.form = ui.Form()
        self.add_btn = self.form.add(ui.Button((0, 0, 90, 28), "+ Nueva", self.add, primary=True))
        self.del_btn = self.form.add(ui.Button((0, 0, 72, 28), "Borrar", self.request_delete))
        self.search_field = self.form.add(ui.Field((0, 0, 160, 28), "", placeholder="Buscar..."))
        self._last_query = ""

        # Layout rects & cached editor viewport surface
        self._sb_rect = pygame.Rect(0, 0, 0, 0)
        self._list_rect = pygame.Rect(0, 0, 0, 0)
        self._clear_rect = pygame.Rect(0, 0, 0, 0)
        self._empty_reset_rect = pygame.Rect(0, 0, 0, 0)
        self._paper_rect = pygame.Rect(0, 0, 0, 0)
        self._hdr_rect = pygame.Rect(0, 0, 0, 0)
        self._banner_rect = pygame.Rect(0, 0, 0, 0)
        self._banner_yes_rect = pygame.Rect(0, 0, 0, 0)
        self._banner_no_rect = pygame.Rect(0, 0, 0, 0)
        self._ftr_rect = pygame.Rect(0, 0, 0, 0)
        self._ed_rect = pygame.Rect(0, 0, 0, 0)
        self._ed_sb_rect = pygame.Rect(0, 0, 0, 0)
        self._ed_thumb = pygame.Rect(0, 0, 0, 0)
        self._swatch_rects = []
        self._ed_surf = None
        self._ed_surf_size = (0, 0)

        w = getattr(win, "w", self.size[0])
        h = getattr(win, "h", self.size[1])
        self._layout(w, h)
        self._save_meta()

    # ---- storage & metadata ----
    def _ensure_folder(self):
        try:
            os.mkdir("/disk")
        except OSError:
            pass
        try:
            os.mkdir(FOLDER)
        except OSError:
            pass

    def _load_meta(self):
        try:
            with open(META_FILE) as f:
                data = json.load(f)
            if isinstance(data, dict):
                colors = data.get("colors")
                if not isinstance(colors, dict):
                    colors = {}
                return {"colors": colors, "last": data.get("last")}
        except Exception:
            pass
        return {"colors": {}, "last": None}

    def _save_meta(self):
        try:
            if 0 <= self.current < len(self.notes):
                self._meta["last"] = self.notes[self.current]
            from office import files
            files.write(META_FILE, json.dumps(self._meta))
        except Exception:
            pass

    def _read_disk(self, name):
        try:
            with open(FOLDER + "/" + name) as f:
                return f.read().replace("\r\n", "\n")
        except OSError:
            return ""

    def _note_theme_key(self, idx):
        if 0 <= idx < len(self.notes):
            k = self._meta["colors"].get(self.notes[idx])
            if k in THEMES:
                return k
        return THEME_KEYS[idx % len(THEME_KEYS)]

    def _theme_palette(self, key):
        mode = getattr(T, "mode", "claro")
        if mode not in ("claro", "oscuro", "contraste"):
            mode = "claro"
        return THEMES.get(key, THEMES["yellow"])[mode]

    def _update_cache(self, name, text):
        self._cache[name] = {
            "text": text,
            "lower": text.lower(),
            "summary": _summarize(text),
        }

    def new_name(self):
        n = 1
        while _exists(FOLDER + "/nota%d.txt" % n):
            n += 1
        name = "nota%d.txt" % n
        try:
            with open(FOLDER + "/" + name, "w") as f:
                f.write("")
        except OSError:
            pass
        return name

    def load(self):
        if not (0 <= self.current < len(self.notes)):
            return ""
        name = self.notes[self.current]
        txt = self._read_disk(name)
        self._update_cache(name, txt)
        return txt

    def save(self):
        if not (0 <= self.current < len(self.notes)):
            return
        name = self.notes[self.current]
        self._update_cache(name, self.text)
        from office import files
        try:
            files.write(FOLDER + "/" + name, self.text)       # never leaves a half-written note
            self._save_err = False
        except OSError:
            self._save_err = True

    def _switch_note(self, idx):
        if not (0 <= idx < len(self.notes)):
            return
        if idx != self.current:
            self.save()
            self.current = idx
            self.text = self.load()
            self.cursor = len(self.text)
            self._sel_all = False
            self._undo = []
            self._redo = []
            self._last_undo_kind = None
            self._ed_scroll = 0.0
            self._ed_target = 0.0
            self._text_ver += 1
            self._confirm_delete = False
            self._save_meta()
        self._editor_focus = True
        self.search_field.focus = False

    def add(self):
        self.save()
        next_idx = (THEME_KEYS.index(self._note_theme_key(self.current)) + 1) % len(THEME_KEYS) if self.notes else 0
        name = self.new_name()
        self.notes.append(name)
        self._meta["colors"][name] = THEME_KEYS[next_idx]
        self._update_cache(name, "")
        self.current = len(self.notes) - 1
        self.text = ""
        self.cursor = 0
        self._sel_all = False
        self._undo = []
        self._redo = []
        self._last_undo_kind = None
        self._ed_scroll = 0.0
        self._ed_target = 0.0
        self._confirm_delete = False
        if self.search_field.text:
            self.search_field.set("")
            self._last_query = ""
        self._list_ver += 1
        self._text_ver += 1
        self._editor_focus = True
        self.search_field.focus = False
        self._ensure_sb_visible(self.current)
        self._save_meta()
        self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
        _sfx("click")

    def request_delete(self):
        self._editor_focus = True
        self.search_field.focus = False
        if not self.text.strip():
            self.delete()
            return
        self._confirm_delete = not self._confirm_delete
        self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
        _sfx("click")

    def delete(self):
        if not self.notes:
            return
        idx = max(0, min(len(self.notes) - 1, self.current))
        name = self.notes[idx]
        theme_key = self._note_theme_key(idx)
        self._undo_del = (name, self.text, theme_key)
        self._undo_del_ms = time.ticks_ms()

        try:
            os.remove(FOLDER + "/" + name)
        except OSError:
            pass
        del self.notes[idx]
        self._cache.pop(name, None)
        self._meta["colors"].pop(name, None)

        if not self.notes:
            fresh = self.new_name()
            self.notes = [fresh]
            self._meta["colors"][fresh] = THEME_KEYS[0]
            self._update_cache(fresh, "")
            self.current = 0
            self.text = ""
        else:
            self.current = min(idx, len(self.notes) - 1)
            self.text = self.load()

        self.cursor = len(self.text)
        self._sel_all = False
        self._undo = []
        self._redo = []
        self._last_undo_kind = None
        self._ed_scroll = 0.0
        self._ed_target = 0.0
        self._confirm_delete = False
        self._list_ver += 1
        self._text_ver += 1
        self._save_meta()
        self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
        _sfx("trash")

    def undo_delete(self):
        if not self._undo_del:
            return
        name, text, theme_key = self._undo_del
        self._undo_del = None
        self.save()
        # If the only note is an untouched empty placeholder, replace it cleanly
        if len(self.notes) == 1 and self.text == "" and not self._undo:
            placeholder = self.notes[0]
            if placeholder != name:
                try:
                    os.remove(FOLDER + "/" + placeholder)
                except OSError:
                    pass
                self._cache.pop(placeholder, None)
                self._meta["colors"].pop(placeholder, None)
                self.notes = []

        if name in self.notes or _exists(FOLDER + "/" + name):
            name = self.new_name()
        try:
            with open(FOLDER + "/" + name, "w") as f:
                f.write(text)
        except OSError:
            pass
        self.notes.append(name)
        self.notes.sort()
        self._meta["colors"][name] = theme_key if theme_key in THEMES else THEME_KEYS[0]
        self._update_cache(name, text)
        self.current = self.notes.index(name)
        self.text = text
        self.cursor = len(self.text)
        self._sel_all = False
        self._undo = []
        self._redo = []
        self._last_undo_kind = None
        self._ed_scroll = 0.0
        self._ed_target = 0.0
        self._list_ver += 1
        self._text_ver += 1
        self._ensure_sb_visible(self.current)
        self._save_meta()
        self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
        _sfx("click")

    # ---- layout & resizing ----
    def _banner_active(self):
        return self._confirm_delete or (self._undo_del is not None)

    def _layout(self, w, h):
        w = max(300, int(w))
        h = max(220, int(h))
        pad = 10
        gap = 10
        sb_w = max(144, min(224, int(w * 0.31)))
        self._sb_rect = pygame.Rect(pad, pad, sb_w, h - pad * 2)

        sx = pad + 8
        sw = sb_w - 16
        sw_add = max(72, int((sw - 6) * 0.56))
        self.add_btn.rect = pygame.Rect(sx, pad + 8, sw_add, 28)
        self.del_btn.rect = pygame.Rect(sx + sw_add + 6, pad + 8, sw - sw_add - 6, 28)

        self.search_field.rect = pygame.Rect(sx, pad + 42, sw, 28)
        self._clear_rect = pygame.Rect(sx + sw - 22, pad + 46, 18, 20)

        list_y = pad + 96
        self._list_rect = pygame.Rect(sx, list_y, sw, max(36, self._sb_rect.bottom - list_y - 8))

        px = self._sb_rect.right + gap
        pw = max(140, w - px - pad)
        ph = h - pad * 2
        self._paper_rect = pygame.Rect(px, pad, pw, ph)
        self._hdr_rect = pygame.Rect(px, pad, pw, 38)
        self._ftr_rect = pygame.Rect(px, pad + ph - 26, pw, 26)

        # 5 swatch circles on right of card header
        sw_size = 18
        sw_step = 22
        sw_x0 = px + pw - 12 - len(THEME_KEYS) * sw_step + 4
        sw_y = pad + (38 - sw_size) // 2
        self._swatch_rects = [
            pygame.Rect(sw_x0 + i * sw_step, sw_y, sw_size, sw_size)
            for i in range(len(THEME_KEYS))
        ]

        banner_h = 0
        if self._banner_active():
            banner_h = 34
            self._banner_rect = pygame.Rect(px + 10, pad + 43, max(80, pw - 20), 28)
            bx = self._banner_rect.right - 6
            by = self._banner_rect.y + 3
            if self._confirm_delete:
                cw = 68
                yw = 68
                self._banner_no_rect = pygame.Rect(bx - cw, by, cw, 22)
                self._banner_yes_rect = pygame.Rect(bx - cw - 6 - yw, by, yw, 22)
            else:
                uw = 78
                self._banner_yes_rect = pygame.Rect(bx - uw, by, uw, 22)
                self._banner_no_rect = pygame.Rect(bx - uw - 24, by, 20, 22)
        else:
            self._banner_rect = pygame.Rect(0, 0, 0, 0)
            self._banner_yes_rect = pygame.Rect(0, 0, 0, 0)
            self._banner_no_rect = pygame.Rect(0, 0, 0, 0)

        ed_top = pad + 38 + banner_h + 6
        ed_bot = self._ftr_rect.y - 6
        ed_w = max(50, pw - 26)
        ed_h = max(28, ed_bot - ed_top)
        self._ed_rect = pygame.Rect(px + 12, ed_top, ed_w, ed_h)
        self._ed_sb_rect = pygame.Rect(self._paper_rect.right - 9, ed_top + 2, 5, max(12, ed_h - 4))
        self._wrap_key = None

    def resized(self, w, h):
        self._layout(w, h)
        self._clamp_scrolls()

    # ---- text metrics, wrapping & stats ----
    def _ed_font(self):
        return ui.font(14)

    def _line_h(self):
        return self._ed_font().get_height() + 4

    def _get_vis(self):
        f = self._ed_font()
        wrap_w = max(24, self._ed_rect.w - 14)
        key = (self._text_ver, wrap_w, id(f), getattr(f, "_px", 14))
        if key != self._wrap_key:
            self._vis = _wrap_text(self.text, wrap_w, f)
            self._wrap_key = key
        return self._vis

    def _get_stats(self):
        if self._stats_ver != self._text_ver:
            _, _, words, chars, lines = _summarize(self.text)
            self._stats = (words, chars, lines)
            self._stats_ver = self._text_ver
        return self._stats

    def _get_filtered(self):
        q = self.search_field.text
        if q != self._last_query:
            self._last_query = q
            self._list_ver += 1
            self._sb_scroll = 0.0
            self._sb_target = 0.0
        if self._filter_ver != self._list_ver:
            ql = q.strip().lower()
            if not ql:
                self._filtered = list(range(len(self.notes)))
            else:
                out = []
                for i, name in enumerate(self.notes):
                    entry = self._cache.get(name)
                    low = entry["lower"] if entry else ""
                    if ql in low or ql in name.lower():
                        out.append(i)
                self._filtered = out
            self._filter_ver = self._list_ver
        return self._filtered

    def _cursor_rc(self):
        vis = self._get_vis()
        c = max(0, min(len(self.text), self.cursor))
        for r, (s, e, _seg, is_end) in enumerate(vis):
            if c < e or (c == e and is_end):
                return r, c - s
        if not vis:
            return 0, 0
        return len(vis) - 1, len(vis[-1][2])

    def _max_ed_scroll(self):
        vis = self._get_vis()
        lh = self._line_h()
        total_h = len(vis) * lh + 12
        return max(0.0, float(total_h - self._ed_rect.h))

    def _max_sb_scroll(self):
        filt = self._get_filtered()
        total_h = len(filt) * SB_STRIDE
        return max(0.0, float(max(0, total_h - SB_ROW_GAP) - self._list_rect.h))

    def _clamp_scrolls(self):
        em = self._max_ed_scroll()
        self._ed_target = max(0.0, min(em, self._ed_target))
        self._ed_scroll = max(0.0, min(em, self._ed_scroll))
        sm = self._max_sb_scroll()
        self._sb_target = max(0.0, min(sm, self._sb_target))
        self._sb_scroll = max(0.0, min(sm, self._sb_scroll))

    def _ensure_cursor_visible(self):
        r, _ = self._cursor_rc()
        lh = self._line_h()
        top_y = r * lh
        bot_y = top_y + lh + 6
        if top_y < self._ed_target:
            self._ed_target = float(top_y)
        elif bot_y > self._ed_target + self._ed_rect.h:
            self._ed_target = float(bot_y - self._ed_rect.h)
        self._ed_target = max(0.0, min(self._max_ed_scroll(), self._ed_target))

    def _ensure_sb_visible(self, note_idx):
        filt = self._get_filtered()
        if note_idx not in filt:
            return
        pos_i = filt.index(note_idx)
        y0 = pos_i * SB_STRIDE
        y1 = y0 + SB_ROW_H
        if y0 < self._sb_target:
            self._sb_target = float(y0)
        elif y1 > self._sb_target + self._list_rect.h:
            self._sb_target = float(y1 - self._list_rect.h)
        self._sb_target = max(0.0, min(self._max_sb_scroll(), self._sb_target))

    # ---- editing & undo ----
    def _push_undo(self, kind="edit", coalesce=False):
        now = time.ticks_ms()
        if (coalesce and self._undo and self._last_undo_kind == kind
                and time.ticks_diff(now, self._last_undo_ms) < 600):
            self._last_undo_ms = now
            return
        self._undo.append((self.text, self.cursor))
        if len(self._undo) > self._max_undo:
            self._undo.pop(0)
        self._redo = []
        self._last_undo_kind = kind
        self._last_undo_ms = now

    def _apply_edit(self, new_text, new_cursor):
        self.text = new_text
        self.cursor = max(0, min(len(self.text), new_cursor))
        self._sel_all = False
        self._text_ver += 1
        self._list_ver += 1
        self.save()
        self._ensure_cursor_visible()

    def _insert_str(self, s, kind="insert", coalesce=False):
        if not s:
            return
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        self._push_undo(kind=kind, coalesce=coalesce)
        if self._sel_all:
            self._apply_edit(s, len(s))
        else:
            new_t = self.text[:self.cursor] + s + self.text[self.cursor:]
            self._apply_edit(new_t, self.cursor + len(s))

    def undo(self):
        if not self._undo:
            return False
        self._redo.append((self.text, self.cursor))
        if len(self._redo) > self._max_undo:
            self._redo.pop(0)
        txt, cur = self._undo.pop()
        self._last_undo_kind = None
        self._apply_edit(txt, cur)
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append((self.text, self.cursor))
        if len(self._undo) > self._max_undo:
            self._undo.pop(0)
        txt, cur = self._redo.pop()
        self._last_undo_kind = None
        self._apply_edit(txt, cur)
        return True

    def _pos_to_cursor(self, pos):
        vis = self._get_vis()
        if not vis:
            return 0
        lh = self._line_h()
        rel_y = max(0, int(pos[1] - self._ed_rect.y + self._ed_scroll))
        row = max(0, min(len(vis) - 1, rel_y // lh))
        s, _e, seg, _is_end = vis[row]
        rel_x = max(0, pos[0] - self._ed_rect.x - 4)
        f = self._ed_font()
        col = 0
        for idx in range(len(seg)):
            w1 = ui.width(seg[:idx + 1], f)
            w0 = ui.width(seg[:idx], f) if idx else 0
            if rel_x < (w0 + w1) // 2:
                break
            col = idx + 1
        return s + col

    def _move_vert(self, delta):
        vis = self._get_vis()
        if not vis:
            return
        row, col = self._cursor_rc()
        nr = max(0, min(len(vis) - 1, row + delta))
        if nr == row:
            self.cursor = 0 if delta < 0 else len(self.text)
            self._ensure_cursor_visible()
            return
        f = self._ed_font()
        target_x = ui.width(vis[row][2][:col], f)
        s, _e, seg, _is_end = vis[nr]
        best = 0
        for idx in range(len(seg)):
            w1 = ui.width(seg[:idx + 1], f)
            w0 = ui.width(seg[:idx], f) if idx else 0
            if target_x < (w0 + w1) // 2:
                break
            best = idx + 1
        self.cursor = s + best
        self._ensure_cursor_visible()

    # ---- tick & draw ----
    def tick(self, now_ms):
        dt = 16 if self._last_tick_ms is None else max(1, min(60, time.ticks_diff(now_ms, self._last_tick_ms)))
        self._last_tick_ms = now_ms
        dirty = False
        alpha = min(1.0, dt / 42.0)

        if abs(self._ed_target - self._ed_scroll) > 0.4:
            self._ed_scroll += (self._ed_target - self._ed_scroll) * alpha
            dirty = True
        elif self._ed_scroll != self._ed_target:
            self._ed_scroll = self._ed_target
            dirty = True

        if abs(self._sb_target - self._sb_scroll) > 0.4:
            self._sb_scroll += (self._sb_target - self._sb_scroll) * alpha
            dirty = True
        elif self._sb_scroll != self._sb_target:
            self._sb_scroll = self._sb_target
            dirty = True

        if self._undo_del is not None and time.ticks_diff(now_ms, self._undo_del_ms) >= 6000:
            self._undo_del = None
            self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
            dirty = True

        if self._saved_flash_ms is not None and time.ticks_diff(now_ms, self._saved_flash_ms) >= 1800:
            self._saved_flash_ms = None
            dirty = True

        return dirty

    def _draw_sidebar(self, surf):
        sr = self._sb_rect
        surf.blit(glass.panel(sr.w, sr.h, radius=12, alpha=185), sr.topleft)

        self.add_btn.draw(surf)
        self.del_btn.draw(surf)
        self.search_field.draw(surf)

        # Clear search pill inside search field when non-empty
        if self.search_field.text:
            cr = self._clear_rect
            c_bg = T.BUTTON_HI if self._hover_clear else T.BUTTON
            ui.box(surf, cr, c_bg, None, 6)
            sf = ui.font(11, bold=True)
            ui.text(surf, "x", cr.centerx, cr.y + (cr.h - sf.get_height()) // 2, T.MUTED, sf, center=True)

        filt = self._get_filtered()
        cf = ui.font(11)
        if self.search_field.text.strip():
            cnt_txt = "%d de %d notas" % (len(filt), len(self.notes))
        else:
            cnt_txt = "%d nota%s" % (len(self.notes), "" if len(self.notes) == 1 else "s")
        ui.text(surf, cnt_txt, sr.x + 10, sr.y + 76, T.MUTED, cf, max_w=sr.w - 20)

        lr = self._list_rect
        if not filt:
            ui.text(surf, "Sin resultados", lr.centerx, lr.y + 24, T.MUTED, ui.FONT(), center=True)
            rw, rh = min(lr.w - 16, 120), 26
            self._empty_reset_rect = pygame.Rect(lr.centerx - rw // 2, lr.y + 52, rw, rh)
            ui.box(surf, self._empty_reset_rect, T.BUTTON_HI if self._hover_empty_reset else T.BUTTON, T.FIELD_BORDER, 7)
            ui.text(surf, "Limpiar filtro", self._empty_reset_rect.centerx,
                    self._empty_reset_rect.y + (rh - cf.get_height()) // 2, T.TEXT, cf, center=True)
            return

        self._empty_reset_rect = pygame.Rect(0, 0, 0, 0)
        f_title = ui.font(13, bold=True)
        f_sub = ui.font(11)
        max_sc = self._max_sb_scroll()
        scroll_pad = 8 if max_sc > 0 else 0
        row_w = lr.w - scroll_pad

        for pos_i, note_idx in enumerate(filt):
            ry = int(lr.y + pos_i * SB_STRIDE - self._sb_scroll)
            if ry + SB_ROW_H <= lr.y or ry >= lr.bottom:
                continue
            # Keep rows cleanly inside sidebar list bounds
            vis_y = max(lr.y, ry)
            vis_bot = min(lr.bottom, ry + SB_ROW_H)
            if vis_bot - vis_y < 14:
                continue
            r = pygame.Rect(lr.x, vis_y, row_w, vis_bot - vis_y)
            active = (note_idx == self.current)
            hovered = (pos_i == self._hover_row)
            if active:
                bg = T.SELECT
                border = T.ACCENT if glass.is_contrast() else T.FIELD_BORDER
            elif hovered:
                bg = T.BUTTON_HI
                border = None
            else:
                bg = T.FIELD if not glass.is_dark() else (42, 46, 58)
                border = None
            ui.box(surf, r, bg, border, 9)

            if vis_bot - vis_y < 18:
                continue

            name = self.notes[note_idx]
            entry = self._cache.get(name)
            title, snippet, _w, _c, _l = entry["summary"] if entry else _summarize("")
            t_key = self._note_theme_key(note_idx)
            sw_col = THEMES[t_key]["swatch"]

            dot_y = ry + 15
            if lr.y + 5 <= dot_y <= lr.bottom - 5:
                pygame.draw.circle(surf, sw_col, (r.x + 12, dot_y), 5)
                if glass.is_contrast():
                    pygame.draw.circle(surf, T.TEXT, (r.x + 12, dot_y), 5, 1)

            fg_t = T.TEXT
            fg_s = T.MUTED
            ty = ry + 7
            sy = ry + 26
            if ty >= lr.y and ty + f_title.get_height() <= lr.bottom:
                ui.text(surf, title, r.x + 23, ty, fg_t, f_title, max_w=r.w - 30)
            if sy >= lr.y and sy + f_sub.get_height() <= lr.bottom:
                ui.text(surf, snippet, r.x + 23, sy, fg_s, f_sub, max_w=r.w - 30)

        if max_sc > 0:
            total_h = len(filt) * SB_STRIDE - SB_ROW_GAP
            track_h = max(12, lr.h - 4)
            th = max(18, int(track_h * lr.h / max(1, total_h)))
            ty = lr.y + 2 + int((track_h - th) * self._sb_scroll / max_sc)
            pygame.draw.rect(surf, T.MUTED, (lr.right - 5, ty, 4, th), 0, 2)

    def _draw_editor(self, surf, pal):
        er = self._ed_rect
        if er.w <= 0 or er.h <= 0:
            return
        if self._ed_surf is None or self._ed_surf_size != (er.w, er.h):
            self._ed_surf = pygame.Surface((er.w, er.h))
            self._ed_surf_size = (er.w, er.h)

        es = self._ed_surf
        es.fill(pal["paper"])

        f = self._ed_font()
        lh = self._line_h()
        vis = self._get_vis()
        scroll = self._ed_scroll

        if not self.text and not self._sel_all:
            ui.text(es, "Escribe tu nota aquí...", 4, 4, pal["muted"], f, max_w=er.w - 12)
        else:
            first_row = max(0, int(scroll) // lh)
            last_row = min(len(vis), int(scroll + er.h) // lh + 2)
            for r in range(first_row, last_row):
                _s, _e, seg, _is_end = vis[r]
                ly = int(r * lh - scroll) + 2
                if self._sel_all and seg:
                    sw = min(er.w - 8, ui.width(seg, f) + 4)
                    pygame.draw.rect(es, pal["sel"], (2, ly, sw, lh - 2), 0, 4)
                if seg:
                    ui.text(es, seg, 4, ly, pal["fg"], f)

        # Crisp caret when editor is focused
        if self._editor_focus and not self.search_field.focus:
            crow, ccol = self._cursor_rc()
            cy = int(crow * lh - scroll) + 2
            if -lh < cy < er.h:
                seg = vis[crow][2] if crow < len(vis) else ""
                cx = 4 + ui.width(seg[:ccol], f)
                cx = min(er.w - 3, cx)
                pygame.draw.line(es, pal["cursor"], (cx, cy + 1), (cx, cy + f.get_height()), 2)

        surf.blit(es, er.topleft)

        # Editor scrollbar pill
        max_sc = self._max_ed_scroll()
        if max_sc > 0:
            sbr = self._ed_sb_rect
            total_h = len(vis) * lh + 12
            th = max(20, int(sbr.h * er.h / max(1, total_h)))
            ty = sbr.y + int((sbr.h - th) * self._ed_scroll / max_sc)
            self._ed_thumb = pygame.Rect(sbr.x, ty, sbr.w, th)
            col = pal["fg"] if (self._ed_drag or self._hover_ed_sb) else pal["muted"]
            pygame.draw.rect(surf, col, self._ed_thumb, 0, 2)
        else:
            self._ed_thumb = pygame.Rect(0, 0, 0, 0)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        self._draw_sidebar(surf)

        pr = self._paper_rect
        t_key = self._note_theme_key(self.current)
        pal = self._theme_palette(t_key)

        # Sticky paper card + tinted top header strip
        ui.box(surf, pr, pal["paper"], pal["border"], 12)
        if pr.w > 4 and pr.h > 40:
            pygame.draw.rect(surf, pal["header"], (pr.x + 1, pr.y + 1, pr.w - 2, 37), 0, 11)
            pygame.draw.rect(surf, pal["header"], (pr.x + 1, pr.y + 24, pr.w - 2, 14))
            pygame.draw.line(surf, pal["border"], (pr.x + 1, pr.y + 38), (pr.right - 2, pr.y + 38))
        if glass.is_contrast():
            ui.box(surf, pr, None, pal["border"], 12)

        # Header title & 5 color swatches
        hf = ui.font(12, bold=True)
        note_name = self.notes[self.current] if 0 <= self.current < len(self.notes) else "nota.txt"
        sw_left = self._swatch_rects[0].x if self._swatch_rects else pr.right - 12
        hdr_max_w = max(40, sw_left - pr.x - 20)
        ui.text(surf, note_name, pr.x + 12, pr.y + (38 - hf.get_height()) // 2, pal["fg"], hf, max_w=hdr_max_w)

        for i, key in enumerate(THEME_KEYS):
            if i >= len(self._swatch_rects):
                break
            sr = self._swatch_rects[i]
            cx, cy = sr.centerx, sr.centery
            col = THEMES[key]["swatch"]
            is_cur = (key == t_key)
            is_hov = (i == self._hover_swatch)
            if is_cur:
                pygame.draw.circle(surf, pal["fg"], (cx, cy), 8, 2)
            elif is_hov:
                pygame.draw.circle(surf, pal["muted"], (cx, cy), 8, 1)
            pygame.draw.circle(surf, col, (cx, cy), 5)

        # Inline confirmation or undo banner
        if self._banner_active() and self._banner_rect.w > 0:
            br = self._banner_rect
            ui.box(surf, br, T.FIELD, T.RED if self._confirm_delete else T.ACCENT, 8)
            bf = ui.font(12, bold=True)
            b_sm = ui.font(11, bold=True)
            by = br.y + (br.h - bf.get_height()) // 2
            msg_max = max(40, self._banner_yes_rect.x - br.x - 14)
            if self._confirm_delete:
                ui.text(surf, "Borrar esta nota?", br.x + 10, by, T.TEXT, bf, max_w=msg_max)
                yes_bg = T.RED
                if self._hover_banner_btn == "yes":
                    yes_bg = (min(255, yes_bg[0]), min(255, yes_bg[1] + 24), min(255, yes_bg[2] + 24))
                ui.box(surf, self._banner_yes_rect, yes_bg, None, 6)
                ui.text(surf, "Borrar", self._banner_yes_rect.centerx,
                        self._banner_yes_rect.y + (22 - b_sm.get_height()) // 2, (255, 255, 255), b_sm, center=True)
                no_bg = T.BUTTON_HI if self._hover_banner_btn == "no" else T.BUTTON
                ui.box(surf, self._banner_no_rect, no_bg, T.FIELD_BORDER, 6)
                ui.text(surf, "Cancelar", self._banner_no_rect.centerx,
                        self._banner_no_rect.y + (22 - b_sm.get_height()) // 2, T.TEXT, b_sm, center=True)
            else:
                ui.text(surf, "Nota borrada", br.x + 10, by, T.TEXT, bf, max_w=msg_max)
                yes_bg = T.ACCENT
                ui.box(surf, self._banner_yes_rect, yes_bg, None, 6)
                ui.text(surf, "Deshacer", self._banner_yes_rect.centerx,
                        self._banner_yes_rect.y + (22 - b_sm.get_height()) // 2, T.ACCENT_TEXT, b_sm, center=True)
                no_bg = T.BUTTON_HI if self._hover_banner_btn == "no" else T.BUTTON
                ui.box(surf, self._banner_no_rect, no_bg, None, 6)
                ui.text(surf, "x", self._banner_no_rect.centerx,
                        self._banner_no_rect.y + (22 - b_sm.get_height()) // 2, T.MUTED, b_sm, center=True)

        # Editor text viewport
        self._draw_editor(surf, pal)

        # Footer divider + word/char counter & save badge
        fr = self._ftr_rect
        pygame.draw.line(surf, pal["border"], (pr.x + 1, fr.y), (pr.right - 2, fr.y))
        ff = ui.font(11)
        fy = fr.y + (fr.h - ff.get_height()) // 2
        words, chars, lines = self._get_stats()
        stats_full = "%d lín  |  %d palabras  |  %d car." % (lines, words, chars)
        stats_short = "%d pal  |  %d car." % (words, chars)
        if self._save_err:
            status_txt = "Error al guardar"
            status_col = T.RED
        elif self._saved_flash_ms is not None:
            status_txt = "Guardado"
            status_col = pal["cursor"]
        else:
            status_txt = "Auto-guardado"
            status_col = pal["muted"]
        st_w = ui.width(status_txt, ff)
        avail = max(40, fr.w - st_w - 30)
        stats_shown = stats_full if ui.width(stats_full, ff) <= avail else stats_short
        ui.text(surf, stats_shown, fr.x + 12, fy, pal["muted"], ff, max_w=avail)
        ui.text(surf, status_txt, fr.right - st_w - 12, fy, status_col, ff)

    # ---- events ----
    def event(self, ev, pos):
        # Editor scrollbar dragging
        if self._ed_drag:
            if ev.type == pygame.MOUSEMOTION and pos:
                max_sc = self._max_ed_scroll()
                denom = max(1, self._ed_sb_rect.h - self._ed_thumb.h)
                rel = max(0, min(denom, pos[1] - self._ed_drag_off - self._ed_sb_rect.y))
                v = (rel * max_sc / denom) if max_sc > 0 else 0.0
                self._ed_scroll = v
                self._ed_target = v
                return True
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._ed_drag = False
                return True

        # Sidebar scrollbar dragging
        if self._sb_drag:
            if ev.type == pygame.MOUSEMOTION and pos:
                filt = self._get_filtered()
                max_sc = self._max_sb_scroll()
                total_h = max(1, len(filt) * SB_STRIDE - SB_ROW_GAP)
                th = max(18, int(max(12, self._list_rect.h - 4) * self._list_rect.h / total_h))
                denom = max(1, self._list_rect.h - 4 - th)
                rel = max(0, min(denom, pos[1] - self._sb_drag_off - self._list_rect.y - 2))
                v = (rel * max_sc / denom) if max_sc > 0 else 0.0
                self._sb_scroll = v
                self._sb_target = v
                return True
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._sb_drag = False
                return True

        # Hover tracking
        if ev.type == pygame.MOUSEMOTION:
            changed = False
            if self.add_btn.event(ev, pos):
                changed = True
            if self.del_btn.event(ev, pos):
                changed = True

            nh_clear = bool(self.search_field.text) and ui.inside(self._clear_rect, pos)
            if nh_clear != self._hover_clear:
                self._hover_clear = nh_clear
                changed = True

            nh_reset = bool(self._empty_reset_rect.w) and ui.inside(self._empty_reset_rect, pos)
            if nh_reset != self._hover_empty_reset:
                self._hover_empty_reset = nh_reset
                changed = True

            nh_row = -1
            if pos and ui.inside(self._list_rect, pos):
                filt = self._get_filtered()
                idx = int(pos[1] - self._list_rect.y + self._sb_scroll) // SB_STRIDE
                if 0 <= idx < len(filt):
                    y_in = (pos[1] - self._list_rect.y + self._sb_scroll) - idx * SB_STRIDE
                    if 0 <= y_in <= SB_ROW_H:
                        nh_row = idx
            if nh_row != self._hover_row:
                self._hover_row = nh_row
                changed = True

            nh_sw = -1
            if pos:
                for i, sr in enumerate(self._swatch_rects):
                    if sr.collidepoint(pos):
                        nh_sw = i
                        break
            if nh_sw != self._hover_swatch:
                self._hover_swatch = nh_sw
                changed = True

            nh_bb = None
            if self._banner_active() and pos:
                if self._banner_yes_rect.collidepoint(pos):
                    nh_bb = "yes"
                elif self._banner_no_rect.collidepoint(pos):
                    nh_bb = "no"
            if nh_bb != self._hover_banner_btn:
                self._hover_banner_btn = nh_bb
                changed = True

            nh_esb = bool(self._ed_thumb.w) and (pos is not None and self._ed_thumb.collidepoint(pos))
            if nh_esb != self._hover_ed_sb:
                self._hover_ed_sb = nh_esb
                changed = True

            return changed

        # Mouse wheel scrolling
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5) and pos:
            if ui.inside(self._list_rect, pos):
                step = -SB_STRIDE if ev.button == 4 else SB_STRIDE
                self._sb_target = max(0.0, min(self._max_sb_scroll(), self._sb_target + step))
                return True
            if ui.inside(self._paper_rect, pos):
                step = -self._line_h() * 3 if ev.button == 4 else self._line_h() * 3
                self._ed_target = max(0.0, min(self._max_ed_scroll(), self._ed_target + step))
                return True

        # Clear search button before search field handles click
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos:
            if self.search_field.text and ui.inside(self._clear_rect, pos):
                self.search_field.set("")
                self._get_filtered()
                _sfx("click")
                return True
            if self._empty_reset_rect.w and ui.inside(self._empty_reset_rect, pos):
                self.search_field.set("")
                self._get_filtered()
                _sfx("click")
                return True

        # Top buttons & search field clicks
        if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) and ev.button == 1:
            if self.add_btn.event(ev, pos) or self.del_btn.event(ev, pos):
                return True
            if ev.type == pygame.MOUSEBUTTONDOWN and ui.inside(self.search_field.rect, pos):
                self._editor_focus = False
                return self.search_field.event(ev, pos)

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos:
            # Color swatches
            for i, sr in enumerate(self._swatch_rects):
                if sr.collidepoint(pos):
                    if 0 <= self.current < len(self.notes):
                        self._meta["colors"][self.notes[self.current]] = THEME_KEYS[i]
                        self._save_meta()
                        _sfx("click")
                    self._editor_focus = True
                    self.search_field.focus = False
                    return True

            # Inline confirmation / undo banner
            if self._banner_active():
                if self._banner_yes_rect.collidepoint(pos):
                    if self._confirm_delete:
                        self.delete()
                    else:
                        self.undo_delete()
                    return True
                if self._banner_no_rect.collidepoint(pos):
                    self._confirm_delete = False
                    self._undo_del = None
                    self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
                    _sfx("click")
                    return True

            # Sidebar list click
            if ui.inside(self._list_rect, pos):
                self.search_field.focus = False
                self._editor_focus = True
                filt = self._get_filtered()
                # Check scrollbar click
                if self._max_sb_scroll() > 0 and pos[0] >= self._list_rect.right - 8:
                    self._sb_drag = True
                    self._sb_drag_off = 0
                    return True
                idx = int(pos[1] - self._list_rect.y + self._sb_scroll) // SB_STRIDE
                if 0 <= idx < len(filt):
                    self._switch_note(filt[idx])
                    _sfx("click")
                    return True
                return True

            # Editor scrollbar click
            if self._ed_thumb.w > 0 and (self._ed_thumb.collidepoint(pos) or self._ed_sb_rect.collidepoint(pos)):
                if self._ed_thumb.collidepoint(pos):
                    self._ed_drag = True
                    self._ed_drag_off = pos[1] - self._ed_thumb.y
                else:
                    max_sc = self._max_ed_scroll()
                    rel = (pos[1] - self._ed_sb_rect.y) / max(1, self._ed_sb_rect.h)
                    v = max(0.0, min(max_sc, rel * max_sc))
                    self._ed_scroll = v
                    self._ed_target = v
                return True

            # Paper editor click -> place cursor
            if ui.inside(self._paper_rect, pos):
                self._editor_focus = True
                self.search_field.focus = False
                self._sel_all = False
                if ui.inside(self._ed_rect, pos):
                    self.cursor = self._pos_to_cursor(pos)
                    self._ensure_cursor_visible()
                return True

        # Keyboard events
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            c = ui.ctrl(ev)

            # Global shortcuts
            if c and k == pygame.K_n:
                self.add()
                return True
            if c and k == pygame.K_s:
                self.save()
                self._saved_flash_ms = time.ticks_ms()
                _sfx("click")
                return True
            if c and k == pygame.K_f:
                self.search_field.focus = True
                self._editor_focus = False
                _sfx("click")
                return True
            if c and k == pygame.K_d:
                self.request_delete()
                return True

            if k == pygame.K_ESCAPE:
                if self._confirm_delete:
                    self._confirm_delete = False
                    self._layout(getattr(self.win, "w", self.size[0]), getattr(self.win, "h", self.size[1]))
                    return True
                if self.search_field.focus:
                    if self.search_field.text:
                        self.search_field.set("")
                        self._get_filtered()
                    else:
                        self.search_field.focus = False
                        self._editor_focus = True
                    return True
                if self._sel_all:
                    self._sel_all = False
                    return True

            # Search field input
            if self.search_field.focus:
                if k in (pygame.K_RETURN, pygame.K_DOWN, pygame.K_TAB):
                    filt = self._get_filtered()
                    if filt and self.current not in filt:
                        self._switch_note(filt[0])
                    self.search_field.focus = False
                    self._editor_focus = True
                    return True
                if self.search_field.event(ev, pos):
                    self._get_filtered()
                    return True
                return False

            # Editor input
            if c and k == pygame.K_a:
                self._sel_all = True
                self.cursor = len(self.text)
                return True
            if c and k == pygame.K_c:
                clipboard.set(self.text)
                return True
            if c and k == pygame.K_x:
                clipboard.set(self.text)
                self._push_undo(kind="cut", coalesce=False)
                self._apply_edit("", 0)
                return True
            if c and k == pygame.K_v:
                self._insert_str(clipboard.get(), kind="paste", coalesce=False)
                return True
            if c and k == pygame.K_z:
                return self.redo() if ui.shift(ev) else self.undo()
            if c and k == pygame.K_y:
                return self.redo()

            if k == pygame.K_LEFT:
                self._sel_all = False
                self.cursor = max(0, self.cursor - 1)
                self._ensure_cursor_visible()
                return True
            if k == pygame.K_RIGHT:
                self._sel_all = False
                self.cursor = min(len(self.text), self.cursor + 1)
                self._ensure_cursor_visible()
                return True
            if k == pygame.K_UP:
                self._sel_all = False
                self._move_vert(-1)
                return True
            if k == pygame.K_DOWN:
                self._sel_all = False
                self._move_vert(1)
                return True
            if k == pygame.K_HOME:
                self._sel_all = False
                if c:
                    self.cursor = 0
                else:
                    vis = self._get_vis()
                    r, _ = self._cursor_rc()
                    self.cursor = vis[r][0] if vis else 0
                self._ensure_cursor_visible()
                return True
            if k == pygame.K_END:
                self._sel_all = False
                if c:
                    self.cursor = len(self.text)
                else:
                    vis = self._get_vis()
                    r, _ = self._cursor_rc()
                    if vis:
                        s, e, seg, is_end = vis[r]
                        self.cursor = e if is_end else max(s, e - 1)
                    else:
                        self.cursor = len(self.text)
                self._ensure_cursor_visible()
                return True
            if k == pygame.K_PAGEUP:
                self._sel_all = False
                step = max(1, self._ed_rect.h // self._line_h() - 1)
                self._move_vert(-step)
                return True
            if k == pygame.K_PAGEDOWN:
                self._sel_all = False
                step = max(1, self._ed_rect.h // self._line_h() - 1)
                self._move_vert(step)
                return True

            if k == pygame.K_BACKSPACE:
                if self._sel_all:
                    self._push_undo(kind="del", coalesce=False)
                    self._apply_edit("", 0)
                    return True
                if self.cursor > 0:
                    self._push_undo(kind="bs", coalesce=not c)
                    if c:
                        # Delete previous word
                        p = self.cursor
                        while p > 0 and self.text[p - 1] in (" ", "\t", "\n"):
                            p -= 1
                        while p > 0 and self.text[p - 1] not in (" ", "\t", "\n"):
                            p -= 1
                        self._apply_edit(self.text[:p] + self.text[self.cursor:], p)
                    else:
                        self._apply_edit(self.text[:self.cursor - 1] + self.text[self.cursor:], self.cursor - 1)
                return True
            if k == pygame.K_DELETE:
                if self._sel_all:
                    self._push_undo(kind="del", coalesce=False)
                    self._apply_edit("", 0)
                    return True
                if self.cursor < len(self.text):
                    self._push_undo(kind="del", coalesce=True)
                    self._apply_edit(self.text[:self.cursor] + self.text[self.cursor + 1:], self.cursor)
                return True
            if k == pygame.K_RETURN:
                self._insert_str("\n", kind="nl", coalesce=False)
                return True
            if k == pygame.K_TAB:
                self._insert_str("  ", kind="tab", coalesce=False)
                return True
            if ui.is_text_key(ev):
                self._insert_str(ev.unicode, kind="type", coalesce=True)
                return True
            return False

        return False

    def close(self):
        self.save()
        self._save_meta()
        return True
