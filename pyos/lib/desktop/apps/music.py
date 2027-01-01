# Música: Apple Music-style Liquid Glass music player for SnakeyOS.
# Supports MP3, M4A (AAC) and WAV songs from Musica, disk and USB drives:
# library sidebar, play/pause, previous/next, clickable/draggable seek bar,
# shuffle & repeat toggles, volume slider, and lightweight equalizer bars.
import math
import os
import random
import time
import pygame
from pygame.constants import SRCALPHA
import io
from desktop import theme as T, ui, glass, places
from media import tags, kit
from desktop.wm import App

# the user's own songs (with what is inside the folder) and the loose ones on the disk;
# the system's sounds in /share/sounds are not anybody's music
TREES = ("/disk/Musica", "/disk/Documentos/Musica", "/disk/Descargas", "/usb")
KINDS = (".mp3", ".m4a", ".wav")

_ART_PALETTES = (
    ((228, 72, 128), (118, 56, 198)),
    ((46, 134, 244), (36, 196, 178)),
    ((238, 118, 44), (206, 56, 98)),
    ((118, 86, 232), (62, 162, 240)),
    ((38, 172, 116), (34, 108, 168)),
    ((212, 68, 72), (142, 52, 136)),
)


def _clock(t):
    t = int(max(0, t))
    return "%d:%02d" % (t // 60, t % 60)


def _clamp_color(rgb, delta):
    return (
        max(0, min(255, rgb[0] + delta)),
        max(0, min(255, rgb[1] + delta)),
        max(0, min(255, rgb[2] + delta)),
    )


def _mix_color(a, b, t):
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def _draw_play_icon(surf, cx, cy, col, r=7):
    pts = [(cx - r + 2, cy - r), (cx - r + 2, cy + r), (cx + r + 1, cy)]
    pygame.draw.polygon(surf, col, pts)


def _draw_pause_icon(surf, cx, cy, col, h=14):
    w = max(3, h // 4)
    gap = max(3, h // 4)
    pygame.draw.rect(surf, col, (cx - gap // 2 - w, cy - h // 2, w, h), 0, 1)
    pygame.draw.rect(surf, col, (cx + gap // 2 + 1, cy - h // 2, w, h), 0, 1)


def _draw_skip_icon(surf, cx, cy, col, direction):
    d = 1 if direction > 0 else -1
    pts = [(cx - 6 * d, cy - 6), (cx - 6 * d, cy + 6), (cx + 4 * d, cy)]
    pygame.draw.polygon(surf, col, pts)
    bx = cx + 4 * d if d > 0 else cx - 7
    pygame.draw.rect(surf, col, (bx, cy - 6, 3, 12), 0, 1)


def _draw_shuffle_icon(surf, cx, cy, col):
    pygame.draw.line(surf, col, (cx - 7, cy - 4), (cx - 2, cy - 4), 2)
    pygame.draw.line(surf, col, (cx - 2, cy - 4), (cx + 3, cy + 4), 2)
    pygame.draw.line(surf, col, (cx + 3, cy + 4), (cx + 7, cy + 4), 2)
    pygame.draw.line(surf, col, (cx - 7, cy + 4), (cx - 2, cy + 4), 2)
    pygame.draw.line(surf, col, (cx - 2, cy + 4), (cx + 3, cy - 4), 2)
    pygame.draw.line(surf, col, (cx + 3, cy - 4), (cx + 7, cy - 4), 2)
    pygame.draw.polygon(surf, col, [(cx + 5, cy - 7), (cx + 9, cy - 4), (cx + 5, cy - 1)])
    pygame.draw.polygon(surf, col, [(cx + 5, cy + 1), (cx + 9, cy + 4), (cx + 5, cy + 7)])


def _draw_repeat_icon(surf, cx, cy, col):
    pygame.draw.line(surf, col, (cx - 7, cy - 4), (cx + 5, cy - 4), 2)
    pygame.draw.line(surf, col, (cx - 7, cy - 4), (cx - 7, cy + 1), 2)
    pygame.draw.polygon(surf, col, [(cx + 4, cy - 7), (cx + 9, cy - 4), (cx + 4, cy - 1)])
    pygame.draw.line(surf, col, (cx - 5, cy + 4), (cx + 7, cy + 4), 2)
    pygame.draw.line(surf, col, (cx + 7, cy - 1), (cx + 7, cy + 4), 2)
    pygame.draw.polygon(surf, col, [(cx - 4, cy + 1), (cx - 9, cy + 4), (cx - 4, cy + 7)])


def _draw_speaker_icon(surf, cx, cy, col, level):
    pts = [(cx - 7, cy - 3), (cx - 4, cy - 3), (cx + 1, cy - 7), (cx + 1, cy + 7), (cx - 4, cy + 3), (cx - 7, cy + 3)]
    pygame.draw.polygon(surf, col, pts)
    if level <= 0:
        pygame.draw.line(surf, col, (cx + 4, cy - 3), (cx + 8, cy + 3), 2)
        pygame.draw.line(surf, col, (cx + 8, cy - 3), (cx + 4, cy + 3), 2)
    else:
        pygame.draw.line(surf, col, (cx + 4, cy - 3), (cx + 4, cy + 3), 2)
        if level >= 50:
            pygame.draw.line(surf, col, (cx + 7, cy - 5), (cx + 7, cy + 5), 2)


class WavSong:
    """A WAV file with the same controls as media.player.Player."""

    def __init__(self, sound, path):
        self.sound, self.path = sound, path
        self.pcm, self.rate, self.channels, self.bits = sound.read_wav(path)
        self.frame = max(1, self.channels * self.bits // 8)
        denom = float(self.frame * self.rate)
        self.duration = (len(self.pcm) / denom) if denom > 0 else 0.0
        self.base, self.started, self.playing, self.ended = 0.0, 0, False, False
        self.title = path.rsplit("/", 1)[-1]

    def clock(self):
        if not self.playing:
            return max(0.0, min(self.base, self.duration))
        pos = self.base + time.ticks_diff(time.ticks_ms(), self.started) / 1000.0
        return max(0.0, min(pos, self.duration))

    def play(self):
        if self.ended or self.base >= self.duration:
            self.base, self.ended = 0.0, False
        if self.duration <= 0.0 or not self.pcm:
            self.playing, self.ended, self.base = False, True, 0.0
            return
        start = int(self.base * self.rate) * self.frame
        start = max(0, min(start, len(self.pcm)))
        if start >= len(self.pcm):
            self.playing, self.ended, self.base = False, True, self.duration
            return
        self.sound.play(self.pcm[start:], self.rate, self.channels, self.bits)
        self.started, self.playing = time.ticks_ms(), True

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
        self.base = max(0.0, min(float(t), self.duration))
        self.ended = False
        self.playing = False
        if was:
            self.play()

    def update(self):
        if self.playing and self.clock() >= self.duration:
            self.playing, self.ended, self.base = False, True, self.duration
        return False

    def close(self):
        self.playing = False
        try:
            self.sound.stop()
        except Exception:
            pass


class _GlassButton(ui.Widget):
    """Silent Liquid Glass transport/mode button (never interrupts active audio)."""

    def __init__(self, rect, label, on_click=None, primary=False, kind=None, active_fn=None, playing_fn=None):
        ui.Widget.__init__(self, rect)
        self.label = label
        self.on_click = on_click
        self.primary = primary
        self.kind = kind
        self.active_fn = active_fn
        self.playing_fn = playing_fn
        self.down = False
        self.hover = False

    def draw(self, surf):
        r = self.rect
        if r.w <= 0 or r.h <= 0:
            return
        rad = min(r.w // 2, r.h // 2)
        active = bool(self.active_fn()) if self.active_fn else False
        contrast = glass.is_contrast()

        if self.primary:
            if self.down:
                fill = _clamp_color(T.ACCENT, -26)
            elif self.hover:
                fill = _clamp_color(T.ACCENT, 18)
            else:
                fill = T.ACCENT
            border = T.TEXT if contrast else None
            fg = T.ACCENT_TEXT
        elif active:
            fill = T.ACCENT if contrast else T.SELECT
            border = T.ACCENT
            fg = T.ACCENT_TEXT if contrast else T.ACCENT
        else:
            if self.down:
                fill = T.SELECT
            elif self.hover:
                fill = T.BUTTON_HI
            else:
                fill = T.BUTTON
            border = T.FIELD_BORDER
            fg = T.TEXT

        ui.box(surf, r, fill, border, rad)
        if self.primary and not contrast and r.w > 12 and r.h > 8:
            hi = _clamp_color(fill, 38)
            pygame.draw.line(surf, hi, (r.x + rad // 2, r.y + 1), (r.right - rad // 2 - 1, r.y + 1))

        cx, cy = r.center
        if self.kind == "play":
            is_playing = bool(self.playing_fn()) if self.playing_fn else False
            if is_playing:
                _draw_pause_icon(surf, cx, cy, fg, h=max(10, min(16, r.h // 2 - 2)))
            else:
                _draw_play_icon(surf, cx, cy, fg, r=max(5, min(8, r.h // 4)))
        elif self.kind == "prev":
            _draw_skip_icon(surf, cx, cy, fg, -1)
        elif self.kind == "next":
            _draw_skip_icon(surf, cx, cy, fg, 1)
        elif self.kind == "shuffle":
            if r.w >= 72:
                _draw_shuffle_icon(surf, r.x + 17, cy, fg)
                f = ui.font(11, bold=active)
                ui.text(surf, "Aleat.", r.x + 31, cy - f.get_height() // 2, fg, f, r.w - 36)
            else:
                _draw_shuffle_icon(surf, cx, cy, fg)
        elif self.kind == "repeat":
            if r.w >= 72:
                _draw_repeat_icon(surf, r.x + 17, cy, fg)
                f = ui.font(11, bold=active)
                ui.text(surf, "Repetir", r.x + 31, cy - f.get_height() // 2, fg, f, r.w - 36)
            else:
                _draw_repeat_icon(surf, cx, cy, fg)
        elif self.kind == "vol-":
            pygame.draw.line(surf, fg, (cx - 4, cy), (cx + 4, cy), 2)
        elif self.kind == "vol+":
            pygame.draw.line(surf, fg, (cx - 4, cy), (cx + 4, cy), 2)
            pygame.draw.line(surf, fg, (cx, cy - 4), (cx, cy + 4), 2)
        else:
            f = ui.FONT()
            ui.text(surf, self.label, cx, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - 10, center=True)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            self.down = True
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down:
            self.down = False
            if ui.inside(self.rect, pos) and self.on_click:
                self.on_click()
            return True
        return False


class _PlaylistBox(ui.ListBox):
    """Silent Liquid Glass playlist widget with now-playing indicator."""

    def __init__(self, rect, items=(), on_pick=None, on_open=None, row_h=30):
        ui.ListBox.__init__(self, rect, items, on_pick, on_open, row_h=row_h)
        self.playing_index = -1
        self.is_playing = False

    def ensure_visible(self, index):
        if index is None or index < 0 or not self.items:
            return
        n = self.rows()
        if index < self.top:
            self.top = index
        elif index >= self.top + n:
            self.top = index - n + 1

    def draw(self, surf):
        n = self.rows()
        f = ui.FONT()
        f_tag = ui.font(10, bold=True)
        if self.selected >= 0:
            self.ensure_visible(self.selected)
        scroll_pad = 10 if len(self.items) > n else 0
        for i in range(n):
            j = self.top + i
            if j >= len(self.items):
                break
            y = self.rect.y + 2 + i * self.row_h
            row_r = (self.rect.x + 4, y + 1, max(8, self.rect.w - 8 - scroll_pad), self.row_h - 3)
            chosen = j == self.selected
            playing_row = j == self.playing_index
            if chosen:
                fill = T.ACCENT if self.focus else T.SELECT
                ui.box(surf, row_r, fill, T.ACCENT if playing_row and not self.focus else None, 8)
            elif playing_row:
                ui.box(surf, row_r, T.BUTTON_HI, None, 8)
            elif j == self.hover:
                ui.box(surf, row_r, T.BUTTON, None, 8)

            item = self.items[j]
            ty = y + (self.row_h - f.get_height()) // 2
            right = item[2] if isinstance(item, tuple) and len(item) > 2 else ""
            rw = ui.width(right, f_tag) + 12 if right else 0
            hi_text = chosen and self.focus
            fg = T.ACCENT_TEXT if hi_text else (T.ACCENT if playing_row else T.TEXT)
            rfg = T.ACCENT_TEXT if hi_text else T.MUTED

            lead_x = self.rect.x + 14
            if playing_row:
                if self.is_playing:
                    _draw_play_icon(surf, lead_x + 2, y + self.row_h // 2, fg, r=4)
                else:
                    _draw_pause_icon(surf, lead_x + 2, y + self.row_h // 2, fg, h=8)
                text_x = lead_x + 14
            else:
                num = "%d." % (j + 1)
                ui.text(surf, num, lead_x - 2, ty, rfg, ui.font(11))
                text_x = lead_x + 20

            max_tw = max(20, self.rect.right - text_x - rw - 10 - scroll_pad)
            ui.text(surf, self.label(item), text_x, ty, fg, f, max_tw)
            if right:
                ui.text(surf, right, self.rect.right - rw - 4 - scroll_pad, y + (self.row_h - f_tag.get_height()) // 2, rfg, f_tag)

        if len(self.items) > n:
            track_h = max(8, self.rect.h - 8)
            h = max(18, track_h * n // len(self.items))
            y = self.rect.y + 4 + (track_h - h) * self.top // max(1, len(self.items) - n)
            pygame.draw.rect(surf, T.MUTED, (self.rect.right - 7, y, 4, h), 0, 2)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            if ui.inside(self.rect, pos):
                j = self.top + (pos[1] - self.rect.y - 2) // self.row_h
                nh = j if 0 <= j < len(self.items) else -1
            else:
                nh = -1
            if nh != self.hover:
                self.hover = nh
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ui.inside(self.rect, pos):
            self.focus = True
            if ev.button in (4, 5):
                step = -3 if ev.button == 4 else 3
                self.top = max(0, min(max(0, len(self.items) - self.rows()), self.top + step))
                return True
            if ev.button == 1:
                j = self.top + (pos[1] - self.rect.y - 2) // self.row_h
                if 0 <= j < len(self.items):
                    now = time.ticks_ms()
                    double = self._last[1] == j and time.ticks_diff(now, self._last[0]) < 450
                    self._last = (now, j)
                    self.selected = j
                    if self.on_pick:
                        self.on_pick(self.items[j])
                    if (double or pos[0] < self.rect.x + 32) and self.on_open:
                        self.on_open(self.items[j])
                return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            self.focus = False
            return False
        if self.focus and ev.type == pygame.KEYDOWN and self.items:
            moves = {pygame.K_UP: -1, pygame.K_DOWN: 1, pygame.K_PAGEUP: -self.rows(), pygame.K_PAGEDOWN: self.rows()}
            if ev.key in moves:
                self.selected = max(0, min(len(self.items) - 1, self.selected + moves[ev.key]))
                self.ensure_visible(self.selected)
                if self.on_pick:
                    self.on_pick(self.items[self.selected])
                return True
            if ev.key == pygame.K_RETURN and self.on_open:
                self.on_open(self.items[self.selected])
                return True
        return False


class Music(App):
    title = "Música"
    size = (720, 460)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        from kernel import sound
        self.sound = sound
        if getattr(sound, "card", None) is None:
            try:
                sound.init()
            except Exception:
                pass
        self.tags = {}
        self.cover = None
        self.played = []                   # for "previous" when the order is shuffled
        self.files = self.find_files()
        if path and path not in self.files:
            self.files.insert(0, path)
        self.song = None
        self.index = -1
        self.shuffle = False
        self.repeat = False
        self.message = ""
        try:
            from pyos import settings
            vol = settings.get("volumen")
            self.volume = max(0, min(100, int(vol))) if vol is not None else 80
        except Exception:
            self.volume = 80

        self._last_anim = 0
        self._scrubbing = False
        self._scrub_t = 0.0
        self._vol_drag = False
        self._bar_hover = False
        self._bg_cache = None
        self._bg_key = None
        self._art_cache = None
        self._art_key = None

        self.form = ui.Form()
        items = [self._make_item(f) for f in self.files]
        self.list = self.form.add(_PlaylistBox((18, 60, 220, 360), items, None,
                                               lambda item: self.play_index(self.list.selected)))
        self.btn_shuffle = self.form.add(_GlassButton((0, 0, 74, 30), "Aleatorio", self.flip_shuffle,
                                                      kind="shuffle", active_fn=lambda: self.shuffle))
        self.btn_prev = self.form.add(_GlassButton((0, 0, 42, 34), "|◀", self.previous, kind="prev"))
        self.btn_play = self.form.add(_GlassButton((0, 0, 56, 40), "▶ / ❚❚", self.toggle, primary=True,
                                                   kind="play", playing_fn=lambda: bool(self.song and self.song.playing)))
        self.btn_next = self.form.add(_GlassButton((0, 0, 42, 34), "▶|", self.next, kind="next"))
        self.btn_repeat = self.form.add(_GlassButton((0, 0, 74, 30), "Repetir", self.flip_repeat,
                                                     kind="repeat", active_fn=lambda: self.repeat))
        self.btn_vol_down = self.form.add(_GlassButton((0, 0, 28, 26), "-", lambda: self.set_volume(-10), kind="vol-"))
        self.btn_vol_up = self.form.add(_GlassButton((0, 0, 28, 26), "+", lambda: self.set_volume(10), kind="vol+"))

        self.btn_folder = self.form.add(ui.Button((0, 0, 150, 30), "Abrir carpeta", self.open_folder))
        self.btn_rescan = self.form.add(ui.Button((0, 0, 30, 24), "↻", self.rescan))
        self._layout(self.win.w, self.win.h)

        if path:
            self.play_index(self.files.index(path))

    def _make_item(self, path):
        ext = path.rsplit(".", 1)[-1].upper() if "." in path else ""
        return (self.label(path), path, ext)

    def _layout(self, w, h):
        w = max(320, int(w))
        h = max(220, int(h))
        pad = 12
        gap = 12
        side_w = max(170, min(260, int(w * 0.34)))
        self._side_rect = pygame.Rect(pad, pad, side_w, max(100, h - 2 * pad))
        self.list.rect = pygame.Rect(pad + 6, pad + 48, side_w - 12, max(44, self._side_rect.h - 54))

        self.btn_rescan.rect = pygame.Rect(self._side_rect.right - 74, pad + 10, 28, 24)
        self.btn_folder.rect = pygame.Rect(pad + 14, self._side_rect.bottom - 44, side_w - 28, 30)
        self.list.rect.h = max(44, self.btn_folder.rect.y - self.list.rect.y - 8)

        px = self._side_rect.right + gap
        pw = max(180, w - px - pad)
        self._stage_rect = pygame.Rect(px, pad, pw, max(100, h - 2 * pad))

        ipad = 16
        ix = px + ipad
        iw = max(120, pw - 2 * ipad)

        art_size = max(72, min(150, iw // 2 - 8, self._stage_rect.h - 196))
        hero_h = art_size + 24
        self._hero_rect = pygame.Rect(px, pad, pw, hero_h)
        self._cover_rect = pygame.Rect(px + 14, pad + 12, art_size, art_size)

        ctrl_y0 = self._hero_rect.bottom + gap
        ctrl_h = max(108, self._stage_rect.bottom - ctrl_y0)
        self._ctrl_rect = pygame.Rect(px, ctrl_y0, pw, ctrl_h)

        bar_y = ctrl_y0 + max(18, min(36, int(ctrl_h * 0.16)))
        self._bar_rect = pygame.Rect(ix, bar_y, iw, 8)

        btn_y = bar_y + max(32, min(56, int(ctrl_h * 0.25)))
        cx = px + pw // 2
        self.btn_play.rect = pygame.Rect(cx - 28, btn_y, 56, 40)
        self.btn_prev.rect = pygame.Rect(cx - 78, btn_y + 3, 42, 34)
        self.btn_next.rect = pygame.Rect(cx + 36, btn_y + 3, 42, 34)

        pill_w = 78 if iw >= 336 else 36
        self.btn_shuffle.rect = pygame.Rect(ix, btn_y + 5, pill_w, 30)
        self.btn_repeat.rect = pygame.Rect(ix + iw - pill_w, btn_y + 5, pill_w, 30)

        vol_y = min(self._ctrl_rect.bottom - 38, btn_y + max(50, min(66, int(ctrl_h * 0.28))))
        self.btn_vol_down.rect = pygame.Rect(ix + 24, vol_y, 28, 26)
        self.btn_vol_up.rect = pygame.Rect(ix + iw - 42 - 28, vol_y, 28, 26)
        vx = self.btn_vol_down.rect.right + 10
        vw = max(36, self.btn_vol_up.rect.x - 10 - vx)
        self._vol_rect = pygame.Rect(vx, vol_y + 10, vw, 6)
        self._vol_icon_pos = (ix + 9, vol_y + 13)
        self._vol_icon_rect = pygame.Rect(ix, vol_y + 2, 22, 22)
        self._vol_text_x = ix + iw - 36
        self._vol_text_y = vol_y + 5
        self._prev_volume = getattr(self, "_prev_volume", 80)

    def resized(self, w, h):
        self._bg_cache = None
        self._layout(w, h)

    def find_files(self):
        out = []

        def walk(d, depth):
            try:
                names = sorted(os.listdir(d))
            except OSError:
                return
            for n in names:
                p = d + "/" + n
                if n.startswith("."):
                    continue
                if n.lower().endswith(KINDS):
                    out.append(p)
                elif depth and places.is_dir(p):
                    walk(p, depth - 1)

        for d in TREES:
            walk(d, 3)
        walk("/disk", 0)
        return out

    def info(self, path):
        t = self.tags.get(path)
        if t is None:
            t = self.tags[path] = tags.read(path)
            t.pop("cover", None)             # only the playing song keeps its picture
        return t

    def label(self, path):
        name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        t = self.info(path)
        title = t.get("title") or name
        return "%s · %s" % (title, t["artist"]) if t.get("artist") else title

    def rescan(self):
        playing = self.files[self.index] if 0 <= self.index < len(self.files) else None
        self.files = self.find_files()
        self.tags = {}
        self.list.items = [self._make_item(f) for f in self.files]
        self.index = self.files.index(playing) if playing in self.files else -1
        self.list.selected, self.list.top = self.index, 0
        self.message = ""
        self.redraw()

    def open_folder(self):
        from desktop import wm
        places.setup()
        wm.wm.launch("files", places.path("Musica"))

    def load_cover(self, path):
        """The picture inside the song, or the folder's cover.jpg."""
        data = tags.read(path).get("cover")
        folder = path.rsplit("/", 1)[0]
        for source in ([data] if data else []) + [folder + "/" + n for n in ("cover.jpg", "folder.jpg", "cover.png")]:
            try:
                if isinstance(source, str):
                    os.stat(source)
                    return pygame.image.load(source)
                return pygame.image.load(io.BytesIO(source))
            except Exception:
                pass
        return None

    # ---- playing ----
    def play_index(self, i):
        if not 0 <= i < len(self.files):
            return
        if self.song:
            self.song.close()
            self.song = None
        self.index = i
        self.list.selected = i
        self.list.ensure_visible(i)
        self._scrubbing = False
        path = self.files[i]
        try:
            if path.lower().endswith(".wav"):
                self.song = WavSong(self.sound, path)
            else:
                from media import player
                self.song = player.Player(path)
            t = self.info(path)
            self.song.title = t.get("title") or self.song.title.rsplit(".", 1)[0]
            self.song.artist = t.get("artist") or ""
            self.song.album = t.get("album") or ""
            self.cover = self.load_cover(path)
            self._art_cache = None
            self.song.play()
            self.message = ""
            self._last_anim = time.ticks_ms()
        except Exception as e:
            self.song = None
            self.message = "No se puede reproducir %s: %s" % (path.rsplit("/", 1)[-1], e)
        self.redraw()

    def toggle(self):
        if self.song:
            self.song.toggle()
            self._last_anim = time.ticks_ms()
            self.redraw()
        elif self.files:
            sel = self.list.selected if self.list.selected is not None and self.list.selected >= 0 else 0
            self.play_index(min(sel, len(self.files) - 1))

    def next(self):
        if not self.files:
            return
        if self.index >= 0:
            self.played = self.played[-50:] + [self.index]
        if self.shuffle and len(self.files) > 1:
            nxt = (self.index + 1 + random.randrange(len(self.files) - 1)) % len(self.files)
            self.play_index(nxt)
        else:
            self.play_index((self.index + 1) % len(self.files))

    def previous(self):
        if self.song and self.song.clock() > 3:
            self.song.seek(0)
            self.redraw()
        elif self.shuffle and self.played:
            self.play_index(self.played.pop())
        elif self.files:
            idx = (self.index - 1) % len(self.files) if self.index >= 0 else 0
            self.play_index(idx)

    def flip_shuffle(self):
        self.shuffle = not self.shuffle
        self.redraw()

    def flip_repeat(self):
        self.repeat = not self.repeat
        self.redraw()

    def set_volume_value(self, val):
        from pyos import settings
        v = max(0, min(100, int(round(val))))
        if v > 0:
            self._prev_volume = v
        self.volume = v
        settings.set("volumen", self.volume)
        self.redraw()

    def toggle_mute(self):
        if self.volume > 0:
            self._prev_volume = self.volume
            self.set_volume_value(0)
        else:
            self.set_volume_value(self._prev_volume or 80)

    def set_volume(self, d):
        self.set_volume_value(self.volume + d)

    def tick(self, now):
        s = self.song
        if s is None:
            return False
        try:
            s.update()
        except Exception as e:
            self.message = "Error: %r" % e
            s.playing = False
            self.redraw()
            return True
        if s.ended:
            if self.repeat:
                self.play_index(self.index)
            elif self.index + 1 < len(self.files) or self.shuffle:
                self.next()
            else:
                s.ended = False
                s.playing = False
                s.base = 0.0
                self.redraw()
            return True
        if not s.playing:
            return False
        if time.ticks_diff(now, self._last_anim) >= 90:
            self._last_anim = now
            return True
        return False

    def bar(self):
        return self._bar_rect

    def _seek_time_at(self, x):
        b = self._bar_rect
        if not self.song or b.w <= 0:
            return 0.0
        frac = max(0.0, min(1.0, (x - b.x) / float(b.w)))
        return frac * self.song.duration

    def _vol_at(self, x):
        v = self._vol_rect
        if v.w <= 0:
            return self.volume
        frac = max(0.0, min(1.0, (x - v.x) / float(v.w)))
        return int(round(frac * 100.0))

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            if self._scrubbing and self.song:
                self._scrub_t = self._seek_time_at(pos[0]) if pos else self._scrub_t
                self.redraw()
                return True
            if self._vol_drag and pos:
                self.set_volume_value(self._vol_at(pos[0]))
                return True
            bh = bool(pos and self._bar_rect.inflate(0, 14).collidepoint(pos))
            if bh != self._bar_hover:
                self._bar_hover = bh
                self.redraw()
                return True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos:
            if self.song and self.song.duration > 0 and self._bar_rect.inflate(0, 16).collidepoint(pos):
                self._scrubbing = True
                self._scrub_t = self._seek_time_at(pos[0])
                self.redraw()
                return True
            if self._vol_icon_rect.collidepoint(pos):
                self.toggle_mute()
                return True
            if self._vol_rect.inflate(0, 16).collidepoint(pos):
                self._vol_drag = True
                self.set_volume_value(self._vol_at(pos[0]))
                return True

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self._scrubbing:
                self._scrubbing = False
                if self.song and self.song.duration > 0:
                    t = self._seek_time_at(pos[0]) if pos else self._scrub_t
                    self.song.seek(t)
                self.redraw()
                return True
            if self._vol_drag:
                self._vol_drag = False
                return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_SPACE:
                self.toggle()
                return True
            if k in (pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP, pygame.K_PAGEDOWN) and self.files:
                step = {pygame.K_UP: -1, pygame.K_DOWN: 1,
                        pygame.K_PAGEUP: -self.list.rows(), pygame.K_PAGEDOWN: self.list.rows()}[k]
                cur = self.list.selected if self.list.selected >= 0 else 0
                self.list.selected = max(0, min(len(self.files) - 1, cur + step))
                self.list.ensure_visible(self.list.selected)
                self.redraw()
                return True
            if k == pygame.K_RETURN and self.files:
                sel = self.list.selected if self.list.selected >= 0 else 0
                self.play_index(sel)
                return True
            if k == pygame.K_LEFT:
                if ui.ctrl(ev) or not (self.song and self.song.duration > 0):
                    self.previous()
                else:
                    self.song.seek(max(0.0, self.song.clock() - 5.0))
                    self.redraw()
                return True
            if k == pygame.K_RIGHT:
                if ui.ctrl(ev) or not (self.song and self.song.duration > 0):
                    self.next()
                else:
                    self.song.seek(min(self.song.duration, self.song.clock() + 5.0))
                    self.redraw()
                return True
            if k == pygame.K_s:
                self.flip_shuffle()
                return True
            if k == pygame.K_r:
                self.flip_repeat()
                return True
            if k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                self.set_volume(5)
                return True
            if k in (pygame.K_MINUS, pygame.K_KP_MINUS):
                self.set_volume(-5)
                return True

        return self.form.event(ev, pos)

    # ---- drawing ----
    def _get_bg(self, w, h):
        mode = getattr(T, "mode", "claro")
        key = (w, h, mode, T.ACCENT)
        if self._bg_cache is not None and self._bg_key == key:
            return self._bg_cache
        surf = pygame.Surface((w, h))
        surf.fill(T.WIN_BG)
        if not glass.is_contrast():
            # Subtle ambient Liquid Glass tint behind the floating cards
            dark = glass.is_dark()
            tint = _mix_color(T.WIN_BG, T.ACCENT, 0.16 if dark else 0.10)
            glow = pygame.Surface((w, h), SRCALPHA)
            glow.fill((0, 0, 0, 0))
            cx = int(w * 0.68)
            cy = int(h * 0.28)
            r0 = max(90, min(w, h) // 2)
            pygame.draw.circle(glow, tint + (70 if dark else 90,), (cx, cy), r0)
            pygame.draw.circle(glow, tint + (42 if dark else 55,), (int(w * 0.28), int(h * 0.78)), r0 * 3 // 4)
            surf.blit(glow, (0, 0))
        self._bg_cache = surf
        self._bg_key = key
        return surf

    def _get_art(self, size, song_title):
        mode = getattr(T, "mode", "claro")
        key = (size, song_title, mode, T.ACCENT)
        if self._art_cache is not None and self._art_key == key:
            return self._art_cache

        if self.cover is not None and song_title:
            w, h = self.cover.get_size()
            k = size / max(w, h)
            surf = pygame.Surface((size, size), SRCALPHA)
            surf.fill((0, 0, 0, 0))
            pic = kit.shrunk(self.cover, max(1, int(w * k)), max(1, int(h * k)))
            surf.blit(pic, ((size - pic.get_width()) // 2, (size - pic.get_height()) // 2))
            self._art_cache, self._art_key = surf, key
            return surf

        surf = pygame.Surface((size, size), SRCALPHA)
        surf.fill((0, 0, 0, 0))
        rad = max(10, min(18, size // 8))

        if glass.is_contrast():
            pygame.draw.rect(surf, (0, 0, 0, 255), (0, 0, size, size), 0, rad)
            pygame.draw.rect(surf, (255, 255, 255, 255), (0, 0, size, size), 2, rad)
            pygame.draw.circle(surf, (255, 255, 255, 160), (size // 2, size // 2), max(12, size // 3), 1)
            note_col = (255, 255, 255)
        else:
            if song_title:
                h = 0
                for ch in song_title:
                    h = (h * 33 + ord(ch)) & 0xFFFF
                c1, c2 = _ART_PALETTES[h % len(_ART_PALETTES)]
                c1 = _mix_color(c1, T.ACCENT, 0.28)
            else:
                c1 = _mix_color(T.ACCENT, (64, 96, 176), 0.35)
                c2 = _clamp_color(c1, -42)

            pygame.draw.rect(surf, c2 + (245,), (0, 0, size, size), 0, rad)
            # Upper-left glow + lower-right depth
            inner = pygame.Surface((size, size // 2), SRCALPHA)
            inner.fill((0, 0, 0, 0))
            pygame.draw.rect(inner, c1 + (175,), (0, 0, size, size // 2 + rad), 0, rad)
            surf.blit(inner, (0, 0))

            # Subtle vinyl / glass rings
            cx, cy = size // 2, size // 2 - 4
            pygame.draw.circle(surf, (255, 255, 255, 32), (cx, cy), max(14, size // 3), 1)
            pygame.draw.circle(surf, (255, 255, 255, 44), (cx, cy), max(8, size // 5), 1)

            # Top specular sheen & crisp glass rim
            sheen = pygame.Surface((size, max(8, size // 4)), SRCALPHA)
            sheen.fill((0, 0, 0, 0))
            pygame.draw.rect(sheen, (255, 255, 255, 44), (0, 0, size, size // 4 + rad), 0, rad)
            surf.blit(sheen, (0, 0))
            pygame.draw.rect(surf, (255, 255, 255, 115), (0, 0, size, size), 1, rad)
            note_col = (255, 255, 255)

        note_sz = max(22, min(46, size // 3))
        ui.text(surf, "♪", size // 2, size // 5, note_col, ui.font(note_sz, True), center=True)

        self._art_cache = surf
        self._art_key = key
        return surf

    def draw(self, surf):
        w, h = surf.get_size()
        surf.blit(self._get_bg(w, h), (0, 0))

        dark = glass.is_dark()
        contrast = glass.is_contrast()
        card_alpha = 245 if contrast else (172 if dark else 206)

        # ---- Left library sidebar ----
        sr = self._side_rect
        surf.blit(glass.panel(sr.w, sr.h, 16, card_alpha), sr.topleft)
        ui.text(surf, "Biblioteca", sr.x + 14, sr.y + 12, T.TEXT, ui.font(15, True), sr.w - 80)
        cnt = "%d" % len(self.files)
        f_cnt = ui.font(11, bold=True)
        cw = max(24, ui.width(cnt, f_cnt) + 14)
        ui.box(surf, (sr.right - cw - 12, sr.y + 12, cw, 20), T.SELECT if not contrast else T.BUTTON, T.FIELD_BORDER if contrast else None, 10)
        ui.text(surf, cnt, sr.right - cw // 2 - 12, sr.y + 12 + (20 - f_cnt.get_height()) // 2,
                T.ACCENT if not contrast else T.TEXT, f_cnt, center=True)
        pygame.draw.line(surf, T.DIVIDER, (sr.x + 12, sr.y + 42), (sr.right - 12, sr.y + 42))

        # ---- Right hero card ----
        hr = self._hero_rect
        surf.blit(glass.panel(hr.w, hr.h, 16, card_alpha), hr.topleft)

        s = self.song
        playing = bool(s and s.playing)
        title = s.title if s else ("Elige una canción" if self.files else "Aún no hay música")
        cover = self._cover_rect
        surf.blit(self._get_art(cover.w, s.title if s else ""), cover.topleft)

        # Lightweight animated equalizer bars (ONLY drawn when song.playing is True)
        if playing:
            t = time.ticks_ms() / 180.0
            n_bars = 10
            pad_x = 12
            usable = max(20, cover.w - 2 * pad_x)
            step = max(4, usable // n_bars)
            bw = max(2, step - 3)
            ox = cover.x + (cover.w - (n_bars * step - 3)) // 2
            max_bh = max(14, cover.h // 3)
            by_base = cover.bottom - 12
            bar_col = (255, 255, 255) if not contrast else T.ACCENT
            for k in range(n_bars):
                wave = 0.5 + 0.5 * math.sin(t * (1.0 + 0.12 * (k % 3)) + k * 0.75)
                bh = max(4, int(5 + max_bh * wave))
                pygame.draw.rect(surf, bar_col, (ox + k * step, by_base - bh, bw, bh), 0, min(2, bw // 2))

        # Track metadata
        ix = cover.right + 16
        iw = max(40, hr.right - ix - 14)
        ty = cover.y + 4
        if s:
            status_txt = "REPRODUCIENDO" if playing else "EN PAUSA"
            status_col = T.ACCENT
        else:
            status_txt = "LISTA DE MÚSICA"
            status_col = T.MUTED
        ui.text(surf, status_txt, ix, ty, status_col, ui.font(10, True), iw)
        ui.text(surf, title, ix, ty + 18, T.TEXT, ui.font(18, True), iw)

        folder = ""
        fmt = ""
        if s and 0 <= self.index < len(self.files):
            fpath = self.files[self.index]
            folder = fpath.rsplit("/", 1)[0]
            fmt = fpath.rsplit(".", 1)[-1].upper() if "." in fpath else ""
        if s:
            who = " · ".join([x for x in (s.artist, s.album) if x]) or folder
            sub = who
        elif self.files:
            sub = "1 canción" if len(self.files) == 1 else "%d canciones" % len(self.files)
        else:
            sub = "Copia archivos MP3, M4A o WAV"
        ui.text(surf, sub, ix, ty + 46, T.MUTED, ui.font(12), iw)
        if not s and not self.files:
            ui.text(surf, "en tu carpeta Música o en un USB", ix, ty + 62, T.MUTED, ui.font(12), iw)
        elif fmt:
            ui.text(surf, fmt, ix, ty + 62, T.MUTED, ui.font(10, True), iw)

        if self.shuffle or self.repeat:
            badges_y = ty + 82
            bx = ix
            f_b = ui.font(10, bold=True)
            for flag_on, label in ((self.shuffle, "Aleatorio"), (self.repeat, "Repetir")):
                if flag_on and bx + 64 <= hr.right - 12:
                    bw_p = ui.width(label, f_b) + 14
                    ui.box(surf, (bx, badges_y, bw_p, 19), T.SELECT if not contrast else T.ACCENT, T.ACCENT, 9)
                    ui.text(surf, label, bx + bw_p // 2, badges_y + (19 - f_b.get_height()) // 2,
                            T.ACCENT if not contrast else T.ACCENT_TEXT, f_b, center=True)
                    bx += bw_p + 6

        if getattr(self.sound, "card", None) is None:
            ui.text(surf, "No hay tarjeta de sonido", ix, hr.bottom - 26, T.RED, ui.font(12), iw)

        # ---- Controls card ----
        cr = self._ctrl_rect
        surf.blit(glass.panel(cr.w, cr.h, 16, card_alpha), cr.topleft)

        # Seek / progress bar
        b = self._bar_rect
        pygame.draw.rect(surf, T.BUTTON_HI, b, 0, b.h // 2)
        if s and s.duration > 0:
            pos = self._scrub_t if self._scrubbing else s.clock()
            frac = max(0.0, min(1.0, pos / s.duration))
            done = int(b.w * frac)
            if done > 0:
                pygame.draw.rect(surf, T.ACCENT, (b.x, b.y, max(b.h, done), b.h), 0, b.h // 2)
            knob_r = 7 if (self._scrubbing or self._bar_hover) else 5
            pygame.draw.circle(surf, T.ACCENT, (b.x + done, b.centery), knob_r)
            if not contrast:
                pygame.draw.circle(surf, T.ACCENT_TEXT, (b.x + done, b.centery), max(2, knob_r - 3))
            f_tm = ui.font(11)
            ui.text(surf, _clock(pos), b.x, b.y + 13, T.MUTED, f_tm)
            right = _clock(s.duration)
            ui.text(surf, right, b.right - ui.width(right, f_tm), b.y + 13, T.MUTED, f_tm)
        else:
            f_tm = ui.font(11)
            ui.text(surf, "0:00", b.x, b.y + 13, T.MUTED, f_tm)
            ui.text(surf, "0:00", b.right - ui.width("0:00", f_tm), b.y + 13, T.MUTED, f_tm)

        # Update playlist now-playing indicators & draw widgets
        self.list.playing_index = self.index if s else -1
        self.list.is_playing = playing
        self.form.draw(surf)

        # Volume slider + icon + readout
        _draw_speaker_icon(surf, self._vol_icon_pos[0], self._vol_icon_pos[1], T.MUTED, self.volume)
        vr = self._vol_rect
        pygame.draw.rect(surf, T.BUTTON_HI, vr, 0, vr.h // 2)
        v_done = int(vr.w * (self.volume / 100.0))
        if v_done > 0:
            pygame.draw.rect(surf, T.ACCENT, (vr.x, vr.y, max(vr.h, v_done), vr.h), 0, vr.h // 2)
        pygame.draw.circle(surf, T.ACCENT, (vr.x + v_done, vr.centery), 5 if not self._vol_drag else 6)
        ui.text(surf, "%d%%" % self.volume, self._vol_text_x, self._vol_text_y, T.MUTED, ui.font(11))

        if self.message:
            ui.text(surf, self.message, cr.x + 16, cr.bottom - 20, T.RED, ui.font(11), cr.w - 32)

    def close(self):
        if self.song:
            self.song.close()
        return True
