# System monitor: macOS Activity Monitor style (processes, performance, network, kernel log).
import os
import time
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, glass
from desktop.wm import App


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _fmt_bytes(n):
    n = max(0, int(n))
    if n >= (1 << 30):
        return "%.1f GiB" % (n / float(1 << 30))
    if n >= (10 << 20):
        return "%d MiB" % (n >> 20)
    if n >= (1 << 20):
        return "%.1f MiB" % (n / float(1 << 20))
    if n >= (1 << 10):
        return "%d KiB" % (n >> 10)
    return "%d B" % n


def _clamp01(v):
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return float(v)


def _metric_colors():
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        return (0, 220, 255), (255, 130, 255), (80, 255, 120)
    if mode == "oscuro":
        return (96, 172, 255), (184, 118, 255), (64, 214, 128)
    return (48, 124, 236), (152, 76, 224), (34, 172, 92)


class Monitor(App):
    title = "Monitor"
    size = (660, 460)

    def __init__(self, win):
        App.__init__(self, win)
        self.tab = 0
        self.tabs = ["Procesos", "Rendimiento", "Red", "Registro"]
        self.form = ui.Form()
        for i, name in enumerate(self.tabs):
            self.form.add(ui.Button((10 + 96 * i, 8, 92, 28), name, lambda i=i: self.set_tab(i)))
        self.refresh_btn = self.form.add(ui.Button((560, 8, 88, 28), "Actualizar", self.force_refresh))
        self.list = self.form.add(ui.ListBox((12, 136, 636, 276), []))
        self.kill_btn = self.form.add(ui.Button((12, 422, 148, 28), "Terminar proceso", self.kill))
        self.view = self.form.add(ui.TextView((12, 136, 636, 312), [], mono=True))

        self._last_tick = None
        self._last_disk_tick = None
        self._force_refresh = True

        self.history = []          # RAM in use (0..1), up to 60 samples
        self.cpu = []              # desktop CPU load (0..1), up to 60 samples
        self.disk = []             # disk usage (0..1), up to 60 samples
        self.lines_perf = []
        self.message = ""

        # Cached formatted state (populated in refresh(), read-only in draw())
        self._cards = [
            {"name": "CPU", "pct": "0%", "sub": "Escritorio", "share": 0.0, "values": self.cpu},
            {"name": "RAM", "pct": "0%", "sub": "--", "share": 0.0, "values": self.history},
            {"name": "Disco", "pct": "--", "sub": "Sin disco", "share": 0.0, "values": self.disk},
        ]
        self._perf_pairs = []
        self._proc_footer = "0 procesos"
        self._uptime_str = ""
        self._disk_cache = (0.0, "--", "Sin disco")

        # Cached surfaces & fonts
        self._grid_cache = {}
        self._chart_cache = {}
        self._overlay_cache = {}
        self._charts_dirty = True
        self._theme_sig = None
        self._font_sig = None
        self._fonts = {}
        self._card_rects = []
        self._chart_rects = []
        self._perf_rect = pygame.Rect(12, 310, 636, 138)
        self._show_cards = True
        self._compact_cards = False

        w = getattr(win, "w", self.size[0])
        h = getattr(win, "h", self.size[1])
        self._layout(w, h)
        self.set_tab(0)

    def _f(self, size, bold=False, mono=False):
        sc = getattr(ui, "SCALE", 1.0)
        if sc != self._font_sig:
            self._fonts.clear()
            self._font_sig = sc
        key = (size, bold, mono)
        f = self._fonts.get(key)
        if f is None:
            f = ui.font(size, bold=bold, mono=mono)
            self._fonts[key] = f
        return f

    def _layout(self, w, h):
        w = max(240, int(w))
        h = max(160, int(h))

        # Header: segmented tabs on left, refresh button on right
        pad = 12
        ref_w = 88 if w >= 460 else 56
        self.refresh_btn.label = "Actualizar" if w >= 460 else "Act."
        self.refresh_btn.rect = pygame.Rect(w - pad - ref_w, 8, ref_w, 28)

        avail_tabs = max(160, w - pad * 2 - ref_w - 12)
        seg_w = min(400, avail_tabs)
        gap = 4
        bw = max(36, (seg_w - gap * 3) // 4)
        for i in range(4):
            self.form.widgets[i].rect = pygame.Rect(pad + 3 + i * (bw + gap), 10, bw, 24)
        self._seg_rect = pygame.Rect(pad, 8, bw * 4 + gap * 3 + 6, 28)

        # Summary cards strip (CPU, RAM, Disco)
        self._show_cards = (self.tab == 1 and h >= 220) or (h >= 310)
        self._compact_cards = w < 460
        card_y = 50
        card_h = 74 if h >= 380 else 64
        cgap = 10 if w >= 460 else 6
        cw = max(64, (w - pad * 2 - cgap * 2) // 3)
        self._card_rects = [
            pygame.Rect(pad + i * (cw + cgap), card_y, cw, card_h) for i in range(3)
        ]

        top_y = card_y + card_h + 10 if self._show_cards else 48

        # Tab 0: Processes list + bottom kill bar
        self.list.rect = pygame.Rect(pad, top_y, max(80, w - pad * 2), max(48, h - top_y - 44))
        kw = min(152, max(104, w // 3))
        self.kill_btn.rect = pygame.Rect(pad, h - 36, kw, 28)

        # Tab 1: Live area charts + system details card
        avail_h = max(80, h - top_y - 12)
        chart_h = min(168, max(88, int(avail_h * 0.54)))
        if w >= 500:
            gw = max(80, (w - pad * 2 - cgap * 2) // 3)
            self._chart_rects = [
                pygame.Rect(pad + i * (gw + cgap), top_y, gw, chart_h) for i in range(3)
            ]
        else:
            gw = max(80, (w - pad * 2 - cgap) // 2)
            ch_sm = max(64, min(110, (avail_h - 60) // 2))
            ch_bot = max(58, ch_sm - 10)
            self._chart_rects = [
                pygame.Rect(pad, top_y, gw, ch_sm),
                pygame.Rect(pad + gw + cgap, top_y, gw, ch_sm),
                pygame.Rect(pad, top_y + ch_sm + 8, w - pad * 2, ch_bot),
            ]
        perf_y = self._chart_rects[-1].bottom + 10
        self._perf_rect = pygame.Rect(pad, perf_y, max(80, w - pad * 2), max(0, h - perf_y - 10))

        # Tabs 2 & 3: Network & Log view
        self.view.rect = pygame.Rect(pad, top_y, max(80, w - pad * 2), max(48, h - top_y - 12))

        self._chart_cache.clear()
        self._charts_dirty = True

    def set_tab(self, i):
        i = max(0, min(len(self.tabs) - 1, int(i)))
        self.tab = i
        self.list.visible = i == 0
        self.kill_btn.visible = i == 0
        self.view.visible = i in (2, 3)
        for idx in range(4):
            self.form.widgets[idx].primary = (idx == self.tab)
        w = getattr(self.win, "w", self.size[0])
        h = getattr(self.win, "h", self.size[1])
        self._layout(w, h)
        self._force_refresh = True
        self.refresh()
        self.redraw()

    def resized(self, w, h):
        self._layout(w, h)

    def force_refresh(self):
        self._force_refresh = True
        self._last_disk_tick = None
        self.refresh()
        self.redraw()

    def _sample_disk(self, now):
        if not self._force_refresh and self._last_disk_tick is not None:
            if time.ticks_diff(now, self._last_disk_tick) < 5000:
                return self._disk_cache
        self._last_disk_tick = now

        root_st = None
        try:
            root_st = os.statvfs("/")
        except Exception:
            root_st = None

        chosen_path = None
        chosen_st = None
        try:
            st = os.statvfs("/disk")
            if st and st[2] and st != root_st:
                chosen_path = "/disk"
                chosen_st = st
        except Exception:
            pass

        if chosen_st is None and root_st is not None and root_st[2]:
            chosen_path = "/"
            chosen_st = root_st

        if chosen_st is None:
            self._disk_cache = (0.0, "--", "Sin disco")
            return self._disk_cache

        block = chosen_st[1] or chosen_st[0] or 4096
        total = chosen_st[2] * block
        free = chosen_st[3] * block
        used = max(0, total - free)
        share = _clamp01(used / float(total)) if total > 0 else 0.0
        pct = "%d%%" % int(share * 100 + 0.5)
        sub = "%s · %s / %s" % (chosen_path, _fmt_bytes(used), _fmt_bytes(total))
        self._disk_cache = (share, pct, sub)
        return self._disk_cache

    def _sample_metrics(self, now):
        from desktop import wm
        cpu_raw = getattr(wm.wm, "cpu_load", 0.0) if getattr(wm, "wm", None) else 0.0
        cpu_val = _clamp01(cpu_raw)
        self.cpu = (self.cpu + [cpu_val])[-60:]

        ram_val = 0.0
        ram_sub = "--"
        mm_stats = None
        try:
            from kernel import mm
            mm_stats = mm.stats()
            total = mm_stats.get("total", 0) or 0
            free = mm_stats.get("free", 0) or 0
            used = max(0, total - free)
            ram_val = _clamp01(used / float(total)) if total > 0 else 0.0
            ram_sub = "%s / %s" % (_fmt_bytes(used), _fmt_bytes(total))
        except Exception:
            import gc
            free, used = gc.mem_free(), gc.mem_alloc()
            total = free + used
            ram_val = _clamp01(used / float(total)) if total > 0 else 0.0
            ram_sub = "%s / %s" % (_fmt_bytes(used), _fmt_bytes(total))
        self.history = (self.history + [ram_val])[-60:]

        disk_val, disk_pct, disk_sub = self._sample_disk(now)
        self.disk = (self.disk + [disk_val])[-60:]

        up_s = 0
        try:
            from kernel import timer
            up_s = timer.ms() // 1000
        except Exception:
            up_s = max(0, now // 1000)
        up_str = "%d:%02d:%02d" % (up_s // 3600, (up_s // 60) % 60, up_s % 60)
        self._uptime_str = "Activo " + up_str

        self._cards[0]["pct"] = "%d%%" % int(cpu_val * 100 + 0.5)
        self._cards[0]["sub"] = "Escritorio · %s" % up_str
        self._cards[0]["share"] = cpu_val
        self._cards[0]["values"] = self.cpu

        self._cards[1]["pct"] = "%d%%" % int(ram_val * 100 + 0.5)
        self._cards[1]["sub"] = ram_sub
        self._cards[1]["share"] = ram_val
        self._cards[1]["values"] = self.history

        self._cards[2]["pct"] = disk_pct
        self._cards[2]["sub"] = disk_sub
        self._cards[2]["share"] = disk_val
        self._cards[2]["values"] = self.disk

        n_procs, n_threads = 0, 0
        try:
            from kernel import proc, thread
            n_procs = len(proc.table)
            n_threads = len(thread.info())
        except Exception:
            pass

        if mm_stats is not None:
            self.lines_perf = [
                "CPU (escritorio): %s" % self._cards[0]["pct"],
                "RAM en uso: %s (%s)" % (ram_sub, self._cards[1]["pct"]),
                "Python heap: %s usados, %s libres" % (
                    _fmt_bytes(mm_stats.get("python_used", 0)),
                    _fmt_bytes(mm_stats.get("python_free", 0)),
                ),
                "Reserva: %s de %s libres" % (
                    _fmt_bytes(mm_stats.get("reserve_free", 0)),
                    _fmt_bytes(mm_stats.get("reserve", 0)),
                ),
                "Espacios de memoria: %d (%d KiB)" % (
                    mm_stats.get("spaces", 0),
                    mm_stats.get("space_bytes", 0) >> 10,
                ),
                "Procesos: %d   Hilos: %d" % (n_procs, n_threads),
                "Encendido: %s" % up_str,
            ]
            self._perf_pairs = [
                ("CPU escritorio", self._cards[0]["pct"]),
                ("RAM en uso", "%s (%s)" % (ram_sub, self._cards[1]["pct"])),
                ("Python heap", "%s / %s libre" % (
                    _fmt_bytes(mm_stats.get("python_used", 0)),
                    _fmt_bytes(mm_stats.get("python_free", 0)),
                )),
                ("Reserva heap", "%s / %s" % (
                    _fmt_bytes(mm_stats.get("reserve_free", 0)),
                    _fmt_bytes(mm_stats.get("reserve", 0)),
                )),
                ("Espacios mem.", "%d (%d KiB)" % (
                    mm_stats.get("spaces", 0),
                    mm_stats.get("space_bytes", 0) >> 10,
                )),
                ("Almacenamiento", disk_sub),
                ("Procesos / Hilos", "%d / %d" % (n_procs, n_threads)),
                ("Tiempo activo", up_str),
            ]
        else:
            self.lines_perf = [
                "CPU (escritorio): %s" % self._cards[0]["pct"],
                "RAM en uso: %s (%s)" % (ram_sub, self._cards[1]["pct"]),
                "Almacenamiento: %s" % disk_sub,
                "Encendido: %s" % up_str,
            ]
            self._perf_pairs = [
                ("CPU escritorio", self._cards[0]["pct"]),
                ("RAM en uso", "%s (%s)" % (ram_sub, self._cards[1]["pct"])),
                ("Almacenamiento", disk_sub),
                ("Tiempo activo", up_str),
            ]

        self._charts_dirty = True

    def refresh(self):
        now = time.ticks_ms()
        self._sample_metrics(now)

        if self.tab == 0:
            rows = []
            n_proc, n_thr, n_task = 0, 0, 0
            try:
                from kernel import proc, thread, sched
                for p in sorted(proc.table.values(), key=lambda p: p.pid):
                    n_proc += 1
                    cmd = " ".join(p.argv) if p.argv else ""
                    label = "%d  %s" % (p.pid, p.name)
                    if cmd:
                        label += " — " + cmd[:36]
                    rows.append((label, p.pid, "ppid %d · %s" % (p.ppid, p.state)))
                for i, name, state, ticks, _sw in thread.info():
                    n_thr += 1
                    rows.append(("hilo %d  %s" % (i, name), None, "%s · cpu %d" % (state, ticks)))
                for t in sched.tasks:
                    n_task += 1
                    rows.append(("tarea t%d  %s" % (t.id, t.name), None, "pasos %d" % t.steps))
            except Exception as e:
                rows.append(("No disponible: %s" % e, None, ""))
            sel = self.list.selected
            self.list.items = rows
            if rows:
                self.list.selected = min(max(0, sel), len(rows) - 1)
            else:
                self.list.selected = -1
            self._proc_footer = "%d proc · %d hilos · %d tareas" % (n_proc, n_thr, n_task)
        elif self.tab == 1:
            self.view.lines = []
        elif self.tab == 2:
            try:
                from kernel import net
                conns = net.connections() or "sin conexiones activas"
                self.view.lines = (net.summary() + "\n\n" + conns).split("\n")
            except Exception as e:
                self.view.lines = ["Red no disponible: %s" % e]
        else:
            try:
                from kernel import log
                self.view.lines = log.lines()[-200:]
                if self.view.follow:
                    self.view.top = max(0, len(self.view.lines) - self.view.rows())
            except Exception as e:
                self.view.lines = ["Registro no disponible: %s" % e]

    def kill(self):
        if not (0 <= self.list.selected < len(self.list.items)):
            self.message = "Selecciona un proceso"
            _sfx("error")
            self.redraw()
            return
        pid = self.list.items[self.list.selected][1]
        if not pid:
            self.message = "Solo se pueden terminar procesos con PID"
            _sfx("error")
            self.redraw()
            return
        try:
            from kernel import proc
            proc.kill(pid, proc.SIGTERM)
            self.message = "TERM enviado a PID %d" % pid
            _sfx("trash")
            self.force_refresh()
        except OSError as e:
            self.message = str(e)
            _sfx("error")
            self.redraw()

    def tick(self, now):
        if self._force_refresh or self._last_tick is None or time.ticks_diff(now, self._last_tick) >= 1000:
            self._last_tick = now
            self._force_refresh = False
            self.refresh()
            return True
        return False

    def _get_grid(self, w, h, radius=12):
        w, h = max(16, int(w)), max(16, int(h))
        mode = getattr(T, "mode", "claro")
        key = (w, h, radius, mode, tuple(T.FIELD), tuple(T.FIELD_BORDER), tuple(T.DIVIDER))
        g = self._grid_cache.get(key)
        if g is not None:
            return g
        if len(self._grid_cache) >= 16:
            self._grid_cache.clear()
        g = pygame.Surface((w, h), SRCALPHA)
        g.fill((0, 0, 0, 0))
        g.blit(glass.panel(w, h, radius=radius, alpha=175 if mode != "contraste" else 245), (0, 0))
        pad_x, pad_y = 8, 8
        gw = max(4, w - pad_x * 2)
        gh = max(4, h - pad_y * 2)
        grid_col = T.DIVIDER
        for k in range(1, 4):
            yy = pad_y + gh * k // 4
            pygame.draw.line(g, grid_col, (pad_x, yy), (pad_x + gw, yy))
        for k in range(1, 4):
            xx = pad_x + gw * k // 4
            pygame.draw.line(g, grid_col, (xx, pad_y), (xx, pad_y + gh))
        self._grid_cache[key] = g
        return g

    def _render_chart(self, idx, w, h, values, color, label, pct_str):
        w, h = max(24, int(w)), max(24, int(h))
        mode = getattr(T, "mode", "claro")
        grid = self._get_grid(w, h, 12)
        surf = self._chart_cache.get((idx, w, h, mode))
        if surf is None:
            surf = pygame.Surface((w, h), SRCALPHA)
        surf.fill((0, 0, 0, 0))
        surf.blit(grid, (0, 0))

        pad_x = 10
        top_pad = 28
        bot_pad = 22
        plot_w = max(8, w - pad_x * 2)
        plot_h = max(12, h - top_pad - bot_pad)
        y_base = top_pad + plot_h - 1

        # Build points (right-aligned across last 60s)
        n = len(values)
        pts = []
        if n > 0:
            for i, v in enumerate(values):
                px = pad_x + plot_w - (n - 1 - i) * plot_w // 59
                py = y_base - int(_clamp01(v) * (plot_h - 2))
                pts.append((px, py))

        if len(pts) > 1:
            ov_key = (w, h)
            ov = self._overlay_cache.get(ov_key)
            if ov is None:
                if len(self._overlay_cache) >= 8:
                    self._overlay_cache.clear()
                ov = pygame.Surface((w, h), SRCALPHA)
                self._overlay_cache[ov_key] = ov
            ov.fill((0, 0, 0, 0))
            fill_alpha = 90 if mode == "contraste" else 56
            poly = pts + [(pts[-1][0], y_base), (pts[0][0], y_base)]
            pygame.draw.polygon(ov, color[:3] + (fill_alpha,), poly)
            surf.blit(ov, (0, 0))
            pygame.draw.lines(surf, color, False, pts, 2)
            lx, ly = pts[-1]
            pygame.draw.circle(surf, color, (lx, ly), 4)
            pygame.draw.circle(surf, (255, 255, 255), (lx, ly), 2)
        elif len(pts) == 1:
            lx, ly = pts[0]
            pygame.draw.line(surf, color, (max(pad_x, lx - 8), ly), (lx, ly), 2)
            pygame.draw.circle(surf, color, (lx, ly), 4)
            pygame.draw.circle(surf, (255, 255, 255), (lx, ly), 2)

        # Header inside chart card
        f_title = self._f(13, bold=True)
        f_small = self._f(11)
        pygame.draw.circle(surf, color, (pad_x + 4, 14), 4)
        ui.text(surf, label, pad_x + 13, 6, T.TEXT, f_title)
        pw = ui.width(pct_str, f_title)
        ui.text(surf, pct_str, w - pad_x - pw, 6, color, f_title)

        # Footer time markers
        ui.text(surf, "-60s", pad_x, h - 17, T.MUTED, f_small)
        now_txt = "ahora"
        ui.text(surf, now_txt, w - pad_x - ui.width(now_txt, f_small), h - 17, T.MUTED, f_small)

        self._chart_cache[(idx, w, h, mode)] = surf
        return surf

    def _draw_mini_spark(self, surf, rect, values, color):
        rx, ry, rw, rh = rect
        if rw < 12 or rh < 10 or not values:
            return
        pts = []
        n = len(values)
        for i, v in enumerate(values[-30:]):
            cnt = min(n, 30)
            px = rx + rw - (cnt - 1 - i) * rw // 29
            py = ry + rh - 1 - int(_clamp01(v) * (rh - 2))
            pts.append((px, py))
        if len(pts) > 1:
            pygame.draw.lines(surf, color, False, pts, 2)
        elif pts:
            pygame.draw.circle(surf, color, pts[0], 2)

    def _draw_summary_cards(self, surf):
        colors = _metric_colors()
        f_name = self._f(12, bold=True)
        f_pct = self._f(18, bold=True)
        f_sub = self._f(11)
        mode = getattr(T, "mode", "claro")
        track_col = T.DIVIDER if mode != "contraste" else (60, 60, 60)

        for i, rect in enumerate(self._card_rects):
            card = self._cards[i]
            col = colors[i]
            share = card["share"]
            bar_col = T.RED if share >= 0.90 else (T.YELLOW if share >= 0.75 and i == 0 else col)

            surf.blit(glass.panel(rect.w, rect.h, radius=14, alpha=185), rect.topleft)
            # Subtle colored top indicator bar
            pygame.draw.rect(surf, col, (rect.x + 12, rect.y + 8, 18, 3), 0, 2)
            ui.text(surf, card["name"], rect.x + 36, rect.y + 5, T.TEXT, f_name, max_w=rect.w - 92)

            pct = card["pct"]
            pw = ui.width(pct, f_pct)
            ui.text(surf, pct, rect.right - 12 - pw, rect.y + 4, T.TEXT, f_pct)

            if not self._compact_cards and rect.w >= 165:
                spark_w = min(64, rect.w // 3)
                spark_rect = (rect.right - 12 - spark_w, rect.y + 28, spark_w, max(12, rect.h - 46))
                self._draw_mini_spark(surf, spark_rect, card["values"], col)
                sub_max_w = rect.w - 28 - spark_w
            else:
                sub_max_w = rect.w - 24

            ui.text(surf, card["sub"], rect.x + 12, rect.y + 28, T.MUTED, f_sub, max_w=sub_max_w)

            # Rounded progress pill along the bottom
            bar_y = rect.bottom - 12
            bar_w = max(20, rect.w - 24)
            pygame.draw.rect(surf, track_col, (rect.x + 12, bar_y, bar_w, 5), 0, 3)
            fill_w = int(bar_w * share)
            if fill_w > 0:
                pygame.draw.rect(surf, bar_col, (rect.x + 12, bar_y, max(5, fill_w), 5), 0, 3)

    def _draw_perf_details(self, surf):
        r = self._perf_rect
        if r.h < 40 or r.w < 120:
            return
        surf.blit(glass.panel(r.w, r.h, radius=14, alpha=175), r.topleft)
        f_head = self._f(13, bold=True)
        f_lbl = self._f(12)
        f_val = self._f(12, bold=True)
        ui.text(surf, "Detalles del sistema", r.x + 14, r.y + 9, T.TEXT, f_head)
        pygame.draw.line(surf, T.DIVIDER, (r.x + 14, r.y + 30), (r.right - 14, r.y + 30))

        cols = 2 if r.w >= 460 else 1
        row_h = 22
        start_y = r.y + 36
        max_rows = max(1, (r.h - 42) // row_h)
        col_w = (r.w - 28) // cols

        for idx, (lbl, val) in enumerate(self._perf_pairs):
            if cols == 2:
                c = idx % 2
                row = idx // 2
                if row >= max_rows:
                    break
                x0 = r.x + 14 + c * col_w
                y0 = start_y + row * row_h
                cw = col_w - 14
            else:
                if idx >= max_rows:
                    break
                x0 = r.x + 14
                y0 = start_y + idx * row_h
                cw = col_w
            vw = min(cw // 2 + 24, ui.width(val, f_val))
            ui.text(surf, lbl, x0, y0, T.MUTED, f_lbl, max_w=max(30, cw - vw - 8))
            ui.text(surf, val, x0 + cw - vw, y0, T.TEXT, f_val, max_w=vw)

    def draw(self, surf):
        w = surf.get_width()
        h = surf.get_height()
        mode = getattr(T, "mode", "claro")
        sig = (mode, tuple(T.ACCENT), getattr(ui, "SCALE", 1.0))
        if sig != self._theme_sig:
            self._theme_sig = sig
            self._grid_cache.clear()
            self._chart_cache.clear()
            self._charts_dirty = True

        if self._charts_dirty and self.tab == 1:
            colors = _metric_colors()
            specs = (
                ("CPU", self.cpu, colors[0], self._cards[0]["pct"]),
                ("Memoria", self.history, colors[1], self._cards[1]["pct"]),
                ("Disco", self.disk, colors[2], self._cards[2]["pct"]),
            )
            for idx, r in enumerate(self._chart_rects):
                lbl, vals, col, pct = specs[idx]
                self._render_chart(idx, r.w, r.h, vals, col, lbl, pct)
            self._charts_dirty = False

        surf.fill(T.WIN_BG)

        # Header Liquid Glass bar + segmented control pill
        surf.blit(glass.panel(w, 44, radius=0, alpha=165), (0, 0))
        ui.box(surf, self._seg_rect, T.BUTTON, T.FIELD_BORDER, 10)

        # Optional uptime pill next to refresh button on wide windows
        if w >= 580 and self._uptime_str:
            f_up = self._f(11)
            uw = ui.width(self._uptime_str, f_up)
            ux = self.refresh_btn.rect.x - uw - 14
            if ux > self._seg_rect.right + 10:
                pygame.draw.circle(surf, T.GREEN, (ux - 8, 22), 3)
                ui.text(surf, self._uptime_str, ux, 15, T.MUTED, f_up)

        self.form.draw(surf)

        if self._show_cards:
            self._draw_summary_cards(surf)

        if self.tab == 0:
            f_msg = self._f(12)
            msg_x = self.kill_btn.rect.right + 12
            avail = w - msg_x - 12
            if avail > 40:
                txt = self.message if self.message else self._proc_footer
                col = T.TEXT if self.message else T.MUTED
                ui.text(surf, txt, msg_x, h - 30, col, f_msg, max_w=avail)
        elif self.tab == 1:
            for idx, r in enumerate(self._chart_rects):
                cached = self._chart_cache.get((idx, r.w, r.h, mode))
                if cached is not None:
                    surf.blit(cached, r.topleft)
            self._draw_perf_details(surf)

    def graph(self, surf, rect, values, name, color):
        """Draw a live 60-second area chart into `rect` using the cached background grid."""
        x0, y0, w, h = rect
        pct = "%d%%" % int(_clamp01(values[-1]) * 100 + 0.5) if values else "0%"
        chart = self._render_chart(("ext", name), w, h, values, color, name, pct)
        surf.blit(chart, (x0, y0))

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_r, pygame.K_F5):
                _sfx("click")
                self.force_refresh()
                return True
            if k == pygame.K_1:
                _sfx("click")
                self.set_tab(0)
                return True
            if k == pygame.K_2:
                _sfx("click")
                self.set_tab(1)
                return True
            if k == pygame.K_3:
                _sfx("click")
                self.set_tab(2)
                return True
            if k == pygame.K_4:
                _sfx("click")
                self.set_tab(3)
                return True
            if self.tab == 0 and k in (pygame.K_DELETE, pygame.K_BACKSPACE):
                self.kill()
                return True
            if self.tab in (2, 3):
                max_top = max(0, len(self.view.lines) - self.view.rows())
                if k == pygame.K_UP:
                    self.view.top = max(0, self.view.top - 1)
                    self.view.follow = self.view.top >= max_top
                    return True
                if k == pygame.K_DOWN:
                    self.view.top = min(max_top, self.view.top + 1)
                    self.view.follow = self.view.top >= max_top
                    return True
                if k == pygame.K_PAGEUP:
                    self.view.top = max(0, self.view.top - self.view.rows())
                    self.view.follow = self.view.top >= max_top
                    return True
                if k == pygame.K_PAGEDOWN:
                    self.view.top = min(max_top, self.view.top + self.view.rows())
                    self.view.follow = self.view.top >= max_top
                    return True
                if k == pygame.K_HOME:
                    self.view.top = 0
                    self.view.follow = False
                    return True
                if k == pygame.K_END:
                    self.view.top = max_top
                    self.view.follow = True
                    return True
        return self.form.event(ev, pos)
