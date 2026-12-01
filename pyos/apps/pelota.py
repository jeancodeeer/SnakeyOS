# pyos-app
# name: Pelota
# icon: pelota
# mode: fullscreen
#
# Pelota — Liquid Glass Bounce & Breakout Arcade.
# Mouse or Left/Right/A/D moves the paddle; Space/Enter/Click launches;
# P pauses, R restarts, Space/Enter restarts on Game Over, Esc or Ctrl+Q quits.
import math
import os
import time
import pygame
from pygame.constants import SRCALPHA

try:
    from desktop import theme as T, ui, glass
except Exception:
    T = ui = glass = None

_BEST_PATH = "/disk/etc/pelota_best.txt"
_HUD_H = 52
_BALL_R = 7

# Neon / Liquid Glass brick palette (RGB)
_BRICK_COLORS = (
    (255, 82, 114),   # Ruby Coral
    (255, 166, 54),   # Sunset Amber
    (250, 214, 72),   # Solar Gold
    (52, 220, 142),   # Emerald Mint
    (48, 206, 252),   # Electric Cyan
    (158, 110, 255),  # Royal Violet
    (244, 114, 208),  # Neon Magenta
)

_CONTRAST_COLORS = (
    (255, 70, 90),
    (255, 180, 0),
    (255, 255, 60),
    (60, 255, 140),
    (60, 230, 255),
    (200, 130, 255),
    (255, 120, 220),
)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _ticks_ms():
    fn = getattr(time, "ticks_ms", None)
    if fn is not None:
        return fn()
    return int(time.time() * 1000)


def _ticks_diff(a, b):
    fn = getattr(time, "ticks_diff", None)
    if fn is not None:
        return fn(a, b)
    return a - b


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _clamp_c(v):
    return 0 if v < 0 else (255 if v > 255 else int(v))


def _load_best():
    try:
        with open(_BEST_PATH, "r") as f:
            val = int(f.read().strip())
            return val if val > 0 else 0
    except (OSError, ValueError):
        return 0


def _save_best(val):
    try:
        os.stat("/disk")
    except OSError:
        return False
    try:
        os.mkdir("/disk/etc")
    except OSError:
        pass
    try:
        with open(_BEST_PATH, "w") as f:
            f.write(str(int(val)))
        return True
    except OSError:
        return False


def _is_contrast():
    return getattr(T, "mode", "claro") == "contraste" if T is not None else False


def _ctrl_down(ev):
    if ui is not None:
        try:
            return ui.ctrl(ev)
        except Exception:
            pass
    mods = getattr(ev, "mod", 0) or pygame.key.get_mods()
    return bool(mods & getattr(pygame, "KMOD_CTRL", 0x00C0))


def _key_down(keys, code):
    if code is None or code < 0:
        return False
    try:
        return bool(keys[code])
    except (IndexError, KeyError, TypeError):
        return False


