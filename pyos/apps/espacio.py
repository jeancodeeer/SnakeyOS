# pyos-app
# name: Espacio
# icon: espacio
# mode: fullscreen
#
# Space shooter for SnakeyOS.
# Arrows/WASD move, Space/Z fires, P pauses, Enter/Space starts, Esc or Ctrl+Q quits.
import math
import os
import time
import pygame
from pygame.constants import SRCALPHA

try:
    from desktop import glass as _glass
except Exception:
    _glass = None

_ticks_ms = getattr(time, "ticks_ms", None)
_ticks_diff = getattr(time, "ticks_diff", None)
if _ticks_ms is None or _ticks_diff is None:
    def ticks_ms():
        return int(time.time() * 1000)

    def ticks_diff(a, b):
        return a - b
else:
    ticks_ms = _ticks_ms
    ticks_diff = _ticks_diff

BEST_PATH = "/disk/etc/espacio_best.txt"

# Palette (high-contrast deep space + Liquid Glass accents)
BG_COLOR = (7, 10, 20)
C_TEXT = (244, 247, 255)
C_MUTED = (164, 178, 208)
C_CYAN = (84, 224, 255)
C_GOLD = (255, 206, 84)
C_CORAL = (255, 96, 108)
C_GREEN = (74, 232, 148)
C_VIOLET = (188, 124, 255)
C_ORANGE = (255, 148, 66)

HUD_Y = 10
HUD_H = 38


