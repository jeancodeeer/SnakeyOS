# Snake (Serpiente) game for SnakeyOS — Liquid Glass Arcade.
import math
import os
import random
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App

_BEST_PATH = "/disk/etc/snake_best.txt"
_APPLE_CACHE = {}

_DIRS = {
    pygame.K_UP: (0, -1),
    pygame.K_DOWN: (0, 1),
    pygame.K_LEFT: (-1, 0),
    pygame.K_RIGHT: (1, 0),
    pygame.K_w: (0, -1),
    pygame.K_s: (0, 1),
    pygame.K_a: (-1, 0),
    pygame.K_d: (1, 0),
}


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _ticks_add(t, delta):
    fn = getattr(time, "ticks_add", None)
    if fn is not None:
        return fn(t, delta)
    return t + delta


def _apple_sprite(phase_idx, contrast):
    """Cached glowing apple sprite (36x36 SRCALPHA) for pulse frame phase_idx in 0..5."""
    key = (phase_idx, bool(contrast))
    surf = _APPLE_CACHE.get(key)
    if surf is not None:
        return surf
    size = 36
    c = size // 2
    surf = pygame.Surface((size, size), SRCALPHA)
    surf.fill((0, 0, 0, 0))

    pulse = 0.5 - 0.5 * math.cos(phase_idx * math.pi / 3.0)
    if contrast:
        glow_r = int(round(13 + 3 * pulse))
        pygame.draw.circle(surf, (255, 90, 90, 90), (c, c + 1), glow_r)
        pygame.draw.circle(surf, (255, 65, 65, 255), (c, c + 1), 8)
        pygame.draw.circle(surf, (255, 255, 255, 220), (c - 3, c - 2), 2)
        pygame.draw.line(surf, (80, 255, 130, 255), (c, c - 6), (c + 3, c - 10), 2)
    else:
        r_outer = int(round(14 + 3.5 * pulse))
        r_mid = int(round(11 + 2.0 * pulse))
        a_outer = int(round(32 + 24 * pulse))
        a_mid = int(round(68 + 38 * pulse))
        pygame.draw.circle(surf, (255, 76, 92, a_outer), (c, c + 1), r_outer)
        pygame.draw.circle(surf, (255, 86, 100, a_mid), (c, c + 1), r_mid)
        # Main glossy apple body
        pygame.draw.circle(surf, (238, 60, 74, 255), (c, c + 1), 8)
        pygame.draw.circle(surf, (255, 110, 120, 210), (c - 1, c - 1), 5)
        # Specular highlight & stem/leaf
        pygame.draw.circle(surf, (255, 225, 228, 235), (c - 3, c - 3), 2)
        pygame.draw.line(surf, (130, 92, 62, 255), (c, c - 6), (c + 1, c - 10), 2)
        pygame.draw.circle(surf, (90, 225, 132, 255), (c + 3, c - 9), 2)

    if len(_APPLE_CACHE) >= 16:
        _APPLE_CACHE.clear()
    _APPLE_CACHE[key] = surf
    return surf


