# Falling blocks puzzle game for SnakeyOS (Liquid Glass arcade UI).
import os
import random
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App

BEST_PATH = "/disk/etc/blocks_best.txt"

# 7 standard tetrominoes: each has 4 rotation states in local (x, y) coordinates.
SHAPES = (
    # 0: I
    (
        ((0, 0), (1, 0), (2, 0), (3, 0)),
        ((2, -1), (2, 0), (2, 1), (2, 2)),
        ((0, 1), (1, 1), (2, 1), (3, 1)),
        ((1, -1), (1, 0), (1, 1), (1, 2)),
    ),
    # 1: O
    (
        ((0, 0), (1, 0), (0, 1), (1, 1)),
        ((0, 0), (1, 0), (0, 1), (1, 1)),
        ((0, 0), (1, 0), (0, 1), (1, 1)),
        ((0, 0), (1, 0), (0, 1), (1, 1)),
    ),
    # 2: T
    (
        ((1, 0), (0, 1), (1, 1), (2, 1)),
        ((1, 0), (1, 1), (2, 1), (1, 2)),
        ((0, 1), (1, 1), (2, 1), (1, 2)),
        ((1, 0), (0, 1), (1, 1), (1, 2)),
    ),
    # 3: J
    (
        ((0, 0), (0, 1), (1, 1), (2, 1)),
        ((1, 0), (2, 0), (1, 1), (1, 2)),
        ((0, 1), (1, 1), (2, 1), (2, 2)),
        ((1, 0), (1, 1), (0, 2), (1, 2)),
    ),
    # 4: L
    (
        ((2, 0), (0, 1), (1, 1), (2, 1)),
        ((1, 0), (1, 1), (1, 2), (2, 2)),
        ((0, 1), (1, 1), (2, 1), (0, 2)),
        ((0, 0), (1, 0), (1, 1), (1, 2)),
    ),
    # 5: S
    (
        ((1, 0), (2, 0), (0, 1), (1, 1)),
        ((1, 0), (1, 1), (2, 1), (2, 2)),
        ((1, 1), (2, 1), (0, 2), (1, 2)),
        ((0, 0), (0, 1), (1, 1), (1, 2)),
    ),
    # 6: Z
    (
        ((0, 0), (1, 0), (1, 1), (2, 1)),
        ((2, 0), (1, 1), (2, 1), (1, 2)),
        ((0, 1), (1, 1), (1, 2), (2, 2)),
        ((1, 0), (0, 1), (1, 1), (0, 2)),
    ),
)

PIECES = [list(s[0]) for s in SHAPES]
COLORS = (
    (56, 200, 240),   # I - cyan
    (246, 204, 52),   # O - gold
    (168, 88, 232),   # T - violet
    (64, 120, 240),   # J - blue
    (244, 146, 46),   # L - orange
    (68, 206, 104),   # S - green
    (236, 74, 82),    # Z - coral red
)
_COLOR_INDEX = {col: idx for idx, col in enumerate(COLORS)}

# Normalized preview shapes (0-based min x/y) and bounding sizes for preview cards.
_PREVIEW = []
for _shape in SHAPES:
    _pts = _shape[0]
    _mx = min(x for x, _ in _pts)
    _my = min(y for _, y in _pts)
    _norm = tuple((x - _mx, y - _my) for x, y in _pts)
    _pw = max(x for x, _ in _norm) + 1
    _ph = max(y for _, y in _norm) + 1
    _PREVIEW.append((_norm, _pw, _ph))
_PREVIEW = tuple(_PREVIEW)

# SRS-like clockwise wall-kick tables (screen Y-down coordinates).
_KICKS_JLSTZ = (
    ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)),   # 0 -> 1
    ((0, 0), (1, 0), (1, 1), (0, -2), (1, -2)),     # 1 -> 2
    ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)),      # 2 -> 3
    ((0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)),  # 3 -> 0
)
_KICKS_I = (
    ((0, 0), (-2, 0), (1, 0), (-2, 1), (1, -2)),    # 0 -> 1
    ((0, 0), (-1, 0), (2, 0), (-1, -2), (2, 1)),    # 1 -> 2
    ((0, 0), (2, 0), (-1, 0), (2, -1), (-1, 2)),    # 2 -> 3
    ((0, 0), (1, 0), (-2, 0), (1, 2), (-2, -1)),    # 3 -> 0
)
_LINE_SCORES = (0, 100, 300, 500, 800)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _clamp(v):
    return 0 if v < 0 else (255 if v > 255 else int(v))


