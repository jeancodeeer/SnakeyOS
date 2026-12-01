# pyos-app
# name: Lupa
# icon: lupa
# mode: window
#
# Magnifier with macOS Liquid Glass UI, pixel grid, freeze toggle, and color inspector.
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App as Base

ZOOM_PRESETS = (2, 3, 4, 6)
MIN_ZOOM = 2
MAX_ZOOM = 8
TICK_MS = 50
SCREEN_GRACE_MS = 200


def _sfx(name="click"):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _clip_set(text):
    try:
        from desktop import clipboard
        clipboard.set(text)
    except Exception:
        pass


def _toast(msg):
    try:
        ui.toast(msg)
    except Exception:
        pass


def _blend(c, delta):
    return tuple(max(0, min(255, v + delta)) for v in c[:3])


class App(Base):
    title = "Lupa"
    size = (480, 340)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        self.zoom = 3
        self.frozen = False
        self.grid = False
        self.last = None

        self._last_tick = 0
        self._has_ticked = False
        self._screen_changed_at = None
        self._needs_capture = True

        self._crop = None
        self._crop_size = (0, 0)
        self._grid_surf = None
        self._grid_key = None

        self._sample_pos = (0, 0)
        self._color = (0, 0, 0)
        self._hex = "#000000"

        self._toolbar_rect = pygame.Rect(8, 8, 464, 38)
        self._view_rect = pygame.Rect(8, 54, 464, 278)
        self._pill_rect = pygame.Rect(0, 0, 0, 0)
        self._pills = []
        self._div_x = None
        self._hover_id = None
        self._down_id = None

        self._layout(self.win.w, self.win.h)

    # ---- layout & sizing ----

    def _layout(self, w, h):
        w = max(180, int(w))
        h = max(100, int(h))
        pad = 8
        tb_h = 38
        tr = pygame.Rect(pad, pad, max(100, w - 2 * pad), tb_h)
        vy = pad + tb_h + 8
        vr = pygame.Rect(pad, vy, max(40, w - 2 * pad), max(32, h - vy - pad))
        self._toolbar_rect = tr
        self._view_rect = vr

        f = ui.font(12, bold=True)
        py = tr.y + 5
        ph = tb_h - 10
        gap = 4
        compact = tr.w < 430
        ultra = tr.w < 305

        zoom_ws = [max(26 if ultra else 30, ui.width("%dx" % z, f) + (10 if ultra else 14)) for z in ZOOM_PRESETS]
        if ultra:
            act_specs = (("freeze", "Pausa", 0), ("grid", "Red", 0), ("copy", "HEX", 0))
        elif compact:
            act_specs = (("freeze", "Cong.", 0), ("grid", "Grid", 0), ("copy", "#HEX", 0))
        else:
            act_specs = (("freeze", "Congelar", 12), ("grid", "Cuadricula", 14), ("copy", "Copiar #HEX", 14))

        act_ws = [max(38, ui.width(lbl, f) + 14 + icon_w) for _, lbl, icon_w in act_specs]

        pills = []
        x = tr.x + 8
        for z, pw in zip(ZOOM_PRESETS, zoom_ws):
            pills.append({
                "id": "zoom:%d" % z,
                "kind": "zoom",
                "val": z,
                "label": "%dx" % z,
                "icon": None,
                "rect": pygame.Rect(x, py, pw, ph),
            })
            x += pw + 3

        div_x = x + 2
        self._div_x = div_x if div_x + 12 < tr.right - 8 else None
        x = div_x + 7

        # Place action pills; right-align Copy when there is comfortable room
        rem = tr.right - 8 - x
        need = sum(act_ws) + gap * (len(act_ws) - 1)
        if need > rem and rem > 60:
            scale = rem / float(max(1, need))
            act_ws = [max(28, int(pw * scale)) for pw in act_ws]

        for idx, ((pid, lbl, icon_w), pw) in enumerate(zip(act_specs, act_ws)):
            if x >= tr.right - 10:
                break
            if idx == len(act_specs) - 1 and (tr.right - 8 - pw) >= x + gap:
                px = tr.right - 8 - pw
            else:
                px = x
            pw = min(pw, tr.right - 6 - px)
            if pw < 22:
                break
            pills.append({
                "id": pid,
                "kind": pid,
                "val": None,
                "label": lbl,
                "icon": pid if icon_w > 0 else None,
                "rect": pygame.Rect(px, py, pw, ph),
            })
            x = px + pw + gap

        self._pills = pills

    def resized(self, w, h):
        self._layout(w, h)
        self._grid_surf = None
        self._grid_key = None
        if not self.frozen:
            self._needs_capture = True
        self.redraw()

    # ---- actions ----

    def _set_zoom(self, z):
        nz = max(MIN_ZOOM, min(MAX_ZOOM, int(z)))
        if nz != self.zoom:
            self.zoom = nz
            self._grid_surf = None
            self._grid_key = None
            if not self.frozen:
                self._needs_capture = True
            _sfx("click")
            self.redraw()
            return True
        return False

    def _toggle_freeze(self):
        self.frozen = not self.frozen
        if not self.frozen:
            self._needs_capture = True
            self.last = None
        _sfx("click")
        self.redraw()

    def _toggle_grid(self):
        self.grid = not self.grid
        _sfx("click")
        self.redraw()

    def _copy_hex(self):
        _clip_set(self._hex)
        _sfx("click")
        _toast("Color %s copiado" % self._hex)

    # ---- screen capture & cached grid ----

    def _capture(self, scr, mx, my, sw, sh):
        if self._crop is None or self._crop_size != (sw, sh):
            self._crop = pygame.Surface((sw, sh))
            self._crop_size = (sw, sh)

        mode = getattr(T, "mode", "claro")
        if mode == "contraste":
            oob = (0, 0, 0)
        elif mode == "oscuro":
            oob = (18, 20, 26)
        else:
            oob = (216, 222, 232)
        self._crop.fill(oob)

        cx = sw // 2
        cy = sh // 2
        sx0 = mx - cx
        sy0 = my - cy
        scr_rect = scr.get_rect()
        clipped = pygame.Rect(sx0, sy0, sw, sh).clip(scr_rect)
        if clipped.w > 0 and clipped.h > 0:
            self._crop.blit(scr, (clipped.x - sx0, clipped.y - sy0), clipped)

        self._sample_pos = (mx, my)
        c = self._crop.get_at((cx, cy))
        r, g, b = int(c[0]), int(c[1]), int(c[2])
        self._color = (r, g, b)
        self._hex = "#%02X%02X%02X" % (r, g, b)
        self._needs_capture = False

    def _get_grid(self, dw, dh, z):
        mode = getattr(T, "mode", "claro")
        key = (dw, dh, z, mode)
        if self._grid_surf is not None and self._grid_key == key:
            return self._grid_surf

        gs = pygame.Surface((dw, dh), pygame.constants.SRCALPHA)
        gs.fill((0, 0, 0, 0))
        if mode == "contraste":
            col = (255, 255, 255, 95 if z >= 4 else 65)
        elif mode == "oscuro":
            col = (255, 255, 255, 58 if z >= 4 else 38)
        else:
            col = (20, 26, 40, 56 if z >= 4 else 36)

        for x in range(z, dw, z):
            pygame.draw.line(gs, col, (x, 0), (x, dh - 1))
        for y in range(z, dh, z):
            pygame.draw.line(gs, col, (0, y), (dw - 1, y))

        self._grid_surf = gs
        self._grid_key = key
        return gs

    # ---- loop ----

    def tick(self, now_ms):
        if self.frozen:
            return False
        if self._has_ticked and time.ticks_diff(now_ms, self._last_tick) < TICK_MS:
            return False
        self._has_ticked = True
        self._last_tick = now_ms

        from desktop import wm
        mgr = wm.wm
        if mgr is None:
            return False

        m = mgr.mouse
        screen_busy = (
            mgr.dirty
            or bool(mgr.anims)
            or (mgr.drag is not None)
            or bool(mgr.notice[0])
            or any((w is not self.win and not w.minimized and w.dirty) for w in mgr.windows)
        )
        if screen_busy:
            self._screen_changed_at = now_ms

        recent_screen = False
        if self._screen_changed_at is not None:
            if time.ticks_diff(now_ms, self._screen_changed_at) < SCREEN_GRACE_MS:
                recent_screen = True
            else:
                self._screen_changed_at = None

        if m != self.last or self._needs_capture or recent_screen:
            self.last = m
            self._needs_capture = True
            return True
        return False

    # ---- drawing ----

    def _draw_pill(self, surf, p, f):
        r = p["rect"]
        pid = p["id"]
        kind = p["kind"]
        hovered = (self._hover_id == pid)
        down = (self._down_id == pid)

        if kind == "zoom":
            active = (self.zoom == p["val"])
        elif kind == "freeze":
            active = self.frozen
        elif kind == "grid":
            active = self.grid
        else:
            active = False

        if active:
            if down:
                fill = _blend(T.ACCENT, -22)
            elif hovered:
                fill = _blend(T.ACCENT, 18)
            else:
                fill = T.ACCENT
            border = T.FIELD_BORDER if glass.is_contrast() else None
            fg = T.ACCENT_TEXT
        else:
            if down:
                fill = T.SELECT
            elif hovered:
                fill = T.BUTTON_HI
            else:
                fill = T.BUTTON
            border = T.FIELD_BORDER
            fg = T.TEXT

        ui.box(surf, r, fill, border, 8)
        if active and r.w > 8 and r.h > 8 and not glass.is_contrast():
            pygame.draw.line(surf, _blend(fill, 36), (r.x + 6, r.y + 1), (r.right - 7, r.y + 1))

        icon = p["icon"]
        ty = r.y + (r.h - f.get_height()) // 2
        if icon is None or r.w < 46:
            ui.text(surf, p["label"], r.centerx, ty, fg, f, r.w - 8, center=True)
            return

        ix = r.x + 9
        cy = r.centery
        if icon == "freeze":
            if active:
                pygame.draw.rect(surf, fg, (ix, cy - 4, 3, 8), 0, 1)
                pygame.draw.rect(surf, fg, (ix + 5, cy - 4, 3, 8), 0, 1)
            else:
                pygame.draw.circle(surf, fg, (ix + 4, cy), 4, 1)
                pygame.draw.circle(surf, fg, (ix + 4, cy), 1)
            tx = ix + 13
        elif icon == "grid":
            pygame.draw.rect(surf, fg, (ix, cy - 4, 9, 9), 1)
            pygame.draw.line(surf, fg, (ix + 4, cy - 4), (ix + 4, cy + 4))
            pygame.draw.line(surf, fg, (ix, cy), (ix + 8, cy))
            tx = ix + 14
        else:
            # Color swatch indicator for Copiar #HEX
            ui.box(surf, (ix, cy - 5, 10, 10), self._color, fg, 3)
            tx = ix + 15

        ui.text(surf, p["label"], tx, ty, fg, f, max(8, r.right - tx - 6))

    def _draw_crosshair(self, surf, vr, ox, oy, cx, cy, z):
        px = ox + cx * z
        py = oy + cy * z
        mid_x = px + z // 2
        mid_y = py + z // 2
        ivx, ivy = vr.x + 1, vr.y + 1
        ivw, ivh = max(1, vr.w - 2), max(1, vr.h - 2)
        dark = (12, 14, 18)
        bright = (255, 255, 255)

        arm = 14
        lx0 = max(ivx, px - arm)
        lx1 = px - 3
        if lx1 >= lx0:
            pygame.draw.line(surf, dark, (lx0, mid_y - 1), (lx1, mid_y - 1))
            pygame.draw.line(surf, dark, (lx0, mid_y + 1), (lx1, mid_y + 1))
            pygame.draw.line(surf, bright, (lx0, mid_y), (lx1, mid_y))

        rx0 = px + z + 3
        rx1 = min(ivx + ivw - 1, px + z + arm)
        if rx1 >= rx0:
            pygame.draw.line(surf, dark, (rx0, mid_y - 1), (rx1, mid_y - 1))
            pygame.draw.line(surf, dark, (rx0, mid_y + 1), (rx1, mid_y + 1))
            pygame.draw.line(surf, bright, (rx0, mid_y), (rx1, mid_y))

        ty0 = max(ivy, py - arm)
        ty1 = py - 3
        if ty1 >= ty0:
            pygame.draw.line(surf, dark, (mid_x - 1, ty0), (mid_x - 1, ty1))
            pygame.draw.line(surf, dark, (mid_x + 1, ty0), (mid_x + 1, ty1))
            pygame.draw.line(surf, bright, (mid_x, ty0), (mid_x, ty1))

        by0 = py + z + 3
        by1 = min(ivy + ivh - 1, py + z + arm)
        if by1 >= by0:
            pygame.draw.line(surf, dark, (mid_x - 1, by0), (mid_x - 1, by1))
            pygame.draw.line(surf, dark, (mid_x + 1, by0), (mid_x + 1, by1))
            pygame.draw.line(surf, bright, (mid_x, by0), (mid_x, by1))

        # Dual-contrast pixel ring leaves the magnified center pixel unobstructed
        pygame.draw.rect(surf, dark, (px - 2, py - 2, z + 4, z + 4), 1)
        pygame.draw.rect(surf, bright, (px - 1, py - 1, z + 2, z + 2), 1)

    def _draw_inspector(self, surf, vr):
        if vr.h < 62 or vr.w < 120:
            self._pill_rect = pygame.Rect(0, 0, 0, 0)
            return

        f_bold = ui.font(12, bold=True)
        f_reg = ui.font(12)
        hex_s = self._hex
        rgb_s = "rgb(%d, %d, %d)" % self._color
        pos_s = "(%d, %d)" % self._sample_pos

        sw_w = 16
        w_hex = ui.width(hex_s, f_bold)
        w_rgb = ui.width(rgb_s, f_reg)
        w_pos = ui.width(pos_s, f_reg)

        max_w = max(80, vr.w - 20)
        full_w = 14 + sw_w + 8 + w_hex + 18 + w_rgb + 18 + w_pos + 14
        med_w = 14 + sw_w + 8 + w_hex + 18 + w_pos + 14

        show_rgb = full_w <= max_w
        show_pos = (full_w <= max_w) or (med_w <= max_w)
        pill_w = min(max_w, full_w if show_rgb else (med_w if show_pos else (14 + sw_w + 8 + w_hex + 14)))
        pill_h = 32
        px = vr.x + (vr.w - pill_w) // 2
        py = vr.bottom - pill_h - 10
        self._pill_rect = pygame.Rect(px, py, pill_w, pill_h)

        surf.blit(glass.panel(pill_w, pill_h, radius=14, alpha=218), (px, py))

        x = px + 12
        sy = py + (pill_h - sw_w) // 2
        ui.box(surf, (x, sy, sw_w, sw_w), self._color, T.FIELD_BORDER, 5)
        x += sw_w + 8

        ty_b = py + (pill_h - f_bold.get_height()) // 2
        ty_r = py + (pill_h - f_reg.get_height()) // 2

        ui.text(surf, hex_s, x, ty_b, T.GLASS_TEXT, f_bold, max(20, px + pill_w - x - 10))
        x += w_hex + 9

        if show_rgb and x + 12 < px + pill_w - 10:
            pygame.draw.line(surf, T.DIVIDER, (x, py + 8), (x, py + pill_h - 9))
            x += 9
            ui.text(surf, rgb_s, x, ty_r, T.MUTED, f_reg, max(20, px + pill_w - x - 10))
            x += w_rgb + 9

        if show_pos and x + 12 < px + pill_w - 10:
            pygame.draw.line(surf, T.DIVIDER, (x, py + 8), (x, py + pill_h - 9))
            x += 9
            ui.text(surf, pos_s, x, ty_r, T.GLASS_TEXT, f_reg, max(16, px + pill_w - x - 10))

    def draw(self, surf):
        surf.fill(T.WIN_BG)

        # Magnified viewport
        vr = self._view_rect
        mode = getattr(T, "mode", "claro")
        vp_bg = (0, 0, 0) if mode == "contraste" else ((18, 20, 26) if mode == "oscuro" else (226, 231, 240))
        pygame.draw.rect(surf, vp_bg, vr)

        from desktop import wm
        mgr = wm.wm
        scr = getattr(mgr, "screen", None) if mgr is not None else None
        mx, my = getattr(mgr, "mouse", (0, 0)) if mgr is not None else (0, 0)

        ivx, ivy = vr.x + 1, vr.y + 1
        ivw, ivh = max(1, vr.w - 2), max(1, vr.h - 2)
        z = self.zoom
        sw = max(1, ivw // z)
        sh = max(1, ivh // z)

        if scr is not None and (not self.frozen or self._crop is None):
            if self._needs_capture or self._crop is None or self._crop_size != (sw, sh):
                self._capture(scr, mx, my, sw, sh)

        if self._crop is not None:
            src_w, src_h = self._crop_size
            if (sw, sh) == (src_w, src_h):
                piece = self._crop
                cx, cy = src_w // 2, src_h // 2
            else:
                use_w = min(sw, src_w)
                use_h = min(sh, src_h)
                sub_x = max(0, min(src_w - use_w, (src_w // 2) - (use_w // 2)))
                sub_y = max(0, min(src_h - use_h, (src_h // 2) - (use_h // 2)))
                piece = self._crop.subsurface((sub_x, sub_y, use_w, use_h))
                cx = (src_w // 2) - sub_x
                cy = (src_h // 2) - sub_y

            pw, ph = piece.get_size()
            dw, dh = pw * z, ph * z
            ox = ivx + (ivw - dw) // 2
            oy = ivy + (ivh - dh) // 2
            scaled = pygame.transform.scale(piece, (dw, dh))
            surf.blit(scaled, (ox, oy))

            if self.grid and z >= 3:
                surf.blit(self._get_grid(dw, dh, z), (ox, oy))

            self._draw_crosshair(surf, vr, ox, oy, cx, cy, z)

        # Viewport badges (freeze status & non-preset zoom readout)
        f_badge = ui.font(11, bold=True)
        if self.frozen and vr.w >= 140 and vr.h >= 90:
            badge_lbl = "CONGELADO"
            bw = ui.width(badge_lbl, f_badge) + 26
            bx, by = vr.x + 10, vr.y + 10
            if bx + bw < vr.right - 10:
                surf.blit(glass.panel(bw, 24, radius=10, alpha=210), (bx, by))
                pygame.draw.circle(surf, T.YELLOW, (bx + 11, by + 12), 3)
                ui.text(surf, badge_lbl, bx + 19, by + (24 - f_badge.get_height()) // 2, T.GLASS_TEXT, f_badge)

        if z not in ZOOM_PRESETS and vr.w >= 120 and vr.h >= 90:
            zlbl = "%dx" % z
            zw = ui.width(zlbl, f_badge) + 18
            zx, zy = vr.right - zw - 10, vr.y + 10
            surf.blit(glass.panel(zw, 24, radius=10, alpha=210), (zx, zy))
            ui.text(surf, zlbl, zx + zw // 2, zy + (24 - f_badge.get_height()) // 2, T.GLASS_TEXT, f_badge, center=True)

        # Bottom Liquid Glass color inspector pill
        self._draw_inspector(surf, vr)

        # Crisp viewport frame
        pygame.draw.rect(surf, T.FIELD_BORDER, vr, 1)

        # Top Liquid Glass toolbar
        tr = self._toolbar_rect
        surf.blit(glass.panel(tr.w, tr.h, radius=12, alpha=205), tr.topleft)
        if self._div_x is not None:
            pygame.draw.line(surf, T.DIVIDER, (self._div_x, tr.y + 8), (self._div_x, tr.bottom - 9))

        f_pill = ui.font(12, bold=True)
        for p in self._pills:
            self._draw_pill(surf, p, f_pill)

    # ---- events ----

    def _hit_pill(self, pos):
        if pos is None:
            return None
        for p in self._pills:
            if ui.inside(p["rect"], pos):
                return p["id"]
        return None

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nh = self._hit_pill(pos)
            if nh != self._hover_id:
                self._hover_id = nh
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1:
                pid = self._hit_pill(pos)
                if pid is not None:
                    self._down_id = pid
                    return True
                if pos is not None and ui.inside(self._view_rect, pos):
                    self._copy_hex()
                    return True
                return False
            if ev.button == 4 and pos is not None and ui.inside(self._view_rect, pos):
                return self._set_zoom(self.zoom + 1)
            if ev.button == 5 and pos is not None and ui.inside(self._view_rect, pos):
                return self._set_zoom(self.zoom - 1)
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self._down_id is not None:
                pid = self._down_id
                self._down_id = None
                if self._hit_pill(pos) == pid:
                    if pid.startswith("zoom:"):
                        self._set_zoom(int(pid.split(":")[1]))
                    elif pid == "freeze":
                        self._toggle_freeze()
                    elif pid == "grid":
                        self._toggle_grid()
                    elif pid == "copy":
                        self._copy_hex()
                return True
            return False

        if hasattr(pygame, "MOUSEWHEEL") and ev.type == pygame.MOUSEWHEEL:
            if ev.y > 0:
                return self._set_zoom(self.zoom + 1)
            if ev.y < 0:
                return self._set_zoom(self.zoom - 1)
            return False

        if ev.type == pygame.KEYDOWN:
            u = getattr(ev, "unicode", "") or ""
            k = ev.key
            if u in ("+", "=") or k in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS):
                return self._set_zoom(self.zoom + 1)
            if u == "-" or k in (pygame.K_MINUS, pygame.K_KP_MINUS):
                return self._set_zoom(self.zoom - 1)
            if k == pygame.K_SPACE:
                self._toggle_freeze()
                return True
            if k == pygame.K_g or u.lower() == "g":
                self._toggle_grid()
                return True
            if k == pygame.K_c or u.lower() == "c":
                self._copy_hex()
                return True
        return False
