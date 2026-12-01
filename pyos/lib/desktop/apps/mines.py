# Minesweeper (Buscaminas) game for SnakeyOS — macOS Liquid Glass style.
import random
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App

_DIFFS = (
    ("facil", "Facil 9x9/10", 9, 10, (348, 404)),
    ("medio", "Medio 12x12/20", 12, 20, (388, 444)),
    ("dificil", "Dificil 16x16/40", 16, 40, (468, 524)),
)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _pick(n, k):
    k = min(max(0, k), n)
    chosen = set()
    while len(chosen) < k:
        chosen.add(random.randrange(n))
    return chosen


def _num_colors(mode):
    if mode == "oscuro":
        return (
            None,
            (104, 168, 255),
            (92, 214, 120),
            (255, 106, 102),
            (182, 132, 255),
            (246, 152, 92),
            (84, 218, 224),
            (234, 238, 248),
            (164, 172, 190),
        )
    if mode == "contraste":
        return (
            None,
            (120, 200, 255),
            (100, 255, 120),
            (255, 100, 100),
            (220, 140, 255),
            (255, 190, 80),
            (100, 255, 255),
            (255, 255, 255),
            (210, 210, 210),
        )
    return (
        None,
        (32, 92, 224),
        (34, 148, 64),
        (216, 48, 48),
        (104, 48, 176),
        (156, 58, 28),
        (18, 142, 148),
        (36, 40, 52),
        (100, 108, 124),
    )


