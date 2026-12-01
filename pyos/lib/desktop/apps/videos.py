# Videos: QuickTime-style video & media player for SnakeyOS.
# Plays MP4/M4V/MOV (H.264 video + AAC audio), M4A, MP3 and WAV files from
# /disk/Videos, /disk/Descargas, /disk, /usb, /share/videos, or streams/URLs.
#
# Shortcuts: Space (play/pause), Left/Right (seek -/+5s, Shift -/+15s),
#            M (mute), O (open file/URL), F (toggle cinema/sidebar), Up/Down (+/- volume).
import math
import os
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App

FOLDERS = ("/disk/Videos", "/disk/Descargas", "/disk", "/usb", "/share/videos")
KINDS = (".mp4", ".m4v", ".mov", ".m4a", ".mp3", ".wav")
BAR_H = 64
LIST_W = 228


def _clock(t):
    t = int(max(0, t))
    return "%d:%02d:%02d" % (t // 3600, t // 60 % 60, t % 60) if t >= 3600 else "%d:%02d" % (t // 60, t % 60)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _get_sound():
    try:
        from kernel import sound
        if sound.card is None:
            sound.init()
        return sound
    except Exception:
        return None


def _read_volume():
    try:
        from pyos import settings
        v = settings.get("volumen")
        return max(0, min(100, int(v if v is not None else 80)))
    except Exception:
        return 80


class _WavPlayer:
    """Lightweight WAV player matching media.player.Player's interface."""

    def __init__(self, path):
        sound = _get_sound()
        if sound is None or sound.card is None:
            raise RuntimeError("No hay tarjeta de sonido")
        self.sound = sound
        self.path = path
        self.pcm, self.rate, self.channels, self.bits = sound.read_wav(path)
        self.frame = max(1, self.channels * (self.bits // 8))
        denom = float(self.frame * max(1, self.rate))
        self.duration = len(self.pcm) / denom if denom > 0 else 0.0
        self.base = 0.0
        self.started = 0
        self.playing = False
        self.ended = False
        self.error = None
        self.vdec = None
        self.audio = True
        self.mp3 = None
        self.width = 0
        self.height = 0
        self.title = path.rsplit("/", 1)[-1] or path

    def clock(self):
        if not self.playing:
            return self.base
        return self.base + time.ticks_diff(time.ticks_ms(), self.started) / 1000.0

    def play(self):
        if self.ended:
            self.base = 0.0
            self.ended = False
        start = int(self.base * self.rate) * self.frame
        if start >= len(self.pcm):
            start = 0
            self.base = 0.0
        self.sound.play(self.pcm[start:], self.rate, self.channels, self.bits)
        self.started = time.ticks_ms()
        self.playing = True

    def pause(self):
        if self.playing:
            self.base = self.clock()
            self.playing = False
            self.sound.stop()

    def toggle(self):
        self.pause() if self.playing else self.play()

    def seek(self, t):
        was = self.playing
        self.sound.stop()
        self.base = max(0.0, min(t, self.duration))
        self.ended = False
        self.playing = False
        if was:
            self.play()

    def update(self):
        if self.playing and self.clock() >= self.duration:
            self.playing = False
            self.ended = True
            self.base = self.duration
        return False

    def draw(self, surface, rect):
        return False

    def close(self):
        if self.playing:
            self.sound.stop()
        self.playing = False


class Videos(App):
    title = "Videos"
    size = (900, 560)
    resizable = True

    def __init__(self, win, path=None):
        App.__init__(self, win)
        _get_sound()
        self.player = None
        self.message = ""
        self.big = False
        self.loading = False
        self._closed = False
        self._load_id = 0
        self._last_clock_ms = time.ticks_ms()
        self._lkey = None
        self._lcache = None
        self._dragging_seek = False
        self._dragging_vol = False
        self._hover_btn = None
        self._hover_seek = None
        self._empty_open_rect = None

        self.volume = _read_volume()
        self.muted = self.volume == 0
        self._pre_mute_vol = self.volume if self.volume > 0 else 80

        self.files = self.find_files()
        self.form = ui.Form()
        self.open_btn = self.form.add(ui.Button((0, 0, 56, 26), "Abrir", self.open_dialog))
        self.list = self.form.add(ui.ListBox(
            (10, 46, LIST_W - 20, 100),
            self._list_items(),
            None,
            lambda item: self._open_selected(),
            row_h=28,
        ))
        self.layout()
        if path:
            self.open(path)
        elif not self.files:
            self.message = "No hay videos en /disk/Videos. Pulsa O para abrir un .mp4, .mov, .mp3 o URL."

    def _list_items(self):
        items = []
        for f in self.files:
            name = f.rsplit("/", 1)[-1]
            dot = name.rfind(".")
            if dot > 0:
                items.append((name[:dot], f, name[dot + 1:].upper()))
            else:
                items.append((name, f, ""))
        return items

    def _refresh_list(self, select_path=None):
        self.list.set_items(self._list_items())
        if select_path and select_path in self.files:
            self.list.selected = self.files.index(select_path)

    def find_files(self):
        out = []
        seen = set()
        for d in FOLDERS:
            try:
                for n in sorted(os.listdir(d)):
                    if n.lower().endswith(KINDS):
                        p = d.rstrip("/") + "/" + n
                        if p not in seen:
                            seen.add(p)
                            out.append(p)
            except OSError:
                pass
        return out

    def _sidebar_w(self):
        if self.big or self.win.w < 360:
            return 0
        return min(LIST_W, max(144, self.win.w // 3))

    def _layout_rects(self):
        w, h = max(1, self.win.w), max(1, self.win.h)
        key = (w, h, bool(self.big))
        if self._lkey == key and self._lcache is not None:
            return self._lcache

        sx = self._sidebar_w()
        sw = max(1, w - sx)
        hdr_h = 34 if h >= 210 else 0

        pad_x = 14 if sw >= 340 else 6
        pad_b = 12 if h >= 220 else 6
        ch = BAR_H if h >= 220 else max(46, min(BAR_H, h // 3))
        cw = max(120, min(sw - 2 * pad_x, 680))
        cx = sx + (sw - cw) // 2
        cy = max(hdr_h + 4, h - ch - pad_b)
        capsule = pygame.Rect(cx, cy, cw, ch)

        vx_pad = 10 if sw >= 300 else 4
        vy_top = hdr_h + 4
        vy_bot = max(vy_top + 1, cy - 8)
        screen = pygame.Rect(sx + vx_pad, vy_top, max(1, sw - 2 * vx_pad), max(1, vy_bot - vy_top))
        stage = pygame.Rect(sx, 0, sw, h)

        time_w = 50 if cw >= 320 else 38
        bx = cx + 14 + time_w + 8
        bw = max(32, cw - 28 - 2 * (time_w + 8))
        seek_bar = pygame.Rect(bx, cy + 14, bw, 6)

        row_y = cy + ch - 36
        play_r = pygame.Rect(cx + cw // 2 - 16, row_y - 2, 32, 32)
        back_r = pygame.Rect(play_r.x - 36, row_y, 28, 28) if cw >= 280 else None
        fwd_r = pygame.Rect(play_r.right + 8, row_y, 28, 28) if cw >= 280 else None

        list_r = pygame.Rect(cx + 12, row_y, 28, 28) if cw >= 210 else None
        open_r = pygame.Rect(cx + 44, row_y, 28, 28) if cw >= 280 else None

        if cw >= 380:
            vol_w = 64
            vol_r = pygame.Rect(cx + cw - 14 - vol_w, row_y + 11, vol_w, 6)
            vol_hit = pygame.Rect(vol_r.x - 4, row_y, vol_w + 8, 28)
            mute_r = pygame.Rect(vol_r.x - 34, row_y, 28, 28)
        else:
            vol_r = None
            vol_hit = None
            mute_r = pygame.Rect(cx + cw - 40, row_y, 28, 28) if cw >= 210 else None

        res = {
            "sx": sx,
            "sw": sw,
            "hdr_h": hdr_h,
            "stage": stage,
            "screen": screen,
            "capsule": capsule,
            "seek": seek_bar,
            "time_w": time_w,
            "play": play_r,
            "back": back_r,
            "fwd": fwd_r,
            "list": list_r,
            "open": open_r,
            "mute": mute_r,
            "vol": vol_r,
            "vol_hit": vol_hit,
        }
        self._lkey = key
        self._lcache = res
        return res

    def layout(self):
        self._lkey = None
        sw = self._sidebar_w()
        self.list.visible = sw > 0
        self.open_btn.visible = sw > 0
        if sw > 0:
            self.open_btn.rect = pygame.Rect(max(10, sw - 66), 10, 56, 26)
            self.list.rect = pygame.Rect(10, 44, max(40, sw - 20), max(20, self.win.h - 54))

    def resized(self, w, h):
        self.layout()
        self.redraw()

    def screen_rect(self):
        return self._layout_rects()["screen"]

    def bar(self):
        return self._layout_rects()["seek"]

    # ---- volume / mute ----
    def _apply_volume(self, vol, persist=True):
        vol = max(0, min(100, int(vol)))
        self.volume = vol
        self.muted = vol == 0
        if vol > 0:
            self._pre_mute_vol = vol
        s = _get_sound()
        if s is not None:
            try:
                s.volume(vol)
            except Exception:
                pass
        if persist:
            try:
                from pyos import settings
                settings.set("volumen", vol)
            except Exception:
                pass

    def toggle_mute(self):
        if self.muted or self.volume == 0:
            target = self._pre_mute_vol if self._pre_mute_vol > 0 else 80
            self._apply_volume(target, persist=False)
        else:
            self._pre_mute_vol = self.volume
            self._apply_volume(0, persist=False)
        self.redraw()

    # ---- playing ----
    def _open_selected(self):
        if 0 <= self.list.selected < len(self.files):
            self.open(self.files[self.list.selected])

    def open_dialog(self):
        default = "/disk/Videos/"
        if 0 <= self.list.selected < len(self.files):
            default = self.files[self.list.selected]
        try:
            ui.ask("Abrir video o audio", "Ruta del archivo (.mp4, .mov, .mp3, .wav) o URL:", default, self._on_open_input)
        except Exception:
            pass

    def _on_open_input(self, val):
        path = (val or "").strip()
        if not path:
            return
        if not path.startswith(("http://", "https://", "youtube:")):
            try:
                if os.stat(path)[0] & 0x4000:
                    found = []
                    for n in sorted(os.listdir(path)):
                        if n.lower().endswith(KINDS):
                            found.append(path.rstrip("/") + "/" + n)
                    if not found:
                        self.message = "No hay archivos multimedia en " + path
                        self.redraw()
                        return
                    for p in found:
                        if p not in self.files:
                            self.files.append(p)
                    self._refresh_list(found[0])
                    self.open(found[0])
                    return
            except OSError:
                pass
            if path not in self.files:
                self.files.insert(0, path)
            self._refresh_list(path)
        self.open(path)

    def open(self, path):
        """A file, a web address (http...), or "youtube:VIDEO_ID"."""
        if not path:
            return
        self._load_id += 1
        load_id = self._load_id
        if self.player:
            self.player.close()
            self.player = None
        self.loading = False

        if path.startswith(("http://", "https://", "youtube:")):
            self.loading = True
            self.message = "Cargando..."             # the network can take a while: not in the desktop's loop
            import _thread
            _thread.start_new_thread(self._open_remote, (path, load_id))
            self.redraw()
            return

        try:
            if os.stat(path)[0] & 0x4000:
                self._on_open_input(path)
                return
        except OSError:
            pass

        if path not in self.files:
            self.files.insert(0, path)
            self._refresh_list(path)
        elif self.files:
            self.list.selected = self.files.index(path)

        self._start(path, load_id)

    def _open_remote(self, path, load_id=None):
        from desktop import wm
        try:
            title = None
            if path.startswith("youtube:"):
                from media import youtube
                path, title = youtube.stream(path[8:])
            from media import player
            p = player.Player(path)
            if title:
                p.title = title
            wm.wm.later(lambda: self._started(p, load_id))
        except Exception as e:
            msg = "No se puede reproducir: %s" % e
            wm.wm.later(lambda: self._failed(msg, load_id))

    def _started(self, p, load_id=None):
        if self._closed or (load_id is not None and load_id != self._load_id):
            try:
                p.close()
            except Exception:
                pass
            return
        self.loading = False
        self.player = p
        p.play()
        self.message = p.error or ""
        self._last_clock_ms = time.ticks_ms()
        if hasattr(self.win, "set_title"):
            self.win.set_title("Videos - " + p.title)
        self.redraw()

    def _failed(self, msg, load_id=None):
        if self._closed or (load_id is not None and load_id != self._load_id):
            return
        self.loading = False
        self.message = msg
        if not (self.player and self.player.playing):
            _sfx("error")
        self.redraw()

    def _start(self, path, load_id=None):
        try:
            if path.lower().split("?")[0].endswith(".wav"):
                self._started(_WavPlayer(path), load_id)
            else:
                from media import player
                self._started(player.Player(path), load_id)
        except Exception as e:
            self._failed("No se puede reproducir: %s" % e, load_id)

    def _toggle_play(self):
        p = self.player
        if p:
            p.toggle()
            self._last_clock_ms = time.ticks_ms()
        elif self.files:
            idx = self.list.selected if 0 <= self.list.selected < len(self.files) else 0
            self.open(self.files[idx])
            return
        self.redraw()

    def _seek_rel(self, delta):
        p = self.player
        if not p:
            return
        target = max(0.0, p.clock() + delta)
        if p.duration and p.duration > 0:
            target = min(target, p.duration)
        p.seek(target)
        self._last_clock_ms = time.ticks_ms()
        self.redraw()

    def tick(self, now):
        p = self.player
        if p is None:
            return False
        was_playing = p.playing
        if not was_playing:
            return False
        try:
            changed = bool(p.update())
        except Exception as e:
            self.message = "Error al reproducir: %r" % e
            p.playing = False
            return True
        if was_playing and not p.playing:
            return True
        if changed:
            return True
        if time.ticks_diff(now, self._last_clock_ms) >= 250:
            self._last_clock_ms = now
            return True
        return False

    # ---- events ----
    def _hit_control(self, pos):
        if pos is None:
            return None
        r = self._layout_rects()
        if r["play"].collidepoint(pos):
            return "play"
        if r["back"] and r["back"].collidepoint(pos):
            return "back"
        if r["fwd"] and r["fwd"].collidepoint(pos):
            return "fwd"
        if r["list"] and r["list"].collidepoint(pos):
            return "list"
        if r["open"] and r["open"].collidepoint(pos):
            return "open"
        if r["mute"] and r["mute"].collidepoint(pos):
            return "mute"
        return None

    def _seek_to_x(self, x):
        p = self.player
        if not p or not p.duration or p.duration <= 0:
            return
        b = self.bar()
        ratio = max(0.0, min(1.0, (x - b.x) / float(max(1, b.w))))
        p.seek(ratio * p.duration)
        self._last_clock_ms = time.ticks_ms()

    def _vol_to_x(self, x, persist=False):
        r = self._layout_rects()["vol"]
        if not r:
            return
        ratio = max(0.0, min(1.0, (x - r.x) / float(max(1, r.w))))
        self._apply_volume(int(round(ratio * 100)), persist=persist)

    def event(self, ev, pos):
        p = self.player
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_SPACE:
                self._toggle_play()
                return True
            if ev.key == pygame.K_RIGHT and p:
                step = 15 if (getattr(ev, "mod", 0) & pygame.KMOD_SHIFT) else 5
                self._seek_rel(step)
                return True
            if ev.key == pygame.K_LEFT and p:
                step = 15 if (getattr(ev, "mod", 0) & pygame.KMOD_SHIFT) else 5
                self._seek_rel(-step)
                return True
            if ev.key == pygame.K_m:
                self.toggle_mute()
                return True
            if ev.key == pygame.K_o:
                self.open_dialog()
                return True
            if ev.key == pygame.K_f:
                self.big = not self.big
                self.layout()
                self.redraw()
                return True
            if ev.key in (pygame.K_PLUS, pygame.K_EQUALS):
                self._apply_volume(self.volume + 10, persist=True)
                self.redraw()
                return True
            if ev.key == pygame.K_MINUS:
                self._apply_volume(self.volume - 10, persist=True)
                self.redraw()
                return True
            if (self.big or not self.list.focus) and ev.key in (pygame.K_UP, pygame.K_DOWN):
                self._apply_volume(self.volume + (10 if ev.key == pygame.K_UP else -10), persist=True)
                self.redraw()
                return True
            if ev.key == pygame.K_HOME and p:
                p.seek(0.0)
                self.redraw()
                return True
            if self.form.event(ev, pos):
                self.redraw()
                return True
            return False

        if ev.type == pygame.MOUSEMOTION:
            if self._dragging_seek:
                self._seek_to_x(pos[0])
                self.redraw()
                return True
            if self._dragging_vol:
                self._vol_to_x(pos[0], persist=False)
                self.redraw()
                return True
            nh = self._hit_control(pos)
            b = self.bar()
            if p and p.duration and b.inflate(0, 14).collidepoint(pos):
                ns = max(0.0, min(1.0, (pos[0] - b.x) / float(max(1, b.w))))
            else:
                ns = None
            changed = (nh != self._hover_btn) or (ns != self._hover_seek)
            self._hover_btn = nh
            self._hover_seek = ns
            if self.form.event(ev, pos):
                changed = True
            if changed:
                self.redraw()
            return changed

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self._dragging_seek:
                self._dragging_seek = False
                self.redraw()
                return True
            if self._dragging_vol:
                self._dragging_vol = False
                self._apply_volume(self.volume, persist=True)
                self.redraw()
                return True
            return self.form.event(ev, pos)

        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            if ev.button in (4, 5):
                if self.form.event(ev, pos):
                    self.redraw()
                    return True
                r = self._layout_rects()
                if (r["vol_hit"] and r["vol_hit"].collidepoint(pos)) or r["stage"].collidepoint(pos):
                    self._apply_volume(self.volume + (5 if ev.button == 4 else -5), persist=True)
                    self.redraw()
                    return True
                return False

            if ev.button == 1:
                r = self._layout_rects()
                if p and p.duration and r["seek"].inflate(0, 16).collidepoint(pos):
                    self._dragging_seek = True
                    self._seek_to_x(pos[0])
                    self.redraw()
                    return True
                if r["vol_hit"] and r["vol_hit"].collidepoint(pos):
                    self._dragging_vol = True
                    self._vol_to_x(pos[0], persist=False)
                    self.redraw()
                    return True
                hit = self._hit_control(pos)
                if hit == "play":
                    self._toggle_play()
                    return True
                if hit == "back":
                    self._seek_rel(-5)
                    return True
                if hit == "fwd":
                    self._seek_rel(5)
                    return True
                if hit == "list":
                    self.big = not self.big
                    self.layout()
                    self.redraw()
                    return True
                if hit == "open":
                    self.open_dialog()
                    return True
                if hit == "mute":
                    self.toggle_mute()
                    return True
                if r["capsule"].collidepoint(pos):
                    return True
                if p is None and self._empty_open_rect and self._empty_open_rect.collidepoint(pos):
                    self.open_dialog()
                    return True
                if r["screen"].collidepoint(pos) and p:
                    self._toggle_play()
                    return True

        if self.form.event(ev, pos):
            self.redraw()
            return True
        return False

    # ---- drawing ----
    def _draw_sidebar(self, surf, sx):
        if sx <= 0:
            return
        h = self.win.h
        pygame.draw.rect(surf, T.TITLE_BG, (0, 0, sx, h))
        pygame.draw.line(surf, T.DIVIDER, (sx - 1, 0), (sx - 1, h))
        title_w = max(20, sx - 76)
        ui.text(surf, "Biblioteca", 12, 13, T.TEXT, ui.font(14, True), title_w)
        if not self.files:
            lr = self.list.rect
            self.form.draw(surf)
            ui.text(surf, "Sin archivos", lr.centerx, lr.centery - 14, T.MUTED, ui.font(13, True), lr.w - 16, center=True)
            ui.text(surf, "Pulsa O para abrir", lr.centerx, lr.centery + 8, T.MUTED, ui.font(12), lr.w - 16, center=True)
        else:
            self.form.draw(surf)

    def _draw_header(self, surf, r):
        hdr_h = r["hdr_h"]
        if hdr_h <= 0:
            return
        sx, sw = r["sx"], r["sw"]
        p = self.player
        contrast = glass.is_contrast()
        hdr_bg = (0, 0, 0) if contrast else (14, 17, 24)
        pygame.draw.rect(surf, hdr_bg, (sx, 0, sw, hdr_h))
        pygame.draw.line(surf, (255, 255, 255) if contrast else (30, 35, 46), (sx, hdr_h - 1), (sx + sw, hdr_h - 1))

        if p:
            info = ""
            if getattr(p, "width", 0) and getattr(p, "height", 0):
                info = "%dx%d" % (p.width, p.height)
            elif p.mp3 or (p.audio and not p.vdec):
                info = "Audio"
            info_w = ui.width(info, ui.font(11)) + 20 if info else 0
            ui.text(surf, p.title, sx + 14, 9, (238, 242, 250), ui.font(13, True), max(40, sw - 28 - info_w))
            if info:
                pill = pygame.Rect(sx + sw - info_w - 6, 7, info_w - 6, 20)
                ui.box(surf, pill, (28, 34, 46) if not contrast else (0, 0, 0),
                       (255, 255, 255) if contrast else (56, 64, 84), 8)
                ui.text(surf, info, pill.centerx, 10, (190, 200, 220) if not contrast else (255, 255, 255),
                        ui.font(11), center=True)
        else:
            ui.text(surf, "Cine QuickTime", sx + 14, 9, (180, 188, 205) if not contrast else (255, 255, 255),
                    ui.font(13, True), max(40, sw - 160))
            if sw >= 380:
                hint = "Espacio · ←/→ · M · O · F"
                hw = ui.width(hint, ui.font(11))
                ui.text(surf, hint, sx + sw - hw - 14, 10, (125, 134, 154) if not contrast else (230, 230, 120),
                        ui.font(11))

    def _draw_audio_stage(self, surf, area, p):
        contrast = glass.is_contrast()
        card_w = min(area.w - 32, 340)
        card_h = min(area.h - 24, 196)
        if card_w < 140 or card_h < 100:
            ui.text(surf, "♪ " + p.title, area.centerx, area.centery - 10, (235, 240, 250), ui.font(16, True),
                    max(40, area.w - 20), center=True)
            return
        cx = area.centerx - card_w // 2
        cy = area.centery - card_h // 2
        surf.blit(glass.panel(card_w, card_h, 18, 245 if contrast else 190,
                              tint=(0, 0, 0, 245) if contrast else (22, 26, 38, 195), border=True), (cx, cy))
        # Equalizer bars (zero allocations)
        bars = 11
        bw = 8
        gap = 5
        total_w = bars * bw + (bars - 1) * gap
        bx0 = area.centerx - total_w // 2
        base_y = cy + 84
        t = p.clock() * 4.2 if p.playing else 0.0
        for i in range(bars):
            amp = 10 + int(28 * abs(math.sin(t + i * 0.65))) if p.playing else 8
            col = (255, 255, 255) if contrast else T.ACCENT
            pygame.draw.rect(surf, col, (bx0 + i * (bw + gap), base_y - amp, bw, amp), 0, 3)
        ui.text(surf, "♪ " + p.title, area.centerx, cy + 104, (242, 246, 255), ui.font(16, True),
                card_w - 32, center=True)
        status = "Reproduciendo" if p.playing else ("Finalizado" if p.ended else "En pausa")
        ui.text(surf, status, area.centerx, cy + 132,
                (230, 230, 120) if contrast else (164, 174, 196), ui.font(12), center=True)

    def _draw_empty_stage(self, surf, area):
        self._empty_open_rect = None
        contrast = glass.is_contrast()
        if area.w < 220 or area.h < 140:
            ui.text(surf, "Videos", area.centerx, area.centery - 10, (230, 235, 245), ui.font(15, True), center=True)
            return
        card_w = min(area.w - 32, 380)
        card_h = min(area.h - 24, 210)
        cx = area.centerx - card_w // 2
        cy = area.centery - card_h // 2
        surf.blit(glass.panel(card_w, card_h, 20, 245 if contrast else 175,
                              tint=(0, 0, 0, 245) if contrast else (20, 24, 34, 185), border=True), (cx, cy))

        # Play badge emblem
        emblem_y = cy + 44
        pygame.draw.circle(surf, T.ACCENT, (area.centerx, emblem_y), 24)
        pygame.draw.polygon(surf, T.ACCENT_TEXT, [
            (area.centerx - 6, emblem_y - 9),
            (area.centerx - 6, emblem_y + 9),
            (area.centerx + 10, emblem_y),
        ])
        ui.text(surf, "Listo para reproducir", area.centerx, cy + 80, (244, 247, 255), ui.font(16, True),
                card_w - 32, center=True)
        msg = self.message or "Elige un video de la biblioteca o abre un archivo / URL."
        lines = ui.wrap(msg, card_w - 40, ui.font(12))[:2]
        for k, line in enumerate(lines):
            ui.text(surf, line, area.centerx, cy + 106 + k * 17,
                    (230, 230, 120) if contrast else (168, 178, 198), ui.font(12), center=True)

        if card_h >= 180:
            btn_w = min(card_w - 48, 190)
            btn_r = pygame.Rect(area.centerx - btn_w // 2, cy + card_h - 46, btn_w, 30)
            self._empty_open_rect = btn_r
            ui.box(surf, btn_r, T.ACCENT, (255, 255, 255) if contrast else None, 15)
            ui.text(surf, "Abrir archivo o URL (O)", btn_r.centerx, btn_r.y + 7, T.ACCENT_TEXT, ui.font(12, True),
                    btn_r.w - 16, center=True)

    def _draw_controls(self, surf, r):
        p = self.player
        cap = r["capsule"]
        contrast = glass.is_contrast()

        # Floating Liquid Glass capsule
        tint = (0, 0, 0, 245) if contrast else (20, 24, 34, 205)
        surf.blit(glass.panel(cap.w, cap.h, 18, 245 if contrast else 205, tint=tint, border=True), cap.topleft)

        fg = (246, 248, 255)
        muted = (230, 230, 120) if contrast else (168, 178, 198)
        track_bg = (82, 82, 82) if contrast else (58, 64, 80)
        pill_hover = (62, 62, 62) if contrast else (48, 56, 74)

        # Seek bar + elapsed / total timestamps
        b = r["seek"]
        cur_t = p.clock() if p else 0.0
        dur = p.duration if (p and p.duration and p.duration > 0) else 0.0
        left_lbl = _clock(cur_t) if p else "0:00"
        right_lbl = _clock(dur) if dur > 0 else "0:00"
        f_time = ui.font(11)
        ui.text(surf, left_lbl, cap.x + 14, b.y - 4, fg if p else muted, f_time)
        rw = ui.width(right_lbl, f_time)
        ui.text(surf, right_lbl, cap.right - 14 - rw, b.y - 4, muted, f_time)

        pygame.draw.rect(surf, track_bg, b, 0, 3)
        if p and dur > 0:
            frac = max(0.0, min(1.0, cur_t / dur))
            done = int(b.w * frac)
            if done > 0:
                pygame.draw.rect(surf, T.ACCENT, (b.x, b.y, done, b.h), 0, 3)
            knob_r = 6 if (self._dragging_seek or self._hover_seek is not None) else 5
            pygame.draw.circle(surf, fg, (b.x + done, b.centery), knob_r)
            if self._hover_seek is not None and not self._dragging_seek:
                hx = b.x + int(b.w * self._hover_seek)
                ht = _clock(self._hover_seek * dur)
                tw = ui.width(ht, f_time) + 12
                tip = pygame.Rect(max(cap.x + 4, min(cap.right - tw - 4, hx - tw // 2)), cap.y - 24, tw, 20)
                ui.box(surf, tip, (14, 17, 24) if not contrast else (0, 0, 0),
                       (255, 255, 255) if contrast else (74, 84, 106), 7)
                ui.text(surf, ht, tip.centerx, tip.y + 3, fg, f_time, center=True)

        # Transport & utility buttons
        def _btn_bg(name, rect, active=False):
            if rect is None:
                return
            if self._hover_btn == name:
                pygame.draw.rect(surf, pill_hover, rect, 0, 8)
            elif active:
                pygame.draw.rect(surf, (38, 46, 64) if not contrast else (40, 40, 40), rect, 0, 8)

        # Sidebar toggle
        lr = r["list"]
        if lr:
            _btn_bg("list", lr, active=not self.big)
            col = T.ACCENT if (not self.big and not contrast) else fg
            pygame.draw.rect(surf, col, (lr.x + 6, lr.y + 7, 16, 14), 1)
            if not self.big:
                pygame.draw.rect(surf, col, (lr.x + 6, lr.y + 7, 6, 14))
            else:
                pygame.draw.line(surf, col, (lr.x + 11, lr.y + 7), (lr.x + 11, lr.y + 20))

        # Open file button
        orr = r["open"]
        if orr:
            _btn_bg("open", orr)
            pygame.draw.rect(surf, fg, (orr.x + 6, orr.y + 8, 7, 3), 0, 1)
            pygame.draw.rect(surf, fg, (orr.x + 6, orr.y + 10, 16, 11), 0, 2)

        # Skip back
        br = r["back"]
        if br:
            _btn_bg("back", br)
            c = fg if p else muted
            cx, cy = br.centerx, br.centery
            pygame.draw.polygon(surf, c, [(cx + 1, cy - 5), (cx + 1, cy + 5), (cx - 5, cy)])
            pygame.draw.polygon(surf, c, [(cx + 6, cy - 5), (cx + 6, cy + 5), (cx, cy)])

        # Play / Pause circle
        pr = r["play"]
        play_col = tuple(min(255, v + 22) for v in T.ACCENT) if self._hover_btn == "play" else T.ACCENT
        pygame.draw.circle(surf, play_col, pr.center, pr.w // 2)
        if p and p.playing:
            pygame.draw.rect(surf, T.ACCENT_TEXT, (pr.centerx - 5, pr.centery - 6, 3, 12), 0, 1)
            pygame.draw.rect(surf, T.ACCENT_TEXT, (pr.centerx + 2, pr.centery - 6, 3, 12), 0, 1)
        else:
            pygame.draw.polygon(surf, T.ACCENT_TEXT, [
                (pr.centerx - 4, pr.centery - 6),
                (pr.centerx - 4, pr.centery + 6),
                (pr.centerx + 7, pr.centery),
            ])

        # Skip forward
        fr = r["fwd"]
        if fr:
            _btn_bg("fwd", fr)
            c = fg if p else muted
            cx, cy = fr.centerx, fr.centery
            pygame.draw.polygon(surf, c, [(cx - 6, cy - 5), (cx - 6, cy + 5), (cx, cy)])
            pygame.draw.polygon(surf, c, [(cx - 1, cy - 5), (cx - 1, cy + 5), (cx + 5, cy)])

        # Mute button
        mr = r["mute"]
        if mr:
            _btn_bg("mute", mr, active=self.muted)
            sc = T.RED if self.muted else fg
            cx, cy = mr.centerx, mr.centery
            pygame.draw.rect(surf, sc, (cx - 7, cy - 3, 4, 6))
            pygame.draw.polygon(surf, sc, [(cx - 4, cy - 3), (cx + 1, cy - 7), (cx + 1, cy + 7), (cx - 4, cy + 3)])
            if self.muted or self.volume == 0:
                pygame.draw.line(surf, T.RED, (cx + 3, cy - 4), (cx + 8, cy + 4), 2)
                pygame.draw.line(surf, T.RED, (cx + 8, cy - 4), (cx + 3, cy + 4), 2)
            else:
                pygame.draw.line(surf, sc, (cx + 4, cy - 3), (cx + 4, cy + 3), 2)
                if self.volume >= 50:
                    pygame.draw.line(surf, sc, (cx + 7, cy - 5), (cx + 7, cy + 5), 2)

        # Volume slider
        vr = r["vol"]
        if vr:
            pygame.draw.rect(surf, track_bg, vr, 0, 3)
            vw = int(vr.w * (0 if self.muted else self.volume) / 100.0)
            if vw > 0:
                pygame.draw.rect(surf, fg if not contrast else T.ACCENT, (vr.x, vr.y, vw, vr.h), 0, 3)
            pygame.draw.circle(surf, fg, (vr.x + vw, vr.centery), 5 if self._dragging_vol else 4)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        r = self._layout_rects()
        self._draw_sidebar(surf, r["sx"])

        # Dark cinema stage
        contrast = glass.is_contrast()
        stage = r["stage"]
        pygame.draw.rect(surf, (0, 0, 0) if contrast else (10, 12, 16), stage)
        self._draw_header(surf, r)

        area = r["screen"]
        p = self.player
        if p and p.vdec:
            p.draw(surf, area)
            self._empty_open_rect = None
        elif p and (p.mp3 or (p.audio and not p.vdec)):
            self._draw_audio_stage(surf, area, p)
            self._empty_open_rect = None
        else:
            self._draw_empty_stage(surf, area)

        if self.message and p is not None:
            lines = ui.wrap(self.message, max(80, area.w - 48), ui.font(13))[:4]
            bw = min(area.w - 24, max((ui.width(ln, ui.font(13)) for ln in lines), default=120) + 32)
            bh = len(lines) * 18 + 16
            msg_r = pygame.Rect(area.centerx - bw // 2, area.bottom - bh - 12, bw, bh)
            ui.box(surf, msg_r, (20, 24, 34) if not contrast else (0, 0, 0),
                   (255, 255, 255) if contrast else (74, 84, 106), 10)
            for k, line in enumerate(lines):
                ui.text(surf, line, area.centerx, msg_r.y + 8 + 18 * k, (255, 210, 130), ui.font(13), center=True)

        self._draw_controls(surf, r)

    def close(self):
        self._closed = True
        self._load_id += 1
        if self.player:
            self.player.close()
            self.player = None
        if self.muted and self._pre_mute_vol > 0:
            s = _get_sound()
            if s is not None:
                try:
                    s.volume(self._pre_mute_vol)
                except Exception:
                    pass
        return True
