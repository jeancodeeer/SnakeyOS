# JeanCode en pygame: chat con tus modelos en una ventana (SnakeyOS / CPython)
# o a pantalla completa dentro de PyKernel. El mismo código para los dos.
#
#   Enter envía · Shift+Enter nueva línea · Esc detiene la respuesta
#   F2 ajustes · F3 modelos · F4 historial · Ctrl+N conversación nueva · Ctrl+Q salir
import _thread
import time

import pygame

from jeancode import chat as C
from jeancode import net, providers
from jeancode.store import Store

try:
    from desktop import theme as T, ui, glass
    _HAS_DESKTOP = True
except ImportError:
    _HAS_DESKTOP = False
    T = None
    ui = None
    glass = None

VERSION = "1.2.2"

_SRCALPHA = getattr(getattr(pygame, "constants", pygame), "SRCALPHA", 65536)

# Fallback constants (CPython standalone without desktop/)
NIGHT = (22, 24, 30)
RAISE = (32, 36, 46)
RAISE2 = (42, 46, 58)
INK = (236, 240, 248)
SMOKE = (160, 166, 182)
ASH = (120, 126, 142)
LINE = (52, 56, 68)
LINE2 = (68, 74, 88)
LINE3 = (92, 98, 114)
OK = (168, 224, 152)
BAD = (255, 112, 106)

PAD = 12


def _now():
    try:
        return int(time.time())
    except Exception:          # noqa: BLE001
        return 0


def _ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


def _tint(col, delta):
    return (
        max(0, min(255, col[0] + delta)),
        max(0, min(255, col[1] + delta)),
        max(0, min(255, col[2] + delta)),
    )


def _blend_over(fg, bg):
    if len(fg) < 4 or fg[3] >= 255:
        return fg[:3]
    a = fg[3]
    inv = 255 - a
    return (
        (fg[0] * a + bg[0] * inv) // 255,
        (fg[1] * a + bg[1] * inv) // 255,
        (fg[2] * a + bg[2] * inv) // 255,
    )


def _mask(key):
    if not key:
        return ""
    return "*" * max(0, min(len(key), 24) - 4) + key[-4:]


def _split_blocks(text):
    """Split markdown into [(is_code, lang, part), ...] keeping optional fence language."""
    out = []
    code = False
    lang = ""
    buf = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            if buf or code:
                out.append((code, lang, "\n".join(buf)))
            buf = []
            if not code:
                code = True
                lang = stripped[3:].strip().split(" ")[0][:24]
            else:
                code = False
                lang = ""
            continue
        buf.append(line)
    if buf:
        out.append((code, lang, "\n".join(buf)))
    return out


def _parse_inline(line):
    """Parse **bold** and `code` spans on a single line cleanly (streaming-safe)."""
    if "*" not in line and "`" not in line:
        return [("normal", line)]
    spans = []
    buf = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "*" and i + 1 < n and line[i + 1] == "*":
            end = line.find("**", i + 2)
            if end > i + 2:
                if buf:
                    spans.append(("normal", "".join(buf)))
                    buf = []
                spans.append(("bold", line[i + 2:end]))
                i = end + 2
                continue
        elif ch == "`":
            end = line.find("`", i + 1)
            if end > i + 1:
                if buf:
                    spans.append(("normal", "".join(buf)))
                    buf = []
                spans.append(("code", line[i + 1:end]))
                i = end + 1
                continue
        buf.append(ch)
        i += 1
    if buf:
        spans.append(("normal", "".join(buf)))
    return spans or [("normal", "")]


class Field:
    """Una línea de texto editable."""

    def __init__(self, text=""):
        self.text = text
        self.pos = len(text)

    def insert(self, s):
        if not s:
            return
        self.text = self.text[: self.pos] + s + self.text[self.pos:]
        self.pos += len(s)

    def key(self, ev, ctrl=False):
        k = ev.key
        if ctrl and k == pygame.K_BACKSPACE and self.pos:
            i = self.pos
            while i > 0 and self.text[i - 1] in " \t\n":
                i -= 1
            while i > 0 and self.text[i - 1] not in " \t\n":
                i -= 1
            self.text = self.text[:i] + self.text[self.pos:]
            self.pos = i
        elif ctrl and k == pygame.K_LEFT:
            i = self.pos
            while i > 0 and self.text[i - 1] in " \t\n":
                i -= 1
            while i > 0 and self.text[i - 1] not in " \t\n":
                i -= 1
            self.pos = i
        elif ctrl and k == pygame.K_RIGHT:
            i = self.pos
            n = len(self.text)
            while i < n and self.text[i] in " \t\n":
                i += 1
            while i < n and self.text[i] not in " \t\n":
                i += 1
            self.pos = i
        elif ctrl and k == pygame.K_u:
            self.text = ""
            self.pos = 0
        elif k == pygame.K_BACKSPACE and self.pos:
            self.text = self.text[: self.pos - 1] + self.text[self.pos:]
            self.pos -= 1
        elif k == pygame.K_DELETE:
            self.text = self.text[: self.pos] + self.text[self.pos + 1:]
        elif k == pygame.K_LEFT:
            self.pos = max(0, self.pos - 1)
        elif k == pygame.K_RIGHT:
            self.pos = min(len(self.text), self.pos + 1)
        elif k == pygame.K_HOME:
            self.pos = 0
        elif k == pygame.K_END:
            self.pos = len(self.text)
        else:
            return False
        return True


