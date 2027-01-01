# Cached Liquid Glass rendering primitives for SnakeyOS (macOS style).
# All surfaces are strictly bounded in LRU-style dicts to stay fast and light.
import math
import pygame
import _gfx
from pygame.constants import SRCALPHA
from desktop import theme as T

_PANEL_CACHE = {}
_SHADOW_CACHE = {}
_BACKDROP_CACHE = {}
_LIGHTS_CACHE = {}

_PANEL_MAX = 40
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
    """Translucent Liquid Glass panel with specular top sheen and crisp rim."""
    w, h = max(1, int(w)), max(1, int(h))
    r = min(max(0, int(radius)), w // 2, h // 2)
    mode = getattr(T, "mode", "claro")
    key = (w, h, r, int(alpha), tint, bool(border), mode)
    surf = _PANEL_CACHE.get(key)
    if surf is not None:
        return surf
    surf = pygame.Surface((w, h), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    if mode == "contraste":
        fill = tint if tint is not None else (0, 0, 0, 245)
        pygame.draw.rect(surf, fill, (0, 0, w, h), 0, r)
        if border:
            rim = (255, 255, 255, 255)
            if r:
                pygame.draw.rect(surf, rim, (0, 0, w, h), 2, r)
            else:
                pygame.draw.line(surf, rim, (0, h - 1), (w, h - 1), 2)
        return _bounded_put(_PANEL_CACHE, _PANEL_MAX, key, surf)

    dark = mode == "oscuro"
    if tint is not None:
        base = tint if len(tint) == 4 else tint + (alpha,)
    elif dark:
        base = (24, 28, 40, alpha)
    else:
        base = (246, 250, 255, alpha)

    pygame.draw.rect(surf, base, (0, 0, w, h), 0, r)

    # Top specular sheen (smooth multi-band fade so there is no hard mid-card seam)
    sh_h = max(4, min(h // 2, 24 if r == 0 else (h * 2) // 5))
    bands = 4
    base_a = 14 if dark else 34
    for b in range(bands):
        bh = max(1, (sh_h * (bands - b)) // bands)
        a = max(2, base_a // bands)
        sheen = pygame.Surface((w, bh), SRCALPHA)
        sheen.fill((0, 0, 0, 0))
        pygame.draw.rect(sheen, (255, 255, 255, a), (0, 0, w, bh + r), 0, r)
        surf.blit(sheen, (0, 0))

    if border:
        if r > 0:
            outer = (6, 8, 14, 150) if dark else (140, 156, 184, 90)
            inner = (255, 255, 255, 64) if dark else (255, 255, 255, 215)
            pygame.draw.rect(surf, outer, (0, 0, w, h), 1, r)
            if w > 4 and h > 4:
                pygame.draw.rect(surf, inner, (1, 1, w - 2, h - 2), 1, max(0, r - 1))
        else:
            rim = (255, 255, 255, 48) if dark else (255, 255, 255, 190)
            edge = (0, 0, 0, 90) if dark else (120, 140, 175, 55)
            pygame.draw.line(surf, rim, (0, 0), (w, 0))
            pygame.draw.line(surf, edge, (0, h - 1), (w, h - 1))

    return _bounded_put(_PANEL_CACHE, _PANEL_MAX, key, surf)


def backdrop(wallpaper, rect, radius=14, alpha=145, blur=8, tint=None, border=True):
    """Frosted blurred slice of the wallpaper under `rect` with Liquid Glass overlay."""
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

    wr = wallpaper.get_rect()
    clipped = r_rect.clip(wr)
    if clipped.w <= 0 or clipped.h <= 0:
        return panel(w, h, rad, alpha, tint=tint, border=border)

    sub = wallpaper.subsurface(clipped)
    if _gfx.KERNEL:
        blurred = sub
        _gfx.blur(blurred._buf, clipped.w, clipped.h, 0, 0, clipped.w, clipped.h, max(2, int(blur)) * 2, 3)
    else:
        bw = max(2, clipped.w // max(2, int(blur)))
        bh = max(2, clipped.h // max(2, int(blur)))
        small = pygame.transform.scale(sub, (bw, bh))
        blurred = pygame.transform.scale(small, (clipped.w, clipped.h))

    if clipped.size != (w, h):
        full = pygame.Surface((w, h))
        full.fill((20, 24, 34) if is_dark() else (235, 240, 248))
        full.blit(blurred, (clipped.x - r_rect.x, clipped.y - r_rect.y))
        blurred = full

    glass = panel(w, h, rad, alpha, tint=tint, border=border)
    if rad == 0:
        out = blurred.copy()
        out.blit(glass, (0, 0))
    else:
        out = pygame.Surface((w, h), SRCALPHA)
        out.fill((0, 0, 0, 0))
        # Rounded mask via corner strips + single middle block (fast in C _gfx.blit)
        if h > 2 * rad:
            out.blit(blurred, (0, rad), (0, rad, w, h - 2 * rad))
        for y in range(rad):
            inset = rad - int(math.sqrt(max(0, rad * rad - (rad - y) ** 2)))
            cw = w - 2 * inset
            if cw > 0:
                out.blit(blurred, (inset, y), (inset, y, cw, 1))
                by = h - 1 - y
                if by >= rad:
                    out.blit(blurred, (inset, by), (inset, by, cw, 1))
        out.blit(glass, (0, 0))

    return _bounded_put(_BACKDROP_CACHE, _BACKDROP_MAX, key, out)


def shadow(w, h, radius=14, pad=14):
    """Soft elevation shadow cached by window dimensions."""
    w, h = max(1, int(w)), max(1, int(h))
    rad = max(0, int(radius))
    pad = max(4, int(pad))
    mode = getattr(T, "mode", "claro")
    key = (w, h, rad, pad, mode)
    s = _SHADOW_CACHE.get(key)
    if s is not None:
        return s
    s = pygame.Surface((w + 2 * pad, h + 2 * pad), SRCALPHA)
    s.fill((0, 0, 0, 0))
    strength = 85 if is_dark() else 64
    for i in range(pad, 0, -3):
        a = int(strength * (1.0 - i / pad) ** 2) + 4
        pygame.draw.rect(s, (0, 0, 0, a), (pad - i, pad - i + 4, w + 2 * i, h + 2 * i), 0, rad + i)
    return _bounded_put(_SHADOW_CACHE, _SHADOW_MAX, key, s)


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
