# The window manager: macOS Liquid Glass windows, top bar, dock, widgets and launcher.
#
# Each window belongs to an app object (see App below and desktop/apps).
# Everything is redrawn into one screen Surface, then flipped.
import time
from desktop.watchdog import watch
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, icons, glass, soft, wallpapers, menus, workspaces
from desktop.shell import Shell

wm = None
START = []          # [(app name, arg...)] opened when the desktop starts
SCRIPT = []         # [(ms after start, fn)]: scripted actions (demos, tests)
HEADLESS_IDLE = 10000   # ms: with no screen, the desktop ends after this long with nothing to do


def _sfx(name, priority=False):
    try:
        from desktop import sounds
        sounds.play(name, priority=priority)
    except Exception:
        pass


class App:
    """Base class for desktop apps. Override what you need."""
    title = "App"
    size = (480, 320)
    resizable = True

    def __init__(self, win, *args):
        self.win = win

    def draw(self, surf):
        surf.fill(T.WIN_BG)

    def event(self, ev, pos):
        return False

    def tick(self, now_ms):
        """Called every frame; return True to be redrawn."""
        return False

    def resized(self, w, h):
        pass

    def close(self):
        return True                    # False keeps the window open

    def redraw(self):
        self.win.dirty = True


class Window:
    def __init__(self, app_class, args, name):
        sw, sh = T.SCREEN
        w, h = app_class.size
        w = min(w, sw - 20)
        h = min(h, sh - T.TOP_H - T.DOCK_H - T.TITLE_H - 20)
        n = len(wm.windows)
        self.x = max(0, min((sw - w) // 2 - 120 + 30 * (n % 8), sw - w - 2))
        self.y = max(T.TOP_H + 8, min(T.TOP_H + 28 + 26 * (n % 8), sh - T.DOCK_H - T.TITLE_H - h - 8))
        self.w, self.h = w, h                         # client size
        self.surf = pygame.Surface((w, h))
        self.name = name
        self.ws = wm.ws
        self.minimized = False
        self.maximized = False
        self.saved = None
        self.dirty = True
        self.shadow = None
        self.app = app_class(self, *args)
        self.title = getattr(self.app, "title", app_class.title)

    def frame_rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h + T.TITLE_H)

    def client_origin(self):
        return self.x, self.y + T.TITLE_H

    def buttons(self):
        """(close, minimize, maximize) macOS traffic lights on the left of the title bar."""
        close = pygame.Rect(self.x + 8, self.y, 20, T.TITLE_H)
        mini = pygame.Rect(self.x + 28, self.y, 20, T.TITLE_H)
        maxi = pygame.Rect(self.x + 48, self.y, 20, T.TITLE_H)
        return [close, mini, maxi]

    def resize(self, w, h):
        w, h = max(200, w), max(100, h)
        if (w, h) == (self.w, self.h):
            return
        self.w, self.h = w, h
        self.surf = pygame.Surface((w, h))
        self.shadow = None
        self.app.resized(w, h)
        self.dirty = True

    def toggle_maximize(self):
        old_fr = self.frame_rect()
        if self.maximized:
            self.restore()
            _sfx("maximize")
        else:
            self.snap(work_area())
            self.maximized = True
            _sfx("maximize")
        if wm:
            wm._add_anim("snap", self, old_fr, self.frame_rect(), 145)

    def snap(self, frame):
        if self.saved is None:
            self.saved = (self.x, self.y, self.w, self.h)
        self.maximized = False
        self.x, self.y = frame.x, frame.y
        self.resize(frame.w, frame.h - T.TITLE_H)

    def restore(self):
        if self.saved:
            self.x, self.y, w, h = self.saved
            self.saved = None
            self.resize(w, h)
        self.maximized = False

    def snapped(self):
        return self.saved is not None

    def set_title(self, s):
        self.title = s
        if wm:
            wm.dirty = True


BTN_W = 20

LAYOUTS = [
    [(0, 0, .5, 1), (.5, 0, .5, 1)],
    [(0, 0, 2 / 3, 1), (2 / 3, 0, 1 / 3, 1)],
    [(0, 0, 1 / 3, 1), (1 / 3, 0, 1 / 3, 1), (2 / 3, 0, 1 / 3, 1)],
    [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .5, .5), (.5, .5, .5, .5)],
]


def work_area():
    sw, sh = T.SCREEN
    return pygame.Rect(0, T.TOP_H, sw, sh - T.TOP_H - T.DOCK_H)


def zone_rect(zone):
    a = work_area()
    x, y, w, h = zone
    return pygame.Rect(a.x + int(a.w * x), a.y + int(a.h * y), int(a.w * w), int(a.h * h))


def _shadow(w, h):
    return glass.shadow(w, h, T.RADIUS, 14)


def _lerp_rect(a, b, t):
    return pygame.Rect(
        int(a.x + (b.x - a.x) * t),
        int(a.y + (b.y - a.y) * t),
        max(36, int(a.w + (b.w - a.w) * t)),
        max(T.TITLE_H + 16, int(a.h + (b.h - a.h) * t)),
    )