class Snake(App):
    title = "Serpiente"
    size = (420, 440)
    resizable = False
    CELL, W, H = 20, 21, 20
    HUD_H = 40

    def __init__(self, win):
        App.__init__(self, win)
        self._w, self._h = self.size
        self._bx = 0
        self._by = self.HUD_H
        self._bg_surf = None
        self._bg_key = None
        self._hover_pause = False
        self._hover_action = False
        self._pause_rect = pygame.Rect(0, 0, 0, 0)
        self._action_rect = pygame.Rect(0, 0, 0, 0)
        self._best_dirty = False
        self.best = self._load_best()
        self.reset()

    def _load_best(self):
        try:
            with open(_BEST_PATH, "r") as f:
                val = int(f.read().strip())
                return val if val > 0 else 0
        except (OSError, ValueError):
            return 0

    def _save_best(self):
        try:
            os.stat("/disk")
        except OSError:
            return
        try:
            os.mkdir("/disk/etc")
        except OSError:
            pass
        try:
            with open(_BEST_PATH, "w") as f:
                f.write(str(self.best))
            self._best_dirty = False
        except OSError:
            pass

    def reset(self):
        self.body = [(10, 10), (9, 10), (8, 10)]
        self.dir = (1, 0)
        self.queue = []
        self.food = self._place()
        self.next = 0
        self._armed = False
        self.alive = True
        self.won = False
        self.started = False
        self.paused = False
        self.score = 0
        self.speed = 140
        self.new_best = False
        self._hover_action = False

    def resized(self, w, h):
        self._w = max(240, int(w))
        self._h = max(200, int(h))
        board_w = self.W * self.CELL
        board_h = self.H * self.CELL
        self._bx = max(0, (self._w - board_w) // 2)
        self._by = self.HUD_H + max(0, (self._h - self.HUD_H - board_h) // 2)
        self._bg_surf = None

    def close(self):
        if self._best_dirty:
            self._save_best()
        return True

    def _place(self):
        total = self.W * self.H
        if len(self.body) >= total:
            return None
        occupied = set(self.body)
        if len(occupied) > total // 2:
            free = [(x, y) for x in range(self.W) for y in range(self.H) if (x, y) not in occupied]
            return random.choice(free) if free else None
        while True:
            p = (random.randrange(self.W), random.randrange(self.H))
            if p not in occupied:
                return p

    def _finish_run(self):
        if self._best_dirty:
            self._save_best()

    def _enqueue_dir(self, d):
        ref = self.queue[-1] if self.queue else self.dir
        if len(self.queue) < 2 and d != ref and (d[0] + ref[0], d[1] + ref[1]) != (0, 0):
            self.queue.append(d)
            return True
        return False

    def _toggle_pause(self):
        if not self.alive or not self.started:
            return False
        self.paused = not self.paused
        if not self.paused:
            self._armed = True
            self.next = _ticks_add(time.ticks_ms(), max(40, self.speed // 2))
        self._hover_action = False
        _sfx("click")
        return True

    def tick(self, now):
        if not self.alive or not self.started or self.paused:
            return False
        if not self._armed:
            self._armed = True
        elif time.ticks_diff(now, self.next) < 0:
            return False
        self.next = _ticks_add(now, self.speed)

        if self.queue:
            self.dir = self.queue.pop(0)

        hx, hy = self.body[0]
        head = (hx + self.dir[0], hy + self.dir[1])
        will_eat = self.food is not None and head == self.food
        body_check = self.body if will_eat else self.body[:-1]
        if not (0 <= head[0] < self.W and 0 <= head[1] < self.H) or head in body_check:
            self.alive = False
            self._finish_run()
            _sfx("gameover")
            return True

        self.body.insert(0, head)
        if will_eat:
            self.score += 10
            self.speed = max(60, self.speed - 4)
            if self.score > self.best:
                self.best = self.score
                self.new_best = True
                self._best_dirty = True
            self.food = self._place()
            if self.food is None:
                self.won = True
                self.alive = False
                self._finish_run()
            _sfx("point")
        else:
            self.body.pop()
        return True

    def _ensure_bg(self):
        w, h = self._w, self._h
        mode = getattr(T, "mode", "claro")
        key = (w, h, self._bx, self._by, mode)
        if self._bg_surf is not None and self._bg_key == key:
            return self._bg_surf

        surf = pygame.Surface((w, h))
        contrast = mode == "contraste"
        surf.fill((0, 0, 0) if contrast else (9, 22, 16))

        c = self.CELL
        bx, by = self._bx, self._by
        bw, bh = self.W * c, self.H * c
        if contrast:
            pygame.draw.rect(surf, (0, 0, 0), (bx, by, bw, bh))
            grid_col = (46, 46, 46)
            for gx in range(1, self.W):
                px = bx + gx * c
                pygame.draw.line(surf, grid_col, (px, by), (px, by + bh - 1))
            for gy in range(1, self.H):
                py = by + gy * c
                pygame.draw.line(surf, grid_col, (bx, py), (bx + bw - 1, py))
            pygame.draw.rect(surf, (255, 255, 255), (bx, by, bw, bh), 1)
        else:
            # Dark-emerald checkerboard + hairline arcade grid
            c0 = (11, 26, 19)
            c1 = (14, 32, 23)
            pygame.draw.rect(surf, c0, (bx, by, bw, bh))
            for gy in range(self.H):
                py = by + gy * c
                for gx in range(self.W):
                    if (gx + gy) & 1:
                        pygame.draw.rect(surf, c1, (bx + gx * c, py, c, c))
            grid_col = (20, 44, 33)
            for gx in range(1, self.W):
                px = bx + gx * c
                pygame.draw.line(surf, grid_col, (px, by), (px, by + bh - 1))
            for gy in range(1, self.H):
                py = by + gy * c
                pygame.draw.line(surf, grid_col, (bx, py), (bx + bw - 1, py))
            # Subtle inner emerald rim
            pygame.draw.rect(surf, (30, 68, 50), (bx, by, bw, bh), 1)

        self._bg_surf = surf
        self._bg_key = key
        return surf

    def _draw_hud(self, surf, contrast):
        w = self._w
        hud_tint = None if contrast else (13, 32, 23, 224)
        hud_panel = glass.panel(w, self.HUD_H, radius=0, alpha=224, tint=hud_tint, border=True)
        surf.blit(hud_panel, (0, 0))

        if contrast:
            pill_fill = (0, 0, 0)
            pill_border = (255, 255, 255)
            lbl_col = (230, 230, 120)
            val_col = (255, 255, 255)
            best_col = (255, 255, 0)
            spd_col = (120, 255, 160)
        else:
            pill_fill = (22, 48, 36, 195)
            pill_border = (84, 150, 114, 120)
            lbl_col = (144, 198, 166)
            val_col = (240, 252, 245)
            best_col = (254, 212, 92)
            spd_col = (120, 244, 166)

        f_lbl = ui.font(10, bold=True)
        f_val = ui.font(13, bold=True)

        # Layout 3 stat pills + 1 pause pill cleanly across HUD width
        pad = 8
        gap = 6
        pause_w = 66
        avail = max(180, w - pad * 2 - pause_w - gap * 3)
        w1 = int(avail * 0.34)
        w2 = int(avail * 0.35)
        w3 = avail - w1 - w2

        speed_mult = 140.0 / max(1, self.speed)
        items = (
            (pad, w1, "PUNTOS", "%d" % self.score, val_col),
            (pad + w1 + gap, w2, "RECORD", "%d" % self.best, best_col),
            (pad + w1 + w2 + gap * 2, w3, "VEL", "%.1fx" % speed_mult, spd_col),
        )
        for px, pw, label, value, vcol in items:
            ui.box(surf, (px, 6, pw, 28), pill_fill, pill_border, radius=10)
            lw = ui.width(label, f_lbl)
            ui.text(surf, label, px + 8, 13, lbl_col, f_lbl)
            ui.text(surf, value, px + lw + 13, 11, vcol, f_val, max_w=max(16, pw - lw - 18))

        # Pause / Resume pill button on right
        px = w - pad - pause_w
        self._pause_rect = pygame.Rect(px, 6, pause_w, 28)
        can_pause = self.alive and self.started
        if contrast:
            p_fill = (60, 60, 60) if (self._hover_pause and can_pause) else (0, 0, 0)
            p_border = (255, 255, 255)
            p_col = (255, 255, 0) if self.paused else ((255, 255, 255) if can_pause else (150, 150, 150))
        else:
            if not can_pause:
                p_fill = (18, 40, 30, 135)
                p_border = (70, 120, 92, 75)
                p_col = (112, 154, 130)
            elif self.paused:
                p_fill = (52, 168, 102, 235) if self._hover_pause else (40, 145, 88, 220)
                p_border = (170, 248, 200, 180)
                p_col = (248, 255, 250)
            else:
                p_fill = (34, 72, 54, 220) if self._hover_pause else (24, 54, 40, 200)
                p_border = (110, 184, 142, 140)
                p_col = (224, 246, 232)
        ui.box(surf, self._pause_rect, p_fill, p_border, radius=10)
        p_txt = "Seguir" if self.paused else "Pausa"
        ui.text(surf, p_txt, self._pause_rect.centerx, 12, p_col, ui.font(11, bold=True), center=True)

    def _draw_snake(self, surf, contrast):
        c = self.CELL
        half = c // 2
        bx, by = self._bx, self._by
        n = len(self.body)
        if n == 0:
            return

        # Precompute radii and colors from head (0) to tail (n-1)
        radii = []
        colors = []
        for i in range(n):
            t = 0.0 if n <= 1 else i / (n - 1)
            r = 9 if i == 0 else max(5, int(round(8.5 - 3.0 * t)))
            radii.append(r)
            if contrast:
                if i == 0:
                    col = (255, 95, 87) if not self.alive else (255, 255, 90)
                else:
                    col = (70, 255, 130)
            else:
                if i == 0 and not self.alive:
                    col = (242, 92, 86)
                else:
                    col = (
                        int(116 - 88 * t),
                        int(248 - 74 * t),
                        int(164 - 68 * t),
                    )
            colors.append(col)

        # Draw tail -> head so head and eyes sit cleanly on top
        for i in range(n - 1, -1, -1):
            gx, gy = self.body[i]
            cx = bx + gx * c + half
            cy = by + gy * c + half
            col = colors[i]
            r = radii[i]

            if i + 1 < n:
                nx, ny = self.body[i + 1]
                if abs(gx - nx) + abs(gy - ny) == 1:
                    ncx = bx + nx * c + half
                    ncy = by + ny * c + half
                    br = min(r, radii[i + 1])
                    if gy == ny:
                        pygame.draw.rect(surf, col, (min(cx, ncx), cy - br, c, br * 2))
                    else:
                        pygame.draw.rect(surf, col, (cx - br, min(cy, ncy), br * 2, c))

            pygame.draw.circle(surf, col, (cx, cy), r)
            if i > 0 and (i & 1) == 0 and not contrast:
                hi = (min(255, col[0] + 28), min(255, col[1] + 24), min(255, col[2] + 24))
                pygame.draw.circle(surf, hi, (cx - 1, cy - 2), max(1, r // 3))

        # Head eyes, directional pupils, and subtle tongue
        hx, hy = self.body[0]
        hcx = bx + hx * c + half
        hcy = by + hy * c + half
        dx, dy = self.dir
        px, py = -dy, dx

        if not contrast and self.alive:
            pygame.draw.circle(surf, (190, 255, 215), (hcx - 3, hcy - 3), 2)

        # Tongue flick when alive and approaching food
        if self.alive and self.food is not None:
            dist = abs(hx - self.food[0]) + abs(hy - self.food[1])
            if dist <= 4:
                tx0, ty0 = hcx + dx * 9, hcy + dy * 9
                tx1, ty1 = hcx + dx * 13, hcy + dy * 13
                pygame.draw.line(surf, (255, 86, 98), (tx0, ty0), (tx1, ty1), 2)

        e1x, e1y = hcx + dx * 3 + px * 4, hcy + dy * 3 + py * 4
        e2x, e2y = hcx + dx * 3 - px * 4, hcy + dy * 3 - py * 4
        if self.alive:
            pygame.draw.circle(surf, (250, 254, 252), (e1x, e1y), 3)
            pygame.draw.circle(surf, (250, 254, 252), (e2x, e2y), 3)
            pygame.draw.circle(surf, (14, 28, 22), (e1x + dx, e1y + dy), 1)
            pygame.draw.circle(surf, (14, 28, 22), (e2x + dx, e2y + dy), 1)
        else:
            eye_col = (255, 255, 255) if contrast else (34, 12, 14)
            for ex, ey in ((e1x, e1y), (e2x, e2y)):
                pygame.draw.line(surf, eye_col, (ex - 2, ey - 2), (ex + 2, ey + 2), 2)
                pygame.draw.line(surf, eye_col, (ex - 2, ey + 2), (ex + 2, ey - 2), 2)

    def _draw_overlay(self, surf, contrast):
        if self.alive and self.started and not self.paused:
            self._action_rect = pygame.Rect(0, 0, 0, 0)
            return

        board_cx = self._bx + (self.W * self.CELL) // 2
        board_cy = self._by + (self.H * self.CELL) // 2

        if not self.alive:
            cw, ch = 300, 178
            title = "¡Victoria!" if self.won else "Fin del juego"
            title_col = (110, 248, 164) if self.won else ((255, 95, 87) if not contrast else (255, 255, 0))
            sub = "Puntos: %d   •   Récord: %d" % (self.score, self.best)
            hint = "Enter o Espacio para jugar otra vez"
            btn_txt = "Jugar otra vez"
        elif not self.started:
            cw, ch = 300, 174
            title = "Serpiente"
            title_col = (255, 255, 255) if contrast else (240, 254, 246)
            sub = "Flechas o WASD para empezar"
            hint = "P / Espacio: pausa   •   R: reiniciar"
            btn_txt = "Empezar"
        else:
            cw, ch = 274, 156
            title = "En pausa"
            title_col = (255, 255, 0) if contrast else (240, 254, 246)
            sub = "Puntos: %d   •   Récord: %d" % (self.score, self.best)
            hint = "P o Espacio para continuar  •  R reiniciar"
            btn_txt = "Continuar"

        cx = board_cx - cw // 2
        cy = board_cy - ch // 2

        card_tint = None if contrast else (14, 34, 25, 224)
        card = glass.panel(cw, ch, radius=16, alpha=224, tint=card_tint, border=True)
        surf.blit(card, (cx, cy))

        # Status accent dot or badge
        f_title = ui.font(18, bold=True)
        f_sub = ui.font(13)
        f_hint = ui.font(11)
        f_btn = ui.font(13, bold=True)

        ui.text(surf, title, board_cx, cy + 16, title_col, f_title, center=True)

        y_off = cy + 48
        if not self.alive and self.new_best and not contrast:
            badge_r = (board_cx - 58, y_off - 2, 116, 20)
            ui.box(surf, badge_r, (254, 198, 56, 38), (254, 210, 92, 180), radius=10)
            ui.text(surf, "¡Nuevo récord!", board_cx, y_off, (254, 220, 112), ui.font(11, bold=True), center=True)
            y_off += 25
        elif not self.started and self.best > 0:
            best_col = (255, 255, 0) if contrast else (254, 214, 98)
            ui.text(surf, "Récord actual: %d" % self.best, board_cx, y_off, best_col, ui.font(12, bold=True), center=True)
            y_off += 22

        sub_col = (255, 255, 255) if contrast else (206, 234, 218)
        hint_col = (230, 230, 120) if contrast else (144, 188, 164)
        ui.text(surf, sub, board_cx, y_off, sub_col, f_sub, max_w=cw - 24, center=True)

        bw, bh = 156, 32
        bx = board_cx - bw // 2
        by = cy + ch - 62
        self._action_rect = pygame.Rect(bx, by, bw, bh)

        if contrast:
            b_fill = (80, 80, 80) if self._hover_action else (0, 0, 0)
            b_border = (255, 255, 255)
            b_txt_col = (255, 255, 255)
        else:
            b_fill = (62, 196, 118, 255) if self._hover_action else (42, 168, 96, 255)
            b_border = (165, 248, 198, 190)
            b_txt_col = (250, 255, 252)
        ui.box(surf, self._action_rect, b_fill, b_border, radius=12)
        ui.text(surf, btn_txt, board_cx, by + 8, b_txt_col, f_btn, center=True)

        ui.text(surf, hint, board_cx, cy + ch - 23, hint_col, f_hint, max_w=cw - 20, center=True)

    def draw(self, surf):
        contrast = glass.is_contrast()
        surf.blit(self._ensure_bg(), (0, 0))
        self._draw_hud(surf, contrast)

        if self.food is not None:
            c = self.CELL
            fx = self._bx + self.food[0] * c + c // 2
            fy = self._by + self.food[1] * c + c // 2
            phase = (time.ticks_ms() // 150) % 6 if (self.started and not self.paused and self.alive) else 2
            apple = _apple_sprite(phase, contrast)
            surf.blit(apple, (fx - 18, fy - 18))

        self._draw_snake(surf, contrast)
        self._draw_overlay(surf, contrast)

    def _trigger_overlay_action(self):
        if not self.alive:
            self.reset()
            _sfx("click")
            return True
        if not self.started:
            self.started = True
            self._armed = False
            _sfx("click")
            return True
        if self.paused:
            return self._toggle_pause()
        return False

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            hp = self.alive and self.started and ui.inside(self._pause_rect, pos)
            ha = (not self.alive or not self.started or self.paused) and ui.inside(self._action_rect, pos)
            if hp != self._hover_pause or ha != self._hover_action:
                self._hover_pause = hp
                self._hover_action = ha
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and getattr(ev, "button", 1) == 1:
            if self.alive and self.started and ui.inside(self._pause_rect, pos):
                return self._toggle_pause()
            if (not self.alive or not self.started or self.paused) and ui.inside(self._action_rect, pos):
                return self._trigger_overlay_action()
            return False

        if ev.type != pygame.KEYDOWN:
            return False

        key = ev.key
        if key in _DIRS:
            if not self.alive:
                return False
            d = _DIRS[key]
            if not self.started:
                self.started = True
                self._armed = False
                self._enqueue_dir(d)
                return True
            if self.paused:
                self.paused = False
                self._armed = True
                self.next = _ticks_add(time.ticks_ms(), max(40, self.speed // 2))
                self._enqueue_dir(d)
                return True
            self._enqueue_dir(d)
            return True

        if key == pygame.K_p:
            return self._toggle_pause()

        if key == pygame.K_SPACE:
            if not self.alive:
                self.reset()
                _sfx("click")
                return True
            if not self.started:
                self.started = True
                self._armed = False
                _sfx("click")
                return True
            return self._toggle_pause()

        if key == pygame.K_RETURN:
            if not self.alive:
                self.reset()
                _sfx("click")
                return True
            if not self.started:
                self.started = True
                self._armed = False
                _sfx("click")
                return True
            if self.paused:
                return self._toggle_pause()
            return False

        if key == pygame.K_r:
            if self.started or not self.alive:
                self.reset()
                _sfx("click")
                return True
            return False

        return False
