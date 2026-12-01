# pyos-app
# name: Teclado en pantalla
# icon: teclado
# mode: window
#
# A keyboard you click with the mouse. The keys go to the window you used
# last (the one under this one), as if they were typed.
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

KEY = 44

LAYER_ABC = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", ("← Borrar", pygame.K_BACKSPACE, 2.0)],
    ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]", ("Enter", pygame.K_RETURN, 2.0)],
    [("Bloq Mayus", "caps", 2.0), "a", "s", "d", "f", "g", "h", "j", "k", "l", "ñ", ";", "'"],
    [("Shift", "shift", 1.75), "z", "x", "c", "v", "b", "n", "m", ",", ".", "/",
     ("↑", pygame.K_UP, 1.0), ("Tab", pygame.K_TAB, 1.25)],
    [("?123", "layer", 1.75), ("Esc", pygame.K_ESCAPE, 1.25), ("Espacio", pygame.K_SPACE, 6.75),
     ("Supr", pygame.K_DELETE, 1.25), ("←", pygame.K_LEFT, 1.0), ("↓", pygame.K_DOWN, 1.0), ("→", pygame.K_RIGHT, 1.0)],
]

LAYER_SYM = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "/", "=", ("← Borrar", pygame.K_BACKSPACE, 2.0)],
    ["á", "é", "í", "ó", "ú", "ü", "ñ", "¿", "¡", "€", "°", "±", ("Enter", pygame.K_RETURN, 2.0)],
    [("Bloq Mayus", "caps", 2.0), "!", "@", "#", "$", "%", "^", "&", "*", "(", ")", "-", "+"],
    [("Shift", "shift", 1.75), "~", "\\", "|", "{", "}", "<", ">", ":", "\"", "?",
     ("↑", pygame.K_UP, 1.0), ("Tab", pygame.K_TAB, 1.25)],
    [("ABC", "layer", 1.75), ("Esc", pygame.K_ESCAPE, 1.25), ("Espacio", pygame.K_SPACE, 6.75),
     ("Supr", pygame.K_DELETE, 1.25), ("←", pygame.K_LEFT, 1.0), ("↓", pygame.K_DOWN, 1.0), ("→", pygame.K_RIGHT, 1.0)],
]

ROWS = LAYER_ABC

SHIFT_ABC_MAP = {
    "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
    "6": "^", "7": "&", "8": "*", "9": "(", "0": ")",
    "-": "_", "=": "+", "[": "{", "]": "}", ";": ":",
    "'": "\"", ",": "<", ".": ">", "/": "?",
}

SHIFT_SYM_MAP = {
    "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
    "6": "^", "7": "&", "8": "*", "9": "(", "0": ")",
    "/": "÷", "=": "≡", "€": "£", "°": "•", "±": "×",
    "-": "_", "~": "`", "\\": "¬", "{": "[", "}": "]",
    ":": ";", "\"": "'", "?": "¿", "¿": "«", "¡": "»",
    "*": "×",
}

_REPEAT_KEYS = (
    pygame.K_BACKSPACE,
    pygame.K_DELETE,
    pygame.K_LEFT,
    pygame.K_RIGHT,
    pygame.K_UP,
    pygame.K_DOWN,
    pygame.K_SPACE,
)

_KEY_CACHE = {}
_GLOW_CACHE = {}


def _sfx_click():
    try:
        from desktop import sounds
        sounds.play("click")
    except Exception:
        pass


def _clamp_c(v):
    return 0 if v < 0 else (255 if v > 255 else int(v))


def _tint_rgb(rgb, delta):
    return (_clamp_c(rgb[0] + delta), _clamp_c(rgb[1] + delta), _clamp_c(rgb[2] + delta))


