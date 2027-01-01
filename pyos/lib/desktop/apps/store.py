# Store: SnakeyOS apps (.py files) and Python packages (macOS App Store style).
#
# An app is one .py file with a '# pyos-app' header (see desktop/apps).
# Install one from a URL or a file (a USB stick, say): it goes to
# /disk/apps and shows up in the launcher. Plain pygame games are welcome
# too: they get a header and run full screen.
import time
import pygame
from desktop import theme as T, ui, icons, glass
from desktop.wm import App

try:
    import _thread
except ImportError:
    _thread = None


APP_CATEGORIES = ("Todas", "Productividad", "Juegos", "Utilidades", "Instaladas")
PKG_FILTERS = ("Instalados", "Catálogo")

_CAT_MAP = {
    "solitario": "Juegos",
    "cubo": "Juegos",
    "espacio": "Juegos",
    "pelota": "Juegos",
    "snake": "Juegos",
    "blocks": "Juegos",
    "mines": "Juegos",
    "notas": "Productividad",
    "bloc": "Productividad",
    "escritor": "Productividad",
    "hoja": "Productividad",
    "presentaciones": "Productividad",
    "calendario": "Productividad",
    "tareas": "Productividad",
    "lupa": "Utilidades",
    "recortes": "Utilidades",
    "caracteres": "Utilidades",
    "teclado": "Utilidades",
}

_PKG_PALETTE = (
    ((62, 134, 245), (34, 92, 198)),
    ((134, 88, 232), (96, 56, 186)),
    ((38, 168, 118), (22, 124, 84)),
    ((228, 128, 44), (186, 90, 24)),
    ((218, 74, 134), (168, 44, 96)),
    ((32, 158, 174), (18, 116, 132)),
)


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _dispatch(fn):
    try:
        from desktop import wm
        if wm.wm is not None:
            wm.wm.later(fn)
            return
    except Exception:
        pass
    fn()


def _theme_tokens():
    """Theme-aware colors for cards, pills, and borders (Light / Dark / Contrast)."""
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        return {
            "card": (8, 8, 8),
            "card_hi": (28, 28, 28),
            "card_border": T.FIELD_BORDER,
            "pill_bg": (20, 20, 20),
            "pill_fg": T.TEXT,
            "pill_border": T.FIELD_BORDER,
            "ok_bg": (0, 64, 20),
            "ok_fg": (140, 255, 160),
            "ok_border": (140, 255, 160),
            "err_bg": (80, 0, 0),
            "err_fg": (255, 170, 170),
            "err_border": (255, 120, 120),
            "track": (24, 24, 24),
            "seg_on": T.ACCENT,
            "seg_fg": T.ACCENT_TEXT,
        }
    if mode == "oscuro":
        return {
            "card": (38, 42, 54),
            "card_hi": (46, 52, 66),
            "card_border": (66, 72, 90),
            "pill_bg": (52, 58, 74),
            "pill_fg": (202, 210, 226),
            "pill_border": (78, 86, 108),
            "ok_bg": (26, 74, 48),
            "ok_fg": (122, 232, 158),
            "ok_border": (48, 124, 78),
            "err_bg": (82, 34, 40),
            "err_fg": (255, 148, 148),
            "err_border": (142, 56, 64),
            "track": (44, 48, 62),
            "seg_on": T.ACCENT,
            "seg_fg": T.ACCENT_TEXT,
        }
    return {
        "card": (255, 255, 255),
        "card_hi": (245, 248, 255),
        "card_border": (214, 220, 232),
        "pill_bg": (236, 240, 248),
        "pill_fg": (76, 86, 104),
        "pill_border": (214, 220, 232),
        "ok_bg": (222, 246, 230),
        "ok_fg": (24, 128, 60),
        "ok_border": (166, 224, 186),
        "err_bg": (254, 232, 232),
        "err_fg": (196, 44, 44),
        "err_border": (244, 188, 188),
        "track": (232, 236, 244),
        "seg_on": T.ACCENT,
        "seg_fg": T.ACCENT_TEXT,
    }


def _category_for(name, meta):
    cat = _CAT_MAP.get(name)
    if cat:
        return cat
    return "Juegos" if meta.get("mode") == "fullscreen" else "Utilidades"


