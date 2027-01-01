# Cached Liquid Glass rendering primitives for SnakeyOS (macOS style).
# All surfaces are strictly bounded in LRU-style dicts to stay fast and light.
import pygame
from pygame.constants import SRCALPHA
from desktop import soft, theme as T

_PANEL_CACHE = {}
_SHADOW_CACHE = {}
_BACKDROP_CACHE = {}
_LIGHTS_CACHE = {}

_PANEL_MAX = 60
_SHADOW_MAX = 14
_BACKDROP_MAX = 18


def is_dark():
    return getattr(T, "mode", "claro") == "oscuro"


def is_contrast():
    return getattr(T, "mode", "claro") == "contraste"


def clear_cache():
    _PANEL_CACHE.clear()
    _SHADOW_CACHE.clear()
    _BACKDROP_CACHE.clear()
    _LIGHTS_CACHE.clear()


def _bounded_put(cache, limit, key, val):
    if len(cache) >= limit:
        cache.clear()
    cache[key] = val
    return val


def panel(w, h, radius=14, alpha=175, tint=None, border=True):
    """Translucent panel with soft round corners and a thin light rim."""
    w, h = max(1, int(w)), max(1, int(h))
    r = min(max(0, int(radius)), w // 2, h // 2)
    mode = getattr(T, "mode", "claro")
    key = (w, h, r, int(alpha), tint, bool(border), mode)
    surf = _PANEL_CACHE.get(key)
    if surf is not None:
        return surf
    if mode == "contraste":
        fill = tint if tint is not None else (0, 0, 0, 245)
        rim = (255, 255, 255, 255) if border else None
        surf = soft.tile(w, h, r, fill, rim if r else None)
        if border and not r:
            surf.fill(rim, (0, h - 2, w, 2))
        return _bounded_put(_PANEL_CACHE, _PANEL_MAX, key, surf)

    dark = mode == "oscuro"
    if tint is not None:
        base = tuple(tint) if len(tint) == 4 else tuple(tint) + (alpha,)
    elif dark:
        base = (26, 30, 42, alpha)
    else:
        base = (246, 249, 255, alpha)

    rim = None
    if border and r:
        rim = (255, 255, 255, 46 if dark or tint is not None else 170)
    surf = soft.tile(w, h, r, base, rim)
    if border and not r:
        surf.fill((255, 255, 255, 40 if dark else 120), (0, 0, w, 1))
        surf.fill((0, 0, 0, 80) if dark else (60, 80, 120, 60), (0, h - 1, w, 1))
    return _bounded_put(_PANEL_CACHE, _PANEL_MAX, key, surf)


def backdrop(wallpaper, rect, radius=14, alpha=145, blur=8, tint=None, border=True):
    """Frosted glass: the wallpaper under `rect`, smoothly blurred, with a panel on it."""
    r_rect = pygame.Rect(rect)
    w, h = max(1, r_rect.w), max(1, r_rect.h)
    rad = min(max(0, int(radius)), w // 2, h // 2)
    mode = getattr(T, "mode", "claro")
    if wallpaper is None or mode == "contraste":
        return panel(w, h, rad, alpha, tint=tint, border=border)

    key = (id(wallpaper), r_rect.x, r_rect.y, w, h, rad, int(alpha), int(blur), tint, bool(border), mode)
    cached = _BACKDROP_CACHE.get(key)
    if cached is not None:
        return cached

    # take some of the surroundings too, so that the blur has no hard edges
    f = max(2, int(blur))
    area = r_rect.inflate(2 * f, 2 * f).clip(wallpaper.get_rect())
    if area.w < f or area.h < 2:
        return panel(w, h, rad, alpha, tint=tint, border=border)
    small = soft.shrink(wallpaper.subsurface(area), max(2, area.w // f), max(2, area.h // f), 2)
    soft.blur(small, 2)
    big = soft.piece(small, (0, 0, area.w, area.h), area.size)

    out = pygame.Surface((w, h), SRCALPHA)
    out.fill((0, 0, 0, 0))
    out.blit(big, (area.x - r_rect.x, area.y - r_rect.y))
    if rad == 0:
        out.blit(panel(w, h, 0, alpha, tint=tint, border=border), (0, 0))
    else:
        out.blit(panel(w, h, 0, alpha, tint=tint, border=False), (0, 0))
        rim = None
        if border:
            rim = (255, 255, 255, 60 if mode == "oscuro" or tint is not None else 175)
        soft.finish(out, rad, rim)
    return _bounded_put(_BACKDROP_CACHE, _BACKDROP_MAX, key, out)


def shadow(w, h, radius=14, pad=14, strength=0):
    """Soft elevation shadow cached by window dimensions."""
    w, h = max(1, int(w)), max(1, int(h))
    pad = max(4, int(pad))
    mode = getattr(T, "mode", "claro")
    strength = strength or (130 if mode == "oscuro" else 90)
    key = (w, h, int(radius), pad, strength)
    s = _SHADOW_CACHE.get(key)
    if s is None:
        s = _bounded_put(_SHADOW_CACHE, _SHADOW_MAX, key, soft.shade(w, h, int(radius), pad, strength))
    return s


def drop_shadow(scr, x, y, w, h, radius, pad, strength=0, dy=5):
    """Blit only the visible ring of the shadow of the rectangle (x, y, w, h)."""
    s = shadow(w, h, radius, pad, strength)
    sx, sy = x - pad, y - pad + dy
    sw, sh = s.get_size()
    top, side = pad + radius, pad + radius
    scr.blit(s, (sx, sy), (0, 0, sw, top))
    scr.blit(s, (sx, sy + sh - top), (0, sh - top, sw, top))
    scr.blit(s, (sx, sy + top), (0, top, side, sh - 2 * top))
    scr.blit(s, (sx + sw - side, sy + top), (sw - side, top, side, sh - 2 * top))


def traffic_lights(active, hover_group=False, hover_kind=None):
    """macOS traffic light window controls: close (red), minimize (yellow), maximize (green)."""
    mode = getattr(T, "mode", "claro")
    key = (bool(active), bool(hover_group), hover_kind if hover_group else None, mode)
    surf = _LIGHTS_CACHE.get(key)
    if surf is not None:
        return surf

    surf = pygame.Surface((66, 20), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    dark = mode == "oscuro"

    if active or hover_group:
        specs = (
            ("close", 10, (255, 95, 87), (222, 66, 58), (110, 18, 14)),
            ("min", 30, (254, 188, 46), (218, 156, 30), (118, 74, 8)),
            ("max", 50, (40, 200, 64), (24, 166, 46), (10, 88, 22)),
        )
    else:
        muted_fill = (82, 86, 98, 190) if dark else (196, 200, 208, 210)
        muted_rim = (104, 108, 122, 200) if dark else (172, 176, 186, 220)
        specs = (
            ("close", 10, muted_fill, muted_rim, (80, 80, 80)),
            ("min", 30, muted_fill, muted_rim, (80, 80, 80)),
            ("max", 50, muted_fill, muted_rim, (80, 80, 80)),
        )

    cy = 10
    for kind, cx, fill, rim, glyph in specs:
        pygame.draw.circle(surf, rim, (cx, cy), 6)
        pygame.draw.circle(surf, fill, (cx, cy), 5)
        if active or hover_group:
            pygame.draw.circle(surf, (255, 255, 255, 95), (cx - 2, cy - 2), 1)
        if hover_group:
            if kind == "close":
                pygame.draw.line(surf, glyph, (cx - 2, cy - 2), (cx + 2, cy + 2), 1)
                pygame.draw.line(surf, glyph, (cx - 2, cy + 2), (cx + 2, cy - 2), 1)
            elif kind == "min":
                pygame.draw.line(surf, glyph, (cx - 3, cy), (cx + 3, cy), 1)
            else:
                pygame.draw.line(surf, glyph, (cx - 3, cy), (cx + 3, cy), 1)
                pygame.draw.line(surf, glyph, (cx, cy - 3), (cx, cy + 3), 1)

    _LIGHTS_CACHE[key] = surf
    return surf
