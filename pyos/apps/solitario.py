# pyos-app
# name: Solitario
# icon: solitario
# mode: window
#
# Klondike patience. Drag cards to move them; click the deck to turn one card;
# double-click a card to send it up to its pile. Build the four piles from
# the ace to the king of each suit.
import random
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

W, H = 72, 100                      # default card size
GAP = 14
SUITS = "♠♥♦♣"                      # spades, hearts, diamonds, clubs
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
TOP = 16
TABLE = TOP + H + 22
FELT = (30, 110, 70)

MAX_UNDO = 40
HUD_H = 40

# Normalized [-1..1] pip coordinates for ranks 2..10
_PIPS = {
    2: ((0.0, -0.76), (0.0, 0.76)),
    3: ((0.0, -0.76), (0.0, 0.0), (0.0, 0.76)),
    4: ((-0.54, -0.76), (0.54, -0.76), (-0.54, 0.76), (0.54, 0.76)),
    5: ((-0.54, -0.76), (0.54, -0.76), (0.0, 0.0), (-0.54, 0.76), (0.54, 0.76)),
    6: ((-0.54, -0.76), (0.54, -0.76), (-0.54, 0.0), (0.54, 0.0), (-0.54, 0.76), (0.54, 0.76)),
    7: ((-0.54, -0.76), (0.54, -0.76), (0.0, -0.38), (-0.54, 0.0), (0.54, 0.0), (-0.54, 0.76), (0.54, 0.76)),
    8: ((-0.54, -0.76), (0.54, -0.76), (0.0, -0.38), (-0.54, 0.0), (0.54, 0.0), (0.0, 0.38), (-0.54, 0.76), (0.54, 0.76)),
    9: ((-0.54, -0.80), (0.54, -0.80), (-0.54, -0.27), (0.54, -0.27), (0.0, 0.0),
        (-0.54, 0.27), (0.54, 0.27), (-0.54, 0.80), (0.54, 0.80)),
    10: ((-0.54, -0.80), (0.54, -0.80), (0.0, -0.53), (-0.54, -0.27), (0.54, -0.27),
         (-0.54, 0.27), (0.54, 0.27), (0.0, 0.53), (-0.54, 0.80), (0.54, 0.80)),
}


def red(card):
    return card[1] in (1, 2)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _shuffle(items):
    for i in range(len(items) - 1, 0, -1):
        j = random.randint(0, i)
        items[i], items[j] = items[j], items[i]


def _draw_suit(surf, suit, cx, cy, r, color, flip=False):
    """Draw a crisp vector suit glyph centered at (cx, cy) with radius r."""
    r = max(2, int(r))
    d = -1 if flip else 1
    if suit == 1:  # heart
        lr = max(2, int(round(r * 0.46)))
        lx = int(round(r * 0.44))
        ly = int(round(r * 0.30)) * d
        pygame.draw.circle(surf, color, (cx - lx, cy - ly), lr)
        pygame.draw.circle(surf, color, (cx + lx, cy - ly), lr)
        pts = [
            (cx - int(round(r * 0.88)), cy - int(round(r * 0.14)) * d),
            (cx + int(round(r * 0.88)), cy - int(round(r * 0.14)) * d),
            (cx, cy + int(round(r * 0.92)) * d),
        ]
        pygame.draw.polygon(surf, color, pts)
    elif suit == 2:  # diamond
        rx = max(2, int(round(r * 0.74)))
        pts = [(cx, cy - r), (cx + rx, cy), (cx, cy + r), (cx - rx, cy)]
        pygame.draw.polygon(surf, color, pts)
    elif suit == 0:  # spade
        lr = max(2, int(round(r * 0.44)))
        lx = int(round(r * 0.42))
        ly = int(round(r * 0.14)) * d
        pygame.draw.circle(surf, color, (cx - lx, cy + ly), lr)
        pygame.draw.circle(surf, color, (cx + lx, cy + ly), lr)
        top_pts = [
            (cx, cy - int(round(r * 0.96)) * d),
            (cx - int(round(r * 0.84)), cy + int(round(r * 0.04)) * d),
            (cx + int(round(r * 0.84)), cy + int(round(r * 0.04)) * d),
        ]
        pygame.draw.polygon(surf, color, top_pts)
        stem = [
            (cx, cy + int(round(r * 0.05)) * d),
            (cx - int(round(r * 0.32)), cy + int(round(r * 0.94)) * d),
            (cx + int(round(r * 0.32)), cy + int(round(r * 0.94)) * d),
        ]
        pygame.draw.polygon(surf, color, stem)
    else:  # club
        cr = max(2, int(round(r * 0.40)))
        pygame.draw.circle(surf, color, (cx, cy - int(round(r * 0.42)) * d), cr)
        pygame.draw.circle(surf, color, (cx - int(round(r * 0.46)), cy + int(round(r * 0.16)) * d), cr)
        pygame.draw.circle(surf, color, (cx + int(round(r * 0.46)), cy + int(round(r * 0.16)) * d), cr)
        pygame.draw.circle(surf, color, (cx, cy + int(round(r * 0.06)) * d), max(1, int(round(r * 0.24))))
        stem = [
            (cx, cy + int(round(r * 0.02)) * d),
            (cx - int(round(r * 0.30)), cy + int(round(r * 0.92)) * d),
            (cx + int(round(r * 0.30)), cy + int(round(r * 0.92)) * d),
        ]
        pygame.draw.polygon(surf, color, stem)


