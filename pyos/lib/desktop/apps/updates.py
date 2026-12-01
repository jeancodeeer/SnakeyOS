# Actualizaciones: SnakeyOS Software Update (macOS Liquid Glass style).
# Provider is GitHub Releases; network/verification/install logic lives in pyos/update.py.
# Network and disk installation work runs in a background thread so the desktop stays responsive.
import _thread
import math
import os
import time
import pygame
from desktop import theme as T, ui, glass, icons
from desktop.wm import App
from pyos import update

IDLE, CHECKING, AVAILABLE, UP_TO_DATE, WORKING, DONE, ERROR = range(7)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _clamp01(v):
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return float(v)


def _blend(c1, c2, t):
    t = _clamp01(t)
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


class _GlassSwitch(ui.Widget):
    """macOS-style pill toggle switch with label."""

    def __init__(self, rect, label, value=False, on_click=None):
        ui.Widget.__init__(self, rect)
        self.label = label
        self.value = bool(value)
        self.on_click = on_click
        self.hover = False

    def _pill_rect(self):
        r = self.rect
        pw, ph = 38, 22
        return pygame.Rect(r.right - pw, r.y + (r.h - ph) // 2, pw, ph)

    def draw(self, surf):
        r = self.rect
        pill = self._pill_rect()
        contrast = glass.is_contrast()
        on = self.value

        if on:
            fill = T.TEXT if contrast else T.ACCENT
            border = T.FIELD_BORDER if contrast else None
        else:
            fill = T.SELECT if self.hover else T.BUTTON_HI
            border = T.FIELD_BORDER
        ui.box(surf, pill, fill, border, pill.h // 2)

        knob_d = pill.h - 6
        kx = pill.right - knob_d - 3 if on else pill.x + 3
        knob_col = (0, 0, 0) if (contrast and on) else T.ACCENT_TEXT
        pygame.draw.circle(surf, knob_col, (kx + knob_d // 2, pill.centery), knob_d // 2)

        f = ui.font(12, bold=on)
        state_txt = "Si" if on else "No"
        f_state = ui.font(11, bold=True)
        sw = ui.width(state_txt, f_state)
        state_col = T.TEXT if contrast else (T.ACCENT if on else T.MUTED)
        ui.text(surf, state_txt, pill.x - sw - 8, r.y + (r.h - f_state.get_height()) // 2, state_col, f_state)

        lbl_max = max(30, pill.x - sw - 16 - r.x)
        ui.text(surf, self.label, r.x, r.y + (r.h - f.get_height()) // 2, T.TEXT, f, lbl_max)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            _sfx("click")
            if self.on_click:
                self.on_click()
            return True
        return False


class Updates(App):
    title = "Actualizaciones"
    size = (720, 520)

    def __init__(self, win, check_now=False):
        App.__init__(self, win)
        self.state = DONE if update.restart_pending() else IDLE
        self.info = None
        self.message = ""
        self.progress = 1.0 if self.state == DONE else 0.0
        self._anim_progress = self.progress
        self._anim_phase = 0
        self._last_tick = time.ticks_ms()
        self._pending_sfx = None
        self._manual_check = False

        self._cfg = update.config()
        self._current_ver = update.current_version()
        self._target_ver = None
        self._has_prev = False
        self._last_check_str = "Nunca"
        self._raw_notes = []
        self._notes_title = "Historial de actualizaciones"

        try:
            from pyos import logo
            self._badge_icon = logo.surface(44)
        except Exception:
            self._badge_icon = None
        if self._badge_icon is None:
            self._badge_icon = icons.icon("updates", 44)

        self.form = ui.Form()
        self.check_btn = self.form.add(ui.Button((0, 0, 196, 32), "Buscar actualizaciones", lambda: self.check(manual=True), primary=True))
        self.install_btn = self.form.add(ui.Button((0, 0, 196, 32), "Descargar e instalar", self.install, primary=True))
        self.restart_btn = self.form.add(ui.Button((0, 0, 176, 32), "Reiniciar ahora", self.restart, primary=True))
        self.rollback_btn = self.form.add(ui.Button((0, 0, 210, 32), "Volver a version anterior", self.rollback))
        self.auto_btn = self.form.add(_GlassSwitch((0, 0, 280, 28), "Buscar automaticamente", False, self.flip_auto))
        self.auto_install_btn = self.form.add(_GlassSwitch((0, 0, 280, 28), "Instalar automaticamente", False, self.flip_auto_install))
        self.notes = self.form.add(ui.TextView((0, 0, 400, 180), [], bg=T.FIELD))

        self._hero_rect = pygame.Rect(20, 16, 680, 156)
        self._notes_card = pygame.Rect(20, 206, 680, 218)
        self._pref_card = pygame.Rect(20, 458, 680, 46)
        self._layout(self.win.w, self.win.h)

        self.sync()
        if check_now or (self.state == IDLE and self._cfg.get("auto_check")):
            self.check(manual=bool(check_now))

    # ---- layout ----

    def _layout(self, w, h):
        pad = 16 if w < 540 else 20
        cw = max(240, w - 2 * pad)
        hero_h = 150 if h < 420 else 158
        self._hero_rect = pygame.Rect(pad, 16, cw, hero_h)

        # Action buttons sit along bottom of the hero text column (pixel-aligned with tx)
        badge_sz = 62 if cw >= 480 else 52
        bx = pad + 18 + badge_sz + 18
        by = self._hero_rect.bottom - 44
        avail_bw = max(160, self._hero_rect.right - 16 - bx)
        prim_w = min(200, avail_bw)
        roll_w = min(214, max(136, avail_bw - prim_w - 10))
        self.check_btn.rect = pygame.Rect(bx, by, prim_w, 32)
        self.install_btn.rect = pygame.Rect(bx, by, prim_w, 32)
        self.restart_btn.rect = pygame.Rect(bx, by, min(180, avail_bw), 32)
        if avail_bw >= prim_w + 146:
            self.rollback_btn.rect = pygame.Rect(bx + prim_w + 10, by, roll_w, 32)
        else:
            self.rollback_btn.rect = pygame.Rect(self._hero_rect.right - 16 - roll_w, self._hero_rect.y + 14, roll_w, 28)

        # Preferences card at bottom
        pref_h = 42 if h < 400 else 46
        pref_y = max(self._hero_rect.bottom + 84, h - 16 - pref_h)
        self._pref_card = pygame.Rect(pad, pref_y, cw, pref_h)
        half_w = max(110, (cw - 36) // 2)
        sw_y = pref_y + (pref_h - 28) // 2
        self.auto_btn.rect = pygame.Rect(pad + 14, sw_y, half_w, 28)
        self.auto_install_btn.rect = pygame.Rect(pad + 22 + half_w, sw_y, cw - 36 - half_w, 28)

        # Release notes / history card in the middle
        notes_y = self._hero_rect.bottom + 36
        notes_h = max(72, pref_y - 26 - notes_y)
        self._notes_card = pygame.Rect(pad, notes_y, cw, notes_h)
        self.notes.rect = pygame.Rect(pad + 6, notes_y + 6, max(100, cw - 12), max(40, notes_h - 12))
        self._wrap_notes()

    def resized(self, w, h):
        self._layout(w, h)
        self.redraw()

    # ---- state sync ----

    def _format_last_check(self, ts):
        if not ts:
            return "Nunca"
        try:
            t = time.localtime(ts)
            return "%02d/%02d %02d:%02d" % (t[2], t[1], t[3], t[4])
        except Exception:
            return "Reciente"

    def _wrap_notes(self):
        max_w = max(80, self.notes.rect.w - 28)
        f = self.notes.f()
        wrapped = []
        for line in self._raw_notes:
            if not line:
                wrapped.append("")
            else:
                wrapped.extend(ui.wrap(line, max_w, f))
        self.notes.lines = wrapped
        max_top = max(0, len(wrapped) - self.notes.rows())
        if self.notes.top > max_top:
            self.notes.top = max_top

    def sync(self):
        sfx = self._pending_sfx
        self._pending_sfx = None
        if sfx:
            _sfx(sfx)

        s = self.state
        self._cfg = update.config()
        self._current_ver = update.current_version()
        self._last_check_str = self._format_last_check(self._cfg.get("last_check") or 0)

        try:
            os.stat(update.SYSTEM + ".prev")
            self._has_prev = True
        except OSError:
            self._has_prev = False

        self.check_btn.visible = s in (IDLE, UP_TO_DATE, ERROR)
        self.install_btn.visible = s == AVAILABLE
        self.restart_btn.visible = s == DONE
        self.rollback_btn.visible = self._has_prev and s not in (CHECKING, WORKING)

        self.auto_btn.value = bool(self._cfg.get("auto_check"))
        self.auto_install_btn.value = bool(self._cfg.get("auto_install"))
        self.auto_btn.label = "Buscar automaticamente"
        self.auto_install_btn.label = "Instalar automaticamente"

        raw = []
        if self.info:
            self._notes_title = "Notas de la version  •  SnakeyOS %s" % self.info.get("version", "?")
            body = (self.info.get("notes") or "(sin notas de lanzamiento)").replace("\r", "")
            raw.extend(body.split("\n"))
        else:
            self._notes_title = "Historial de actualizaciones"
            hist = update.history()
            if not hist:
                raw.append("Todavia no se ha instalado ninguna actualizacion.")
            else:
                for e in hist[:15]:
                    raw.append("%s   •   SnakeyOS %s   —   %s" % (
                        e.get("date", ""), e.get("version", "?"), e.get("result", "")
                    ))
        self._raw_notes = raw
        self.notes.top = 0
        self._wrap_notes()
        self.redraw()

    # ---- background workers ----

    def _run(self, fn):
        def worker():
            try:
                fn()
            except Exception as e:
                self.state = ERROR
                self.message = "No se pudo completar: %s" % e
                self._pending_sfx = "error"
            from desktop import wm
            if wm.wm is not None:
                wm.wm.later(self.sync)
        _thread.start_new_thread(worker, ())

    def check(self, manual=False):
        if self.state in (CHECKING, WORKING):
            return
        self._manual_check = bool(manual)
        self.state = CHECKING
        self.message = "Buscando actualizaciones en GitHub..."
        self.info = None
        self.progress = 0.0
        self._anim_progress = 0.0
        self._last_tick = time.ticks_ms()
        self.sync()

        def work():
            info = update.check()
            if info is None:
                self.state = UP_TO_DATE
                self.message = "Tu sistema ya tiene la ultima version."
                if self._manual_check:
                    self._pending_sfx = "notify"
            else:
                self.info = info
                self._target_ver = info.get("version")
                self.state = AVAILABLE
                self.message = "SnakeyOS %s esta lista para instalar." % info["version"]
                self._pending_sfx = "notify"
                if update.config().get("auto_install"):
                    self._install_work()
        self._run(work)

    def install(self):
        if self.state in (CHECKING, WORKING) or not self.info:
            return
        self.state = WORKING
        self.progress = 0.0
        self._anim_progress = 0.0
        self._target_ver = self.info.get("version")
        self._last_tick = time.ticks_ms()
        self.sync()
        self._run(self._install_work)

    def _install_work(self):
        self.state = WORKING

        def progress(text, frac=None):
            self.message = text
            if frac is not None:
                self.progress = _clamp01(frac)
            self.redraw()

        m, package = update.download(self.info, progress)
        update.install(m, package, progress)
        self._target_ver = m.get("version") or self._target_ver
        self.info = None
        self.progress = 1.0
        self.state = DONE
        self.message = "SnakeyOS %s instalado. Reinicia para terminar." % m["version"]
        self._pending_sfx = "notify"

    def restart(self):
        from kernel import acpi
        acpi.reset()

    def rollback(self):
        if self.state in (CHECKING, WORKING):
            return
        self.state = WORKING
        self.message = "Restaurando version anterior..."
        self.progress = 0.5
        self._anim_progress = 0.1
        self._last_tick = time.ticks_ms()
        self.sync()

        def work():
            update.rollback()
            self._target_ver = None
            self.progress = 1.0
            self.state = DONE
            self.message = "Version anterior restaurada. Reinicia para usarla."
            self._pending_sfx = "notify"
        self._run(work)

    def flip_auto(self):
        update.set_config(auto_check=not self._cfg.get("auto_check"))
        self.sync()

    def flip_auto_install(self):
        update.set_config(auto_install=not self._cfg.get("auto_install"))
        self.sync()

    # ---- tick & animation ----

    def tick(self, now):
        animating = self.state in (CHECKING, WORKING) or (
            self.state == DONE and self._anim_progress < 0.999
        )
        if not animating:
            self._last_tick = now
            return False

        dt = time.ticks_diff(now, self._last_tick)
        if dt < 0:
            self._last_tick = now
            return False
        if dt < 45:
            return False
        self._last_tick = now

        target = 1.0 if self.state == DONE else _clamp01(self.progress)
        diff = target - self._anim_progress
        if abs(diff) < 0.004:
            self._anim_progress = target
        else:
            self._anim_progress += diff * min(1.0, dt / 140.0)
        self._anim_phase = (self._anim_phase + dt) % 2400
        return True

    # ---- drawing ----

    def _draw_glass_card(self, surf, rect, radius=14, alpha=170, shadow_pad=8):
        if not glass.is_contrast() and shadow_pad > 0:
            sh = glass.shadow(rect.w, rect.h, radius=radius, pad=shadow_pad)
            surf.blit(sh, (rect.x - shadow_pad, rect.y - shadow_pad))
        surf.blit(glass.panel(rect.w, rect.h, radius=radius, alpha=alpha), rect.topleft)

    def _draw_pill(self, surf, x, y, text_str, fill, border, fg, f):
        pw = ui.width(text_str, f) + 16
        ph = max(20, f.get_height() + 6)
        r = pygame.Rect(x, y, pw, ph)
        ui.box(surf, r, fill, border, ph // 2)
        ui.text(surf, text_str, r.centerx, r.y + (ph - f.get_height()) // 2, fg, f, center=True)
        return r

    def _draw_spinner(self, surf, cx, cy, radius, accent):
        phase = (self._anim_phase / 1200.0) * (2.0 * math.pi)
        bg = T.FIELD
        for k in range(8):
            a = phase - k * (math.pi / 4.0)
            dx = cx + int(round(radius * math.cos(a)))
            dy = cy + int(round(radius * math.sin(a)))
            fade = max(0.2, 1.0 - k * 0.11)
            col = _blend(bg, accent, fade)
            pygame.draw.circle(surf, col, (dx, dy), max(1, 3 - k // 3))

    def _draw_progress_bar(self, surf, rect, frac, indeterminate=False):
        contrast = glass.is_contrast()
        track_fill = T.BUTTON_HI
        track_border = T.FIELD_BORDER
        ui.box(surf, rect, track_fill, track_border, rect.h // 2)

        fill_col = T.TEXT if contrast else T.ACCENT
        if indeterminate:
            seg_w = max(36, rect.w // 4)
            span = max(1, rect.w - seg_w)
            t = (self._anim_phase % 1400) / 1400.0
            pos_t = 0.5 - 0.5 * math.cos(t * 2.0 * math.pi)
            sx = rect.x + int(span * pos_t)
            pygame.draw.rect(surf, fill_col, (sx, rect.y + 1, seg_w, max(2, rect.h - 2)), 0, rect.h // 2)
            return

        fw = int(round(rect.w * _clamp01(frac)))
        if fw > 0:
            fw = max(rect.h, min(rect.w, fw))
            pygame.draw.rect(surf, fill_col, (rect.x, rect.y, fw, rect.h), 0, rect.h // 2)
            if not contrast and fw > 16 and rect.h >= 8:
                hi = tuple(min(255, c + 48) for c in fill_col[:3])
                pygame.draw.line(surf, hi, (rect.x + 5, rect.y + 2), (rect.x + fw - 6, rect.y + 2))
                # Moving highlight capsule
                shim_w = min(28, max(10, fw // 3))
                t = (self._anim_phase % 1200) / 1200.0
                sx = rect.x + 3 + int(max(0, fw - shim_w - 6) * t)
                pygame.draw.rect(surf, hi, (sx, rect.y + 2, shim_w, max(2, rect.h // 3)), 0, 2)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        s = self.state
        dark = glass.is_dark()
        contrast = glass.is_contrast()

        accent_col = T.TEXT if contrast else T.ACCENT
        ok_col = T.GREEN if (dark or contrast) else (24, 146, 52)
        err_col = T.RED if (dark or contrast) else (204, 42, 38)

        # ---- 1. Hero Liquid Glass Card ----
        hero = self._hero_rect
        self._draw_glass_card(surf, hero, radius=16, alpha=190, shadow_pad=10)

        # OS Badge / Logo
        badge_sz = 62 if hero.w >= 480 else 52
        bx = hero.x + 18
        by = hero.y + 18
        badge_rect = pygame.Rect(bx, by, badge_sz, badge_sz)
        self._draw_glass_card(surf, badge_rect, radius=15, alpha=215, shadow_pad=6)
        if self._badge_icon is not None:
            iw, ih = self._badge_icon.get_size()
            surf.blit(self._badge_icon, (badge_rect.centerx - iw // 2, badge_rect.centery - ih // 2))

        # Status dot on badge corner
        dot_col = {
            IDLE: T.MUTED,
            CHECKING: accent_col,
            AVAILABLE: accent_col,
            UP_TO_DATE: ok_col,
            WORKING: accent_col,
            DONE: ok_col,
            ERROR: err_col,
        }[s]
        pygame.draw.circle(surf, T.FIELD, (badge_rect.right - 6, badge_rect.bottom - 6), 8)
        pygame.draw.circle(surf, dot_col, (badge_rect.right - 6, badge_rect.bottom - 6), 5)

        # Headline
        tx = badge_rect.right + 18
        tw = max(120, hero.right - 18 - tx)
        heads = {
            IDLE: "Actualizaciones de software",
            CHECKING: "Buscando actualizaciones...",
            AVAILABLE: "Actualizacion disponible",
            UP_TO_DATE: "SnakeyOS esta actualizado",
            WORKING: "Instalando actualizacion...",
            DONE: "Reinicio pendiente",
            ERROR: "No se pudo comprobar",
        }
        f_head = ui.font(20, bold=True)
        head_w = ui.text(surf, heads[s], tx, hero.y + 16, T.TEXT, f_head, max_w=tw)
        if s == CHECKING:
            spin_x = min(hero.right - 22, tx + head_w + 18)
            self._draw_spinner(surf, spin_x, hero.y + 16 + f_head.get_height() // 2, 8, accent_col)

        # Version Pills Row (Current vs Available/Installed)
        f_pill = ui.font(11, bold=True)
        py = hero.y + 46
        cur_label = "Actual: v%s" % self._current_ver.lstrip("vV")
        pill_border = T.FIELD_BORDER if contrast else T.DIVIDER
        cur_pill = self._draw_pill(surf, tx, py, cur_label, T.BUTTON, pill_border, T.TEXT, f_pill)
        px_next = cur_pill.right + 8

        target_v = (self.info.get("version") if self.info else self._target_ver)
        if target_v and s in (AVAILABLE, WORKING, DONE):
            ui.text(surf, "->", px_next, py + 2, T.MUTED, f_pill)
            px_next += ui.width("->", f_pill) + 8
            tag = "Instalada" if s == DONE else "Disponible"
            avail_label = "%s: v%s" % (tag, str(target_v).lstrip("vV"))
            avail_fill = T.SELECT if not contrast else T.FIELD
            avail_border = T.FIELD_BORDER if contrast else T.ACCENT
            avail_pill = self._draw_pill(surf, px_next, py, avail_label, avail_fill, avail_border, T.TEXT, f_pill)
            px_next = avail_pill.right + 10

        # Provider + Last Check info inline if it fits
        f_sub = ui.font(11)
        meta_str = "GitHub (%s)  •  Ultima busqueda: %s" % (self._cfg.get("repo", ""), self._last_check_str)
        rem_w = hero.right - 18 - px_next
        if rem_w >= 110:
            ui.text(surf, meta_str, px_next, py + 3, T.MUTED, f_sub, max_w=rem_w)

        # Status / Message line
        msg_col = err_col if s == ERROR else (ok_col if s in (UP_TO_DATE, DONE) else (T.MUTED if s == IDLE else accent_col))
        msg_text = self.message or ("Ultima busqueda: %s" % self._last_check_str)
        ui.text(surf, msg_text, tx, hero.y + 76, msg_col, ui.font(13), max_w=tw)

        # Progress Bar (WORKING or CHECKING)
        if s == WORKING:
            bar_w = max(80, tw - 48)
            bar_rect = pygame.Rect(tx, hero.bottom - 34, bar_w, 10)
            self._draw_progress_bar(surf, bar_rect, self._anim_progress, indeterminate=False)
            pct = "%d%%" % int(round(_clamp01(self._anim_progress) * 100))
            ui.text(surf, pct, bar_rect.right + 10, bar_rect.y - 3, T.TEXT, ui.font(12, bold=True))
        elif s == CHECKING:
            bar_rect = pygame.Rect(tx, hero.bottom - 34, max(80, tw), 8)
            self._draw_progress_bar(surf, bar_rect, 0.0, indeterminate=True)

        # ---- 2. Release Notes / History Glass Card ----
        nc = self._notes_card
        f_sec = ui.font(12, bold=True)
        sec_y = nc.y - 22
        ui.text(surf, self._notes_title, nc.x + 4, sec_y, T.TEXT, f_sec, max_w=max(120, nc.w - 170))
        sig_txt = "Firma verificada (ECDSA P-256)"
        f_sig = ui.font(11)
        sig_w = ui.width(sig_txt, f_sig)
        if nc.w > sig_w + 180:
            ui.text(surf, sig_txt, nc.right - sig_w - 4, sec_y + 1, T.MUTED, f_sig)

        if not contrast:
            surf.blit(glass.shadow(nc.w, nc.h, radius=14, pad=6), (nc.x - 6, nc.y - 6))
        ui.box(surf, nc, T.FIELD, T.FIELD_BORDER, 14)

        # ---- 3. Bottom Preferences Glass Bar ----
        pf = self._pref_card
        self._draw_glass_card(surf, pf, radius=12, alpha=175, shadow_pad=6)
        div_x = pf.x + pf.w // 2
        pygame.draw.line(surf, T.DIVIDER, (div_x, pf.y + 9), (div_x, pf.bottom - 9))

        ui.text(
            surf,
            "Las actualizaciones vienen firmadas: SnakeyOS solo instala las que verifica con su clave.",
            pf.x + 4,
            pf.y - 20,
            T.MUTED,
            ui.font(11),
            max_w=pf.w - 8,
        )

        self.form.draw(surf)

    # ---- events & shortcuts ----

    def event(self, ev, pos):
        if self.form.event(ev, pos):
            return True
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_F5, pygame.K_r):
                if self.state not in (CHECKING, WORKING):
                    self.check(manual=True)
                    return True
            elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.state == AVAILABLE:
                    self.install()
                    return True
                if self.state == DONE:
                    self.restart()
                    return True
                if self.state in (IDLE, UP_TO_DATE, ERROR):
                    self.check(manual=True)
                    return True
            elif k in (pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                n = self.notes
                max_top = max(0, len(n.lines) - n.rows())
                step = {
                    pygame.K_UP: -1,
                    pygame.K_DOWN: 1,
                    pygame.K_PAGEUP: -n.rows(),
                    pygame.K_PAGEDOWN: n.rows(),
                }[k]
                n.top = max(0, min(max_top, n.top + step))
                self.redraw()
                return True
        return False
