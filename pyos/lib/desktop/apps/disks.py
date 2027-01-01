# Disks and installer: macOS Disk Utility style view of physical disks,
# mounted volumes, partition tables, FAT formatting, and PyKernel install.
import os
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App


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


def _blend(a, b, t):
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def _badge_style(kind):
    """Theme-aware (bg, border, fg) colors for status/bus/mount badges."""
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        if kind == "warn":
            return (0, 0, 0), T.RED, T.RED
        if kind == "ok":
            return (0, 0, 0), T.GREEN, T.GREEN
        if kind == "accent":
            return (0, 0, 0), (255, 255, 0), (255, 255, 0)
        return (0, 0, 0), T.FIELD_BORDER, T.TEXT

    if kind == "accent":
        base = T.ACCENT[:3]
    elif kind == "ok":
        base = T.GREEN[:3]
    elif kind == "warn":
        base = T.RED[:3]
    elif kind == "amber":
        base = T.YELLOW[:3]
    else:
        return T.BUTTON, T.DIVIDER, T.MUTED

    if mode == "oscuro":
        bg = _blend(T.FIELD[:3], base, 0.22)
        border = _blend(T.FIELD[:3], base, 0.50)
        fg = _blend(base, (255, 255, 255), 0.42)
    else:
        bg = _blend(T.FIELD[:3], base, 0.13)
        border = _blend(T.FIELD[:3], base, 0.36)
        fg = _blend(base, (16, 20, 28), 0.25)
    return bg, border, fg


class _DangerButton(ui.Button):
    """Destructive action button rendered with theme-aware warning emphasis."""

    def draw(self, surf):
        r = self.rect
        mode = getattr(T, "mode", "claro")
        base = T.RED[:3]
        if self.down:
            fill = tuple(max(0, c - 28) for c in base)
        elif self.hover:
            fill = tuple(min(255, c + 16) for c in base)
        else:
            fill = base
        border = (255, 255, 255) if mode == "contraste" else None
        ui.box(surf, r, fill, border, 8)
        if r.w > 8 and r.h > 8 and mode != "contraste":
            hi = tuple(min(255, c + 36) for c in fill)
            pygame.draw.line(surf, hi, (r.x + 6, r.y + 1), (r.right - 7, r.y + 1))
        f = ui.FONT()
        ui.text(surf, self.label, r.centerx, r.y + (r.h - f.get_height()) // 2, (255, 255, 255), f,
                r.w - 10, center=True)


