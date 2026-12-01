# About SnakeyOS: Liquid Glass system summary with cached hardware/OS specs.
import os
import sys
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App


def _human_bytes(n):
    n = float(max(0, n))
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0 or unit == "GB":
            return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024.0
    return "0 B"


class About(App):
    title = "Acerca de SnakeyOS"
    size = (500, 330)
    resizable = False

    def __init__(self, win):
        App.__init__(self, win)
        self.form = ui.Form()
        self.btn_updates = self.form.add(
            ui.Button((20, 284, 224, 32), "Actualizaciones", lambda: self._launch("updates"), primary=True)
        )
        self.btn_sysmon = self.form.add(
            ui.Button((256, 284, 224, 32), "Monitor del sistema", lambda: self._launch("sysmon"))
        )
        self._logo = None
        try:
            from pyos import logo
            self._logo = logo.surface(46)
        except Exception:
            self._logo = None
        self.version = "?"
        self.rows = ()
        self._load_info()
        self._layout(self.win.w, self.win.h)

    def _load_info(self):
        ver = "?"
        kver = "?"
        cpu = "Desconocida"
        ram = "Desconocida"
        disk = "No disponible"
        try:
            import pyos
            ver = str(pyos.version() or "?")
        except Exception:
            pass
        try:
            import pyos
            kver = str(pyos.kernel_version() or "?")
        except Exception:
            pass
        try:
            from kernel import shell
            name = str(shell.cpu_name() or "").strip()
            if name:
                cpu = name
        except Exception:
            pass
        try:
            from kernel import mm
            total_ram = int(getattr(mm, "total_ram", 0) or 0)
            if total_ram > 0:
                ram = "%d MiB" % (total_ram >> 20)
        except Exception:
            pass
        try:
            root_st = None
            try:
                root_st = os.statvfs("/")
            except Exception:
                root_st = None
            picked = None
            try:
                disk_st = os.statvfs("/disk")
                if disk_st != root_st:
                    picked = ("/disk", disk_st)
            except Exception:
                pass
            if picked is None and root_st is not None:
                picked = ("/", root_st)
            if picked is not None:
                mount, st = picked
                block = st[1] or st[0]
                total = st[2] * block
                free = st[3] * block
                if total > 0:
                    disk = "%s libres de %s (%s)" % (_human_bytes(free), _human_bytes(total), mount)
        except Exception:
            pass
        try:
            engine = "MicroPython %s" % sys.version.split()[0]
        except Exception:
            engine = "MicroPython"

        self.version = ver
        self.rows = (
            ("Nucleo", "PyKernel %s (Rust + MicroPython)" % kver),
            ("Interfaz", "Python y pygame (Liquid Glass)"),
            ("Motor", engine),
            ("CPU", cpu),
            ("RAM", ram),
            ("Disco", disk),
        )

    def _layout(self, w, h):
        pad_x = 20
        gap = 12
        btn_h = 32
        btn_y = max(180, h - btn_h - 14)
        card_w = max(160, w - 2 * pad_x)
        bw = (card_w - gap) // 2
        self.btn_updates.rect = pygame.Rect(pad_x, btn_y, bw, btn_h)
        self.btn_sysmon.rect = pygame.Rect(pad_x + bw + gap, btn_y, card_w - bw - gap, btn_h)

    def resized(self, w, h):
        self._layout(w, h)

    def _sfx(self, name):
        try:
            from desktop import sounds
            sounds.play(name)
        except Exception:
            pass

    def _launch(self, target):
        try:
            from desktop import wm
            if wm.wm is not None:
                wm.wm.launch(target)
        except Exception:
            pass

    def _close_win(self):
        try:
            from desktop import wm
            if wm.wm is not None:
                wm.wm.close(self.win)
        except Exception:
            pass

    def draw(self, surf):
        w, h = surf.get_size()
        cx = w // 2
        surf.fill(T.WIN_BG)

        # Liquid Glass logo badge
        badge_sz = 64 if h >= 310 else max(44, min(64, h // 5))
        badge_x = cx - badge_sz // 2
        badge_y = 12
        if not glass.is_contrast():
            surf.blit(glass.shadow(badge_sz, badge_sz, radius=16, pad=8), (badge_x - 8, badge_y - 8))
        surf.blit(glass.panel(badge_sz, badge_sz, radius=16, alpha=190), (badge_x, badge_y))
        if self._logo is not None:
            lw, lh = self._logo.get_size()
            surf.blit(self._logo, (cx - lw // 2, badge_y + (badge_sz - lh) // 2))

        # Bold title + version pill
        f_title = ui.font(20, bold=True)
        f_pill = ui.font(11, bold=True)
        title_str = "SnakeyOS"
        pill_str = self.version if self.version.startswith("v") else "v" + self.version
        tw = ui.width(title_str, f_title)
        pw = ui.width(pill_str, f_pill) + 14
        ph = max(18, f_pill.get_height() + 4)
        gap = 8
        tx = max(12, cx - (tw + gap + pw) // 2)
        title_y = badge_y + badge_sz + 6
        ui.text(surf, title_str, tx, title_y, T.TEXT, f_title)

        pill_rect = pygame.Rect(
            tx + tw + gap,
            title_y + max(0, (f_title.get_height() - ph) // 2),
            pw,
            ph,
        )
        pill_border = T.FIELD_BORDER if glass.is_contrast() else T.ACCENT
        ui.box(surf, pill_rect, T.SELECT, pill_border, ph // 2)
        ui.text(
            surf,
            pill_str,
            pill_rect.centerx,
            pill_rect.y + (ph - f_pill.get_height()) // 2,
            T.TEXT,
            f_pill,
            center=True,
        )

        # Subtitle
        f_sub = ui.font(12)
        sub_y = title_y + f_title.get_height() + 2
        ui.text(
            surf,
            "Un sistema operativo hecho en Python",
            cx,
            sub_y,
            T.MUTED,
            f_sub,
            max_w=max(80, w - 32),
            center=True,
        )

        # Rounded spec card
        pad_x = 20
        card_y = sub_y + f_sub.get_height() + 8
        card_h = max(72, self.btn_updates.rect.y - 12 - card_y)
        card = pygame.Rect(pad_x, card_y, max(120, w - 2 * pad_x), card_h)
        ui.box(surf, card, T.FIELD, T.FIELD_BORDER, 12)

        n = len(self.rows)
        if n > 0:
            f_lbl = ui.font(12, bold=True)
            f_val = ui.font(12)
            val_max_w = max(40, card.w - 116)
            for i, (label, value) in enumerate(self.rows):
                ry = card.y + (i * card.h) // n
                next_ry = card.y + ((i + 1) * card.h) // n
                rh = next_ry - ry
                if i > 0:
                    pygame.draw.line(surf, T.DIVIDER, (card.x + 14, ry), (card.right - 14, ry))
                ui.text(surf, label, card.x + 14, ry + (rh - f_lbl.get_height()) // 2, T.MUTED, f_lbl, max_w=86)
                shown = ui.fit(value, val_max_w, f_val)
                vw = ui.width(shown, f_val)
                ui.text(surf, shown, card.right - 14 - vw, ry + (rh - f_val.get_height()) // 2, T.TEXT, f_val)

        self.form.draw(surf)

    def event(self, ev, pos):
        if self.form.event(ev, pos):
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self._close_win()
                return True
            if ev.key == pygame.K_u:
                self._sfx("click")
                self._launch("updates")
                return True
            if ev.key == pygame.K_m:
                self._sfx("click")
                self._launch("sysmon")
                return True
            if ev.key in (pygame.K_r, pygame.K_F5):
                self._load_info()
                self.redraw()
                return True
        return False
