# Images: macOS Preview-style Liquid Glass image viewer.
# View PNG, BMP, GIF, JPEG and WebP files, zoom (+/-, 0 fit, wheel), rotate
# 90° (R), pan when zoomed, and browse the folder with Left / Right arrow keys.
# F5 starts a slideshow over the whole screen (Space pauses, Up/Down change
# the interval, Esc stops), Supr moves the picture to the trash (after
# asking) and F (or the Fondo button) makes it the desktop wallpaper.
import os
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App

EXT = (".png", ".bmp", ".gif", ".jpg", ".jpeg", ".webp")
WALL_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif")     # what the desktop takes as wallpaper
TOOLBAR_H = 42
PILL_H = 28
INTERVALS = (2, 3, 5, 8, 15)                              # slideshow seconds per picture
HUD_MS = 2500                                             # how long the slideshow's hint stays


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _split_path(path):
    if "/" in path:
        folder, name = path.rsplit("/", 1)
        return (folder or "/"), name
    return ".", path


class Images(App):
    title = "Imagenes"
    size = (720, 520)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        self.img = None
        self.scaled = None
        self.zoom = 1.0
        self.rot = 0
        self.pan_x = 0
        self.pan_y = 0
        self.msg = ""
        self.path = None

        self._fit_mode = False
        self._has_alpha = False
        self._checker = None  # None = auto for transparent images, True/False = forced

        self._folder_path = None
        self._folder_files = []
        self._file_index = -1

        self._rot_key = None
        self._rot_surf = None
        self._surf_cache = {}
        self._cb_key = None
        self._cb_surf = None
        self._cb_tile_key = None
        self._cb_tile = None

        self._buttons = []
        self._hover_btn = None
        self._down_btn = None
        self._dragging = False
        self._drag_last = (0, 0)

        self.show = False              # slideshow running
        self.show_paused = False
        self.show_interval = 3
        self._show_next = 0
        self._show_maxed = False       # the slideshow maximized the window
        self._show_key = None
        self._show_surf = None
        self._hud_until = 0

        self._layout()
        self.open(path or "/share/images")

    # ---- folder & loading ----

    def _scan_folder(self, folder):
        try:
            files = [n for n in sorted(os.listdir(folder)) if n.lower().endswith(EXT)]
        except OSError:
            files = []
        self._folder_path = folder
        self._folder_files = files
        return files

    def open(self, path):
        raw = (path or "").strip()
        if not raw:
            return
        if len(raw) > 1:
            raw = raw.rstrip("/")
        try:
            st = os.stat(raw)
            if st[0] & 0x4000:
                files = self._scan_folder(raw)
                if not files:
                    self.path = raw
                    self.img = None
                    self.scaled = None
                    self._file_index = -1
                    self._rot_key = None
                    self._rot_surf = None
                    self._surf_cache.clear()
                    self.msg = "No hay imagenes en " + raw
                    self.win.set_title("Imagenes")
                    self.redraw()
                    return
                raw = ("" if raw == "/" else raw) + "/" + files[0]

            folder, name = _split_path(raw)
            if folder != self._folder_path or name not in self._folder_files:
                files = self._scan_folder(folder)
            else:
                files = self._folder_files
            self._file_index = files.index(name) if name in files else -1

            self.path = raw
            img = load_any(raw)
            self.img = img
            self.rot = 0
            self.pan_x = 0
            self.pan_y = 0
            self._rot_key = None
            self._rot_surf = None
            self._surf_cache.clear()
            self._has_alpha = bool(img.get_flags() & SRCALPHA) or (img.get_colorkey() is not None)

            iw, ih = img.get_size()
            cw, ch = self._fit_bounds()
            if iw > cw or ih > ch:
                self._fit_mode = True
                self.zoom = self._fit_zoom_value()
            else:
                self._fit_mode = False
                self.zoom = 1.0
            self._update_scaled()
            self.msg = "%s  %dx%d" % (name, iw, ih)
            self.win.set_title("Imagenes - " + name)
        except Exception as e:
            self.path = raw
            self.img = None
            self.scaled = None
            self._rot_key = None
            self._rot_surf = None
            self._surf_cache.clear()
            self.msg = "No se pudo abrir: %s" % e
            self.win.set_title("Imagenes")
        self.redraw()

    def step(self, d):
        if not self.path:
            return
        folder, name = _split_path(self.path)
        if folder != self._folder_path:
            self._scan_folder(folder)
        files = self._folder_files
        if len(files) <= 1 or name not in files:
            return
        idx = (files.index(name) + d) % len(files)
        prefix = "" if folder == "/" else folder
        self.open(prefix + "/" + files[idx])

    # ---- slideshow ----

    def start_slideshow(self):
        if self.show:
            return
        if self.img is None:
            if not self._folder_files:
                ui.toast("No hay imagenes para el pase")
                return
            folder = self._folder_path or "/"
            self.open(("" if folder == "/" else folder) + "/" + self._folder_files[0])
        self.show = True
        self.show_paused = False
        self._dragging = False
        if not getattr(self.win, "maximized", True) and hasattr(self.win, "toggle_maximize"):
            self.win.toggle_maximize()               # as big as the desktop lets a window be
            self._show_maxed = True
        now = time.ticks_ms()
        self._show_next = time.ticks_add(now, self.show_interval * 1000)
        self._hud_until = time.ticks_add(now, HUD_MS)
        _sfx("click")
        self.redraw()

    def stop_slideshow(self):
        if not self.show:
            return
        self.show = False
        self._show_key = None
        self._show_surf = None
        if self._show_maxed and getattr(self.win, "maximized", False):
            self.win.toggle_maximize()
        self._show_maxed = False
        self.redraw()

    def _show_hud(self):
        self._hud_until = time.ticks_add(time.ticks_ms(), HUD_MS)

    def _show_restart_timer(self):
        self._show_next = time.ticks_add(time.ticks_ms(), self.show_interval * 1000)

    def _show_step(self, d):
        self.step(d)
        self._show_restart_timer()
        self._show_hud()

    def set_interval(self, d):
        i = INTERVALS.index(self.show_interval) if self.show_interval in INTERVALS else 1
        self.show_interval = INTERVALS[max(0, min(len(INTERVALS) - 1, i + d))]
        self._show_restart_timer()
        self._show_hud()

    def toggle_pause(self):
        self.show_paused = not self.show_paused
        self._show_restart_timer()
        self._show_hud()

    def tick(self, now_ms):
        if not self.show:
            return False
        changed = False
        if not self.show_paused and time.ticks_diff(now_ms, self._show_next) >= 0:
            self._show_next = time.ticks_add(now_ms, self.show_interval * 1000)
            self.step(1)
            changed = True
        if self._hud_until and time.ticks_diff(now_ms, self._hud_until) >= 0:
            self._hud_until = 0
            changed = True
        return changed

    def _show_image(self, w, h):
        """The current picture scaled to fit w x h (cached)."""
        if not self.img:
            return None
        key = (self.path, self.rot, w, h)
        if key != self._show_key or self._show_surf is None:
            base = self._get_rotated_base()
            bw, bh = base.get_size()
            z = min(w / max(1, bw), h / max(1, bh))
            size = (max(1, int(bw * z)), max(1, int(bh * z)))
            self._show_surf = base if size == (bw, bh) else pygame.transform.scale(base, size)
            self._show_key = key
        return self._show_surf

    def _event_show(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_ESCAPE, pygame.K_F5):
                self.stop_slideshow()
            elif k in (pygame.K_SPACE, pygame.K_p):
                self.toggle_pause()
            elif k in (pygame.K_RIGHT, pygame.K_PAGEDOWN, pygame.K_RETURN):
                self._show_step(1)
            elif k in (pygame.K_LEFT, pygame.K_PAGEUP, pygame.K_BACKSPACE):
                self._show_step(-1)
            elif k == pygame.K_UP:
                self.set_interval(1)
            elif k == pygame.K_DOWN:
                self.set_interval(-1)
            elif k == pygame.K_DELETE:
                self.show_paused = True
                self.ask_delete()
            else:
                return False
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1:
                self._show_step(1)
            elif ev.button == 3:
                self._show_step(-1)
            elif ev.button in (4, 5):
                self._show_step(-1 if ev.button == 4 else 1)
            return True
        if ev.type == pygame.MOUSEMOTION:
            was = self._hud_until
            self._show_hud()
            return not was
        return ev.type == pygame.MOUSEBUTTONUP

    def _draw_show(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill((0, 0, 0))
        img = self._show_image(w, h)
        if img is not None:
            iw, ih = img.get_size()
            surf.blit(img, ((w - iw) // 2, (h - ih) // 2))
        else:
            f = ui.font(14, bold=True)
            ui.text(surf, self.msg or "Sin imagen", w // 2, h // 2 - 10, (220, 224, 232), f, w - 40, center=True)
        if not (self._hud_until or self.show_paused):
            return
        name = _split_path(self.path or "")[1]
        pos = ""
        if self._file_index >= 0 and self._folder_files:
            pos = "%d/%d  •  " % (self._file_index + 1, len(self._folder_files))
        info = "%s%s  •  %d s (Arriba/Abajo)  •  Espacio: %s  •  Esc: salir" % (
            pos, name, self.show_interval, "seguir" if self.show_paused else "pausa")
        if self.show_paused:
            info = "En pausa  •  " + info
        f = ui.font(12)
        pw = min(max(120, w - 24), max(160, ((ui.width(info, f) + 28 + 23) // 24) * 24))
        px, py = (w - pw) // 2, h - PILL_H - 16
        surf.blit(glass.panel(pw, PILL_H, radius=14, alpha=200, tint=(18, 20, 28, 210), border=True), (px, py))
        ui.text(surf, info, px + pw // 2, py + (PILL_H - f.get_height()) // 2, (236, 238, 246), f, pw - 22,
                center=True)

    # ---- trash & wallpaper ----

    def ask_delete(self):
        if not self.path or self._file_index < 0:
            return
        name = _split_path(self.path)[1]
        path = self.path

        def answer(ok):
            if ok and self.path == path:
                self.delete_current()
        ui.confirm("Mover a la papelera", 'Mover "%s" a la papelera?' % name, answer)

    def delete_current(self):
        from desktop import places
        folder, name = _split_path(self.path)
        idx = self._file_index
        try:
            places.to_trash(self.path)
        except OSError as e:
            _sfx("error")
            ui.toast("No se pudo borrar: %s" % e)
            return
        _sfx("trash")
        ui.toast('"%s" en la papelera' % name)
        files = self._scan_folder(folder)
        if files:
            self.open(("" if folder == "/" else folder) + "/" + files[min(max(0, idx), len(files) - 1)])
            if self.show:
                self._show_restart_timer()
        else:
            self.stop_slideshow()
            self.open(folder)

    def set_wallpaper(self):
        """Make the picture the desktop background (Settings > Personalizacion
        lists the pictures of Imagenes as wallpapers: it goes there if needed)."""
        if not self.img or not self.path:
            return
        from desktop import wm, places
        from pyos import settings
        path = self.path
        try:
            pics = wm._wallpaper_pictures()
            if path not in pics:
                folder = places.path("Imagenes")
                try:
                    os.mkdir(folder)
                except OSError:
                    pass
                if path.lower().endswith(WALL_EXT):
                    name = places.copy(path, folder)
                else:                                     # e.g. WebP: keep a PNG copy
                    from desktop.apps.paint import write_image
                    stem = _split_path(path)[1].rsplit(".", 1)[0]
                    name = places.unique(folder, stem + ".png")
                    write_image(self.img, folder + "/" + name)
                path = folder + "/" + name
                pics = wm._wallpaper_pictures()
            index = len(wm.WALLPAPERS) + pics.index(path)
        except (OSError, ValueError) as e:
            _sfx("error")
            ui.toast("No se pudo poner de fondo: %s" % e)
            return
        settings.set("wallpaper", index)
        w = wm.wm
        if w is not None:
            w.wall_index = index
            w.wallpaper = wm.wallpaper(index)
            glass.clear_cache()
            w.dirty = True
        _sfx("click")
        ui.toast("Fondo de escritorio cambiado")

    def ask_open(self):
        try:
            default = self.path or "/share/images"
            ui.ask("Abrir imagen", "Ruta de la imagen o carpeta:", default, self.open)
        except Exception:
            pass

    # ---- zoom, rotate & surface cache ----

    def _fit_bounds(self):
        return max(40, self.win.w - 32), max(40, self.win.h - TOOLBAR_H - 60)

    def _rotated_size(self):
        if not self.img:
            return 1, 1
        w, h = self.img.get_size()
        return (h, w) if self.rot in (90, 270) else (w, h)

    def _fit_zoom_value(self):
        cw, ch = self._fit_bounds()
        rw, rh = self._rotated_size()
        return max(0.1, min(8.0, min(cw / max(1, rw), ch / max(1, rh))))

    def _get_rotated_base(self):
        if not self.img:
            return None
        key = (self.path, self.rot)
        if self._rot_key == key and self._rot_surf is not None:
            return self._rot_surf
        if self.rot == 0:
            base = self.img
        else:
            base = pygame.transform.rotate(self.img, -self.rot)
        self._rot_key = key
        self._rot_surf = base
        return base

    def _update_scaled(self):
        if not self.img:
            self.scaled = None
            return
        rw, rh = self._rotated_size()
        tw = max(1, int(round(rw * self.zoom)))
        th = max(1, int(round(rh * self.zoom)))
        key = (self.path, self.rot, tw, th)
        cached = self._surf_cache.get(key)
        if cached is not None:
            self.scaled = cached
            return
        base = self._get_rotated_base()
        if (tw, th) == base.get_size():
            scaled = base
        else:
            scaled = pygame.transform.scale(base, (tw, th))
        if len(self._surf_cache) >= 8:
            self._surf_cache.clear()
        self._surf_cache[key] = scaled
        self.scaled = scaled

    def _clamp_pan(self):
        if not self.scaled:
            self.pan_x = 0
            self.pan_y = 0
            return
        iw, ih = self.scaled.get_size()
        cw = self.win.w
        ch = max(1, self.win.h - TOOLBAR_H)
        max_x = max(0, (iw - cw) // 2 + 24) if iw > cw else 0
        max_y = max(0, (ih - ch) // 2 + 32) if ih > ch else 0
        self.pan_x = max(-max_x, min(max_x, self.pan_x))
        self.pan_y = max(-max_y, min(max_y, self.pan_y))

    def set_zoom(self, z):
        if not self.img:
            return
        self._fit_mode = False
        self.zoom = max(0.1, min(8.0, float(z)))
        self._update_scaled()
        self._clamp_pan()
        self.redraw()

    def fit(self):
        if not self.img:
            return
        self._fit_mode = True
        self.pan_x = 0
        self.pan_y = 0
        self.zoom = self._fit_zoom_value()
        self._update_scaled()
        self.redraw()

    def rotate_90(self):
        if not self.img:
            return
        self.rot = (self.rot + 90) % 360
        self.pan_x = 0
        self.pan_y = 0
        if self._fit_mode:
            self.zoom = self._fit_zoom_value()
        self._update_scaled()
        self._clamp_pan()
        self.redraw()

    def resized(self, w, h):
        self._layout()
        if self.img and self._fit_mode:
            z = self._fit_zoom_value()
            if abs(z - self.zoom) > 1e-4:
                self.zoom = z
                self._update_scaled()
        self._clamp_pan()

    # ---- toolbar layout ----

    def _layout(self):
        w = max(200, self.win.w)
        bh = 28
        by = (TOOLBAR_H - bh) // 2
        compact = w < 380
        tiny = w < 290

        gap = 3 if tiny else 6
        x = 8 if tiny else 10
        btns = []

        bw_sq = 26 if tiny else 30
        btns.append(("prev", pygame.Rect(x, by, bw_sq, bh), ""))
        x += bw_sq + 2
        btns.append(("next", pygame.Rect(x, by, bw_sq, bh), ""))
        x += bw_sq + (6 if tiny else 12)

        btns.append(("zoom_out", pygame.Rect(x, by, bw_sq, bh), ""))
        x += bw_sq + 2
        btns.append(("zoom_in", pygame.Rect(x, by, bw_sq, bh), ""))
        x += bw_sq + gap

        fit_lbl = "" if tiny else ("Fit" if compact else "Ajustar")
        fit_w = 28 if tiny else (38 if compact else 66)
        btns.append(("fit", pygame.Rect(x, by, fit_w, bh), fit_lbl))
        x += fit_w + gap

        rot_lbl = "" if tiny else ("90°" if compact else "Rotar")
        rot_w = 28 if tiny else (42 if compact else 64)
        btns.append(("rotate", pygame.Rect(x, by, rot_w, bh), rot_lbl))
        left_end = x + rot_w + gap

        open_lbl = "..." if tiny else "Abrir"
        open_w = 34 if tiny else (54 if compact else 62)
        ox = max(x + rot_w + 4, w - open_w - (8 if tiny else 10))
        if ox + open_w <= w - 4:
            btns.append(("open", pygame.Rect(ox, by, open_w, bh), open_lbl))
        else:
            ox = w - open_w - 4
            btns.append(("open", pygame.Rect(ox, by, open_w, bh), open_lbl))

        # slideshow, wallpaper and trash, right to left before Abrir, while they fit
        wide = w >= 600
        rx = ox - gap
        for bid, label, bw in (("delete", "", bw_sq), ("wallpaper", "Fondo" if wide else "", 58 if wide else bw_sq),
                               ("slideshow", "Pase" if wide else "", 56 if wide else bw_sq)):
            if rx - bw < left_end:
                break
            rx -= bw
            btns.append((bid, pygame.Rect(rx, by, bw, bh), label))
            rx -= 2

        self._buttons = btns

    # ---- checkerboard cache ----

    def _get_checkerboard(self, vw, vh, mode):
        key = (vw, vh, mode)
        if self._cb_key == key and self._cb_surf is not None:
            return self._cb_surf
        tile_sz = 16
        if self._cb_tile_key != mode or self._cb_tile is None:
            if mode == "contraste":
                c1, c2 = (28, 28, 28), (64, 64, 64)
            elif mode == "oscuro":
                c1, c2 = (44, 48, 58), (58, 63, 75)
            else:
                c1, c2 = (224, 228, 236), (246, 248, 252)
            tile = pygame.Surface((tile_sz * 4, tile_sz * 4))
            tile.fill(c1)
            sq = tile_sz // 2
            for ty in range(0, tile_sz * 4, sq):
                off = sq if ((ty // sq) % 2) else 0
                for tx in range(off, tile_sz * 4, sq * 2):
                    tile.fill(c2, (tx, ty, sq, sq))
            self._cb_tile = tile
            self._cb_tile_key = mode

        surf = pygame.Surface((vw, vh))
        tw, th = self._cb_tile.get_size()
        for y in range(0, vh, th):
            for x in range(0, vw, tw):
                surf.blit(self._cb_tile, (x, y))
        self._cb_key = key
        self._cb_surf = surf
        return surf

    # ---- drawing ----

    def _draw_btn_icon(self, surf, bid, rect, label, fg):
        cx, cy = rect.centerx, rect.centery
        if bid == "prev":
            pygame.draw.line(surf, fg, (cx + 2, cy - 5), (cx - 3, cy), 2)
            pygame.draw.line(surf, fg, (cx - 3, cy), (cx + 2, cy + 5), 2)
        elif bid == "next":
            pygame.draw.line(surf, fg, (cx - 2, cy - 5), (cx + 3, cy), 2)
            pygame.draw.line(surf, fg, (cx + 3, cy), (cx - 2, cy + 5), 2)
        elif bid == "zoom_out":
            pygame.draw.line(surf, fg, (cx - 5, cy), (cx + 5, cy), 2)
        elif bid == "zoom_in":
            pygame.draw.line(surf, fg, (cx - 5, cy), (cx + 5, cy), 2)
            pygame.draw.line(surf, fg, (cx, cy - 5), (cx, cy + 5), 2)
        elif bid == "fit":
            if label:
                f = ui.font(12)
                ui.text(surf, label, cx, rect.y + (rect.h - f.get_height()) // 2, fg, f, rect.w - 8, center=True)
            else:
                for dx, dy in ((-5, -4), (5, -4), (-5, 4), (5, 4)):
                    sx = 3 if dx < 0 else -3
                    sy = 3 if dy < 0 else -3
                    pygame.draw.line(surf, fg, (cx + dx, cy + dy), (cx + dx + sx, cy + dy), 2)
                    pygame.draw.line(surf, fg, (cx + dx, cy + dy), (cx + dx, cy + dy + sy), 2)
        elif bid == "rotate":
            ix = rect.x + 12 if label else cx
            pygame.draw.circle(surf, fg, (ix, cy), 5, 1)
            pygame.draw.line(surf, fg, (ix + 3, cy - 5), (ix + 6, cy - 2), 2)
            pygame.draw.line(surf, fg, (ix + 6, cy - 2), (ix + 2, cy - 1), 2)
            if label:
                f = ui.font(12)
                ui.text(surf, label, ix + 9, rect.y + (rect.h - f.get_height()) // 2, fg, f, rect.right - ix - 12)
        elif bid in ("slideshow", "wallpaper"):
            ix = rect.x + 12 if label else cx
            if bid == "slideshow":
                pygame.draw.polygon(surf, fg, ((ix - 3, cy - 5), (ix - 3, cy + 5), (ix + 5, cy)))
            else:
                pygame.draw.rect(surf, fg, (ix - 6, cy - 5, 12, 10), 1)
                pygame.draw.polygon(surf, fg, ((ix - 5, cy + 4), (ix - 1, cy - 1), (ix + 2, cy + 2), (ix + 5, cy + 4)))
            if label:
                f = ui.font(12)
                ui.text(surf, label, ix + 9, rect.y + (rect.h - f.get_height()) // 2, fg, f, rect.right - ix - 12)
        elif bid == "delete":
            pygame.draw.line(surf, fg, (cx - 6, cy - 4), (cx + 6, cy - 4), 2)
            pygame.draw.line(surf, fg, (cx - 2, cy - 6), (cx + 2, cy - 6), 2)
            pygame.draw.rect(surf, fg, (cx - 4, cy - 3, 9, 10), 1)
            pygame.draw.line(surf, fg, (cx, cy - 1), (cx, cy + 4))
        elif bid == "open":
            f = ui.font(12, bold=True)
            ui.text(surf, label, cx, rect.y + (rect.h - f.get_height()) // 2, fg, f, rect.w - 8, center=True)

    def _draw_toolbar(self, surf, mode):
        w = self.win.w
        if mode == "contraste":
            pygame.draw.rect(surf, T.TITLE_BG, (0, 0, w, TOOLBAR_H))
        else:
            pygame.draw.rect(surf, T.TITLE_BG, (0, 0, w, TOOLBAR_H))
            surf.blit(glass.panel(w, TOOLBAR_H, radius=0, alpha=165, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, TOOLBAR_H - 1), (w, TOOLBAR_H - 1))

        has_img = self.img is not None
        can_step = len(self._folder_files) > 1
        for bid, rect, label in self._buttons:
            enabled = True
            if bid in ("prev", "next"):
                enabled = can_step
            elif bid in ("zoom_out", "zoom_in", "fit", "rotate", "wallpaper"):
                enabled = has_img
            elif bid == "slideshow":
                enabled = has_img or bool(self._folder_files)
            elif bid == "delete":
                enabled = bool(self.path) and self._file_index >= 0

            is_open = bid == "open"
            is_active = (bid == "fit" and self._fit_mode and has_img)
            hover = (self._hover_btn == bid) and enabled
            down = (self._down_btn == bid) and enabled

            if is_open:
                if down:
                    fill = tuple(max(0, c - 24) for c in T.ACCENT)
                elif hover:
                    fill = tuple(min(255, c + 16) for c in T.ACCENT)
                else:
                    fill = T.ACCENT
                border = None
                fg = T.ACCENT_TEXT
            else:
                if down or is_active:
                    fill = T.SELECT
                elif hover:
                    fill = T.BUTTON_HI
                else:
                    fill = T.BUTTON
                border = T.ACCENT if is_active else T.FIELD_BORDER
                fg = T.TEXT if enabled else T.MUTED

            ui.box(surf, rect, fill, border, 8)
            if is_open and rect.w > 8:
                hi = tuple(min(255, c + 38) for c in fill[:3])
                pygame.draw.line(surf, hi, (rect.x + 6, rect.y + 1), (rect.right - 7, rect.y + 1))
            self._draw_btn_icon(surf, bid, rect, label, fg)

    def _draw_info_pill(self, surf, mode):
        if self.win.h < 130:
            return
        if self.img:
            name = _split_path(self.path or "")[1] or "Imagen"
            ow, oh = self.img.get_size()
            pct = int(round(self.zoom * 100))
            parts = [name, "%dx%d" % (ow, oh), "%d%%" % pct]
            if self.rot:
                parts.append("%d°" % self.rot)
            if self._file_index >= 0 and self._folder_files:
                parts.append("%d/%d" % (self._file_index + 1, len(self._folder_files)))
            info = "  •  ".join(parts)
        else:
            info = self.msg or "Sin imagen"

        f = ui.font(12)
        max_pw = max(120, self.win.w - 24)
        tw = ui.width(info, f)
        # Bucket pill width in 24px steps so glass.panel cache never churns
        pw = min(max_pw, max(120, ((tw + 28 + 23) // 24) * 24))
        ph = PILL_H
        px = (self.win.w - pw) // 2
        py = self.win.h - ph - 12

        if mode == "contraste":
            ui.box(surf, (px, py, pw, ph), (0, 0, 0), (255, 255, 255), 14)
            fg = (255, 255, 255)
        else:
            dark = mode == "oscuro"
            tint = (24, 28, 40, 215) if dark else (246, 250, 255, 220)
            surf.blit(glass.panel(pw, ph, radius=14, alpha=215, tint=tint, border=True), (px, py))
            fg = (232, 236, 246) if dark else (28, 34, 48)
        ui.text(surf, info, px + pw // 2, py + (ph - f.get_height()) // 2, fg, f, pw - 22, center=True)

    def _draw_empty(self, surf, mode):
        cw = min(360, max(180, self.win.w - 40))
        ch = 110
        cx = (self.win.w - cw) // 2
        cy = TOOLBAR_H + max(16, (self.win.h - TOOLBAR_H - ch - 36) // 2)
        if mode == "contraste":
            ui.box(surf, (cx, cy, cw, ch), (0, 0, 0), (255, 255, 255), 14)
        else:
            surf.blit(glass.panel(cw, ch, radius=14, alpha=185, border=True), (cx, cy))
        f_title = ui.font(14, bold=True)
        f_sub = ui.font(12)
        msg = self.msg or "Ninguna imagen abierta"
        ui.text(surf, msg, cx + cw // 2, cy + 28, T.TEXT, f_title, cw - 28, center=True)
        ui.text(surf, "Pulsa Abrir (Ctrl+O) para elegir una imagen", cx + cw // 2, cy + 58, T.MUTED, f_sub, cw - 28,
                center=True)

    def draw(self, surf):
        if self.show:
            self._draw_show(surf)
            return
        mode = getattr(T, "mode", "claro")
        if mode == "contraste":
            canvas_bg = (0, 0, 0)
        elif mode == "oscuro":
            canvas_bg = (26, 28, 36)
        else:
            canvas_bg = (232, 236, 243)
        surf.fill(canvas_bg)

        if self.scaled is not None:
            iw, ih = self.scaled.get_size()
            ix = (self.win.w - iw) // 2 + self.pan_x
            iy = TOOLBAR_H + (self.win.h - TOOLBAR_H - ih) // 2 + self.pan_y

            vx = max(0, ix)
            vy = max(TOOLBAR_H, iy)
            vr = min(self.win.w, ix + iw)
            vb = min(self.win.h, iy + ih)
            vw = vr - vx
            vh = vb - vy

            if vw > 0 and vh > 0:
                show_cb = self._has_alpha if self._checker is None else self._checker
                if show_cb:
                    surf.blit(self._get_checkerboard(vw, vh, mode), (vx, vy))
                surf.blit(self.scaled, (vx, vy), (vx - ix, vy - iy, vw, vh))

                # Crisp 1px outer hairline around visible edges of the image
                rim = (255, 255, 255) if mode == "contraste" else ((68, 74, 90) if mode == "oscuro" else (188, 196, 210))
                bx0 = max(0, ix - 1)
                bx1 = min(self.win.w - 1, ix + iw)
                by0 = max(TOOLBAR_H, iy - 1)
                by1 = min(self.win.h - 1, iy + ih)
                if iy - 1 >= TOOLBAR_H:
                    pygame.draw.line(surf, rim, (bx0, iy - 1), (bx1, iy - 1))
                if iy + ih < self.win.h:
                    pygame.draw.line(surf, rim, (bx0, iy + ih), (bx1, iy + ih))
                if ix - 1 >= 0:
                    pygame.draw.line(surf, rim, (ix - 1, by0), (ix - 1, by1))
                if ix + iw < self.win.w:
                    pygame.draw.line(surf, rim, (ix + iw, by0), (ix + iw, by1))
        else:
            self._draw_empty(surf, mode)

        self._draw_toolbar(surf, mode)
        self._draw_info_pill(surf, mode)

    # ---- events ----

    def _hit_btn(self, pos):
        if pos is None or pos[1] >= TOOLBAR_H:
            return None
        for bid, rect, _ in self._buttons:
            if rect.collidepoint(pos):
                return bid
        return None

    def _run_btn(self, bid):
        _sfx("click")
        if bid == "prev":
            self.step(-1)
        elif bid == "next":
            self.step(1)
        elif bid == "zoom_out":
            self.set_zoom(self.zoom / 1.25)
        elif bid == "zoom_in":
            self.set_zoom(self.zoom * 1.25)
        elif bid == "fit":
            self.fit()
        elif bid == "rotate":
            self.rotate_90()
        elif bid == "open":
            self.ask_open()
        elif bid == "slideshow":
            self.start_slideshow()
        elif bid == "wallpaper":
            self.set_wallpaper()
        elif bid == "delete":
            self.ask_delete()

    def event(self, ev, pos):
        if self.show:
            return self._event_show(ev, pos)
        if ev.type == pygame.MOUSEMOTION:
            if self._dragging and pos is not None:
                dx = pos[0] - self._drag_last[0]
                dy = pos[1] - self._drag_last[1]
                self._drag_last = pos
                if dx or dy:
                    self.pan_x += dx
                    self.pan_y += dy
                    self._clamp_pan()
                    return True
            nh = self._hit_btn(pos)
            if nh != self._hover_btn:
                self._hover_btn = nh
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            bid = self._hit_btn(pos)
            if bid is not None:
                self._down_btn = bid
                return True
            if self.scaled is not None and pos[1] >= TOOLBAR_H:
                self._dragging = True
                self._drag_last = pos
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            changed = False
            if self._dragging:
                self._dragging = False
                changed = True
            if self._down_btn is not None:
                bid = self._down_btn
                self._down_btn = None
                if pos is not None and self._hit_btn(pos) == bid:
                    self._run_btn(bid)
                return True
            return changed

        if hasattr(pygame, "MOUSEWHEEL") and ev.type == pygame.MOUSEWHEEL:
            if ev.y > 0:
                self.set_zoom(self.zoom * 1.15)
            elif ev.y < 0:
                self.set_zoom(self.zoom / 1.15)
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            self.set_zoom(self.zoom * 1.15 if ev.button == 4 else self.zoom / 1.15)
            return True

        if ev.type == pygame.KEYDOWN:
            u = getattr(ev, "unicode", "") or ""
            k = ev.key
            ctrl = bool(getattr(ev, "mod", 0) & pygame.KMOD_CTRL)
            if ctrl and k == pygame.K_o:
                self.ask_open()
            elif u in ("+", "=") or k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                self.set_zoom(self.zoom * 1.25)
            elif u == "-" or k in (pygame.K_MINUS, pygame.K_KP_MINUS):
                self.set_zoom(self.zoom / 1.25)
            elif u == "0" or k in (pygame.K_0, pygame.K_KP0):
                self.fit()
            elif u == "1" or k in (pygame.K_1, pygame.K_KP1):
                self.set_zoom(1.0)
            elif k == pygame.K_r or u in ("r", "R"):
                self.rotate_90()
            elif k == pygame.K_c or u in ("c", "C"):
                cur = self._has_alpha if self._checker is None else self._checker
                self._checker = not cur
            elif k == pygame.K_RIGHT:
                self.step(1)
            elif k == pygame.K_LEFT:
                self.step(-1)
            elif k == pygame.K_F5:
                self.start_slideshow()
            elif k == pygame.K_DELETE:
                self.ask_delete()
            elif (k == pygame.K_f or u in ("f", "F")) and not ctrl:
                self.set_wallpaper()
            else:
                return False
            return True

        return False


def load_any(path):
    """Decode with imaging (PNG in viper, JPEG, GIF, WebP, SVG), which is much
    faster than PyKernel's pygame.image.load for PNG; pygame is the fallback."""
    try:
        import imaging
        return imaging.load(path)
    except Exception:
        return pygame.image.load(path)
