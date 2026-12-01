# The look of the desktop, in one place: colours, sizes, fonts (macOS Liquid Glass).
SCREEN = (1024, 768)

# window contents (light)
WIN_BG = (249, 250, 252)
TEXT = (24, 26, 32)
MUTED = (108, 114, 128)
ACCENT = (30, 79, 140)              # Python's strong blue
ACCENT_TEXT = (255, 255, 255)
SELECT = (214, 228, 246)
FIELD = (255, 255, 255)
FIELD_BORDER = (206, 212, 222)
BUTTON = (238, 241, 246)
BUTTON_HI = (224, 229, 238)
DIVIDER = (222, 226, 234)
RED = (255, 95, 87)
YELLOW = (254, 188, 46)
SOFT_YELLOW = (255, 244, 200)
GREEN = (40, 200, 64)
DARK_BG = (22, 24, 30)
DARK_TEXT = (226, 230, 238)

# window frame (macOS Liquid Glass)
TITLE_H = 32
RADIUS = 14
TITLE_BG = (242, 245, 250)
TITLE_BG_OFF = (248, 249, 252)
TITLE_TEXT = (34, 38, 46)
TITLE_TEXT_OFF = (146, 150, 160)
WIN_BORDER = (194, 200, 212)

# desktop
TOP_H = 28                         # top bar: menu, clock, status
DOCK_H = 76                        # floating Liquid Glass dock
WALL_TOP = (24, 62, 118)           # wallpaper: deep Python blue ...
WALL_BOTTOM = (250, 214, 110)      # ... melting into soft yellow
PANEL = (246, 250, 255, 210)       # frosted, light bars (macOS Liquid Glass)
PANEL_TEXT = (22, 32, 52)
GLASS_BG = (246, 250, 255, 165)
GLASS_RIM = (255, 255, 255, 210)
GLASS_TEXT = (22, 32, 52)
SHADOW_ALPHA = 64

# old names some apps use
CHAR_W, CHAR_H = 8, 16
BAR_H = DOCK_H


# ---- light and dark, and the accent colour (Settings > Personalizacion) ----

LIGHT = {
    "WIN_BG": (249, 250, 252), "TEXT": (24, 26, 32), "MUTED": (108, 114, 128),
    "SELECT": (220, 232, 255), "FIELD": (255, 255, 255), "FIELD_BORDER": (206, 212, 222),
    "BUTTON": (238, 241, 246), "BUTTON_HI": (224, 229, 238), "DIVIDER": (222, 226, 234),
    "TITLE_BG": (242, 245, 250), "TITLE_BG_OFF": (248, 249, 252),
    "TITLE_TEXT": (34, 38, 46), "TITLE_TEXT_OFF": (146, 150, 160), "WIN_BORDER": (194, 200, 212),
    "PANEL": (246, 250, 255, 214), "PANEL_TEXT": (22, 32, 52),
    "GLASS_BG": (246, 250, 255, 165), "GLASS_RIM": (255, 255, 255, 210),
    "GLASS_TEXT": (22, 32, 52), "SHADOW_ALPHA": 64,
}

DARK = {
    "WIN_BG": (30, 32, 40), "TEXT": (232, 236, 244), "MUTED": (152, 158, 174),
    "SELECT": (52, 74, 118), "FIELD": (40, 44, 54), "FIELD_BORDER": (70, 76, 90),
    "BUTTON": (52, 56, 68), "BUTTON_HI": (68, 74, 88), "DIVIDER": (52, 56, 68),
    "TITLE_BG": (38, 41, 51), "TITLE_BG_OFF": (32, 34, 42),
    "TITLE_TEXT": (230, 234, 242), "TITLE_TEXT_OFF": (128, 134, 148), "WIN_BORDER": (58, 62, 76),
    "PANEL": (28, 32, 44, 218), "PANEL_TEXT": (232, 236, 244),
    "GLASS_BG": (24, 28, 40, 175), "GLASS_RIM": (255, 255, 255, 64),
    "GLASS_TEXT": (238, 242, 250), "SHADOW_ALPHA": 85,
}

CONTRAST = {
    "WIN_BG": (0, 0, 0), "TEXT": (255, 255, 255), "MUTED": (230, 230, 120),
    "SELECT": (0, 70, 160), "FIELD": (0, 0, 0), "FIELD_BORDER": (255, 255, 255),
    "BUTTON": (0, 0, 0), "BUTTON_HI": (60, 60, 60), "DIVIDER": (255, 255, 255),
    "TITLE_BG": (0, 0, 0), "TITLE_BG_OFF": (0, 0, 0),
    "TITLE_TEXT": (255, 255, 0), "TITLE_TEXT_OFF": (200, 200, 200), "WIN_BORDER": (255, 255, 255),
    "PANEL": (0, 0, 0, 245), "PANEL_TEXT": (255, 255, 255),
    "GLASS_BG": (0, 0, 0, 245), "GLASS_RIM": (255, 255, 255, 255),
    "GLASS_TEXT": (255, 255, 255), "SHADOW_ALPHA": 100,
}

MODES = {"claro": LIGHT, "oscuro": DARK, "contraste": CONTRAST}
ACCENTS = {
    "python": (30, 79, 140), "azul": (52, 120, 246), "violeta": (134, 84, 232),
    "rosa": (228, 72, 142), "rojo": (226, 62, 62), "naranja": (238, 130, 32),
    "verde": (42, 168, 92), "turquesa": (22, 156, 168), "grafito": (92, 98, 114),
}
mode = "claro"


def apply(new_mode=None, accent=None):
    """Change the colours of every window at once (apps read them when they draw)."""
    global mode, ACCENT, SELECT
    g = globals()
    if new_mode in MODES:
        mode = new_mode
        g.update(MODES[new_mode])
    if accent in ACCENTS:
        ACCENT = ACCENTS[accent]
        if mode == "claro":                      # a pale version for selections
            SELECT = tuple(255 - (255 - c) // 6 for c in ACCENT)
        elif mode == "oscuro":
            SELECT = tuple(c // 3 + 22 for c in ACCENT)
    try:
        from desktop import glass
        glass.clear_cache()
    except Exception:
        pass
    try:
        from desktop import ui
        ui._box_cache.clear()
    except Exception:
        pass


def open_screen(size=None):
    """The screen in graphics mode at size (SCREEN when None). When the display cannot
    show it, a smaller mode that works (and SCREEN follows): never a black screen."""
    global SCREEN
    import pygame
    tries = [tuple(size or SCREEN), (1280, 800), (1024, 768), (800, 600), (640, 480)]
    last = None
    for s in tries:
        try:
            screen = pygame.display.set_mode(s)
            SCREEN = tuple(screen.get_size())
            return screen
        except (ValueError, OSError) as e:
            last = e
    raise last
