# pyos-app
# name: Calendario
# icon: calendario
# mode: window
#
# A macOS Calendar-inspired Liquid Glass month calendar with day agenda.
# Events are kept in /disk/Documentos/calendario.json. An event that starts
# with a time ("09:30 Dentista") is kept in time order. Double click, F2 or
# Enter edits the selected event; Ctrl+G goes to a date, Ctrl+F searches all
# the events, Ctrl+X / Ctrl+V move an event to another day.
import json
import os
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

PATH = "/disk/Documentos/calendario.json"
MONTHS = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]
DAYS = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]
WEEKDAYS_FULL = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]
_SAKAMOTO = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)

AGENDA_ROW_H = 36
AGENDA_GAP = 6


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def days_in(y, m):
    if m == 2:
        return 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28
    if m in (4, 6, 9, 11):
        return 30
    return 31


def weekday(y, m, d):
    """Return weekday index (0 = Monday .. 6 = Sunday) for any Gregorian date."""
    if m < 3:
        y -= 1
    dow = (y + y // 4 - y // 100 + y // 400 + _SAKAMOTO[m - 1] + d) % 7
    return (dow - 1) % 7


def _brighten(col, amt):
    return (min(255, col[0] + amt), min(255, col[1] + amt), min(255, col[2] + amt))


def _dot_colors(dark, contrast):
    if contrast:
        return (T.ACCENT, T.YELLOW, T.GREEN, T.RED)
    acc = _brighten(T.ACCENT, 58) if dark and (T.ACCENT[0] + T.ACCENT[1] + T.ACCENT[2]) < 270 else T.ACCENT
    return (acc, T.GREEN, T.YELLOW, T.RED)


class App(Base):
    title = "Calendario"
    size = (780, 490)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        t = time.localtime()
        self.today = t[:3]
        self.year, self.month, self.day = t[0], t[1], t[2]

        self.events = {}
        self._load()

        self.sel_event = 0 if self.events.get(self.key()) else -1
        self.agenda_top = 0
        self.hover_nav = None
        self.down_nav = None
        self.hover_day = -1
        self.hover_event = -1
        self.hover_del = -1

        self.form = ui.Form()
        self.field = self.form.add(
            ui.Field((0, 0, 180, 32), "", self.add, placeholder="Anadir evento")
        )
        self.add_btn = self.form.add(
            ui.Button((0, 0, 34, 32), "+", lambda: self.add(self.field.text), primary=True)
        )

        self._hdr_rect = pygame.Rect(0, 0, 100, 40)
        self._nav_pill = pygame.Rect(0, 0, 120, 30)
        self._nav_rects = {}
        self._cal_rect = pygame.Rect(0, 0, 300, 300)
        self._grid_rect = pygame.Rect(0, 0, 280, 240)
        self._wk_y = 0
        self._wk_div_y = 0
        self._cell_rects = []
        self._agenda_rect = pygame.Rect(0, 0, 240, 300)
        self._agenda_hdr_h = 54
        self._agenda_list_rect = pygame.Rect(0, 0, 220, 180)
        self._agenda_vis = 4

        self._layout(getattr(win, "w", self.size[0]), getattr(win, "h", self.size[1]))
        self.refresh()

    def _load(self):
        try:
            with open(PATH) as f:
                data = json.load(f)
            if isinstance(data, dict):
                cleaned = {}
                for k, v in data.items():
                    if isinstance(k, str) and isinstance(v, list):
                        items = [str(x).strip() for x in v if str(x).strip()]
                        if items:
                            cleaned[k] = items
                self.events = cleaned
        except (OSError, ValueError):
            pass

    def key(self):
        return "%04d-%02d-%02d" % (self.year, self.month, self.day)

    def _clamp_agenda_scroll(self, n):
        max_top = max(0, n - self._agenda_vis)
        if self.agenda_top > max_top:
            self.agenda_top = max_top
        if self.agenda_top < 0:
            self.agenda_top = 0

    def _ensure_event_visible(self, n=None):
        if n is None:
            n = len(self.events.get(self.key(), []))
        self._clamp_agenda_scroll(n)
        if self.sel_event >= 0:
            if self.sel_event < self.agenda_top:
                self.agenda_top = self.sel_event
            elif self.sel_event >= self.agenda_top + self._agenda_vis:
                self.agenda_top = self.sel_event - self._agenda_vis + 1

    def refresh(self):
        items = self.events.get(self.key(), [])
        n = len(items)
        if n == 0:
            self.sel_event = -1
            self.agenda_top = 0
        else:
            if self.sel_event < 0 or self.sel_event >= n:
                self.sel_event = 0
            self._clamp_agenda_scroll(n)
        self.hover_event = -1
        self.hover_del = -1

    def save(self):
        try:
            os.mkdir("/disk")
        except OSError:
            pass
        try:
            os.mkdir("/disk/Documentos")
        except OSError:
            pass
        try:
            with open(PATH, "w") as f:
                json.dump(self.events, f)
        except OSError:
            pass

    @staticmethod
    def _time_key(text):
        """Events with a time (9:30, 09:30) go first, in time order."""
        t = text.split(" ", 1)[0]
        if ":" in t:
            h, _, m = t.partition(":")
            if h.isdigit() and m[:2].isdigit():
                return (0, int(h) * 60 + int(m[:2]))
        return (1, 0)

    def _sort_day(self, items, keep):
        order = sorted(range(len(items)), key=lambda i: (self._time_key(items[i]), i))
        items[:] = [items[i] for i in order]
        return order.index(keep) if 0 <= keep < len(order) else keep

    def edit(self, idx=None):
        k = self.key()
        items = self.events.get(k, [])
        idx = self.sel_event if idx is None else idx
        if not (0 <= idx < len(items)):
            return

        def done(text):
            clean = (text or "").strip()
            cur = self.events.get(k, [])
            if not (0 <= idx < len(cur)):
                return
            if not clean:
                self.remove(idx)
                return
            cur[idx] = clean
            self.sel_event = self._sort_day(cur, idx)
            self.save()
            self.refresh()
        ui.ask("Editar evento", "Evento (vacio lo borra):", items[idx], done)

    def ask_date(self):
        def done(text):
            parts = (text or "").replace("-", "/").replace(".", "/").split("/")
            try:
                d, m, y = int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else self.year
                if y < 100:
                    y += 2000
                if not (1 <= m <= 12 and 1 <= d <= days_in(y, m)):
                    raise ValueError
            except (ValueError, IndexError):
                ui.toast("fecha no valida: usa dd/mm/aaaa")
                return
            self.year, self.month, self.day = y, m, d
            self.sel_event = 0
            self.agenda_top = 0
            self.refresh()
        ui.ask("Ir a una fecha", "Fecha (dd/mm/aaaa):", "%02d/%02d/%04d" % (self.day, self.month, self.year), done)

    def search(self):
        def done(q):
            q = (q or "").strip().lower()
            if not q:
                return
            hits = []
            for k in sorted(self.events):
                for i, ev in enumerate(self.events[k]):
                    if q in ev.lower():
                        hits.append((k, i, ev))
            if not hits:
                ui.toast("ningun evento contiene \"%s\"" % q)
                return
            items = []
            for k, i, ev in hits[:15]:
                y, m, d = (int(x) for x in k.split("-"))
                label = "%02d/%02d/%04d  %s" % (d, m, y, ev)
                items.append((label[:48], lambda y=y, m=m, d=d, i=i: self._jump(y, m, d, i)))
            from desktop import wm
            wm.wm.context_menu(wm.wm.mouse, items)
        ui.ask("Buscar eventos", "Texto a buscar en todos los eventos:", "", done)

    def _jump(self, y, m, d, i):
        self.year, self.month, self.day = y, m, d
        self.sel_event = i
        self.agenda_top = 0
        self._ensure_event_visible()
        self.refresh()

    def cut_event(self):
        items = self.events.get(self.key(), [])
        if 0 <= self.sel_event < len(items):
            self._moving = items[self.sel_event]
            self.remove(self.sel_event)
            ui.toast("evento cortado: elige otro dia y pulsa Ctrl+V")

    def paste_event(self):
        text = getattr(self, "_moving", None)
        if text:
            self._moving = None
            self.add(text)

    def add(self, text):
        clean = str(text).strip()
        if not clean:
            return
        k = self.key()
        items = self.events.setdefault(k, [])
        items.append(clean)
        self.field.set("")
        self.sel_event = self._sort_day(items, len(items) - 1)
        self._ensure_event_visible(len(items))
        self.save()
        self.refresh()
        _sfx("notify")

    def remove(self, idx=None):
        k = self.key()
        items = self.events.get(k, [])
        if not items:
            return
        if idx is None:
            idx = self.sel_event
        if 0 <= idx < len(items):
            del items[idx]
            if not items:
                self.events.pop(k, None)
                self.sel_event = -1
            else:
                self.sel_event = min(idx, len(items) - 1)
            self.save()
            self.refresh()
            _sfx("click")

    def move(self, d):
        m = self.month + d
        y = self.year
        while m < 1:
            m += 12
            y -= 1
        while m > 12:
            m -= 12
            y += 1
        if y < 1:
            y, m = 1, 1
        elif y > 9999:
            y, m = 9999, 12
        self.year, self.month = y, m
        self.day = min(self.day, days_in(self.year, self.month))
        self.sel_event = 0
        self.agenda_top = 0
        self.refresh()
        _sfx("click")

    def go_today(self):
        self.today = time.localtime()[:3]
        self.year, self.month, self.day = self.today
        self.sel_event = 0
        self.agenda_top = 0
        self.refresh()
        _sfx("click")

    def _shift_day(self, delta):
        y, m, d = self.year, self.month, self.day + delta
        while d < 1:
            m -= 1
            if m < 1:
                m = 12
                y -= 1
            if y < 1:
                y, m, d = 1, 1, 1
                break
            d += days_in(y, m)
        while d > days_in(y, m):
            d -= days_in(y, m)
            m += 1
            if m > 12:
                m = 1
                y += 1
            if y > 9999:
                y, m, d = 9999, 12, 31
                break
        self.year, self.month, self.day = y, m, d
        self.sel_event = 0
        self.agenda_top = 0
        self.refresh()
        _sfx("click")

    def _layout(self, w, h):
        w = max(280, int(w))
        h = max(240, int(h))
        pad = 14
        gap = 12
        inner_w = w - pad * 2

        # Top header bar
        hdr_h = 40
        self._hdr_rect = pygame.Rect(pad, 10, inner_w, hdr_h)

        prev_w = 32
        today_w = 54 if w >= 400 else 44
        next_w = 32
        pill_w = prev_w + today_w + next_w
        pill_h = 30
        px = self._hdr_rect.right - pill_w
        py = self._hdr_rect.y + (hdr_h - pill_h) // 2
        self._nav_pill = pygame.Rect(px, py, pill_w, pill_h)
        self._nav_rects = {
            "prev": pygame.Rect(px, py, prev_w, pill_h),
            "today": pygame.Rect(px + prev_w, py, today_w, pill_h),
            "next": pygame.Rect(px + prev_w + today_w, py, next_w, pill_h),
        }

        body_y = self._hdr_rect.bottom + 8
        body_h = max(160, h - body_y - pad)

        if w >= 540:
            cal_w = int((inner_w - gap) * 0.60)
            cal_w = max(300, min(cal_w, inner_w - gap - 210))
            ag_w = inner_w - gap - cal_w
            self._cal_rect = pygame.Rect(pad, body_y, cal_w, body_h)
            self._agenda_rect = pygame.Rect(self._cal_rect.right + gap, body_y, ag_w, body_h)
        else:
            cal_h = max(150, int((body_h - gap) * 0.56))
            ag_h = max(96, body_h - gap - cal_h)
            self._cal_rect = pygame.Rect(pad, body_y, inner_w, cal_h)
            self._agenda_rect = pygame.Rect(pad, self._cal_rect.bottom + gap, inner_w, ag_h)

        # Calendar inner grid
        cr = self._cal_rect
        c_pad = 10 if cr.w >= 340 else 6
        wk_h = 22 if cr.h >= 220 else 18
        self._wk_y = cr.y + 8
        self._wk_div_y = self._wk_y + wk_h + 2
        gx = cr.x + c_pad
        gy = self._wk_div_y + 6
        gw = max(140, cr.w - c_pad * 2)
        gh = max(108, cr.bottom - c_pad - gy)
        self._grid_rect = pygame.Rect(gx, gy, gw, gh)

        cell_w = gw // 7
        cell_h = gh // 6
        off_x = gx + (gw - cell_w * 7) // 2
        off_y = gy + (gh - cell_h * 6) // 2
        cgap = 3 if cell_w >= 44 and cell_h >= 40 else 2
        self._cell_rects = []
        for k in range(42):
            col = k % 7
            row = k // 7
            self._cell_rects.append(
                pygame.Rect(
                    off_x + col * cell_w + cgap,
                    off_y + row * cell_h + cgap,
                    max(14, cell_w - cgap * 2),
                    max(14, cell_h - cgap * 2),
                )
            )

        # Agenda inner layout
        ar = self._agenda_rect
        a_pad = 12 if ar.w >= 250 else 8
        self._agenda_hdr_h = 52 if ar.h >= 210 else 38
        comp_h = 32
        btn_w = 34
        fy = ar.bottom - a_pad - comp_h
        fw = max(60, ar.w - a_pad * 2 - btn_w - 6)
        self.field.rect = pygame.Rect(ar.x + a_pad, fy, fw, comp_h)
        self.add_btn.rect = pygame.Rect(self.field.rect.right + 6, fy, btn_w, comp_h)

        list_y = ar.y + self._agenda_hdr_h + 6
        list_h = max(AGENDA_ROW_H, fy - 8 - list_y)
        self._agenda_list_rect = pygame.Rect(ar.x + a_pad, list_y, max(60, ar.w - a_pad * 2), list_h)
        self._agenda_vis = max(1, (list_h + AGENDA_GAP) // (AGENDA_ROW_H + AGENDA_GAP))
        self._clamp_agenda_scroll(len(self.events.get(self.key(), [])))

    def resized(self, w, h):
        self._layout(w, h)

    def tick(self, now_ms):
        return False

    def _cell_date(self, k, first, ndays):
        d = k - first + 1
        if d < 1:
            pm = self.month - 1
            py = self.year
            if pm < 1:
                pm, py = 12, py - 1
            if py < 1:
                return 0, 0, 0, False
            return py, pm, days_in(py, pm) + d, False
        if d > ndays:
            nm = self.month + 1
            ny = self.year
            if nm > 12:
                nm, ny = 1, ny + 1
            if ny > 9999:
                return 0, 0, 0, False
            return ny, nm, d - ndays, False
        return self.year, self.month, d, True

    def _month_event_count(self):
        prefix = "%04d-%02d-" % (self.year, self.month)
        total = 0
        for k, v in self.events.items():
            if k.startswith(prefix):
                total += len(v)
        return total

    def _agenda_row_rects(self, items):
        lr = self._agenda_list_rect
        n = len(items)
        scroll_pad = 10 if n > self._agenda_vis else 0
        rw = max(40, lr.w - scroll_pad)
        out = []
        for slot in range(self._agenda_vis):
            idx = self.agenda_top + slot
            if idx >= n:
                break
            ry = lr.y + slot * (AGENDA_ROW_H + AGENDA_GAP)
            row_r = pygame.Rect(lr.x, ry, rw, AGENDA_ROW_H)
            del_r = pygame.Rect(row_r.right - 28, row_r.y + (AGENDA_ROW_H - 22) // 2, 22, 22)
            out.append((idx, items[idx], row_r, del_r))
        return out

    def _draw_nav(self, surf, dark, contrast):
        nr = self._nav_pill
        pill_bg = T.FIELD if contrast else (T.BUTTON if dark else (255, 255, 255))
        ui.box(surf, nr, pill_bg, T.FIELD_BORDER, 10)

        f_hoy = ui.font(12, bold=True)
        for key in ("prev", "today", "next"):
            r = self._nav_rects[key]
            is_down = self.down_nav == key
            is_hov = self.hover_nav == key
            if is_down:
                ui.box(surf, r.inflate(-4, -4), T.SELECT, None, 7)
            elif is_hov:
                ui.box(surf, r.inflate(-4, -4), T.BUTTON_HI, None, 7)

            if key == "today":
                on_today = (self.year, self.month, self.day) == self.today
                fg = T.MUTED if on_today else T.ACCENT
                if contrast:
                    fg = T.TEXT
                ui.text(surf, "Hoy", r.centerx, r.y + (r.h - f_hoy.get_height()) // 2, fg, f_hoy, center=True)
            else:
                cx, cy = r.centerx, r.centery
                col = T.TEXT
                if key == "prev":
                    pts = [(cx + 3, cy - 5), (cx - 3, cy), (cx + 3, cy + 5)]
                else:
                    pts = [(cx - 3, cy - 5), (cx + 3, cy), (cx - 3, cy + 5)]
                pygame.draw.lines(surf, col, False, pts, 2)

        # Hairline separators inside nav pill
        r_prev = self._nav_rects["prev"]
        r_today = self._nav_rects["today"]
        pygame.draw.line(surf, T.DIVIDER, (r_prev.right, nr.y + 6), (r_prev.right, nr.bottom - 6))
        pygame.draw.line(surf, T.DIVIDER, (r_today.right, nr.y + 6), (r_today.right, nr.bottom - 6))

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        dark = glass.is_dark()
        contrast = glass.is_contrast()
        card_tint = None if (dark or contrast) else (255, 255, 255, 232)
        card_alpha = 192 if dark else 222

        # Top header: Month + Year + month count badge + < Hoy > pills
        hr = self._hdr_rect
        title_sz = 20 if hr.w >= 460 else 17
        f_title = ui.font(title_sz, bold=True)
        title_str = "%s %d" % (MONTHS[self.month - 1], self.year)
        max_title_w = max(80, self._nav_pill.x - hr.x - 14)
        tw = ui.text(
            surf, title_str, hr.x + 2, hr.y + (hr.h - f_title.get_height()) // 2,
            T.TEXT, f_title, max_w=max_title_w,
        )

        m_count = self._month_event_count()
        if m_count > 0:
            badge_str = "%d %s" % (m_count, "evento" if m_count == 1 else "eventos")
            f_badge = ui.font(11, bold=True)
            bw = ui.width(badge_str, f_badge) + 14
            bx = hr.x + 2 + tw + 10
            if bx + bw <= self._nav_pill.x - 10:
                br = pygame.Rect(bx, hr.y + (hr.h - 20) // 2, bw, 20)
                b_bg = T.FIELD if contrast else T.SELECT
                b_fg = T.TEXT if contrast else T.TEXT
                ui.box(surf, br, b_bg, T.FIELD_BORDER if contrast else None, 10)
                ui.text(surf, badge_str, br.centerx, br.y + (20 - f_badge.get_height()) // 2, b_fg, f_badge, center=True)

        self._draw_nav(surf, dark, contrast)

        # Left/top Liquid Glass Calendar card
        cr = self._cal_rect
        surf.blit(glass.panel(cr.w, cr.h, 14, card_alpha, tint=card_tint, border=True), cr.topleft)

        # Crisp weekday header
        f_wk = ui.font(12 if cr.w >= 340 else 11, bold=True)
        col_w = self._grid_rect.w // 7
        off_x = self._grid_rect.x + (self._grid_rect.w - col_w * 7) // 2
        for i, name in enumerate(DAYS):
            wx = off_x + i * col_w + col_w // 2
            w_col = T.MUTED if i < 5 else (T.MUTED if contrast else (T.RED if not dark else (228, 128, 124)))
            ui.text(surf, name, wx, self._wk_y, w_col, f_wk, center=True)
        pygame.draw.line(surf, T.DIVIDER, (cr.x + 10, self._wk_div_y), (cr.right - 10, self._wk_div_y))

        # Month grid cells
        first = weekday(self.year, self.month, 1)
        ndays = days_in(self.year, self.month)
        dots = _dot_colors(dark, contrast)
        ty, tm, td = self.today

        for k, r in enumerate(self._cell_rects):
            cy, cm, cd, in_month = self._cell_date(k, first, ndays)
            if cy == 0:
                continue
            is_today = (cy, cm, cd) == (ty, tm, td)
            chosen = in_month and cd == self.day
            is_hov = k == self.hover_day
            is_wknd = (k % 7) >= 5

            # Cell background + selected-day highlight ring
            rad = min(10, r.w // 3, r.h // 3)
            if chosen:
                fill = T.SELECT
                ui.box(surf, r, fill, T.ACCENT, rad)
                if r.w >= 26 and r.h >= 26:
                    ui.box(surf, r.inflate(-2, -2), None, T.ACCENT, max(2, rad - 1))
            elif is_hov:
                fill = T.BUTTON_HI
                ui.box(surf, r, fill, T.FIELD_BORDER if contrast else None, rad)
            elif in_month:
                if contrast:
                    fill = T.FIELD
                elif is_wknd:
                    fill = (35, 39, 49) if dark else (245, 247, 252)
                else:
                    fill = T.FIELD
                ui.box(surf, r, fill, T.DIVIDER if contrast else None, rad)
            else:
                fill = (26, 29, 38) if dark else ((0, 0, 0) if contrast else (248, 250, 253))
                pygame.draw.rect(surf, fill, r, 0, rad)

            # Day number + today accent circle
            compact = r.h < 38 or r.w < 38
            f_day = ui.font(12 if compact else 14, bold=(is_today or chosen))
            fh = f_day.get_height()
            cx = r.centerx
            if is_today:
                cir_r = min(13 if not compact else 9, max(7, (min(r.w, r.h) - (10 if not compact else 6)) // 2))
                cir_y = r.y + cir_r + (5 if not compact else 3)
                if cir_y + cir_r > r.bottom - 6:
                    cir_y = r.centery - (2 if not compact else 1)
                pygame.draw.circle(surf, T.ACCENT, (cx, cir_y), cir_r)
                num_col = T.ACCENT_TEXT
                num_y = cir_y - fh // 2
            else:
                num_y = r.y + (7 if not compact else max(2, (r.h - fh) // 2 - 2))
                if not in_month:
                    num_col = T.MUTED
                elif chosen:
                    num_col = T.TEXT
                elif is_wknd and not contrast:
                    num_col = T.MUTED
                else:
                    num_col = T.TEXT
            ui.text(surf, str(cd), cx, num_y, num_col, f_day, center=True)

            # Colored event dot indicators
            ev_list = self.events.get("%04d-%02d-%02d" % (cy, cm, cd))
            if ev_list:
                n_ev = len(ev_list)
                shown_dots = min(n_ev, 4 if r.w >= 44 else 3)
                dot_r = 3 if (r.w >= 44 and r.h >= 40) else 2
                dot_sp = dot_r * 2 + 3
                start_dx = cx - ((shown_dots - 1) * dot_sp) // 2
                dot_y = r.bottom - (7 if not compact else 4)
                for j in range(shown_dots):
                    dcol = dots[j % len(dots)] if in_month else T.MUTED
                    pygame.draw.circle(surf, dcol, (start_dx + j * dot_sp, dot_y), dot_r)

        # Right/bottom Liquid Glass Agenda panel
        ar = self._agenda_rect
        surf.blit(glass.panel(ar.w, ar.h, 14, card_alpha, tint=card_tint, border=True), ar.topleft)

        a_pad = 12 if ar.w >= 250 else 8
        is_sel_today = (self.year, self.month, self.day) == (ty, tm, td)
        items = self.events.get(self.key(), [])

        f_ag_title = ui.font(16 if ar.w >= 250 else 14, bold=True)
        f_ag_sub = ui.font(12)
        day_label = "%d de %s" % (self.day, MONTHS[self.month - 1].lower())
        if self.year != ty:
            day_label = "%s %d" % (day_label, self.year)

        hoy_w = 0
        if is_sel_today:
            hoy_w = ui.width("Hoy", ui.font(11, bold=True)) + 18
        max_ag_tw = max(40, ar.w - a_pad * 2 - hoy_w)
        ui.text(surf, day_label, ar.x + a_pad, ar.y + 10, T.TEXT, f_ag_title, max_w=max_ag_tw)

        if is_sel_today:
            f_hoy = ui.font(11, bold=True)
            hw = ui.width("Hoy", f_hoy) + 12
            hr_pill = pygame.Rect(ar.right - a_pad - hw, ar.y + 10, hw, 20)
            ui.box(surf, hr_pill, T.ACCENT, None, 10)
            ui.text(surf, "Hoy", hr_pill.centerx, hr_pill.y + (20 - f_hoy.get_height()) // 2, T.ACCENT_TEXT, f_hoy, center=True)

        if self._agenda_hdr_h >= 46:
            wk_name = WEEKDAYS_FULL[weekday(self.year, self.month, self.day)]
            cnt_txt = "Sin eventos" if not items else ("%d evento" % len(items) if len(items) == 1 else "%d eventos" % len(items))
            ui.text(surf, "%s  •  %s" % (wk_name, cnt_txt), ar.x + a_pad, ar.y + 31, T.MUTED, f_ag_sub, max_w=ar.w - a_pad * 2)

        div_y = ar.y + self._agenda_hdr_h
        pygame.draw.line(surf, T.DIVIDER, (ar.x + a_pad, div_y), (ar.right - a_pad, div_y))

        # Agenda events or empty state
        lr = self._agenda_list_rect
        if not items:
            if lr.h >= 54:
                f_empty = ui.font(13, bold=True)
                f_hint = ui.font(12)
                ey = lr.centery - (f_empty.get_height() + f_hint.get_height() + 4) // 2
                ui.text(surf, "Sin eventos", lr.centerx, ey, T.MUTED, f_empty, max_w=lr.w - 12, center=True)
                ui.text(surf, "Escribe abajo para anadir uno", lr.centerx, ey + f_empty.get_height() + 4, T.MUTED, f_hint, max_w=lr.w - 12, center=True)
        else:
            f_row = ui.font(13)
            for idx, ev_text, row_r, del_r in self._agenda_row_rects(items):
                is_sel = idx == self.sel_event
                is_hov = idx == self.hover_event
                if is_sel:
                    r_fill = T.SELECT
                    r_border = T.ACCENT
                elif is_hov:
                    r_fill = T.BUTTON_HI if dark else T.BUTTON
                    r_border = T.FIELD_BORDER
                else:
                    r_fill = T.FIELD
                    r_border = T.FIELD_BORDER
                ui.box(surf, row_r, r_fill, r_border, 9)

                # Colored event dot / accent bar
                dcol = dots[idx % len(dots)]
                pygame.draw.circle(surf, dcol, (row_r.x + 14, row_r.centery), 4)

                # Event title
                max_ew = max(24, del_r.x - (row_r.x + 26) - 6)
                ty_row = row_r.y + (row_r.h - f_row.get_height()) // 2
                ui.text(surf, ev_text, row_r.x + 26, ty_row, T.TEXT, f_row, max_w=max_ew)

                # Delete button (×)
                if idx == self.hover_del:
                    ui.box(surf, del_r, T.RED, T.FIELD_BORDER if contrast else None, 6)
                    d_fg = (255, 255, 255)
                else:
                    d_fg = T.MUTED
                dx, dy = del_r.centerx, del_r.centery
                pygame.draw.line(surf, d_fg, (dx - 4, dy - 4), (dx + 4, dy + 4), 2)
                pygame.draw.line(surf, d_fg, (dx - 4, dy + 4), (dx + 4, dy - 4), 2)

            if len(items) > self._agenda_vis:
                track_h = max(12, lr.h - 4)
                sb_h = max(18, track_h * self._agenda_vis // len(items))
                sb_y = lr.y + 2 + (track_h - sb_h) * self.agenda_top // max(1, len(items) - self._agenda_vis)
                pygame.draw.rect(surf, T.MUTED, (lr.right - 5, sb_y, 4, sb_h), 0, 2)

        # Inline composer ("Anadir evento" Field + "+" Button)
        self.form.draw(surf)

    def _update_hover(self, pos):
        nh_nav = None
        nh_day = -1
        nh_ev = -1
        nh_del = -1
        if pos is not None:
            for key, r in self._nav_rects.items():
                if r.collidepoint(pos):
                    nh_nav = key
                    break
            if nh_nav is None and self._grid_rect.collidepoint(pos):
                for k, r in enumerate(self._cell_rects):
                    if r.collidepoint(pos):
                        nh_day = k
                        break
            if nh_nav is None and nh_day < 0 and self._agenda_list_rect.collidepoint(pos):
                items = self.events.get(self.key(), [])
                for idx, _, row_r, del_r in self._agenda_row_rects(items):
                    if row_r.collidepoint(pos):
                        nh_ev = idx
                        if del_r.collidepoint(pos):
                            nh_del = idx
                        break
        changed = (
            nh_nav != self.hover_nav
            or nh_day != self.hover_day
            or nh_ev != self.hover_event
            or nh_del != self.hover_del
        )
        self.hover_nav = nh_nav
        self.hover_day = nh_day
        self.hover_event = nh_ev
        self.hover_del = nh_del
        return changed

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            changed = self._update_hover(pos)
            if self.form.event(ev, pos):
                changed = True
            return changed

        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button in (4, 5):
                if pos is not None and self._agenda_rect.collidepoint(pos):
                    items = self.events.get(self.key(), [])
                    if len(items) > self._agenda_vis:
                        old_top = self.agenda_top
                        self.agenda_top += -1 if ev.button == 4 else 1
                        self._clamp_agenda_scroll(len(items))
                        self._update_hover(pos)
                        return self.agenda_top != old_top
                return False

            if ev.button == 1 and pos is not None:
                # Navigation pills (<, Hoy, >)
                for key, r in self._nav_rects.items():
                    if r.collidepoint(pos):
                        self.field.focus = False
                        self.down_nav = key
                        return True

                # Calendar day cells
                if self._grid_rect.collidepoint(pos):
                    first = weekday(self.year, self.month, 1)
                    ndays = days_in(self.year, self.month)
                    for k, r in enumerate(self._cell_rects):
                        if r.collidepoint(pos):
                            cy, cm, cd, _ = self._cell_date(k, first, ndays)
                            if cy > 0:
                                self.field.focus = False
                                self.year, self.month, self.day = cy, cm, cd
                                self.sel_event = 0
                                self.agenda_top = 0
                                self.refresh()
                                _sfx("click")
                                return True

                # Agenda event rows & delete buttons
                if self._agenda_list_rect.collidepoint(pos):
                    self.field.focus = False
                    items = self.events.get(self.key(), [])
                    for idx, _, row_r, del_r in self._agenda_row_rects(items):
                        if row_r.collidepoint(pos):
                            if del_r.collidepoint(pos):
                                self.remove(idx)
                                return True
                            now = time.ticks_ms()
                            last = getattr(self, "_last_ev_click", (0, -1))
                            self._last_ev_click = (now, idx)
                            if last[1] == idx and time.ticks_diff(now, last[0]) < 420:
                                self.edit(idx)
                                return True
                            self.sel_event = idx
                            _sfx("click")
                            return True

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down_nav is not None:
            btn = self.down_nav
            self.down_nav = None
            r = self._nav_rects.get(btn)
            if pos is not None and r is not None and r.collidepoint(pos):
                if btn == "prev":
                    self.move(-1)
                elif btn == "next":
                    self.move(1)
                elif btn == "today":
                    self.go_today()
            return True

        if self.form.event(ev, pos):
            return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE and self.field.focus:
                self.field.focus = False
                return True
            if ui.ctrl(ev) and k == pygame.K_n:
                self.field.focus = True
                return True
            if ui.ctrl(ev) and k == pygame.K_g:
                self.ask_date()
                return True
            if ui.ctrl(ev) and k == pygame.K_f:
                self.search()
                return True
            if ui.ctrl(ev) and k == pygame.K_x and not self.field.focus:
                self.cut_event()
                return True
            if ui.ctrl(ev) and k == pygame.K_v and not self.field.focus and getattr(self, "_moving", None):
                self.paste_event()
                return True
            if not self.field.focus:
                if k == pygame.K_LEFT:
                    self._shift_day(-1)
                    return True
                if k == pygame.K_RIGHT:
                    self._shift_day(1)
                    return True
                if k == pygame.K_UP:
                    self._shift_day(-7)
                    return True
                if k == pygame.K_DOWN:
                    self._shift_day(7)
                    return True
                if k in (pygame.K_t, pygame.K_h):
                    self.go_today()
                    return True
                if k in (pygame.K_F2, pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", -1)):
                    self.edit()
                    return True
                if k in (pygame.K_DELETE, pygame.K_BACKSPACE):
                    items = self.events.get(self.key(), [])
                    if 0 <= self.sel_event < len(items):
                        self.remove(self.sel_event)
                        return True
                if k == pygame.K_PAGEUP:
                    self.move(-1)
                    return True
                if k == pygame.K_PAGEDOWN:
                    self.move(1)
                    return True

        return False