class _FallbackUI:
    """Minimal cached font/text/box helpers if desktop.ui is unavailable."""

    def __init__(self):
        self._fonts = {}
        self._text = {}
        self._boxes = {}

    def font(self, size=13, bold=False, mono=False):
        key = (size, bold, mono)
        f = self._fonts.get(key)
        if f is None:
            pygame.font.init()
            f = pygame.font.SysFont("mono" if mono else "sans", size, bold)
            self._fonts[key] = f
        return f

    def width(self, s, f=None):
        f = f or self.font(13)
        return f.size(s)[0] if s else 0

    def text(self, surf, s, x, y, color=(255, 255, 255), f=None, max_w=None, center=False):
        if not s:
            return 0
        f = f or self.font(13)
        c_key = tuple(color)
        key = (s, c_key, id(f))
        img = self._text.get(key)
        if img is None:
            if len(self._text) > 400:
                self._text.clear()
            img = f.render(s, True, color)
            self._text[key] = img
        if center:
            x -= img.get_width() // 2
        surf.blit(img, (x, y))
        return img.get_width()

    def box(self, surf, rect, fill, border=None, radius=8):
        r = pygame.Rect(rect)
        if r.w <= 0 or r.h <= 0:
            return
        key = (r.w, r.h, tuple(fill), tuple(border) if border else None, radius)
        cached = self._boxes.get(key)
        if cached is None:
            if len(self._boxes) > 64:
                self._boxes.clear()
            cached = pygame.Surface((r.w, r.h), SRCALPHA)
            cached.fill((0, 0, 0, 0))
            rad = min(radius, r.w // 2, r.h // 2)
            pygame.draw.rect(cached, fill, (0, 0, r.w, r.h), 0, rad)
            if border is not None:
                pygame.draw.rect(cached, border, (0, 0, r.w, r.h), 1, rad)
            self._boxes[key] = cached
        surf.blit(cached, r.topleft)


class PelotaGame:
    """Self-contained Bounce & Breakout arcade engine with zero per-frame allocations."""

    def __init__(self, screen):
        self.screen = screen
        self._ui = ui if ui is not None else _FallbackUI()
        self.w, self.h = screen.get_size()
        self.contrast = _is_contrast()

        self._bg_surf = None
        self._bg_key = None
        self._brick_cache = {}
        self._paddle_cache = {}
        self._panel_cache = {}
        self._ball_surf = None
        self._trail_surfs = []
        self._life_pip_surf = None
        self._build_ball_sprites()

        self.best = _load_best()
        self._best_dirty = False
        self._last_click_ms = 0

        self.play = pygame.Rect(0, 0, 100, 100)
        self._pause_rect = pygame.Rect(0, 0, 0, 0)
        self._hover_pause = False

        self.held_left = False
        self.held_right = False

        self.particles = []
        self.trail = []
        self._trail_accum_ms = 0
        self.paddle_flash_ms = 0
        self.banner_ms = 0
        self.banner_text = ""

        self._update_layout(self.w, self.h, reset_pos=True)
        self.reset_game()

    # ---- cached sprite builders (never called in tight per-frame draw loop) ----
    def _build_ball_sprites(self):
        c = 18
        bs = pygame.Surface((36, 36), SRCALPHA)
        bs.fill((0, 0, 0, 0))
        if self.contrast:
            pygame.draw.circle(bs, (110, 240, 255, 90), (c, c), 13)
            pygame.draw.circle(bs, (255, 255, 255, 255), (c, c), _BALL_R)
            pygame.draw.circle(bs, (255, 255, 0, 220), (c - 2, c - 2), 2)
        else:
            pygame.draw.circle(bs, (64, 210, 255, 30), (c, c), 16)
            pygame.draw.circle(bs, (90, 222, 255, 68), (c, c), 12)
            pygame.draw.circle(bs, (185, 244, 255, 130), (c, c), 9)
            pygame.draw.circle(bs, (245, 252, 255, 255), (c, c), _BALL_R)
            pygame.draw.circle(bs, (255, 255, 255, 255), (c - 2, c - 2), 2)
        self._ball_surf = bs

        self._trail_surfs = []
        specs = (
            (6, 135, (140, 232, 255)),
            (5, 105, (112, 220, 255)),
            (5, 80, (86, 206, 252)),
            (4, 60, (70, 186, 246)),
            (3, 44, (62, 168, 240)),
            (3, 30, (56, 148, 228)),
            (2, 18, (50, 128, 214)),
        )
        for rad, alpha, col in specs:
            sz = rad * 2 + 4
            ts = pygame.Surface((sz, sz), SRCALPHA)
            ts.fill((0, 0, 0, 0))
            if self.contrast:
                pygame.draw.circle(ts, (120, 245, 255, min(255, alpha + 40)), (sz // 2, sz // 2), rad)
            else:
                pygame.draw.circle(ts, (col[0], col[1], col[2], alpha), (sz // 2, sz // 2), rad)
            self._trail_surfs.append(ts)

        pip = pygame.Surface((14, 14), SRCALPHA)
        pip.fill((0, 0, 0, 0))
        if self.contrast:
            pygame.draw.circle(pip, (255, 255, 255, 255), (7, 7), 5)
        else:
            pygame.draw.circle(pip, (72, 212, 255, 90), (7, 7), 6)
            pygame.draw.circle(pip, (238, 248, 255, 255), (7, 7), 4)
            pygame.draw.circle(pip, (255, 255, 255, 255), (6, 6), 1)
        self._life_pip_surf = pip

    def _get_bg(self):
        key = (self.w, self.h, self.contrast)
        if self._bg_surf is not None and self._bg_key == key:
            return self._bg_surf

        w, h = self.w, self.h
        surf = pygame.Surface((w, h))
        if self.contrast:
            surf.fill((0, 0, 0))
            hud_fill = (0, 0, 0)
            pygame.draw.rect(surf, hud_fill, (0, 0, w, _HUD_H))
            pygame.draw.line(surf, (255, 255, 255), (0, _HUD_H - 1), (w, _HUD_H - 1), 2)
            pygame.draw.rect(surf, (255, 255, 255), self.play, 1)
        else:
            # Smooth vertical midnight-glass gradient
            bands = 48
            for i in range(bands):
                t = i / (bands - 1)
                r = int(11 + 11 * t)
                g = int(15 + 13 * t)
                b = int(30 + 20 * t)
                y0 = int(i * h / bands)
                y1 = int((i + 1) * h / bands) + 1
                pygame.draw.rect(surf, (r, g, b), (0, y0, w, y1 - y0))

            # Soft ambient radial glow baked once onto background
            glow = pygame.Surface((w, h), SRCALPHA)
            glow.fill((0, 0, 0, 0))
            pygame.draw.circle(glow, (40, 128, 210, 26), (w // 4, int(h * 0.36)), int(min(w, h) * 0.42))
            pygame.draw.circle(glow, (124, 72, 210, 22), (int(w * 0.78), int(h * 0.62)), int(min(w, h) * 0.38))
            surf.blit(glow, (0, 0))

            # Subtle architectural grid inside playfield
            pr = self.play
            grid_col = (26, 34, 58)
            step = 40
            for gx in range(pr.left + step, pr.right, step):
                pygame.draw.line(surf, grid_col, (gx, pr.top + 1), (gx, pr.bottom - 1))
            for gy in range(pr.top + step, pr.bottom, step):
                pygame.draw.line(surf, grid_col, (pr.left + 1, gy), (pr.right - 1, gy))

            # Playfield glass frame (1px rim, no border_radius to keep clean & fast)
            pygame.draw.rect(surf, (58, 78, 122), pr, 1)
            pygame.draw.line(surf, (130, 174, 238), (pr.left + 1, pr.top), (pr.right - 2, pr.top))

            # Liquid Glass HUD bar baked at top
            if glass is not None:
                hud = glass.panel(w, _HUD_H, radius=0, alpha=224, tint=(15, 21, 38, 226), border=True)
                surf.blit(hud, (0, 0))
            else:
                pygame.draw.rect(surf, (16, 22, 40), (0, 0, w, _HUD_H))
                pygame.draw.line(surf, (78, 102, 148), (0, _HUD_H - 1), (w, _HUD_H - 1))

        self._bg_surf = surf
        self._bg_key = key
        return surf

    def _get_brick_surf(self, color_idx, bw, bh, hp, max_hp):
        key = (color_idx, bw, bh, hp, max_hp, self.contrast)
        surf = self._brick_cache.get(key)
        if surf is not None:
            return surf

        if len(self._brick_cache) >= 48:
            self._brick_cache.clear()

        palette = _CONTRAST_COLORS if self.contrast else _BRICK_COLORS
        base = palette[color_idx % len(palette)]
        r, g, b = base
        surf = pygame.Surface((bw, bh), SRCALPHA)
        surf.fill((0, 0, 0, 0))
        rad = min(6, bw // 4, bh // 2)

        if self.contrast:
            pygame.draw.rect(surf, (r, g, b, 255), (0, 0, bw, bh), 0, rad)
            pygame.draw.rect(surf, (255, 255, 255, 255), (0, 0, bw, bh), 1, rad)
            if hp >= 2:
                pygame.draw.rect(surf, (255, 255, 255, 255), (4, 4, bw - 8, bh - 8), 1, max(1, rad - 2))
        else:
            # Base translucent glass fill
            pygame.draw.rect(surf, (r, g, b, 232), (0, 0, bw, bh), 0, rad)
            # Bottom shading strip
            sh_h = max(3, bh // 3)
            pygame.draw.rect(
                surf,
                (_clamp_c(r * 0.62), _clamp_c(g * 0.62), _clamp_c(b * 0.62), 145),
                (1, bh - sh_h, bw - 2, sh_h),
                0,
                max(1, rad - 1),
            )
            # Top Liquid Glass specular sheen
            hi_h = max(3, bh // 2 - 1)
            pygame.draw.rect(
                surf,
                (_clamp_c(r + 70), _clamp_c(g + 70), _clamp_c(b + 70), 145),
                (2, 1, bw - 4, hi_h),
                0,
                max(1, rad - 1),
            )
            # Crisp bright glass rim
            pygame.draw.rect(surf, (255, 255, 255, 130), (0, 0, bw, bh), 1, rad)

            if hp >= 2:
                # Armored frosted inner badge
                iw = max(8, bw - 12)
                ih = max(4, bh - 10)
                pygame.draw.rect(surf, (245, 250, 255, 155), (6, 5, iw, ih), 1, max(1, rad - 2))
                pygame.draw.line(surf, (255, 255, 255, 210), (8, 3), (bw - 9, 3))
            elif max_hp >= 2:
                # Cracked glass indicator after armor breaks
                cx = bw // 2
                cy = bh // 2
                pygame.draw.line(surf, (20, 24, 38, 190), (cx - 6, 2), (cx - 1, cy), 2)
                pygame.draw.line(surf, (20, 24, 38, 190), (cx - 1, cy), (cx + 5, bh - 3), 2)
                pygame.draw.line(surf, (255, 255, 255, 175), (cx - 5, 2), (cx, cy))

        self._brick_cache[key] = surf
        return surf

    def _get_paddle_surf(self, pw, ph, flash=False):
        key = (pw, ph, bool(flash), self.contrast)
        surf = self._paddle_cache.get(key)
        if surf is not None:
            return surf

        if len(self._paddle_cache) >= 16:
            self._paddle_cache.clear()

        surf = pygame.Surface((pw, ph), SRCALPHA)
        surf.fill((0, 0, 0, 0))
        rad = ph // 2

        if self.contrast:
            fill = (255, 255, 255, 255) if flash else (255, 224, 64, 255)
            pygame.draw.rect(surf, fill, (0, 0, pw, ph), 0, rad)
            pygame.draw.rect(surf, (255, 255, 255, 255), (0, 0, pw, ph), 1, rad)
            pygame.draw.rect(surf, (0, 0, 0, 255), (pw // 2 - 12, 3, 24, ph - 6), 0, 2)
        else:
            body = (110, 232, 255, 250) if flash else (46, 178, 246, 242)
            pygame.draw.rect(surf, body, (0, 0, pw, ph), 0, rad)
            # Top specular sheen
            sheen = (255, 255, 255, 195) if flash else (225, 248, 255, 150)
            pygame.draw.rect(surf, sheen, (3, 1, pw - 6, max(3, ph // 2 - 1)), 0, max(1, rad - 1))
            # Center glowing aim pill
            cw = max(16, pw // 5)
            pygame.draw.rect(surf, (255, 255, 255, 235), (pw // 2 - cw // 2, 3, cw, ph - 6), 0, 3)
            # Crisp rim
            pygame.draw.rect(surf, (210, 244, 255, 200), (0, 0, pw, ph), 1, rad)

        self._paddle_cache[key] = surf
        return surf

    def _get_card_panel(self, w, h):
        if glass is not None:
            tint = None if self.contrast else (14, 20, 38, 224)
            return glass.panel(w, h, radius=18, alpha=224, tint=tint, border=True)
        key = (w, h, self.contrast)
        surf = self._panel_cache.get(key)
        if surf is None:
            if len(self._panel_cache) >= 12:
                self._panel_cache.clear()
            surf = pygame.Surface((w, h), SRCALPHA)
            surf.fill((0, 0, 0, 0))
            fill = (0, 0, 0, 242) if self.contrast else (14, 20, 38, 224)
            rim = (255, 255, 255, 255) if self.contrast else (180, 212, 255, 160)
            pygame.draw.rect(surf, fill, (0, 0, w, h), 0, 18)
            pygame.draw.rect(surf, rim, (0, 0, w, h), 1, 18)
            self._panel_cache[key] = surf
        return surf

    # ---- layout & level generation ----
    def _update_layout(self, w, h, reset_pos=False):
        old_play = getattr(self, "play", None)
        self.w = max(480, int(w))
        self.h = max(360, int(h))

        side_pad = 16
        top_y = _HUD_H + 10
        bot_pad = 14
        self.play = pygame.Rect(
            side_pad,
            top_y,
            max(200, self.w - side_pad * 2),
            max(180, self.h - top_y - bot_pad),
        )
        self._bg_surf = None

        lvl = getattr(self, "level", 1)
        base_pw = _clamp(int(self.play.w * 0.145), 86, 144)
        self.pw = max(72, base_pw - min(24, (lvl - 1) * 4))
        self.ph = 14
        self.py = self.play.bottom - 28

        if reset_pos or old_play is None or old_play.w <= 0:
            self.px = float(self.play.centerx)
        else:
            rel_x = (self.px - old_play.left) / max(1, old_play.w)
            self.px = _clamp(
                self.play.left + rel_x * self.play.w,
                self.play.left + self.pw * 0.5,
                self.play.right - self.pw * 0.5,
            )

        # Rescale existing bricks cleanly if resized mid-game
        if not reset_pos and hasattr(self, "bricks") and self.bricks:
            self._relayout_bricks()

        if hasattr(self, "state") and self.state == "serving":
            self.bx = self.px
            self.by = float(self.py - _BALL_R - 1)

    def resized(self, w, h):
        self._update_layout(w, h, reset_pos=False)

    def _grid_dims(self):
        cols = 10 if self.play.w < 820 else 11
        rows = min(7, 5 + (self.level - 1) // 2)
        gap_x = 6
        gap_y = 6
        margin_x = 14
        margin_top = 18
        avail_w = self.play.w - margin_x * 2 - gap_x * (cols - 1)
        bw = max(24, avail_w // cols)
        bh = _clamp(int(self.play.h * 0.044), 16, 24)
        total_w = cols * bw + (cols - 1) * gap_x
        start_x = self.play.left + (self.play.w - total_w) // 2
        start_y = self.play.top + margin_top
        return cols, rows, bw, bh, gap_x, gap_y, start_x, start_y

    def _relayout_bricks(self):
        cols, _rows, bw, bh, gap_x, gap_y, start_x, start_y = self._grid_dims()
        for b in self.bricks:
            r, c = b["row"], b["col"]
            b["x"] = start_x + c * (bw + gap_x)
            b["y"] = start_y + r * (bh + gap_y)
            b["w"] = bw
            b["h"] = bh

    def _build_level(self):
        cols, rows, bw, bh, gap_x, gap_y, start_x, start_y = self._grid_dims()
        pattern = (self.level - 1) % 4
        bricks = []
        for r in range(rows):
            for c in range(cols):
                # Pattern variations keep levels fresh
                if pattern == 1 and r == rows - 1 and (c == 0 or c == cols - 1):
                    continue
                if pattern == 2 and ((r + c) % 7 == 0 and r > 0 and r < rows - 1):
                    continue
                if pattern == 3 and r in (1, 2) and (c == cols // 2):
                    continue

                hp = 1
                if self.level >= 2 and r == 0:
                    hp = 2
                elif self.level >= 3 and r == 1 and ((c + self.level) % 2 == 0):
                    hp = 2
                elif self.level >= 5 and r == 2 and (c % 3 == 1):
                    hp = 2

                color_idx = (r + (self.level - 1)) % len(_BRICK_COLORS)
                bricks.append({
                    "row": r,
                    "col": c,
                    "x": start_x + c * (bw + gap_x),
                    "y": start_y + r * (bh + gap_y),
                    "w": bw,
                    "h": bh,
                    "hp": hp,
                    "max_hp": hp,
                    "color_idx": color_idx,
                })
        self.bricks = bricks

    def _ball_speed_for_level(self):
        base = 400.0 + min(220.0, (self.level - 1) * 26.0)
        # Scale gently with playfield diagonal so 1024x768 feels crisp like 640x480
        scale = _clamp(self.play.w / 760.0, 0.90, 1.24)
        return base * scale

    def reset_ball(self):
        self.state = "serving"
        self.bx = float(self.px)
        self.by = float(self.py - _BALL_R - 1)
        self.vx = 0.0
        self.vy = 0.0
        self.trail.clear()

    def reset_game(self):
        self.score = 0
        self.lives = 3
        self.level = 1
        self.combo = 0
        self.particles.clear()
        self.paddle_flash_ms = 0
        self.banner_ms = 1100
        self.banner_text = "LEVEL 1"
        self._update_layout(self.w, self.h, reset_pos=True)
        self._build_level()
        self.reset_ball()

    def _launch_ball(self):
        if self.state != "serving":
            return
        spd = self._ball_speed_for_level()
        # Slight horizontal launch angle based on paddle position for variety
        bias = (self.px - self.play.centerx) / max(1.0, self.play.w * 0.5)
        ang = _clamp(-bias * 0.35 + (0.28 if bias >= 0 else -0.28), -0.58, 0.58)
        if abs(ang) < 0.18:
            ang = 0.24
        self.vx = spd * math.sin(ang)
        self.vy = -spd * math.cos(ang)
        self.state = "playing"
        self.trail.clear()
        self._play_click()

    def _play_click(self):
        now = _ticks_ms()
        if _ticks_diff(now, self._last_click_ms) >= 24:
            self._last_click_ms = now
            _sfx("click")

    def _spawn_sparks(self, x, y, color, count=6):
        # Deterministic angular spread — no random import needed, zero Surface allocs
        for i in range(count):
            if len(self.particles) >= 48:
                self.particles.pop(0)
            ang = (i / max(1, count)) * 6.28318 + ((x + y) % 7) * 0.14
            spd = 95.0 + (i % 3) * 60.0
            self.particles.append([
                float(x),
                float(y),
                math.cos(ang) * spd,
                math.sin(ang) * spd,
                0,
                340 + (i % 2) * 90,
                color,
            ])

    # ---- events & update ----
    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            return False

        if ev.type == getattr(pygame, "VIDEORESIZE", -1):
            self.screen = pygame.display.get_surface() or self.screen
            self.resized(ev.w, ev.h)
            return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE or (k == pygame.K_q and _ctrl_down(ev)):
                return False

            if k in (pygame.K_LEFT, getattr(pygame, "K_a", -1)):
                self.held_left = True
            elif k in (pygame.K_RIGHT, getattr(pygame, "K_d", -1)):
                self.held_right = True
            elif k == getattr(pygame, "K_p", -1):
                if self.state in ("playing", "serving"):
                    self._prev_state = self.state
                    self.state = "paused"
                    self._play_click()
                elif self.state == "paused":
                    self.state = getattr(self, "_prev_state", "playing")
                    self._play_click()
            elif k == getattr(pygame, "K_r", -1):
                self._play_click()
                self.save_if_dirty()
                self.reset_game()
            elif k in (pygame.K_SPACE, pygame.K_RETURN):
                if self.state == "serving":
                    self._launch_ball()
                elif self.state == "gameover":
                    self._play_click()
                    self.reset_game()
                elif self.state == "paused":
                    self.state = getattr(self, "_prev_state", "playing")
                    self._play_click()
            elif k in (pygame.K_UP, getattr(pygame, "K_w", -1)):
                if self.state == "serving":
                    self._launch_ball()

        elif ev.type == pygame.KEYUP:
            k = ev.key
            if k in (pygame.K_LEFT, getattr(pygame, "K_a", -1)):
                self.held_left = False
            elif k in (pygame.K_RIGHT, getattr(pygame, "K_d", -1)):
                self.held_right = False

        elif ev.type == pygame.MOUSEMOTION:
            pos = ev.pos
            self._hover_pause = self._pause_rect.collidepoint(pos)
            if self.state in ("playing", "serving"):
                half = self.pw * 0.5
                self.px = _clamp(float(pos[0]), self.play.left + half, self.play.right - half)
                if self.state == "serving":
                    self.bx = self.px

        elif ev.type == pygame.MOUSEBUTTONDOWN and getattr(ev, "button", 1) == 1:
            pos = ev.pos
            if self._pause_rect.collidepoint(pos):
                if self.state in ("playing", "serving"):
                    self._prev_state = self.state
                    self.state = "paused"
                    self._play_click()
                elif self.state == "paused":
                    self.state = getattr(self, "_prev_state", "playing")
                    self._play_click()
            elif self.state == "serving" and self.play.collidepoint(pos):
                self._launch_ball()
            elif self.state == "gameover":
                self._play_click()
                self.reset_game()
            elif self.state == "paused":
                self.state = getattr(self, "_prev_state", "playing")
                self._play_click()

        return True

    def update(self, dt_ms):
        dt = dt_ms / 1000.0

        # Refresh theme contrast dynamically if changed
        c_now = _is_contrast()
        if c_now != self.contrast:
            self.contrast = c_now
            self._bg_surf = None
            self._brick_cache.clear()
            self._paddle_cache.clear()
            self._build_ball_sprites()

        if self.paddle_flash_ms > 0:
            self.paddle_flash_ms = max(0, self.paddle_flash_ms - dt_ms)
        if self.banner_ms > 0:
            self.banner_ms = max(0, self.banner_ms - dt_ms)

        # Update sparks
        if self.particles:
            alive = []
            for p in self.particles:
                p[4] += dt_ms
                if p[4] < p[5]:
                    p[0] += p[2] * dt
                    p[1] += p[3] * dt
                    p[3] += 260.0 * dt
                    alive.append(p)
            self.particles = alive

        if self.state in ("paused", "gameover"):
            return

        # Smooth keyboard paddle movement
        keys = pygame.key.get_pressed()
        move_l = self.held_left or _key_down(keys, pygame.K_LEFT) or _key_down(keys, getattr(pygame, "K_a", -1))
        move_r = self.held_right or _key_down(keys, pygame.K_RIGHT) or _key_down(keys, getattr(pygame, "K_d", -1))
        dir_x = (1 if move_r else 0) - (1 if move_l else 0)
        pad_vx = dir_x * (640.0 * _clamp(self.play.w / 720.0, 0.85, 1.3))
        if dir_x != 0:
            half = self.pw * 0.5
            self.px = _clamp(self.px + pad_vx * dt, self.play.left + half, self.play.right - half)

        if self.state == "serving":
            self.bx = self.px
            self.by = float(self.py - _BALL_R - 1)
            return

        # Trail sampling (~14ms spacing for smooth ribbon)
        self._trail_accum_ms += dt_ms
        if self._trail_accum_ms >= 14:
            self._trail_accum_ms = 0
            self.trail.insert(0, (self.bx, self.by))
            if len(self.trail) > len(self._trail_surfs):
                self.trail.pop()

        # Sub-stepped ball physics (zero tunneling)
        dist = math.hypot(self.vx * dt, self.vy * dt)
        steps = max(1, min(12, int(math.ceil(dist / 4.0))))
        step_dt = dt / steps

        r = _BALL_R
        left_b = self.play.left + r + 1
        right_b = self.play.right - r - 1
        top_b = self.play.top + r + 1
        pad_left = self.px - self.pw * 0.5
        pad_right = self.px + self.pw * 0.5
        pad_top = float(self.py)
        pad_bot = float(self.py + self.ph)

        for _ in range(steps):
            self.bx += self.vx * step_dt
            self.by += self.vy * step_dt

            # Wall collisions
            if self.bx <= left_b:
                self.bx = left_b
                self.vx = abs(self.vx)
                self._play_click()
            elif self.bx >= right_b:
                self.bx = right_b
                self.vx = -abs(self.vx)
                self._play_click()

            if self.by <= top_b:
                self.by = top_b
                self.vy = abs(self.vy)
                self._play_click()

            # Paddle collision
            if self.vy > 0.0 and self.by + r >= pad_top and self.by - r <= pad_bot:
                cx = _clamp(self.bx, pad_left, pad_right)
                cy = _clamp(self.by, pad_top, pad_bot)
                dx = self.bx - cx
                dy = self.by - cy
                if dx * dx + dy * dy <= r * r and self.by <= pad_top + self.ph * 0.65:
                    self.by = pad_top - r - 0.5
                    rel = _clamp((self.bx - self.px) / max(1.0, self.pw * 0.5), -1.0, 1.0)
                    ang = rel * 1.08 + _clamp(pad_vx * 0.00025, -0.12, 0.12)
                    ang = _clamp(ang, -1.14, 1.14)
                    spd = self._ball_speed_for_level()
                    self.vx = spd * math.sin(ang)
                    self.vy = -spd * math.cos(ang)
                    if abs(self.vy) < spd * 0.34:
                        self.vy = -spd * 0.34
                    self.combo = 0
                    self.paddle_flash_ms = 130
                    self._play_click()

            # Brick collision (at most 1 brick per substep)
            hit_idx = -1
            for idx, b in enumerate(self.bricks):
                bx0, by0, bw, bh = b["x"], b["y"], b["w"], b["h"]
                if self.bx + r < bx0 or self.bx - r > bx0 + bw or self.by + r < by0 or self.by - r > by0 + bh:
                    continue
                cx = _clamp(self.bx, bx0, bx0 + bw)
                cy = _clamp(self.by, by0, by0 + bh)
                dx = self.bx - cx
                dy = self.by - cy
                if dx * dx + dy * dy <= r * r:
                    hit_idx = idx
                    ox = (bw * 0.5 + r) - abs(self.bx - (bx0 + bw * 0.5))
                    oy = (bh * 0.5 + r) - abs(self.by - (by0 + bh * 0.5))
                    if ox < oy:
                        if self.bx < bx0 + bw * 0.5:
                            self.bx = bx0 - r - 0.5
                            self.vx = -abs(self.vx)
                        else:
                            self.bx = bx0 + bw + r + 0.5
                            self.vx = abs(self.vx)
                    else:
                        if self.by < by0 + bh * 0.5:
                            self.by = by0 - r - 0.5
                            self.vy = -abs(self.vy)
                        else:
                            self.by = by0 + bh + r + 0.5
                            self.vy = abs(self.vy)
                    # Prevent flat horizontal bounce lock
                    spd = math.hypot(self.vx, self.vy)
                    if spd > 1.0 and abs(self.vy) < spd * 0.24:
                        sign_y = -1.0 if self.vy < 0 else 1.0
                        sign_x = -1.0 if self.vx < 0 else 1.0
                        self.vy = sign_y * spd * 0.26
                        self.vx = sign_x * math.sqrt(max(1.0, spd * spd - self.vy * self.vy))
                    break

            if hit_idx >= 0:
                b = self.bricks[hit_idx]
                b["hp"] -= 1
                self.combo = min(8, self.combo + 1)
                palette = _CONTRAST_COLORS if self.contrast else _BRICK_COLORS
                bcol = palette[b["color_idx"] % len(palette)]
                cx_b = b["x"] + b["w"] * 0.5
                cy_b = b["y"] + b["h"] * 0.5
                if b["hp"] <= 0:
                    self.bricks.pop(hit_idx)
                    self.score += 10 * self.combo
                    self._spawn_sparks(cx_b, cy_b, bcol, count=7)
                    _sfx("point")
                else:
                    self.score += 5 * self.combo
                    self._spawn_sparks(cx_b, cy_b, (235, 248, 255), count=3)
                    self._play_click()

                if self.score > self.best:
                    self.best = self.score
                    self._best_dirty = True

                if not self.bricks:
                    self.score += 100 * self.level
                    if self.score > self.best:
                        self.best = self.score
                        self._best_dirty = True
                    self.save_if_dirty()
                    self.level += 1
                    self.banner_ms = 1400
                    self.banner_text = "LEVEL %d" % self.level
                    _sfx("point")
                    self._update_layout(self.w, self.h, reset_pos=False)
                    self._build_level()
                    self.reset_ball()
                    return

            # Miss bottom check
            if self.by - r > self.play.bottom:
                self.lives -= 1
                self.combo = 0
                self.trail.clear()
                _sfx("gameover")
                if self.lives <= 0:
                    self.state = "gameover"
                    self.save_if_dirty()
                else:
                    self.reset_ball()
                return

    # ---- drawing (zero per-frame Surface allocations) ----
    def _draw_hud(self):
        scr = self.screen
        u = self._ui
        w = self.w
        contrast = self.contrast

        if contrast:
            pill_fill = (0, 0, 0)
            pill_border = (255, 255, 255)
            lbl_col = (230, 230, 120)
            val_col = (255, 255, 255)
            best_col = (255, 255, 0)
            lvl_col = (120, 230, 255)
            combo_col = (255, 200, 60) if self.combo >= 2 else (175, 175, 175)
        else:
            pill_fill = (24, 34, 60, 195)
            pill_border = (96, 134, 202, 118)
            lbl_col = (148, 174, 222)
            val_col = (242, 248, 255)
            best_col = (254, 214, 92)
            lvl_col = (94, 216, 255)
            combo_col = (72, 240, 176) if self.combo >= 2 else (140, 160, 198)

        f_lbl = u.font(10, bold=True)
        f_val = u.font(14, bold=True)

        pad = 10
        gap = 6
        pause_w = 72 if w >= 740 else 52
        avail = max(240, w - pad * 2 - pause_w - gap * 5)
        w_score = int(avail * 0.23)
        w_best = int(avail * 0.23)
        w_lvl = int(avail * 0.14)
        w_combo = int(avail * 0.18)
        w_lives = avail - w_score - w_best - w_lvl - w_combo

        combo_str = "x%d" % max(1, self.combo)
        x = pad
        stats = (
            (w_score, "SCORE", "%d" % self.score, val_col),
            (w_best, "BEST", "%d" % self.best, best_col),
            (w_lvl, "LEVEL", "%d" % self.level, lvl_col),
            (w_combo, "COMBO", combo_str, combo_col),
        )
        for pw, label, val, vcol in stats:
            c_border = (72, 224, 168, 175) if (label == "COMBO" and self.combo >= 2 and not contrast) else pill_border
            u.box(scr, (x, 10, pw, 32), pill_fill, c_border, radius=10)
            lw = u.width(label, f_lbl)
            u.text(scr, label, x + 9, 19, lbl_col, f_lbl)
            u.text(scr, val, x + lw + 15, 16, vcol, f_val, max_w=max(16, pw - lw - 20))
            x += pw + gap

        # Lives pill with glowing mini ball pips
        u.box(scr, (x, 10, w_lives, 32), pill_fill, pill_border, radius=10)
        u.text(scr, "LIVES", x + 9, 19, lbl_col, f_lbl)
        pip_x = x + u.width("LIVES", f_lbl) + 14
        for i in range(max(0, self.lives)):
            if pip_x + 14 <= x + w_lives - 6:
                scr.blit(self._life_pip_surf, (pip_x, 19))
                pip_x += 16
        x += w_lives + gap

        # Pause pill button
        self._pause_rect = pygame.Rect(w - pad - pause_w, 10, pause_w, 32)
        if contrast:
            p_fill = (60, 60, 60) if self._hover_pause else (0, 0, 0)
            p_border = (255, 255, 255)
            p_col = (255, 255, 0) if self.state == "paused" else (255, 255, 255)
        elif self.state == "paused":
            p_fill = (52, 168, 232, 235) if self._hover_pause else (40, 146, 212, 220)
            p_border = (180, 236, 255, 190)
            p_col = (248, 252, 255)
        else:
            p_fill = (36, 52, 90, 220) if self._hover_pause else (26, 38, 68, 200)
            p_border = (116, 154, 224, 140)
            p_col = (228, 240, 255)
        u.box(scr, self._pause_rect, p_fill, p_border, radius=10)
        p_txt = "GO" if self.state == "paused" else ("PAUSE" if pause_w >= 64 else "II")
        u.text(scr, p_txt, self._pause_rect.centerx, 18, p_col, u.font(11, bold=True), center=True)

    def _draw_overlay(self):
        scr = self.screen
        u = self._ui
        cx = self.play.centerx
        cy = self.play.centery
        contrast = self.contrast

        if self.state == "serving":
            if self.banner_ms > 0 and self.banner_text:
                bw = 180
                bh = 44
                bx = cx - bw // 2
                by = cy + 28
                scr.blit(self._get_card_panel(bw, bh), (bx, by))
                u.text(scr, self.banner_text, cx, by + 11, (94, 220, 255) if not contrast else (255, 255, 0),
                       u.font(18, bold=True), center=True)
            hint_w = min(self.play.w - 32, 330)
            hint_h = 34
            hx = cx - hint_w // 2
            hy = self.py - 68
            fill = (0, 0, 0) if contrast else (18, 26, 48, 210)
            border = (255, 255, 255) if contrast else (112, 168, 245, 150)
            u.box(scr, (hx, hy, hint_w, hint_h), fill, border, radius=14)
            u.text(scr, "SPACE / CLICK TO LAUNCH   (ESC: EXIT)", cx, hy + 10,
                   (255, 255, 255) if contrast else (222, 236, 255), u.font(12, bold=True), center=True)
            return

        if self.state == "paused":
            cw, ch = 310, 156
            ox, oy = cx - cw // 2, cy - ch // 2
            scr.blit(self._get_card_panel(cw, ch), (ox, oy))
            u.text(scr, "PAUSED", cx, oy + 26, (255, 255, 0) if contrast else (240, 248, 255),
                   u.font(24, bold=True), center=True)
            u.text(scr, "P / Space / Click to resume", cx, oy + 72,
                   (255, 255, 255) if contrast else (188, 210, 244), u.font(13), center=True)
            u.text(scr, "R: Restart   |   Esc / Ctrl+Q: Quit", cx, oy + 104,
                   (230, 230, 120) if contrast else (142, 166, 206), u.font(12), center=True)
            return

        if self.state == "gameover":
            cw, ch = 340, 206
            ox, oy = cx - cw // 2, cy - ch // 2
            scr.blit(self._get_card_panel(cw, ch), (ox, oy))
            u.text(scr, "GAME OVER", cx, oy + 24, (255, 95, 95), u.font(26, bold=True), center=True)
            u.text(scr, "SCORE %d   |   BEST %d" % (self.score, self.best), cx, oy + 72,
                   (255, 255, 255) if contrast else (242, 248, 255), u.font(15, bold=True), center=True)
            u.text(scr, "LEVEL %d" % self.level, cx, oy + 100,
                   (120, 230, 255) if not contrast else (255, 255, 0), u.font(13, bold=True), center=True)
            btn_w, btn_h = 220, 34
            u.box(scr, (cx - btn_w // 2, oy + 132, btn_w, btn_h),
                  (0, 0, 0) if contrast else (46, 152, 238, 235),
                  (255, 255, 255) if contrast else (180, 230, 255, 190), radius=12)
            u.text(scr, "SPACE / ENTER: PLAY AGAIN", cx, oy + 142, (255, 255, 255), u.font(12, bold=True), center=True)
            u.text(scr, "Esc or Ctrl+Q to exit", cx, oy + 176,
                   (230, 230, 120) if contrast else (142, 166, 206), u.font(11), center=True)

    def draw(self):
        scr = self.screen
        scr.blit(self._get_bg(), (0, 0))

        # Bricks (all cached Surfaces)
        for b in self.bricks:
            bs = self._get_brick_surf(b["color_idx"], b["w"], b["h"], b["hp"], b["max_hp"])
            scr.blit(bs, (b["x"], b["y"]))

        # Sparks (simple integer rects, zero Surface allocs)
        for p in self.particles:
            sz = 4 if p[4] < p[5] // 2 else 2
            pygame.draw.rect(scr, p[6], (int(p[0]) - sz // 2, int(p[1]) - sz // 2, sz, sz))

        # Ball trail (pre-rendered cached SRCALPHA circles)
        for i, (tx, ty) in enumerate(self.trail):
            ts = self._trail_surfs[i]
            scr.blit(ts, (int(tx) - ts.get_width() // 2, int(ty) - ts.get_height() // 2))

        # Ball glow + core (pre-rendered cached SRCALPHA sprite)
        scr.blit(self._ball_surf, (int(self.bx) - 18, int(self.by) - 18))

        # Paddle (cached capsule sprite)
        ps = self._get_paddle_surf(self.pw, self.ph, flash=(self.paddle_flash_ms > 0))
        scr.blit(ps, (int(self.px - self.pw * 0.5), self.py))

        self._draw_hud()
        if self.state != "playing":
            self._draw_overlay()

    def save_if_dirty(self):
        if self._best_dirty:
            if _save_best(self.best):
                self._best_dirty = False


def main():
    pygame.init()
    screen = pygame.display.get_surface()
    if screen is None:
        try:
            screen = pygame.display.set_mode((800, 600))
        except Exception:
            screen = pygame.display.set_mode((640, 480))
    pygame.display.set_caption("Pelota")

    clock = pygame.time.Clock()
    game = PelotaGame(screen)
    prev_ms = _ticks_ms()
    running = True

    while running:
        for ev in pygame.event.get():
            if not game.handle_event(ev):
                running = False
                break
        if not running:
            break

        now_ms = _ticks_ms()
        dt_ms = _ticks_diff(now_ms, prev_ms)
        prev_ms = now_ms
        if dt_ms < 1:
            dt_ms = 1
        elif dt_ms > 45:
            dt_ms = 45

        game.update(dt_ms)
        game.draw()
        pygame.display.flip()
        clock.tick(60)

    game.save_if_dirty()
    pygame.quit()


if __name__ == "__main__":
    main()