class App:
    def __init__(self, size=None, surface=None):
        # surface: draw into it (a window of the SnakeyOS desktop) instead of opening the screen
        self.embedded = surface is not None
        if self.embedded:
            self.screen = surface
        else:
            pygame.init()
            flags = 0 if net.PYKERNEL else pygame.RESIZABLE
            self.screen = pygame.display.set_mode(size or ((800, 600) if net.PYKERNEL else (1000, 680)), flags)
            pygame.display.set_caption("JeanCode " + VERSION)
            if net.PYKERNEL and _HAS_DESKTOP:
                try:
                    from pyos import settings as _pyos_settings
                    T.apply(_pyos_settings.get("tema"), _pyos_settings.get("acento"))
                except Exception:
                    pass
        try:
            pygame.key.set_repeat(380, 35)
        except Exception:          # noqa: BLE001
            pass

        # CPython fallback caches (unused when desktop.ui is available)
        self.cache = {}
        self._fb_wcache = {}
        self._fb_bcache = {}
        self._fb_pcache = {}

        self._scale_tag = None
        self._use_ui = _HAS_DESKTOP
        self.rows_cache = {}
        self._msg_cache = {}
        self._block_cache = {}
        self.font = None
        self.font_bold = None
        self.font_sm = None
        self.font_sm_bold = None
        self.font_mono = None
        self.big = None
        self.cw = 8
        self.lh = 18
        self.lh_sm = 15
        self.mono_lh = 17
        self.mono_cw = 8
        self._refresh_fonts()

        self.store = Store()
        self.settings = self.store.settings()
        self.ep = self.settings["endpoint"]
        self.view = "chat"
        self.chat = self._new_chat()
        self.input = Field()

        self.scroll = 0
        self.scroll_px = 0.0
        self.scroll_target = 0.0
        self.max_scroll = 0

        self.rows_cache = {}
        self._msg_cache = {}
        self._block_cache = {}
        self._chat_surf = None

        self.streaming = False
        self.stop = False
        self.need_save = False
        self.dirty = True
        self.notice = ""
        self.notice_t0 = 0
        self.notice_dur = 4000
        self.notice_kind = "info"
        self.eat_text = False
        self.wheel = False
        self.form = None
        self.models = None
        self.history = None

        self._rects = []
        self._hover = None
        self._last_chat_w = 0

    # ------------------------------------------------------------ fuentes / tema / helpers

    def _sfx(self, name):
        if not self.embedded:
            return
        try:
            from desktop import sounds
            sounds.play(name)
        except Exception:
            pass

    def _font_fb(self, size, bold=False, mono=False):
        if net.PYKERNEL:
            return pygame.font.SysFont("mono" if mono else "sans", size, bold)
        names = (
            ("dejavusansmono", "consolas", "menlo", "liberationmono", "couriernew")
            if mono
            else ("inter", "dejavusans", "segoeui", "liberationsans", "arial")
        )
        for name in names:
            try:
                path = pygame.font.match_font(name, bold=bold)
            except Exception:      # noqa: BLE001
                path = None
            if path:
                return pygame.font.Font(path, size)
        return pygame.font.Font(None, size + 4)

    def _refresh_fonts(self):
        cur_scale = ui.SCALE if _HAS_DESKTOP else 1.0
        if cur_scale == self._scale_tag and self.font is not None:
            return
        self._scale_tag = cur_scale
        if _HAS_DESKTOP:
            try:
                self.font = ui.font(14)
                self.font_bold = ui.font(14, bold=True)
                self.font_sm = ui.font(12)
                self.font_sm_bold = ui.font(12, bold=True)
                self.font_mono = ui.font(13, mono=True)
                self.big = ui.font(26, bold=True)
                self._use_ui = True
            except AttributeError:
                self._use_ui = False
        if not self._use_ui:
            self.font = self._font_fb(14, bold=False, mono=False)
            self.font_bold = self._font_fb(14, bold=True, mono=False)
            self.font_sm = self._font_fb(12, bold=False, mono=False)
            self.font_sm_bold = self._font_fb(12, bold=True, mono=False)
            self.font_mono = self._font_fb(13, bold=False, mono=True)
            self.big = self._font_fb(26, bold=True, mono=False)
        self.cw = max(1, self._tw("M", self.font_mono))
        self.lh = max(14, self.font.get_linesize() + 1)
        self.lh_sm = max(12, self.font_sm.get_linesize())
        self.mono_lh = max(14, self.font_mono.get_linesize() + 1)
        self.mono_cw = max(1, self._tw("M", self.font_mono))
        self._msg_cache.clear()
        self._block_cache.clear()

    def _tw(self, s, font=None):
        if not s:
            return 0
        font = font or self.font
        if self._use_ui:
            return ui.width(s, font)
        key = (s, id(font))
        w = self._fb_wcache.get(key)
        if w is None:
            if len(self._fb_wcache) > 800:
                self._fb_wcache.clear()
            w = font.size(s)[0]
            self._fb_wcache[key] = w
        return w

    def _fit(self, s, max_w, font=None):
        if not s or max_w <= 0:
            return ""
        font = font or self.font
        if self._use_ui:
            return ui.fit(s, max_w, font)
        if self._tw(s, font) <= max_w:
            return s
        lo, hi = 0, len(s)
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = s[:mid] + "..." if mid > 0 else ""
            if cand and self._tw(cand, font) <= max_w:
                best = cand
                lo = mid + 1
            elif mid == 0:
                lo = 1
            else:
                hi = mid - 1
        return best

    def _draw_text(self, surf, s, x, y, color, font=None, max_w=None, center=False):
        if not s:
            return 0
        font = font or self.font
        if self._use_ui:
            return ui.text(surf, s, x, y, color, font, max_w=max_w, center=center)
        if max_w is not None:
            s = self._fit(s, max_w, font)
            if not s:
                return 0
        c_key = tuple(color)
        key = (s, c_key, id(font))
        img = self.cache.get(key)
        if img is None:
            if len(self.cache) > 800:
                self.cache.clear()
            img = font.render(s, True, color)
            self.cache[key] = img
        if center:
            x -= img.get_width() // 2
        surf.blit(img, (x, y))
        return img.get_width()

    def text(self, s, x, y, color=INK, font=None, bg=None):
        """Legacy helper preserved for compatibility."""
        if not s:
            return 0
        font = font or self.font
        if bg is not None:
            tw = self._tw(s, font)
            self._box(self.screen, (x, y, tw, font.get_height()), bg, None, 4)
        return self._draw_text(self.screen, s, x, y, color, font)

    def _box(self, surf, rect, fill, border=None, radius=10):
        r = pygame.Rect(rect)
        if r.w <= 0 or r.h <= 0:
            return
        if self._use_ui:
            ui.box(surf, r, fill, border, radius)
            return
        rad = min(max(0, int(radius)), r.w // 2, r.h // 2)
        if border and rad > 0:
            fc = tuple(fill) if fill is not None else None
            bc = tuple(border)
            key = (r.w, r.h, fc, bc, rad)
            cached = self._fb_bcache.get(key)
            if cached is None:
                if len(self._fb_bcache) > 120:
                    self._fb_bcache.clear()
                cached = pygame.Surface((r.w, r.h), _SRCALPHA)
                cached.fill((0, 0, 0, 0))
                if fc is not None:
                    pygame.draw.rect(cached, fc, (0, 0, r.w, r.h), 0, rad)
                pygame.draw.rect(cached, bc, (0, 0, r.w, r.h), 1, rad)
                self._fb_bcache[key] = cached
            surf.blit(cached, r.topleft)
            return
        if fill is not None:
            pygame.draw.rect(surf, fill, r, 0, rad)
        if border:
            pygame.draw.rect(surf, border, r, 1, rad)

    def _panel(self, surf, rect, radius=14, alpha=190, tint=None, border=True):
        r = pygame.Rect(rect)
        if r.w <= 0 or r.h <= 0:
            return
        if _HAS_DESKTOP:
            surf.blit(glass.panel(r.w, r.h, radius=radius, alpha=alpha, tint=tint, border=border), r.topleft)
            return
        rad = min(max(0, int(radius)), r.w // 2, r.h // 2)
        key = (r.w, r.h, rad, int(alpha), tint, bool(border))
        p = self._fb_pcache.get(key)
        if p is None:
            if len(self._fb_pcache) > 32:
                self._fb_pcache.clear()
            p = pygame.Surface((r.w, r.h), _SRCALPHA)
            p.fill((0, 0, 0, 0))
            base = tint if tint is not None else (32, 36, 48, alpha)
            pygame.draw.rect(p, base, (0, 0, r.w, r.h), 0, rad)
            if border:
                pygame.draw.rect(p, (255, 255, 255, 42), (0, 0, r.w, r.h), 1, rad)
            self._fb_pcache[key] = p
        surf.blit(p, r.topleft)

    def _pal(self):
        if _HAS_DESKTOP:
            mode = getattr(T, "mode", "claro")
            acc = T.ACCENT
            if mode == "contraste":
                return {
                    "mode": mode,
                    "win_bg": T.WIN_BG,
                    "text": T.TEXT,
                    "muted": T.MUTED,
                    "accent": (0, 70, 160),
                    "accent_text": (255, 255, 255),
                    "field": T.FIELD,
                    "field_border": T.FIELD_BORDER,
                    "button": T.BUTTON,
                    "button_hi": T.BUTTON_HI,
                    "divider": T.DIVIDER,
                    "select": T.SELECT,
                    "red": T.RED,
                    "yellow": T.YELLOW,
                    "green": T.GREEN,
                    "asst_bg": (0, 0, 0, 250),
                    "asst_border": (255, 255, 255, 255),
                    "user_bg": (0, 70, 160, 255),
                    "user_border": (255, 255, 255, 255),
                    "user_fg": (255, 255, 255),
                    "code_bg": (0, 0, 0, 255),
                    "code_border": (255, 255, 0, 255),
                    "code_fg": (255, 255, 120),
                    "code_hdr": (230, 230, 120),
                    "user_code_bg": (0, 0, 0, 255),
                    "user_code_border": (255, 255, 255, 255),
                    "user_code_fg": (255, 255, 120),
                    "inline_bg": (40, 40, 40, 255),
                    "inline_fg": (255, 255, 120),
                    "err_bg": (40, 0, 0, 255),
                    "err_border": (255, 110, 110, 255),
                    "err_fg": (255, 170, 170),
                    "pill_bg": (0, 0, 0, 250),
                    "pill_border": (255, 255, 255, 255),
                    "bar_tint": (0, 0, 0, 250),
                }
            if mode == "oscuro":
                return {
                    "mode": mode,
                    "win_bg": T.WIN_BG,
                    "text": T.TEXT,
                    "muted": T.MUTED,
                    "accent": acc,
                    "accent_text": T.ACCENT_TEXT,
                    "field": T.FIELD,
                    "field_border": T.FIELD_BORDER,
                    "button": T.BUTTON,
                    "button_hi": T.BUTTON_HI,
                    "divider": T.DIVIDER,
                    "select": T.SELECT,
                    "red": T.RED,
                    "yellow": T.YELLOW,
                    "green": T.GREEN,
                    "asst_bg": (40, 44, 56, 232),
                    "asst_border": (78, 86, 108, 210),
                    "user_bg": acc + (236,),
                    "user_border": _tint(acc, 38) + (210,),
                    "user_fg": T.ACCENT_TEXT,
                    "code_bg": (20, 23, 32, 246),
                    "code_border": (64, 70, 88, 225),
                    "code_fg": (196, 230, 184),
                    "code_hdr": (148, 156, 176),
                    "user_code_bg": (18, 22, 32, 225),
                    "user_code_border": (255, 255, 255, 75),
                    "user_code_fg": (236, 242, 252),
                    "inline_bg": (54, 60, 76, 240),
                    "inline_fg": (192, 224, 255),
                    "err_bg": (74, 26, 28, 238),
                    "err_border": (222, 92, 86, 220),
                    "err_fg": (255, 172, 164),
                    "pill_bg": (44, 49, 62, 225),
                    "pill_border": (86, 94, 114, 200),
                    "bar_tint": (32, 36, 48, 220),
                }
            # claro
            return {
                "mode": mode,
                "win_bg": T.WIN_BG,
                "text": T.TEXT,
                "muted": T.MUTED,
                "accent": acc,
                "accent_text": T.ACCENT_TEXT,
                "field": T.FIELD,
                "field_border": T.FIELD_BORDER,
                "button": T.BUTTON,
                "button_hi": T.BUTTON_HI,
                "divider": T.DIVIDER,
                "select": T.SELECT,
                "red": T.RED,
                "yellow": T.YELLOW,
                "green": T.GREEN,
                "asst_bg": (255, 255, 255, 238),
                "asst_border": (210, 218, 232, 225),
                "user_bg": acc + (242,),
                "user_border": _tint(acc, -22) + (220,),
                "user_fg": T.ACCENT_TEXT,
                "code_bg": (238, 242, 248, 248),
                "code_border": (204, 212, 226, 235),
                "code_fg": (26, 40, 70),
                "code_hdr": (96, 106, 126),
                "user_code_bg": (max(0, acc[0] - 32), max(0, acc[1] - 32), max(0, acc[2] - 32), 235),
                "user_code_border": (255, 255, 255, 95),
                "user_code_fg": (246, 250, 255),
                "inline_bg": (228, 235, 246, 240),
                "inline_fg": (24, 56, 116),
                "err_bg": (254, 232, 232, 245),
                "err_border": (232, 108, 102, 225),
                "err_fg": (176, 36, 32),
                "pill_bg": (242, 246, 252, 235),
                "pill_border": (206, 214, 228, 225),
                "bar_tint": (244, 247, 252, 215),
            }
        # CPython fallback dark Liquid Glass
        acc = (52, 120, 246)
        return {
            "mode": "oscuro",
            "win_bg": NIGHT,
            "text": INK,
            "muted": SMOKE,
            "accent": acc,
            "accent_text": (255, 255, 255),
            "field": RAISE,
            "field_border": LINE2,
            "button": RAISE2,
            "button_hi": LINE2,
            "divider": LINE,
            "select": (48, 72, 116),
            "red": BAD,
            "yellow": (254, 188, 46),
            "green": (40, 200, 64),
            "asst_bg": (34, 38, 48, 235),
            "asst_border": (72, 78, 96, 210),
            "user_bg": acc + (236,),
            "user_border": (84, 142, 252, 210),
            "user_fg": (255, 255, 255),
            "code_bg": (20, 23, 30, 246),
            "code_border": (60, 66, 82, 220),
            "code_fg": OK,
            "code_hdr": SMOKE,
            "user_code_bg": (18, 22, 32, 220),
            "user_code_border": (255, 255, 255, 80),
            "user_code_fg": INK,
            "inline_bg": (52, 58, 74, 240),
            "inline_fg": (190, 224, 255),
            "err_bg": (74, 26, 28, 238),
            "err_border": (222, 92, 86, 220),
            "err_fg": (255, 172, 164),
            "pill_bg": (40, 45, 58, 225),
            "pill_border": (78, 86, 104, 200),
            "bar_tint": (28, 32, 42, 220),
        }

    def cols(self, width):
        return max(10, width // max(1, self.cw))

    def _add_rect(self, rect, action, arg=None):
        self._rects.append((pygame.Rect(rect), action, arg))

    def _is_hovered(self, action, arg=None):
        return self._hover == (action, arg)

    def _draw_pill(self, surf, rect, label, pal, action=None, arg=None, active=False, primary=False, danger=False, dot=None):
        r = pygame.Rect(rect)
        if r.w <= 0 or r.h <= 0:
            return
        hov = action is not None and self._is_hovered(action, arg)
        contrast = pal["mode"] == "contraste"
        if primary:
            fill = _tint(pal["accent"], 18) if hov else pal["accent"]
            border = pal["field_border"] if contrast else _tint(pal["accent"], -18)
            fg = pal["accent_text"]
        elif danger:
            fill = pal["red"] if hov else pal["err_bg"]
            border = pal["err_border"]
            fg = (255, 255, 255) if hov else pal["err_fg"]
        elif active:
            fill = pal["select"]
            border = pal["accent"]
            fg = pal["text"]
        elif hov:
            fill = pal["button_hi"]
            border = pal["field_border"]
            fg = pal["text"]
        else:
            fill = pal["pill_bg"]
            border = pal["pill_border"]
            fg = pal["text"]
        self._box(surf, r, fill, border, max(6, r.h // 2))
        tx = r.x + 10
        avail = r.w - 20
        if dot is not None:
            pygame.draw.circle(surf, dot, (r.x + 11, r.centery), 4)
            tx = r.x + 20
            avail = max(8, r.w - 28)
            self._draw_text(surf, label, tx, r.y + (r.h - self.font_sm.get_height()) // 2, fg, self.font_sm, max_w=avail)
        else:
            self._draw_text(surf, label, r.centerx, r.y + (r.h - self.font_sm.get_height()) // 2, fg,
                            self.font_sm_bold if primary else self.font_sm, max_w=avail, center=True)
        if action is not None:
            self._add_rect(r, action, arg)

    # ------------------------------------------------------------ dibujo principal

    def draw(self):
        self._refresh_fonts()
        W, H = self.screen.get_size()
        pal = self._pal()
        self._rects = []
        self.screen.fill(pal["win_bg"])

        header_h = max(42, self.lh_sm + 24)
        foot_h = max(22, self.lh_sm + 10)

        # Liquid Glass Header
        self._panel(self.screen, (0, 0, W, header_h), radius=0, alpha=205, tint=pal["bar_tint"], border=False)
        pygame.draw.line(self.screen, pal["divider"], (0, header_h - 1), (W, header_h - 1))

        # Left header: brand + navigation pills
        lx = PAD
        cy = (header_h - 26) // 2
        dot_col = pal["yellow"] if self.streaming else (pal["green"] if (self.ep.get("url") and self.ep.get("model")) else pal["red"])
        pygame.draw.circle(self.screen, pal["accent"], (lx + 6, header_h // 2), 6)
        lx += 16
        lx += self._draw_text(self.screen, "JeanCode", lx, (header_h - self.font_bold.get_height()) // 2,
                              pal["text"], self.font_bold) + 10

        compact = W < 580
        nav_btns = [
            ("new_chat", "+ Nueva" if not compact else "+", False),
            ("open_history", "Historial" if not compact else "Hist", self.view == "history"),
            ("open_settings", "Ajustes" if not compact else "API", self.view == "settings"),
        ]
        # Reserve space for right status pill
        prov = providers.by_id(self.ep.get("provider"))[1]
        model_name = self.ep.get("model") or "sin modelo"
        status_label = prov + " · " + model_name
        status_max_w = max(110, min(320, W // 2 - 20))
        status_w = min(status_max_w, self._tw(status_label, self.font_sm) + 32)
        status_x = W - PAD - status_w

        for act, lbl, is_on in nav_btns:
            bw = self._tw(lbl, self.font_sm) + 20
            if lx + bw + 8 > status_x:
                break
            self._draw_pill(self.screen, (lx, cy, bw, 26), lbl, pal, action=act, active=is_on)
            lx += bw + 6

        # Right header: Provider + Model status pill (click opens Models or Settings)
        status_act = "open_models" if self.ep.get("url") else "open_settings"
        self._draw_pill(self.screen, (status_x, cy, status_w, 26), status_label, pal,
                        action=status_act, dot=dot_col)

        # Footer shortcut bar
        fy = H - foot_h
        pygame.draw.line(self.screen, pal["divider"], (0, fy), (W, fy))
        foot = {
            "chat": "Enter enviar · Shift+Enter línea · Esc parar · F2 API · F3 modelo · F4 historial · ^N nueva · ^Q salir",
            "settings": "Tab/Flechas campo · Izq/Der proveedor · F3 modelos · F5 ver clave · Enter guardar · Esc volver",
            "models": "Escribe para filtrar · Flechas elegir · Enter usar · Esc volver",
            "history": "Flechas elegir · Enter abrir · Supr borrar · Esc volver",
        }[self.view]
        self._draw_text(self.screen, foot, PAD, fy + (foot_h - self.font_sm.get_height()) // 2,
                        pal["muted"], self.font_sm, max_w=max(20, W - 2 * PAD))

        area = (0, header_h, W, max(40, fy - header_h))
        getattr(self, "draw_" + self.view)(area, pal)

        if not self.embedded:
            pygame.display.flip()

    # ------------------------------------------------------------ chat & wrapping cache

    def _new_chat(self):
        return {"id": "c%d%d" % (_now(), net.ticks_ms() % 1000), "title": "", "ts": _now(), "messages": []}

    def _clear_chat_cache(self):
        self._msg_cache.clear()
        self._block_cache.clear()
        self.rows_cache = {}

    def _wrap_spans(self, spans, max_w):
        """Wrap [(style, text), ...] into visual lines fitting within max_w pixels."""
        max_w = max(40, int(max_w))
        lines = []
        cur = []
        cur_w = 0
        f_norm = self.font
        f_bold = self.font_bold
        f_code = self.font_mono

        def font_for(st):
            if st == "bold":
                return f_bold
            if st == "code":
                return f_code
            return f_norm

        def push_seg(st, txt):
            nonlocal cur, cur_w
            if not txt:
                return
            f = font_for(st)
            sw = self._tw(txt, f)
            if cur and cur[-1][0] == st:
                cur[-1] = (st, cur[-1][1] + txt)
            else:
                cur.append((st, txt))
            cur_w += sw

        def flush_line():
            nonlocal cur, cur_w
            # Strip trailing spaces on line end visually
            if cur:
                st, txt = cur[-1]
                stripped = txt.rstrip(" ")
                if stripped != txt:
                    cur_w -= self._tw(txt, font_for(st)) - self._tw(stripped, font_for(st))
                    if stripped:
                        cur[-1] = (st, stripped)
                    else:
                        cur.pop()
            lines.append((cur, max(0, cur_w)))
            cur = []
            cur_w = 0

        for st, txt in spans:
            f = font_for(st)
            parts = txt.split(" ")
            for pi, word in enumerate(parts):
                sep = " " if pi > 0 else ""
                tok = sep + word
                tok_w = self._tw(tok, f)
                if cur_w == 0:
                    # Skip leading space at start of wrapped line
                    tok = word
                    tok_w = self._tw(tok, f)
                    if not tok:
                        continue
                if cur_w + tok_w <= max_w:
                    push_seg(st, tok)
                else:
                    if cur_w > 0:
                        flush_line()
                        tok = word
                        tok_w = self._tw(tok, f)
                    # Break extra-long word that exceeds max_w by itself
                    while tok and self._tw(tok, f) > max_w:
                        lo, hi = 1, len(tok)
                        fit_i = 1
                        while lo <= hi:
                            mid = (lo + hi) // 2
                            if self._tw(tok[:mid], f) <= max_w:
                                fit_i = mid
                                lo = mid + 1
                            else:
                                hi = mid - 1
                        push_seg(st, tok[:fit_i])
                        flush_line()
                        tok = tok[fit_i:]
                    if tok:
                        push_seg(st, tok)
        if cur or not lines:
            flush_line()
        return lines

    def _wrap_plain(self, text, max_w, font):
        """Wrap plain text by pixel width into a list of strings."""
        max_w = max(40, int(max_w))
        out = []
        for para in text.replace("\t", "    ").replace("\r", "").split("\n"):
            if not para:
                out.append("")
                continue
            line = ""
            for word in para.split(" "):
                cand = word if not line else line + " " + word
                if self._tw(cand, font) <= max_w:
                    line = cand
                else:
                    if line:
                        out.append(line)
                        line = ""
                    while word and self._tw(word, font) > max_w:
                        lo, hi = 1, len(word)
                        fit_i = 1
                        while lo <= hi:
                            mid = (lo + hi) // 2
                            if self._tw(word[:mid], font) <= max_w:
                                fit_i = mid
                                lo = mid + 1
                            else:
                                hi = mid - 1
                        out.append(word[:fit_i])
                        word = word[fit_i:]
                    line = word
            out.append(line)
        return out

    def _wrap_code_block(self, text, max_w):
        """Wrap code lines preserving indentation."""
        max_chars = max(8, (max_w - 4) // max(1, self.mono_cw))
        out = []
        max_px = 0
        for raw in text.replace("\t", "    ").replace("\r", "").split("\n"):
            if not raw:
                out.append("")
                continue
            for j in range(0, len(raw), max_chars):
                seg = raw[j:j + max_chars]
                # Trim 1 char if variable-width fallback slightly overflows
                while len(seg) > 4 and self._tw(seg, self.font_mono) > max_w:
                    seg = seg[:-1]
                out.append(seg)
                w = self._tw(seg, self.font_mono)
                if w > max_px:
                    max_px = w
        return out, max_px

    def _cached_para_layout(self, kind_tag, raw_line, inner_w):
        """Per-line/block wrap cache so streaming only re-wraps the tail line being typed."""
        key = (kind_tag, raw_line, inner_w, self._scale_tag)
        hit = self._block_cache.get(key)
        if hit is not None:
            return hit
        if kind_tag == "code":
            res = self._wrap_code_block(raw_line, inner_w)
        elif kind_tag == "plain_sm":
            lines = self._wrap_plain(raw_line, inner_w, self.font_sm)
            mw = 0
            for ln in lines:
                w = self._tw(ln, self.font_sm)
                if w > mw:
                    mw = w
            res = (lines, mw)
        elif kind_tag == "heading":
            lines = self._wrap_plain(raw_line, inner_w, self.font_bold)
            mw = 0
            for ln in lines:
                w = self._tw(ln, self.font_bold)
                if w > mw:
                    mw = w
            res = (lines, mw)
        else:
            spans = _parse_inline(raw_line)
            wlines = self._wrap_spans(spans, inner_w)
            mw = 0
            for _, lw in wlines:
                if lw > mw:
                    mw = lw
            res = (wlines, mw)
        if len(self._block_cache) >= 260:
            self._block_cache.clear()
        self._block_cache[key] = res
        return res

    def _layout_message(self, idx, msg, bubble_max_w):
        """Cache wrapped layout per message keyed by (msg_index, len_text, ..., width)."""
        role = msg.get("role", "user")
        content = msg.get("content") or ""
        think = msg.get("think") or ""
        err = msg.get("error") or ""
        live = bool(msg.get("live"))
        model = msg.get("model") or ""

        sig = (idx, len(content), len(think), err, live, bubble_max_w, self._scale_tag)
        hit = self._msg_cache.get(idx)
        if hit is not None and hit[0] == sig:
            return hit[1]

        pad_x = 14
        pad_y = 10
        inner_max_w = max(60, bubble_max_w - 2 * pad_x)
        rows = []
        y = pad_y
        max_line_w = 0

        # Bubble header
        hdr = "Tú" if role == "user" else ("Jean" + (" · " + model if model else ""))
        hdr_w = self._tw(hdr, self.font_sm_bold) + (18 if live else 0)
        if hdr_w > max_line_w:
            max_line_w = hdr_w
        y += self.lh_sm + 5

        # Thinking snippet (when waiting for final content)
        if think and not content:
            t_lines, t_mw = self._cached_para_layout("plain_sm", think, inner_max_w - 10)
            t_lines = t_lines[-4:]
            th = len(t_lines) * self.lh_sm + 6
            rows.append(("think", y, th, t_lines))
            if t_mw + 10 > max_line_w:
                max_line_w = t_mw + 10
            y += th + 4

        # Markdown content blocks
        if content:
            blocks = _split_blocks(content)
            for bi, (is_code, lang, part) in enumerate(blocks):
                if is_code:
                    code_pad = 10
                    clines, cmw = self._cached_para_layout("code", part, max(40, inner_max_w - 2 * code_pad))
                    hdr_h = (self.lh_sm + 4) if lang else 0
                    box_h = code_pad + hdr_h + max(1, len(clines)) * self.mono_lh + code_pad - 4
                    rows.append(("code_box", y, box_h, (lang, clines)))
                    bw_need = min(inner_max_w, max(120, cmw + 2 * code_pad))
                    if bw_need > max_line_w:
                        max_line_w = bw_need
                    y += box_h + 6
                else:
                    raw_lines = part.split("\n")
                    for li, raw_line in enumerate(raw_lines):
                        s = raw_line.strip()
                        if not s:
                            y += max(4, self.lh // 3)
                            continue
                        if s in ("---", "***", "___") and len(s) >= 3:
                            rows.append(("rule", y, 8, None))
                            y += 8
                            continue
                        if s.startswith("### ") or s.startswith("## ") or s.startswith("# "):
                            htext = s.lstrip("#").strip()
                            hlines, hmw = self._cached_para_layout("heading", htext, inner_max_w)
                            hh = len(hlines) * self.lh
                            if li > 0:
                                y += 3
                            rows.append(("heading", y, hh, hlines))
                            if hmw > max_line_w:
                                max_line_w = hmw
                            y += hh + 2
                            continue
                        bullet_prefix = None
                        body_txt = raw_line
                        if s.startswith("- ") or s.startswith("* "):
                            bullet_prefix = "•"
                            body_txt = s[2:]
                        else:
                            # Simple numbered list detection: "1. item"
                            dot = s.find(". ")
                            if 1 <= dot <= 3 and s[:dot].isdigit():
                                bullet_prefix = s[:dot + 1]
                                body_txt = s[dot + 2:]
                        if bullet_prefix is not None:
                            ind = self._tw(bullet_prefix + " ", self.font_bold) + 4
                            wlines, pmw = self._cached_para_layout("text", body_txt, max(40, inner_max_w - ind))
                            bh = len(wlines) * self.lh
                            rows.append(("bullet", y, bh, (bullet_prefix, ind, wlines)))
                            if pmw + ind > max_line_w:
                                max_line_w = pmw + ind
                            y += bh
                        else:
                            wlines, pmw = self._cached_para_layout("text", raw_line, inner_max_w)
                            bh = len(wlines) * self.lh
                            rows.append(("text", y, bh, wlines))
                            if pmw > max_line_w:
                                max_line_w = pmw
                            y += bh
                    if bi < len(blocks) - 1:
                        y += 4

        if live and not content and not think:
            wait_s = "Esperando respuesta..."
            ww = self._tw(wait_s, self.font_sm)
            if ww > max_line_w:
                max_line_w = ww
            rows.append(("wait", y, self.lh_sm + 2, wait_s))
            y += self.lh_sm + 2

        if err:
            elines, emw = self._cached_para_layout("plain_sm", err, inner_max_w - 16)
            eh = len(elines) * self.lh_sm + 12
            rows.append(("error", y + 2, eh, elines))
            if emw + 16 > max_line_w:
                max_line_w = emw + 16
            y += eh + 4

        bubble_h = y + pad_y
        if role == "user":
            bubble_w = min(bubble_max_w, max(min(130, bubble_max_w), max_line_w + 2 * pad_x))
        else:
            bubble_w = min(bubble_max_w, max(min(200, bubble_max_w), max_line_w + 2 * pad_x))

        layout = {
            "role": role,
            "hdr": hdr,
            "live": live,
            "bubble_w": bubble_w,
            "bubble_h": bubble_h,
            "pad_x": pad_x,
            "pad_y": pad_y,
            "rows": rows,
        }
        self._msg_cache[idx] = (sig, layout)
        return layout

    def _draw_span_line(self, surf, rx, cy, spans, fg, pal, is_user):
        cx = rx
        for st, txt in spans:
            if not txt:
                continue
            if st == "bold":
                cx += self._draw_text(surf, txt, cx, cy, fg, self.font_bold)
            elif st == "code":
                tw = self._tw(txt, self.font_mono)
                ibg, ifg = (pal["user_code_bg"], pal["user_code_fg"]) if is_user else (pal["inline_bg"], pal["inline_fg"])
                self._box(surf, (cx - 2, cy + 1, tw + 4, self.lh - 2), ibg, None, 4)
                self._draw_text(surf, txt, cx, cy + 1, ifg, self.font_mono)
                cx += tw
            else:
                cx += self._draw_text(surf, txt, cx, cy, fg, self.font)

    def _draw_message(self, surf, bx, by, layout, pal, view_h):
        bw = layout["bubble_w"]
        bh = layout["bubble_h"]
        is_user = layout["role"] == "user"
        pad_x = layout["pad_x"]
        pad_y = layout["pad_y"]

        if is_user:
            bg, border, fg = pal["user_bg"], pal["user_border"], pal["user_fg"]
            hdr_fg = (235, 242, 255) if pal["mode"] != "contraste" else (255, 255, 160)
        else:
            bg, border, fg = pal["asst_bg"], pal["asst_border"], pal["text"]
            hdr_fg = pal["muted"]

        if not layout["live"] and bh <= view_h + 40:
            self._box(surf, (bx, by, bw, bh), bg, border, 14)
        else:
            # Streaming or tall bubble: draw clamped opaque blend without allocating huge SRCALPHA buffers
            fill_rgb = _blend_over(bg, pal["win_bg"])
            edge_rgb = _blend_over(border, pal["win_bg"])
            vis_y0 = max(-16, by)
            vis_y1 = min(view_h + 16, by + bh)
            vis_h = vis_y1 - vis_y0
            if vis_h > 0:
                if bh <= view_h + 40:
                    pygame.draw.rect(surf, fill_rgb, (bx, by, bw, bh), 0, min(14, bw // 2, bh // 2))
                else:
                    surf.fill(fill_rgb, (bx, vis_y0, bw, vis_h))
                # Straight crisp side/top/bottom rim lines (no temp surface allocation)
                sy0 = max(0, by + 10)
                sy1 = min(view_h, by + bh - 10)
                if sy1 > sy0:
                    pygame.draw.line(surf, edge_rgb, (bx, sy0), (bx, sy1))
                    pygame.draw.line(surf, edge_rgb, (bx + bw - 1, sy0), (bx + bw - 1, sy1))
                if 0 <= by < view_h:
                    pygame.draw.line(surf, edge_rgb, (bx + 10, by), (bx + bw - 11, by))
                bot_y = by + bh - 1
                if 0 <= bot_y < view_h:
                    pygame.draw.line(surf, edge_rgb, (bx + 10, bot_y), (bx + bw - 11, bot_y))

        # Subtle top specular sheen on bubbles (not in contrast mode)
        if pal["mode"] != "contraste" and bw > 28 and bh > 20:
            sheen = (255, 255, 255) if pal["mode"] == "claro" else (110, 120, 142)
            if is_user:
                sheen = _tint(pal["accent"], 46)
            hy = by + 1
            if 0 <= hy < view_h:
                pygame.draw.line(surf, sheen, (bx + 12, hy), (bx + bw - 13, hy))

        # Header inside bubble
        hy = by + pad_y
        if -self.lh_sm <= hy < view_h:
            self._draw_text(surf, layout["hdr"], bx + pad_x, hy, hdr_fg, self.font_sm_bold, max_w=bw - 2 * pad_x)
            if layout["live"]:
                pygame.draw.circle(surf, pal["yellow"], (bx + bw - pad_x - 4, hy + self.lh_sm // 2), 4)

        # Rows inside bubble (clip line-by-line to viewport for speed)
        inner_w = bw - 2 * pad_x
        for kind, y_rel, rh, data in layout["rows"]:
            ry = by + y_rel
            if ry + rh < 0 or ry >= view_h:
                continue
            rx = bx + pad_x
            if kind == "text":
                cy = ry
                for spans, _ in data:
                    if -self.lh <= cy < view_h:
                        self._draw_span_line(surf, rx, cy, spans, fg, pal, is_user)
                    cy += self.lh
            elif kind == "bullet":
                prefix, ind, wlines = data
                if -self.lh <= ry < view_h:
                    self._draw_text(surf, prefix, rx + 2, ry, pal["accent"] if not is_user else fg, self.font_bold)
                cy = ry
                for spans, _ in wlines:
                    if -self.lh <= cy < view_h:
                        self._draw_span_line(surf, rx + ind, cy, spans, fg, pal, is_user)
                    cy += self.lh
            elif kind == "heading":
                cy = ry
                for hline in data:
                    if -self.lh <= cy < view_h:
                        self._draw_text(surf, hline, rx, cy, fg, self.font_bold)
                    cy += self.lh
            elif kind == "rule":
                ly = ry + 4
                if 0 <= ly < view_h:
                    pygame.draw.line(surf, pal["divider"], (rx, ly), (rx + inner_w, ly))
            elif kind == "code_box":
                lang, clines = data
                cbg, cbd, cfg = (
                    (pal["user_code_bg"], pal["user_code_border"], pal["user_code_fg"])
                    if is_user
                    else (pal["code_bg"], pal["code_border"], pal["code_fg"])
                )
                self._box(surf, (rx, ry, inner_w, rh), cbg, cbd, 8)
                # Left accent bar inside code block
                stripe_y0 = max(0, ry + 5)
                stripe_y1 = min(view_h, ry + rh - 5)
                if stripe_y1 > stripe_y0:
                    pygame.draw.rect(surf, pal["accent"] if not is_user else cfg,
                                     (rx + 2, stripe_y0, 3, stripe_y1 - stripe_y0))
                cy = ry + 8
                if lang:
                    if -self.lh_sm <= cy < view_h:
                        self._draw_text(surf, lang, rx + 11, cy, pal["code_hdr"] if not is_user else cfg, self.font_sm_bold)
                    cy += self.lh_sm + 4
                for cl in clines:
                    if -self.mono_lh <= cy < view_h and cl:
                        self._draw_text(surf, cl, rx + 11, cy, cfg, self.font_mono)
                    cy += self.mono_lh
            elif kind == "think":
                cy = ry + 2
                for tl in data:
                    if -self.lh_sm <= cy < view_h:
                        self._draw_text(surf, tl, rx + 8, cy, pal["muted"], self.font_sm)
                    cy += self.lh_sm
            elif kind == "wait":
                if -self.lh_sm <= ry < view_h:
                    self._draw_text(surf, data, rx, ry, pal["muted"], self.font_sm)
            elif kind == "error":
                self._box(surf, (rx, ry, inner_w, rh), pal["err_bg"], pal["err_border"], 8)
                cy = ry + 6
                for el in data:
                    if -self.lh_sm <= cy < view_h:
                        self._draw_text(surf, el, rx + 8, cy, pal["err_fg"], self.font_sm)
                    cy += self.lh_sm

    # ------------------------------------------------------------ composer & chat view

    def _wrap_input(self, max_w):
        """Wrap input text by pixel width -> [(start_idx, substr), ...]."""
        max_w = max(60, int(max_w))
        lines = []
        pos = 0
        for para in self.input.text.split("\n"):
            if not para:
                lines.append((pos, ""))
                pos += 1
                continue
            i = 0
            n = len(para)
            while i < n:
                # Find longest slice fitting max_w
                if self._tw(para[i:], self.font) <= max_w:
                    lines.append((pos + i, para[i:]))
                    break
                lo, hi = 1, n - i
                fit_len = 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if self._tw(para[i:i + mid], self.font) <= max_w:
                        fit_len = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                # Prefer breaking at a space if not too far back
                slice_txt = para[i:i + fit_len]
                sp = slice_txt.rfind(" ")
                if sp > 0:
                    fit_len = sp + 1
                lines.append((pos + i, para[i:i + fit_len]))
                i += fit_len
            pos += n + 1
        return lines or [(0, "")]

    def _composer_max_w(self, W):
        return max(80, W - 2 * PAD - 28 - 96)

    def draw_chat(self, area, pal):
        x, y, w, h = area
        comp_w = max(80, w - 2 * PAD)
        text_max_w = self._composer_max_w(w)
        in_lines = self._wrap_input(text_max_w)
        shown = min(5, len(in_lines))
        comp_pad = 12
        comp_h = max(44, shown * self.lh + 2 * comp_pad)
        comp_y = y + h - comp_h - PAD
        comp_x = x + PAD

        # Chat scroll viewport
        view_x = x
        view_y = y
        view_w = w
        view_h = max(24, comp_y - y - 8)
        if view_w != self._last_chat_w:
            self._last_chat_w = view_w

        if self._chat_surf is None or self._chat_surf.get_size() != (view_w, view_h):
            self._chat_surf = pygame.Surface((view_w, view_h))

        cs = self._chat_surf
        cs.fill(pal["win_bg"])

        msgs = self.chat["messages"]
        if not msgs:
            self.max_scroll = 0
            self.scroll_px = 0.0
            self.scroll_target = 0.0
            self.scroll = 0
            self._welcome(cs, PAD, 12, view_w - 2 * PAD, pal)
        else:
            margin_x = 14
            bubble_max_w = max(120, min(view_w - 2 * margin_x, int(view_w * 0.84)))
            gap_y = 10
            top_pad = 12
            bot_pad = 10
            layouts = []
            total_h = top_pad
            for i, m in enumerate(msgs):
                lay = self._layout_message(i, m, bubble_max_w)
                layouts.append((lay, total_h))
                total_h += lay["bubble_h"] + gap_y
            total_h = max(0, total_h - gap_y + bot_pad)

            self.max_scroll = max(0, total_h - view_h)
            if self.scroll_target > self.max_scroll:
                self.scroll_target = float(self.max_scroll)
            if self.scroll_px > self.max_scroll:
                self.scroll_px = float(self.max_scroll)
            if self.scroll_px < 0.0:
                self.scroll_px = 0.0
            self.scroll = int(round(self.scroll_px / max(1, self.lh)))

            # Offset from bottom when content exceeds viewport
            scroll_top = max(0, total_h - view_h - int(round(self.scroll_px)))
            for lay, msg_y in layouts:
                by = msg_y - scroll_top
                bh = lay["bubble_h"]
                if by + bh < 0:
                    continue
                if by >= view_h:
                    break
                if lay["role"] == "user":
                    bx = view_w - margin_x - lay["bubble_w"]
                else:
                    bx = margin_x
                self._draw_message(cs, bx, by, lay, pal, view_h)

            # Subtle scrollbar thumb when scrollable
            if total_h > view_h and view_h > 30:
                track_h = view_h - 12
                thumb_h = max(24, int(track_h * view_h / total_h))
                ratio = scroll_top / max(1, self.max_scroll)
                thumb_y = 6 + int((track_h - thumb_h) * ratio)
                self._box(cs, (view_w - 6, thumb_y, 4, thumb_h), pal["muted"], None, 2)

        self.screen.blit(cs, (view_x, view_y))

        # Floating scroll-to-bottom pill
        if self.scroll_px > 6:
            tag = "↓ Ir al final"
            tw = self._tw(tag, self.font_sm) + 22
            tx = comp_x + comp_w - tw
            ty = comp_y - 32
            self._draw_pill(self.screen, (tx, ty, tw, 26), tag, pal, action="scroll_bottom")

        # Floating notice toast
        if self.notice:
            max_nw = max(48, comp_w - (130 if self.scroll_px > 6 else 0))
            nw = max(48, min(max_nw, self._tw(self.notice, self.font_sm) + 24))
            nt_bg = pal["err_bg"] if self.notice_kind == "error" else pal["pill_bg"]
            nt_bd = pal["err_border"] if self.notice_kind == "error" else pal["accent"]
            nt_fg = pal["err_fg"] if self.notice_kind == "error" else pal["text"]
            self._box(self.screen, (comp_x, comp_y - 34, nw, 28), nt_bg, nt_bd, 14)
            self._draw_text(self.screen, self.notice, comp_x + 12, comp_y - 34 + (28 - self.font_sm.get_height()) // 2,
                            nt_fg, self.font_sm, max_w=max(20, nw - 24))

        # Liquid Glass Composer Card
        self._box(self.screen, (comp_x, comp_y, comp_w, comp_h), pal["field"], pal["accent"] if self.input.text else pal["field_border"], 14)

        # Action button inside composer (Send / Stop)
        btn_w = 78
        btn_h = 28
        btn_x = comp_x + comp_w - btn_w - 10
        btn_y = comp_y + comp_h - btn_h - 8
        if self.streaming:
            self._draw_pill(self.screen, (btn_x, btn_y, btn_w, btn_h), "Detener", pal, action="stop_stream", danger=True)
        else:
            has_txt = bool(self.input.text.strip())
            self._draw_pill(self.screen, (btn_x, btn_y, btn_w, btn_h), "Enviar", pal, action="send_msg", primary=has_txt)

        # Input text + pixel-accurate cursor
        cur = 0
        for n, (start, s) in enumerate(in_lines):
            if start <= self.input.pos <= start + len(s):
                cur = n
        top_line = max(0, min(cur - shown + 1, len(in_lines) - shown))
        for n in range(top_line, top_line + shown):
            start, s = in_lines[n]
            ly = comp_y + comp_pad + (n - top_line) * self.lh
            if s:
                self._draw_text(self.screen, s, comp_x + 14, ly, pal["text"], self.font)
            if n == cur:
                prefix = s[: max(0, self.input.pos - start)]
                cx = comp_x + 14 + self._tw(prefix, self.font)
                pygame.draw.rect(self.screen, pal["accent"], (cx, ly + 1, 2, self.lh - 3))
        if not self.input.text:
            hint = "Respondiendo... Esc para detener" if self.streaming else "Escribe un mensaje a JeanCode..."
            self._draw_text(self.screen, hint, comp_x + 16, comp_y + comp_pad, pal["muted"], self.font,
                            max_w=max(40, text_max_w))

    def _welcome(self, surf, x, y, w, pal):
        card_w = min(w, 640)
        cx = x + max(0, (w - card_w) // 2)
        cy = y + 18

        lines = ["Asistente de programación en tu equipo, sin navegador."]
        if not self.ep.get("url") or not self.ep.get("model"):
            lines += [
                "",
                "1. Configura tu proveedor y clave en Ajustes (F2).",
                "2. Elige un modelo con F3.",
                "¿Sin API? Jean-API-Generator ofrece una gratis en Kaggle:",
                "github.com/jeancodeeer/Jean-API-Generator",
            ]
        else:
            prov = providers.by_id(self.ep.get("provider"))[1]
            lines += [
                "",
                "Conectado a %s (%s)." % (prov, self.ep.get("model")),
                "Escribe tu consulta abajo y pulsa Enter para empezar.",
            ]
        if net.PYKERNEL:
            lines += ["", "PyKernel: la red sale por tarjeta de red o por el puente COM2."]

        wrapped = []
        for s in lines:
            if not s:
                wrapped.append("")
            else:
                wrapped.extend(self._wrap_plain(s, card_w - 40, self.font))

        card_h = 28 + self.big.get_height() + 14 + len(wrapped) * self.lh + 24
        self._box(surf, (cx, cy, card_w, card_h), pal["asst_bg"], pal["asst_border"], 16)
        self._draw_text(surf, "JeanCode", cx + 22, cy + 20, pal["text"], self.big)
        ly = cy + 20 + self.big.get_height() + 12
        for part in wrapped:
            if part:
                self._draw_text(surf, part, cx + 22, ly, pal["muted"], self.font)
            ly += self.lh

    def send(self):
        text = self.input.text.strip()
        if not text or self.streaming:
            return
        if not self.ep.get("url") or not self.ep.get("model"):
            self.flash("Falta la URL o el modelo: pulsa F2.", kind="error")
            self._sfx("error")
            return
        msgs = self.chat["messages"]
        msgs.append({"role": "user", "content": text})
        reply = {"role": "assistant", "content": "", "model": self.ep.get("model"), "live": True}
        msgs.append(reply)
        if not self.chat["title"]:
            self.chat["title"] = C.title_of(msgs)
        self.chat["model"] = self.ep.get("model")
        self.input = Field()
        self.scroll = 0
        self.scroll_px = 0.0
        self.scroll_target = 0.0
        self.streaming, self.stop = True, False
        self.dirty = True
        self._sfx("click")
        _thread.start_new_thread(self._worker, (msgs[:-1], reply, dict(self.ep)))

    def _worker(self, history, reply, ep):
        gen = None
        try:
            ok, why = net.transport().ready()
            if not ok:
                reply["error"] = why
                return
            method, url, headers, body = C.chat_request(ep, history)
            status, raw, events = 0, [], 0
            gen = net.transport().request(method, url, headers, body, cancelled=lambda: self.stop)
            for kind, value in gen:
                if kind == "status":
                    status = value
                    continue
                ev = C.sse_line(value) if status == 200 else None
                if ev is None:
                    if len(raw) < 400:
                        raw.append(value)
                    continue
                events += 1
                if ev[0] == "text":
                    reply["content"] += ev[1]
                elif ev[0] == "think":
                    reply["think"] = reply.get("think", "") + ev[1]
                elif ev[0] == "error":
                    reply["error"] = ev[1]
                elif ev[0] == "done":
                    break
                self.dirty = True
            if status and status != 200:
                reply["error"] = C.status_hint(status) + " " + C.error_text("\n".join(raw))
            elif not events and raw:                    # servidor sin streaming
                try:
                    import json
                    obj = json.loads("\n".join(raw))
                    reply["content"] = obj["choices"][0]["message"]["content"] or ""
                except Exception:                   # noqa: BLE001
                    reply["error"] = "Respuesta inesperada: " + C.error_text("\n".join(raw))
            if self.stop and not reply.get("error"):
                reply["error"] = "Detenido."
        except Exception as e:                      # noqa: BLE001
            reply["error"] = "Sin conexión: " + (str(e) or e.__class__.__name__)
        finally:
            if gen is not None:
                try:
                    gen.close()
                except Exception:                   # noqa: BLE001
                    pass
            reply.pop("live", None)
            if reply.get("content"):
                reply.pop("think", None)
            self.streaming = False
            self.need_save = True
            self.dirty = True

    def key_chat(self, ev, ctrl, shift):
        k = ev.key
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if shift:
                self.input.insert("\n")
            else:
                self.send()
        elif k == pygame.K_ESCAPE:
            if self.streaming:
                self.stop = True
                self._sfx("close")
        elif k == pygame.K_PAGEUP:
            self._scroll_by(max(120, int(self.screen.get_height() * 0.65)))
        elif k == pygame.K_PAGEDOWN:
            self._scroll_by(-max(120, int(self.screen.get_height() * 0.65)))
        elif ctrl and k == pygame.K_n:
            self.new_chat()
        elif ctrl and k == pygame.K_v:
            self.paste()
        elif k in (pygame.K_UP, pygame.K_DOWN):
            self._vertical(k == pygame.K_UP)
        else:
            self.input.key(ev, ctrl=ctrl)

    def _scroll_by(self, delta_px):
        self.scroll_target = max(0.0, float(self.scroll_target) + delta_px)
        if self.max_scroll > 0 and self.scroll_target > self.max_scroll:
            self.scroll_target = float(self.max_scroll)
        self.dirty = True

    def _vertical(self, up):
        if up and not self.input.text:
            for m in reversed(self.chat["messages"]):
                if m["role"] == "user":
                    self.input = Field(m["content"])
                    return
            return
        W = self.screen.get_size()[0]
        lines = self._wrap_input(self._composer_max_w(W))
        cur = 0
        for n, (start, s) in enumerate(lines):
            if start <= self.input.pos <= start + len(s):
                cur = n
        cur_start, cur_s = lines[cur]
        target_x = self._tw(cur_s[: max(0, self.input.pos - cur_start)], self.font)
        nxt = cur - 1 if up else cur + 1
        if 0 <= nxt < len(lines):
            start, s = lines[nxt]
            # Pick character closest to target_x
            best_i = 0
            best_d = abs(0 - target_x)
            for j in range(1, len(s) + 1):
                d = abs(self._tw(s[:j], self.font) - target_x)
                if d <= best_d:
                    best_d = d
                    best_i = j
            self.input.pos = start + best_i
        else:
            self._scroll_by(64 if up else -64)

    def paste(self):
        try:
            if not pygame.scrap.get_init():
                pygame.scrap.init()
            text = pygame.scrap.get_text()
        except Exception:                           # noqa: BLE001
            text = None
        if text:
            self.input.insert(text.replace("\r\n", "\n").replace("\x00", ""))

    def new_chat(self):
        if self.streaming:
            self.flash("Espera a que termine la respuesta (Esc la detiene).")
            return
        self.save_chat()
        self.chat = self._new_chat()
        self._clear_chat_cache()
        self.input = Field()
        self.scroll = 0
        self.scroll_px = 0.0
        self.scroll_target = 0.0
        self.view = "chat"
        self._hover = None
        self.dirty = True
        self._sfx("open")

    def save_chat(self):
        if self.chat["messages"]:
            try:
                self.store.save_chat(self.chat)
            except OSError as e:
                self.flash("No se pudo guardar el historial: %s" % e, kind="error")

    def flash(self, msg, kind="info"):
        self.notice = msg
        self.notice_kind = kind
        self.notice_t0 = net.ticks_ms()
        self.notice_dur = 4000
        self.dirty = True

    # ------------------------------------------------------------ ajustes

    def open_settings(self):
        ep = self.ep
        self.form = {
            "i": 0,
            "provider": providers.index_of(ep.get("provider")),
            "url": Field(ep.get("url", "")),
            "key": Field(ep.get("key", "")),
            "model": Field(ep.get("model", "")),
            "reveal": False,
        }
        self.view = "settings"
        self._hover = None
        self.dirty = True
        self._sfx("open")

    FIELDS = ("provider", "url", "key", "model")

    def draw_settings(self, area, pal):
        x, y, w, h = area
        card_w = min(w - 2 * PAD, 680)
        cx = x + max(PAD, (w - card_w) // 2)
        cy = y + PAD
        f = self.form
        p = providers.PROVIDERS[f["provider"]]

        # Header row inside settings
        self._draw_text(self.screen, "Ajustes de API", cx, cy + 4, pal["text"], self.font_bold)
        self._draw_pill(self.screen, (cx + card_w - 178, cy, 84, 28), "Guardar", pal, action="save_settings", primary=True)
        self._draw_pill(self.screen, (cx + card_w - 86, cy, 86, 28), "Volver", pal, action="back_chat")
        cy += 38

        labels = {"provider": "PROVEEDOR", "url": "URL BASE", "key": "CLAVE", "model": "MODELO"}
        bh = self.lh + 14
        for n, name in enumerate(self.FIELDS):
            active = f["i"] == n
            self._draw_text(self.screen, labels[name], cx, cy, pal["accent"] if active else pal["muted"], self.font_sm_bold)
            cy += self.lh_sm + 4
            rect = (cx, cy, card_w, bh)
            self._box(self.screen, rect, pal["field"], pal["accent"] if active else pal["field_border"], 10)
            self._add_rect(rect, "focus_field", n)

            if name == "provider":
                self._draw_pill(self.screen, (cx + 6, cy + 4, 28, bh - 8), "<", pal, action="prov_prev")
                self._draw_pill(self.screen, (cx + card_w - 34, cy + 4, 28, bh - 8), ">", pal, action="prov_next")
                self._draw_text(self.screen, p[1], cx + card_w // 2, cy + (bh - self.font.get_height()) // 2,
                                pal["text"], self.font_bold, max_w=max(40, card_w - 84), center=True)
            else:
                fld = f[name]
                btn_reserve = 92 if name in ("key", "model") else 0
                if name == "key":
                    self._draw_pill(self.screen, (cx + card_w - 88, cy + 4, 82, bh - 8),
                                    "Ocultar" if f["reveal"] else "Mostrar", pal, action="toggle_reveal")
                elif name == "model":
                    self._draw_pill(self.screen, (cx + card_w - 88, cy + 4, 82, bh - 8),
                                    "Lista F3", pal, action="settings_models")

                shown = fld.text if (name != "key" or f["reveal"]) else _mask(fld.text)
                inner_w = max(40, card_w - 24 - btn_reserve)
                # Scroll text horizontally if longer than inner_w
                vis_txt = shown
                start = 0
                if self._tw(shown, self.font) > inner_w and active:
                    while start < fld.pos and self._tw(shown[start:fld.pos], self.font) > inner_w - 8:
                        start += 1
                    vis_txt = shown[start:]
                ty = cy + (bh - self.font.get_height()) // 2
                if vis_txt:
                    self._draw_text(self.screen, vis_txt, cx + 12, ty, pal["text"], self.font, max_w=inner_w)
                elif not fld.text:
                    hint = {"url": p[2] or "https://.../v1", "key": p[3], "model": "F3 para elegir de la lista"}[name]
                    self._draw_text(self.screen, hint, cx + 12, ty, pal["muted"], self.font, max_w=inner_w)
                if active:
                    cur_x = cx + 12 + self._tw(shown[start:fld.pos], self.font)
                    cur_x = min(cur_x, cx + 12 + inner_w)
                    pygame.draw.rect(self.screen, pal["accent"], (cur_x, cy + 7, 2, bh - 14))
            cy += bh + 10

        notes = [providers.NOTES.get(p[0], "")]
        if p[4]:
            notes.append("Clave: " + p[4])
        notes.append("F5 muestra/oculta la clave. Guardado local: %s" % self.store.root)
        for s in notes:
            if not s:
                continue
            for part in self._wrap_plain(s, card_w, self.font_sm):
                if cy + self.lh_sm <= y + h:
                    self._draw_text(self.screen, part, cx, cy, pal["muted"], self.font_sm)
                cy += self.lh_sm

    def key_settings(self, ev, ctrl, shift):
        f = self.form
        k = ev.key
        name = self.FIELDS[f["i"]]
        if k == pygame.K_ESCAPE:
            self.view = "chat"
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.apply_settings()
            self.view = "chat"
        elif k == pygame.K_TAB or k in (pygame.K_UP, pygame.K_DOWN):
            step = -1 if (k == pygame.K_UP or (k == pygame.K_TAB and shift)) else 1
            f["i"] = (f["i"] + step) % len(self.FIELDS)
        elif k == pygame.K_F5:
            f["reveal"] = not f["reveal"]
        elif k == pygame.K_F3:
            self.apply_settings()
            self.open_models("settings")
        elif ctrl and k == pygame.K_v and name != "provider":
            try:
                if not pygame.scrap.get_init():
                    pygame.scrap.init()
                text = pygame.scrap.get_text() or ""
            except Exception:                       # noqa: BLE001
                text = ""
            f[name].insert(text.strip())
        elif name == "provider" and k in (pygame.K_LEFT, pygame.K_RIGHT):
            self._cycle_provider(1 if k == pygame.K_RIGHT else -1)
        elif name != "provider":
            f[name].key(ev, ctrl=ctrl)

    def _cycle_provider(self, delta):
        f = self.form
        old = providers.PROVIDERS[f["provider"]]
        f["provider"] = (f["provider"] + delta) % len(providers.PROVIDERS)
        new = providers.PROVIDERS[f["provider"]]
        if not f["url"].text or f["url"].text == old[2]:
            f["url"] = Field(new[2])
        if old[0] != new[0]:
            f["model"] = Field("")

    def type_settings(self, s):
        name = self.FIELDS[self.form["i"]]
        if name != "provider":
            self.form[name].insert(s)

    def apply_settings(self):
        f = self.form
        self.ep.update({
            "provider": providers.PROVIDERS[f["provider"]][0],
            "url": C.base_url(f["url"].text),
            "key": f["key"].text.strip(),
            "model": f["model"].text.strip(),
        })
        self.settings["endpoint"] = self.ep
        try:
            self.store.save_settings(self.settings)
            self.flash("Ajustes guardados.")
            self._sfx("click")
        except OSError as e:
            self.flash("No se pudieron guardar los ajustes: %s" % e, kind="error")
            self._sfx("error")

    # ------------------------------------------------------------ modelos

    def open_models(self, back="chat"):
        self.models = {"back": back, "items": None, "error": "", "filter": Field(), "sel": 0}
        self.view = "models"
        self._hover = None
        self.dirty = True
        if not self.ep.get("url"):
            self.models["error"] = "Primero escribe la URL base en Ajustes (F2)."
            return
        _thread.start_new_thread(self._load_models, (self.models, dict(self.ep)))

    def _load_models(self, state, ep):
        try:
            ok, why = net.transport().ready()
            if not ok:
                state["error"] = why
                return
            status, text = net.fetch(*C.models_request(ep))
            if status != 200:
                state["error"] = C.status_hint(status) + " " + C.error_text(text)
            else:
                state["items"] = C.parse_models(text)
                if not state["items"]:
                    state["error"] = "La API no devolvió modelos. Escribe el nombre a mano en Ajustes."
        except Exception as e:                      # noqa: BLE001
            state["error"] = "Sin conexión: " + (str(e) or e.__class__.__name__)
        finally:
            self.dirty = True

    def _filtered(self):
        q = self.models["filter"].text.lower()
        return [m for m in (self.models["items"] or []) if q in m.lower()]

    def draw_models(self, area, pal):
        x, y, w, h = area
        card_w = min(w - 2 * PAD, 680)
        cx = x + max(PAD, (w - card_w) // 2)
        cy = y + PAD
        st = self.models

        self._draw_text(self.screen, "Modelos · " + providers.by_id(self.ep.get("provider"))[1],
                        cx, cy + 4, pal["text"], self.font_bold, max_w=card_w - 96)
        self._draw_pill(self.screen, (cx + card_w - 86, cy, 86, 28), "Volver", pal, action="back_models")
        cy += 38

        # Search box
        s_h = self.lh + 14
        self._box(self.screen, (cx, cy, card_w, s_h), pal["field"], pal["accent"], 10)
        ftxt = st["filter"].text
        ty = cy + (s_h - self.font.get_height()) // 2
        if ftxt:
            self._draw_text(self.screen, ftxt, cx + 12, ty, pal["text"], self.font, max_w=card_w - 24)
        else:
            self._draw_text(self.screen, "Filtrar modelos...", cx + 12, ty, pal["muted"], self.font, max_w=card_w - 24)
        cur_x = min(cx + card_w - 14, cx + 12 + self._tw(ftxt[:st["filter"].pos], self.font))
        pygame.draw.rect(self.screen, pal["accent"], (cur_x, cy + 7, 2, s_h - 14))
        cy += s_h + 14

        if st["error"]:
            err_lines = self._wrap_plain(st["error"], card_w - 24, self.font)
            eh = len(err_lines) * self.lh + 20
            self._box(self.screen, (cx, cy, card_w, eh), pal["err_bg"], pal["err_border"], 12)
            ey = cy + 10
            for part in err_lines:
                self._draw_text(self.screen, part, cx + 12, ey, pal["err_fg"], self.font)
                ey += self.lh
            return
        if st["items"] is None:
            self._draw_text(self.screen, "Cargando la lista de modelos...", cx, cy, pal["muted"], self.font)
            return

        items = self._filtered()
        if not items:
            self._draw_text(self.screen, "Ningún modelo coincide con el filtro.", cx, cy, pal["muted"], self.font)
            return

        st["sel"] = max(0, min(st["sel"], len(items) - 1))
        row_h = max(30, self.lh + 12)
        list_h = max(row_h, y + h - cy - PAD)
        vis = max(1, list_h // row_h)
        first = max(0, st["sel"] - vis + 1)

        for n in range(first, min(len(items), first + vis)):
            name = items[n]
            on = n == st["sel"]
            hov = self._is_hovered("pick_model", n)
            is_cur = name == self.ep.get("model")
            r = (cx, cy, card_w, row_h - 4)
            if on:
                self._box(self.screen, r, pal["select"], pal["accent"], 8)
            elif hov:
                self._box(self.screen, r, pal["button_hi"], pal["divider"], 8)
            self._add_rect(r, "pick_model", n)
            fg = pal["text"] if (on or is_cur) else pal["muted"]
            self._draw_text(self.screen, name, cx + 12, cy + (row_h - 4 - self.font.get_height()) // 2,
                            fg, self.font_bold if is_cur else self.font, max_w=card_w - 90)
            if is_cur:
                self._draw_text(self.screen, "actual", cx + card_w - 14 - self._tw("actual", self.font_sm),
                                cy + (row_h - 4 - self.font_sm.get_height()) // 2, pal["accent"], self.font_sm_bold)
            cy += row_h

    def _choose_model(self, index):
        items = self._filtered()
        if items and 0 <= index < len(items):
            self.ep["model"] = items[index]
            self.settings["endpoint"] = self.ep
            self.store.save_settings(self.settings)
            self.flash("Modelo: " + self.ep["model"])
            self._sfx("click")
        self._back_from_models()

    def key_models(self, ev, ctrl, shift):
        st, k = self.models, ev.key
        if k == pygame.K_ESCAPE:
            self._back_from_models()
        elif k == pygame.K_UP:
            st["sel"] -= 1
        elif k == pygame.K_DOWN:
            st["sel"] += 1
        elif k == pygame.K_PAGEUP:
            st["sel"] -= 10
        elif k == pygame.K_PAGEDOWN:
            st["sel"] += 10
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._choose_model(st["sel"])
        else:
            st["filter"].key(ev, ctrl=ctrl)
            st["sel"] = 0

    def _back_from_models(self):
        if self.models["back"] == "settings":
            self.open_settings()
            self.form["i"] = 3
        else:
            self.view = "chat"

    # ------------------------------------------------------------ historial

    def open_history(self):
        self.save_chat()
        self.history = {"items": self.store.chats(), "sel": 0, "confirm": False}
        self.view = "history"
        self._hover = None
        self.dirty = True
        self._sfx("open")

    def draw_history(self, area, pal):
        x, y, w, h = area
        card_w = min(w - 2 * PAD, 720)
        cx = x + max(PAD, (w - card_w) // 2)
        cy = y + PAD
        st = self.history

        self._draw_text(self.screen, "HISTORIAL", cx, cy + 4, pal["text"], self.font_bold)
        self._draw_pill(self.screen, (cx + card_w - 86, cy, 86, 28), "Volver", pal, action="back_chat")
        cy += 38

        items = st["items"]
        if not items:
            self._box(self.screen, (cx, cy, card_w, 56), pal["asst_bg"], pal["asst_border"], 12)
            self._draw_text(self.screen, "Todavía no hay conversaciones guardadas.",
                            cx + 16, cy + (56 - self.font.get_height()) // 2, pal["muted"], self.font)
            return

        row_h = max(52, self.lh + self.lh_sm + 18)
        avail_h = max(row_h, y + h - cy - (36 if st["confirm"] else PAD))
        vis = max(1, avail_h // row_h)
        st["sel"] = max(0, min(st["sel"], len(items) - 1))
        first = max(0, st["sel"] - vis + 1)

        for n in range(first, min(len(items), first + vis)):
            c = items[n]
            on = n == st["sel"]
            hov = self._is_hovered("open_hist", n)
            r = (cx, cy, card_w, row_h - 6)
            fill = pal["select"] if on else (pal["button_hi"] if hov else pal["asst_bg"])
            border = pal["accent"] if on else pal["asst_border"]
            self._box(self.screen, r, fill, border, 12)
            self._add_rect(r, "open_hist", n)

            title = c.get("title") or "Conversación"
            self._draw_text(self.screen, title, cx + 14, cy + 8, pal["text"], self.font_bold, max_w=card_w - 110)
            meta = "%d mensajes · %s" % (len(c.get("messages", [])), c.get("model") or "sin modelo")
            self._draw_text(self.screen, meta, cx + 14, cy + 10 + self.lh, pal["muted"], self.font_sm, max_w=card_w - 110)

            self._draw_pill(self.screen, (cx + card_w - 82, cy + (row_h - 6 - 26) // 2, 70, 26),
                            "Borrar", pal, action="del_hist", arg=n, danger=(on and st["confirm"]))
            cy += row_h

        if st["confirm"]:
            bw = min(card_w, 380)
            self._box(self.screen, (cx, y + h - 34, bw, 28), pal["err_bg"], pal["err_border"], 10)
            self._draw_text(self.screen, "Pulsa Supr otra vez para borrar esta conversación",
                            cx + 12, y + h - 34 + (28 - self.font_sm.get_height()) // 2,
                            pal["err_fg"], self.font_sm, max_w=bw - 24)

    def _open_history_item(self, idx):
        items = self.history["items"]
        if not (0 <= idx < len(items)):
            return
        if self.streaming:
            self.flash("Espera a que termine la respuesta (Esc la detiene).")
            return
        self.chat = items[idx]
        self._clear_chat_cache()
        self.scroll = 0
        self.scroll_px = 0.0
        self.scroll_target = 0.0
        self.view = "chat"
        self._hover = None
        self.dirty = True
        self._sfx("click")

    def _delete_history_item(self, idx):
        st = self.history
        items = st["items"]
        if not (0 <= idx < len(items)):
            return
        cid = items[idx]["id"]
        self.store.delete_chat(cid)
        if cid == self.chat.get("id"):
            self.chat = self._new_chat()
            self._clear_chat_cache()
        st["items"] = self.store.chats()
        st["sel"] = min(st["sel"], len(st["items"]) - 1) if st["items"] else 0
        st["confirm"] = False
        self.dirty = True
        self._sfx("trash")

    def key_history(self, ev, ctrl, shift):
        st, k = self.history, ev.key
        n = len(st["items"])
        if k != pygame.K_DELETE:
            st["confirm"] = False
        if k == pygame.K_ESCAPE:
            self.view = "chat"
        elif k == pygame.K_UP and n:
            st["sel"] = (st["sel"] - 1) % n
        elif k == pygame.K_DOWN and n:
            st["sel"] = (st["sel"] + 1) % n
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER) and n:
            self._open_history_item(st["sel"])
        elif k == pygame.K_DELETE and n:
            if st["confirm"]:
                self._delete_history_item(st["sel"])
            else:
                st["confirm"] = True

    # ------------------------------------------------------------ eventos / bucle

    def resized(self, w, h):
        self._clear_chat_cache()
        self._chat_surf = None
        self.dirty = True

    def _click_at(self, mpos):
        if mpos is None:
            return False
        # Check in reverse draw order so top-most controls (buttons inside rows) win
        for rect, action, arg in reversed(self._rects):
            if rect.collidepoint(mpos):
                if action == "new_chat":
                    self.new_chat()
                elif action == "open_history":
                    self.open_history()
                elif action == "open_settings":
                    self.open_settings()
                elif action == "open_models":
                    self.open_models()
                elif action == "send_msg":
                    self.send()
                elif action == "stop_stream":
                    self.stop = True
                    self._sfx("close")
                elif action == "scroll_bottom":
                    self.scroll_target = 0.0
                    self.dirty = True
                elif action == "back_chat":
                    self.view = "chat"
                    self.dirty = True
                elif action == "save_settings":
                    self.apply_settings()
                    self.view = "chat"
                    self.dirty = True
                elif action == "focus_field":
                    self.form["i"] = arg
                    self.dirty = True
                elif action == "prov_prev":
                    self.form["i"] = 0
                    self._cycle_provider(-1)
                    self.dirty = True
                elif action == "prov_next":
                    self.form["i"] = 0
                    self._cycle_provider(1)
                    self.dirty = True
                elif action == "toggle_reveal":
                    self.form["reveal"] = not self.form["reveal"]
                    self.dirty = True
                elif action == "settings_models":
                    self.apply_settings()
                    self.open_models("settings")
                elif action == "back_models":
                    self._back_from_models()
                    self.dirty = True
                elif action == "pick_model":
                    self._choose_model(arg)
                elif action == "open_hist":
                    if self.history["sel"] == arg:
                        self._open_history_item(arg)
                    else:
                        self.history["sel"] = arg
                        self.history["confirm"] = False
                        self.dirty = True
                elif action == "del_hist":
                    if self.history["sel"] == arg and self.history["confirm"]:
                        self._delete_history_item(arg)
                    else:
                        self.history["sel"] = arg
                        self.history["confirm"] = True
                        self.dirty = True
                return True
        return False

    def _hover_at(self, mpos):
        nh = None
        if mpos is not None:
            for rect, action, arg in reversed(self._rects):
                if rect.collidepoint(mpos):
                    nh = (action, arg)
                    break
        if nh != self._hover:
            self._hover = nh
            self.dirty = True

    def handle(self, ev, pos=None):
        if ev.type == pygame.QUIT:
            return False
        mpos = pos if pos is not None else getattr(ev, "pos", None)
        if ev.type == pygame.KEYDOWN:
            mods = ev.mod
            ctrl = bool(mods & pygame.KMOD_CTRL) and not (mods & pygame.KMOD_ALT)
            shift = bool(mods & pygame.KMOD_SHIFT)
            if ctrl and net.PYKERNEL:
                self.eat_text = True             # PyKernel también manda TEXTINPUT con Ctrl
            if ctrl and ev.key == pygame.K_q:
                return False
            if self.view == "chat" and ev.key == pygame.K_F2:
                self.open_settings()
            elif self.view == "chat" and ev.key == pygame.K_F3:
                self.open_models()
            elif self.view == "chat" and ev.key == pygame.K_F4:
                self.open_history()
            else:
                getattr(self, "key_" + self.view)(ev, ctrl, shift)
            self.dirty = True
        elif ev.type == pygame.TEXTINPUT:
            if self.eat_text:
                self.eat_text = False
                return True
            if self.view == "chat":
                self.input.insert(ev.text)
            elif self.view == "settings":
                self.type_settings(ev.text)
            elif self.view == "models":
                self.models["filter"].insert(ev.text)
                self.models["sel"] = 0
            self.dirty = True
        elif ev.type == pygame.MOUSEMOTION:
            self._hover_at(mpos)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self._click_at(mpos)
        elif ev.type == pygame.MOUSEWHEEL:
            self.wheel = True
            self._wheel(ev.y)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5) and not self.wheel:
            self._wheel(1 if ev.button == 4 else -1)
        elif ev.type in (getattr(pygame, "VIDEORESIZE", -1), getattr(pygame, "WINDOWSIZECHANGED", -1)):
            self.screen = pygame.display.get_surface()
            if self.screen is not None:
                self.resized(*self.screen.get_size())
        return True

    def _wheel(self, dy):
        if self.view == "chat":
            self._scroll_by(56 * dy)
        elif self.view == "models":
            self.models["sel"] -= dy
            self.dirty = True
        elif self.view == "history" and self.history["items"]:
            self.history["sel"] = max(0, min(len(self.history["items"]) - 1, self.history["sel"] - dy))
            self.dirty = True

    def step(self, now=None):
        """The work of each frame besides drawing: notices that expire, smooth scroll, saving."""
        if now is None:
            now = net.ticks_ms()
        if self.notice and _ticks_diff(now, self.notice_t0) >= self.notice_dur:
            self.notice = ""
            self.dirty = True
        # Smooth scroll animation (stops cleanly at rest so tick() returns False when idle)
        diff = self.scroll_target - self.scroll_px
        if abs(diff) > 0.75:
            self.scroll_px += diff * 0.38
            self.dirty = True
        elif self.scroll_px != self.scroll_target:
            self.scroll_px = float(self.scroll_target)
            self.dirty = True
        if self.need_save:
            self.need_save = False
            self.save_chat()
            self.dirty = True

    def run(self):
        clock = pygame.time.Clock()
        try:
            while True:
                for ev in pygame.event.get():
                    if not self.handle(ev):
                        return
                self.step()
                if self.dirty:
                    self.dirty = False
                    self.draw()
                clock.tick(30)
        finally:
            self.stop = True
            self.save_chat()
            pygame.quit()


def main():
    App().run()


if __name__ == "__main__":
    main()