class App(Base):
    title = "Solitario"
    size = (648, 566)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self._bg_key = None
        self._bg_surf = None
        self._card_cache = {}
        self._card_cache_key = None
        self._shadow_cache = {}
        self.hover_btn = None
        self.down_btn = None
        self._btn_rects = {}
        self._win_btn_rect = None
        self._layout(win.w, win.h)
        self.deal()
        self.drag = None            # (cards, source, mouse dx, dy, x, y)
        self.last_click = (0, None)

    def _layout(self, w, h):
        w = max(320, int(w))
        h = max(280, int(h))
        self.w = w
        self.h = h
        self.hud_rect = pygame.Rect(10, 8, w - 20, HUD_H)
        top_area = self.hud_rect.bottom + 14

        gap = max(6, min(18, w // 46))
        cw = max(40, min(92, (w - 8 * gap) // 7))
        ch = int(round(cw * 1.38))
        # Ensure vertical space fits top row + tableau comfortably
        max_ch = max(56, int((h - top_area - 20) * 0.27))
        if ch > max_ch:
            ch = max_ch
            cw = max(40, int(round(ch / 1.38)))
            gap = max(6, min(18, (w - 7 * cw) // 8))

        self.cw = cw
        self.ch = ch
        self.gap = gap
        total_w = 7 * cw + 6 * gap
        self.margin_x = max(8, (w - total_w) // 2)
        self.top_y = top_area
        self.row_gap = max(12, min(24, ch // 5))
        self.table_y = self.top_y + ch + self.row_gap
        self.step_down = max(6, min(12, ch // 10))
        self.step_up = max(17, min(26, int(ch * 0.25)))
        self.card_rad = max(5, min(11, cw // 8))

    def resized(self, w, h):
        self.drag = None
        self._layout(w, h)

    def deal(self):
        cards = [(r, s) for s in range(4) for r in range(13)]
        _shuffle(cards)
        self.columns = []           # each: [(card, face_up)]
        for i in range(7):
            col = [(cards.pop(), False) for _ in range(i)]
            col.append((cards.pop(), True))
            self.columns.append(col)
        self.stock = cards
        self.waste = []
        self.piles = [[] for _ in range(4)]
        self.moves = 0
        self.score = 0
        self.waste_passes = 0
        self.won = False
        self.started = time.ticks_ms()
        self.timer_started = None
        self.win_elapsed = 0
        self._last_sec = -1
        self.undo_stack = []
        self.hint = None
        self.hint_at = 0
        self.auto_running = False
        self.auto_last_ms = 0
        self.auto_cycle_guard = 0
        self.win_anim_active = False
        self.win_cards = []
        self.win_trails = []
        self.win_launched = 0
        self.win_last_ms = 0
        self.win_spawn_ms = None
        self.drag = None

    # ---- where things are ----
    def stock_rect(self):
        return pygame.Rect(self.margin_x, self.top_y, self.cw, self.ch)

    def waste_rect(self):
        return pygame.Rect(self.margin_x + self.cw + self.gap, self.top_y, self.cw, self.ch)

    def pile_rect(self, i):
        return pygame.Rect(self.margin_x + (3 + i) * (self.cw + self.gap), self.top_y, self.cw, self.ch)

    def column_x(self, i):
        return self.margin_x + i * (self.cw + self.gap)

    def _col_steps(self, col):
        """Return y-offset list for every card in col, compressing gently if column gets very deep."""
        n = len(col)
        if n <= 1:
            return [self.table_y] * n
        steps = [self.step_up if col[j][1] else self.step_down for j in range(n - 1)]
        avail = max(40, self.h - 10 - self.ch - self.table_y)
        total = sum(steps)
        if total > avail and total > 0:
            scale = avail / float(total)
            steps = [max(4, int(s * scale)) for s in steps]
        ys = [self.table_y]
        y = self.table_y
        for s in steps:
            y += s
            ys.append(y)
        return ys

    def card_y(self, col, k):
        ys = self._col_steps(col)
        if 0 <= k < len(ys):
            return ys[k]
        return self.table_y

    # ---- state helpers ----
    def _touch_timer(self):
        if self.timer_started is None:
            self.timer_started = time.ticks_ms()

    def _snapshot(self):
        snap = (
            [list(c) for c in self.columns],
            list(self.stock),
            list(self.waste),
            [list(p) for p in self.piles],
            self.moves,
            self.score,
            self.waste_passes,
        )
        if len(self.undo_stack) >= MAX_UNDO:
            self.undo_stack.pop(0)
        self.undo_stack.append(snap)

    def undo(self):
        if not self.undo_stack or self.auto_running:
            return False
        cols, stock, waste, piles, moves, score, passes = self.undo_stack.pop()
        self.columns = cols
        self.stock = stock
        self.waste = waste
        self.piles = piles
        self.moves = moves
        self.score = score
        self.waste_passes = passes
        self.won = False
        self.win_anim_active = False
        self.win_cards = []
        self.win_trails = []
        self.drag = None
        self.hint = None
        _sfx("card")
        return True

    def _add_score(self, delta):
        self.score = max(0, self.score + delta)

    def _check_win(self):
        if not self.won and all(len(p) == 13 for p in self.piles):
            self.won = True
            self.auto_running = False
            now = time.ticks_ms()
            if self.timer_started is not None:
                self.win_elapsed = max(0, time.ticks_diff(now, self.timer_started))
            else:
                self.win_elapsed = 0
            self.win_anim_active = True
            self.win_cards = []
            self.win_trails = []
            self.win_launched = 0
            self.win_last_ms = now
            self.win_spawn_ms = None
            _sfx("point")

    # ---- cached surfaces ----
    def _bg(self):
        mode = getattr(T, "mode", "claro")
        key = (self.w, self.h, mode)
        if self._bg_key == key and self._bg_surf is not None:
            return self._bg_surf
        s = pygame.Surface((self.w, self.h))
        if mode == "contraste":
            s.fill((0, 0, 0))
            self._bg_key = key
            self._bg_surf = s
            return s

        if mode == "oscuro":
            top = (14, 56, 38)
            bot = (8, 34, 23)
            glow = (24, 82, 54)
        else:
            top = (28, 118, 74)
            bot = (16, 78, 48)
            glow = (42, 142, 90)

        for y in range(0, self.h, 2):
            t = y / float(max(1, self.h - 1))
            c = (
                int(top[0] + (bot[0] - top[0]) * t),
                int(top[1] + (bot[1] - top[1]) * t),
                int(top[2] + (bot[2] - top[2]) * t),
            )
            pygame.draw.rect(s, c, (0, y, self.w, 2))

        # Soft central felt radial glow
        ov = pygame.Surface((self.w, self.h), SRCALPHA)
        ov.fill((0, 0, 0, 0))
        cx, cy = self.w // 2, int(self.h * 0.48)
        rad = max(self.w, self.h) // 2
        for step, alpha in ((1.0, 14), (0.72, 18), (0.45, 22)):
            rr = max(10, int(rad * step))
            pygame.draw.circle(ov, glow + (alpha,), (cx, cy), rr)
        s.blit(ov, (0, 0))

        self._bg_key = key
        self._bg_surf = s
        return s

    def _card_shadow(self, lifted=False):
        mode = getattr(T, "mode", "claro")
        key = (self.cw, self.ch, self.card_rad, lifted, mode)
        s = self._shadow_cache.get(key)
        if s is not None:
            return s
        if len(self._shadow_cache) > 12:
            self._shadow_cache.clear()
        pad = 8 if lifted else 4
        s = pygame.Surface((self.cw + pad * 2, self.ch + pad * 2), SRCALPHA)
        s.fill((0, 0, 0, 0))
        if mode != "contraste":
            alpha = 68 if lifted else 48
            pygame.draw.rect(s, (0, 0, 0, alpha), (pad, pad, self.cw, self.ch), 0, self.card_rad)
            if lifted:
                pygame.draw.rect(s, (0, 0, 0, 28), (pad - 2, pad - 1, self.cw + 4, self.ch + 2), 0, self.card_rad + 1)
        self._shadow_cache[key] = s
        return s

    def _card_surface(self, card, face_up=True):
        mode = getattr(T, "mode", "claro")
        ck = (self.cw, self.ch, mode)
        if self._card_cache_key != ck:
            self._card_cache.clear()
            self._card_cache_key = ck

        key = ("back",) if not face_up else card
        surf = self._card_cache.get(key)
        if surf is not None:
            return surf

        cw, ch, rad = self.cw, self.ch, self.card_rad
        surf = pygame.Surface((cw, ch), SRCALPHA)
        surf.fill((0, 0, 0, 0))

        if not face_up:
            if mode == "contraste":
                base = (16, 44, 110)
                trim = (255, 255, 255)
                inner = (48, 96, 200)
                dot = (255, 255, 255)
            elif mode == "oscuro":
                base = (28, 64, 140)
                trim = (225, 234, 250)
                inner = (42, 86, 176)
                dot = (118, 162, 240)
            else:
                base = (36, 84, 176)
                trim = (248, 250, 255)
                inner = (54, 108, 208)
                dot = (132, 178, 250)
            pygame.draw.rect(surf, trim, (0, 0, cw, ch), 0, rad)
            inset = max(3, cw // 16)
            pygame.draw.rect(surf, base, (inset, inset, cw - 2 * inset, ch - 2 * inset), 0, max(3, rad - 2))
            inset2 = inset + max(3, cw // 18)
            if cw - 2 * inset2 > 8 and ch - 2 * inset2 > 8:
                pygame.draw.rect(surf, inner, (inset2, inset2, cw - 2 * inset2, ch - 2 * inset2), 1, max(2, rad - 4))
            # Clean geometric back motif
            cx, cy = cw // 2, ch // 2
            step_y = max(10, ch // 5)
            r_dot = max(3, cw // 14)
            for dy in (-step_y, 0, step_y):
                pygame.draw.circle(surf, dot, (cx, cy + dy), r_dot)
                pygame.draw.circle(surf, trim, (cx, cy + dy), max(1, r_dot // 2))
            self._card_cache[key] = surf
            return surf

        # Card face
        if mode == "contraste":
            bg = (255, 255, 255)
            border = (255, 255, 255)
            col = (210, 0, 0) if red(card) else (0, 0, 0)
            tint = (238, 238, 238)
        elif mode == "oscuro":
            bg = (242, 245, 250)
            border = (176, 184, 198)
            col = (210, 34, 48) if red(card) else (22, 26, 36)
            tint = (228, 234, 244)
        else:
            bg = (252, 253, 255)
            border = (196, 204, 218)
            col = (212, 34, 48) if red(card) else (22, 26, 36)
            tint = (238, 243, 252)

        pygame.draw.rect(surf, bg, (0, 0, cw, ch), 0, rad)
        pygame.draw.rect(surf, border, (0, 0, cw, ch), 1, rad)

        rank, suit = card
        r_label = RANKS[rank]
        # Top-left index: rank + mini suit side-by-side so stacked cards remain fully readable
        f_sz = max(10, min(16, int(cw * 0.21)))
        f_rank = ui.font(f_sz, bold=True)
        pad_x = max(4, cw // 14)
        pad_y = max(2, ch // 32)
        rw = ui.text(surf, r_label, pad_x, pad_y, col, f_rank)
        mini_r = max(3, int(f_sz * 0.36))
        _draw_suit(surf, suit, pad_x + rw + mini_r + 2, pad_y + f_rank.get_height() // 2, mini_r, col)

        # Subtle top-right mini suit on wider cards
        if cw >= 58:
            _draw_suit(surf, suit, cw - pad_x - mini_r, pad_y + f_rank.get_height() // 2, mini_r, col)

        # Center artwork
        art_top = pad_y + f_rank.get_height() + max(2, ch // 24)
        art_bot = ch - max(6, ch // 12)
        art_h = max(16, art_bot - art_top)
        art_w = max(16, cw - 2 * max(8, cw // 6))
        acx = cw // 2
        acy = art_top + art_h // 2

        if rank == 0:  # Ace
            _draw_suit(surf, suit, acx, acy, max(8, min(cw // 4, ch // 5)), col)
        elif rank >= 10:  # J, Q, K court frame
            fw = max(14, cw - 2 * max(7, cw // 7))
            fh = max(18, ch - 2 * (art_top - 2))
            fr = pygame.Rect((cw - fw) // 2, (ch - fh) // 2 + 2, fw, fh)
            pygame.draw.rect(surf, tint, fr, 0, max(3, rad - 3))
            gold = (196, 152, 52) if mode != "contraste" else col
            pygame.draw.rect(surf, gold, fr, 1, max(3, rad - 3))
            big_f = ui.font(max(14, min(28, int(cw * 0.36))), bold=True)
            ui.text(surf, r_label, acx, acy - big_f.get_height() // 2 - max(2, ch // 18), col, big_f, center=True)
            _draw_suit(surf, suit, acx, acy + max(6, ch // 10), max(4, cw // 10), col)
        elif cw >= 52:
            # Classic pips layout
            pip_r = max(3, min(6, cw // 13))
            hx = art_w // 2
            hy = art_h // 2
            for px, py in _PIPS[rank + 1]:
                sx = acx + int(round(px * hx))
                sy = acy + int(round(py * hy))
                _draw_suit(surf, suit, sx, sy, pip_r, col, flip=(py > 0.05))
        else:
            _draw_suit(surf, suit, acx, acy, max(6, cw // 5), col)

        self._card_cache[key] = surf
        return surf

    def draw_card(self, surf, card, x, y, face_up=True, lifted=False):
        sh = self._card_shadow(lifted)
        pad = 8 if lifted else 4
        dx = 3 if lifted else 2
        dy = 5 if lifted else 2
        surf.blit(sh, (x - pad + dx, y - pad + dy))
        surf.blit(self._card_surface(card, face_up), (x, y))

    # ---- HUD & slots drawing ----
    def _draw_hud(self, surf):
        hr = self.hud_rect
        surf.blit(glass.panel(hr.w, hr.h, radius=12, alpha=185), hr.topleft)

        mode = getattr(T, "mode", "claro")
        compact = self.w < 560
        can_undo = bool(self.undo_stack) and not self.auto_running
        can_auto = self.can_autocomplete()

        specs = [
            ("new", "Nueva" if compact else "Nueva partida", True, False),
            ("undo", "Desh." if compact else "Deshacer", can_undo, False),
            ("hint", "Pista", not self.won and not self.auto_running, False),
            ("auto", "Auto", can_auto, can_auto),
        ]

        f_btn = ui.font(12 if compact else 13, bold=True)
        bx = hr.x + 8
        by = hr.y + 6
        bh = hr.h - 12
        self._btn_rects = {}

        for bid, label, enabled, highlight in specs:
            bw = ui.width(label, f_btn) + (16 if compact else 22)
            r = pygame.Rect(bx, by, bw, bh)
            self._btn_rects[bid] = (r, enabled)
            hovered = (self.hover_btn == bid) and enabled
            pressed = (self.down_btn == bid) and enabled
            if highlight:
                fill = T.GREEN if mode != "contraste" else T.ACCENT
                if hovered:
                    fill = tuple(min(255, c + 18) for c in fill)
                border = None if mode != "contraste" else T.WIN_BORDER
                txt_col = T.ACCENT_TEXT
            elif not enabled:
                fill = T.BUTTON if mode == "contraste" else (
                    (46, 52, 64, 140) if mode == "oscuro" else (232, 238, 246, 150)
                )
                border = T.FIELD_BORDER
                txt_col = T.MUTED
            else:
                if pressed:
                    fill = T.SELECT
                elif hovered:
                    fill = T.BUTTON_HI
                else:
                    fill = T.BUTTON
                border = T.FIELD_BORDER
                txt_col = T.TEXT
            ui.box(surf, r, fill, border, 8)
            ui.text(surf, label, r.centerx, r.y + (r.h - f_btn.get_height()) // 2, txt_col, f_btn, center=True)
            bx += bw + 6

        # Right-side stats (Timer, Score, Moves)
        now = time.ticks_ms()
        if self.won:
            secs = self.win_elapsed // 1000
        elif self.timer_started is not None:
            secs = max(0, time.ticks_diff(now, self.timer_started) // 1000)
        else:
            secs = 0
        timer_str = "%02d:%02d" % (secs // 60, secs % 60)

        f_stat = ui.font(12 if compact else 13)
        f_mono = ui.font(12 if compact else 13, bold=True, mono=True)
        items = [
            (timer_str, f_mono, T.TEXT),
            ("Pts %d" % self.score if compact else "Puntos: %d" % self.score, f_stat, T.TEXT),
            ("Mov %d" % self.moves if compact else "Movs: %d" % self.moves, f_stat, T.MUTED),
        ]
        rx = hr.right - 10
        for txt, fnt, col in items:
            tw = ui.width(txt, fnt)
            if rx - tw < bx + 8:
                break
            ui.text(surf, txt, rx - tw, hr.y + (hr.h - fnt.get_height()) // 2, col, fnt)
            rx -= tw + (10 if compact else 14)

    def _draw_slot(self, surf, rect, kind=None, suit_idx=0):
        mode = getattr(T, "mode", "claro")
        if mode == "contraste":
            fill = (0, 0, 0)
            border = (255, 255, 255)
            ink = (255, 255, 255)
        elif mode == "oscuro":
            fill = (8, 30, 20, 120)
            border = (48, 108, 76, 150)
            ink = (70, 136, 98)
        else:
            fill = (14, 62, 38, 110)
            border = (86, 166, 120, 160)
            ink = (96, 178, 130)
        ui.box(surf, rect, fill, border, self.card_rad)
        if kind == "stock":
            # Crisp circular refresh arrow
            cr = max(8, min(14, self.cw // 5))
            pygame.draw.circle(surf, ink, rect.center, cr, 2)
            # Small gap + arrowhead
            ax = rect.centerx + cr - 1
            ay = rect.centery - 2
            pygame.draw.polygon(surf, ink, [(ax - 4, ay - 3), (ax + 4, ay - 3), (ax, ay + 4)])
        elif kind == "pile":
            _draw_suit(surf, suit_idx, rect.centerx, rect.centery, max(8, min(16, self.cw // 4)), ink)
        elif kind == "col":
            f = ui.font(max(13, min(20, self.cw // 4)), bold=True)
            ui.text(surf, "K", rect.centerx, rect.centery - f.get_height() // 2, ink, f, center=True)

    def _draw_highlight(self, surf, rect, color=(255, 214, 70)):
        r = rect.inflate(6, 6)
        ui.box(surf, r, None, color, self.card_rad + 2)
        ui.box(surf, rect.inflate(2, 2), None, color, self.card_rad + 1)

    def draw(self, surf):
        surf.blit(self._bg(), (0, 0))
        self._draw_hud(surf)

        # Stock
        s = self.stock_rect()
        if self.stock:
            if len(self.stock) > 10:
                self.draw_card(surf, None, s.x - 2, s.y - 2, False)
            self.draw_card(surf, None, s.x, s.y, False)
        else:
            self._draw_slot(surf, s, "stock")

        # Waste
        w = self.waste_rect()
        self._draw_slot(surf, w)
        if self.waste and not (self.drag and self.drag[1] == ("waste",)):
            self.draw_card(surf, self.waste[-1], w.x, w.y)
        elif len(self.waste) > 1 and self.drag and self.drag[1] == ("waste",):
            self.draw_card(surf, self.waste[-2], w.x, w.y)

        # Foundations
        for i in range(4):
            p = self.pile_rect(i)
            self._draw_slot(surf, p, "pile", i)
            pile = self.piles[i]
            if self.drag and self.drag[1] == ("pile", i):
                pile = pile[:-1]
            if pile:
                self.draw_card(surf, pile[-1], p.x, p.y)

        # Tableau columns
        for i, col in enumerate(self.columns):
            x = self.column_x(i)
            self._draw_slot(surf, pygame.Rect(x, self.table_y, self.cw, self.ch), "col")
            hide_from = len(col)
            if self.drag and self.drag[1][0] == "column" and self.drag[1][1] == i:
                hide_from = self.drag[1][2]
            ys = self._col_steps(col)
            for k in range(hide_from):
                card, up = col[k]
                self.draw_card(surf, card, x, ys[k], up)

        # Hint highlight (subtle gold glow)
        if self.hint is not None:
            now = time.ticks_ms()
            if time.ticks_diff(now, self.hint_at) < 2200:
                self._draw_hint(surf)
            else:
                self.hint = None

        # Dragged stack (lifted drop shadow)
        if self.drag:
            cards, _, dx, dy, mx, my = self.drag
            for k, card in enumerate(cards):
                self.draw_card(surf, card, mx - dx, my - dy + self.step_up * k, True, lifted=True)

        # Win celebration cascade + Liquid Glass modal
        if self.won:
            for card, tx, ty in self.win_trails:
                surf.blit(self._card_surface(card, True), (int(tx), int(ty)))
            for fc in self.win_cards:
                self.draw_card(surf, fc[0], int(fc[1]), int(fc[2]), True, lifted=True)
            self._draw_win_modal(surf)

    def _draw_hint(self, surf):
        h = self.hint
        hi_col = (255, 220, 70) if getattr(T, "mode", "claro") != "contraste" else (255, 255, 0)
        if h[0] == "stock":
            self._draw_highlight(surf, self.stock_rect(), hi_col)
            return
        src, dst = h[0], h[1]
        if src[0] == "waste":
            self._draw_highlight(surf, self.waste_rect(), hi_col)
        elif src[0] == "column":
            _, ci, ck = src
            col = self.columns[ci]
            if ck < len(col):
                y0 = self.card_y(col, ck)
                y1 = self.card_y(col, len(col) - 1) + self.ch
                self._draw_highlight(surf, pygame.Rect(self.column_x(ci), y0, self.cw, y1 - y0), hi_col)
        if dst[0] == "pile":
            self._draw_highlight(surf, self.pile_rect(dst[1]), hi_col)
        elif dst[0] == "column":
            di = dst[1]
            col = self.columns[di]
            dy = self.card_y(col, len(col) - 1) if col else self.table_y
            self._draw_highlight(surf, pygame.Rect(self.column_x(di), dy, self.cw, self.ch), hi_col)

    def _draw_win_modal(self, surf):
        mw = min(350, self.w - 36)
        mh = 152
        mx = (self.w - mw) // 2
        my = max(self.hud_rect.bottom + 20, (self.h - mh) // 2)
        surf.blit(glass.panel(mw, mh, radius=18, alpha=220), (mx, my))

        f_title = ui.font(24, bold=True)
        f_sub = ui.font(13)
        f_btn = ui.font(13, bold=True)
        mode = getattr(T, "mode", "claro")
        title_col = T.GREEN if mode != "contraste" else T.TEXT

        ui.text(surf, "¡Ganaste!", mx + mw // 2, my + 20, title_col, f_title, center=True)
        secs = self.win_elapsed // 1000
        stats = "Movs: %d  •  Puntos: %d  •  %02d:%02d" % (self.moves, self.score, secs // 60, secs % 60)
        ui.text(surf, stats, mx + mw // 2, my + 60, T.MUTED, f_sub, max_w=mw - 24, center=True)

        bw, bh = 160, 34
        br = pygame.Rect(mx + (mw - bw) // 2, my + mh - 50, bw, bh)
        self._win_btn_rect = br
        fill = T.ACCENT
        if self.hover_btn == "win_new":
            fill = tuple(min(255, c + 18) for c in fill)
        ui.box(surf, br, fill, T.WIN_BORDER if mode == "contraste" else None, 10)
        ui.text(surf, "Jugar otra vez", br.centerx, br.y + (br.h - f_btn.get_height()) // 2,
                T.ACCENT_TEXT, f_btn, center=True)

    # ---- rules ----
    def fits_pile(self, card, i):
        pile = self.piles[i]
        return card[1] == i and card[0] == (pile[-1][0] + 1 if pile else 0)

    def fits_column(self, card, i):
        col = self.columns[i]
        if not col:
            return card[0] == 12                         # only a king on an empty column
        top, up = col[-1]
        return up and top[0] == card[0] + 1 and red(top) != red(card)

    def take(self, source, count):
        if source[0] == "waste":
            return [self.waste.pop()]
        if source[0] == "pile":
            return [self.piles[source[1]].pop()]
        col = self.columns[source[1]]
        cards = [c for c, _ in col[source[2]:]]
        del col[source[2]:]
        if col and not col[-1][1]:
            col[-1] = (col[-1][0], True)                 # turn the card that is left on top
            self._add_score(5)
        return cards

    def auto_pile(self, card, source):
        if self.won:
            return False
        for i in range(4):
            if self.fits_pile(card, i):
                self._snapshot()
                self._touch_timer()
                self.take(source, 1)
                self.piles[i].append(card)
                self.moves += 1
                self._add_score(10)
                self.hint = None
                _sfx("point")
                self._check_win()
                return True
        return False

    # ---- hint & auto-complete ----
    def find_hint(self):
        # 1. Playable top cards to foundations
        if self.waste:
            for i in range(4):
                if self.fits_pile(self.waste[-1], i):
                    return (("waste",), ("pile", i))
        for ci, col in enumerate(self.columns):
            if col and col[-1][1]:
                for i in range(4):
                    if self.fits_pile(col[-1][0], i):
                        return (("column", ci, len(col) - 1), ("pile", i))

        # 2. Constructive tableau -> tableau moves (first face-up card in column)
        for ci, col in enumerate(self.columns):
            first_up = -1
            for k, (_, up) in enumerate(col):
                if up:
                    first_up = k
                    break
            if first_up < 0:
                continue
            card = col[first_up][0]
            for di in range(7):
                if di == ci:
                    continue
                if self.fits_column(card, di):
                    # Avoid pointless King bounce from an empty-underneath column to empty column
                    if first_up == 0 and not self.columns[di]:
                        continue
                    return (("column", ci, first_up), ("column", di))

        # 3. Waste -> tableau
        if self.waste:
            for di in range(7):
                if self.fits_column(self.waste[-1], di):
                    return (("waste",), ("column", di))

        # 4. Stock / recycle
        if self.stock or self.waste:
            return ("stock",)
        return None

    def trigger_hint(self):
        if self.won or self.auto_running:
            return False
        self.hint = self.find_hint()
        self.hint_at = time.ticks_ms()
        _sfx("menu" if self.hint else "error")
        return True

    def can_autocomplete(self):
        if self.won or self.auto_running:
            return False
        if not (any(self.columns) or self.waste or self.stock):
            return False
        return all(up for col in self.columns for _, up in col)

    def start_autocomplete(self):
        if not self.can_autocomplete():
            return False
        self._snapshot()
        self._touch_timer()
        self.drag = None
        self.hint = None
        self.auto_running = True
        self.auto_cycle_guard = 0
        self._step_autocomplete(time.ticks_ms())
        return True

    def _step_autocomplete(self, now_ms):
        self.auto_last_ms = now_ms
        # Pick lowest-rank playable card across tableau tops and waste
        best = None
        if self.waste:
            c = self.waste[-1]
            for i in range(4):
                if self.fits_pile(c, i):
                    best = (c[0], ("waste",), c, i)
                    break
        for ci, col in enumerate(self.columns):
            if col and col[-1][1]:
                c = col[-1][0]
                for i in range(4):
                    if self.fits_pile(c, i):
                        if best is None or c[0] < best[0]:
                            best = (c[0], ("column", ci, len(col) - 1), c, i)
                        break
        if best is not None:
            _, src, c, pi = best
            self.take(src, 1)
            self.piles[pi].append(c)
            self.moves += 1
            self._add_score(10)
            self.auto_cycle_guard = 0
            _sfx("point")
            self._check_win()
            return True

        # If cards remain in stock/waste, advance stock once (bounded guard prevents loops)
        max_cycle = len(self.stock) + len(self.waste) + 2
        if (self.stock or self.waste) and self.auto_cycle_guard < max_cycle:
            self._cycle_stock(record_undo=False)
            self.auto_cycle_guard += 1
            return True

        self.auto_running = False
        return True

    def _cycle_stock(self, record_undo=True):
        if record_undo:
            self._snapshot()
        self._touch_timer()
        if self.stock:
            self.waste.append(self.stock.pop())
        elif self.waste:
            self.stock = list(reversed(self.waste))
            self.waste = []
            self.waste_passes += 1
            if self.waste_passes > 1:
                self._add_score(-20)
        self.moves += 1
        self.hint = None
        _sfx("card")

    # ---- tick / animations ----
    def tick(self, now_ms):
        dirty = False

        if self.auto_running:
            if time.ticks_diff(now_ms, self.auto_last_ms) >= 75:
                self._step_autocomplete(now_ms)
                dirty = True

        if self.won and self.win_anim_active:
            if time.ticks_diff(now_ms, self.win_last_ms) >= 18:
                self.win_last_ms = now_ms
                self._step_win_anim(now_ms)
                dirty = True

        if self.hint is not None and time.ticks_diff(now_ms, self.hint_at) >= 2200:
            self.hint = None
            dirty = True

        if not self.won and self.timer_started is not None:
            sec = max(0, time.ticks_diff(now_ms, self.timer_started) // 1000)
            if sec != self._last_sec:
                self._last_sec = sec
                dirty = True

        return dirty

    def _step_win_anim(self, now_ms):
        if (self.win_launched < 28 and len(self.win_cards) < 5
                and (self.win_spawn_ms is None or time.ticks_diff(now_ms, self.win_spawn_ms) >= 140)):
            pi = self.win_launched % 4
            rank = 12 - (self.win_launched // 4)
            if 0 <= rank < 13:
                p = self.pile_rect(pi)
                vx = random.choice((-7.5, -5.8, 5.8, 7.5)) + random.randint(-1, 1) * 0.5
                vy = -random.randint(2, 6) * 0.7
                self.win_cards.append([(rank, pi), float(p.x), float(p.y), vx, vy])
            self.win_launched += 1
            self.win_spawn_ms = now_ms

        alive = []
        floor_y = float(self.h - self.ch)
        for fc in self.win_cards:
            card, x, y, vx, vy = fc
            if len(self.win_trails) >= 48:
                self.win_trails.pop(0)
            self.win_trails.append((card, x, y))
            vy += 0.85
            x += vx
            y += vy
            if y >= floor_y:
                y = floor_y
                vy = -abs(vy) * 0.80
                if abs(vy) < 2.5:
                    vy = -4.5
            if -self.cw <= x <= self.w + self.cw:
                alive.append([card, x, y, vx, vy])
        self.win_cards = alive
        if self.win_launched >= 28 and not self.win_cards:
            self.win_anim_active = False

    # ---- picking & events ----
    def pick(self, pos):
        """(cards, source, card x, card y) under the mouse, or None."""
        if self.waste and self.waste_rect().collidepoint(pos):
            r = self.waste_rect()
            return [self.waste[-1]], ("waste",), r.x, r.y
        for i in range(4):
            if self.piles[i] and self.pile_rect(i).collidepoint(pos):
                r = self.pile_rect(i)
                return [self.piles[i][-1]], ("pile", i), r.x, r.y
        for i, col in enumerate(self.columns):
            x = self.column_x(i)
            if not x <= pos[0] < x + self.cw:
                continue
            ys = self._col_steps(col)
            for k in range(len(col) - 1, -1, -1):
                y = ys[k]
                if y <= pos[1] < y + self.ch and col[k][1]:
                    return [c for c, _ in col[k:]], ("column", i, k), x, y
        return None

    def _hit_button(self, pos):
        if self.won and self._win_btn_rect and self._win_btn_rect.collidepoint(pos):
            return "win_new"
        for bid, (r, enabled) in self._btn_rects.items():
            if r.collidepoint(pos):
                return bid if enabled else None
        return None

    def _run_button(self, bid):
        if bid in ("new", "win_new"):
            self.deal()
            _sfx("card")
            return True
        if bid == "undo":
            return self.undo()
        if bid == "hint":
            return self.trigger_hint()
        if bid == "auto":
            return self.start_autocomplete()
        return False

    def _best_drop_target(self, cards, source, drop):
        """Find best overlapping valid pile or column for drop rect."""
        if len(cards) == 1:
            best_pile = None
            best_area = 0
            for i in range(4):
                pr = self.pile_rect(i)
                if drop.colliderect(pr) and self.fits_pile(cards[0], i):
                    inter = drop.clip(pr)
                    area = inter.w * inter.h
                    if area > best_area:
                        best_area = area
                        best_pile = i
            if best_pile is not None:
                return ("pile", best_pile)

        best_col = None
        best_area = 0
        for i, col in enumerate(self.columns):
            if source[0] == "column" and source[1] == i:
                continue
            if not self.fits_column(cards[0], i):
                continue
            x = self.column_x(i)
            last_y = self.card_y(col, len(col) - 1) if col else self.table_y
            target_r = pygame.Rect(x, self.table_y, self.cw, last_y + self.ch - self.table_y)
            if drop.colliderect(target_r):
                inter = drop.clip(target_r)
                area = inter.w * inter.h
                if area > best_area:
                    best_area = area
                    best_col = i
        if best_col is not None:
            return ("column", best_col)
        return None

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            ctrl = ui.ctrl(ev)
            if k == pygame.K_F2 or (ctrl and k == pygame.K_n):
                self.deal()
                _sfx("card")
                return True
            if self.won:
                if k in (pygame.K_RETURN, pygame.K_SPACE):
                    self.deal()
                    _sfx("card")
                    return True
                return False
            if (ctrl and k == pygame.K_z) or k == pygame.K_u:
                return self.undo()
            if k == pygame.K_h:
                return self.trigger_hint()
            if k == pygame.K_a:
                return self.start_autocomplete()
            if k in (pygame.K_SPACE, pygame.K_d) and not self.auto_running:
                if self.stock or self.waste:
                    self._cycle_stock()
                    return True
            return False

        if pos is None:
            return False

        if ev.type == pygame.MOUSEMOTION:
            if self.drag:
                cards, source, dx, dy, _, _ = self.drag
                self.drag = (cards, source, dx, dy, pos[0], pos[1])
                return True
            hb = self._hit_button(pos)
            if hb != self.hover_btn:
                self.hover_btn = hb
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            hb = self._hit_button(pos)
            if hb is not None:
                self.down_btn = hb
                return True
            if self.won or self.auto_running:
                return False

            if self.stock_rect().collidepoint(pos):
                if self.stock or self.waste:
                    self._cycle_stock()
                return True

            got = self.pick(pos)
            if got is None:
                return False
            cards, source, x, y = got
            now = time.ticks_ms()
            if (self.last_click[1] == source
                    and time.ticks_diff(now, self.last_click[0]) < 450
                    and len(cards) == 1):
                self.last_click = (0, None)
                if self.auto_pile(cards[0], source):
                    return True
            self.last_click = (now, source)
            self.drag = (cards, source, pos[0] - x, pos[1] - y, pos[0], pos[1])
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
            if self.won or self.auto_running:
                return False
            got = self.pick(pos)
            if got is not None:
                cards, source, _, _ = got
                if len(cards) == 1:
                    return self.auto_pile(cards[0], source)
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self.down_btn is not None:
                bid = self.down_btn
                self.down_btn = None
                if self._hit_button(pos) == bid:
                    return self._run_button(bid)
                return True

            if self.drag:
                cards, source, dx, dy, mx, my = self.drag
                self.drag = None
                drop = pygame.Rect(mx - dx, my - dy, self.cw, self.ch)
                target = self._best_drop_target(cards, source, drop)
                if target is not None:
                    self._snapshot()
                    self._touch_timer()
                    if target[0] == "pile":
                        self.take(source, 1)
                        self.piles[target[1]].append(cards[0])
                        self.moves += 1
                        if source[0] != "pile":
                            self._add_score(10)
                        self.hint = None
                        _sfx("point")
                        self._check_win()
                        return True
                    if target[0] == "column":
                        moved = self.take(source, len(cards))
                        self.columns[target[1]].extend((c, True) for c in moved)
                        self.moves += 1
                        if source[0] == "waste":
                            self._add_score(5)
                        elif source[0] == "pile":
                            self._add_score(-15)
                        self.hint = None
                        _sfx("card")
                        return True
                return True
        return False