class WindowManager:
    def __init__(self):
        global wm
        try:
            from pyos import settings
            settings.apply_all()
        except Exception as e:
            print("settings:", repr(e))
        wm = self
        self.screen = T.open_screen()
        pygame.display.set_caption("SnakeyOS")
        try:
            pygame.key.set_repeat(350, 40)
        except Exception:
            pass
        self.windows = []
        self.ws = 0
        self.drag = None
        self.shell = Shell(self)
        self.dirty = True
        self.running = True
        self.after = None
        self.clock = pygame.time.Clock()
        self.notice = ("", 0, 0)         # (text, until_ms, start_ms)
        self.caption = ("", 0)
        self.mouse = (0, 0)
        self.last_title_click = (0, None)
        self.update_checked = False
        self.hub = None
        self.hover_key = None
        self.hover_since = 0
        self.snap_preview = None
        self.desktop_focus = False
        self.shadow, self.shadow_key = None, None
        self.anims = []
        self.dock_scales = {}
        self._dock_anim = False
        self._snap_glass_key = None
        self._snap_glass = None
        self._headless = pygame.display.get_driver() == "dummy"
        from pyos import config
        self.wall_index = config.get("wallpaper", 0)
        cached = globals().get("_cached_wallpaper")
        self.wallpaper = cached if cached is not None and self.wall_index == 0 and \
            cached.get_size() == tuple(T.SCREEN) else wallpaper(self.wall_index)
        self.dialog = None
        self.last_input = time.ticks_ms()
        self.screen_off = False
        self.menu = None
        self.calls = []
        self.cpu_load = 0.0
        from desktop.deskicons import DesktopIcons
        self.icons = DesktopIcons(self)

    # the application menu is one of the shell's panels
    def _get_launcher(self):
        pop = self.shell.pop
        return pop if pop is not None and getattr(pop, "kind", None) == "apps" else None

    def _set_launcher(self, value):
        if value is None and self._get_launcher():
            self.shell.pop = None
            self.dirty = True

    launcher = property(_get_launcher, _set_launcher)

    def shown(self, win):
        return not win.minimized and win.ws == self.ws

    def icon_of(self, name):
        from desktop import apps
        return apps.icon_name(name)

    def _anims_on(self):
        return (not self._headless) and (_setting("animaciones") is not False) and (self.screen is not None)

    def _add_anim(self, kind, win, r_from, r_to, dur=150, snap=None):
        if not self._anims_on():
            return
        self.anims = [a for a in self.anims if a["win"] is not win]
        self.anims.append({
            "kind": kind, "win": win, "from": pygame.Rect(r_from), "to": pygame.Rect(r_to),
            "t0": time.ticks_ms(), "dur": dur, "snap": snap,
        })
        self.dirty = True

    def _dock_target_rect(self, name):
        panel, items = self.dock_rects()
        for n, r in items:
            if n == name:
                return r
        return pygame.Rect(panel.centerx - 24, panel.centery - 24, 48, 48)

    # ---- windows ----
    def open(self, app_class, *args, name=None):
        win = Window(app_class, args, name or "about")
        self.shell.pop = None
        self.windows.append(win)
        try:
            win.app.draw(win.surf)
            win.dirty = False
        except Exception:
            pass
        fr = win.frame_rect()
        start = pygame.Rect(0, 0, int(fr.w * 0.86), int(fr.h * 0.86))
        start.center = fr.center
        self._add_anim("open", win, start, fr, 150)
        _sfx("open")
        self.dirty = True
        return win

    def zoom_in(self, win, frames=6):
        """Compatibility hook: animations are now non-blocking in self.anims."""
        fr = win.frame_rect()
        start = pygame.Rect(0, 0, int(fr.w * 0.86), int(fr.h * 0.86))
        start.center = fr.center
        self._add_anim("open", win, start, fr, 150)

    def close(self, win):
        try:
            ok = win.app.close()
        except Exception as e:
            self.error(e)
            ok = True
        if ok is False:
            return
        snap = None
        if self._anims_on() and not win.minimized and win.surf is not None:
            try:
                snap = pygame.transform.scale(win.surf, (max(16, win.w // 2), max(12, win.h // 2)))
            except Exception:
                snap = None
            fr = win.frame_rect()
            to = pygame.Rect(0, 0, int(fr.w * 0.84), int(fr.h * 0.84))
            to.center = fr.center
            self._add_anim("close", win, fr, to, 125, snap=snap)
        if win in self.windows:
            self.windows.remove(win)
        win.app = win.surf = win.shadow = None
        _sfx("close")
        import gc
        gc.collect()
        self.dirty = True

    def drop(self, win):
        """Close a window whose app stopped answering, without asking it anything."""
        if win in self.windows:
            self.windows.remove(win)
        self.toast("error: %s no respondía y se cerró" % win.title)
        win.app = win.surf = win.shadow = None
        self.drag = None
        self.dirty = True

    def minimize(self, win):
        if win.minimized:
            return
        snap = None
        if self._anims_on() and win.surf is not None:
            try:
                snap = pygame.transform.scale(win.surf, (max(16, win.w // 2), max(12, win.h // 2)))
            except Exception:
                snap = None
            self._add_anim("minimize", win, win.frame_rect(), self._dock_target_rect(win.name), 165, snap=snap)
        win.minimized = True
        _sfx("minimize")
        self.dirty = True

    def focus(self, win):
        was_min = win.minimized
        was_top = (win is self.top())
        if win in self.windows:
            self.windows.remove(win)
            self.windows.append(win)
        win.minimized = False
        if win.ws != self.ws:
            workspaces.go(self, win.ws)
        if was_min:
            self._add_anim("restore", win, self._dock_target_rect(win.name), win.frame_rect(), 165)
            _sfx("maximize")
        elif not was_top:
            _sfx("focus")
        self.dirty = True

    def top(self):
        for w in reversed(self.windows):
            if self.shown(w):
                return w
        return None

    def window_at(self, pos):
        for w in reversed(self.windows):
            if self.shown(w) and w.frame_rect().collidepoint(pos):
                return w
        return None

    def launch(self, target, *args):
        from desktop import apps
        try:
            if callable(target) and not isinstance(target, type):
                return target()
            if isinstance(target, str) and apps.info(target).get("mode") == "fullscreen":
                return self.run_fullscreen(apps.info(target)["path"])
            cls = apps.load(target) if isinstance(target, str) else target
            if cls is None:
                return None
            if isinstance(target, str):
                from desktop.launcher import remember
                remember(target, args)
            return self.open(cls, *args, name=target if isinstance(target, str) else None)
        except Exception as e:
            self.error(e)

    def run_fullscreen(self, path):
        watch.pause()
        display = pygame.display
        saved = (display.quit, pygame.quit, display.set_mode)
        display.quit = pygame.quit = lambda: None
        self.fullscreen = path
        try:
            ns = {"__name__": "__main__", "__file__": path}
            with open(path) as f:
                exec(compile(f.read(), path, "exec"), ns)
        except SystemExit:
            pass
        except Exception as e:
            self.error(e)
        finally:
            self.fullscreen = None
            display.quit, pygame.quit, display.set_mode = saved
            try:
                from OpenGL import context
                context.current = None
            except ImportError:
                pass
            import gc
            gc.collect()
            self.screen = T.open_screen()
            pygame.event.get()
            for w in self.windows:
                w.dirty = True
            self.dirty = True

    def later(self, fn):
        self.calls.append(fn)

    # ---- dialogs, menus, wallpaper ----
    def ask(self, title, message, text, on_done):
        from desktop.dialog import Dialog
        self.dialog = Dialog(self, title, message, text, (("Cancelar", False), ("Aceptar", True)), on_done)
        self.dirty = True

    def confirm(self, title, message, on_done):
        from desktop.dialog import Dialog
        self.dialog = Dialog(self, title, message, None, (("Cancelar", False), ("Aceptar", True)), on_done)
        self.dirty = True

    def context_menu(self, pos, items, bar=None):
        _sfx("menu")
        self.menu = menus.Menu(self, pos, items, bar)
        self.dirty = True

    def next_wallpaper(self):
        from pyos import config
        self.wall_index = (self.wall_index + 1) % wallpaper_count()
        config.set("wallpaper", self.wall_index)
        self.wallpaper = wallpaper(self.wall_index)
        glass.clear_cache()
        self.dirty = True

    def toast(self, s, title="", app=None, action=None):
        note = self.shell.center.add(s, title, app, action)
        self.dirty = True
        if getattr(self.shell.pop, "kind", None) == "notes":
            return                       # the list itself shows it
        if _setting("notificaciones") is False and not note.error:
            return
        now = time.ticks_ms()
        self.notice = (s, now + 3500, now)
        _sfx("error" if note.error else "notify")

    def error(self, e):
        import io
        import sys
        buf = io.StringIO()
        sys.print_exception(e, buf)
        try:
            from kernel import log
            import _kernel
            log.error("desktop: " + buf.getvalue().strip().replace("\n", " | "))
            _kernel.serial_write(buf.getvalue().encode())
        except Exception:
            pass
        self.toast("error: %r" % e)

    # ---- drawing ----
    def _draw_anim(self, scr, anim, now):
        dur = max(1, anim["dur"])
        t = min(1.0, max(0.0, time.ticks_diff(now, anim["t0"]) / float(dur)))
        kind = anim["kind"]
        if kind in ("close", "minimize"):
            ease = t * t
            alpha = int(235 * (1.0 - t * 0.75))
        else:
            ease = 1.0 - (1.0 - t) ** 3
            alpha = int(120 + 135 * ease)
        r = _lerp_rect(anim["from"], anim["to"], ease)
        pygame.draw.rect(scr, T.WIN_BORDER, r.inflate(2, 2), 0, T.RADIUS)
        pygame.draw.rect(scr, T.TITLE_BG, r, 0, T.RADIUS)
        snap = anim.get("snap")
        if snap is None and anim["win"] is not None:
            snap = getattr(anim["win"], "surf", None)
        ch = r.h - T.TITLE_H
        if snap is not None and ch > 8 and r.w > 12:
            try:
                scaled = pygame.transform.scale(snap, (r.w, ch))
                if alpha < 250:
                    scaled.set_alpha(alpha)
                scr.blit(scaled, (r.x, r.y + T.TITLE_H))
            except Exception:
                pass

    def draw_corners(self, scr, win):
        """Round the bottom of a window again after its (square) contents were drawn."""
        keep = getattr(win, "corners", None)
        if keep is None:
            return
        fr = win.frame_rect()
        r = T.RADIUS + 1
        ring = soft.corner_ring(r, T.WIN_BORDER)
        for i, x in enumerate((fr.x - 1, fr.right + 1 - r)):
            scr.blit(ring[i], (x, fr.bottom + 1 - r))
            scr.blit(keep[i], (x, fr.bottom + 1 - r))

    def draw(self):
        scr = self.screen
        scr.blit(self.wallpaper, (0, 0))
        if _setting("iconos_escritorio"):
            self.icons.draw(scr)
        try:
            self.draw_widgets(scr)
        except Exception as e:
            print("widgets:", repr(e))

        anim_wins = {a["win"] for a in self.anims if a["kind"] in ("open", "restore", "snap")}
        top = self.top()
        for win in self.windows:
            if not self.shown(win):
                continue
            if win.dirty:
                try:
                    with watch(win):
                        win.app.draw(win.surf)
                except Exception as e:
                    win.surf.fill(T.WIN_BG)
                    ui.text(win.surf, "draw failed: %r" % e, 10, 10, T.RED)
                win.dirty = False
            if win in anim_wins:
                continue
            self.draw_frame(scr, win, win is top)
            scr.blit(win.surf, win.client_origin())
            self.draw_corners(scr, win)

        now = time.ticks_ms()
        for a in self.anims:
            self._draw_anim(scr, a, now)

        self.draw_top_bar(scr, top)
        self.draw_dock(scr)
        self.draw_hub(scr)
        self.shell.draw(scr)
        self.shell.draw_menu(scr)
        if self.dialog:
            self.dialog.draw(scr)
        self.draw_toast(scr)
        self.draw_subtitle(scr)
        self.draw_night_light(scr)
        pygame.display.flip()
        self.dirty = False

    def draw_windows(self, wins):
        if self.shell.pop or self.shell.osd or self.menu or self.dialog or self.hub or self.drag or self.anims or \
                self._dock_anim or self.notice[0] or self.caption[0] or _setting("luz_nocturna"):
            return False
        order = [w for w in self.windows if self.shown(w)]
        for win in wins:
            r = win.frame_rect()
            for above in order[order.index(win) + 1:]:
                if above.frame_rect().colliderect(r):
                    return False
        scr = self.screen
        for win in wins:
            try:
                with watch(win):
                    win.app.draw(win.surf)
            except Exception as e:
                win.surf.fill(T.WIN_BG)
                ui.text(win.surf, "draw failed: %r" % e, 10, 10, T.RED)
            win.dirty = False
            ox, oy = win.client_origin()
            scr.blit(win.surf, (ox, oy))
            self.draw_corners(scr, win)
            pygame.display.update((ox, oy, win.w, win.h))
        return True

    # ---- settings that change the whole screen ----
    def draw_night_light(self, scr):
        strength = _setting("luz_nocturna") or 0
        if not strength:
            return
        key = (T.SCREEN, strength)
        if getattr(self, "_night", (None,))[0] != key:
            layer = pygame.Surface(T.SCREEN)
            layer.fill((255, 140, 40))
            layer.set_alpha(int(strength) * 90 // 100)
            self._night = (key, layer)
        scr.blit(self._night[1], (0, 0))

    def draw_night_light_at(self, scr, r):
        if _setting("luz_nocturna") and getattr(self, "_night", None):
            scr.blit(self._night[1], r.topleft, r)

    def restyle(self):
        self.wallpaper = wallpaper(self.wall_index)
        self.shadow, self.shadow_key = None, None
        self._snap_glass, self._snap_glass_key = None, None
        for w in self.windows:
            w.shadow = None
            w.dirty = True
        glass.clear_cache()
        _panels.clear()
        self.dirty = True

    def set_resolution(self, width, height):
        old = T.SCREEN
        try:
            self.screen = pygame.display.set_mode((width, height))
            T.SCREEN = (width, height)
        except (ValueError, OSError):
            self.screen = T.open_screen(old)
            raise
        width, height = T.SCREEN
        for w in self.windows:
            w.x = max(0, min(w.x, width - 120))
            w.y = max(T.TOP_H, min(w.y, height - T.DOCK_H - T.TITLE_H - 40))
        self.restyle()

    def check_idle(self, now):
        minutes = _setting("apagar_pantalla_min") or 0
        if minutes and not self.screen_off and time.ticks_diff(now, self.last_input) > minutes * 60000:
            self.screen_off = True
            self.screen.fill((0, 0, 0))
            pygame.display.flip()

    def wake(self):
        self.screen_off = False
        self.dirty = True
        if _setting("bloquear_al_volver"):
            try:
                from desktop import splash
                if hasattr(splash, "lock_screen"):
                    splash.lock_screen(self)
            except Exception as e:
                self.error(e)

    def draw_frame(self, scr, win, active):
        fr = win.frame_rect()
        if active:
            glass.drop_shadow(scr, fr.x, fr.y, fr.w, fr.h, T.RADIUS, 22, dy=7)
        else:
            glass.drop_shadow(scr, fr.x, fr.y, fr.w, fr.h, T.RADIUS, 12, 62, dy=3)
        r = T.RADIUS + 1                 # what is behind the round bottom corners
        old = getattr(win, "corners", None) or (None, None)
        left, right = (fr.x - 1, fr.bottom + 1 - r), (fr.right + 1 - r, fr.bottom + 1 - r)
        win.corners = (soft.keep_corner(scr, left[0], left[1], r, False, old[0]),
                       soft.keep_corner(scr, right[0], right[1], r, True, old[1]))
        pygame.draw.rect(scr, T.WIN_BORDER, fr.inflate(2, 2), 0, T.RADIUS + 1)
        tbg = T.TITLE_BG if active else T.TITLE_BG_OFF
        pygame.draw.rect(scr, tbg, fr, 0, T.RADIUS)
        if active and not glass.is_contrast():
            hi = tuple(min(255, c + 16) for c in tbg)
            pygame.draw.line(scr, hi, (win.x + T.RADIUS, win.y + 1), (win.x + win.w - T.RADIUS, win.y + 1))
        pygame.draw.line(scr, T.DIVIDER, (win.x, win.y + T.TITLE_H - 1), (win.x + win.w, win.y + T.TITLE_H - 1))

        # macOS traffic lights on the left
        hover_group = self.hover_key is not None and self.hover_key[0] is win
        hover_kind = self.hover_key[1] if hover_group else None
        if not getattr(self, "setup", False):
            scr.blit(glass.traffic_lights(active, hover_group, hover_kind), (win.x + 8, win.y + (T.TITLE_H - 20) // 2))

        # Centered icon + title (clamped to avoid traffic lights)
        f = ui.font(13, bold=True)
        ty = win.y + (T.TITLE_H - f.get_height()) // 2
        ink = T.TITLE_TEXT if active else T.TITLE_TEXT_OFF
        left_min = win.x + 80
        avail = max(24, win.w - 94)
        shown = ui.fit(win.title, max(20, avail - 24), f)
        tw = ui.width(shown, f)
        total_w = 22 + tw
        tx = max(left_min, win.x + (win.w - total_w) // 2)
        try:
            from desktop import apps
            scr.blit(icons.icon(apps.icon_name(win.name), 16, apps.label(win.name)), (tx, win.y + (T.TITLE_H - 16) // 2))
        except Exception:
            pass
        ui.text(scr, shown, tx + 22, ty, ink, f)

        if active and not win.maximized and not win.snapped() and getattr(win.app, "resizable", True):
            gx, gy = win.x + win.w - 12, win.y + T.TITLE_H + win.h - 12
            grip = T.MUTED
            for i in (4, 8):
                pygame.draw.line(scr, grip, (gx + i, gy + 10), (gx + 10, gy + i))

    # ---- the top bar: logo, SnakeyOS, menus, status icons, date ----
    MENUS = ("Archivo", "Editar", "Ver", "Ventana", "Ayuda")

    def top_menu_rects(self):
        fb, f = ui.font(14, bold=True), ui.font(14)
        x = 42 + ui.width("SnakeyOS", fb) + 20
        out = []
        for title in self.MENUS:
            w = ui.width(title, f) + 20
            out.append((title, pygame.Rect(x - 10, 2, w, T.TOP_H - 4)))
            x += w
        return out

    def top_menu(self, title, rect):
        top = self.top()
        if title == "Archivo":
            items = [("Nueva ventana de Archivos", lambda: self.launch("files"), {"key": "Super+E"}),
                     ("Abrir Terminal", lambda: self.launch("terminal"), {"key": "Ctrl+Alt+T"}), None,
                     ("Cerrar ventana", (lambda: self.close(top)) if top else None, {"key": "Alt+F4"})]
        elif title == "Editar":
            items = [("Configuración", lambda: self.launch("settings")),
                     ("Cambiar el fondo", self.next_wallpaper)]
        elif title == "Ver":
            here = [w for w in self.windows if w.ws == self.ws]
            items = [("Todas las aplicaciones", self.open_launcher, {"key": "Super"}),
                     ("Mostrar el escritorio", self.shell.show_desktop if here else None, {"key": "Super+D"}),
                     ("Todas las áreas de trabajo", lambda: self.shell.open_overview(), {"key": "Ctrl+Alt+Arriba"}),
                     None, ("Monitor del sistema", lambda: self.launch("sysmon"))]
        elif title == "Ventana":
            items = []
            for w in reversed(self.windows):
                label = w.title[:36] + ("" if w.ws == self.ws else "  (área %d)" % (w.ws + 1))
                items.append((label, lambda w=w: self.focus(w), {"check": w is top}))
            if not items:
                items = [("No hay ventanas abiertas", None)]
            elif top:
                items += [None] + self.shell.window_items(top)
        else:
            items = [("Atajos de teclado", self.shell.open_help, {"key": "Super+F1"}),
                     ("Acerca de SnakeyOS", lambda: self.launch("about")),
                     ("Buscar actualizaciones", lambda: self.launch("updates"))]
        self.context_menu((rect.x, T.TOP_H + 2), items, title)

    def draw_top_bar(self, scr, top):
        sw = T.SCREEN[0]
        scr.blit(glass.backdrop(self.wallpaper, (0, 0, sw, T.TOP_H), 0, 205, 10), (0, 0))
        f, fb = ui.font(14), ui.font(14, bold=True)
        ink = T.GLASS_TEXT
        y = (T.TOP_H - f.get_height()) // 2
        from pyos import logo
        scr.blit(logo.surface(20), (12, (T.TOP_H - 20) // 2))
        ui.text(scr, "SnakeyOS", 38, y, ink, fb)
        for title, r in self.top_menu_rects():
            if r.collidepoint(self.mouse):
                scr.blit(glass.panel(r.w, r.h, 7, 115, border=False), r.topleft)
            ui.text(scr, title, r.x + 10, y, ink, f)

        t = time.localtime()
        days = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
        months = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")
        if _setting("reloj_24h") is False:
            clock = "%d:%02d %s" % ((t[3] % 12) or 12, t[4], "p. m." if t[3] >= 12 else "a. m.")
        else:
            clock = "%02d:%02d" % (t[3], t[4])
        date = "%s %d %s  %s" % (days[t[6]], t[2], months[t[1] - 1], clock)
        x = sw - 14 - ui.width(date, f)
        self._clock_rect = pygame.Rect(x - 6, 2, ui.width(date, f) + 12, T.TOP_H - 4)
        ui.text(scr, date, x, y, ink, f)
        cy = T.TOP_H // 2
        x -= 26
        self._speaker_rect = pygame.Rect(x - 12, 2, 26, T.TOP_H - 4)
        _speaker_glyph(scr, x, cy, ink, bool(_sound_label()))
        x -= 28
        _wifi_glyph(scr, x, cy, ink, _net_label().startswith("red"))
        self.shell.draw_tray(scr, x)

    # ---- the dock: Liquid Glass, parabolic magnification ----
    def dock_items(self):
        from desktop import apps
        names = self.shell.pins()
        for w in self.windows:
            if w.name not in names:
                names.append(w.name)
        return names

    def dock_rects(self):
        names = self.dock_items()
        size = max(36, min(52, T.DOCK_H - 22))
        gap = 12
        total = len(names) * (size + gap) - gap + 32
        x0 = (T.SCREEN[0] - total) // 2
        y = T.SCREEN[1] - T.DOCK_H + (T.DOCK_H - size) // 2 - 4
        panel = pygame.Rect(x0, y - 10, total, size + 24)
        return panel, [(n, pygame.Rect(x0 + 16 + i * (size + gap), y, size, size)) for i, n in enumerate(names)]

    def draw_dock(self, scr):
        panel, items = self.dock_rects()
        scr.blit(glass.backdrop(self.wallpaper, panel, 22, 150, 10), panel.topleft)
        from desktop import apps
        running = {w.name for w in self.windows}
        near = panel.inflate(36, 36).collidepoint(self.mouse) and self._anims_on()
        mx = self.mouse[0]
        hovered = None
        animating = False

        for name, r in items:
            if r.collidepoint(self.mouse):
                hovered = (name, r)
            if near:
                dist = abs(mx - r.centerx)
                t = max(0.0, 1.0 - dist / 86.0)
                target = 1.0 + 0.28 * (t * t)
            else:
                target = 1.0
            cur = self.dock_scales.get(name, 1.0)
            if abs(target - cur) > 0.01:
                cur = cur + (target - cur) * 0.38
                animating = True
            else:
                cur = target
            self.dock_scales[name] = cur

            sz = int(round(r.w * cur))
            lift = int((sz - r.w) * 0.9)
            ix = r.centerx - sz // 2
            iy = r.bottom - sz - lift
            scr.blit(icons.icon(apps.icon_name(name), sz, apps.label(name)), (ix, iy))
            if name in running:
                dot_col = T.GLASS_TEXT if not glass.is_contrast() else T.ACCENT
                pygame.draw.circle(scr, dot_col, (r.centerx, panel.bottom - 6), 2)

        self._dock_anim = animating
        if hovered and not (self.menu or self.shell.pop):
            label = apps.label(hovered[0])
            f = ui.font(13, bold=True)
            w = ui.width(label, f) + 22
            y = panel.y - 36
            tx = max(8, min(T.SCREEN[0] - w - 8, hovered[1].centerx - w // 2))
            scr.blit(glass.panel(w, 26, 9, 232, tint=(22, 26, 36)), (tx, y))
            ui.text(scr, label, tx + w // 2, y + (26 - f.get_height()) // 2, (255, 255, 255), f, center=True)

    # ---- widgets on the right: clock, music, CPU / RAM / disk ----
    def widget_rects(self):
        sw, sh = T.SCREEN
        if sw < 1000 or sh < 600 or not _setting("iconos_escritorio"):
            return None
        x, w = sw - 26 - 272, 272
        y = T.TOP_H + 16
        clock = pygame.Rect(x, y, w, 122)
        music = pygame.Rect(x, clock.bottom + 12, w, 136)
        stats = pygame.Rect(x, music.bottom + 12, w, 112)
        if stats.bottom > sh - T.DOCK_H - 10:
            return None
        return clock, music, stats

    def music_app(self):
        for w in self.windows:
            if w.name == "music" and w.app is not None:
                return w.app
        return None

    def music_buttons(self, music):
        cy = music.bottom - 34
        return [("prev", pygame.Rect(music.centerx - 78, cy - 16, 36, 32)),
                ("play", pygame.Rect(music.centerx - 18, cy - 16, 36, 32)),
                ("next", pygame.Rect(music.centerx + 42, cy - 16, 36, 32))]

    def draw_widgets(self, scr):
        rects = self.widget_rects()
        if rects is None:
            return
        clock, music, stats = rects
        wall = self.wallpaper
        white, dim = (255, 255, 255), (214, 222, 240)
        tint = (18, 28, 52, 168)          # dark glass in every theme: white text stays readable

        # Clock widget
        scr.blit(glass.backdrop(wall, clock, 18, 168, 10, tint), clock.topleft)
        t = time.localtime()
        days = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
        months = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
                  "Octubre", "Noviembre", "Diciembre")
        big = ui.font(48, bold=True)
        ui.text(scr, "%02d:%02d" % (t[3], t[4]), clock.centerx, clock.y + 16, white, big, center=True)
        ui.text(scr, "%s, %d de %s" % (days[t[6]], t[2], months[t[1] - 1].lower()), clock.centerx, clock.y + 82, dim,
                ui.font(15), center=True)

        # Music widget
        scr.blit(glass.backdrop(wall, music, 18, 168, 10, tint), music.topleft)
        app = self.music_app()
        title, artist, playing = "Nada sonando", "Abrir Música", False
        if app is not None:
            try:
                cur = getattr(app, "song", None)
                name = getattr(cur, "title", None) if cur is not None else None
                if name:
                    title = name
                    artist = getattr(cur, "artist", "") or "Música"
                playing = bool(cur is not None and getattr(cur, "playing", False))
            except Exception:
                pass
        art = pygame.Rect(music.x + 20, music.y + 16, 62, 62)
        scr.blit(icons.icon("music", 64), (art.x - 1, art.y - 1))
        ui.text(scr, title, art.right + 14, art.y + 5, white, ui.font(15, bold=True), music.right - art.right - 26)
        ui.text(scr, artist, art.right + 14, art.y + 30, dim, ui.font(13), music.right - art.right - 26)
        for kind, r in self.music_buttons(music):
            if r.collidepoint(self.mouse):
                scr.blit(glass.panel(r.w, r.h, 10, 46, tint=(255, 255, 255), border=False), r.topleft)
            cx, cy = r.center
            if kind == "play":
                if playing:
                    pygame.draw.rect(scr, white, (cx - 7, cy - 9, 5, 18), 0, 2)
                    pygame.draw.rect(scr, white, (cx + 2, cy - 9, 5, 18), 0, 2)
                else:
                    pygame.draw.polygon(scr, white, [(cx - 6, cy - 10), (cx - 6, cy + 10), (cx + 10, cy)])
            else:
                d = -1 if kind == "prev" else 1
                pygame.draw.polygon(scr, white, [(cx - 6 * d, cy - 8), (cx - 6 * d, cy + 8), (cx + 6 * d, cy)])
                pygame.draw.rect(scr, white, (cx + 6 * d - (2 if d > 0 else 0), cy - 8, 3, 16))

        # CPU, RAM, disk widget
        scr.blit(glass.backdrop(wall, stats, 18, 168, 10, tint), stats.topleft)
        rows = (("CPU", self.cpu_load), ("RAM", _ram_share()), ("Disco", _disk_share()))
        f = ui.font(14)
        for k, (label, share) in enumerate(rows):
            yy = stats.y + 16 + k * 29
            ui.text(scr, label, stats.x + 20, yy, white, f)
            bar = pygame.Rect(stats.x + 80, yy + 6, 128, 8)
            pygame.draw.rect(scr, (90, 104, 138), bar, 0, 4)
            fill = bar.copy()
            fill.w = max(6, int(bar.w * max(0.0, min(1.0, share))))
            pygame.draw.rect(scr, white, fill, 0, 4)
            ui.text(scr, "%d%%" % int(share * 100 + 0.5), stats.right - 20 - ui.width("100%", f), yy, white, f)

    def widget_click(self, pos):
        rects = self.widget_rects()
        if rects is None:
            return False
        clock, music, stats = rects
        if clock.collidepoint(pos):
            self.launch("clock")
            return True
        if stats.collidepoint(pos):
            self.launch("sysmon")
            return True
        if music.collidepoint(pos):
            app = self.music_app()
            for kind, r in self.music_buttons(music):
                if r.collidepoint(pos):
                    _sfx("click")
                    if app is None:
                        self.launch("music")
                    else:
                        try:
                            {"prev": app.previous, "play": app.toggle, "next": app.next}[kind]()
                        except Exception as e:
                            self.error(e)
                    self.dirty = True
                    return True
            if app is None:
                self.launch("music")
            return True
        return False

    def subtitle(self, text, ms=3500):
        self.caption = (text, time.ticks_ms() + ms)
        self.dirty = True

    def draw_subtitle(self, scr):
        s, until = self.caption
        if not s or time.ticks_diff(until, time.ticks_ms()) < 0:
            return
        f = ui.font(17, bold=True)
        w = min(T.SCREEN[0] - 80, ui.width(s, f) + 48)
        x, y = (T.SCREEN[0] - w) // 2, T.SCREEN[1] - T.DOCK_H - 64
        scr.blit(glass.panel(w, 44, 14, 215), (x, y))
        ui.text(scr, s, T.SCREEN[0] // 2, y + 12, T.GLASS_TEXT, f, w - 30, center=True)

    def draw_toast(self, scr):
        s, until, started = self.notice
        now = time.ticks_ms()
        if not s or time.ticks_diff(until, now) < 0:
            return
        f = ui.font(13, bold=True)
        w = min(460, ui.width(s, f) + 44)
        slide = min(1.0, time.ticks_diff(now, started) / 140.0) if self._anims_on() else 1.0
        ease = 1.0 - (1.0 - slide) ** 3
        x = int(T.SCREEN[0] - (w + 14) * ease)
        y = T.TOP_H + 10
        glass.drop_shadow(scr, x, y, w, 40, 12, 10)
        scr.blit(glass.panel(w, 40, 12, 246), (x, y))
        dot_col = T.RED if s.startswith("error") else T.ACCENT
        pygame.draw.circle(scr, dot_col, (x + 16, y + 20), 4)
        ui.text(scr, s, x + 28, y + 12, T.GLASS_TEXT, f, w - 40)

    # ---- events ----
    def handle(self, ev):
        if ev.type == pygame.QUIT:                 # Ctrl+Q closes the window in front, never the desktop
            if self.top() and not self.dialog:
                self.close(self.top())
            return
        if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION):
            self.last_input = time.ticks_ms()
            if self.screen_off:
                self.wake()
                return
        if hasattr(ev, "pos"):
            near_dock = T.SCREEN[1] - T.DOCK_H - 42
            if ev.type == pygame.MOUSEMOTION and (ev.pos[1] > near_dock or self.mouse[1] > near_dock):
                self.dirty = True
            self.mouse = ev.pos
        if self.hub_event(ev):
            return
        if self.dialog:
            self.dialog.event(ev)
            self.dirty = True
            return
        if self.shell.event(ev):
            return
        if self.menu:
            if self.menu.event(ev):
                return
        if ev.type == pygame.MOUSEMOTION and self.icons.mouse_move(ev):
            self.dirty = True
            return
        if ev.type == pygame.MOUSEBUTTONUP and self.icons.mouse_up(ev):
            self.dirty = True
            return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F6:
            if self.windows:
                self.focus(self.windows[0])
            return
        if ev.type == pygame.MOUSEBUTTONDOWN:
            self.mouse_down(ev)
            return
        if ev.type == pygame.MOUSEMOTION and self.drag:
            win, dx, dy, mode = self.drag
            if mode == "move" and win.snapped():
                share = dx / float(max(1, win.w))
                win.restore()
                dx = int(win.w * share)
                self.drag = (win, dx, dy, mode)
            if mode == "move":
                self.snap_preview = self.edge_zone(ev.pos)
                win.x = max(-win.w + 80, min(T.SCREEN[0] - 80, ev.pos[0] - dx))
                win.y = max(T.TOP_H, min(T.SCREEN[1] - T.DOCK_H - T.TITLE_H, ev.pos[1] - dy))
            self.dirty = True
            return
        if ev.type == pygame.MOUSEBUTTONUP and self.drag:
            win, _, _, mode = self.drag
            self.drag = None
            zone = self.snap_preview
            self.snap_preview = None
            if mode == "move" and zone is not None:
                if zone == "max":
                    win.toggle_maximize()
                else:
                    old_fr = win.frame_rect()
                    win.snap(zone)
                    _sfx("maximize")
                    self._add_anim("snap", win, old_fr, win.frame_rect(), 145)
            self.dirty = True
            return
        win = self.top()
        if win is None or (ev.type == pygame.KEYDOWN and self.icons.selected is not None and self.desktop_focus):
            if ev.type == pygame.KEYDOWN and self.icons.key(ev):
                self.dirty = True
            return
        if ev.type == pygame.MOUSEMOTION and self.window_at(ev.pos) is not win and not any(getattr(ev, "buttons", (0,))):
            return
        self.send(win, ev)

    def send(self, win, ev):
        pos = None
        if hasattr(ev, "pos"):
            ox, oy = win.client_origin()
            pos = (ev.pos[0] - ox, ev.pos[1] - oy)
        try:
            with watch(win):
                if win.app.event(ev, pos):
                    win.dirty = True
                    self.dirty = True
        except Exception as e:
            self.error(e)

    def mouse_down(self, ev):
        pos = ev.pos
        if pos[1] < T.TOP_H:
            if pos[0] < 44 + ui.width("SnakeyOS", ui.font(14, bold=True)):
                if ev.button == 1:
                    self.open_launcher()
                return
            for title, r in self.top_menu_rects():
                if r.collidepoint(pos):
                    self.top_menu(title, r)
                    return
            self.shell.top_click(ev)
            return
        win = self.window_at(pos)
        if win is None and ev.button == 1 and self.widget_click(pos):
            return
        if ev.button in (4, 5):                   # the wheel does not focus or click
            if win is not None:
                self.send(win, ev)
            return
        if win is None:
            self.desktop_focus = True
            self.icons.mouse_down(ev)
            self.dirty = True
            return
        self.desktop_focus = False
        self.icons.selected = None
        if win is not self.top():
            self.focus(win)
        if pos[1] < win.y + T.TITLE_H and ev.button in (2, 3):
            if ev.button == 2:
                self.minimize(win)
            else:
                self.context_menu(pos, self.shell.window_items(win))
            return
        if ev.button == 1 and pos[1] < win.y + T.TITLE_H:
            close, mini, maxi = win.buttons()
            if close.collidepoint(pos):
                self.close(win)
            elif mini.collidepoint(pos):
                self.minimize(win)
            elif maxi.collidepoint(pos):
                self.hub = None
                if win.snapped() and not win.maximized:
                    old_fr = win.frame_rect()
                    win.restore()
                    _sfx("maximize")
                    self._add_anim("snap", win, old_fr, win.frame_rect(), 145)
                else:
                    win.toggle_maximize()
                self.dirty = True
            else:
                now = time.ticks_ms()
                if self.last_title_click[1] is win and time.ticks_diff(now, self.last_title_click[0]) < 400:
                    win.toggle_maximize()
                    self.dirty = True
                    return
                self.last_title_click = (now, win)
                self.drag = (win, pos[0] - win.x, pos[1] - win.y, "move")
            return
        self.send(win, ev)

    # ---- updates ----
    def background_update_check(self):
        try:
            from pyos import update
            c = update.config()
            if not c.get("auto_check") or update.restart_pending():
                return
            import time as _t
            if _t.time() - (c.get("last_check") or 0) < 24 * 3600:
                return
        except Exception:
            return
        import _thread

        def work():
            try:
                info = update.check()
                if info is None:
                    return
                if update.config().get("auto_install"):
                    m, package = update.download(info)
                    update.install(m, package)
                    self.later(lambda: self.toast("SnakeyOS %s instalado: reinicia para terminar" % m["version"],
                                                  action=lambda: self.launch("updates")))
                else:
                    self.later(lambda: self.toast("Hay una actualización: SnakeyOS %s" % info["version"],
                                                  action=lambda: self.launch("updates")))
            except Exception:
                pass
        _thread.start_new_thread(work, ())

    # ---- snapping ----
    def edge_zone(self, pos):
        sw, _ = T.SCREEN
        x, y = pos
        if y <= T.TOP_H + 2:
            return "max"
        if x <= 2:
            return zone_rect(LAYOUTS[0][0])
        if x >= sw - 3:
            return zone_rect(LAYOUTS[0][1])
        return None

    def hub_event(self, ev):
        if ev.type == pygame.MOUSEMOTION and not self.drag:
            key = None
            win = self.window_at(ev.pos)
            if win is not None and ev.pos[1] < win.y + T.TITLE_H:
                for kind, r in zip(("close", "min", "max"), win.buttons()):
                    if r.collidepoint(ev.pos):
                        key = (win, kind)
            if key != self.hover_key:
                self.hover_key, self.hover_since = key, time.ticks_ms()
                self.dirty = True
            if self.hub and not (self.hub[1].inflate(10, 10).collidepoint(ev.pos) or
                                 (key and key[1] == "max" and key[0] is self.hub[0])):
                self.hub = None
                self.dirty = True
            elif self.hub:
                self.dirty = True
            return False
        if self.hub and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            win, panel, zones = self.hub
            if panel.collidepoint(ev.pos):
                for r, frame in zones:
                    if r.collidepoint(ev.pos):
                        old_fr = win.frame_rect()
                        win.snap(frame)
                        self.focus(win)
                        _sfx("maximize")
                        self._add_anim("snap", win, old_fr, win.frame_rect(), 145)
                self.hub = None
                self.dirty = True
                return True
            self.hub = None
            self.dirty = True
        return False

    def check_hub(self, now):
        key = self.hover_key
        if key and key[1] == "max" and self.hub is None and time.ticks_diff(now, self.hover_since) > 500:
            win = key[0]
            if win in self.windows and not win.minimized:
                self.hub = self.make_hub(win)
                self.dirty = True

    def make_hub(self, win):
        maxi = win.buttons()[2]
        cell_w, cell_h, pad = 86, 54, 10
        panel = pygame.Rect(0, 0, pad + 2 * (cell_w + pad), pad + 2 * (cell_h + pad))
        panel.midtop = (maxi.centerx, maxi.bottom + 4)
        sw, _ = T.SCREEN
        panel.x = max(4, min(panel.x, sw - panel.w - 4))
        zones = []
        for i, layout in enumerate(LAYOUTS):
            cell = pygame.Rect(panel.x + pad + (i % 2) * (cell_w + pad), panel.y + pad + (i // 2) * (cell_h + pad),
                               cell_w, cell_h)
            for z in layout:
                r = pygame.Rect(cell.x + int(cell.w * z[0]) + 1, cell.y + int(cell.h * z[1]) + 1,
                                max(4, int(cell.w * z[2]) - 2), max(4, int(cell.h * z[3]) - 2))
                zones.append((r, zone_rect(z)))
        return (win, panel, zones)

    def draw_hub(self, scr):
        if self.snap_preview is not None:
            r = work_area() if self.snap_preview == "max" else self.snap_preview
            key = (r.w, r.h, T.ACCENT)
            if self._snap_glass_key != key:
                g = pygame.Surface(r.size, SRCALPHA)
                g.fill((0, 0, 0, 0))
                pygame.draw.rect(g, T.ACCENT + (65,), (0, 0, r.w, r.h), 0, T.RADIUS)
                pygame.draw.rect(g, T.ACCENT + (200,), (0, 0, r.w, r.h), 2, T.RADIUS)
                self._snap_glass, self._snap_glass_key = g, key
            scr.blit(self._snap_glass, r.topleft)
        if not self.hub:
            return
        win, panel, zones = self.hub
        scr.blit(glass.shadow(panel.w, panel.h, 12, 10), (panel.x - 10, panel.y - 10))
        scr.blit(glass.panel(panel.w, panel.h, 12, 232), panel.topleft)
        for r, frame in zones:
            hot = r.collidepoint(self.mouse)
            pygame.draw.rect(scr, T.ACCENT if hot else T.BUTTON_HI, r, 0, 5)

    def dock_click(self, name):
        _sfx("click")
        mine = [w for w in self.windows if w.name == name]
        if not mine:
            self.launch(name)
        elif mine[-1] is self.top():
            self.minimize(mine[-1])
        else:
            self.focus(mine[-1])
        self.dirty = True

    def open_launcher(self):
        self.shell.open_menu()

    # ---- the loop ----
    _warm = None

    def warm_up(self):
        """With nothing else to do, load what the application menu shows (one icon
        per frame): it then opens at once the first time too."""
        from desktop import apps
        if self._warm is None:
            self._warm = apps.names()
        elif self._warm:
            name = self._warm.pop()
            label = apps.label(name)
            icons.icon(apps.icon_name(name), 32, label)
            ui.render(label, T.TEXT, ui.font(13, bold=True))

    def close_apps(self):
        """Power off or restart: let every app save."""
        for win in list(self.windows):
            try:
                with watch(win):
                    win.app.close()
            except Exception as e:
                self.error(e)

    def run(self):
        from kernel import acpi
        acpi.shutdown_hooks.append(self.close_apps)
        watch.start(self)
        import micropython
        micropython.kbd_intr(-1)         # Ctrl+C is a key here (copy, stop a command), not an interrupt
        pygame.event.ctrl_c_is_key = True
        for item in START:
            self.launch(item[0], *item[1:])
        START.clear()
        script = sorted(SCRIPT, key=lambda a: a[0])
        SCRIPT.clear()
        t0 = time.ticks_ms()
        last_minute = None
        last_gc = t0
        self.cpu_load = 0.0
        drew_at = t0
        headless = self._headless
        busy_at = t0
        while self.running:
            frame_start = time.ticks_ms()
            # Coalesce consecutive MOUSEMOTION events so drag/hover stays snappy
            events = pygame.event.get()
            last_motion = None
            filtered = []
            for ev in events:
                if ev.type == pygame.MOUSEMOTION:
                    last_motion = ev
                else:
                    if last_motion is not None:
                        filtered.append(last_motion)
                        last_motion = None
                    filtered.append(ev)
            if last_motion is not None:
                filtered.append(last_motion)

            for ev in filtered:
                try:
                    self.handle(ev)
                except Exception as e:
                    self.error(e)
                    self.menu = None
                    self.dirty = True
            while self.calls:
                try:
                    self.calls.pop(0)()
                except Exception as e:
                    self.error(e)
                self.dirty = True
            now = time.ticks_ms()
            if SCRIPT:
                script.extend(SCRIPT)
                SCRIPT.clear()
                script.sort(key=lambda a: a[0])
            while script and time.ticks_diff(now, t0) >= script[0][0]:
                try:
                    script.pop(0)[1]()
                except Exception as e:
                    self.error(e)
                self.dirty = True
                busy_at = now
            if headless and not script and time.ticks_diff(now, busy_at) > HEADLESS_IDLE:
                self.running = False
                break
            for win in list(self.windows):
                try:
                    if win.app:
                        with watch(win):
                            if win.app.tick(now):
                                win.dirty = True
                except Exception as e:
                    self.error(e)
                    win.tick_errors = getattr(win, "tick_errors", 0) + 1
                    if win.tick_errors == 5 and win.app:      # failing every frame: stop asking
                        win.app.tick = lambda now: False

            # Expire finished animations
            if self.anims:
                alive = [a for a in self.anims if time.ticks_diff(now, a["t0"]) < a["dur"]]
                if len(alive) != len(self.anims):
                    self.anims = alive
                self.dirty = True

            if self._dock_anim:
                self.dirty = True

            gc_ms = max(2, int(_setting("gc_cada_s") or 5)) * 1000
            if time.ticks_diff(now, last_gc) > gc_ms:
                import gc
                if (not self.drag and not self.anims) or gc.mem_free() < (4 << 20):
                    gc.collect()
                    last_gc = now

            minute = time.localtime()[4]
            if minute != last_minute:
                last_minute = minute
                self.dirty = True
            if self.caption[0] and time.ticks_diff(now, self.caption[1]) > 0:
                self.caption = ("", 0)
                self.dirty = True
            if self.notice[0] and time.ticks_diff(now, self.notice[1]) > 0:
                self.notice = ("", 0, 0)
                self.dirty = True
            elif self.notice[0] and self._anims_on() and time.ticks_diff(now, self.notice[2]) < 160:
                self.dirty = True

            try:
                self.shell.tick(now)
                self.check_idle(now)
                if not filtered and not self.dirty and time.ticks_diff(now, t0) > 800:
                    self.warm_up()
                self.check_hub(now)
                if not self.update_checked and time.ticks_diff(now, t0) > 90000:
                    self.update_checked = True
                    self.background_update_check()
            except Exception as e:
                self.error(e)

            if self.shell.touched and not self.dirty and not self.screen_off:
                drew_at = now
                try:
                    if not self.shell.repaint():
                        self.dirty = True
                except Exception as e:
                    self.shell.pop = self.menu = None
                    self.error(e)
            if self.dirty:
                self.shell.touched = []
            changed = [w for w in self.windows if w.dirty and self.shown(w)]
            if (self.dirty or changed) and not self.screen_off:
                drew_at = now
                try:
                    if self.dirty or not self.draw_windows(changed):
                        self.draw()
                except MemoryError:
                    import desktop
                    for w in self.windows:
                        w.shadow = None
                    self.shadow, self.shadow_key = None, None
                    glass.clear_cache()
                    _panels.clear()
                    desktop.more_memory(32 << 20)
                except Exception as e:
                    self.error(e)
                    self.shell.pop = self.menu = None
                    self.dirty = False

            busy = time.ticks_diff(time.ticks_ms(), frame_start) / 33.0
            self.cpu_load = self.cpu_load * 0.9 + min(1.0, busy) * 0.1
            active = (time.ticks_diff(now, drew_at) < 450 or self.drag or self.anims or self._dock_anim)
            self.clock.tick(60 if active else 18)

        watch.stop()
        acpi.shutdown_hooks.remove(self.close_apps)
        for win in list(self.windows):
            try:
                win.app.close()
            except Exception:
                pass
        import sys
        import _kernel
        while _kernel.stdin_pending():   # the Ctrl+C bytes the windows already got
            sys.stdin.read(1)
        micropython.kbd_intr(3)
        pygame.event.ctrl_c_is_key = False
        pygame.display.quit()


# ---- pieces of the look (compatibility wrappers + cached system queries) ----

_panels = {}


def _panel(w, h, radius):
    return glass.panel(w, h, radius, 210)


def _glass(w, h, radius, alpha):
    return glass.panel(w, h, radius, alpha)


def _wifi_glyph(scr, x, cy, ink, on):
    import math as _m
    col = ink if on else (140, 150, 166)
    for k, r in enumerate((11, 7, 3)):
        rect = pygame.Rect(x - r, cy + 4 - r, 2 * r, 2 * r)
        if k < 2:
            pygame.draw.arc(scr, col, rect, _m.pi * 0.25, _m.pi * 0.75, 2)
    pygame.draw.circle(scr, col, (x, cy + 3), 2)


def _speaker_glyph(scr, x, cy, ink, on):
    import math as _m
    col = ink if on else (140, 150, 166)
    pygame.draw.rect(scr, col, (x - 8, cy - 3, 4, 7))
    pygame.draw.polygon(scr, col, [(x - 4, cy - 3), (x + 1, cy - 8), (x + 1, cy + 9), (x - 4, cy + 4)])
    if on:
        pygame.draw.arc(scr, col, (x - 2, cy - 5, 10, 12), -_m.pi / 3, _m.pi / 3, 2)
        pygame.draw.arc(scr, col, (x - 4, cy - 9, 16, 20), -_m.pi / 3, _m.pi / 3, 2)


_ram_s = {"at": 0, "v": 0.0}


def _ram_share():
    now = time.ticks_ms()
    if not _ram_s["at"] or time.ticks_diff(now, _ram_s["at"]) > 1000:
        try:
            from kernel import mm
            st = mm.stats()
            _ram_s["v"] = (st["total"] - st["free"]) / float(st["total"] or 1)
        except Exception:
            import gc
            free, used = gc.mem_free(), gc.mem_alloc()
            _ram_s["v"] = used / float(free + used or 1)
        _ram_s["at"] = now
    return _ram_s["v"]


_disk = {"at": 0, "v": 0.0}


def _disk_share():
    now = time.ticks_ms()
    if time.ticks_diff(now, _disk["at"]) > 10000 or not _disk["at"]:
        try:
            import os
            st = os.statvfs("/disk")
            total, free = st[2] * st[0], st[3] * st[0]
            _disk["v"] = (total - free) / float(total or 1)
        except Exception:
            _disk["v"] = 0.0
        _disk["at"] = now
    return _disk["v"]


def _wallpaper_pictures():
    import os
    out = []
    try:
        for name in sorted(os.listdir("/disk/Imagenes")):
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")):
                out.append("/disk/Imagenes/" + name)
    except OSError:
        pass
    return out


def wallpaper_count():
    return len(wallpapers.SET) + len(_wallpaper_pictures())


def wallpaper(index=0):
    """The built-in ones (desktop/wallpapers.py), then the pictures in /disk/Imagenes."""
    pictures = _wallpaper_pictures()
    n = len(wallpapers.SET)
    index %= n + len(pictures)
    if index >= n:
        try:
            from imaging import load
            from desktop import soft
            with open(pictures[index - n], "rb") as f:
                img = load(f.read())
            return soft.scale(img, T.SCREEN)
        except Exception:
            index = 0
    return wallpapers.paint(index, T.SCREEN)


_ram = {"at": 0, "text": ""}


def _ram_label():
    now = time.ticks_ms()
    if not _ram["text"] or time.ticks_diff(now, _ram["at"]) > 1000:
        try:
            from kernel import mm
            st = mm.stats()
            used, total = st["total"] - st["free"], st["total"]
            _ram["text"] = "RAM %.1f/%.1f GB" % (used / 2 ** 30, total / 2 ** 30) if total >= 2 ** 30 else \
                "RAM %d/%d MB" % (used >> 20, total >> 20)
        except Exception:
            import gc
            _ram["text"] = "%d MB libres" % (gc.mem_free() >> 20)
        _ram["at"] = now
    return _ram["text"]


_net = {"at": 0, "v": ""}


def _net_label():
    now = time.ticks_ms()
    if not _net["at"] or time.ticks_diff(now, _net["at"]) > 1000:
        try:
            from kernel import net
            _net["v"] = ("red " + net.ntoa(net.ip)) if net.nic is not None and net.ip else "sin red"
        except Exception:
            _net["v"] = ""
        _net["at"] = now
    return _net["v"]


def _setting(key):
    try:
        from pyos import settings
        return settings.get(key)
    except Exception:
        return None


_snd_cache = {"at": 0, "v": ""}


def _sound_label():
    now = time.ticks_ms()
    if not _snd_cache["at"] or time.ticks_diff(now, _snd_cache["at"]) > 1000:
        try:
            from kernel import sound
            _snd_cache["v"] = "sonido" if sound.card else ""
        except Exception:
            _snd_cache["v"] = ""
        _snd_cache["at"] = now
    return _snd_cache["v"]


def run():
    pygame.init()
    WindowManager().run()
