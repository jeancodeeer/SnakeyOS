# pyos-app
# name: Cubo 3D
# icon: cubo
# mode: fullscreen
#
# OpenGL 3D demo for PyOpenGL + pygame: lit cube, checkerboard floor and
# orbiting sphere ring with smooth camera controls and Liquid Glass HUD.
# Drag / Arrows: orbit | Wheel / +/-: zoom | Space: pause | W: wireframe |
# L: lighting | 1-3: scene preset | R: reset | H: HUD help | Esc / Ctrl+Q: quit.
import math
import time
import pygame
from pygame.locals import (
    DOUBLEBUF, OPENGL, QUIT, KEYDOWN,
    MOUSEBUTTONDOWN, MOUSEBUTTONUP, MOUSEMOTION, MOUSEWHEEL,
    K_ESCAPE, K_LEFT, K_RIGHT, K_UP, K_DOWN,
    K_w, K_l, K_r, K_h, K_q, K_SPACE,
    K_PLUS, K_EQUALS, K_MINUS, K_KP_PLUS, K_KP_MINUS,
    K_1, K_2, K_3, K_KP1, K_KP2, K_KP3, K_QUESTION, K_SLASH,
    KMOD_CTRL,
)
from OpenGL.GL import *
from OpenGL.GLU import *

W, H = 640, 480

FACES = (((0, 0, 1), (1.0, 0.3, 0.3), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))),
         ((0, 0, -1), (0.3, 1.0, 0.3), ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1))),
         ((1, 0, 0), (0.3, 0.5, 1.0), ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1))),
         ((-1, 0, 0), (1.0, 0.9, 0.2), ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1))),
         ((0, 1, 0), (0.9, 0.4, 1.0), ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1))),
         ((0, -1, 0), (0.3, 1.0, 1.0), ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1))))

PRESETS = (
    {
        "name": "Clasico",
        "bg": (0.08, 0.09, 0.16, 1.0),
        "ambient": (0.22, 0.22, 0.28, 1.0),
        "floor_tint": (1.0, 1.0, 1.0),
        "specular": (0.25, 0.25, 0.25, 1.0),
        "shininess": 18.0,
        "l0_pos": (4.0, 6.0, 5.0, 1.0),
        "l0_amb": (0.08, 0.08, 0.10, 1.0),
        "l0_dif": (1.0, 0.98, 0.94, 1.0),
        "l0_spec": (0.40, 0.40, 0.45, 1.0),
        "l1_on": False,
        "orbit_lights": False,
    },
    {
        "name": "Atardecer",
        "bg": (0.14, 0.07, 0.11, 1.0),
        "ambient": (0.24, 0.14, 0.16, 1.0),
        "floor_tint": (1.0, 0.92, 0.88),
        "specular": (0.65, 0.60, 0.55, 1.0),
        "shininess": 30.0,
        "l0_pos": (5.0, 5.0, 4.0, 1.0),
        "l0_amb": (0.10, 0.04, 0.03, 1.0),
        "l0_dif": (1.0, 0.62, 0.28, 1.0),
        "l0_spec": (1.0, 0.78, 0.45, 1.0),
        "l1_on": True,
        "l1_pos": (-5.0, 3.0, -4.0, 1.0),
        "l1_amb": (0.02, 0.03, 0.08, 1.0),
        "l1_dif": (0.38, 0.48, 0.95, 1.0),
        "l1_spec": (0.45, 0.55, 1.0, 1.0),
        "orbit_lights": False,
    },
    {
        "name": "Neon",
        "bg": (0.03, 0.04, 0.08, 1.0),
        "ambient": (0.10, 0.12, 0.18, 1.0),
        "floor_tint": (0.76, 0.88, 1.0),
        "specular": (0.85, 0.85, 0.95, 1.0),
        "shininess": 38.0,
        "l0_pos": (4.5, 4.5, 4.5, 1.0),
        "l0_amb": (0.02, 0.06, 0.08, 1.0),
        "l0_dif": (0.15, 0.92, 1.0, 1.0),
        "l0_spec": (0.35, 1.0, 1.0, 1.0),
        "l1_on": True,
        "l1_pos": (-4.5, 3.5, -4.5, 1.0),
        "l1_amb": (0.06, 0.01, 0.05, 1.0),
        "l1_dif": (1.0, 0.22, 0.78, 1.0),
        "l1_spec": (1.0, 0.35, 0.85, 1.0),
        "orbit_lights": True,
    },
)