def _key_cap(w, h, rad, kind, state):
    """Cached Liquid Glass keycap surface with top sheen, bottom lip, and crisp rim."""
    w, h = max(8, int(w)), max(8, int(h))
    rad = min(max(2, int(rad)), w // 2, h // 2)
    mode = getattr(T, "mode", "claro")
    accent = tuple(T.ACCENT[:3])
    key = (w, h, rad, kind, state, mode, accent)
    surf = _KEY_CACHE.get(key)
    if surf is not None:
        return surf

    if len(_KEY_CACHE) >= 120:
        _KEY_CACHE.clear()

    surf = pygame.Surface((w, h), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    is_act = state in ("active", "active_hover")
    is_press = state == "press"
    is_hover = state in ("hover", "active_hover")

    if mode == "contraste":
        if is_act:
            fill = accent + (255,)
            rim = (255, 255, 0, 255) if is_hover else (255, 255, 255, 255)
        elif is_press:
            fill = (255, 255, 255, 255)
            rim = (255, 255, 255, 255)
        elif is_hover:
            fill = (48, 48, 48, 255)
            rim = (255, 255, 0, 255)
        else:
            fill = (16, 16, 16, 255) if kind == "mod" else (0, 0, 0, 255)
            rim = (255, 255, 255, 255)
        pygame.draw.rect(surf, fill, (0, 0, w, h), 0, rad)
        pygame.draw.rect(surf, rim, (0, 0, w, h), 2, rad)
        _KEY_CACHE[key] = surf
        return surf

    dark = mode == "oscuro"
    lip = 2 if (not is_press and h >= 18) else 0
    top_y = 1 if (is_press and h >= 18) else 0
    body_h = max(6, h - (2 if h >= 18 else 0))

    if lip:
        lip_col = (6, 8, 14, 155) if dark else (152, 164, 186, 145)
        pygame.draw.rect(surf, lip_col, (0, 2, w, body_h), 0, rad)

    if is_act:
        base = _tint_rgb(accent, 18) if is_hover else accent
        fill = base + (244,)
        border_col = _tint_rgb(accent, -34) + (210,)
        rim_col = (255, 255, 255, 130 if dark else 170)
        sheen_alpha = 38
    elif is_press:
        if dark:
            fill = _tint_rgb(T.SELECT[:3], 10) + (245,)
            border_col = accent + (215,)
            rim_col = (255, 255, 255, 65)
        else:
            fill = T.SELECT[:3] + (248,)
            border_col = accent + (195,)
            rim_col = (255, 255, 255, 160)
        sheen_alpha = 18
    elif is_hover:
        if dark:
            fill = (74, 80, 100, 240) if kind != "mod" else (58, 64, 84, 240)
            border_col = accent + (180,)
            rim_col = (255, 255, 255, 84)
        else:
            fill = (255, 255, 255, 252) if kind != "mod" else (240, 245, 254, 248)
            border_col = accent + (165,)
            rim_col = (255, 255, 255, 235)
        sheen_alpha = 24 if dark else 58
    else:
        if dark:
            fill = (54, 59, 74, 226) if kind in ("char", "space") else (38, 42, 54, 230)
            border_col = (22, 24, 32, 195)
            rim_col = (255, 255, 255, 44)
        else:
            fill = (255, 255, 255, 238) if kind in ("char", "space") else (231, 236, 246, 234)
            border_col = (182, 192, 210, 185)
            rim_col = (255, 255, 255, 220)
        sheen_alpha = 16 if dark else 48

    pygame.draw.rect(surf, fill, (0, top_y, w, body_h), 0, rad)

    # Top specular sheen (macOS Liquid Glass highlight)
    sh_h = max(3, body_h // 2)
    sheen = pygame.Surface((w, sh_h), SRCALPHA)
    sheen.fill((0, 0, 0, 0))
    pygame.draw.rect(sheen, (255, 255, 255, sheen_alpha), (0, 0, w, sh_h + rad), 0, rad)
    surf.blit(sheen, (0, top_y))

    # Crisp rim and inner specular highlight
    pygame.draw.rect(surf, border_col, (0, top_y, w, body_h), 1, rad)
    if w > 6 and body_h > 6:
        pygame.draw.rect(surf, rim_col, (1, top_y + 1, w - 2, body_h - 2), 1, max(1, rad - 1))

    _KEY_CACHE[key] = surf
    return surf


def _glow_dot(active, mode):
    """Cached glowing LED status dot for Shift / Bloq Mayus / ?123 toggle keys."""
    key = (bool(active), mode)
    surf = _GLOW_CACHE.get(key)
    if surf is not None:
        return surf

    surf = pygame.Surface((16, 16), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    c = (8, 8)
    if mode == "contraste":
        if active:
            pygame.draw.circle(surf, (255, 255, 0, 255), c, 4)
        else:
            pygame.draw.circle(surf, (180, 180, 180, 255), c, 2)
    elif active:
        pygame.draw.circle(surf, (110, 255, 165, 70), c, 7)
        pygame.draw.circle(surf, (130, 255, 175, 150), c, 4)
        pygame.draw.circle(surf, (215, 255, 230, 255), c, 2)
    else:
        col = (140, 148, 168, 125) if mode == "oscuro" else (150, 160, 178, 150)
        pygame.draw.circle(surf, col, c, 2)

    _GLOW_CACHE[key] = surf
    return surf


class App(Base):
    title = "Teclado en pantalla"
    size = (700, 316)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self.shift = False
        self.caps = False
        self.layer = "abc"          # "abc" | "sym"
        self.pressed = None
        self.hover_idx = -1
        self.hover_seg = None       # None | "abc" | "sym"
        self._flash_key = None
        self._flash_until = 0
        self._flash_active = False
        self._hold_spec = None
        self._hold_next = 0

        self._layout_size = None
        self._header_h = 34
        self._footer_h = 22
        self._deck_rect = pygame.Rect(0, 0, 100, 100)
        self._seg_rect = pygame.Rect(0, 0, 96, 22)
        self._seg_abc_rect = pygame.Rect(0, 0, 46, 20)
        self._seg_sym_rect = pygame.Rect(0, 0, 46, 20)
        self._key_rad = 8
        self._unit_w = 44.0
        self._key_h = 42
        self._show_sub = True
        self._keys = []
        self._rebuild_layout(win.w, win.h)

    def target(self):
        from desktop import wm
        if wm.wm is None:
            return None
        others = [w for w in wm.wm.windows if w is not self.win and not w.minimized]
        return others[-1] if others else None

    def _rows(self):
        return LAYER_SYM if self.layer == "sym" else LAYER_ABC

    def _rebuild_layout(self, w, h):
        w, h = max(200, int(w)), max(100, int(h))
        self._layout_size = (w, h)
        self._header_h = max(26, min(34, int(h * 0.12)))
        self._footer_h = max(18, min(22, int(h * 0.08)))

        # Segmented ABC / ?123 pill in top-right header
        seg_w = max(84, min(116, w // 6))
        seg_h = max(18, self._header_h - 10)
        seg_x = w - seg_w - 10
        seg_y = (self._header_h - seg_h) // 2
        self._seg_rect = pygame.Rect(seg_x, seg_y, seg_w, seg_h)
        half_w = (seg_w - 4) // 2
        self._seg_abc_rect = pygame.Rect(seg_x + 2, seg_y + 2, half_w, seg_h - 4)
        self._seg_sym_rect = pygame.Rect(seg_x + 2 + half_w, seg_y + 2, seg_w - 4 - half_w, seg_h - 4)

        pad_x = max(6, min(12, w // 56))
        pad_y = max(4, min(8, h // 36))
        deck_y = self._header_h + pad_y
        deck_h = max(44, h - deck_y - self._footer_h - pad_y)
        deck_w = max(120, w - 2 * pad_x)
        self._deck_rect = pygame.Rect(pad_x, deck_y, deck_w, deck_h)

        in_x = max(4, min(10, deck_w // 68))
        in_y = max(4, min(10, deck_h // 28))
        gap_x = max(2, min(5, deck_w // 135))
        gap_y = max(2, min(6, deck_h // 42))

        avail_w = max(80, deck_w - 2 * in_x)
        avail_h = max(32, deck_h - 2 * in_y)
        total_units = 14.0
        unit_w = (avail_w - (total_units - 1.0) * gap_x) / total_units
        key_h = max(12, (avail_h - 4 * gap_y) // 5)
        self._unit_w = unit_w
        self._key_h = key_h
        self._key_rad = max(4, min(9, int(min(unit_w, key_h) * 0.21)))
        self._show_sub = (key_h >= 34 and unit_w >= 34)

        row_total_w = int(round(total_units * unit_w + (total_units - 1.0) * gap_x))
        start_x = pad_x + in_x + max(0, (avail_w - row_total_w) // 2)
        grid_h = 5 * key_h + 4 * gap_y
        start_y = deck_y + in_y + max(0, (avail_h - grid_h) // 2)
        right_edge = start_x + row_total_w

        out = []
        rows = self._rows()
        for r, row in enumerate(rows):
            x = start_x
            y = start_y + r * (key_h + gap_y)
            last_i = len(row) - 1
            for i, spec in enumerate(row):
                u = spec[2] if isinstance(spec, tuple) else 1.0
                if i == last_i:
                    kw = max(8, right_edge - x)
                else:
                    kw = max(8, int(round(unit_w * u + gap_x * (u - 1.0))))
                out.append((pygame.Rect(x, y, kw, key_h), spec))
                x += kw + gap_x
        self._keys = out

    def resized(self, w, h):
        self.hover_idx = -1
        self.pressed = None
        self._hold_spec = None
        self._rebuild_layout(w, h)

    def keys(self):
        """(rect, key spec) for every key in the active layer."""
        if (self.win.w, self.win.h) != self._layout_size:
            self._rebuild_layout(self.win.w, self.win.h)
        return self._keys

    def _resolve_char(self, ch):
        if ch.isalpha():
            upper = self.shift ^ self.caps
            return ch.upper() if upper else ch
        if self.shift:
            smap = SHIFT_SYM_MAP if self.layer == "sym" else SHIFT_ABC_MAP
            return smap.get(ch, ch)
        return ch

    def _sub_char(self, ch):
        if ch.isalpha():
            return None
        smap = SHIFT_SYM_MAP if self.layer == "sym" else SHIFT_ABC_MAP
        alt = smap.get(ch)
        if not alt or alt == ch:
            return None
        return ch if self.shift else alt

    def _key_label(self, spec, rect_w):
        if isinstance(spec, tuple):
            raw, kid = spec[0], spec[1]
            if kid == "caps":
                return "Bloq Mayús" if rect_w >= 72 else "Bloq"
            if kid == "shift":
                return "↑ Shift" if rect_w >= 62 else "Shift"
            if kid == pygame.K_BACKSPACE:
                return "← Borrar" if rect_w >= 66 else "←"
            if kid == pygame.K_SPACE:
                return "Espacio" if rect_w >= 76 else " "
            if kid == pygame.K_RETURN:
                return "Enter" if rect_w >= 54 else "↵"
            if kid == pygame.K_DELETE:
                return "Supr" if rect_w >= 42 else "Del"
            return raw
        return self._resolve_char(spec)

    def tick(self, now_ms):
        dirty = False
        if self._flash_active and time.ticks_diff(now_ms, self._flash_until) >= 0:
            self._flash_key = None
            self._flash_active = False
            dirty = True
        if self._hold_spec is not None and self.pressed is not None:
            if time.ticks_diff(now_ms, self._hold_next) >= 0:
                self.press(self._hold_spec, from_repeat=True)
                self._hold_next = now_ms + 55
                dirty = True
        return dirty

    def _draw_header(self, surf, w):
        hh = self._header_h
        surf.blit(glass.panel(w, hh, radius=0, alpha=176, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, hh - 1), (w, hh - 1))

        t = self.target()
        dot_col = T.GREEN if t else T.MUTED
        if t and not glass.is_dark() and not glass.is_contrast():
            dot_col = (28, 172, 68)
        pygame.draw.circle(surf, dot_col, (14, hh // 2), 4)

        hf = ui.font(12, bold=bool(t))
        target_str = "Escribe en: " + (t.title if t else "(ninguna ventana)")
        max_tw = max(40, self._seg_rect.x - 32)

        # Compact status badges when Shift or Bloq Mayus is active
        badge_w = 0
        badges = []
        if self.caps:
            badges.append("MAYUS")
        if self.shift:
            badges.append("SHIFT")
        if self.layer == "sym":
            badges.append("123")

        bf = ui.font(10, bold=True)
        if badges and max_tw > 180:
            bx = self._seg_rect.x - 8
            for lbl in reversed(badges):
                bw = ui.width(lbl, bf) + 12
                bx -= bw
                if bx < 120:
                    break
                br = (bx, (hh - 18) // 2, bw, 18)
                ui.box(surf, br, T.SELECT, T.ACCENT if glass.is_contrast() else None, 9)
                ui.text(surf, lbl, bx + bw // 2, br[1] + (18 - bf.get_height()) // 2,
                        T.ACCENT if not glass.is_contrast() else T.TEXT, bf, center=True)
                bx -= 5
                badge_w = (self._seg_rect.x - 8) - bx

        ui.text(surf, target_str, 24, (hh - hf.get_height()) // 2,
                T.TEXT if t else T.MUTED, hf, max(40, max_tw - badge_w))

        # Segmented ABC / ?123 glass pill
        sr = self._seg_rect
        ui.box(surf, sr, T.BUTTON, T.FIELD_BORDER if glass.is_contrast() else T.DIVIDER, sr.h // 2)
        sf = ui.font(11, bold=True)
        for mode_id, lbl, r in (("abc", "ABC", self._seg_abc_rect), ("sym", "?123", self._seg_sym_rect)):
            act = self.layer == mode_id
            hov = self.hover_seg == mode_id
            if act:
                ui.box(surf, r, T.ACCENT, T.ACCENT_TEXT if glass.is_contrast() else None, r.h // 2)
                fg = T.ACCENT_TEXT
            elif hov:
                ui.box(surf, r, T.BUTTON_HI, None, r.h // 2)
                fg = T.TEXT
            else:
                fg = T.MUTED if not glass.is_contrast() else T.TEXT
            ui.text(surf, lbl, r.centerx, r.y + (r.h - sf.get_height()) // 2, fg, sf, r.w - 4, center=True)

    def draw(self, surf):
        w, h = self.win.w, self.win.h
        if (w, h) != self._layout_size:
            self._rebuild_layout(w, h)

        surf.fill(T.WIN_BG)
        self._draw_header(surf, w)

        # Liquid Glass keyboard deck tray
        dr = self._deck_rect
        deck_alpha = 245 if glass.is_contrast() else (165 if glass.is_dark() else 145)
        surf.blit(glass.panel(dr.w, dr.h, radius=12, alpha=deck_alpha, border=True), dr.topleft)

        # Fonts scaled to current key dimensions (cached by ui.font)
        char_px = max(10, min(20, int(min(self._key_h * 0.42, self._unit_w * 0.42))))
        mod_px = max(9, min(14, int(min(self._key_h * 0.31, self._unit_w * 0.29))))
        sub_px = max(8, min(10, int(self._key_h * 0.22)))
        char_f = ui.font(char_px, bold=False)
        mod_f = ui.font(mod_px, bold=True)
        sub_f = ui.font(sub_px, bold=False)

        mode = getattr(T, "mode", "claro")
        contrast = mode == "contraste"
        flash_on = self._flash_active and self._flash_key is not None

        for idx, (rect, spec) in enumerate(self._keys):
            is_tuple = isinstance(spec, tuple)
            kid = spec[1] if is_tuple else None
            is_toggle = kid in ("shift", "caps", "layer")
            toggle_on = (
                (kid == "shift" and self.shift)
                or (kid == "caps" and self.caps)
                or (kid == "layer" and self.layer == "sym")
            )
            if is_tuple:
                kind = "space" if kid == pygame.K_SPACE else "mod"
            else:
                kind = "char"

            is_press = (self.pressed == rect.topleft) or (flash_on and self._flash_key == rect.topleft)
            is_hover = idx == self.hover_idx

            if is_press:
                state = "press"
            elif toggle_on:
                state = "active_hover" if is_hover else "active"
            elif is_hover:
                state = "hover"
            else:
                state = "norm"

            surf.blit(_key_cap(rect.w, rect.h, self._key_rad, kind, state), rect.topleft)

            if is_toggle and rect.w >= 26 and rect.h >= 20:
                dot = _glow_dot(toggle_on, mode)
                dx = rect.right - max(6, min(9, rect.w // 9)) - 8
                dy = rect.y + max(5, min(8, rect.h // 5)) - 8 + (1 if is_press else 0)
                surf.blit(dot, (dx, dy))

            if state in ("active", "active_hover"):
                fg = T.ACCENT_TEXT
            elif is_press and contrast:
                fg = (0, 0, 0)
            else:
                fg = T.TEXT

            label = self._key_label(spec, rect.w)
            f = mod_f if is_tuple else char_f
            y_shift = 1 if is_press else 0

            sub = None if is_tuple else (self._sub_char(spec) if self._show_sub else None)
            if sub:
                sub_col = T.ACCENT_TEXT if state in ("active", "active_hover") else T.MUTED
                ui.text(surf, sub, rect.x + 5, rect.y + 2 + y_shift, sub_col, sub_f)
                ly = rect.y + (rect.h - f.get_height()) // 2 + 2 + y_shift
            else:
                ly = rect.y + (rect.h - f.get_height()) // 2 + y_shift

            ui.text(surf, label, rect.centerx, ly, fg, f, max(6, rect.w - 6), center=True)

        # Subtle Liquid Glass footer hint bar
        fy = h - self._footer_h
        pygame.draw.line(surf, T.DIVIDER, (0, fy), (w, fy))
        ff = ui.font(11)
        hint_l = "Clic para escribir  ·  F2: ?123/ABC  ·  Bloq Mayus: mayusculas fijas"
        hint_r = "Capa: " + ("Simbolos y acentos" if self.layer == "sym" else "Estandar QWERTY")
        rw = ui.width(hint_r, ff) if w >= 420 else 0
        ui.text(surf, hint_l, 12, fy + (self._footer_h - ff.get_height()) // 2,
                T.MUTED, ff, max(40, w - (rw + 32 if rw else 24)))
        if rw:
            ui.text(surf, hint_r, w - 12 - rw, fy + (self._footer_h - ff.get_height()) // 2, T.MUTED, ff)

    def _hit_key(self, pos):
        if not pos or not self._deck_rect.collidepoint(pos):
            return -1
        for idx, (rect, _) in enumerate(self._keys):
            if rect.collidepoint(pos):
                return idx
        return -1

    def _hit_seg(self, pos):
        if not pos or not self._seg_rect.collidepoint(pos):
            return None
        if self._seg_abc_rect.collidepoint(pos):
            return "abc"
        if self._seg_sym_rect.collidepoint(pos):
            return "sym"
        return None

    def _set_layer(self, layer):
        if layer != self.layer and layer in ("abc", "sym"):
            self.layer = layer
            self.hover_idx = -1
            self.pressed = None
            self._hold_spec = None
            self._rebuild_layout(self.win.w, self.win.h)
            _sfx_click()
            return True
        return False

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            changed = False
            hs = self._hit_seg(pos)
            if hs != self.hover_seg:
                self.hover_seg = hs
                changed = True
            hk = self._hit_key(pos)
            if hk != self.hover_idx:
                self.hover_idx = hk
                changed = True
            return changed

        if ev.type == pygame.MOUSEBUTTONUP:
            had = self.pressed is not None or self._hold_spec is not None
            self.pressed = None
            self._hold_spec = None
            return had

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_F2 or (ui.ctrl(ev) and k == pygame.K_l):
                return self._set_layer("sym" if self.layer == "abc" else "abc")
            if k == getattr(pygame, "K_CAPSLOCK", -1):
                self.caps = not self.caps
                _sfx_click()
                return True
            if k == pygame.K_ESCAPE and self.shift:
                self.shift = False
                return True
            return False

        if ev.type != pygame.MOUSEBUTTONDOWN or ev.button != 1 or pos is None:
            return False

        seg = self._hit_seg(pos)
        if seg is not None:
            return self._set_layer(seg)

        idx = self._hit_key(pos)
        if idx >= 0:
            rect, spec = self._keys[idx]
            self.pressed = rect.topleft
            self._flash_key = rect.topleft
            self._flash_until = time.ticks_ms() + 95
            self._flash_active = True
            self.press(spec)
            if isinstance(spec, tuple) and spec[1] in _REPEAT_KEYS:
                self._hold_spec = spec
                self._hold_next = time.ticks_ms() + 380
            else:
                self._hold_spec = None
            return True
        return False

    def press(self, spec, from_repeat=False):
        if not from_repeat:
            _sfx_click()

        if isinstance(spec, tuple):
            kid = spec[1]
            if kid == "shift":
                self.shift = not self.shift
                return
            if kid == "caps":
                self.caps = not self.caps
                return
            if kid == "layer":
                self.layer = "sym" if self.layer == "abc" else "abc"
                self.hover_idx = -1
                self._rebuild_layout(self.win.w, self.win.h)
                return
            key = kid
            text = {pygame.K_SPACE: " ", pygame.K_RETURN: "\r", pygame.K_TAB: "\t"}.get(kid, "")
            mod = pygame.KMOD_SHIFT if self.shift else 0
        else:
            text = self._resolve_char(spec)
            key = ord(text) if len(text) == 1 and ord(text) < 128 else 0
            mod = pygame.KMOD_SHIFT if text.isupper() else 0
            self.shift = False

        t = self.target()
        if t is None:
            return
        from desktop import wm
        if wm.wm is None:
            return
        ev = pygame.event.Event(pygame.KEYDOWN, key=key, unicode=text, mod=mod)
        wm.wm.send(t, ev)