class Disks(App):
    title = "Discos"
    size = (680, 580)
    VOLUMES = (("/", "Sistema (memoria)"), ("/disk", "Disco duro"), ("/usb", "Memoria USB"))

    def __init__(self, win):
        App.__init__(self, win)
        from kernel import disktool
        self.dt = disktool
        self.disks = []
        self._disk_info = []
        self.volumes = []
        self._vol_cards = []
        self._disk_installed = False
        self._disk_mounted = False
        self._fonts = {}
        self._font_sig = None
        self._icon = None
        try:
            from desktop import icons
            self._icon = icons.icon("disks", 32)
        except Exception:
            self._icon = None

        self.form = ui.Form()
        self.refresh_btn = self.form.add(ui.Button((570, 11, 96, 30), "Actualizar", self._on_refresh))
        self.list = self.form.add(ui.ListBox((14, 82, 294, 166), [], self.pick))
        self.install_btn = self.form.add(
            ui.Button((334, 150, 320, 26), "Instalar SnakeyOS en un disco…", self.open_installer, primary=True)
        )
        self.part_btn = self.form.add(
            ui.Button((334, 182, 320, 26), "Crear partición FAT (borra todo)", self.ask_partition)
        )
        self.confirm = self.form.add(
            _DangerButton((334, 214, 320, 26), "Confirmar: BORRAR el disco", self.partition)
        )
        self.confirm.visible = False
        self.view = self.form.add(ui.TextView((14, 424, 652, 126), [], mono=True))
        self.log = []

        # Cached layout geometry (recomputed only in resized / refresh)
        self._header_h = 52
        self._list_title_pos = (14, 60)
        self._inspector_rect = pygame.Rect(322, 82, 344, 166)
        self._vol_title_pos = (14, 260)
        self._vol_rects = []
        self._view_title_pos = (14, 402)
        self._footer_y = 558
        self._compact = False

        self.refresh(silent=True)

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

    def _bus_label(self, disk):
        cname = disk.__class__.__name__
        if cname == "ATADisk":
            return "IDE", "accent"
        if cname == "AHCIDisk":
            return "SATA/AHCI", "accent"
        if cname == "NVMe":
            return "NVMe", "ok"
        if cname == "VirtioBlk":
            return "VirtIO", "amber"
        return cname or "Disco", "neutral"

    def _disk_size_text(self, disk):
        sectors = int(getattr(disk, "sectors", 0) or 0)
        return self.human(sectors * 512)

    def usage(self):
        """(label, path, total bytes, free bytes) of each mounted volume."""
        out = []
        root = None
        for path, label in self.VOLUMES:
            try:
                st = os.statvfs(path)
            except (OSError, AttributeError):
                continue
            if not st or len(st) < 4:
                continue
            if path == "/":
                root = st
            elif st == root:                   # nothing mounted there: the system's own volume answered
                continue
            block = st[1] or st[0] or 0
            if block > 0 and st[2] and st[2] > 0:
                total = st[2] * block
                free = max(0, min(total, st[3] * block))
                out.append((label, path, total, free))
        return out

    def refresh(self, silent=False):
        """Probe disks, partition tables, and statvfs once and cache everything."""
        prev_sel = self.list.selected
        try:
            self.disks = list(self.dt.disks() or [])
        except Exception as e:
            self.disks = []
            self.log.append("error al detectar discos: %s" % e)

        info = []
        items = []
        for d in self.disks:
            try:
                desc = self.dt.describe(d)
            except Exception:
                desc = getattr(d, "model", None) or d.__class__.__name__
            model = getattr(d, "model", None) or desc.split(",")[0].strip() or "Disco"
            sectors = int(getattr(d, "sectors", 0) or 0)
            size_str = self._disk_size_text(d)
            bus_lbl, bus_kind = self._bus_label(d)
            readonly = bool(getattr(d, "readonly", False))
            try:
                parts = list(self.dt.partitions(d) or [])
            except Exception:
                parts = []
            try:
                table = self.dt.table_text(d)
            except Exception as e:
                table = "no se pudo leer la tabla de particiones (%s)" % e
            part_count = len(parts)
            part_badge = ("%d part." % part_count) if part_count else "Sin MBR"
            info.append({
                "disk": d,
                "desc": desc,
                "model": model,
                "sectors": sectors,
                "size": size_str,
                "bus": bus_lbl,
                "bus_kind": bus_kind,
                "readonly": readonly,
                "parts": parts,
                "part_badge": part_badge,
                "table": table,
            })
            items.append((model, d, size_str))

        self._disk_info = info
        self.list.items = items
        if items:
            self.list.selected = min(max(0, prev_sel), len(items) - 1)
        else:
            self.list.selected = -1
        self.confirm.visible = False

        self.volumes = self.usage()
        self._disk_mounted = False
        try:
            self._disk_installed = bool(self.dt.installed("/disk"))
        except Exception:
            self._disk_installed = False

        cards = []
        for label, path, total, free in self.volumes:
            if path == "/disk":
                self._disk_mounted = True
            used = max(0, total - free)
            share = _clamp01(used / float(total)) if total > 0 else 0.0
            pct = int(share * 100.0 + 0.5)
            if path == "/":
                kind_lbl, kind_style = "RAMFS", "neutral"
            elif path == "/disk":
                kind_lbl, kind_style = "FAT", "accent"
            elif path == "/usb":
                kind_lbl, kind_style = "USB", "amber"
            else:
                kind_lbl, kind_style = "FS", "neutral"
            cards.append({
                "label": label,
                "path": path,
                "total": total,
                "free": free,
                "used": used,
                "share": share,
                "pct_str": "%d%%" % pct,
                "stat_str": "%s libres de %s" % (self.human(free), self.human(total)),
                "kind_lbl": kind_lbl,
                "kind_style": kind_style,
                "installed": (path == "/disk" and self._disk_installed),
            })
        self._vol_cards = cards

        w = getattr(self.win, "w", self.size[0])
        h = getattr(self.win, "h", self.size[1])
        self._layout(w, h)
        self._sync_view()
        if not silent:
            self.redraw()

    def _on_refresh(self):
        self.refresh()

    def _sync_view(self):
        i = self.list.selected
        if 0 <= i < len(self._disk_info):
            d = self._disk_info[i]
            lines = ["Disco: %s  (%s, %d sectores)" % (d["desc"], d["bus"], d["sectors"]), ""]
            lines += d["table"].split("\n")
            if self.log:
                lines += ["", "--- Registro ---"] + self.log
            self.view.lines = lines
        else:
            lines = ["No hay discos fisicos detectados (IDE, SATA/AHCI, NVMe o VirtIO)."]
            if self.log:
                lines += ["", "--- Registro ---"] + self.log
            self.view.lines = lines

    def pick(self, item):
        self.confirm.visible = False
        self._sync_view()
        self.redraw()

    def say(self, s):
        self.log.append(s)
        if len(self.log) > 200:
            self.log = self.log[-150:]
        self._sync_view()
        self.view.top = max(0, len(self.view.lines) - self.view.rows())
        self.redraw()
        try:
            from desktop import wm
            if getattr(wm, "wm", None) is not None:
                wm.wm.draw()
        except Exception:
            pass

    def open_installer(self):
        from desktop import wm
        wm.wm.launch("installer")

    def install(self):
        has_disk = self._disk_mounted
        try:
            from kernel import ata
            if ata.disk is None and not has_disk:
                _sfx("error")
                self.say("no hay disco montado en /disk")
                return
        except Exception:
            if not has_disk:
                _sfx("error")
                self.say("no hay disco montado en /disk")
                return
        try:
            self.dt.install("/disk", self.say)
            self.say("listo: al arrancar, /disk/system/lib va primero en la ruta de import")
            _sfx("notify")
            self.refresh()
        except Exception as e:
            _sfx("error")
            self.say("error: %s" % e)

    def ask_partition(self):
        i = self.list.selected
        if not (0 <= i < len(self._disk_info)):
            _sfx("error")
            self.say("selecciona un disco primero")
            return
        if self._disk_info[i]["readonly"]:
            _sfx("error")
            self.say("el disco seleccionado es de solo lectura")
            return
        self.confirm.visible = not self.confirm.visible
        self.redraw()

    def partition(self):
        self.confirm.visible = False
        i = self.list.selected
        if not (0 <= i < len(self.disks)):
            _sfx("error")
            return
        disk = self.disks[i]
        if getattr(disk, "readonly", False):
            _sfx("error")
            self.say("el disco seleccionado es de solo lectura")
            return
        try:
            start, count = self.dt.partition(disk)
            _sfx("notify")
            self.say("particion creada: %d MiB desde el sector %d, formateada FAT" % (count >> 11, start))
            self.say("reinicia para montarla en /disk")
            self.refresh()
        except Exception as e:
            _sfx("error")
            self.say("error: %s" % e)

    def _layout(self, w, h):
        w = max(280, int(w))
        h = max(240, int(h))
        pad = 14
        gap = 12
        self._header_h = 52
        self._compact = w < 520

        btn_w = 96 if w >= 420 else 72
        self.refresh_btn.label = "Actualizar" if w >= 420 else "Act."
        self.refresh_btn.rect = pygame.Rect(w - pad - btn_w, 11, btn_w, 30)

        y = self._header_h + 10
        self._list_title_pos = (pad, y)
        y += 20

        top_h = 164
        if self._compact:
            list_h = 84
            self.list.rect = pygame.Rect(pad, y, w - pad * 2, list_h)
            iy = y + list_h + 8
            ih = 152
            self._inspector_rect = pygame.Rect(pad, iy, w - pad * 2, ih)
            bx = pad + 12
            bw = max(80, w - pad * 2 - 24)
            self.install_btn.rect = pygame.Rect(bx, iy + 58, bw, 26)
            self.part_btn.rect = pygame.Rect(bx, iy + 88, bw, 26)
            self.confirm.rect = pygame.Rect(bx, iy + 118, bw, 26)
            y = iy + ih + 12
        else:
            list_w = max(180, int((w - pad * 2 - gap) * 0.45))
            insp_x = pad + list_w + gap
            insp_w = max(180, w - pad - insp_x)
            self.list.rect = pygame.Rect(pad, y, list_w, top_h)
            self._inspector_rect = pygame.Rect(insp_x, y, insp_w, top_h)
            bx = insp_x + 12
            bw = max(80, insp_w - 24)
            self.install_btn.rect = pygame.Rect(bx, y + 68, bw, 26)
            self.part_btn.rect = pygame.Rect(bx, y + 100, bw, 26)
            self.confirm.rect = pygame.Rect(bx, y + 131, bw, 26)
            y += top_h + 12

        self._vol_title_pos = (pad, y)
        y += 20

        n_vols = max(1, len(self._vol_cards))
        footer_h = 26
        self._footer_y = h - 22
        avail_after_vol_title = h - footer_h - y
        # Reserve reasonable height for the bottom partition/log TextView
        min_view_block = 96
        max_vols_h = max(46, avail_after_vol_title - min_view_block)
        card_gap = 7
        card_h = 52 if max_vols_h >= n_vols * 52 + (n_vols - 1) * card_gap else 44
        if n_vols * card_h + (n_vols - 1) * card_gap > max_vols_h:
            card_h = max(38, (max_vols_h - (n_vols - 1) * card_gap) // n_vols)

        self._vol_rects = []
        for idx in range(n_vols):
            self._vol_rects.append(pygame.Rect(pad, y, w - pad * 2, card_h))
            y += card_h + card_gap

        y += 4
        self._view_title_pos = (pad, y)
        y += 20
        view_h = max(48, h - footer_h - y - 4)
        self.view.rect = pygame.Rect(pad, y, w - pad * 2, view_h)

    def resized(self, w, h):
        self._layout(w, h)

    def _draw_badge(self, surf, x, y, text_s, kind="neutral"):
        f = self._f(11, bold=True)
        tw = ui.width(text_s, f)
        bw = tw + 14
        bh = 18
        bg, border, fg = _badge_style(kind)
        ui.box(surf, (x, y, bw, bh), bg, border, 9)
        ui.text(surf, text_s, x + 7, y + (bh - f.get_height()) // 2, fg, f)
        return bw

    def _draw_header(self, surf, w):
        hh = self._header_h
        mode = getattr(T, "mode", "claro")
        if mode == "contraste":
            pygame.draw.rect(surf, T.TITLE_BG, (0, 0, w, hh))
        else:
            surf.blit(glass.panel(w, hh, radius=0, alpha=185, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, hh - 1), (w, hh - 1))

        tx = 14
        if self._icon is not None:
            surf.blit(self._icon, (14, (hh - 32) // 2))
            tx = 54
        else:
            ui.box(surf, (14, (hh - 30) // 2, 30, 30), T.ACCENT, None, 8)
            ui.text(surf, "D", 29, (hh - self._f(14, bold=True).get_height()) // 2,
                    T.ACCENT_TEXT, self._f(14, bold=True), center=True)
            tx = 52

        max_tw = max(80, self.refresh_btn.rect.x - tx - 12)
        f_title = self._f(16, bold=True)
        f_sub = self._f(11)
        ui.text(surf, "Discos", tx, 8, T.TEXT, f_title, max_tw)

        n_d = len(self._disk_info)
        n_v = len(self._vol_cards)
        d_txt = "%d %s" % (n_d, "disco" if n_d == 1 else "discos")
        v_txt = "%d %s" % (n_v, "volumen" if n_v == 1 else "volumenes")
        sub = "%s · %s" % (d_txt, v_txt)
        if self._disk_installed:
            sub += " · PyKernel instalado"
        ui.text(surf, sub, tx, 30, T.MUTED, f_sub, max_tw)

    def _draw_inspector(self, surf):
        r = self._inspector_rect
        ui.box(surf, r, T.FIELD, T.DIVIDER, 10)
        f_head = self._f(14, bold=True)
        f_sub = self._f(11)
        pad_x = r.x + 12
        inner_w = max(40, r.w - 24)

        i = self.list.selected
        if 0 <= i < len(self._disk_info):
            d = self._disk_info[i]
            sw = ui.width(d["size"], f_head)
            ui.text(surf, d["model"], pad_x, r.y + 10, T.TEXT, f_head, max(40, inner_w - sw - 10))
            ui.text(surf, d["size"], r.right - 12 - sw, r.y + 10, T.ACCENT, f_head)

            bx = pad_x
            by = r.y + 34
            bx += self._draw_badge(surf, bx, by, d["bus"], d["bus_kind"]) + 6
            if bx + 70 <= r.right - 12:
                bx += self._draw_badge(surf, bx, by, d["part_badge"], "neutral") + 6
            if d["readonly"] and bx + 80 <= r.right - 12:
                self._draw_badge(surf, bx, by, "Solo lectura", "warn")
            elif self._disk_mounted and i == 0 and bx + 64 <= r.right - 12:
                self._draw_badge(surf, bx, by, "/disk", "ok")
        else:
            ui.text(surf, "Sin disco seleccionado", pad_x, r.y + 12, T.MUTED, f_head, inner_w)
            ui.text(surf, "Conecta un disco o pulsa F5 para buscar.", pad_x, r.y + 34, T.MUTED, f_sub, inner_w)

        div_y = self.install_btn.rect.y - 7
        pygame.draw.line(surf, T.DIVIDER, (r.x + 10, div_y), (r.right - 10, div_y))

    def _draw_volumes(self, surf):
        f_sec = self._f(12, bold=True)
        f_lbl = self._f(13, bold=True)
        f_stat = self._f(12)
        f_pct = self._f(12, bold=True)
        ui.text(surf, "Volumenes montados", self._vol_title_pos[0], self._vol_title_pos[1], T.TEXT, f_sec)

        if not self._vol_cards:
            r = self._vol_rects[0]
            ui.box(surf, r, T.FIELD, T.DIVIDER, 10)
            ui.text(surf, "Ningun volumen montado", r.x + 14, r.y + (r.h - f_stat.get_height()) // 2, T.MUTED, f_stat)
            return

        mode = getattr(T, "mode", "claro")
        for idx, card in enumerate(self._vol_cards):
            if idx >= len(self._vol_rects):
                break
            r = self._vol_rects[idx]
            ui.box(surf, r, T.FIELD, T.DIVIDER, 10)

            lx = r.x + 12
            ly = r.y + (7 if r.h >= 48 else 5)
            pct_w = ui.width(card["pct_str"], f_pct)
            stat_w = ui.width(card["stat_str"], f_stat)
            right_reserve = pct_w + stat_w + 26

            title_max = max(60, r.w - 24 - right_reserve)
            tw = ui.text(surf, card["label"], lx, ly, T.TEXT, f_lbl, title_max)

            bx = lx + tw + 8
            if bx + 48 < r.right - right_reserve:
                bx += self._draw_badge(surf, bx, ly, card["path"], "neutral") + 5
            if bx + 48 < r.right - right_reserve:
                bx += self._draw_badge(surf, bx, ly, card["kind_lbl"], card["kind_style"]) + 5
            if card["installed"] and bx + 56 < r.right - right_reserve:
                self._draw_badge(surf, bx, ly, "Sistema", "ok")

            # Right-aligned usage stats & percentage
            share = card["share"]
            bar_col = T.RED if share > 0.9 else (T.YELLOW if share > 0.75 else T.ACCENT)
            if mode == "contraste" and share <= 0.75:
                bar_col = (0, 220, 255)

            ui.text(surf, card["pct_str"], r.right - 12 - pct_w, ly, bar_col, f_pct)
            ui.text(surf, card["stat_str"], r.right - 20 - pct_w - stat_w, ly, T.MUTED, f_stat)

            # Segmented rounded storage usage bar
            bar_x = r.x + 12
            bar_w = max(24, r.w - 24)
            bar_h = 9 if r.h >= 48 else 7
            bar_y = r.bottom - bar_h - (9 if r.h >= 48 else 7)
            track_col = T.DIVIDER if mode != "contraste" else (48, 48, 48)
            pygame.draw.rect(surf, track_col, (bar_x, bar_y, bar_w, bar_h), 0, 4)

            if share > 0.0:
                fill_w = max(6, int(bar_w * share + 0.5))
                fill_w = min(bar_w, fill_w)
                pygame.draw.rect(surf, bar_col, (bar_x, bar_y, fill_w, bar_h), 0, 4)
                if mode != "contraste" and fill_w > 12 and bar_h >= 7:
                    hi = tuple(min(255, c + 42) for c in bar_col[:3])
                    pygame.draw.line(surf, hi, (bar_x + 3, bar_y + 1), (bar_x + fill_w - 4, bar_y + 1))

            # Subtle segment dividers (20% intervals) for macOS segmented bar look
            if bar_w >= 80:
                for seg in range(1, 5):
                    sx = bar_x + (bar_w * seg) // 5
                    pygame.draw.line(surf, T.FIELD, (sx, bar_y), (sx, bar_y + bar_h - 1), 2)

    def draw(self, surf):
        w = getattr(self.win, "w", surf.get_width())
        h = getattr(self.win, "h", surf.get_height())
        surf.fill(T.WIN_BG)

        self._draw_header(surf, w)

        f_sec = self._f(12, bold=True)
        ui.text(surf, "Unidades fisicas", self._list_title_pos[0], self._list_title_pos[1], T.TEXT, f_sec)
        self._draw_inspector(surf)
        self._draw_volumes(surf)
        ui.text(surf, "Particiones y registro", self._view_title_pos[0], self._view_title_pos[1], T.TEXT, f_sec)

        self.form.draw(surf)

        if not self._disk_info:
            lr = self.list.rect
            f_empty = self._f(12)
            ui.text(surf, "No hay discos detectados", lr.centerx, lr.centery - f_empty.get_height() // 2,
                    T.MUTED, f_empty, lr.w - 20, center=True)

        ui.text(
            surf,
            "Instalar copia /lib, /bin y /etc a /disk/system (sobrevive al apagado; arranque via GRUB). F5/R actualiza.",
            14, self._footer_y, T.MUTED, self._f(11), max_w=max(60, w - 28),
        )

    def human(self, n):
        n = float(max(0, n))
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if n < 1024.0 or unit == "TB":
                return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
            n /= 1024.0
        return "0 B"

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_F5, pygame.K_r):
                _sfx("click")
                self.refresh()
                return True
            if ev.key == pygame.K_ESCAPE and self.confirm.visible:
                _sfx("click")
                self.confirm.visible = False
                self.redraw()
                return True
        return self.form.event(ev, pos)