def _ticks_ms():
    fn = getattr(time, "ticks_ms", None)
    return fn() if fn is not None else pygame.time.get_ticks()


def _ticks_diff(a, b):
    fn = getattr(time, "ticks_diff", None)
    return fn(a, b) if fn is not None else (a - b)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def checker_texture():
    """A 64x64 chessboard, as RGB bytes."""
    light = bytes((220, 220, 230)) * 8
    dark = bytes((60, 70, 110)) * 8
    row_even = (dark + light) * 4
    row_odd = (light + dark) * 4
    band_even = row_even * 8
    band_odd = row_odd * 8
    data = (band_even + band_odd) * 4
    tex = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, 64, 64, 0, GL_RGB, GL_UNSIGNED_BYTE, data)
    return tex


def cube():
    glBegin(GL_QUADS)
    for normal, color, corners in FACES:
        glNormal3fv(normal)
        glColor3fv(color)
        for v in corners:
            glVertex3fv(v)
    glEnd()


def floor(tex, tint=(1.0, 1.0, 1.0)):
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, tex)
    glColor3f(tint[0], tint[1], tint[2])
    glNormal3f(0, 1, 0)
    glBegin(GL_QUADS)
    for (x, z, s, t) in ((-6, -6, 0, 0), (6, -6, 3, 0), (6, 6, 3, 3), (-6, 6, 0, 3)):
        glTexCoord2f(s, t)
        glVertex3f(x, -2, z)
    glEnd()
    glDisable(GL_TEXTURE_2D)


def _apply_preset(idx):
    p = PRESETS[idx]
    glClearColor(*p["bg"])
    glLightModelfv(GL_LIGHT_MODEL_AMBIENT, p["ambient"])
    glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, p["specular"])
    glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, p["shininess"])
    glLightfv(GL_LIGHT0, GL_AMBIENT, p["l0_amb"])
    glLightfv(GL_LIGHT0, GL_DIFFUSE, p["l0_dif"])
    glLightfv(GL_LIGHT0, GL_SPECULAR, p["l0_spec"])
    if p["l1_on"]:
        glEnable(GL_LIGHT1)
        glLightfv(GL_LIGHT1, GL_AMBIENT, p["l1_amb"])
        glLightfv(GL_LIGHT1, GL_DIFFUSE, p["l1_dif"])
        glLightfv(GL_LIGHT1, GL_SPECULAR, p["l1_spec"])
    else:
        glDisable(GL_LIGHT1)