def _draw_flag_art(surf, size, mode):
    w, h = size
    pole_x = max(3, int(w * 0.34))
    top_y = max(3, int(h * 0.20))
    bot_y = min(h - 3, int(h * 0.80))
    base_w = max(5, int(w * 0.38))
    pole_col = (240, 244, 250) if mode != "claro" else (54, 60, 74)
    if mode == "contraste":
        pole_col = (255, 255, 255)
    pygame.draw.line(surf, pole_col, (pole_x, top_y), (pole_x, bot_y), 2)
    bx0 = max(2, pole_x - base_w // 3)
    bx1 = min(w - 3, bx0 + base_w)
    pygame.draw.line(surf, pole_col, (bx0, bot_y), (bx1, bot_y), 2)
    tip_x = min(w - 3, int(w * 0.78))
    mid_y = top_y + max(4, int((bot_y - top_y) * 0.44))
    flag_col = (255, 76, 68) if mode != "claro" else (232, 54, 48)
    pygame.draw.polygon(surf, flag_col, [(pole_x + 1, top_y), (tip_x, (top_y + mid_y) // 2), (pole_x + 1, mid_y)])


def _draw_mine_art(surf, size, exploded, mode):
    w, h = size
    cx, cy = w // 2, h // 2
    r = max(4, int(min(w, h) * 0.27))
    sp = max(r + 2, int(min(w, h) * 0.40))
    d = max(2, int(sp * 0.72))
    body = (245, 245, 248) if (mode == "contraste" and not exploded) else (28, 30, 38)
    if exploded:
        body = (255, 255, 255) if mode == "contraste" else (24, 16, 18)
    pygame.draw.line(surf, body, (cx - sp, cy), (cx + sp, cy), 2)
    pygame.draw.line(surf, body, (cx, cy - sp), (cx, cy + sp), 2)
    pygame.draw.line(surf, body, (cx - d, cy - d), (cx + d, cy + d), 2)
    pygame.draw.line(surf, body, (cx - d, cy + d), (cx + d, cy - d), 2)
    pygame.draw.circle(surf, body, (cx, cy), r)
    glint_col = (255, 220, 210) if exploded else (220, 228, 244)
    if r >= 4:
        pygame.draw.circle(surf, glint_col, (cx - r // 3, cy - r // 3), max(1, r // 3))


class Mines(App):
    title = "Buscaminas"
    size = (388, 444)
    resizable = True
    N, MINES, C = 12, 20, 28

    def __init__(self, win):
        App.__init__(self, win)
        self.diff = "medio"
        self._tile_cache = {}
        self._last_sec = -1
        self.hover_cell = None
        self.kb_cell = None
        self.hover_btn = None
        self.down_btn = None
        self._layout()
        self.reset()

    def resized(self, w, h):
        self._layout(w, h)

    def _layout(self, w=None, h=None):
        w = self.win.w if w is None else w
        h = self.win.h if h is None else h
        self._w, self._h = w, h
        pad = 10
        hud_x, hud_y = pad, 8
        hud_w, hud_h = max(160, w - 2 * pad), 68
        self._hud_rect = pygame.Rect(hud_x, hud_y, hud_w, hud_h)

        # Top HUD row: mines badge | timer badge | Nueva button
        row1_y = hud_y + 7
        row1_h = 26
        inner_w = hud_w - 16
        bw = min(82, max(54, (inner_w - 16) // 3))
        tw = min(84, max(56, (inner_w - 16) // 3))
        nw = min(82, max(54, (inner_w - 16) // 3))
        self._mines_rect = pygame.Rect(hud_x + 8, row1_y, bw, row1_h)
        self._timer_rect = pygame.Rect(hud_x + (hud_w - tw) // 2, row1_y, tw, row1_h)
        self._new_rect = pygame.Rect(hud_x + hud_w - 8 - nw, row1_y, nw, row1_h)

        # Bottom HUD row: segmented difficulty pills
        seg_x, seg_y = hud_x + 8, hud_y + 37
        seg_w, seg_h = max(120, hud_w - 16), 24
        self._seg_rect = pygame.Rect(seg_x, seg_y, seg_w, seg_h)
        self._diff_rects = {}
        n_diffs = len(_DIFFS)
        slot_w = (seg_w - 4) // n_diffs
        for i, (key, _, _, _, _) in enumerate(_DIFFS):
            rx = seg_x + 2 + i * slot_w
            rw = (seg_x + seg_w - 2 - rx) if i == n_diffs - 1 else (slot_w - 2)
            self._diff_rects[key] = pygame.Rect(rx, seg_y + 2, max(20, rw), seg_h - 4)

        # Playfield layout fitted inside remaining window space
        board_top = hud_y + hud_h + 10
        frame_pad = 6
        avail_w = max(96, w - 2 * pad - 2 * frame_pad)
        avail_h = max(96, h - board_top - pad - 2 * frame_pad)
        c = max(14, min(avail_w // self.N, avail_h // self.N))
        self.C = c
        board_px = self.N * c
        self._board_px = board_px
        self._ox = (w - board_px) // 2
        self._oy = board_top + max(frame_pad, (h - board_top - pad - board_px) // 2)
        self._board_frame = pygame.Rect(
            self._ox - frame_pad,
            self._oy - frame_pad,
            board_px + 2 * frame_pad,
            board_px + 2 * frame_pad,
        )

        # Floating win/loss banner near bottom of board
        ban_w = min(max(210, board_px - 8), w - 24)
        ban_h = 36
        ban_x = (w - ban_w) // 2
        ban_y = min(h - ban_h - 12, self._oy + board_px - ban_h - 4)
        self._banner_rect = pygame.Rect(ban_x, ban_y, ban_w, ban_h)
        btn_w = 64
        self._banner_btn_rect = pygame.Rect(ban_x + ban_w - btn_w - 6, ban_y + 5, btn_w, ban_h - 10)

    def set_difficulty(self, key):
        preset = None
        for item in _DIFFS:
            if item[0] == key:
                preset = item
                break
        if preset is None:
            return
        _, _, n, mines, target_size = preset
        changed = (key != self.diff)
        self.diff = key
        self.N = n
        self.MINES = mines
        self.hover_cell = None
        self.kb_cell = None
        if changed and self.win and not self.win.maximized and not self.win.snapped():
            sw, sh = T.SCREEN
            max_w = sw - 16
            max_h = sh - T.TOP_H - T.DOCK_H - T.TITLE_H - 16
            nw = min(target_size[0], max_w)
            nh = min(target_size[1], max_h)
            if self.win.x + nw > sw - 6:
                self.win.x = max(6, sw - nw - 6)
            if self.win.y + nh + T.TITLE_H > sh - T.DOCK_H - 6:
                self.win.y = max(T.TOP_H + 6, sh - T.DOCK_H - T.TITLE_H - nh - 6)
            self.win.resize(nw, nh)
        else:
            self._layout()
        self.reset()

    def reset(self):
        self.mines = set()
        self.mines_placed = False
        self.open = set()
        self.flags = set()
        self.exploded = None
        self.state = "play"
        self.start_ms = 0
        self.elapsed_ms = 0
        self._last_sec = -1

    def _place_mines(self, safe_x, safe_y):
        n = self.N
        safe = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                qx, qy = safe_x + dx, safe_y + dy
                if 0 <= qx < n and 0 <= qy < n:
                    safe.add((qx, qy))
        cells = [(x, y) for x in range(n) for y in range(n) if (x, y) not in safe]
        if len(cells) < self.MINES:
            cells = [(x, y) for x in range(n) for y in range(n) if (x, y) != (safe_x, safe_y)]
        k = min(self.MINES, len(cells))
        if hasattr(random, "sample"):
            self.mines = set(random.sample(cells, k))
        else:
            self.mines = set(cells[i] for i in _pick(len(cells), k))
        self.mines_placed = True
        self.start_ms = time.ticks_ms()
        self._last_sec = 0

    def count(self, x, y):
        return sum((x + dx, y + dy) in self.mines for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    def _elapsed_secs(self, now_ms=None):
        if not self.mines_placed:
            return 0
        if self.state == "play":
            now = time.ticks_ms() if now_ms is None else now_ms
            ms = max(0, time.ticks_diff(now, self.start_ms))
        else:
            ms = self.elapsed_ms
        return min(5999, ms // 1000)

    def tick(self, now_ms):
        if self.state != "play" or not self.mines_placed:
            return False
        sec = self._elapsed_secs(now_ms)
        if sec != self._last_sec:
            self._last_sec = sec
            return True
        return False

    def _finish(self, won):
        self.elapsed_ms = max(0, time.ticks_diff(time.ticks_ms(), self.start_ms)) if self.mines_placed else 0
        if won:
            self.state = "won"
            self.flags |= self.mines
            _sfx("point")
        else:
            self.state = "lost"
            _sfx("gameover")

    def _flood(self, starts):
        n = self.N
        todo = list(starts)
        opened_any = False
        while todo:
            p = todo.pop()
            if p in self.open or p in self.flags:
                continue
            self.open.add(p)
            opened_any = True
            if p in self.mines:
                self.exploded = p
                self._finish(False)
                return True
            if self.count(p[0], p[1]) == 0:
                px, py = p
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        qx, qy = px + dx, py + dy
                        if 0 <= qx < n and 0 <= qy < n and (qx, qy) not in self.open:
                            todo.append((qx, qy))
        if len(self.open) == n * n - len(self.mines):
            self._finish(True)
            return True
        if opened_any:
            _sfx("click")
        return opened_any

    def reveal(self, x, y):
        if self.state != "play" or not (0 <= x < self.N and 0 <= y < self.N):
            return False
        if (x, y) in self.flags or (x, y) in self.open:
            return False
        if not self.mines_placed:
            self._place_mines(x, y)
        return self._flood(((x, y),))

    def chord(self, x, y):
        if self.state != "play" or (x, y) not in self.open:
            return False
        num = self.count(x, y)
        if num <= 0:
            return False
        n = self.N
        adj_flags = 0
        targets = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                qx, qy = x + dx, y + dy
                if 0 <= qx < n and 0 <= qy < n:
                    q = (qx, qy)
                    if q in self.flags:
                        adj_flags += 1
                    elif q not in self.open:
                        targets.append(q)
        if adj_flags != num or not targets:
            return False
        return self._flood(targets)

    def toggle_flag(self, x, y):
        if self.state != "play" or not (0 <= x < self.N and 0 <= y < self.N):
            return False
        p = (x, y)
        if p in self.open:
            return False
        if p in self.flags:
            self.flags.remove(p)
        else:
            self.flags.add(p)
        _sfx("click")
        return True

    def _tile_surfaces(self, c):
        mode = getattr(T, "mode", "claro")
        key = (c, mode, T.ACCENT)
        pack = self._tile_cache.get(key)
        if pack is not None:
            return pack
        if len(self._tile_cache) > 8:
            self._tile_cache.clear()

        sz = max(8, c - 1)
        rad = max(3, min(7, sz // 5))
        dark = (mode == "oscuro")
        contrast = (mode == "contraste")

        def make_tile(fill, border, hi=None, lo=None):
            s = pygame.Surface((sz, sz), SRCALPHA)
            s.fill((0, 0, 0, 0))
            pygame.draw.rect(s, fill, (0, 0, sz, sz), 0, rad)
            if hi is not None and sz > 6:
                pygame.draw.line(s, hi, (rad, 1), (sz - rad - 1, 1))
            if lo is not None and sz > 6:
                pygame.draw.line(s, lo, (rad, sz - 2), (sz - rad - 1, sz - 2))
            if border is not None:
                pygame.draw.rect(s, border, (0, 0, sz, sz), 1, rad)
            return s

        if contrast:
            closed = make_tile((32, 32, 32), (255, 255, 255))
            closed_hover = make_tile((74, 74, 74), (255, 255, 0))
            opened = make_tile((0, 0, 0), (110, 110, 110))
            exploded = make_tile((210, 30, 30), (255, 255, 255))
        elif dark:
            closed = make_tile((64, 72, 92), (84, 94, 118), hi=(104, 114, 138), lo=(38, 44, 58))
            closed_hover = make_tile((82, 92, 116), (126, 144, 178), hi=(130, 142, 168), lo=(44, 50, 66))
            opened = make_tile((34, 38, 48), (48, 54, 68))
            exploded = make_tile((196, 48, 48), (255, 118, 112))
        else:
            closed = make_tile((202, 212, 230), (174, 186, 208), hi=(236, 242, 252), lo=(168, 180, 202))
            closed_hover = make_tile((216, 226, 244), T.ACCENT, hi=(248, 251, 255), lo=(178, 192, 216))
            opened = make_tile((238, 242, 249), (214, 220, 232))
            exploded = make_tile((236, 72, 68), (190, 38, 36))

        flag = pygame.Surface((sz, sz), SRCALPHA)
        flag.fill((0, 0, 0, 0))
        _draw_flag_art(flag, (sz, sz), mode)

        mine = pygame.Surface((sz, sz), SRCALPHA)
        mine.fill((0, 0, 0, 0))
        _draw_mine_art(mine, (sz, sz), False, mode)

        mine_boom = pygame.Surface((sz, sz), SRCALPHA)
        mine_boom.fill((0, 0, 0, 0))
        _draw_mine_art(mine_boom, (sz, sz), True, mode)

        wrong = pygame.Surface((sz, sz), SRCALPHA)
        wrong.fill((0, 0, 0, 0))
        m_pad = max(3, sz // 5)
        x_col = (255, 92, 84) if mode != "claro" else (216, 36, 36)
        pygame.draw.line(wrong, x_col, (m_pad, m_pad), (sz - m_pad - 1, sz - m_pad - 1), 2)
        pygame.draw.line(wrong, x_col, (sz - m_pad - 1, m_pad), (m_pad, sz - m_pad - 1), 2)

        focus = pygame.Surface((sz, sz), SRCALPHA)
        focus.fill((0, 0, 0, 0))
        pygame.draw.rect(focus, T.ACCENT, (0, 0, sz, sz), 2, rad)

        pack = {
            "closed": closed,
            "closed_hover": closed_hover,
            "open": opened,
            "exploded": exploded,
            "flag": flag,
            "mine": mine,
            "mine_boom": mine_boom,
            "wrong": wrong,
            "focus": focus,
        }
        self._tile_cache[key] = pack
        return pack

    def _draw_hud(self, surf):
        mode = getattr(T, "mode", "claro")
        dark = (mode == "oscuro")
        contrast = (mode == "contraste")
        hr = self._hud_rect
        surf.blit(glass.panel(hr.w, hr.h, radius=14, alpha=196), hr.topleft)

        # Remaining mines badge
        mr = self._mines_rect
        badge_fill = (0, 0, 0) if contrast else ((40, 46, 60) if dark else (234, 240, 248))
        ui.box(surf, mr, badge_fill, T.FIELD_BORDER, 9)
        rem = self.MINES - len(self.flags)
        icon_cx, icon_cy = mr.x + 13, mr.centery
        dot_col = T.RED if rem < 0 else (T.GREEN if self.state == "won" else T.TEXT)
        pygame.draw.circle(surf, dot_col, (icon_cx, icon_cy), 4)
        pygame.draw.line(surf, dot_col, (icon_cx - 6, icon_cy), (icon_cx + 6, icon_cy), 1)
        pygame.draw.line(surf, dot_col, (icon_cx, icon_cy - 6), (icon_cx, icon_cy + 6), 1)
        mf = ui.font(13, bold=True, mono=True)
        ui.text(surf, "%d" % rem, mr.x + 24, mr.y + (mr.h - mf.get_height()) // 2, dot_col, mf, mr.w - 28)

        # Timer badge
        tr = self._timer_rect
        ui.box(surf, tr, badge_fill, T.FIELD_BORDER, 9)
        secs = self._elapsed_secs()
        t_str = "%02d:%02d" % (secs // 60, secs % 60)
        t_col = T.GREEN if self.state == "won" else (T.RED if self.state == "lost" else T.TEXT)
        tf = ui.font(13, bold=True, mono=True)
        ui.text(surf, t_str, tr.centerx, tr.y + (tr.h - tf.get_height()) // 2, t_col, tf, tr.w - 8, center=True)

        # Restart ("Nueva") pill button
        nr = self._new_rect
        if self.down_btn == "new":
            n_fill = tuple(max(0, c - 24) for c in T.ACCENT)
        elif self.hover_btn == "new":
            n_fill = tuple(min(255, c + 18) for c in T.ACCENT)
        else:
            n_fill = T.ACCENT
        ui.box(surf, nr, n_fill, (255, 255, 255) if contrast else None, 9)
        if not contrast and nr.w > 12:
            hi = tuple(min(255, c + 36) for c in n_fill[:3])
            pygame.draw.line(surf, hi, (nr.x + 6, nr.y + 1), (nr.right - 7, nr.y + 1))
        bf = ui.font(12, bold=True)
        ui.text(surf, "Nueva", nr.centerx, nr.y + (nr.h - bf.get_height()) // 2, T.ACCENT_TEXT, bf, nr.w - 8, center=True)

        # Segmented difficulty pills
        sr = self._seg_rect
        seg_bg = (0, 0, 0) if contrast else ((34, 38, 50) if dark else (228, 234, 244))
        ui.box(surf, sr, seg_bg, T.FIELD_BORDER, 8)
        pf = ui.font(11, bold=True)
        pf_dim = ui.font(11)
        for key, label, _, _, _ in _DIFFS:
            dr = self._diff_rects[key]
            active = (key == self.diff)
            if active:
                p_fill = T.ACCENT
                p_col = T.ACCENT_TEXT
                f_use = pf
            elif self.hover_btn == key:
                p_fill = T.BUTTON_HI
                p_col = T.TEXT
                f_use = pf_dim
            else:
                p_fill = None
                p_col = T.MUTED
                f_use = pf_dim
            if p_fill is not None:
                ui.box(surf, dr, p_fill, (255, 255, 255) if (contrast and active) else None, 6)
            ui.text(surf, label, dr.centerx, dr.y + (dr.h - f_use.get_height()) // 2, p_col, f_use, dr.w - 6, center=True)

    def _draw_banner(self, surf):
        mode = getattr(T, "mode", "claro")
        contrast = (mode == "contraste")
        br = self._banner_rect
        won = (self.state == "won")
        tint = (20, 48, 30, 224) if (won and mode == "oscuro") else (
            (236, 252, 242, 228) if won else ((52, 24, 28, 224) if mode == "oscuro" else (255, 240, 240, 228))
        )
        if contrast:
            tint = (0, 0, 0, 245)
        surf.blit(glass.panel(br.w, br.h, radius=12, alpha=224, tint=tint), br.topleft)

        accent = T.GREEN if won else T.RED
        pygame.draw.circle(surf, accent, (br.x + 15, br.centery), 5)
        secs = self._elapsed_secs()
        t_str = "%02d:%02d" % (secs // 60, secs % 60)
        msg = ("Ganaste!  " + t_str) if won else "Boom!  Mina detonada"
        mf = ui.font(12, bold=True)
        btn = self._banner_btn_rect
        max_msg_w = max(40, btn.x - (br.x + 28))
        ui.text(surf, msg, br.x + 26, br.y + (br.h - mf.get_height()) // 2, T.TEXT, mf, max_msg_w)

        if self.down_btn == "banner":
            bfill = tuple(max(0, c - 24) for c in T.ACCENT)
        elif self.hover_btn == "banner":
            bfill = tuple(min(255, c + 18) for c in T.ACCENT)
        else:
            bfill = T.ACCENT
        ui.box(surf, btn, bfill, (255, 255, 255) if contrast else None, 7)
        bf = ui.font(11, bold=True)
        ui.text(surf, "Jugar", btn.centerx, btn.y + (btn.h - bf.get_height()) // 2, T.ACCENT_TEXT, bf, btn.w - 6, center=True)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        self._draw_hud(surf)

        # Board glass container
        fr = self._board_frame
        surf.blit(glass.panel(fr.w, fr.h, radius=12, alpha=170), fr.topleft)

        c = self.C
        ox, oy = self._ox, self._oy
        tiles = self._tile_surfaces(c)
        mode = getattr(T, "mode", "claro")
        colors = _num_colors(mode)
        num_font = ui.font(max(10, int(c * 0.56)), bold=True)
        fh = num_font.get_height()
        sz = c - 1
        lost = (self.state == "lost")
        focus_cell = self.kb_cell if self.state == "play" else None

        for x in range(self.N):
            rx = ox + x * c
            for y in range(self.N):
                ry = oy + y * c
                p = (x, y)
                if p in self.open:
                    if p == self.exploded:
                        surf.blit(tiles["exploded"], (rx, ry))
                        surf.blit(tiles["mine_boom"], (rx, ry))
                    elif p in self.mines:
                        surf.blit(tiles["open"], (rx, ry))
                        surf.blit(tiles["mine"], (rx, ry))
                    else:
                        surf.blit(tiles["open"], (rx, ry))
                        n = self.count(x, y)
                        if n:
                            ui.text(surf, str(n), rx + sz // 2, ry + (sz - fh) // 2, colors[n], num_font, center=True)
                elif lost and p in self.mines:
                    surf.blit(tiles["open"], (rx, ry))
                    surf.blit(tiles["mine"], (rx, ry))
                    if p in self.flags:
                        surf.blit(tiles["flag"], (rx, ry))
                else:
                    is_hover = (self.state == "play" and p == self.hover_cell)
                    surf.blit(tiles["closed_hover"] if is_hover else tiles["closed"], (rx, ry))
                    if p in self.flags:
                        surf.blit(tiles["flag"], (rx, ry))
                        if lost and p not in self.mines:
                            surf.blit(tiles["wrong"], (rx, ry))

                if focus_cell == p:
                    surf.blit(tiles["focus"], (rx, ry))

        if self.state != "play":
            self._draw_banner(surf)

    def _cell_at(self, pos):
        if pos is None:
            return None
        x = (pos[0] - self._ox) // self.C
        y = (pos[1] - self._oy) // self.C
        if 0 <= x < self.N and 0 <= y < self.N:
            return (x, y)
        return None

    def _btn_at(self, pos):
        if pos is None:
            return None
        if self._new_rect.collidepoint(pos):
            return "new"
        for key, rect in self._diff_rects.items():
            if rect.collidepoint(pos):
                return key
        if self.state != "play" and self._banner_btn_rect.collidepoint(pos):
            return "banner"
        return None

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nb = self._btn_at(pos)
            nc = self._cell_at(pos) if nb is None else None
            if nc is not None:
                self.kb_cell = None
            if nb != self.hover_btn or nc != self.hover_cell:
                self.hover_btn = nb
                self.hover_cell = nc
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1:
                btn = self._btn_at(pos)
                if btn in ("new", "banner"):
                    self.down_btn = btn
                    return True
                if btn in self._diff_rects:
                    _sfx("click")
                    self.set_difficulty(btn)
                    return True

            if self.state != "play":
                if ev.button == 1 and (self._board_frame.collidepoint(pos) or self._banner_rect.collidepoint(pos)):
                    _sfx("click")
                    self.reset()
                    return True
                return False

            cell = self._cell_at(pos)
            if cell is None:
                return False
            self.kb_cell = None
            cx, cy = cell
            if ev.button == 3 or (ev.button == 1 and ui.shift(ev)):
                return self.toggle_flag(cx, cy)
            if ev.button == 2:
                return self.chord(cx, cy)
            if ev.button == 1:
                if cell in self.open:
                    return self.chord(cx, cy)
                return self.reveal(cx, cy)
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down_btn is not None:
            pressed = self.down_btn
            self.down_btn = None
            if self._btn_at(pos) == pressed:
                _sfx("click")
                self.reset()
            return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_1:
                _sfx("click")
                self.set_difficulty("facil")
                return True
            if k == pygame.K_2:
                _sfx("click")
                self.set_difficulty("medio")
                return True
            if k == pygame.K_3:
                _sfx("click")
                self.set_difficulty("dificil")
                return True
            if k in (pygame.K_r, pygame.K_n):
                _sfx("click")
                self.reset()
                return True
            if k == pygame.K_f and self.state == "play":
                target = self.hover_cell if self.hover_cell is not None else self.kb_cell
                if target is not None:
                    return self.toggle_flag(*target)
                return False
            if k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
                if self.kb_cell is None:
                    self.kb_cell = self.hover_cell if self.hover_cell is not None else (0, 0)
                else:
                    dx = -1 if k == pygame.K_LEFT else (1 if k == pygame.K_RIGHT else 0)
                    dy = -1 if k == pygame.K_UP else (1 if k == pygame.K_DOWN else 0)
                    self.kb_cell = (
                        max(0, min(self.N - 1, self.kb_cell[0] + dx)),
                        max(0, min(self.N - 1, self.kb_cell[1] + dy)),
                    )
                return True
            if k in (pygame.K_SPACE, pygame.K_RETURN):
                if self.state != "play":
                    _sfx("click")
                    self.reset()
                    return True
                target = self.kb_cell if self.kb_cell is not None else self.hover_cell
                if target is not None:
                    if target in self.open:
                        return self.chord(*target)
                    return self.reveal(*target)
            return False

        return False
