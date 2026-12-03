# pyos-app
# name: Tareas
# icon: tareas
# mode: window
#
# A macOS Reminders-inspired to-do list, saved in /disk/Documentos/tareas.txt
# ("[x] " marks done ones). Double click or Space marks a task done; F2 or
# Enter edits it, Alt+Up/Down moves it, Delete removes it and Ctrl+Z brings
# it back; right click for a menu.
import os
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

PATH = "/disk/Documentos/tareas.txt"
TABS = (("todas", "Todas"), ("pendientes", "Pendientes"), ("hechas", "Hechas"))
ROW_H = 42
ROW_GAP = 6


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _parse_priority(text):
    """Return (level, display_text) for optional leading '!' priority markers."""
    n = 0
    while n < len(text) and n < 3 and text[n] == "!":
        n += 1
    if n > 0 and n < len(text) and text[n] == " ":
        rest = text[n + 1:].lstrip()
        if rest:
            return n, rest
    return 0, text


class App(Base):
    title = "Tareas"
    size = (480, 500)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self.items = []
        self._load()

        self.filter = "todas"
        self.selected = 0 if self.items else -1
        self.top = 0
        self.hover_row = -1
        self.hover_chk = -1
        self.hover_del = -1
        self.hover_tab = None
        self._last_click = (0, -1)

        self._prog_vis = self._target_progress()
        self._last_tick = None

        self.form = ui.Form()
        self.field = self.form.add(
            ui.Field((14, 14, 340, 32), "", self.add, placeholder="Nueva tarea... (! urgente)")
        )
        self.add_btn = self.form.add(
            ui.Button((362, 14, 104, 32), "Anadir", lambda: self.add(self.field.text), primary=True)
        )
        self.clear_btn = self.form.add(
            ui.Button((340, 64, 114, 26), "Limpiar hechas", self.clear_done)
        )

        self._summary_rect = pygame.Rect(14, 56, 452, 64)
        self._tabs_rect = pygame.Rect(14, 128, 452, 30)
        self._list_rect = pygame.Rect(14, 168, 452, 318)
        self._row_h = ROW_H
        self._vis_rows = 6

        win_w = getattr(win, "w", None) or self.size[0]
        win_h = getattr(win, "h", None) or self.size[1]
        self._layout(win_w, win_h)

    def _load(self):
        try:
            with open(PATH) as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if not line:
                        continue
                    if line.startswith("[x] ") or line.startswith("[X] "):
                        self.items.append([True, line[4:]])
                    elif line.startswith("[ ] "):
                        self.items.append([False, line[4:]])
                    else:
                        self.items.append([False, line])
        except OSError:
            pass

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
                for done, text in self.items:
                    f.write(("[x] " if done else "[ ] ") + text + "\n")
        except OSError:
            pass

    def _layout(self, w, h):
        w = max(220, int(w))
        h = max(180, int(h))
        pad = 10 if (h < 260 or w < 300) else 14
        inner_w = max(120, w - pad * 2)

        f_btn = ui.FONT()
        btn_h = max(32, f_btn.get_height() + 14)
        btn_w = max(78 if w < 340 else 86, min(inner_w // 2, ui.width("Anadir", f_btn) + 24))
        self.field.rect = pygame.Rect(pad, pad, max(80, inner_w - btn_w - 8), btn_h)
        self.add_btn.rect = pygame.Rect(self.field.rect.right + 8, pad, btn_w, btn_h)

        sum_y = pad + btn_h + 10
        clear_h = max(26, f_btn.get_height() + 10)
        sum_h = max(64, clear_h + 38)
        self._summary_rect = pygame.Rect(pad, sum_y, inner_w, sum_h)
        clear_w = max(98 if w < 360 else 114, min(inner_w // 2, ui.width("Limpiar hechas", f_btn) + 20))
        self.clear_btn.rect = pygame.Rect(
            self._summary_rect.right - clear_w - 10,
            self._summary_rect.y + 8,
            clear_w,
            clear_h,
        )

        tabs_y = sum_y + sum_h + 8
        tabs_h = max(30, f_btn.get_height() + 14)
        self._tabs_rect = pygame.Rect(pad, tabs_y, inner_w, tabs_h)

        list_y = tabs_y + tabs_h + 10
        self._row_h = max(ROW_H, ui.font(13).get_height() + 24)
        list_h = max(self._row_h, h - list_y - pad)
        self._list_rect = pygame.Rect(pad, list_y, inner_w, list_h)
        self._vis_rows = max(1, (list_h + ROW_GAP) // (self._row_h + ROW_GAP))
        self._clamp_scroll()

    def resized(self, w, h):
        self._layout(w, h)

    def _counts(self):
        total = len(self.items)
        done = 0
        for d, _ in self.items:
            if d:
                done += 1
        return total, done, total - done

    def _target_progress(self):
        total, done, _ = self._counts()
        if total <= 0:
            return 0.0
        return done / float(total)

    def _start_prog_anim(self):
        self._last_tick = time.ticks_ms()

    def tick(self, now_ms):
        target = self._target_progress()
        diff = target - self._prog_vis
        if abs(diff) < 0.003:
            if self._prog_vis != target:
                self._prog_vis = target
                self._last_tick = None
                return True
            self._last_tick = None
            return False
        if self._last_tick is None:
            dt = 16
        else:
            dt = time.ticks_diff(now_ms, self._last_tick)
            if dt < 1:
                dt = 1
            elif dt > 100:
                dt = 100
        self._last_tick = now_ms
        step = min(1.0, dt * 0.016)
        self._prog_vis += diff * step
        return True

    def _filtered(self):
        if self.filter == "pendientes":
            return [(i, d, t) for i, (d, t) in enumerate(self.items) if not d]
        if self.filter == "hechas":
            return [(i, d, t) for i, (d, t) in enumerate(self.items) if d]
        return [(i, d, t) for i, (d, t) in enumerate(self.items)]

    def _vis_pos(self, vis):
        for k, (ri, _, _) in enumerate(vis):
            if ri == self.selected:
                return k
        return -1

    def _clamp_scroll(self, vis=None):
        if vis is None:
            vis = self._filtered()
        max_top = max(0, len(vis) - self._vis_rows)
        if self.top > max_top:
            self.top = max_top
        if self.top < 0:
            self.top = 0

    def _ensure_visible(self, vis=None):
        if vis is None:
            vis = self._filtered()
        self._clamp_scroll(vis)
        k = self._vis_pos(vis)
        if k >= 0:
            if k < self.top:
                self.top = k
            elif k >= self.top + self._vis_rows:
                self.top = k - self._vis_rows + 1

    def set_filter(self, key):
        if key == self.filter:
            return
        self.filter = key
        self.top = 0
        self.hover_row = -1
        self.hover_chk = -1
        self.hover_del = -1
        vis = self._filtered()
        if vis and self._vis_pos(vis) < 0:
            self.selected = vis[0][0]
        elif not vis:
            self.selected = -1
        _sfx("click")

    def _snap(self):
        self._undo = getattr(self, "_undo", [])
        self._undo.append([list(it) for it in self.items])
        if len(self._undo) > 30:
            del self._undo[0]

    def undo(self):
        if not getattr(self, "_undo", None):
            ui.toast("nada que deshacer")
            return
        self.items = self._undo.pop()
        self.selected = min(self.selected, len(self.items) - 1)
        self._clamp_scroll()
        self._start_prog_anim()
        self.save()
        _sfx("click")

    def edit_item(self, idx):
        if not (0 <= idx < len(self.items)):
            return

        def done(text):
            clean = (text or "").replace("\r", " ").replace("\n", " ").strip()
            if clean and 0 <= idx < len(self.items) and clean != self.items[idx][1]:
                self._snap()
                self.items[idx][1] = clean
                self.save()
        ui.ask("Editar tarea", "Texto de la tarea (! al principio: urgente):", self.items[idx][1], done)

    def move_item(self, idx, d):
        j = idx + d
        if 0 <= idx < len(self.items) and 0 <= j < len(self.items):
            self._snap()
            self.items[idx], self.items[j] = self.items[j], self.items[idx]
            self.selected = j
            self._ensure_visible()
            self.save()

    def item_menu(self, idx):
        from desktop import wm
        done = self.items[idx][0]
        items = [("Marcar como pendiente" if done else "Marcar como hecha", lambda: self.toggle_item(idx)),
                 ("Editar (F2)", lambda: self.edit_item(idx)),
                 ("Subir (Alt+Arriba)", lambda: self.move_item(idx, -1)),
                 ("Bajar (Alt+Abajo)", lambda: self.move_item(idx, 1)),
                 None,
                 ("Copiar el texto", lambda: __import__("desktop.clipboard").clipboard.set(self.items[idx][1])),
                 ("Borrar (Supr)", lambda: self.delete_item(idx))]
        wm.wm.context_menu(wm.wm.mouse, items)

    def add(self, text):
        clean = text.replace("\r", " ").replace("\n", " ").strip()
        if not clean:
            return
        self.items.append([False, clean])
        self.field.set("")
        if self.filter == "hechas":
            self.filter = "todas"
        self.selected = len(self.items) - 1
        self._ensure_visible()
        self._start_prog_anim()
        self.save()
        _sfx("click")

    def toggle_item(self, idx):
        if not (0 <= idx < len(self.items)):
            return
        vis_before = self._filtered()
        old_k = self._vis_pos(vis_before)
        new_done = not self.items[idx][0]
        self.items[idx][0] = new_done
        _sfx("point" if new_done else "click")
        self._start_prog_anim()
        self.save()

        vis_after = self._filtered()
        if self._vis_pos(vis_after) < 0:
            if vis_after:
                nk = min(max(0, old_k), len(vis_after) - 1)
                self.selected = vis_after[nk][0]
            else:
                self.selected = -1
        self._ensure_visible(vis_after)

    def delete_item(self, idx):
        if not (0 <= idx < len(self.items)):
            return
        vis_before = self._filtered()
        old_k = -1
        for k, (ri, _, _) in enumerate(vis_before):
            if ri == idx:
                old_k = k
                break
        self._snap()
        del self.items[idx]
        if self.selected == idx:
            vis_after = self._filtered()
            if vis_after:
                nk = min(max(0, old_k), len(vis_after) - 1)
                self.selected = vis_after[nk][0]
            else:
                self.selected = -1
        elif self.selected > idx:
            self.selected -= 1
        self.hover_row = -1
        self.hover_chk = -1
        self.hover_del = -1
        _sfx("click")
        self._start_prog_anim()
        self.save()
        self._ensure_visible()

    def clear_done(self):
        if not any(d for d, _ in self.items):
            return
        self._snap()
        old_sel = self.selected
        new_items = []
        new_sel = -1
        for idx, item in enumerate(self.items):
            if not item[0]:
                if idx == old_sel:
                    new_sel = len(new_items)
                new_items.append(item)
        self.items = new_items
        self.selected = new_sel
        if self.selected < 0:
            vis = self._filtered()
            if vis:
                self.selected = vis[0][0]
        self.hover_row = -1
        self.hover_chk = -1
        self.hover_del = -1
        self._start_prog_anim()
        self.save()
        self._ensure_visible()

    def _tab_rects(self):
        tr = self._tabs_rect
        inner_x = tr.x + 3
        inner_w = max(30, tr.w - 6)
        n = len(TABS)
        seg_w = inner_w // n
        out = []
        for i, (key, label) in enumerate(TABS):
            sx = inner_x + i * seg_w
            sw = (inner_x + inner_w - sx) if i == n - 1 else seg_w
            out.append((key, label, pygame.Rect(sx, tr.y + 3, sw, tr.h - 6)))
        return out

    def _row_rects(self, vis):
        lr = self._list_rect
        rh = self._row_h
        scroll_pad = 10 if len(vis) > self._vis_rows else 0
        rw = max(40, lr.w - scroll_pad)
        out = []
        for slot in range(self._vis_rows):
            k = self.top + slot
            if k >= len(vis):
                break
            ri, done, text = vis[k]
            ry = lr.y + slot * (rh + ROW_GAP)
            row_r = pygame.Rect(lr.x, ry, rw, rh)
            chk_r = pygame.Rect(row_r.x + 6, row_r.y + 5, 32, rh - 10)
            del_r = pygame.Rect(row_r.right - 32, row_r.y + (rh - 24) // 2, 24, 24)
            out.append((k, ri, done, text, row_r, chk_r, del_r))
        return out

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        dark = glass.is_dark()
        contrast = glass.is_contrast()

        # Summary card (Liquid Glass)
        sr = self._summary_rect
        tint = None if (dark or contrast) else (255, 255, 255, 235)
        alpha = 190 if dark else 220
        surf.blit(glass.panel(sr.w, sr.h, 12, alpha, tint=tint, border=True), sr.topleft)

        total, done, left = self._counts()
        f_title = ui.font(14, bold=True)
        f_sub = ui.font(12)
        summary_txt = "%d/%d completadas" % (done, total)
        max_sum_w = max(40, self.clear_btn.rect.x - sr.x - 18)
        ui.text(surf, summary_txt, sr.x + 12, sr.y + 11, T.TEXT, f_title, max_w=max_sum_w)

        if total > 0:
            pct_txt = "%d%%" % int(round(100.0 * done / total))
            sum_w = min(max_sum_w, ui.width(summary_txt, f_title))
            pill_x = sr.x + 18 + sum_w
            pill_h = max(20, f_sub.get_height() + 4)
            pill_w = ui.width(pct_txt, f_sub) + 14
            if pill_x + pill_w < self.clear_btn.rect.x - 6:
                all_done = done == total
                pill_bg = T.GREEN if all_done else T.SELECT
                pill_fg = (255, 255, 255) if all_done else T.TEXT
                pill_r = pygame.Rect(pill_x, sr.y + 10, pill_w, pill_h)
                ui.box(surf, pill_r, pill_bg, T.FIELD_BORDER if contrast else None, pill_h // 2)
                ui.text(surf, pct_txt, pill_r.centerx, pill_r.y + (pill_h - f_sub.get_height()) // 2, pill_fg, f_sub, center=True)

        # Progress bar
        bar_r = pygame.Rect(sr.x + 12, sr.bottom - 18, max(20, sr.w - 24), 8)
        track_bg = (52, 56, 70) if dark else ((40, 40, 40) if contrast else (228, 233, 242))
        pygame.draw.rect(surf, track_bg, bar_r, 0, 4)
        if contrast:
            ui.box(surf, bar_r, None, T.FIELD_BORDER, 4)
        fill_w = int(round(bar_r.w * max(0.0, min(1.0, self._prog_vis))))
        if fill_w > 0:
            fill_w = max(min(bar_r.w, 8), fill_w)
            bar_col = T.GREEN if (total > 0 and done == total) else T.ACCENT
            fill_rad = min(4, fill_w // 2, bar_r.h // 2)
            pygame.draw.rect(surf, bar_col, (bar_r.x, bar_r.y, fill_w, bar_r.h), 0, fill_rad)

        # Segmented filter tabs
        tr = self._tabs_rect
        tabs_bg = (34, 38, 48) if dark else T.BUTTON
        ui.box(surf, tr, tabs_bg, T.FIELD_BORDER, 10)
        f_tab = ui.font(12)
        f_tab_b = ui.font(12, bold=True)
        counts_map = {"todas": total, "pendientes": left, "hechas": done}
        compact_tabs = tr.w < 330
        for key, label, seg_r in self._tab_rects():
            active = key == self.filter
            shown = label if compact_tabs else "%s (%d)" % (label, counts_map[key])
            if active:
                if contrast:
                    fill, border, fg = T.ACCENT, T.FIELD_BORDER, T.ACCENT_TEXT
                elif dark:
                    fill, border, fg = T.BUTTON_HI, T.FIELD_BORDER, T.TEXT
                else:
                    fill, border, fg = T.FIELD, (210, 216, 228), T.TEXT
                ui.box(surf, seg_r, fill, border, 7)
                tf = f_tab_b
            elif key == self.hover_tab:
                hov_fill = T.BUTTON if dark else T.BUTTON_HI
                ui.box(surf, seg_r, hov_fill, None, 7)
                fg = T.TEXT
                tf = f_tab
            else:
                fg = T.MUTED
                tf = f_tab
            ui.text(surf, shown, seg_r.centerx, seg_r.y + (seg_r.h - tf.get_height()) // 2, fg, tf, max_w=seg_r.w - 8, center=True)

        # Top form widgets (field, Anadir, Limpiar hechas)
        self.form.draw(surf)

        # Task list or empty state
        vis = self._filtered()
        lr = self._list_rect
        if not vis:
            eh = min(lr.h, 110)
            er = pygame.Rect(lr.x, lr.y + max(0, (lr.h - eh) // 3), lr.w, eh)
            surf.blit(glass.panel(er.w, er.h, 12, alpha, tint=tint, border=True), er.topleft)
            if self.filter == "hechas":
                msg = "No hay tareas completadas"
                sub = "Marca una tarea para verla aqui"
            elif self.filter == "pendientes":
                msg = "Todo completado" if total > 0 else "Sin tareas pendientes"
                sub = "Escribe arriba para agregar una nueva tarea"
            else:
                msg = "Lista vacia"
                sub = "Escribe una tarea arriba y pulsa Enter o Anadir"
            f_msg = ui.font(14, bold=True)
            f_hint = ui.font(12)
            cy = er.centery - (f_msg.get_height() + f_hint.get_height() + 6) // 2
            ui.text(surf, msg, er.centerx, cy, T.TEXT, f_msg, max_w=er.w - 24, center=True)
            ui.text(surf, sub, er.centerx, cy + f_msg.get_height() + 6, T.MUTED, f_hint, max_w=er.w - 24, center=True)
            return

        f_row = ui.font(13)
        f_pri = ui.font(12, bold=True)
        for k, ri, done, raw_text, row_r, chk_r, del_r in self._row_rects(vis):
            is_sel = ri == self.selected
            is_hov = k == self.hover_row
            if is_sel:
                r_fill = T.SELECT
                r_border = T.ACCENT
            elif is_hov:
                r_fill = T.BUTTON_HI if contrast else T.BUTTON
                r_border = T.FIELD_BORDER
            else:
                r_fill = T.FIELD
                r_border = T.FIELD_BORDER
            ui.box(surf, row_r, r_fill, r_border, 10)

            # Circular checkbox
            cx, cy = row_r.x + 22, row_r.centery
            if done:
                pygame.draw.circle(surf, T.GREEN, (cx, cy), 9)
                pygame.draw.lines(
                    surf,
                    (255, 255, 255),
                    False,
                    [(cx - 4, cy), (cx - 1, cy + 3), (cx + 5, cy - 3)],
                    2,
                )
            else:
                ring = T.ACCENT if (k == self.hover_chk or is_sel) else (T.FIELD_BORDER if contrast else T.MUTED)
                pygame.draw.circle(surf, ring, (cx, cy), 9)
                pygame.draw.circle(surf, T.FIELD, (cx, cy), 7)

            # Priority indicator ('! ', '!! ', '!!! ')
            pri, text = _parse_priority(raw_text)
            tx = row_r.x + 42
            if pri > 0:
                bangs = "!" * pri
                if done and not contrast:
                    p_col = T.MUTED
                    p_bg = T.BUTTON
                elif contrast:
                    p_col = T.RED if pri >= 2 else T.YELLOW
                    p_bg = T.FIELD
                elif dark:
                    p_col = T.RED if pri >= 2 else T.YELLOW
                    p_bg = (64, 24, 28) if pri >= 2 else (56, 46, 20)
                else:
                    p_col = (196, 38, 38) if pri >= 2 else (176, 108, 0)
                    p_bg = (255, 232, 232) if pri >= 2 else (255, 244, 210)
                p_w = ui.width(bangs, f_pri) + 10
                p_h = max(18, f_pri.get_height() + 4)
                p_r = pygame.Rect(tx, row_r.centery - p_h // 2, p_w, p_h)
                ui.box(surf, p_r, p_bg, p_col if contrast else None, 6)
                ui.text(surf, bangs, p_r.centerx, p_r.y + (p_h - f_pri.get_height()) // 2, p_col, f_pri, center=True)
                tx += p_w + 8

            # Task label + strikethrough when done
            show_del = is_hov or is_sel or k == self.hover_del
            right_pad = 38 if show_del else 12
            max_tw = max(24, row_r.right - tx - right_pad)
            fg = T.MUTED if done else T.TEXT
            shown = ui.fit(text, max_tw, f_row)
            ty = row_r.y + (row_r.h - f_row.get_height()) // 2
            if shown:
                tw = ui.text(surf, shown, tx, ty, fg, f_row)
                if done and tw > 0:
                    strike_y = ty + f_row.get_height() // 2 + 1
                    pygame.draw.line(surf, fg, (tx, strike_y), (tx + tw, strike_y), 1)

            # Delete (×) button on hover/selection
            if show_del:
                if k == self.hover_del:
                    d_bg = T.RED
                    d_fg = (255, 255, 255)
                    ui.box(surf, del_r, d_bg, T.FIELD_BORDER if contrast else None, 6)
                else:
                    d_fg = T.MUTED
                dx, dy = del_r.centerx, del_r.centery
                pygame.draw.line(surf, d_fg, (dx - 4, dy - 4), (dx + 4, dy + 4), 2)
                pygame.draw.line(surf, d_fg, (dx - 4, dy + 4), (dx + 4, dy - 4), 2)

        # macOS pill scrollbar
        if len(vis) > self._vis_rows:
            track_h = max(12, lr.h - 4)
            sb_h = min(track_h, max(16, track_h * self._vis_rows // len(vis)))
            sb_y = lr.y + 2 + (track_h - sb_h) * self.top // max(1, len(vis) - self._vis_rows)
            pygame.draw.rect(surf, T.MUTED, (lr.right - 5, sb_y, 4, sb_h), 0, 2)

    def _update_hover(self, pos):
        nh_tab = None
        nh_row = -1
        nh_chk = -1
        nh_del = -1
        if pos is not None:
            if self._tabs_rect.collidepoint(pos):
                for key, _, seg_r in self._tab_rects():
                    if seg_r.collidepoint(pos):
                        nh_tab = key
                        break
            elif self._list_rect.collidepoint(pos):
                vis = self._filtered()
                for k, _, _, _, row_r, chk_r, del_r in self._row_rects(vis):
                    if row_r.collidepoint(pos):
                        nh_row = k
                        if chk_r.collidepoint(pos):
                            nh_chk = k
                        elif del_r.collidepoint(pos):
                            nh_del = k
                        break
        changed = (
            nh_tab != self.hover_tab
            or nh_row != self.hover_row
            or nh_chk != self.hover_chk
            or nh_del != self.hover_del
        )
        self.hover_tab = nh_tab
        self.hover_row = nh_row
        self.hover_chk = nh_chk
        self.hover_del = nh_del
        return changed

    def _move_sel(self, delta):
        vis = self._filtered()
        if not vis:
            self.selected = -1
            return False
        k = self._vis_pos(vis)
        if k < 0:
            nk = 0 if delta >= 0 else len(vis) - 1
        else:
            nk = max(0, min(len(vis) - 1, k + delta))
        self.selected = vis[nk][0]
        self._ensure_visible(vis)
        return True

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            changed = self._update_hover(pos)
            if self.form.event(ev, pos):
                changed = True
            return changed

        was_focused = self.field.focus
        if ev.type == pygame.MOUSEBUTTONDOWN:
            # Mouse wheel scrolling
            if ev.button in (4, 5):
                vis = self._filtered()
                if len(vis) > self._vis_rows:
                    step = -1 if ev.button == 4 else 1
                    old_top = self.top
                    self.top += step
                    self._clamp_scroll(vis)
                    self._update_hover(pos)
                    return self.top != old_top
                return False

            if ev.button == 3 and pos is not None and self._list_rect.collidepoint(pos):
                for k, ri, _, _, row_r, chk_r, del_r in self._row_rects(self._filtered()):
                    if row_r.collidepoint(pos):
                        self.selected = ri
                        self.item_menu(ri)
                        return True
                return False

            if ev.button == 1 and pos is not None:
                # Segmented filter tabs
                if self._tabs_rect.collidepoint(pos):
                    self.field.focus = False
                    for key, _, seg_r in self._tab_rects():
                        if seg_r.collidepoint(pos):
                            self.set_filter(key)
                            return True
                    return was_focused

                # Task rows
                if self._list_rect.collidepoint(pos):
                    self.field.focus = False
                    vis = self._filtered()
                    for k, ri, _, _, row_r, chk_r, del_r in self._row_rects(vis):
                        if row_r.collidepoint(pos):
                            if del_r.collidepoint(pos):
                                self.delete_item(ri)
                                return True
                            if chk_r.collidepoint(pos):
                                self.selected = ri
                                self.toggle_item(ri)
                                return True
                            now = time.ticks_ms()
                            double = (
                                self._last_click[1] == ri
                                and 0 <= time.ticks_diff(now, self._last_click[0]) < 400
                            )
                            self._last_click = (0, -1) if double else (now, ri)
                            self.selected = ri
                            if double:
                                self.toggle_item(ri)
                            else:
                                _sfx("click")
                            return True
                    return was_focused

        if self.form.event(ev, pos):
            return True
        if was_focused != self.field.focus:
            return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE and self.field.focus:
                self.field.focus = False
                return True
            alt = getattr(ev, "mod", 0) & pygame.KMOD_ALT
            if alt and k in (pygame.K_UP, pygame.K_DOWN) and not self.field.focus:
                self.move_item(self.selected, -1 if k == pygame.K_UP else 1)
                return True
            if not self.field.focus and 0 <= self.selected < len(self.items) and \
                    (k == pygame.K_F2 or k in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", -1))):
                self.edit_item(self.selected)
                return True
            if ui.ctrl(ev) and k == pygame.K_z and not self.field.focus:
                self.undo()
                return True
            if k == pygame.K_UP:
                return self._move_sel(-1)
            if k == pygame.K_DOWN:
                return self._move_sel(1)
            if k == pygame.K_PAGEUP:
                return self._move_sel(-self._vis_rows)
            if k == pygame.K_PAGEDOWN:
                return self._move_sel(self._vis_rows)
            if k == pygame.K_HOME and not self.field.focus:
                return self._move_sel(-len(self.items) - 1)
            if k == pygame.K_END and not self.field.focus:
                return self._move_sel(len(self.items) + 1)
            if k == pygame.K_SPACE and not self.field.focus:
                if 0 <= self.selected < len(self.items):
                    self.toggle_item(self.selected)
                    return True
            if k in (pygame.K_DELETE, pygame.K_BACKSPACE) and not self.field.focus:
                if 0 <= self.selected < len(self.items):
                    self.delete_item(self.selected)
                    return True
            if ui.ctrl(ev):
                if k == pygame.K_1:
                    self.set_filter("todas")
                    return True
                if k == pygame.K_2:
                    self.set_filter("pendientes")
                    return True
                if k == pygame.K_3:
                    self.set_filter("hechas")
                    return True
                if k == pygame.K_n:
                    self.field.focus = True
                    return True
        return False