class _HudOverlay:
    """Cached macOS Liquid Glass 2D HUD overlay for SnakeyOS OpenGL surfaces."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.enabled = True
        self._desktop = self._load_desktop()
        self._fonts = {}
        self._top_key = None
        self._top_surf = None
        self._btn_key = None
        self._btn_surf = None
        self._help_key = None
        self._help_surf = None
        self.help_rect = pygame.Rect(max(8, w - 104), 12, 92, 30)

    def _load_desktop(self):
        try:
            from desktop import theme as T, ui, glass
            return (T, ui, glass)
        except Exception:
            return None

    def _font(self, size, bold=False):
        if self._desktop is not None:
            return self._desktop[1].font(size, bold=bold)
        key = (size, bold)
        f = self._fonts.get(key)
        if f is None:
            pygame.font.init()
            f = pygame.font.SysFont("sans", size, bold)
            self._fonts[key] = f
        return f

    def _text_size(self, s, f):
        if self._desktop is not None:
            return self._desktop[1].width(s, f), f.get_height()
        return f.size(s)

    def _draw_text(self, surf, s, x, y, color, f, center=False):
        if self._desktop is not None:
            self._desktop[1].text(surf, s, x, y, color, f, center=center)
            return
        img = f.render(s, True, color)
        if center:
            x -= img.get_width() // 2
        surf.blit(img, (x, y))

    def _glass_panel(self, w, h, radius=14, alpha=176):
        if self._desktop is not None:
            return self._desktop[2].panel(w, h, radius, alpha)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        pygame.draw.rect(surf, (22, 26, 38, alpha), (0, 0, w, h), 0, radius)
        pygame.draw.rect(surf, (255, 255, 255, 72), (0, 0, w, h), 1, radius)
        return surf

    def _palette(self):
        if self._desktop is not None:
            T = self._desktop[0]
            return getattr(T, "mode", "claro"), T.GLASS_TEXT, T.MUTED, T.ACCENT, T.GREEN, T.YELLOW
        return "oscuro", (238, 242, 250), (160, 168, 184), (52, 120, 246), (40, 200, 64), (254, 188, 46)

    def draw(self, screen, preset_idx, wire, lit, paused, fps, show_help):
        if not self.enabled or screen is None:
            return
        mode, ink, muted, accent, green, yellow = self._palette()
        fps_label = "%.1f fps" % fps

        # Top-left status pill
        top_key = (preset_idx, wire, lit, paused, fps_label, mode)
        if top_key != self._top_key:
            self._top_key = top_key
            fb = self._font(13, bold=True)
            f = self._font(12)
            tags = ["%d %s" % (preset_idx + 1, PRESETS[preset_idx]["name"])]
            if wire:
                tags.append("Malla")
            if not lit:
                tags.append("Sin luz")
            if paused:
                tags.append("Pausa")
            meta = "  ·  ".join(tags)
            tw_title, th = self._text_size("Cubo 3D", fb)
            tw_meta, _ = self._text_size(meta, f)
            tw_fps, _ = self._text_size(fps_label, f)
            pw = min(self.w - 130, 26 + tw_title + 14 + tw_meta + 16 + tw_fps + 14)
            ph = 30
            s = pygame.Surface((pw, ph), pygame.SRCALPHA)
            s.fill((0, 0, 0, 0))
            s.blit(self._glass_panel(pw, ph, 14, 182), (0, 0))
            dot_col = yellow if paused else green
            pygame.draw.circle(s, dot_col, (14, ph // 2), 4)
            ty = (ph - th) // 2
            x = 24
            self._draw_text(s, "Cubo 3D", x, ty, ink, fb)
            x += tw_title + 12
            if x + tw_meta < pw - tw_fps - 12:
                self._draw_text(s, meta, x, ty + 1, accent if mode == "claro" else ink, f)
            self._draw_text(s, fps_label, pw - tw_fps - 12, ty + 1, muted, f)
            self._top_surf = s

        # Top-right help toggle pill
        btn_text = "H Ocultar" if show_help else "H Ayuda"
        btn_key = (btn_text, mode)
        if btn_key != self._btn_key:
            self._btn_key = btn_key
            f = self._font(12, bold=True)
            tw, th = self._text_size(btn_text, f)
            pw = tw + 22
            ph = 30
            s = pygame.Surface((pw, ph), pygame.SRCALPHA)
            s.fill((0, 0, 0, 0))
            s.blit(self._glass_panel(pw, ph, 14, 182), (0, 0))
            self._draw_text(s, btn_text, pw // 2, (ph - th) // 2, ink, f, center=True)
            self._btn_surf = s
            self.help_rect = pygame.Rect(self.w - pw - 12, 12, pw, ph)

        # Bottom controls legend card
        if show_help:
            help_key = (mode, self.w)
            if help_key != self._help_key:
                self._help_key = help_key
                f = self._font(11)
                line1 = "Orbitar: Arrastrar o Flechas   |   Zoom: Rueda o +/-   |   Pausa: Espacio   |   Reset: R"
                line2 = "Malla: W   |   Luz: L   |   Escenas: 1 Clasico · 2 Atardecer · 3 Neon   |   Salir: Esc"
                w1, lh = self._text_size(line1, f)
                w2, _ = self._text_size(line2, f)
                pw = min(self.w - 24, max(w1, w2) + 28)
                ph = lh * 2 + 18
                s = pygame.Surface((pw, ph), pygame.SRCALPHA)
                s.fill((0, 0, 0, 0))
                s.blit(self._glass_panel(pw, ph, 14, 178), (0, 0))
                self._draw_text(s, line1, pw // 2, 7, ink, f, center=True)
                self._draw_text(s, line2, pw // 2, 10 + lh, muted, f, center=True)
                self._help_surf = s

        try:
            screen.blit(self._top_surf, (12, 12))
            screen.blit(self._btn_surf, self.help_rect.topleft)
            if show_help and self._help_surf is not None:
                hx = (self.w - self._help_surf.get_width()) // 2
                hy = self.h - self._help_surf.get_height() - 12
                screen.blit(self._help_surf, (hx, hy))
        except Exception:
            # Real PyOpenGL/SDL2 surfaces forbid 2D blit onto OPENGL buffers
            self.enabled = False


def main():
    pygame.init()
    screen = pygame.display.set_mode((W, H), DOUBLEBUF | OPENGL)
    sw, sh = screen.get_size()
    pygame.display.set_caption("Cubo 3D (OpenGL)")

    glViewport(0, 0, sw, sh)
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    gluPerspective(45, sw / max(1, sh), 0.5, 60.0)
    glMatrixMode(GL_MODELVIEW)
    glEnable(GL_DEPTH_TEST)
    glEnable(GL_LIGHTING)
    glEnable(GL_LIGHT0)
    glEnable(GL_COLOR_MATERIAL)
    glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)

    tex = checker_texture()
    cube_list = glGenLists(1)
    glNewList(cube_list, GL_COMPILE)
    cube()
    glEndList()

    spheres = glGenLists(1)
    glNewList(spheres, GL_COMPILE)
    q = gluNewQuadric()
    for i in range(6):
        a = i * math.pi / 3
        glPushMatrix()
        glTranslatef(4 * math.cos(a), -1.4, 4 * math.sin(a))
        glColor3f(0.5 + 0.5 * math.cos(a), 0.6, 0.5 + 0.5 * math.sin(a))
        gluSphere(q, 0.5, 10, 8)
        glPopMatrix()
    glEndList()

    preset_idx = 0
    _apply_preset(preset_idx)

    yaw = target_yaw = 30.0
    pitch = target_pitch = 20.0
    dist = target_dist = 12.0
    angle = 0.0
    ring_angle = 0.0
    wire = False
    lit = True
    paused = False
    show_help = True
    dragging = False
    last_mouse = (0, 0)

    hud = _HudOverlay(sw, sh)
    clock = pygame.time.Clock()
    last_ms = _ticks_ms()
    fps_t0 = last_ms
    frames = 0
    fps = 60.0

    while True:
        now = _ticks_ms()
        dt = max(0.0, min(0.1, _ticks_diff(now, last_ms) / 1000.0))
        last_ms = now

        for ev in pygame.event.get():
            if ev.type == QUIT:
                return
            if ev.type == KEYDOWN:
                mod = getattr(ev, "mod", 0)
                if ev.key == K_ESCAPE or (ev.key == K_q and (mod & KMOD_CTRL)):
                    return
                if ev.key == K_w:
                    wire = not wire
                    glPolygonMode(GL_FRONT_AND_BACK, GL_LINE if wire else GL_FILL)
                    _sfx("click")
                elif ev.key == K_l:
                    lit = not lit
                    (glEnable if lit else glDisable)(GL_LIGHTING)
                    _sfx("click")
                elif ev.key == K_SPACE:
                    paused = not paused
                    _sfx("click")
                elif ev.key == K_r:
                    target_yaw, target_pitch, target_dist = 30.0, 20.0, 12.0
                    _sfx("click")
                elif ev.key in (K_h, K_QUESTION, K_SLASH):
                    show_help = not show_help
                    _sfx("click")
                elif ev.key in (K_1, K_KP1):
                    preset_idx = 0
                    _apply_preset(preset_idx)
                    _sfx("click")
                elif ev.key in (K_2, K_KP2):
                    preset_idx = 1
                    _apply_preset(preset_idx)
                    _sfx("click")
                elif ev.key in (K_3, K_KP3):
                    preset_idx = 2
                    _apply_preset(preset_idx)
                    _sfx("click")
            elif ev.type == MOUSEBUTTONDOWN:
                if ev.button == 1:
                    if hud.enabled and hud.help_rect.collidepoint(ev.pos):
                        show_help = not show_help
                        _sfx("click")
                    else:
                        dragging = True
                        last_mouse = ev.pos
                elif ev.button == 4:
                    target_dist = max(5.0, target_dist - 1.2)
                elif ev.button == 5:
                    target_dist = min(24.0, target_dist + 1.2)
            elif ev.type == MOUSEBUTTONUP:
                if ev.button == 1:
                    dragging = False
            elif ev.type == MOUSEMOTION:
                if dragging:
                    buttons = getattr(ev, "buttons", (1, 0, 0))
                    if not buttons[0]:
                        dragging = False
                    else:
                        dx = ev.pos[0] - last_mouse[0]
                        dy = ev.pos[1] - last_mouse[1]
                        last_mouse = ev.pos
                        target_yaw += dx * 0.45
                        target_pitch = max(-8.0, min(85.0, target_pitch + dy * 0.35))
            elif ev.type == MOUSEWHEEL:
                target_dist = max(5.0, min(24.0, target_dist - ev.y * 1.2))

        keys = pygame.key.get_pressed()
        target_yaw += (keys[K_RIGHT] - keys[K_LEFT]) * 110.0 * dt
        target_pitch = max(-8.0, min(85.0, target_pitch + (keys[K_DOWN] - keys[K_UP]) * 75.0 * dt))
        zoom_in = keys[K_PLUS] or keys[K_EQUALS] or keys[K_KP_PLUS]
        zoom_out = keys[K_MINUS] or keys[K_KP_MINUS]
        if zoom_in or zoom_out:
            target_dist = max(5.0, min(24.0, target_dist + (zoom_out - zoom_in) * 8.0 * dt))

        # Smooth camera damping
        ease = min(1.0, dt * 14.0) if dt > 0 else 1.0
        yaw += (target_yaw - yaw) * ease
        pitch += (target_pitch - pitch) * ease
        dist += (target_dist - dist) * ease

        if not paused:
            angle = (angle + 90.0 * dt) % 360.0
            ring_angle = (ring_angle + 18.0 * dt) % 360.0

        preset = PRESETS[preset_idx]
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        glTranslatef(0, 0, -dist)
        glRotatef(pitch, 1, 0, 0)
        glRotatef(yaw, 0, 1, 0)

        if preset["orbit_lights"]:
            la = math.radians(ring_angle * 2.0)
            glLightfv(GL_LIGHT0, GL_POSITION, (4.8 * math.cos(la), 4.5, 4.8 * math.sin(la), 1.0))
            glLightfv(GL_LIGHT1, GL_POSITION, (-4.8 * math.cos(la), 3.5, -4.8 * math.sin(la), 1.0))
        else:
            glLightfv(GL_LIGHT0, GL_POSITION, preset["l0_pos"])
            if preset["l1_on"]:
                glLightfv(GL_LIGHT1, GL_POSITION, preset["l1_pos"])

        floor(tex, preset["floor_tint"])

        glPushMatrix()
        glRotatef(ring_angle, 0, 1, 0)
        glCallList(spheres)
        glPopMatrix()

        glPushMatrix()
        glRotatef(angle, 1, 1, 0)
        glCallList(cube_list)
        glPopMatrix()

        hud.draw(screen, preset_idx, wire, lit, paused, fps, show_help)
        pygame.display.flip()

        frames += 1
        elapsed_ms = _ticks_diff(now, fps_t0)
        if elapsed_ms >= 500:
            fps = (frames * 1000.0) / elapsed_ms if elapsed_ms > 0 else 0.0
            frames = 0
            fps_t0 = now
            pygame.display.set_caption("Cubo 3D (%s) - %.1f fps" % (preset["name"], fps))
        clock.tick(60)


main()