class CatalogView(ui.Widget):
    """Responsive rounded Liquid Glass card grid/list with icons, pills, and card buttons."""

    def __init__(self, rect, store):
        ui.Widget.__init__(self, rect)
        self.store = store
        self.items = []
        self.selected = -1
        self.scroll_y = 0
        self.hover_idx = -1
        self.hover_btn = None
        self.down_btn = None
        self._last_click = (0, -1)
        self._view_surf = None
        self._view_size = (0, 0)
        self.pad = 10
        self.gap = 10
        self.card_h = 94

    def set_rect(self, rect):
        self.rect = pygame.Rect(rect)
        sz = (max(1, self.rect.w), max(1, self.rect.h))
        if sz != self._view_size:
            self._view_surf = pygame.Surface(sz)
            self._view_size = sz
        self._clamp_scroll()

    def set_items(self, items, preserve_key=None):
        prev_key = preserve_key
        if prev_key is None and 0 <= self.selected < len(self.items):
            prev_key = self.items[self.selected].get("name")
        self.items = list(items)
        self.hover_idx = -1
        self.hover_btn = None
        self.down_btn = None
        if not self.items:
            self.selected = -1
            self.scroll_y = 0
            return
        self.selected = 0
        if prev_key is not None:
            for i, it in enumerate(self.items):
                if it.get("name") == prev_key:
                    self.selected = i
                    break
        self._clamp_scroll()

    def _cols(self):
        return 2 if self.rect.w >= 540 else 1

    def _layout_metrics(self):
        cols = self._cols()
        rows = (len(self.items) + cols - 1) // cols if self.items else 0
        total_h = self.pad * 2 + rows * self.card_h + max(0, rows - 1) * self.gap
        scroll_pad = 12 if total_h > self.rect.h else 0
        avail = max(120, self.rect.w - self.pad * 2 - scroll_pad - self.gap * (cols - 1))
        card_w = avail // cols
        return cols, rows, card_w, total_h, scroll_pad

    def _clamp_scroll(self):
        _, _, _, total_h, _ = self._layout_metrics()
        max_s = max(0, total_h - self.rect.h)
        if self.scroll_y < 0:
            self.scroll_y = 0
        elif self.scroll_y > max_s:
            self.scroll_y = max_s

    def _ensure_visible(self, idx):
        if idx < 0 or idx >= len(self.items):
            return
        cols = self._cols()
        row = idx // cols
        top = self.pad + row * (self.card_h + self.gap)
        bot = top + self.card_h
        if top < self.scroll_y + self.pad:
            self.scroll_y = max(0, top - self.pad)
        elif bot > self.scroll_y + self.rect.h - self.pad:
            self.scroll_y = max(0, bot - self.rect.h + self.pad)
        self._clamp_scroll()

    def _card_rect(self, idx, cols, card_w):
        col = idx % cols
        row = idx // cols
        x = self.pad + col * (card_w + self.gap)
        y = self.pad + row * (self.card_h + self.gap) - self.scroll_y
        return pygame.Rect(x, y, card_w, self.card_h)

    def _card_buttons(self, r, item):
        by = r.bottom - 33
        bh = 24
        bx = r.x + 70
        busy_item = self.store.busy_item
        if self.store.tab == 0:
            if not item.get("launchable", True):
                return []
            btns = [("open", "Abrir", pygame.Rect(bx, by, 72, bh), "primary")]
            if item.get("user_installed"):
                btns.append(("remove", "Quitar", pygame.Rect(bx + 78, by, 72, bh), "danger"))
            return btns
        if item.get("placeholder"):
            return []
        name = item["name"]
        if self.store.busy and busy_item == name:
            return [("busy", "Instalando...", pygame.Rect(bx, by, 102, bh), "disabled")]
        if item.get("installed"):
            return [
                ("install", "Reinstalar", pygame.Rect(bx, by, 84, bh), "secondary"),
                ("remove", "Quitar", pygame.Rect(bx + 90, by, 70, bh), "danger"),
            ]
        return [("install", "Instalar", pygame.Rect(bx, by, 82, bh), "primary")]

    def _local_pos(self, pos):
        if pos is None or not self.rect.collidepoint(pos):
            return None
        return (pos[0] - self.rect.x, pos[1] - self.rect.y)

    def _hit(self, lpos):
        if lpos is None or not self.items:
            return -1, None
        cols, _, card_w, _, _ = self._layout_metrics()
        for i, it in enumerate(self.items):
            r = self._card_rect(i, cols, card_w)
            if r.bottom <= 0 or r.y >= self.rect.h:
                continue
            if r.collidepoint(lpos):
                for act, _, br, style in self._card_buttons(r, it):
                    if style != "disabled" and br.collidepoint(lpos):
                        return i, act
                return i, None
        return -1, None

    def _draw_pill(self, surf, x, y, text_s, bg, fg, border, f):
        tw = ui.width(text_s, f)
        pw = tw + 14
        ph = 18
        ui.box(surf, (x, y, pw, ph), bg, border, 9)
        ui.text(surf, text_s, x + 7, y + (ph - f.get_height()) // 2, fg, f)
        return pw

    def _draw_pkg_badge(self, surf, x, y, name, size=46):
        h = 0
        for ch in name:
            h = (h * 33 + ord(ch)) & 0xFFFF
        top, bot = _PKG_PALETTE[h % len(_PKG_PALETTE)]
        ui.box(surf, (x, y, size, size), top, bot, 11)
        if getattr(T, "mode", "claro") != "contraste":
            pygame.draw.line(surf, tuple(min(255, c + 36) for c in top), (x + 6, y + 1), (x + size - 7, y + 1))
        f = ui.font(18, bold=True)
        letter = (name[:1] or "?").upper()
        ui.text(surf, letter, x + size // 2, y + (size - f.get_height()) // 2, (255, 255, 255), f, center=True)

    def _draw_empty(self, vs, tok):
        vw, vh = self._view_size
        cw = min(440, max(200, vw - 40))
        ch = 112
        cx = (vw - cw) // 2
        cy = max(18, (vh - ch) // 2 - 8)
        ui.box(vs, (cx, cy, cw, ch), tok["card"], tok["card_border"], 14)
        f_title = ui.font(14, bold=True)
        f_sub = ui.font(12)
        if self.store.busy:
            dots = "." * (1 + (self.store.spin_step % 3))
            title = "Conectando con micropython-lib" + dots
            sub = self.store.msg or "Descargando índice de paquetes..."
            ui.text(vs, title, cx + cw // 2, cy + 28, T.ACCENT, f_title, cw - 28, center=True)
            ui.text(vs, sub, cx + cw // 2, cy + 56, T.MUTED, f_sub, cw - 28, center=True)
            return
        if self.store.tab == 0:
            title = "Sin aplicaciones coincidentes"
            sub = "Prueba otro filtro o pega una URL/.py arriba para instalar."
        elif self.store.pkg_subtab == "installed":
            title = "No hay paquetes Python instalados"
            sub = "Busca en micropython-lib arriba (ej: pystone, json, base64)."
        else:
            title = "Sin resultados"
            sub = self.store.msg or "Escribe un término y pulsa Buscar para consultar el catálogo."
        ui.text(vs, title, cx + cw // 2, cy + 30, T.TEXT, f_title, cw - 28, center=True)
        ui.text(vs, sub, cx + cw // 2, cy + 58, T.MUTED, f_sub, cw - 28, center=True)

    def draw(self, surf):
        if self._view_surf is None:
            self.set_rect(self.rect)
        vs = self._view_surf
        vs.fill(T.WIN_BG)
        tok = _theme_tokens()

        if not self.items:
            self._draw_empty(vs, tok)
            surf.blit(vs, self.rect.topleft)
            return

        cols, rows, card_w, total_h, scroll_pad = self._layout_metrics()
        f_title = ui.font(14, bold=True)
        f_sub = ui.font(12)
        f_pill = ui.font(10, bold=True)
        f_btn = ui.font(12, bold=True)
        contrast = getattr(T, "mode", "claro") == "contraste"

        first_row = max(0, (self.scroll_y - self.pad) // (self.card_h + self.gap))
        last_row = min(rows - 1, (self.scroll_y + self.rect.h) // (self.card_h + self.gap) + 1)

        for row in range(first_row, last_row + 1):
            for col in range(cols):
                idx = row * cols + col
                if idx >= len(self.items):
                    break
                it = self.items[idx]
                r = self._card_rect(idx, cols, card_w)
                chosen = idx == self.selected
                hovered = idx == self.hover_idx
                fill = tok["card_hi"] if (hovered or chosen) else tok["card"]
                border = T.ACCENT if chosen else tok["card_border"]
                ui.box(vs, r, fill, border, 12)

                if self.store.tab == 0:
                    ico = self.store.app_icon(it)
                    vs.blit(ico, (r.x + 12, r.y + 14))
                    status_txt = "Instalada" if it["user_installed"] else "Sistema"
                    s_bg = tok["ok_bg"] if it["user_installed"] else tok["pill_bg"]
                    s_fg = tok["ok_fg"] if it["user_installed"] else tok["pill_fg"]
                    s_bd = tok["ok_border"] if it["user_installed"] else tok["pill_border"]
                    pill_w = ui.width(status_txt, f_pill) + 14
                    ui.text(vs, it["label"], r.x + 70, r.y + 12, T.TEXT, f_title,
                            max(40, r.w - 86 - pill_w))
                    self._draw_pill(vs, r.right - pill_w - 10, r.y + 11, status_txt, s_bg, s_fg, s_bd, f_pill)
                    cw = self._draw_pill(vs, r.x + 70, r.y + 34, it["category"],
                                         tok["pill_bg"], tok["pill_fg"], tok["pill_border"], f_pill)
                    ui.text(vs, it["mode_label"], r.x + 76 + cw, r.y + 35, T.MUTED, f_sub,
                            max(30, r.w - 92 - cw))
                else:
                    if it.get("placeholder"):
                        ui.text(vs, it["label"], r.x + 16, r.y + (r.h - f_title.get_height()) // 2,
                                T.MUTED, f_title, r.w - 32)
                        continue
                    self._draw_pkg_badge(vs, r.x + 12, r.y + 14, it["name"], 46)
                    installed = it.get("installed")
                    status_txt = "Instalado" if installed else "Disponible"
                    s_bg = tok["ok_bg"] if installed else tok["pill_bg"]
                    s_fg = tok["ok_fg"] if installed else tok["pill_fg"]
                    s_bd = tok["ok_border"] if installed else tok["pill_border"]
                    pill_w = ui.width(status_txt, f_pill) + 14
                    ui.text(vs, it["name"], r.x + 70, r.y + 12, T.TEXT, f_title,
                            max(40, r.w - 86 - pill_w))
                    self._draw_pill(vs, r.right - pill_w - 10, r.y + 11, status_txt, s_bg, s_fg, s_bd, f_pill)
                    ver = it.get("version") or "latest"
                    vw_p = self._draw_pill(vs, r.x + 70, r.y + 34, "v" + str(ver),
                                           tok["pill_bg"], tok["pill_fg"], tok["pill_border"], f_pill)
                    desc = it.get("desc") or ("Instalado en /disk/lib" if installed else "micropython-lib")
                    ui.text(vs, desc, r.x + 76 + vw_p, r.y + 35, T.MUTED, f_sub,
                            max(30, r.w - 92 - vw_p))

                for act, blabel, br, style in self._card_buttons(r, it):
                    is_down = self.down_btn == (idx, act)
                    is_hov = self.hover_btn == (idx, act)
                    if style == "primary":
                        bfill = tuple(max(0, c - 24) for c in T.ACCENT) if is_down else (
                            tuple(min(255, c + 16) for c in T.ACCENT) if is_hov else T.ACCENT)
                        bborder = T.FIELD_BORDER if contrast else None
                        bfg = T.ACCENT_TEXT
                    elif style == "danger":
                        bfill = tok["err_bg"] if (is_hov or is_down) else tok["card"]
                        bborder = tok["err_border"]
                        bfg = tok["err_fg"]
                    elif style == "disabled":
                        bfill = tok["pill_bg"]
                        bborder = tok["pill_border"]
                        bfg = T.MUTED
                    else:
                        bfill = T.SELECT if is_down else (T.BUTTON_HI if is_hov else T.BUTTON)
                        bborder = T.FIELD_BORDER
                        bfg = T.TEXT
                    ui.box(vs, br, bfill, bborder, 8)
                    if style == "primary" and not contrast and br.w > 10:
                        hi = tuple(min(255, c + 36) for c in bfill[:3])
                        pygame.draw.line(vs, hi, (br.x + 5, br.y + 1), (br.right - 6, br.y + 1))
                    ui.text(vs, blabel, br.centerx, br.y + (br.h - f_btn.get_height()) // 2,
                            bfg, f_btn, br.w - 8, center=True)

        if total_h > self.rect.h:
            track_h = max(8, self.rect.h - 12)
            thumb_h = max(22, track_h * self.rect.h // max(1, total_h))
            max_s = max(1, total_h - self.rect.h)
            thumb_y = 6 + (track_h - thumb_h) * self.scroll_y // max_s
            pygame.draw.rect(vs, T.MUTED, (self.rect.w - 7, thumb_y, 4, thumb_h), 0, 2)

        surf.blit(vs, self.rect.topleft)

    def _trigger_card(self, idx, act):
        if idx < 0 or idx >= len(self.items):
            return
        it = self.items[idx]
        if it.get("placeholder"):
            return
        if self.store.tab == 0:
            if act == "remove":
                self.store.uninstall(it)
            else:
                self.store.open_app(it)
        else:
            if act == "remove":
                self.store.remove_pkg(it["name"])
            else:
                self.store.install_pkg(it["name"])

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            lpos = self._local_pos(pos)
            ni, na = self._hit(lpos)
            nb = (ni, na) if (ni >= 0 and na is not None) else None
            if ni != self.hover_idx or nb != self.hover_btn:
                self.hover_idx = ni
                self.hover_btn = nb
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONDOWN:
            lpos = self._local_pos(pos)
            if lpos is None:
                if self.focus:
                    self.focus = False
                    return False
                return False
            self.focus = True
            if ev.button in (4, 5):
                step = -44 if ev.button == 4 else 44
                self.scroll_y += step
                self._clamp_scroll()
                return True
            if ev.button == 1:
                idx, act = self._hit(lpos)
                if idx >= 0:
                    self.selected = idx
                    self._ensure_visible(idx)
                    if act is not None:
                        self.down_btn = (idx, act)
                        return True
                    now = time.ticks_ms()
                    double = self._last_click[1] == idx and time.ticks_diff(now, self._last_click[0]) < 450
                    self._last_click = (now, idx)
                    _sfx("click")
                    if double:
                        self._trigger_card(idx, "open" if self.store.tab == 0 else "install")
                return True
            return False

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down_btn is not None:
            idx, act = self.down_btn
            self.down_btn = None
            lpos = self._local_pos(pos)
            hi, ha = self._hit(lpos)
            if (hi, ha) == (idx, act):
                _sfx("click")
                self._trigger_card(idx, act)
            return True

        if self.focus and ev.type == pygame.KEYDOWN and self.items:
            cols = self._cols()
            k = ev.key
            delta = None
            if k == pygame.K_LEFT:
                delta = -1
            elif k == pygame.K_RIGHT:
                delta = 1
            elif k == pygame.K_UP:
                delta = -cols
            elif k == pygame.K_DOWN:
                delta = cols
            elif k == pygame.K_PAGEUP:
                delta = -cols * 3
            elif k == pygame.K_PAGEDOWN:
                delta = cols * 3
            if delta is not None:
                cur = 0 if self.selected < 0 else self.selected
                self.selected = max(0, min(len(self.items) - 1, cur + delta))
                self._ensure_visible(self.selected)
                _sfx("click")
                return True
            if k == pygame.K_RETURN and 0 <= self.selected < len(self.items):
                _sfx("click")
                self._trigger_card(self.selected, "open" if self.store.tab == 0 else "install")
                return True
        return False


class Store(App):
    title = "Tienda"
    size = (740, 500)

    def __init__(self, win):
        App.__init__(self, win)
        self.tab = 0
        self.msg = ""
        self.status_kind = "idle"
        self.busy = False
        self.busy_item = None
        self.spin_step = 0
        self._spin_q = -1

        self.app_cat = "Todas"
        self.pkg_subtab = "installed"
        self._apps_all = []
        self._pkg_installed = {}
        self._pkg_results = []
        self._app_icons = {}

        self._filter_text = ""
        self._source_text = ""
        self._query_text = ""
        self._tab_rects = []
        self._pill_rects = []
        self._hover_tab = -1
        self._hover_pill = -1
        self._header_h = 122
        self._footer_h = 34

        self.catalog = CatalogView((12, 130, 500, 300), self)
        self.list = self.catalog
        self.source = None
        self.query = None
        self.filter_field = None
        self.form = ui.Form()

        self.build()
        self.fill_apps()
        self._load_installed_pkgs()

    def app_icon(self, item):
        key = (item["icon"], item["label"])
        ico = self._app_icons.get(key)
        if ico is None:
            ico = icons.icon(item["icon"], 48, label=item["label"])
            self._app_icons[key] = ico
        return ico

    def _save_inputs(self):
        if self.filter_field is not None:
            self._filter_text = self.filter_field.text
        if self.source is not None:
            self._source_text = self.source.text
        if self.query is not None:
            self._query_text = self.query.text

    def build(self):
        self._save_inputs()
        w, h = self.win.w, self.win.h
        f = self.form = ui.Form()

        compact = w < 540
        self._header_h = 158 if (self.tab == 0 and compact) else 122
        self._footer_h = 34

        # Tab segmented buttons (drawn custom in Liquid Glass header; track rects here)
        tab_labels = ("Apps", "Paquetes") if w < 620 else ("Apps de SnakeyOS", "Paquetes Python")
        f_tab = ui.font(12, bold=True)
        tw0 = ui.width(tab_labels[0], f_tab) + 22
        tw1 = ui.width(tab_labels[1], f_tab) + 22
        seg_w = tw0 + tw1 + 6
        refresh_w = 34 if w < 440 else 94
        seg_x = max(130, min(w - refresh_w - seg_w - 22, (w - seg_w) // 2))
        self._tab_labels = tab_labels
        self._tab_track = pygame.Rect(seg_x, 10, seg_w, 30)
        self._tab_rects = [
            pygame.Rect(seg_x + 3, 13, tw0, 24),
            pygame.Rect(seg_x + 3 + tw0, 13, tw1, 24),
        ]

        refresh_lbl = "↻" if w < 440 else "Actualizar"
        f.add(ui.Button((w - refresh_w - 14, 10, refresh_w, 30), refresh_lbl, self.refresh))

        if self.tab == 0:
            if compact:
                self.filter_field = f.add(ui.Field((14, 48, w - 28, 30), self._filter_text,
                                                   lambda _: self._apply_app_filter(),
                                                   placeholder="Filtrar apps..."))
                self.source = f.add(ui.Field((14, 84, w - 122, 30), self._source_text,
                                             self.install_app,
                                             placeholder="URL o ruta .py..."))
                f.add(ui.Button((w - 102, 84, 88, 30), "Instalar",
                                lambda: self.install_app(self.source.text), primary=True))
                pill_y = 122
            else:
                fw = max(150, min(230, (w - 40) // 3))
                self.filter_field = f.add(ui.Field((14, 48, fw, 32), self._filter_text,
                                                   lambda _: self._apply_app_filter(),
                                                   placeholder="Buscar apps..."))
                sx = 14 + fw + 8
                sw = max(120, w - sx - 114)
                self.source = f.add(ui.Field((sx, 48, sw, 32), self._source_text,
                                             self.install_app,
                                             placeholder="URL o ruta de un .py (https://.../juego.py, /usb/app.py)"))
                f.add(ui.Button((w - 106, 48, 92, 32), "Instalar",
                                lambda: self.install_app(self.source.text), primary=True))
                pill_y = 88
            self.query = None
            pills = APP_CATEGORIES
        else:
            self.filter_field = None
            self.source = None
            self.query = f.add(ui.Field((14, 48, max(120, w - 128), 32), self._query_text,
                                        self.search,
                                        placeholder="Buscar en micropython-lib (json, base64, pystone) o github:user/repo"))
            f.add(ui.Button((w - 106, 48, 92, 32), "Buscar",
                            lambda: self.search(self.query.text), primary=True))
            pill_y = 88
            pills = PKG_FILTERS

        self._pill_rects = []
        px = 14
        f_pill = ui.font(12, bold=True)
        for p in pills:
            pw = ui.width(p, f_pill) + 20
            if px + pw <= w - 70:
                self._pill_rects.append((p, pygame.Rect(px, pill_y, pw, 24)))
                px += pw + 6

        cat_y = self._header_h + 6
        cat_h = max(24, h - cat_y - self._footer_h - 6)
        self.catalog.set_rect((10, cat_y, max(100, w - 20), cat_h))
        f.add(self.catalog)

        if self.tab == 0:
            self._apply_app_filter()
        else:
            self._sync_pkg_cards()

    def set_tab(self, i):
        if i == self.tab:
            return
        _sfx("click")
        self.tab = i
        self.msg = ""
        self.status_kind = "idle"
        self.build()
        if self.tab == 0:
            if not self._apps_all:
                self.fill_apps()
        else:
            if self.pkg_subtab == "installed":
                self.show_installed()
        self.redraw()

    def resized(self, w, h):
        self.build()
        self.redraw()

    def refresh(self):
        if self.busy:
            return
        if self.tab == 0:
            self.fill_apps()
            self.msg = "Catálogo actualizado (%d apps)" % len(self._apps_all)
            self.status_kind = "ok"
            _sfx("notify")
            self.redraw()
        elif self.pkg_subtab == "results" and (self.query and self.query.text.strip()):
            self.search(self.query.text)
        else:
            self.show_installed()
            self.msg = "Lista de paquetes actualizada (%d instalados)" % len(self._pkg_installed)
            self.status_kind = "ok"
            _sfx("notify")
            self.redraw()

    # ---- SnakeyOS apps ----
    def fill_apps(self):
        from desktop import apps
        apps.scan()
        items = []
        for name, meta in sorted(apps.app_files().items()):
            user_inst = meta["path"].startswith("/disk/")
            where = "instalada por ti" if user_inst else "del sistema"
            mode_lbl = "Pantalla completa" if meta["mode"] == "fullscreen" else "Ventana"
            items.append({
                "name": name,
                "label": meta["label"],
                "icon": meta.get("icon", name),
                "mode": meta.get("mode", "window"),
                "mode_label": mode_lbl,
                "path": meta["path"],
                "user_installed": user_inst,
                "category": _category_for(name, meta),
                "summary": "%s  •  %s" % (where, mode_lbl.lower()),
                "launchable": True,
            })
        self._apps_all = items
        if self.tab == 0:
            self._apply_app_filter()

    def _apply_app_filter(self):
        q = (self.filter_field.text if self.filter_field else self._filter_text).strip().lower()
        cat = self.app_cat
        filtered = []
        for it in self._apps_all:
            if cat == "Instaladas" and not it["user_installed"]:
                continue
            if cat not in ("Todas", "Instaladas") and it["category"] != cat:
                continue
            if q and q not in it["label"].lower() and q not in it["name"].lower() and q not in it["category"].lower():
                continue
            filtered.append(it)
        self.catalog.set_items(filtered)

    def current(self):
        if 0 <= self.catalog.selected < len(self.catalog.items):
            it = self.catalog.items[self.catalog.selected]
            if it.get("placeholder"):
                return None
            if self.tab == 0:
                return (it["label"], it["name"], it["summary"])
            return (it["name"], it["name"], str(it.get("version", "")))
        return None

    def open_app(self, item=None):
        item = item or self.current()
        if not item:
            return
        name = item["name"] if isinstance(item, dict) else item[1]
        from desktop import wm
        wm.wm.launch(name)

    def _run_bg(self, busy_item, work, on_ok, on_err):
        self.busy = True
        self.busy_item = busy_item
        self.status_kind = "loading"
        self.redraw()

        def runner():
            try:
                res = work()
                def ok_cb():
                    self.busy = False
                    self.busy_item = None
                    on_ok(res)
                    self.redraw()
                _dispatch(ok_cb)
            except Exception as exc:
                def err_cb(e=exc):
                    self.busy = False
                    self.busy_item = None
                    on_err(e)
                    self.redraw()
                _dispatch(err_cb)

        if _thread is not None:
            _thread.start_new_thread(runner, ())
        else:
            runner()

    def install_app(self, source):
        source = (source or "").strip()
        if not source or self.busy:
            return self._install_app(source)          # says what is missing
        name = source.rstrip("/").rsplit("/", 1)[-1]
        where = " de internet" if source.startswith(("http://", "https://")) else ""
        ui.confirm("¿Instalar «%s»%s?" % (name[:28], where), "Podrá leer y cambiar todo. Solo si te fías.",
                   lambda ok: ok and self._install_app(source))

    def _install_app(self, source):
        source = (source or "").strip()
        if not source:
            self.msg = "Escribe una URL (https://...) o ruta de un archivo .py"
            self.status_kind = "error"
            _sfx("error")
            self.redraw()
            return
        if self.busy:
            return
        self.msg = "Instalando %s..." % source.rsplit("/", 1)[-1]

        def work():
            from desktop import apps
            return apps.install(source)

        def ok(name):
            if self.source is not None:
                self.source.set("")
            self._source_text = ""
            self.fill_apps()
            self.msg = "instalada: %s (ya está en el lanzador)" % name
            self.status_kind = "ok"
            _sfx("notify")

        def err(e):
            self.msg = "no se pudo instalar: %s" % e
            self.status_kind = "error"
            _sfx("error")

        self._run_bg(source, work, ok, err)

    def uninstall(self, item=None):
        from desktop import apps
        item = item or self.current()
        if not item:
            return
        name = item["name"] if isinstance(item, dict) else item[1]
        label = item["label"] if isinstance(item, dict) else item[0]
        ui.confirm("¿Desinstalar «%s»?" % label[:28], "Se borrará el programa. Tus documentos se quedan.",
                   lambda ok: ok and self._uninstall(name, label))

    def _uninstall(self, name, label):
        from desktop import apps
        try:
            apps.uninstall(name)
            self.msg = "desinstalada: " + label
            self.status_kind = "ok"
            self.fill_apps()
            _sfx("notify")
        except Exception as e:
            self.msg = str(e)
            self.status_kind = "error"
            _sfx("error")
        self.redraw()

    # ---- Python packages (kernel/pkg.py) ----
    def _load_installed_pkgs(self):
        try:
            from kernel import pkg
            self._pkg_installed = pkg.installed()
        except Exception:
            self._pkg_installed = {}

    def _sync_pkg_cards(self):
        if self.tab != 1:
            return
        q = (self.query.text if self.query else self._query_text).strip().lower()
        cards = []
        if self.pkg_subtab == "installed":
            for n, entry in sorted(self._pkg_installed.items()):
                if q and q not in n.lower():
                    continue
                cards.append({
                    "name": n,
                    "version": entry.get("version", ""),
                    "desc": entry.get("source", "micropython-lib"),
                    "installed": True,
                })
        else:
            for row in self._pkg_results:
                n, _, ver, desc = row
                cards.append({
                    "name": n,
                    "version": ver,
                    "desc": desc,
                    "installed": n in self._pkg_installed,
                })
        self.catalog.set_items(cards)

    def search(self, text):
        if self.busy:
            return
        q = (text or "").strip()
        self.pkg_subtab = "results"
        if q.startswith(("github:", "http://", "https://")):
            self._load_installed_pkgs()
            self._pkg_results = [(q, q, "directo", "Instalar desde origen externo")]
            self._sync_pkg_cards()
            self.msg = "Origen directo listo para instalar"
            self.status_kind = "ok"
            _sfx("notify")
            self.redraw()
            return

        self.msg = "Buscando en micropython-lib..."
        self._pkg_results = []
        self._sync_pkg_cards()

        def work():
            from kernel import pkg
            found = pkg.search(q)
            inst = pkg.installed()
            return found, inst

        def ok(res):
            found, inst = res
            self._pkg_installed = inst
            self._pkg_results = [(n, n, v, d) for n, v, d in found[:300]]
            self._sync_pkg_cards()
            self.msg = "%d paquetes" % len(found)
            self.status_kind = "ok" if found else "idle"
            _sfx("notify")

        def err(e):
            self.msg = "sin acceso al índice: %s" % e
            self.status_kind = "error"
            self._sync_pkg_cards()
            _sfx("error")

        self._run_bg("__search__", work, ok, err)

    def show_installed(self):
        self.pkg_subtab = "installed"
        self._load_installed_pkgs()
        self._sync_pkg_cards()
        self.redraw()

    def install_pkg(self, name=None):
        if self.busy:
            return
        if name is None:
            item = self.current()
            name = item[1] if item else (self.query.text.strip() if self.query else "")
        if not name:
            self.msg = "Escribe o selecciona un paquete para instalar"
            self.status_kind = "error"
            _sfx("error")
            self.redraw()
            return
        outside = name.startswith(("github:", "http://", "https://"))
        ui.confirm("¿Instalar el paquete?", "Origen externo: tendrá acceso total. Solo si te fías." if outside
                   else "De micropython-lib. Tendrá acceso total al sistema.",
                   lambda ok: ok and not self.busy and self._install_pkg(name))

    def _install_pkg(self, name):
        self.msg = "Instalando %s..." % name

        def work():
            from kernel import pkg
            written = pkg.install(name)
            inst = pkg.installed()
            return written, inst

        def ok(res):
            written, inst = res
            self._pkg_installed = inst
            self._sync_pkg_cards()
            self.msg = "instalado %s: %d archivos en /disk/lib" % (name, len(written))
            self.status_kind = "ok"
            _sfx("notify")

        def err(e):
            self.msg = "no se pudo instalar %s: %s" % (name, e)
            self.status_kind = "error"
            _sfx("error")

        self._run_bg(name, work, ok, err)

    def remove_pkg(self, name=None):
        if self.busy:
            return
        if name is None:
            item = self.current()
            name = item[1] if item else ""
        if not name:
            return
        try:
            from kernel import pkg
            pkg.remove(name)
            self._pkg_installed = pkg.installed()
            self._sync_pkg_cards()
            self.msg = "paquete eliminado: %s" % name
            self.status_kind = "ok"
            _sfx("notify")
        except Exception as e:
            self.msg = "no se pudo eliminar %s: %s" % (name, e)
            self.status_kind = "error"
            _sfx("error")
        self.redraw()

    def tick(self, now_ms):
        if not self.busy:
            return False
        q = now_ms // 110
        if q != self._spin_q:
            self._spin_q = q
            self.spin_step += 1
            return True
        return False

    def draw(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)
        tok = _theme_tokens()

        # Liquid Glass header backdrop (cached Surface, zero allocation)
        hdr = glass.panel(w, self._header_h, radius=0, alpha=215, border=False)
        surf.blit(hdr, (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, self._header_h - 1), (w, self._header_h - 1))

        # Store icon + title
        store_ico = self._app_icons.get(("store", "Tienda"))
        if store_ico is None:
            store_ico = icons.icon("store", 28, label="Tienda")
            self._app_icons[("store", "Tienda")] = store_ico
        surf.blit(store_ico, (14, 11))
        ui.text(surf, "Tienda", 48, 14, T.TEXT, ui.font(16, bold=True))

        # Segmented tab control
        ui.box(surf, self._tab_track, tok["track"], T.FIELD_BORDER, 9)
        f_tab = ui.font(12, bold=True)
        contrast = getattr(T, "mode", "claro") == "contraste"
        for i, r in enumerate(self._tab_rects):
            on = i == self.tab
            if on:
                ui.box(surf, r, tok["seg_on"], T.FIELD_BORDER if contrast else None, 7)
                if not contrast and r.w > 10:
                    hi = tuple(min(255, c + 34) for c in T.ACCENT[:3])
                    pygame.draw.line(surf, hi, (r.x + 5, r.y + 1), (r.right - 6, r.y + 1))
                fg = tok["seg_fg"]
            elif i == self._hover_tab:
                ui.box(surf, r, T.BUTTON_HI, None, 7)
                fg = T.TEXT
            else:
                fg = T.MUTED
            ui.text(surf, self._tab_labels[i], r.centerx, r.y + (r.h - f_tab.get_height()) // 2,
                    fg, f_tab, r.w - 8, center=True)

        # Category / sub-view filter pills
        f_pill = ui.font(12, bold=True)
        active_pill = self.app_cat if self.tab == 0 else ("Instalados" if self.pkg_subtab == "installed" else "Catálogo")
        for i, (pname, pr) in enumerate(self._pill_rects):
            on = pname == active_pill
            if on:
                ui.box(surf, pr, T.ACCENT, T.FIELD_BORDER if contrast else None, 12)
                fg = T.ACCENT_TEXT
            elif i == self._hover_pill:
                ui.box(surf, pr, T.BUTTON_HI, tok["pill_border"], 12)
                fg = T.TEXT
            else:
                ui.box(surf, pr, tok["pill_bg"], tok["pill_border"], 12)
                fg = tok["pill_fg"]
            ui.text(surf, pname, pr.centerx, pr.y + (pr.h - f_pill.get_height()) // 2,
                    fg, f_pill, pr.w - 10, center=True)

        # Right-aligned count pill
        if self._pill_rects:
            cnt = len(self.catalog.items)
            cnt_txt = ("%d apps" % cnt) if self.tab == 0 else ("%d pkg" % cnt)
            py = self._pill_rects[0][1].y + 4
            ui.text(surf, cnt_txt, w - 16 - ui.width(cnt_txt, ui.font(11)), py, T.MUTED, ui.font(11))

        self.form.draw(surf)

        # Liquid Glass footer status bar
        fy = h - self._footer_h
        pygame.draw.line(surf, T.DIVIDER, (0, fy), (w, fy))
        if self.busy:
            bar_w = max(48, w // 4)
            pos_x = ((self.spin_step * 28) % (w + bar_w)) - bar_w
            x0 = max(0, pos_x)
            x1 = min(w, pos_x + bar_w)
            if x1 > x0:
                pygame.draw.rect(surf, T.ACCENT, (x0, fy, x1 - x0, 2))

        dot_col = T.MUTED
        msg_col = T.MUTED
        if self.status_kind == "loading":
            dot_col = T.ACCENT
            msg_col = T.TEXT
        elif self.status_kind == "ok":
            dot_col = T.GREEN
            msg_col = tok["ok_fg"]
        elif self.status_kind == "error":
            dot_col = T.RED
            msg_col = tok["err_fg"]
        pygame.draw.circle(surf, dot_col, (18, fy + self._footer_h // 2), 4)

        default_msg = ("Las apps de SnakeyOS son archivos .py con pygame"
                       if self.tab == 0 else "Los paquetes se instalan en /disk/lib")
        status_msg = self.msg or default_msg
        hint_w = 0
        if w >= 600:
            hint = "Ctrl+F buscar  •  F5 actualizar"
            f_hint = ui.font(11)
            hint_w = ui.width(hint, f_hint) + 20
            ui.text(surf, hint, w - hint_w + 6, fy + (self._footer_h - f_hint.get_height()) // 2,
                    T.MUTED, f_hint)
        f_msg = ui.font(12)
        ui.text(surf, status_msg, 30, fy + (self._footer_h - f_msg.get_height()) // 2,
                msg_col, f_msg, max(60, w - 42 - hint_w))

    def _focus_search(self):
        target = self.filter_field if self.tab == 0 else self.query
        if target is None:
            return
        for w in self.form.widgets:
            w.focus = False
        target.focus = True
        self.redraw()

    def event(self, ev, pos):
        hover_changed = False
        if ev.type == pygame.MOUSEMOTION:
            nt = -1
            np = -1
            if pos is not None:
                for i, r in enumerate(self._tab_rects):
                    if r.collidepoint(pos):
                        nt = i
                        break
                for i, (_, pr) in enumerate(self._pill_rects):
                    if pr.collidepoint(pos):
                        np = i
                        break
            if nt != self._hover_tab or np != self._hover_pill:
                self._hover_tab = nt
                self._hover_pill = np
                hover_changed = True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            for i, r in enumerate(self._tab_rects):
                if r.collidepoint(pos):
                    self.set_tab(i)
                    return True
            for _, (pname, pr) in enumerate(self._pill_rects):
                if pr.collidepoint(pos):
                    _sfx("click")
                    if self.tab == 0:
                        self.app_cat = pname
                        self._apply_app_filter()
                    elif pname == "Instalados":
                        self.show_installed()
                    else:
                        self.pkg_subtab = "results"
                        if self._pkg_results:
                            self._sync_pkg_cards()
                        else:
                            self.search(self.query.text if self.query else "")
                    self.redraw()
                    return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            ctrl_on = ui.ctrl(ev)
            if k == pygame.K_F5 or (ctrl_on and k == pygame.K_r):
                _sfx("click")
                self.refresh()
                return True
            if ctrl_on and k == pygame.K_f:
                self._focus_search()
                return True
            if ctrl_on and k == pygame.K_1:
                self.set_tab(0)
                return True
            if ctrl_on and k == pygame.K_2:
                self.set_tab(1)
                return True
            if k == pygame.K_ESCAPE:
                target = self.filter_field if self.tab == 0 else self.query
                if target and target.focus:
                    if target.text:
                        target.set("")
                        if self.tab == 0:
                            self._apply_app_filter()
                        elif self.pkg_subtab == "installed":
                            self._sync_pkg_cards()
                    else:
                        target.focus = False
                    self.redraw()
                    return True

        used = self.form.event(ev, pos)

        # Live filter as user types in filter_field (Tab 0) or query when viewing Installed (Tab 1)
        if self.tab == 0 and self.filter_field is not None:
            if self.filter_field.text != self._filter_text:
                self._filter_text = self.filter_field.text
                self._apply_app_filter()
                used = True
        elif self.tab == 1 and self.query is not None and self.pkg_subtab == "installed":
            if self.query.text != self._query_text:
                self._query_text = self.query.text
                self._sync_pkg_cards()
                used = True

        return used or hover_changed