def _make_tile(size, color, alpha=255, ghost=False, contrast=False):
    s = pygame.Surface((size, size), SRCALPHA)
    s.fill((0, 0, 0, 0))
    r, g, b = color
    rad = max(2, size // 5)
    if ghost:
        fill_a = 56 if contrast else 36
        rim_a = 220 if contrast else 160
        pygame.draw.rect(s, (r, g, b, fill_a), (0, 0, size, size), 0, rad)
        pygame.draw.rect(s, (255, 255, 255, rim_a) if contrast else (r, g, b, rim_a), (0, 0, size, size), 1, rad)
        return s

    pygame.draw.rect(s, (r, g, b, alpha), (0, 0, size, size), 0, rad)
    if size >= 8:
        hi = (_clamp(r + 58), _clamp(g + 58), _clamp(b + 58), min(alpha, 150))
        lo = (_clamp(r - 56), _clamp(g - 56), _clamp(b - 56), min(alpha, 130))
        sh_h = max(2, size // 4)
        pygame.draw.rect(s, hi, (2, 1, size - 4, sh_h), 0, max(1, rad - 1))
        pygame.draw.rect(s, lo, (2, size - sh_h, size - 4, sh_h - 1), 0, max(1, rad - 1))
    rim = (255, 255, 255, min(alpha, 210 if contrast else 85))
    pygame.draw.rect(s, rim, (0, 0, size, size), 1, rad)
    return s


class Blocks(App):
    title = "Bloques"
    size = (390, 452)
    resizable = True
    W, H, C = 10, 20, 21

    def __init__(self, win):
        App.__init__(self, win)
        self._cache_key = None
        self._bg_surf = None
        self._tiles = ()
        self._ghost_tiles = ()
        self._mini_tiles = ()
        self._dim_tiles = ()
        self._veil_surf = None
        self._modal_surf = None
        self._layout = {}
        self.best = self._load_best()
        self._best_dirty = False
        self.new_best = False
        self.reset()

    def _load_best(self):
        try:
            with open(BEST_PATH, "r") as f:
                return max(0, int(f.read().strip()))
        except Exception:
            return 0

    def _save_best(self):
        try:
            os.mkdir("/disk/etc")
        except OSError:
            pass
        try:
            with open(BEST_PATH, "w") as f:
                f.write(str(self.best))
        except OSError:
            pass

    def _refill_bag(self):
        bag = [0, 1, 2, 3, 4, 5, 6]
        for i in range(len(bag) - 1, 0, -1):
            j = random.randrange(i + 1)
            bag[i], bag[j] = bag[j], bag[i]
        self._bag = bag

    def _pop_bag(self):
        if not self._bag:
            self._refill_bag()
        return self._bag.pop()

    def reset(self):
        if self._best_dirty:
            self._save_best()
            self._best_dirty = False
        self.grid = [[None] * self.W for _ in range(self.H)]
        self.score = 0
        self.lines = 0
        self.level = 1
        self.over = False
        self.paused = False
        self.new_best = False
        self.hold_idx = None
        self.hold_used = False
        self._bag = []
        self.next_idx = self._pop_bag()
        self.step_ms = 620
        self.last_t = time.ticks_ms()
        self.spawn()

    def _spawn_piece(self, idx):
        self.piece_idx = idx
        self.rot_idx = 0
        self.cells = list(SHAPES[idx][0])
        self.color = COLORS[idx]
        self.px = 4 if idx == 1 else 3
        self.py = 0
        if not self.fits(self.cells, self.px, self.py):
            self.over = True
            if self._best_dirty:
                self._save_best()
                self._best_dirty = False
            _sfx("gameover")

    def spawn(self):
        idx = self.next_idx
        self.next_idx = self._pop_bag()
        self._spawn_piece(idx)

    def fits(self, cells, px, py):
        for x, y in cells:
            gx, gy = px + x, py + y
            if gx < 0 or gx >= self.W or gy >= self.H or (gy >= 0 and self.grid[gy][gx]):
                return False
        return True

    def _add_score(self, pts):
        if pts <= 0:
            return
        self.score += pts
        if self.score > self.best:
            self.best = self.score
            self.new_best = True
            self._best_dirty = True

    def _update_speed(self):
        self.level = 1 + self.lines // 10
        self.step_ms = max(90, 620 - (self.level - 1) * 55)

    def _ghost_y(self):
        gy = self.py
        while self.fits(self.cells, self.px, gy + 1):
            gy += 1
        return gy

    def lock(self):
        for x, y in self.cells:
            if self.py + y >= 0:
                self.grid[self.py + y][self.px + x] = self.color
        full = [r for r in range(self.H) if all(self.grid[r])]
        if full:
            for r in full:
                del self.grid[r]
                self.grid.insert(0, [None] * self.W)
            cleared = len(full)
            self.lines += cleared
            self._update_speed()
            pts = _LINE_SCORES[cleared if cleared < 5 else 4] * self.level
            self._add_score(pts)
            _sfx("point")
        if self._best_dirty:
            self._save_best()
            self._best_dirty = False
        self.hold_used = False
        self.spawn()

    def tick(self, now):
        if self.over or self.paused:
            return False
        if time.ticks_diff(now, self.last_t) < self.step_ms:
            return False
        self.last_t = now
        if self.fits(self.cells, self.px, self.py + 1):
            self.py += 1
        else:
            self.lock()
        return True

    def rotate(self, direction=1):
        if self.piece_idx == 1:
            return False
        old_r = self.rot_idx
        new_r = (old_r + direction) % 4
        rot = SHAPES[self.piece_idx][new_r]
        table = _KICKS_I if self.piece_idx == 0 else _KICKS_JLSTZ
        if direction > 0:
            kicks = table[old_r]
        else:
            kicks = tuple((-dx, -dy) for dx, dy in table[new_r])
        for dx, dy in kicks:
            if self.fits(rot, self.px + dx, self.py + dy):
                self.rot_idx = new_r
                self.cells = list(rot)
                self.px += dx
                self.py += dy
                return True
        return False

    def hold(self):
        if self.hold_used:
            return False
        cur = self.piece_idx
        if self.hold_idx is None:
            self.hold_idx = cur
            self.spawn()
        else:
            swap = self.hold_idx
            self.hold_idx = cur
            self._spawn_piece(swap)
        self.hold_used = True
        return True

    def resized(self, w, h):
        self._cache_key = None

    def close(self):
        if self._best_dirty:
            self._save_best()
            self._best_dirty = False
        return True

    def _compute_layout(self, w, h):
        pad = 14
        gap = 12
        panel_w = max(122, min(168, int(w * 0.36)))
        bw_avail = max(120, w - 2 * pad - gap - panel_w)
        bh_avail = max(200, h - 2 * pad)
        c = max(10, min(bw_avail // self.W, bh_avail // self.H))
        self.C = c
        board_w = self.W * c
        board_h = self.H * c
        total_w = board_w + gap + panel_w
        ox = max(pad, (w - total_w) // 2)
        oy = max(pad, (h - board_h) // 2)
        sx = ox + board_w + gap
        mc = max(8, min(14, (panel_w - 28) // 5))

        if board_h >= 370:
            next_h = 80
            hold_h = 80
            stat_h = 48
            gap_y = 6
            next_r = (sx, oy, panel_w, next_h)
            hold_r = (sx, oy + next_h + gap_y, panel_w, hold_h)
            y0 = oy + next_h + hold_h + gap_y * 2
            score_r = (sx, y0, panel_w, stat_h)
            best_r = (sx, y0 + stat_h + gap_y, panel_w, stat_h)
            y1 = y0 + (stat_h + gap_y) * 2
            hw = (panel_w - 8) // 2
            lines_r = (sx, y1, hw, stat_h)
            level_r = (sx + hw + 8, y1, panel_w - hw - 8, stat_h)
            hy = y1 + stat_h + gap_y
            help_r = (sx, hy, panel_w, oy + board_h - hy) if (oy + board_h - hy) >= 48 else None
        else:
            next_h = max(56, int(board_h * 0.22))
            hold_h = next_h
            stat_h = max(36, (board_h - next_h - hold_h - 24) // 3)
            gap_y = 5
            next_r = (sx, oy, panel_w, next_h)
            hold_r = (sx, oy + next_h + gap_y, panel_w, hold_h)
            y0 = oy + next_h + hold_h + gap_y * 2
            score_r = (sx, y0, panel_w, stat_h)
            best_r = (sx, y0 + stat_h + gap_y, panel_w, stat_h)
            y1 = y0 + (stat_h + gap_y) * 2
            hw = (panel_w - 6) // 2
            lines_r = (sx, y1, hw, stat_h)
            level_r = (sx + hw + 6, y1, panel_w - hw - 6, stat_h)
            help_r = None

        return {
            "w": w, "h": h, "c": c, "mc": mc,
            "ox": ox, "oy": oy, "bw": board_w, "bh": board_h,
            "next": next_r, "hold": hold_r,
            "score": score_r, "best": best_r,
            "lines": lines_r, "level": level_r,
            "help": help_r,
        }

    def _ensure_cache(self, size):
        w, h = size
        mode = getattr(T, "mode", "claro")
        accent = getattr(T, "ACCENT", (30, 79, 140))
        key = (w, h, mode, accent, ui.SCALE)
        if key == self._cache_key and self._bg_surf is not None:
            return

        self._cache_key = key
        lay = self._compute_layout(w, h)
        self._layout = lay
        c = lay["c"]
        mc = lay["mc"]
        contrast = mode == "contraste"
        dark = mode == "oscuro"

        # Pre-render block, ghost, and mini-preview tiles.
        tile_sz = max(4, c - 1)
        mini_sz = max(4, mc - 1)
        self._tiles = tuple(_make_tile(tile_sz, col, 255, False, contrast) for col in COLORS)
        self._ghost_tiles = tuple(_make_tile(tile_sz, col, 255, True, contrast) for col in COLORS)
        self._mini_tiles = tuple(_make_tile(mini_sz, col, 255, False, contrast) for col in COLORS)
        self._dim_tiles = tuple(_make_tile(mini_sz, col, 105, False, contrast) for col in COLORS)

        # Static window background, Liquid Glass board frame, grid lines, and cards.
        bg = pygame.Surface((w, h))
        bg.fill(T.WIN_BG)

        ox, oy, bw, bh = lay["ox"], lay["oy"], lay["bw"], lay["bh"]
        bezel = glass.panel(bw + 10, bh + 10, radius=12, alpha=195)
        bg.blit(bezel, (ox - 5, oy - 5))

        well_col = (0, 0, 0) if contrast else ((14, 17, 26) if dark else (18, 22, 34))
        grid_col = (70, 70, 70) if contrast else ((27, 32, 48) if dark else (30, 36, 54))
        pygame.draw.rect(bg, well_col, (ox, oy, bw, bh))
        for gx in range(1, self.W):
            lx = ox + gx * c
            pygame.draw.line(bg, grid_col, (lx, oy), (lx, oy + bh - 1))
        for gy in range(1, self.H):
            ly = oy + gy * c
            pygame.draw.line(bg, grid_col, (ox, ly), (ox + bw - 1, ly))
        rim_col = (255, 255, 255) if contrast else ((68, 76, 98) if dark else (140, 154, 180))
        pygame.draw.rect(bg, rim_col, (ox - 1, oy - 1, bw + 2, bh + 2), 1)

        f_lbl = ui.font(10, bold=True)
        f_hint = ui.font(10)

        cards = (
            ("SIGUIENTE", lay["next"]),
            ("RESERVA [C]", lay["hold"]),
            ("PUNTOS", lay["score"]),
            ("RÉCORD", lay["best"]),
            ("LÍNEAS", lay["lines"]),
            ("NIVEL", lay["level"]),
        )
        for label, rect in cards:
            rx, ry, rw, rh = rect
            card = glass.panel(rw, rh, radius=11, alpha=190)
            bg.blit(card, (rx, ry))
            ui.text(bg, label, rx + rw // 2, ry + 6, T.MUTED, f=f_lbl, max_w=rw - 10, center=True)

        if lay["help"] is not None:
            hx, hy, hw, hh = lay["help"]
            hcard = glass.panel(hw, hh, radius=11, alpha=165)
            bg.blit(hcard, (hx, hy))
            hints = ("← →  Mover", "↑/Z  Girar   ↓  Bajar", "Espacio  Caer", "C  Reserva   P  Pausa")
            line_h = max(13, (hh - 10) // len(hints))
            ty = hy + max(5, (hh - line_h * len(hints)) // 2)
            for idx, line in enumerate(hints):
                ui.text(bg, line, hx + 10, ty + idx * line_h, T.MUTED, f=f_hint, max_w=hw - 16)

        self._bg_surf = bg

        # Pre-render board overlay dimming veil & modal panel for pause / game over.
        veil = pygame.Surface((bw, bh), SRCALPHA)
        veil.fill((0, 0, 0, 210 if contrast else 155))
        self._veil_surf = veil

        mw = min(bw - 16, 196)
        mh = 114
        self._modal_surf = glass.panel(mw, mh, radius=14, alpha=235)

    def _draw_preview(self, surf, idx, rect, tiles):
        rx, ry, rw, rh = rect
        pts, pw, ph = _PREVIEW[idx]
        mc = self._layout["mc"]
        top = ry + 22
        area_h = max(mc, rh - 26)
        px = rx + (rw - pw * mc) // 2
        py = top + (area_h - ph * mc) // 2
        tile = tiles[idx]
        for x, y in pts:
            surf.blit(tile, (px + x * mc, py + y * mc))

    def draw(self, surf):
        self._ensure_cache(surf.get_size())
        lay = self._layout
        c = lay["c"]
        ox, oy = lay["ox"], lay["oy"]

        surf.blit(self._bg_surf, (0, 0))

        # Locked blocks on the board.
        tiles = self._tiles
        for y in range(self.H):
            row = self.grid[y]
            py = oy + y * c
            for x in range(self.W):
                col = row[x]
                if col is not None:
                    idx = _COLOR_INDEX.get(col, 0)
                    surf.blit(tiles[idx], (ox + x * c, py))

        # Translucent ghost preview + active falling piece.
        if not self.over:
            gy = self._ghost_y()
            if gy > self.py:
                gtile = self._ghost_tiles[self.piece_idx]
                for x, y in self.cells:
                    by = gy + y
                    if by >= 0:
                        surf.blit(gtile, (ox + (self.px + x) * c, oy + by * c))
            atile = tiles[self.piece_idx]
            for x, y in self.cells:
                by = self.py + y
                if by >= 0:
                    surf.blit(atile, (ox + (self.px + x) * c, oy + by * c))

        # Next and Hold previews.
        self._draw_preview(surf, self.next_idx, lay["next"], self._mini_tiles)
        if self.hold_idx is not None:
            htiles = self._dim_tiles if self.hold_used else self._mini_tiles
            self._draw_preview(surf, self.hold_idx, lay["hold"], htiles)
        else:
            hrx, hry, hrw, hrh = lay["hold"]
            ui.text(surf, "—", hrx + hrw // 2, hry + hrh // 2, T.MUTED, f=ui.font(14), center=True)

        # Dynamic stats values.
        f_val = ui.font(17, bold=True)
        f_small = ui.font(15, bold=True)
        sr = lay["score"]
        score_col = T.ACCENT if (self.new_best and self.score > 0) else T.TEXT
        ui.text(surf, str(self.score), sr[0] + sr[2] // 2, sr[1] + max(18, sr[3] - 26),
                score_col, f=f_val, max_w=sr[2] - 12, center=True)
        br = lay["best"]
        ui.text(surf, str(self.best), br[0] + br[2] // 2, br[1] + max(18, br[3] - 26),
                T.TEXT, f=f_val, max_w=br[2] - 12, center=True)
        lr = lay["lines"]
        ui.text(surf, str(self.lines), lr[0] + lr[2] // 2, lr[1] + max(18, lr[3] - 24),
                T.TEXT, f=f_small, max_w=lr[2] - 8, center=True)
        vr = lay["level"]
        ui.text(surf, str(self.level), vr[0] + vr[2] // 2, vr[1] + max(18, vr[3] - 24),
                T.ACCENT, f=f_small, max_w=vr[2] - 8, center=True)

        # Pause or Game Over Liquid Glass modal overlay on board.
        if self.over or self.paused:
            surf.blit(self._veil_surf, (ox, oy))
            mw, mh = self._modal_surf.get_size()
            mx = ox + (lay["bw"] - mw) // 2
            my = oy + (lay["bh"] - mh) // 2
            surf.blit(self._modal_surf, (mx, my))
            cx = mx + mw // 2
            if self.over:
                ui.text(surf, "FIN DEL JUEGO", cx, my + 16, T.RED, f=ui.font(16, bold=True), max_w=mw - 14, center=True)
                ui.text(surf, "Puntos: %d" % self.score, cx, my + 44, T.TEXT, f=ui.font(13, bold=True), max_w=mw - 14, center=True)
                if self.new_best and self.score > 0:
                    ui.text(surf, "¡Nuevo récord!", cx, my + 64, T.GREEN, f=ui.font(12, bold=True), max_w=mw - 14, center=True)
                    ui.text(surf, "Enter para jugar", cx, my + 86, T.MUTED, f=ui.font(11), max_w=mw - 14, center=True)
                else:
                    ui.text(surf, "Pulsa Enter", cx, my + 74, T.ACCENT, f=ui.font(12, bold=True), max_w=mw - 14, center=True)
            else:
                ui.text(surf, "PAUSA", cx, my + 20, T.TEXT, f=ui.font(18, bold=True), max_w=mw - 14, center=True)
                ui.text(surf, "P para continuar", cx, my + 54, T.ACCENT, f=ui.font(12, bold=True), max_w=mw - 14, center=True)
                ui.text(surf, "R para reiniciar", cx, my + 78, T.MUTED, f=ui.font(11), max_w=mw - 14, center=True)

    def event(self, ev, pos):
        if ev.type != pygame.KEYDOWN:
            return False
        kp_enter = getattr(pygame, "K_KP_ENTER", pygame.K_RETURN)
        if self.over:
            if ev.key in (pygame.K_RETURN, kp_enter, pygame.K_r):
                self.reset()
                _sfx("click")
                return True
            return False

        if ev.key == pygame.K_p:
            self.paused = not self.paused
            if not self.paused:
                self.last_t = time.ticks_ms()
            _sfx("click")
            return True

        if self.paused:
            if ev.key == pygame.K_r:
                self.reset()
                _sfx("click")
                return True
            return False

        if ev.key == pygame.K_LEFT:
            if self.fits(self.cells, self.px - 1, self.py):
                self.px -= 1
                return True
            return False
        if ev.key == pygame.K_RIGHT:
            if self.fits(self.cells, self.px + 1, self.py):
                self.px += 1
                return True
            return False
        if ev.key == pygame.K_DOWN:
            if self.fits(self.cells, self.px, self.py + 1):
                self.py += 1
                self._add_score(1)
                self.last_t = time.ticks_ms()
                return True
            return False
        if ev.key == pygame.K_UP or ev.key == pygame.K_x:
            if self.rotate(1):
                _sfx("click")
                return True
            return False
        if ev.key == pygame.K_z:
            if self.rotate(-1):
                _sfx("click")
                return True
            return False
        if ev.key == pygame.K_c:
            if self.hold():
                _sfx("click")
                return True
            return False
        if ev.key == pygame.K_SPACE:
            dy = 0
            while self.fits(self.cells, self.px, self.py + 1):
                self.py += 1
                dy += 1
            if dy:
                self._add_score(dy * 2)
            _sfx("click")
            self.lock()
            return True
        return False