class _Rng:
    """Tiny deterministic-capable LCG PRNG safe for MicroPython 1.25."""

    def __init__(self, seed):
        self.state = (seed & 0xFFFFFFFF) or 1

    def next_u32(self):
        self.state = (self.state * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.state

    def rand(self):
        return (self.next_u32() >> 8) / 16777216.0

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self.rand()

    def randint(self, lo, hi):
        if hi <= lo:
            return lo
        return lo + (self.next_u32() % (hi - lo + 1))


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _load_best():
    try:
        with open(BEST_PATH, "r") as f:
            val = int(f.read().strip())
            return val if val > 0 else 0
    except Exception:
        return 0


def _save_best(score):
    try:
        cur = ""
        for part in ("disk", "etc"):
            cur += "/" + part
            try:
                os.mkdir(cur)
            except Exception:
                pass
        with open(BEST_PATH, "w") as f:
            f.write(str(int(score)))
    except Exception:
        pass


def _make_glass_panel(w, h, radius=14, tint=(14, 18, 32, 182)):
    """Return a cached/pre-rendered translucent Liquid Glass panel surface."""
    if _glass is not None:
        try:
            return _glass.panel(w, h, radius=radius, alpha=tint[3], tint=tint, border=True)
        except Exception:
            pass
    surf = pygame.Surface((w, h), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    r = min(radius, w // 2, h // 2)
    pygame.draw.rect(surf, tint, (0, 0, w, h), 0, r)
    pygame.draw.rect(surf, (255, 255, 255, 64), (0, 0, w, h), 1, r)
    return surf


def _make_planet_sprite():
    """Pre-render the ringed planet once (zero per-frame Surface allocations)."""
    surf = pygame.Surface((290, 230), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    cx, cy = 145, 115
    # Back half of ring
    pygame.draw.ellipse(surf, (190, 172, 126, 130), (5, 97, 280, 36), 3)
    # Planet body + sunlit highlight
    pygame.draw.circle(surf, (44, 54, 132, 235), (cx, cy), 86)
    pygame.draw.circle(surf, (74, 94, 188, 210), (cx - 16, cy - 16), 58)
    pygame.draw.circle(surf, (112, 136, 224, 140), (cx - 28, cy - 28), 28)
    # Front ring arc accent
    pygame.draw.ellipse(surf, (230, 208, 152, 185), (14, 101, 262, 28), 2)
    return surf


def _make_moon_sprite():
    surf = pygame.Surface((56, 56), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    pygame.draw.circle(surf, (224, 214, 186, 225), (28, 28), 24)
    pygame.draw.circle(surf, (245, 238, 216, 200), (22, 22), 14)
    pygame.draw.circle(surf, (186, 176, 152, 140), (35, 34), 6)
    pygame.draw.circle(surf, (186, 176, 152, 120), (20, 36), 4)
    return surf


class _TextAtlas:
    """Pre-rendered labels & digit glyphs for zero per-frame font allocations."""

    def __init__(self):
        self.f_title = pygame.font.SysFont("sans", 42, True)
        self.f_sub = pygame.font.SysFont("sans", 16, False)
        self.f_hud_lbl = pygame.font.SysFont("sans", 12, True)
        self.f_hud_val = pygame.font.SysFont("mono", 16, True)
        self.f_big = pygame.font.SysFont("sans", 28, True)
        self.f_btn = pygame.font.SysFont("sans", 15, True)

        self.digits_white = self._make_digits(self.f_hud_val, C_TEXT)
        self.digits_gold = self._make_digits(self.f_hud_val, C_GOLD)
        self.digits_cyan = self._make_digits(self.f_hud_val, C_CYAN)
        self.digits_big = self._make_digits(self.f_big, C_TEXT)
        self.digits_big_gold = self._make_digits(self.f_big, C_GOLD)

        self.labels = {
            "score": self.f_hud_lbl.render("SCORE", True, C_MUTED),
            "best": self.f_hud_lbl.render("BEST", True, C_MUTED),
            "wave": self.f_hud_lbl.render("WAVE", True, C_MUTED),
            "shield": self.f_hud_lbl.render("SHIELD", True, C_CYAN),
            "lives": self.f_hud_lbl.render("HULL", True, C_MUTED),
            "rapid": self.f_hud_lbl.render("RAPID", True, C_GOLD),
            "pause_hint": self.f_hud_lbl.render("[P]", True, C_MUTED),
            "title": self.f_title.render("ESPACIO", True, C_TEXT),
            "subtitle": self.f_sub.render("LIQUID GLASS SPACE SHOOTER", True, C_CYAN),
            "launch": self.f_btn.render("PRESS ENTER OR SPACE TO LAUNCH", True, C_GOLD),
            "ctrl1": self.f_sub.render("Arrows / WASD: Fly    Space / Z: Fire", True, C_MUTED),
            "ctrl2": self.f_sub.render("P: Pause    R: Restart    Esc / Ctrl+Q: Quit", True, C_MUTED),
            "paused": self.f_big.render("PAUSED", True, C_TEXT),
            "resume": self.f_btn.render("PRESS P OR SPACE TO RESUME", True, C_CYAN),
            "pause_opts": self.f_sub.render("R: Restart   •   Esc / Ctrl+Q: Quit", True, C_MUTED),
            "gameover": self.f_big.render("GAME OVER", True, C_CORAL),
            "retry": self.f_btn.render("PRESS ENTER OR SPACE TO RETRY", True, C_GOLD),
            "new_best": self.f_hud_lbl.render("NEW BEST!", True, C_GOLD),
            "best_lbl": self.f_sub.render("BEST SCORE", True, C_MUTED),
            "final_lbl": self.f_sub.render("FINAL SCORE", True, C_MUTED),
            "wave_lbl": self.f_sub.render("WAVE REACHED", True, C_MUTED),
            "wave_banner": self.f_big.render("WAVE", True, C_CYAN),
        }

    def _make_digits(self, font, color):
        glyphs = {}
        max_w = 0
        for ch in "0123456789":
            s = font.render(ch, True, color)
            glyphs[ch] = s
            if s.get_width() > max_w:
                max_w = s.get_width()
        glyphs["_w"] = max_w
        glyphs["_h"] = font.size("0")[1]
        return glyphs

    def draw_number(self, surf, num, x, y, glyphs, align="left"):
        s = str(max(0, int(num)))
        cw = glyphs["_w"]
        total_w = len(s) * cw
        if align == "right":
            x -= total_w
        elif align == "center":
            x -= total_w // 2
        for ch in s:
            g = glyphs.get(ch)
            if g is not None:
                surf.blit(g, (x + (cw - g.get_width()) // 2, y))
            x += cw
        return total_w

    def draw_centered(self, surf, key, cx, y):
        img = self.labels[key]
        surf.blit(img, (cx - img.get_width() // 2, y))


def _draw_player_ship(surf, x, y, vy, t, shield, invuln_t, rapid_t):
    """Draw player interceptor cleanly with polygons and thruster glow."""
    if invuln_t > 0.0 and int(invuln_t * 18) % 2 == 0:
        return
    tilt = max(-5.0, min(5.0, vy * 0.018))
    # Thruster flame
    flicker = 10 + 5 * math.sin(t * 28.0) + (4.0 if rapid_t > 0.0 else 0.0)
    flame_col = C_CYAN if rapid_t > 0.0 else C_ORANGE
    pygame.draw.polygon(
        surf,
        flame_col,
        [
            (int(x - 14), int(y - 5)),
            (int(x - 14 - flicker), int(y)),
            (int(x - 14), int(y + 5)),
        ],
    )
    pygame.draw.polygon(
        surf,
        (255, 240, 190),
        [
            (int(x - 13), int(y - 2)),
            (int(x - 13 - flicker * 0.5), int(y)),
            (int(x - 13), int(y + 2)),
        ],
    )
    # Main fuselage & wings
    nose_x = int(x + 20)
    tail_x = int(x - 15)
    wing_x = int(x - 19)
    pygame.draw.polygon(
        surf,
        (232, 238, 248),
        [
            (nose_x, int(y + tilt * 0.3)),
            (int(x + 2), int(y - 7 + tilt * 0.4)),
            (wing_x, int(y - 13 + tilt)),
            (tail_x, int(y - 4)),
            (tail_x, int(y + 4)),
            (wing_x, int(y + 13 + tilt)),
            (int(x + 2), int(y + 7 + tilt * 0.4)),
        ],
    )
    # Wing accent stripe
    stripe_col = C_GOLD if rapid_t > 0.0 else C_CYAN
    pygame.draw.line(surf, stripe_col, (int(x - 15), int(y - 10 + tilt * 0.8)), (int(x + 4), int(y - 4 + tilt * 0.3)), 2)
    pygame.draw.line(surf, stripe_col, (int(x - 15), int(y + 10 + tilt * 0.8)), (int(x + 4), int(y + 4 + tilt * 0.3)), 2)
    # Cockpit canopy
    pygame.draw.polygon(
        surf,
        (96, 210, 255),
        [
            (int(x + 11), int(y + tilt * 0.2)),
            (int(x + 2), int(y - 4 + tilt * 0.2)),
            (int(x - 4), int(y)),
            (int(x + 2), int(y + 4 + tilt * 0.2)),
        ],
    )
    # Shield halo
    if shield > 0:
        pulse = int(26 + math.sin(t * 7.0) * 1.5)
        rim_col = (100, 232, 255) if shield > 1 else (72, 188, 230)
        pygame.draw.circle(surf, rim_col, (int(x + 1), int(y)), pulse, 2 if shield > 1 else 1)


def _draw_enemy(surf, e, ox=0, oy=0):
    """Draw enemy ship or tumbling meteor without Surface allocations."""
    x, y = int(e["x"]) + ox, int(e["y"]) + oy
    kind = e["kind"]
    hit = e["flash"] > 0.0
    if kind == "scout":
        col = (255, 255, 255) if hit else C_CORAL
        pygame.draw.polygon(
            surf,
            col,
            [(x - 15, y), (x + 10, y - 10), (x + 5, y), (x + 10, y + 10)],
        )
        if not hit:
            pygame.draw.circle(surf, (255, 210, 180), (x - 4, y), 3)
    elif kind == "weaver":
        col = (255, 255, 255) if hit else C_VIOLET
        pygame.draw.polygon(
            surf,
            col,
            [(x - 17, y), (x, y - 13), (x + 15, y - 6), (x + 8, y), (x + 15, y + 6), (x, y + 13)],
        )
        if not hit:
            pygame.draw.circle(surf, (255, 190, 255), (x - 2, y), 4)
    elif kind == "striker":
        col = (255, 255, 255) if hit else C_ORANGE
        pygame.draw.polygon(
            surf,
            col,
            [
                (x - 20, y - 6),
                (x - 8, y - 15),
                (x + 18, y - 15),
                (x + 12, y - 5),
                (x + 12, y + 5),
                (x + 18, y + 15),
                (x - 8, y + 15),
                (x - 20, y + 6),
            ],
        )
        if not hit:
            pygame.draw.rect(surf, (255, 232, 160), (x - 11, y - 5, 11, 10), 0, 3)
    else:
        # Tumbling jagged meteor
        col = (255, 255, 255) if hit else (154, 140, 128)
        rim = (255, 255, 255) if hit else (206, 190, 172)
        ang = e["phase"]
        r = e["r"]
        pts = []
        for i in range(7):
            a = ang + i * (6.283185 / 7.0)
            rad = r * (0.78 if (i & 1) else 1.08)
            pts.append((int(x + math.cos(a) * rad), int(y + math.sin(a) * rad)))
        pygame.draw.polygon(surf, col, pts)
        pygame.draw.polygon(surf, rim, pts, 2)


def _draw_powerup(surf, p, t, ox=0, oy=0):
    x, y = int(p["x"]) + ox, int(p["y"] + math.sin(t * 5.0 + p["phase"]) * 3.0) + oy
    kind = p["kind"]
    col = C_CYAN if kind == "shield" else C_GOLD
    core = (220, 250, 255) if kind == "shield" else (255, 246, 200)
    pygame.draw.circle(surf, col, (x, y), 12, 2)
    pygame.draw.circle(surf, col, (x, y), 7)
    pygame.draw.circle(surf, core, (x - 2, y - 2), 3)
    if kind == "shield":
        pygame.draw.circle(surf, (24, 34, 54), (x, y), 4, 1)
    else:
        pygame.draw.polygon(surf, (40, 28, 12), [(x - 2, y - 4), (x + 3, y), (x - 2, y + 4)])


def _draw_hud(screen, W, hud_panel, atlas, state):
    screen.blit(hud_panel, (12, HUD_Y))
    y_lbl = HUD_Y + 6
    y_val = HUD_Y + 18

    # Score & Best
    screen.blit(atlas.labels["score"], (26, y_lbl))
    score_glyphs = atlas.digits_gold if (state["score"] > 0 and state["score"] >= state["best"]) else atlas.digits_white
    atlas.draw_number(screen, state["score"], 26, y_val, score_glyphs)

    screen.blit(atlas.labels["best"], (132, y_lbl))
    atlas.draw_number(screen, state["best"], 132, y_val, atlas.digits_gold)

    # Wave
    cx = W // 2
    screen.blit(atlas.labels["wave"], (cx - 46, y_lbl))
    atlas.draw_number(screen, state["wave"], cx - 46, y_val, atlas.digits_cyan)

    # Rapid-fire bar if active
    if state["rapid_t"] > 0.0:
        screen.blit(atlas.labels["rapid"], (cx + 10, y_lbl))
        bar_w = 64
        fill_w = max(2, int(bar_w * min(1.0, state["rapid_t"] / 8.0)))
        pygame.draw.rect(screen, (52, 46, 30), (cx + 10, HUD_Y + 22, bar_w, 7), 0, 3)
        pygame.draw.rect(screen, C_GOLD, (cx + 10, HUD_Y + 22, fill_w, 7), 0, 3)

    # Shield pips & Lives on right
    rx = W - 26
    screen.blit(atlas.labels["pause_hint"], (rx - 22, HUD_Y + 13))

    lives_x = rx - 104
    screen.blit(atlas.labels["lives"], (lives_x, y_lbl))
    for i in range(3):
        lx = lives_x + i * 20 + 6
        ly = HUD_Y + 25
        col = C_GREEN if i < state["lives"] else (58, 66, 86)
        pygame.draw.polygon(screen, col, [(lx + 8, ly), (lx - 6, ly - 5), (lx - 3, ly), (lx - 6, ly + 5)])

    sh_x = lives_x - 86
    screen.blit(atlas.labels["shield"], (sh_x, y_lbl))
    for i in range(3):
        px = sh_x + i * 22
        py = HUD_Y + 22
        col = C_CYAN if i < state["shield"] else (44, 56, 78)
        pygame.draw.rect(screen, col, (px, py, 18, 7), 0, 3)


def main():
    pygame.init()
    screen = pygame.display.set_mode((640, 480))
    W, H = screen.get_size()
    pygame.display.set_caption("Espacio")
    clock = pygame.time.Clock()

    rng = _Rng(ticks_ms() ^ 0xA53C9E17)
    atlas = _TextAtlas()

    hud_panel = _make_glass_panel(W - 24, HUD_H, radius=12, tint=(12, 16, 30, 178))
    card_w, card_h = min(410, W - 40), 244
    card_x, card_y = (W - card_w) // 2, (H - card_h) // 2 + 12
    card_panel = _make_glass_panel(card_w, card_h, radius=18, tint=(12, 16, 30, 198))
    banner_w, banner_h = 190, 44
    banner_panel = _make_glass_panel(banner_w, banner_h, radius=14, tint=(12, 18, 34, 185))

    planet_surf = _make_planet_sprite()
    moon_surf = _make_moon_sprite()
    planet_pos = (int(W * 0.72), int(H * 0.62))
    moon_pos = (int(W * 0.18), int(H * 0.24))

    # 3-layer parallax starfield: [x, y, layer(1..3), color]
    stars = []
    for i in range(96):
        layer = 1 + (i % 3)
        sx = rng.uniform(0, W)
        sy = rng.uniform(0, H)
        if layer == 1:
            col = (84, 92, 122)
        elif layer == 2:
            col = (150, 172, 214) if (i % 4) else (120, 186, 232)
        else:
            col = (232, 238, 250) if (i % 5) else (255, 224, 165)
        stars.append([sx, sy, layer, col])

    k_up = pygame.K_UP
    k_down = pygame.K_DOWN
    k_left = pygame.K_LEFT
    k_right = pygame.K_RIGHT
    k_w = getattr(pygame, "K_w", ord("w"))
    k_s = getattr(pygame, "K_s", ord("s"))
    k_a = getattr(pygame, "K_a", ord("a"))
    k_d = getattr(pygame, "K_d", ord("d"))
    k_z = getattr(pygame, "K_z", ord("z"))
    k_j = getattr(pygame, "K_j", ord("j"))
    k_p = getattr(pygame, "K_p", ord("p"))
    k_r = getattr(pygame, "K_r", ord("r"))
    k_q = getattr(pygame, "K_q", ord("q"))
    k_kp_enter = getattr(pygame, "K_KP_ENTER", -1)

    state = {
        "mode": "start",
        "score": 0,
        "best": _load_best(),
        "new_best": False,
        "wave": 1,
        "wave_left": 10,
        "wave_banner_t": 0.0,
        "lives": 3,
        "shield": 1,
        "px": 110.0,
        "py": H * 0.55,
        "vy": 0.0,
        "fire_cd": 0.0,
        "rapid_t": 0.0,
        "invuln_t": 0.0,
        "spawn_t": 0.6,
        "shake_t": 0.0,
        "over_lock_t": 0.0,
        "t": 0.0,
    }
    bullets = []      # [x, y, vx, vy, friendly]
    enemies = []      # dict
    powerups = []     # dict
    particles = []    # [x, y, vx, vy, life, max_life, size, color]

    def spawn_sparks(x, y, color, count=12, speed=180.0, size=3):
        for _ in range(count):
            if len(particles) >= 150:
                particles.pop(0)
            a = rng.uniform(0.0, 6.283185)
            sp = rng.uniform(speed * 0.25, speed)
            life = rng.uniform(0.22, 0.55)
            particles.append([x, y, math.cos(a) * sp, math.sin(a) * sp, life, life, rng.randint(2, size), color])

    def reset_game():
        bullets.clear()
        enemies.clear()
        powerups.clear()
        particles.clear()
        state["mode"] = "playing"
        state["score"] = 0
        state["new_best"] = False
        state["wave"] = 1
        state["wave_left"] = 10
        state["wave_banner_t"] = 1.6
        state["lives"] = 3
        state["shield"] = 1
        state["px"] = 110.0
        state["py"] = H * 0.55
        state["vy"] = 0.0
        state["fire_cd"] = 0.0
        state["rapid_t"] = 0.0
        state["invuln_t"] = 1.0
        state["spawn_t"] = 0.5
        state["shake_t"] = 0.0
        state["over_lock_t"] = 0.0

    def spawn_enemy():
        w = state["wave"]
        roll = rng.rand()
        if w >= 3 and roll < 0.20:
            kind = "striker"
        elif w >= 2 and roll < 0.50:
            kind = "weaver"
        elif roll < 0.72:
            kind = "scout"
        else:
            kind = "meteor"

        ey = rng.uniform(HUD_Y + HUD_H + 28, H - 30)
        ex = W + 26.0
        sp_scale = 1.0 + min(1.1, (w - 1) * 0.09)
        if kind == "scout":
            enemies.append({
                "kind": kind, "x": ex, "y": ey, "vx": -185.0 * sp_scale, "vy": rng.uniform(-22, 22),
                "hp": 1, "r": 14, "pts": 25, "phase": rng.uniform(0, 6.28), "flash": 0.0, "shoot": 9.0,
            })
        elif kind == "weaver":
            enemies.append({
                "kind": kind, "x": ex, "y": ey, "vx": -145.0 * sp_scale, "vy": 0.0,
                "hp": 2, "r": 16, "pts": 45, "phase": rng.uniform(0, 6.28), "flash": 0.0, "shoot": 9.0,
            })
        elif kind == "striker":
            enemies.append({
                "kind": kind, "x": ex, "y": ey, "vx": -98.0 * sp_scale, "vy": rng.uniform(-16, 16),
                "hp": 3 + (1 if w >= 5 else 0), "r": 19, "pts": 80, "phase": 0.0, "flash": 0.0,
                "shoot": rng.uniform(0.9, 1.8),
            })
        else:
            rad = rng.randint(14, 21)
            enemies.append({
                "kind": "meteor", "x": ex, "y": ey, "vx": -125.0 * sp_scale, "vy": rng.uniform(-34, 34),
                "hp": 3 + (1 if rad >= 19 else 0), "r": rad, "pts": 60, "phase": rng.uniform(0, 6.28),
                "flash": 0.0, "shoot": 9.0,
            })

    def damage_player():
        if state["invuln_t"] > 0.0 or state["mode"] != "playing":
            return
        px, py = state["px"], state["py"]
        state["shake_t"] = 0.25
        if state["shield"] > 0:
            state["shield"] -= 1
            state["invuln_t"] = 1.25
            spawn_sparks(px, py, C_CYAN, count=18, speed=210.0, size=4)
            _sfx("gameover")
            return
        state["lives"] -= 1
        state["invuln_t"] = 1.65
        spawn_sparks(px, py, C_CORAL, count=24, speed=240.0, size=4)
        spawn_sparks(px, py, C_GOLD, count=12, speed=180.0, size=3)
        _sfx("gameover")
        if state["lives"] <= 0:
            state["lives"] = 0
            state["mode"] = "gameover"
            state["over_lock_t"] = 0.45
            if state["score"] > state["best"]:
                state["best"] = state["score"]
                state["new_best"] = True
                _save_best(state["best"])

    last_tick = ticks_ms()
    last_shoot_sfx = 0
    running = True

    while running:
        now = ticks_ms()
        dt_ms = ticks_diff(now, last_tick)
        last_tick = now
        dt = max(0.001, min(0.05, dt_ms / 1000.0))

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                ctrl = bool(getattr(ev, "mod", 0) & pygame.KMOD_CTRL)
                if k == pygame.K_ESCAPE or (ctrl and k == k_q):
                    running = False
                elif state["mode"] == "start":
                    if k in (pygame.K_RETURN, pygame.K_SPACE, k_kp_enter):
                        _sfx("click")
                        reset_game()
                elif state["mode"] == "playing":
                    if k == k_p:
                        state["mode"] = "paused"
                        _sfx("click")
                    elif k == k_r:
                        _sfx("click")
                        reset_game()
                elif state["mode"] == "paused":
                    if k in (k_p, pygame.K_SPACE, pygame.K_RETURN):
                        state["mode"] = "playing"
                        _sfx("click")
                    elif k == k_r:
                        _sfx("click")
                        reset_game()
                elif state["mode"] == "gameover":
                    if state["over_lock_t"] <= 0.0 and k in (pygame.K_RETURN, pygame.K_SPACE, k_r, k_kp_enter):
                        _sfx("click")
                        reset_game()

        if not running:
            break

        mode = state["mode"]
        if mode != "paused":
            state["t"] += dt
            star_mult = 1.0 if mode == "playing" else 0.45
            for s in stars:
                s[0] -= (28.0 * s[2] * star_mult) * dt
                if s[0] < -4.0:
                    s[0] = W + 2.0
                    s[1] = rng.uniform(0, H)

        if mode == "gameover" and state["over_lock_t"] > 0.0:
            state["over_lock_t"] = max(0.0, state["over_lock_t"] - dt)

        if mode == "playing":
            keys = pygame.key.get_pressed()
            dx = (1 if (keys[k_right] or keys[k_d]) else 0) - (1 if (keys[k_left] or keys[k_a]) else 0)
            dy = (1 if (keys[k_down] or keys[k_s]) else 0) - (1 if (keys[k_up] or keys[k_w]) else 0)
            if dx and dy:
                dx *= 0.7071
                dy *= 0.7071

            speed = 290.0
            state["vx"] = dx * speed
            state["vy"] = dy * speed
            state["px"] = max(28.0, min(W - 44.0, state["px"] + state["vx"] * dt))
            state["py"] = max(HUD_Y + HUD_H + 18.0, min(H - 22.0, state["py"] + state["vy"] * dt))

            if state["fire_cd"] > 0.0:
                state["fire_cd"] = max(0.0, state["fire_cd"] - dt)
            if state["rapid_t"] > 0.0:
                state["rapid_t"] = max(0.0, state["rapid_t"] - dt)
            if state["invuln_t"] > 0.0:
                state["invuln_t"] = max(0.0, state["invuln_t"] - dt)
            if state["wave_banner_t"] > 0.0:
                state["wave_banner_t"] = max(0.0, state["wave_banner_t"] - dt)
            if state["shake_t"] > 0.0:
                state["shake_t"] = max(0.0, state["shake_t"] - dt)

            # Shooting
            if (keys[pygame.K_SPACE] or keys[k_z] or keys[k_j]) and state["fire_cd"] <= 0.0:
                px, py = state["px"], state["py"]
                if state["rapid_t"] > 0.0:
                    state["fire_cd"] = 0.085
                    bullets.append([px + 18.0, py - 6.0, 560.0, 0.0, True])
                    bullets.append([px + 18.0, py + 6.0, 560.0, 0.0, True])
                else:
                    state["fire_cd"] = 0.165
                    bullets.append([px + 20.0, py, 520.0, 0.0, True])
                if ticks_diff(now, last_shoot_sfx) >= 95:
                    last_shoot_sfx = now
                    _sfx("click")

            # Wave spawning
            if state["wave_left"] > 0:
                state["spawn_t"] -= dt
                if state["spawn_t"] <= 0.0:
                    spawn_enemy()
                    state["wave_left"] -= 1
                    base_interval = max(0.36, 1.15 - (state["wave"] - 1) * 0.08)
                    state["spawn_t"] = rng.uniform(base_interval * 0.65, base_interval * 1.15)
            elif not enemies:
                state["wave"] += 1
                state["wave_left"] = 8 + state["wave"] * 3
                state["wave_banner_t"] = 1.8
                state["spawn_t"] = 0.7
                state["score"] += 100
                if state["score"] > state["best"]:
                    state["best"] = state["score"]
                    state["new_best"] = True
                _sfx("point")

            # Update bullets
            for i in range(len(bullets) - 1, -1, -1):
                b = bullets[i]
                b[0] += b[2] * dt
                b[1] += b[3] * dt
                if b[0] < -20 or b[0] > W + 24 or b[1] < HUD_Y + HUD_H or b[1] > H + 20:
                    bullets.pop(i)
                    continue
                if not b[4]:
                    # Enemy bolt vs player
                    dxp = b[0] - state["px"]
                    dyp = b[1] - state["py"]
                    if dxp * dxp + dyp * dyp < 18 * 18:
                        bullets.pop(i)
                        damage_player()

            # Update enemies & collisions
            for i in range(len(enemies) - 1, -1, -1):
                e = enemies[i]
                if e["flash"] > 0.0:
                    e["flash"] = max(0.0, e["flash"] - dt)
                e["x"] += e["vx"] * dt
                if e["kind"] == "weaver":
                    e["phase"] += dt * 4.2
                    e["y"] += math.sin(e["phase"]) * 125.0 * dt
                elif e["kind"] == "meteor":
                    e["phase"] += dt * 2.4
                    e["y"] += e["vy"] * dt
                else:
                    e["y"] += e["vy"] * dt

                # Keep inside playfield vertically
                top_lim = HUD_Y + HUD_H + 20
                if e["y"] < top_lim:
                    e["y"] = top_lim
                    e["vy"] = abs(e["vy"])
                elif e["y"] > H - 20:
                    e["y"] = H - 20
                    e["vy"] = -abs(e["vy"])

                if e["kind"] == "striker":
                    e["shoot"] -= dt
                    if e["shoot"] <= 0.0 and e["x"] < W - 24 and e["x"] > state["px"] + 40:
                        e["shoot"] = rng.uniform(1.3, 2.1)
                        dxp = state["px"] - e["x"]
                        dyp = state["py"] - e["y"]
                        dist = math.hypot(dxp, dyp) or 1.0
                        bullets.append([e["x"] - 16.0, e["y"], (dxp / dist) * 260.0, (dyp / dist) * 260.0, False])

                if e["x"] < -36:
                    enemies.pop(i)
                    continue

                # Friendly bullets vs enemy
                er = e["r"] + 5
                er2 = er * er
                killed = False
                for bi in range(len(bullets) - 1, -1, -1):
                    b = bullets[bi]
                    if not b[4]:
                        continue
                    dxp = b[0] - e["x"]
                    dyp = b[1] - e["y"]
                    if dxp * dxp + dyp * dyp <= er2:
                        bullets.pop(bi)
                        e["hp"] -= 1
                        e["flash"] = 0.08
                        spawn_sparks(b[0], b[1], C_GOLD, count=4, speed=120.0, size=2)
                        if e["hp"] <= 0:
                            killed = True
                            break
                if killed:
                    state["score"] += e["pts"]
                    if state["score"] > state["best"]:
                        state["best"] = state["score"]
                        state["new_best"] = True
                    col = C_CORAL if e["kind"] == "scout" else (C_VIOLET if e["kind"] == "weaver" else (C_ORANGE if e["kind"] == "striker" else (210, 190, 160)))
                    spawn_sparks(e["x"], e["y"], col, count=14, speed=200.0, size=4)
                    spawn_sparks(e["x"], e["y"], C_GOLD, count=5, speed=130.0, size=3)
                    drop_chance = 0.34 if e["kind"] == "striker" else 0.14
                    if rng.rand() < drop_chance:
                        p_kind = "shield" if (state["shield"] < 3 and rng.rand() < 0.52) else "rapid"
                        powerups.append({
                            "x": e["x"], "y": e["y"], "vx": -85.0,
                            "kind": p_kind, "phase": rng.uniform(0, 6.28),
                        })
                    enemies.pop(i)
                    continue

                # Player ship vs enemy
                dxp = e["x"] - state["px"]
                dyp = e["y"] - state["py"]
                hit_r = e["r"] + 13
                if dxp * dxp + dyp * dyp <= hit_r * hit_r:
                    spawn_sparks(e["x"], e["y"], C_ORANGE, count=12, speed=180.0, size=3)
                    enemies.pop(i)
                    damage_player()

            # Update power-ups
            for i in range(len(powerups) - 1, -1, -1):
                p = powerups[i]
                p["x"] += p["vx"] * dt
                if p["x"] < -24:
                    powerups.pop(i)
                    continue
                dxp = p["x"] - state["px"]
                dyp = p["y"] - state["py"]
                if dxp * dxp + dyp * dyp <= 26 * 26:
                    if p["kind"] == "shield":
                        if state["shield"] < 3:
                            state["shield"] += 1
                        else:
                            state["score"] += 150
                        spawn_sparks(p["x"], p["y"], C_CYAN, count=14, speed=170.0, size=3)
                    else:
                        state["rapid_t"] = 8.0
                        spawn_sparks(p["x"], p["y"], C_GOLD, count=14, speed=170.0, size=3)
                    _sfx("point")
                    powerups.pop(i)

        # Particles keep animating on playing & gameover (frozen when paused)
        if mode != "paused":
            for i in range(len(particles) - 1, -1, -1):
                pt = particles[i]
                pt[0] += pt[2] * dt
                pt[1] += pt[3] * dt
                pt[2] *= 0.96
                pt[3] *= 0.96
                pt[4] -= dt
                if pt[4] <= 0.0:
                    particles.pop(i)

        # ---- Render ----
        ox = rng.randint(-3, 3) if (mode == "playing" and state["shake_t"] > 0.0) else 0
        oy = rng.randint(-3, 3) if (mode == "playing" and state["shake_t"] > 0.0) else 0

        screen.fill(BG_COLOR)

        # Far stars
        for s in stars:
            if s[2] == 1:
                pygame.draw.rect(screen, s[3], (int(s[0]), int(s[1]), 1, 1))

        # Pre-rendered moon & ringed planet + orbiting satellites
        screen.blit(moon_surf, (moon_pos[0] - 28 + ox // 2, moon_pos[1] - 28 + oy // 2))
        px_c = planet_pos[0] + ox // 2
        py_c = planet_pos[1] + oy // 2
        screen.blit(planet_surf, (px_c - 145, py_c - 115))
        t_anim = state["t"]
        for k in range(4):
            a = t_anim * 0.9 + k * 1.5708
            sx = int(px_c + math.cos(a) * 145)
            sy = int(py_c + math.sin(a) * 26)
            pygame.draw.circle(screen, C_GOLD, (sx, sy), 3)

        # Mid & near parallax stars
        for s in stars:
            if s[2] > 1:
                w_st = 3 if s[2] == 3 else 2
                h_st = 2 if s[2] == 3 else 1
                pygame.draw.rect(screen, s[3], (int(s[0]) + ox, int(s[1]) + oy, w_st, h_st))

        # Power-ups
        for p in powerups:
            _draw_powerup(screen, p, t_anim, ox, oy)

        # Bullets
        for b in bullets:
            bx, by = int(b[0]) + ox, int(b[1]) + oy
            if b[4]:
                col = C_GOLD if state["rapid_t"] > 0.0 else C_CYAN
                pygame.draw.rect(screen, col, (bx - 7, by - 2, 14, 4), 0, 2)
                pygame.draw.rect(screen, (255, 255, 255), (bx - 2, by - 1, 7, 2), 0, 1)
            else:
                pygame.draw.circle(screen, C_CORAL, (bx, by), 5)
                pygame.draw.circle(screen, (255, 232, 200), (bx, by), 2)

        # Enemies
        for e in enemies:
            _draw_enemy(screen, e, ox, oy)

        # Player ship
        if mode == "start":
            bob_y = H * 0.56 + math.sin(t_anim * 2.4) * 14.0
            _draw_player_ship(screen, 118.0, bob_y, math.cos(t_anim * 2.4) * 40.0, t_anim, 1, 0.0, 0.0)
        elif mode in ("playing", "paused"):
            _draw_player_ship(
                screen,
                state["px"] + ox,
                state["py"] + oy,
                state["vy"],
                t_anim,
                state["shield"],
                state["invuln_t"],
                state["rapid_t"],
            )

        # Particle sparks
        for pt in particles:
            ratio = pt[4] / pt[5] if pt[5] > 0.0 else 0.0
            sz = max(1, int(pt[6] * ratio))
            pygame.draw.rect(screen, pt[7], (int(pt[0]) + ox, int(pt[1]) + oy, sz, sz))

        # Top Liquid Glass HUD
        _draw_hud(screen, W, hud_panel, atlas, state)

        # Wave announcement pill
        if mode == "playing" and state["wave_banner_t"] > 0.0:
            bx = (W - banner_w) // 2
            by = HUD_Y + HUD_H + 14
            screen.blit(banner_panel, (bx, by))
            w_lbl = atlas.labels["wave_banner"]
            tw = w_lbl.get_width() + 10 + atlas.digits_big["_w"] * len(str(state["wave"]))
            sx = W // 2 - tw // 2
            screen.blit(w_lbl, (sx, by + 6))
            atlas.draw_number(screen, state["wave"], sx + w_lbl.get_width() + 10, by + 6, atlas.digits_big)

        # Center overlay cards (Start / Paused / Game Over)
        if mode == "start":
            screen.blit(card_panel, (card_x, card_y))
            cx = W // 2
            atlas.draw_centered(screen, "title", cx, card_y + 22)
            atlas.draw_centered(screen, "subtitle", cx, card_y + 72)
            if state["best"] > 0:
                atlas.draw_centered(screen, "best_lbl", cx - 44, card_y + 106)
                atlas.draw_number(screen, state["best"], cx + 46, card_y + 106, atlas.digits_gold, align="left")
            atlas.draw_centered(screen, "ctrl1", cx, card_y + 138)
            atlas.draw_centered(screen, "ctrl2", cx, card_y + 162)
            atlas.draw_centered(screen, "launch", cx, card_y + 202)
            if int(t_anim * 3.0) % 2 == 0:
                pygame.draw.circle(screen, C_GOLD, (cx - 148, card_y + 211), 3)
                pygame.draw.circle(screen, C_GOLD, (cx + 148, card_y + 211), 3)
        elif mode == "paused":
            screen.blit(card_panel, (card_x, card_y))
            cx = W // 2
            atlas.draw_centered(screen, "paused", cx, card_y + 48)
            atlas.draw_centered(screen, "resume", cx, card_y + 118)
            atlas.draw_centered(screen, "pause_opts", cx, card_y + 164)
        elif mode == "gameover":
            screen.blit(card_panel, (card_x, card_y))
            cx = W // 2
            atlas.draw_centered(screen, "gameover", cx, card_y + 20)
            if state["new_best"]:
                atlas.draw_centered(screen, "new_best", cx, card_y + 56)
            atlas.draw_centered(screen, "final_lbl", cx - 55, card_y + 84)
            atlas.draw_number(screen, state["score"], cx + 96, card_y + 84, atlas.digits_white, align="right")
            atlas.draw_centered(screen, "best_lbl", cx - 55, card_y + 116)
            atlas.draw_number(screen, state["best"], cx + 96, card_y + 116, atlas.digits_gold, align="right")
            atlas.draw_centered(screen, "wave_lbl", cx - 55, card_y + 148)
            atlas.draw_number(screen, state["wave"], cx + 96, card_y + 148, atlas.digits_cyan, align="right")
            atlas.draw_centered(screen, "retry", cx, card_y + 196)

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


main()
