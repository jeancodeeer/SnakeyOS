# Clock, Stopwatch and Timer in macOS Liquid Glass style.
import math
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App

MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
DAYS_FULL = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]
DAYS_SHORT = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sa", "Do"]

TABS = ("Reloj", "Cronometro", "Temporizador")
TABS_SHORT = ("Reloj", "Crono", "Temp.")
PRESETS = (
    ("1m", 60000),
    ("3m", 180000),
    ("5m", 300000),
    ("10m", 600000),
)
MAX_TIMER_MS = (99 * 60 + 59) * 1000


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _toast(msg):
    try:
        ui.toast(msg)
    except Exception:
        pass


def _fmt_sw(ms):
    ms = max(0, int(ms))
    cs = (ms // 10) % 100
    tot_s = ms // 1000
    s = tot_s % 60
    m = (tot_s // 60) % 60
    h = tot_s // 3600
    if h > 0:
        return "%d:%02d:%02d.%02d" % (h, m, s, cs)
    return "%02d:%02d.%02d" % (m, s, cs)


def _fmt_tm(ms):
    ms = max(0, int(ms))
    tot_s = (ms + 999) // 1000 if ms > 0 else 0
    s = tot_s % 60
    m = (tot_s // 60) % 60
    h = tot_s // 3600
    if h > 0:
        return "%d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


def _arc_points(cx, cy, r, frac, steps=56):
    """Build polyline points from 12 o'clock clockwise for `frac` in [0, 1]."""
    if frac <= 0.0:
        return []
    if frac > 1.0:
        frac = 1.0
    n = max(2, int(steps * frac + 0.5))
    pts = []
    span = math.pi * 2.0 * frac
    for i in range(n + 1):
        a = -math.pi * 0.5 + span * (i / n)
        pts.append((cx + int(round(math.cos(a) * r)), cy + int(round(math.sin(a) * r))))
    return pts


class Clock(App):
    title = "Reloj"
    size = (560, 370)
    resizable = True

    def __init__(self, win):
        App.__init__(self, win)
        self.tab = 0
        self._fonts = {}
        self._font_sig = None

        # Cached analog dial surfaces keyed by (radius, mode)
        self._dial_cache = {}
        self._dial_sig = None
        self.dial_surf = None

        # Clock state
        self._last_clock = None
        self.use_24h = True
        try:
            from pyos import settings
            if settings.get("reloj_24h") is False:
                self.use_24h = False
        except Exception:
            pass
        self._fmt_pill_rect = pygame.Rect(0, 0, 0, 0)

        # Stopwatch state
        self.sw_start = None
        self.sw_total = 0
        self._sw_last_lap = 0
        self._last_sw_draw = None
        self.laps = []             # [(lap_num, split_ms, total_ms)] newest first
        self.lap_scroll = 0

        # Timer state
        self.tm_duration_ms = 5 * 60 * 1000
        self.tm_remaining_ms = self.tm_duration_ms
        self.tm_running = False
        self.tm_last_tick = None
        self.tm_finished = False
        self._last_tm_draw = None

        # Widgets
        self.form = ui.Form()
        self.tab_btns = [
            self.form.add(ui.Button((0, 0, 90, 24), name, lambda i=i: self.set_tab(i)))
            for i, name in enumerate(TABS)
        ]

        # Stopwatch buttons
        self.sw_btn_toggle = self.form.add(ui.Button((0, 0, 100, 30), "Iniciar", self.sw_toggle, primary=True))
        self.sw_btn_lap = self.form.add(ui.Button((0, 0, 100, 30), "Vuelta", self.sw_lap))
        self.sw_btn_reset = self.form.add(ui.Button((0, 0, 100, 30), "Reiniciar", self.sw_reset))

        # Timer buttons
        self.tm_preset_btns = [
            self.form.add(ui.Button((0, 0, 64, 26), lbl, lambda ms=ms: self.tm_preset(ms)))
            for lbl, ms in PRESETS
        ]
        self.tm_adj_btns = [
            self.form.add(ui.Button((0, 0, 56, 26), "-1m", lambda: self.tm_adjust(-60000))),
            self.form.add(ui.Button((0, 0, 56, 26), "-10s", lambda: self.tm_adjust(-10000))),
            self.form.add(ui.Button((0, 0, 56, 26), "+10s", lambda: self.tm_adjust(10000))),
            self.form.add(ui.Button((0, 0, 56, 26), "+1m", lambda: self.tm_adjust(60000))),
        ]
        self.tm_btn_toggle = self.form.add(ui.Button((0, 0, 120, 30), "Iniciar", self.tm_toggle, primary=True))
        self.tm_btn_reset = self.form.add(ui.Button((0, 0, 120, 30), "Reiniciar", self.tm_reset))

        # Layout rects
        self._seg_rect = pygame.Rect(0, 0, 200, 30)
        self._dial_center = (130, 200)
        self._dial_r = 96
        self._clock_card = pygame.Rect(0, 0, 200, 200)
        self._sw_card = pygame.Rect(0, 0, 200, 120)
        self._lap_card = pygame.Rect(0, 0, 200, 140)
        self._tm_card = pygame.Rect(0, 0, 200, 180)
        self._tm_ring_center = (280, 180)
        self._tm_ring_r = 72
        self._tm_use_ring = True

        w = getattr(win, "w", self.size[0])
        h = getattr(win, "h", self.size[1])
        self._layout(w, h)
        self.set_tab(0)

    def _f(self, size, bold=False, mono=False):
        sc = getattr(ui, "SCALE", 1.0)
        if sc != self._font_sig:
            self._fonts.clear()
            self._dial_cache.clear()
            self._font_sig = sc
        key = (size, bold, mono)
        f = self._fonts.get(key)
        if f is None:
            f = ui.font(size, bold=bold, mono=mono)
            self._fonts[key] = f
        return f

    def _layout(self, w, h):
        w = max(240, int(w))
        h = max(180, int(h))

        # Header segmented control
        gap = 4
        max_seg = max(180, w - 24)
        seg_w = min(380, max_seg)
        bw = max(54, (seg_w - 6 - gap * 2) // 3)
        seg_w = bw * 3 + gap * 2 + 6
        sx = (w - seg_w) // 2
        self._seg_rect = pygame.Rect(sx, 8, seg_w, 30)
        labels = TABS if bw >= 98 else TABS_SHORT
        for i, btn in enumerate(self.tab_btns):
            btn.label = labels[i]
            btn.rect = pygame.Rect(sx + 3 + i * (bw + gap), 11, bw, 24)

        pad = 16 if w >= 400 else 10
        top = 56
        cw = max(180, w - pad * 2)
        ch = max(100, h - top - pad)

        # Tab 0: Reloj
        if w >= 420 and ch >= 150:
            dial_zone = min(int(cw * 0.45), ch + 14)
            self._dial_r = max(40, min((dial_zone - 12) // 2, (ch - 12) // 2, 134))
            self._dial_center = (pad + dial_zone // 2, top + ch // 2)
            cx0 = pad + dial_zone + 12
            self._clock_card = pygame.Rect(cx0, top + 4, max(120, w - pad - cx0), max(80, ch - 8))
        elif ch >= 230:
            self._dial_r = max(36, min(cw // 2 - 16, int(ch * 0.44) // 2, 92))
            self._dial_center = (w // 2, top + self._dial_r + 6)
            cy0 = top + self._dial_r * 2 + 16
            self._clock_card = pygame.Rect(pad, cy0, cw, max(72, h - pad - cy0))
        else:
            dial_zone = max(84, int(cw * 0.40))
            self._dial_r = max(30, min((dial_zone - 8) // 2, (ch - 8) // 2, 80))
            self._dial_center = (pad + dial_zone // 2, top + ch // 2)
            cx0 = pad + dial_zone + 10
            self._clock_card = pygame.Rect(cx0, top + 2, max(100, w - pad - cx0), max(72, ch - 4))

        # Tab 1: Cronometro
        hero_h = min(132, max(86, int(ch * 0.44)))
        self._sw_card = pygame.Rect(pad, top, cw, hero_h)
        btn_y = self._sw_card.bottom - 38
        btn_gap = 10 if cw >= 320 else 6
        sbw = min(122, max(64, (cw - 24 - btn_gap * 2) // 3))
        total_bw = sbw * 3 + btn_gap * 2
        bx0 = (w - total_bw) // 2
        self.sw_btn_toggle.rect = pygame.Rect(bx0, btn_y, sbw, 28)
        self.sw_btn_lap.rect = pygame.Rect(bx0 + sbw + btn_gap, btn_y, sbw, 28)
        self.sw_btn_reset.rect = pygame.Rect(bx0 + (sbw + btn_gap) * 2, btn_y, sbw, 28)

        lap_y = self._sw_card.bottom + 10
        self._lap_card = pygame.Rect(pad, lap_y, cw, max(48, h - pad - lap_y))

        # Tab 2: Temporizador
        pgap = 8 if cw >= 320 else 4
        pw = min(78, max(44, (cw - pgap * 3) // 4))
        ptot = pw * 4 + pgap * 3
        px0 = (w - ptot) // 2
        for i, btn in enumerate(self.tm_preset_btns):
            btn.rect = pygame.Rect(px0 + i * (pw + pgap), top, pw, 26)

        act_h = 30
        act_y = h - pad - act_h
        abw = min(134, max(80, (cw - 12) // 2))
        ax0 = (w - (abw * 2 + 12)) // 2
        self.tm_btn_toggle.rect = pygame.Rect(ax0, act_y, abw, act_h)
        self.tm_btn_reset.rect = pygame.Rect(ax0 + abw + 12, act_y, abw, act_h)

        card_top = top + 34
        avail_h = max(72, act_y - 10 - card_top)
        if cw >= 360 and avail_h >= 136:
            self._tm_use_ring = True
            self._tm_card = pygame.Rect(pad, card_top, cw, avail_h)
            max_r_w = (cw - 170) // 2
            max_r_h = (avail_h - 20) // 2
            self._tm_ring_r = max(44, min(88, max_r_w, max_r_h))
            self._tm_ring_center = (self._tm_card.centerx, self._tm_card.centery)
            adj_w = min(64, max(46, (self._tm_ring_center[0] - self._tm_ring_r - self._tm_card.x - 16)))
            lx = self._tm_ring_center[0] - self._tm_ring_r - 16 - adj_w
            rx = self._tm_ring_center[0] + self._tm_ring_r + 16
            ly0 = self._tm_ring_center[1] - 32
            ly1 = self._tm_ring_center[1] + 4
            self.tm_adj_btns[0].rect = pygame.Rect(lx, ly0, adj_w, 28)
            self.tm_adj_btns[1].rect = pygame.Rect(lx, ly1, adj_w, 28)
            self.tm_adj_btns[2].rect = pygame.Rect(rx, ly1, adj_w, 28)
            self.tm_adj_btns[3].rect = pygame.Rect(rx, ly0, adj_w, 28)
        else:
            self._tm_use_ring = False
            adj_y = act_y - 34
            self._tm_card = pygame.Rect(pad, card_top, cw, max(54, adj_y - 8 - card_top))
            self._tm_ring_center = self._tm_card.center
            self._tm_ring_r = 0
            agap = 6
            aw = min(68, max(42, (cw - agap * 3) // 4))
            ax_start = (w - (aw * 4 + agap * 3)) // 2
            for i, btn in enumerate(self.tm_adj_btns):
                btn.rect = pygame.Rect(ax_start + i * (aw + agap), adj_y, aw, 26)

    def resized(self, w, h):
        self._layout(w, h)

    def set_tab(self, i):
        i = max(0, min(len(TABS) - 1, int(i)))
        self.tab = i
        for idx, btn in enumerate(self.tab_btns):
            btn.primary = (idx == i)
        for btn in (self.sw_btn_toggle, self.sw_btn_lap, self.sw_btn_reset):
            btn.visible = (i == 1)
        for btn in self.tm_preset_btns + self.tm_adj_btns + [self.tm_btn_toggle, self.tm_btn_reset]:
            btn.visible = (i == 2)
        if i == 0:
            self._last_clock = None
        self.redraw()

    # ---- Stopwatch actions ----
    def _sw_elapsed(self, now=None):
        if self.sw_start is None:
            return self.sw_total
        now = time.ticks_ms() if now is None else now
        return self.sw_total + max(0, time.ticks_diff(now, self.sw_start))

    def sw_toggle(self):
        now = time.ticks_ms()
        if self.sw_start is None:
            self.sw_start = now
            self._last_sw_draw = None
        else:
            self.sw_total += max(0, time.ticks_diff(now, self.sw_start))
            self.sw_start = None
        self.redraw()

    def sw_lap(self):
        total = self._sw_elapsed()
        if self.sw_start is None and total == 0:
            return
        split = max(0, total - self._sw_last_lap)
        self._sw_last_lap = total
        self.laps.insert(0, (len(self.laps) + 1, split, total))
        self.lap_scroll = 0
        self.redraw()

    def sw_reset(self):
        self.sw_start = None
        self.sw_total = 0
        self._sw_last_lap = 0
        self._last_sw_draw = None
        self.laps = []
        self.lap_scroll = 0
        self.redraw()

    # Backwards-compatible aliases
    def toggle(self):
        if self.tab == 2:
            self.tm_toggle()
        else:
            self.sw_toggle()

    def reset(self):
        if self.tab == 2:
            self.tm_reset()
        else:
            self.sw_reset()

    # ---- Timer actions ----
    def tm_preset(self, ms):
        self.tm_running = False
        self.tm_finished = False
        self.tm_last_tick = None
        self.tm_duration_ms = max(1000, min(MAX_TIMER_MS, int(ms)))
        self.tm_remaining_ms = self.tm_duration_ms
        self.redraw()

    def tm_adjust(self, delta_ms):
        self.tm_finished = False
        rem = max(0, min(MAX_TIMER_MS, self.tm_remaining_ms + int(delta_ms)))
        self.tm_remaining_ms = rem
        if not self.tm_running:
            self.tm_duration_ms = max(1000, rem) if rem > 0 else self.tm_duration_ms
        elif rem > self.tm_duration_ms:
            self.tm_duration_ms = rem
        if rem == 0 and self.tm_running:
            self.tm_running = False
            self.tm_finished = True
        self.redraw()

    def tm_toggle(self):
        if self.tm_running:
            now = time.ticks_ms()
            if self.tm_last_tick is not None:
                dt = max(0, time.ticks_diff(now, self.tm_last_tick))
                self.tm_remaining_ms = max(0, self.tm_remaining_ms - dt)
            self.tm_running = False
            self.tm_last_tick = None
        else:
            if self.tm_remaining_ms <= 0:
                self.tm_remaining_ms = self.tm_duration_ms if self.tm_duration_ms > 0 else 60000
            self.tm_finished = False
            self.tm_running = True
            self.tm_last_tick = time.ticks_ms()
            self._last_tm_draw = None
        self.redraw()

    def tm_reset(self):
        self.tm_running = False
        self.tm_finished = False
        self.tm_last_tick = None
        self._last_tm_draw = None
        self.tm_remaining_ms = self.tm_duration_ms
        self.redraw()

    def _notify_timer_done(self):
        _sfx("notify")
        _toast("Temporizador finalizado")

    # ---- Tick ----
    def tick(self, now):
        dirty = False

        if self.tm_running:
            if self.tm_last_tick is None:
                self.tm_last_tick = now
            else:
                dt = max(0, time.ticks_diff(now, self.tm_last_tick))
                self.tm_last_tick = now
                if dt > 0:
                    prev_s = (self.tm_remaining_ms + 999) // 1000
                    self.tm_remaining_ms = max(0, self.tm_remaining_ms - dt)
                    new_s = (self.tm_remaining_ms + 999) // 1000
                    if self.tm_remaining_ms <= 0:
                        self.tm_remaining_ms = 0
                        self.tm_running = False
                        self.tm_finished = True
                        self.tm_last_tick = None
                        self._notify_timer_done()
                        dirty = True
                    elif self.tab == 2:
                        if new_s != prev_s or self._last_tm_draw is None or time.ticks_diff(now, self._last_tm_draw) >= 50:
                            self._last_tm_draw = now
                            dirty = True

        if self.tab == 0:
            t = time.localtime()[:6]
            if t != self._last_clock:
                self._last_clock = t
                dirty = True
            return dirty

        if self.tab == 1:
            if self.sw_start is not None:
                if self._last_sw_draw is None or time.ticks_diff(now, self._last_sw_draw) >= 33:
                    self._last_sw_draw = now
                    dirty = True
            return dirty

        return dirty

    # ---- Cached Analog Clock Dial ----
    def _get_dial(self, r, mode):
        sig = (mode, tuple(T.ACCENT), getattr(ui, "SCALE", 1.0))
        if sig != self._dial_sig:
            self._dial_cache.clear()
            self._dial_sig = sig

        key = (r, mode)
        cached = self._dial_cache.get(key)
        if cached is not None:
            self.dial_surf = cached
            return cached

        if len(self._dial_cache) >= 8:
            self._dial_cache.clear()

        d = r * 2 + 12
        cx = cy = d // 2
        surf = pygame.Surface((d, d), SRCALPHA)
        surf.fill((0, 0, 0, 0))

        if mode == "contraste":
            bezel_outer = (255, 255, 255)
            face_col = (0, 0, 0)
            inner_ring = (255, 255, 255)
            major_col = (255, 255, 255)
            minor_col = (200, 200, 200)
            num_col = (255, 255, 255)
        elif mode == "oscuro":
            bezel_outer = (74, 80, 98)
            face_col = (34, 38, 48)
            inner_ring = (50, 56, 70)
            major_col = (232, 236, 244)
            minor_col = (104, 112, 130)
            num_col = (224, 228, 238)
        else:
            bezel_outer = (202, 210, 224)
            face_col = (255, 255, 255)
            inner_ring = (234, 238, 246)
            major_col = (26, 30, 38)
            minor_col = (166, 174, 190)
            num_col = (34, 38, 46)

        # Soft outer shadow ring in non-contrast modes
        if mode != "contraste":
            sh_col = (0, 0, 0, 48 if mode == "oscuro" else 28)
            pygame.draw.circle(surf, sh_col, (cx, cy + 2), r + 3)

        # Outer bezel and crisp clock face
        pygame.draw.circle(surf, bezel_outer, (cx, cy), r + 2)
        pygame.draw.circle(surf, face_col, (cx, cy), r)
        if mode == "contraste":
            pygame.draw.circle(surf, bezel_outer, (cx, cy), r, 2)
        else:
            pygame.draw.circle(surf, inner_ring, (cx, cy), max(6, r - 2), 1)

        # Minute & hour tick marks
        for i in range(60):
            a = math.pi * 2.0 * i / 60.0
            sa = math.sin(a)
            ca = math.cos(a)
            is_hour = (i % 5 == 0)
            if not is_hour and r < 52:
                continue
            outer_r = r - 5
            inner_r = r - (12 if r >= 72 else 9) if is_hour else r - 8
            col = major_col if is_hour else minor_col
            w_line = 2 if is_hour else 1
            p1 = (cx + int(round(sa * inner_r)), cy - int(round(ca * inner_r)))
            p2 = (cx + int(round(sa * outer_r)), cy - int(round(ca * outer_r)))
            pygame.draw.line(surf, col, p1, p2, w_line)

        # Numerals (all 12 when dial is large, cardinals when compact)
        if r >= 48:
            f_num = self._f(max(10, min(14, r // 7)), bold=True)
            num_r = r - (22 if r >= 80 else 17)
            hours_to_draw = range(1, 13) if r >= 78 else (12, 3, 6, 9)
            for hr in hours_to_draw:
                a = math.pi * 2.0 * hr / 12.0
                img = ui.render(str(hr), num_col, f_num)
                nx = cx + int(round(math.sin(a) * num_r)) - img.get_width() // 2
                ny = cy - int(round(math.cos(a) * num_r)) - img.get_height() // 2
                surf.blit(img, (nx, ny))

        self._dial_cache[key] = surf
        self.dial_surf = surf
        return surf

    # ---- Drawing ----
    def _draw_header(self, surf, w):
        surf.blit(glass.panel(w, 46, radius=0, alpha=165), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, 45), (w, 45))
        ui.box(surf, self._seg_rect, T.BUTTON, T.FIELD_BORDER, 11)

    def _draw_clock_tab(self, surf, mode):
        lt = time.localtime()
        y, mo, d, hh, mm, ss = lt[:6]
        wd = lt[6] % 7 if len(lt) > 6 else 0
        yd = lt[7] if len(lt) > 7 else 1

        # 1. Blit cached dial and draw only the 3 hands on top
        dial = self._get_dial(self._dial_r, mode)
        cx, cy = self._dial_center
        surf.blit(dial, (cx - dial.get_width() // 2, cy - dial.get_height() // 2))

        r = self._dial_r
        sec_col = (255, 255, 0) if mode == "contraste" else T.RED
        hand_col = T.TEXT
        hands = (
            (((hh % 12) + mm / 60.0 + ss / 3600.0) / 12.0, int(r * 0.52), -int(r * 0.12), max(3, r // 24), hand_col),
            ((mm + ss / 60.0) / 60.0, int(r * 0.74), -int(r * 0.14), max(2, r // 34), hand_col),
            (ss / 60.0, int(r * 0.82), -int(r * 0.20), 1, sec_col),
        )
        for val, tip_len, tail_len, width, col in hands:
            a = math.pi * 2.0 * val
            sa = math.sin(a)
            ca = math.cos(a)
            p1 = (cx + int(round(sa * tail_len)), cy - int(round(ca * tail_len)))
            p2 = (cx + int(round(sa * tip_len)), cy - int(round(ca * tip_len)))
            pygame.draw.line(surf, col, p1, p2, width)

        pygame.draw.circle(surf, hand_col, (cx, cy), max(3, r // 22))
        pygame.draw.circle(surf, sec_col, (cx, cy), max(2, r // 38))

        # 2. Liquid Glass Digital Clock & Date Card
        card = self._clock_card
        surf.blit(glass.panel(card.w, card.h, radius=16, alpha=185), card.topleft)
        px = card.x + 16
        inner_w = max(40, card.w - 32)

        # Top badges: Hora local + 24h/12h toggle pill
        f_badge = self._f(11, bold=True)
        pill_w = 40
        pill_h = 20
        pill_r = pygame.Rect(card.right - 14 - pill_w, card.y + 12, pill_w, pill_h)
        self._fmt_pill_rect = pill_r
        ui.box(surf, pill_r, T.BUTTON, T.FIELD_BORDER, 8)
        ui.text(surf, "24h" if self.use_24h else "12h", pill_r.centerx,
                pill_r.y + (pill_h - f_badge.get_height()) // 2, T.TEXT, f_badge, center=True)

        if card.w >= 170:
            pygame.draw.circle(surf, T.ACCENT, (px + 4, card.y + 22), 3)
            ui.text(surf, "Hora local", px + 12, card.y + 15, T.MUTED, f_badge, max_w=inner_w - pill_w - 16)

        # Digital time readout (auto-sized to fit card width)
        if self.use_24h:
            time_str = "%02d:%02d:%02d" % (hh, mm, ss)
            ampm = ""
        else:
            h12 = (hh % 12) or 12
            time_str = "%d:%02d:%02d" % (h12, mm, ss)
            ampm = "p. m." if hh >= 12 else "a. m."

        dig_sz = 40 if card.w >= 240 else (30 if card.w >= 170 else 22)
        f_dig = self._f(dig_sz, bold=True, mono=True)
        while dig_sz > 16 and ui.width(time_str, f_dig) > inner_w:
            dig_sz -= 4
            f_dig = self._f(dig_sz, bold=True, mono=True)

        dig_y = card.y + (48 if card.h >= 180 else 36)
        ui.text(surf, time_str, card.centerx, dig_y, T.TEXT, f_dig, center=True)

        cur_y = dig_y + f_dig.get_height() + 4
        if ampm:
            f_ap = self._f(12, bold=True)
            ui.text(surf, ampm, card.centerx, cur_y, T.ACCENT, f_ap, center=True)
            cur_y += f_ap.get_height() + 4

        # Date text
        mo_name = MONTHS[max(0, min(11, mo - 1))]
        wd_name = DAYS_FULL[wd]
        f_day = self._f(14 if card.w >= 210 else 12, bold=True)
        f_sub = self._f(12 if card.w >= 210 else 11)
        if card.h >= 165:
            ui.text(surf, wd_name, card.centerx, cur_y + 2, T.TEXT, f_day, max_w=inner_w, center=True)
            cur_y += f_day.get_height() + 4
            date_str = "%d de %s de %d" % (d, mo_name, y)
            ui.text(surf, date_str, card.centerx, cur_y, T.MUTED, f_sub, max_w=inner_w, center=True)
            cur_y += f_sub.get_height() + 8
        else:
            date_str = "%s, %d %s %d" % (wd_name[:3], d, mo_name[:3], y)
            ui.text(surf, date_str, card.centerx, cur_y + 2, T.MUTED, f_sub, max_w=inner_w, center=True)
            cur_y += f_sub.get_height() + 6

        # Week strip inside card when enough height remains
        strip_h = 34
        if card.bottom - cur_y >= strip_h + 16 and card.w >= 170:
            strip_y = card.bottom - strip_h - 14
            strip_r = pygame.Rect(px, strip_y, inner_w, strip_h)
            ui.box(surf, strip_r, T.FIELD, T.FIELD_BORDER, 10)
            col_w = inner_w / 7.0
            f_wk = self._f(11, bold=True)
            for idx, name in enumerate(DAYS_SHORT):
                cx_day = int(px + col_w * (idx + 0.5))
                if idx == wd:
                    pill = pygame.Rect(cx_day - 12, strip_y + 5, 24, strip_h - 10)
                    ui.box(surf, pill, T.ACCENT, None, 7)
                    t_col = T.ACCENT_TEXT
                else:
                    t_col = T.MUTED
                ui.text(surf, name, cx_day, strip_y + (strip_h - f_wk.get_height()) // 2, t_col, f_wk, center=True)

            if strip_y - cur_y >= 22:
                f_info = self._f(11)
                week_num = max(1, (yd - 1) // 7 + 1)
                ui.text(surf, "Semana %d · Dia %d" % (week_num, yd), card.centerx,
                        (cur_y + strip_y - f_info.get_height()) // 2, T.MUTED, f_info,
                        max_w=inner_w, center=True)

    def _draw_stopwatch_tab(self, surf):
        elapsed = self._sw_elapsed()
        running = self.sw_start is not None

        # Update dynamic button labels
        if running:
            self.sw_btn_toggle.label = "Pausar"
        elif elapsed > 0:
            self.sw_btn_toggle.label = "Reanudar"
        else:
            self.sw_btn_toggle.label = "Iniciar"

        # Hero card
        sc = self._sw_card
        surf.blit(glass.panel(sc.w, sc.h, radius=16, alpha=185), sc.topleft)

        f_st = self._f(11, bold=True)
        if running:
            st_txt, st_col = "En marcha", T.GREEN
        elif elapsed > 0:
            st_txt, st_col = "En pausa", T.YELLOW
        else:
            st_txt, st_col = "Listo · Espacio para iniciar", T.MUTED

        if sc.h >= 104:
            st_w = ui.width(st_txt, f_st) + 14
            st_x = sc.centerx - st_w // 2
            pygame.draw.circle(surf, st_col, (st_x + 4, sc.y + 15), 3)
            ui.text(surf, st_txt, st_x + 12, sc.y + 8, T.MUTED, f_st)
            dig_y = sc.y + 28
        else:
            dig_y = sc.y + 12

        disp = _fmt_sw(elapsed)
        sz = 38 if sc.w >= 340 else 28
        f_dig = self._f(sz, bold=True, mono=True)
        while sz > 18 and ui.width(disp, f_dig) > sc.w - 28:
            sz -= 4
            f_dig = self._f(sz, bold=True, mono=True)
        ui.text(surf, disp, sc.centerx, dig_y, T.TEXT, f_dig, center=True)

        # Lap list card
        lc = self._lap_card
        if lc.h < 40:
            return
        surf.blit(glass.panel(lc.w, lc.h, radius=16, alpha=175), lc.topleft)

        f_hdr = self._f(11, bold=True)
        f_row = self._f(12, mono=True)
        f_num = self._f(12, bold=True)
        pad_x = lc.x + 16
        right_x = lc.right - 18
        mid_x = lc.x + int(lc.w * 0.52)

        hdr_y = lc.y + 9
        ui.text(surf, "Vuelta", pad_x, hdr_y, T.MUTED, f_hdr)
        mid_lbl = "Parcial"
        ui.text(surf, mid_lbl, mid_x - ui.width(mid_lbl, f_hdr) // 2, hdr_y, T.MUTED, f_hdr)
        tot_lbl = "Total"
        ui.text(surf, tot_lbl, right_x - ui.width(tot_lbl, f_hdr), hdr_y, T.MUTED, f_hdr)
        pygame.draw.line(surf, T.DIVIDER, (lc.x + 12, lc.y + 28), (lc.right - 12, lc.y + 28))

        body_top = lc.y + 32
        body_h = max(0, lc.bottom - 8 - body_top)
        row_h = 24
        vis = max(1, body_h // row_h)

        if not self.laps:
            f_empty = self._f(12)
            ui.text(surf, "Pulsa Vuelta (L) para registrar parciales", lc.centerx,
                    body_top + max(4, (body_h - f_empty.get_height()) // 2),
                    T.MUTED, f_empty, max_w=lc.w - 24, center=True)
            return

        # Identify fastest and slowest split when >= 2 laps
        best_split = worst_split = None
        if len(self.laps) >= 2:
            splits = [sp for _, sp, _ in self.laps]
            lo, hi = min(splits), max(splits)
            if lo != hi:
                best_split, worst_split = lo, hi

        max_top = max(0, len(self.laps) - vis)
        if self.lap_scroll > max_top:
            self.lap_scroll = max_top

        for i in range(vis):
            idx = self.lap_scroll + i
            if idx >= len(self.laps):
                break
            lap_num, split_ms, tot_ms = self.laps[idx]
            ry = body_top + i * row_h
            if ry + row_h > lc.bottom - 4:
                break
            if i > 0:
                pygame.draw.line(surf, T.DIVIDER, (lc.x + 14, ry), (lc.right - 14, ry))

            col_row = T.TEXT
            tag = ""
            if split_ms == best_split:
                col_row = T.GREEN
                tag = " (Mejor)"
            elif split_ms == worst_split:
                col_row = T.RED
                tag = " (Lenta)"

            lbl_num = "#%d%s" % (lap_num, tag if lc.w >= 360 else "")
            ty = ry + (row_h - f_row.get_height()) // 2
            ui.text(surf, lbl_num, pad_x, ry + (row_h - f_num.get_height()) // 2, col_row, f_num)
            sp_str = "+" + _fmt_sw(split_ms)
            ui.text(surf, sp_str, mid_x - ui.width(sp_str, f_row) // 2, ty, col_row, f_row)
            tot_str = _fmt_sw(tot_ms)
            ui.text(surf, tot_str, right_x - ui.width(tot_str, f_row), ty, T.TEXT, f_row)

        if len(self.laps) > vis and body_h >= 24:
            track_h = body_h - 4
            th = max(16, track_h * vis // len(self.laps))
            ty = body_top + 2 + (track_h - th) * self.lap_scroll // max(1, len(self.laps) - vis)
            pygame.draw.rect(surf, T.MUTED, (lc.right - 8, ty, 3, th), 0, 2)

    def _draw_timer_tab(self, surf, mode):
        # Highlight matching preset
        for idx, (_, p_ms) in enumerate(PRESETS):
            self.tm_preset_btns[idx].primary = (
                not self.tm_running and not self.tm_finished and self.tm_remaining_ms == p_ms
            )

        if self.tm_running:
            self.tm_btn_toggle.label = "Pausar"
        elif self.tm_remaining_ms > 0 and self.tm_remaining_ms < self.tm_duration_ms:
            self.tm_btn_toggle.label = "Reanudar"
        else:
            self.tm_btn_toggle.label = "Iniciar"

        tc = self._tm_card
        surf.blit(glass.panel(tc.w, tc.h, radius=16, alpha=185), tc.topleft)

        frac = (self.tm_remaining_ms / float(self.tm_duration_ms)) if self.tm_duration_ms > 0 else 0.0
        frac = max(0.0, min(1.0, frac))

        if self.tm_finished:
            ring_col = T.GREEN
            status_txt = "Finalizado"
        elif self.tm_running and self.tm_remaining_ms <= 10000:
            ring_col = T.RED
            status_txt = "Ultimos segundos"
        elif self.tm_running:
            ring_col = T.ACCENT
            status_txt = "En curso"
        elif self.tm_remaining_ms < self.tm_duration_ms:
            ring_col = T.YELLOW
            status_txt = "En pausa"
        else:
            ring_col = T.ACCENT
            status_txt = "Listo"

        disp = _fmt_tm(self.tm_remaining_ms)
        track_col = (64, 64, 64) if mode == "contraste" else T.DIVIDER

        if self._tm_use_ring:
            cx, cy = self._tm_ring_center
            r = self._tm_ring_r
            pygame.draw.circle(surf, track_col, (cx, cy), r, 4)
            pts = _arc_points(cx, cy, r, frac)
            if len(pts) >= 2:
                pygame.draw.lines(surf, ring_col, False, pts, 5)
                pygame.draw.circle(surf, ring_col, pts[0], 3)
                pygame.draw.circle(surf, ring_col, pts[-1], 4)

            sz = 32 if r >= 64 else 24
            f_tm = self._f(sz, bold=True, mono=True)
            while sz > 16 and ui.width(disp, f_tm) > r * 2 - 20:
                sz -= 4
                f_tm = self._f(sz, bold=True, mono=True)
            ui.text(surf, disp, cx, cy - f_tm.get_height() // 2 - 7, T.TEXT, f_tm, center=True)

            f_st = self._f(11, bold=True)
            ui.text(surf, status_txt, cx, cy + f_tm.get_height() // 2 - 2,
                    ring_col if self.tm_finished else T.MUTED, f_st, max_w=r * 2 - 16, center=True)
        else:
            # Compact horizontal Liquid Glass progress bar layout
            f_tm = self._f(28 if tc.w >= 260 else 22, bold=True, mono=True)
            f_st = self._f(11, bold=True)
            ty = tc.y + max(6, (tc.h - f_tm.get_height() - 22) // 2)
            ui.text(surf, disp, tc.centerx, ty, T.TEXT, f_tm, center=True)
            bar_w = max(80, tc.w - 36)
            bar_x = tc.x + 18
            bar_y = ty + f_tm.get_height() + 6
            pygame.draw.rect(surf, track_col, (bar_x, bar_y, bar_w, 6), 0, 3)
            fill_w = int(bar_w * frac)
            if fill_w > 0:
                pygame.draw.rect(surf, ring_col, (bar_x, bar_y, max(6, fill_w), 6), 0, 3)
            if tc.h >= 82:
                ui.text(surf, status_txt, tc.centerx, bar_y + 10,
                        ring_col if self.tm_finished else T.MUTED, f_st, center=True)

    def draw(self, surf):
        w = surf.get_width()
        h = surf.get_height()
        mode = getattr(T, "mode", "claro")

        surf.fill(T.WIN_BG)
        self._draw_header(surf, w)

        if self.tab == 0:
            self._draw_clock_tab(surf, mode)
        elif self.tab == 1:
            self._draw_stopwatch_tab(surf)
        else:
            self._draw_timer_tab(surf, mode)

        self.form.draw(surf)

        # Background activity indicator dots on inactive tabs
        if self.sw_start is not None and self.tab != 1:
            r1 = self.tab_btns[1].rect
            pygame.draw.circle(surf, T.GREEN, (r1.right - 8, r1.y + 7), 3)
        if self.tm_running and self.tab != 2:
            r2 = self.tab_btns[2].rect
            pygame.draw.circle(surf, T.YELLOW, (r2.right - 8, r2.y + 7), 3)

    # ---- Events ----
    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_1:
                _sfx("click")
                self.set_tab(0)
                return True
            if ev.key == pygame.K_2:
                _sfx("click")
                self.set_tab(1)
                return True
            if ev.key == pygame.K_3:
                _sfx("click")
                self.set_tab(2)
                return True
            if ev.key == pygame.K_LEFT and ui.ctrl(ev):
                self.set_tab((self.tab - 1) % 3)
                return True
            if ev.key == pygame.K_RIGHT and ui.ctrl(ev):
                self.set_tab((self.tab + 1) % 3)
                return True
            if ev.key in (pygame.K_SPACE, pygame.K_RETURN):
                if self.tab == 1:
                    _sfx("click")
                    self.sw_toggle()
                    return True
                if self.tab == 2:
                    _sfx("click")
                    self.tm_toggle()
                    return True
            if self.tab == 1:
                if ev.key == pygame.K_l or (ev.unicode and ev.unicode.lower() == "l"):
                    _sfx("click")
                    self.sw_lap()
                    return True
                if ev.key == pygame.K_r or (ev.unicode and ev.unicode.lower() == "r"):
                    _sfx("click")
                    self.sw_reset()
                    return True
            if self.tab == 2:
                if ev.key == pygame.K_r or (ev.unicode and ev.unicode.lower() == "r"):
                    _sfx("click")
                    self.tm_reset()
                    return True
                if ev.key in (pygame.K_UP, getattr(pygame, "K_PLUS", -1), getattr(pygame, "K_KP_PLUS", -1)) or ev.unicode == "+":
                    _sfx("click")
                    self.tm_adjust(60000 if ui.shift(ev) else 10000)
                    return True
                if ev.key in (pygame.K_DOWN, getattr(pygame, "K_MINUS", -1), getattr(pygame, "K_KP_MINUS", -1)) or ev.unicode == "-":
                    _sfx("click")
                    self.tm_adjust(-60000 if ui.shift(ev) else -10000)
                    return True

        # Clickable 24h / 12h pill on Reloj tab
        if (
            self.tab == 0
            and ev.type == pygame.MOUSEBUTTONDOWN
            and ev.button == 1
            and pos is not None
            and self._fmt_pill_rect.collidepoint(pos)
        ):
            _sfx("click")
            self.use_24h = not self.use_24h
            self.redraw()
            return True

        # Scroll lap list on Cronometro tab
        if self.tab == 1 and self.laps and pos is not None and self._lap_card.collidepoint(pos):
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
                step = -1 if ev.button == 4 else 1
                self.lap_scroll = max(0, min(max(0, len(self.laps) - 1), self.lap_scroll + step))
                self.redraw()
                return True
            mw = getattr(pygame, "MOUSEWHEEL", None)
            if mw is not None and ev.type == mw:
                step = -1 if getattr(ev, "y", 0) > 0 else 1
                self.lap_scroll = max(0, min(max(0, len(self.laps) - 1), self.lap_scroll + step))
                self.redraw()
                return True

        return self.form.event(ev, pos)
