# The web browser window: Safari-style Liquid Glass tabs, unified pill address bar,
# back/forward/reload/home, bookmarks, find in page, view source, forms, scrolling.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App
from browser import page as P, store

TOOL_H = 44
TAB_H = 34
STATUS_H = 0
SCROLLBAR = 12

VIDEO_KINDS = (".mp4", ".m4v", ".mov", ".m4a", ".mp3")


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


class _NavButton(ui.Button):
    """Borderless Liquid Glass toolbar button with hover pill and disabled/active states."""

    def __init__(self, rect, label, on_click=None, enabled_fn=None, active_fn=None):
        ui.Button.__init__(self, rect, label, on_click)
        self.enabled_fn = enabled_fn
        self.active_fn = active_fn

    def draw(self, surf):
        r = self.rect
        enabled = self.enabled_fn() if self.enabled_fn else True
        active = self.active_fn() if self.active_fn else False
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"

        if contrast:
            fill = (60, 60, 60) if (self.down or self.hover) and enabled else None
            border = (255, 255, 255) if (self.hover or active) else None
            if fill is not None or border is not None:
                ui.box(surf, r, fill, border, 9)
            fg = (255, 255, 0) if active else ((255, 255, 255) if enabled else (120, 120, 120))
        else:
            fill = None
            border = None
            if enabled and self.down:
                fill = T.SELECT
                border = T.ACCENT if active else T.FIELD_BORDER
            elif enabled and self.hover:
                fill = (56, 62, 78) if dark else (228, 234, 244)
                border = (82, 90, 110) if dark else (202, 210, 224)
            elif active:
                fill = (46, 52, 68) if dark else (234, 240, 250)
            if fill is not None:
                ui.box(surf, r, fill, border, 9)
            if not enabled:
                fg = (88, 94, 110) if dark else (178, 184, 196)
            elif active:
                fg = (250, 200, 72) if dark else T.ACCENT
            else:
                fg = T.TEXT
        f = ui.FONT()
        ui.text(surf, self.label, r.centerx, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - 4, center=True)

    def event(self, ev, pos):
        if self.enabled_fn and not self.enabled_fn():
            if self.hover or self.down:
                self.hover = False
                self.down = False
                return True
            return False
        return ui.Button.event(self, ev, pos)


class _PillBar(ui.Field):
    """Unified Liquid Glass pill address bar with scheme icon and loading progress bar."""

    def __init__(self, rect, text="", on_enter=None, placeholder=""):
        ui.Field.__init__(self, rect, text, on_enter, False, placeholder)
        self.loading = False
        self.load_phase = 0
        self.scheme = "about"

    def draw(self, surf):
        r = self.rect
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"
        rad = max(8, r.h // 2)

        if contrast:
            fill = (0, 0, 0)
            border = (255, 255, 0) if self.focus else (255, 255, 255)
        elif dark:
            fill = (42, 46, 58) if self.focus else (36, 40, 50)
            border = T.ACCENT if self.focus else (72, 78, 96)
        else:
            fill = (255, 255, 255) if self.focus else (243, 246, 252)
            border = T.ACCENT if self.focus else (206, 214, 228)

        ui.box(surf, r, fill, border, rad)

        if not contrast and r.w > rad * 2 + 4:
            rim = (70, 76, 94) if dark else (255, 255, 255)
            pygame.draw.line(surf, rim, (r.x + rad, r.y + 1), (r.right - rad, r.y + 1))

        # Subtle vector scheme/lock icon on left
        gx, gy = r.x + 15, r.centery
        if self.scheme == "https":
            col = (80, 210, 120) if (dark or contrast) else (36, 152, 82)
            pygame.draw.rect(surf, col, (gx - 4, gy - 1, 8, 6), 0, 1)
            pygame.draw.circle(surf, col, (gx, gy - 2), 3, 1)
        elif self.scheme in ("about", "file"):
            col = (255, 255, 0) if contrast else T.ACCENT
            pygame.draw.circle(surf, col, (gx, gy), 5, 1)
            pygame.draw.circle(surf, col, (gx, gy), 2)
        else:
            col = T.MUTED
            pygame.draw.circle(surf, col, (gx, gy), 5, 1)
            pygame.draw.line(surf, col, (gx - 4, gy), (gx + 4, gy))

        f = ui.FONT()
        left_pad = 28
        right_pad = 14
        inner = max(8, r.w - left_pad - right_pad)
        y = r.y + (r.h - f.get_height()) // 2

        if not self.text and self.placeholder and not self.focus:
            ui.text(surf, self.placeholder, r.x + left_pad, y, T.MUTED, f, inner)
        elif self.focus:
            before = self.text[:self.cursor]
            shift_x = max(0, ui.width(before, f) - inner)
            img = ui.render(self.text, T.TEXT, f) if self.text else None
            if img:
                surf.blit(img, (r.x + left_pad, y), (shift_x, 0, inner, img.get_height()))
            cx = r.x + left_pad + ui.width(before, f) - shift_x
            pygame.draw.line(surf, T.ACCENT, (cx, y + 1), (cx, y + f.get_height() - 2), 2)
        else:
            ui.text(surf, self.text, r.x + left_pad, y, T.TEXT, f, inner)

        # Subtle integrated loading progress indicator along bottom edge of pill
        if self.loading and r.w > rad * 2 + 12:
            tx = r.x + rad
            tw = r.w - rad * 2
            ty = r.bottom - 3
            track_col = (54, 60, 76) if dark else ((60, 60, 60) if contrast else (216, 224, 238))
            pygame.draw.rect(surf, track_col, (tx, ty, tw, 2))
            seg_w = max(24, tw // 3)
            travel = tw + seg_w
            pos_x = (self.load_phase * travel) // 24 - seg_w
            sx = max(tx, tx + pos_x)
            ex = min(tx + tw, tx + pos_x + seg_w)
            if ex > sx:
                bar_col = (255, 255, 0) if contrast else T.ACCENT
                pygame.draw.rect(surf, bar_col, (sx, ty, ex - sx, 2))

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.focus = ui.inside(self.rect, pos)
            if self.focus:
                f, x, i = ui.FONT(), max(0, pos[0] - self.rect.x - 28), 0
                while i < len(self.text) and ui.width(self.text[:i + 1], f) < x:
                    i += 1
                self.cursor = i
            return self.focus
        return ui.Field.event(self, ev, pos)


class Tab:
    def __init__(self, browser):
        self.browser = browser
        self.history, self.pos = [], -1
        self.page = None
        self.scroll = 0
        self.focus = None              # form control with the keyboard
        self.find = ""

    def go(self, url, data=None, method="GET", record=True):
        url = url.strip()
        if not url:
            return
        if "://" not in url and not url.startswith(("about:", "data:", "file:")):
            if url == "localhost" or url.startswith(("localhost:", "localhost/")):
                url = "http://" + url
            elif " " in url or "." not in url:
                from urllib.parse import quote_plus
                url = "https://www.google.com/search?q=" + quote_plus(url)      # words: a Google search
            elif url.startswith("/"):
                url = "file://" + url
            else:
                url = "http://" + url if url.split("/")[0].split(":")[0].replace(".", "").isdigit() else "https://" + url
        if record:
            self.history = self.history[:self.pos + 1] + [url]
            self.pos = len(self.history) - 1
        frag = url.split("#", 1)[1] if "#" in url else None
        if self.page is not None:
            self.page.close()                      # its scripts stop
        self.page = P.Page(url.split("#")[0] if not url.startswith("about:") else url, self.browser.page_changed)
        self.page.fragment = frag
        self.scroll = 0
        self.focus = None
        self.page.load(self.browser.page_width(), data, method)
        self.browser.sync_bar(self)

    def back(self):
        if self.pos > 0:
            self.pos -= 1
            self.go(self.history[self.pos], record=False)

    def forward(self):
        if self.pos + 1 < len(self.history):
            self.pos += 1
            self.go(self.history[self.pos], record=False)

    def reload(self):
        if self.page:
            self.go(self.page.url, record=False)


class Browser(App):
    title = "Navegador"
    size = (940, 620)

    def __init__(self, win, url=P.HOME):
        App.__init__(self, win)
        self.form = ui.Form()
        self.tabs = []
        self.tab = None
        self.dirty_page = True
        self.hover = ""
        self.source_mode = False
        self.finding = False
        self.find_field = None
        self._is_bookmarked = False
        self._js_at = time.ticks_ms()
        self._anim_at = self._js_at
        self._load_phase = 0
        self._hover_tab = -1
        self._hover_close = -1
        self._hover_plus = False
        self._hover_scroll = False
        self._dragging_scroll = False
        self._tab_layout_key = None
        self._tab_layout_val = ([], pygame.Rect(0, 0, 26, 24))
        self._source_cache = None      # (page_obj, source_len, lines)
        self._find_close_rect = pygame.Rect(0, 0, 0, 0)
        self._find_pill_rect = pygame.Rect(0, 0, 0, 0)

        by_btn = TAB_H + (TOOL_H - 28) // 2
        by_bar = TAB_H + (TOOL_H - 30) // 2
        self.btn_back = self.form.add(_NavButton(
            (8, by_btn, 28, 28), "\u2190", lambda: self.tab.back(),
            enabled_fn=lambda: bool(self.tab and self.tab.pos > 0),
        ))
        self.btn_fwd = self.form.add(_NavButton(
            (38, by_btn, 28, 28), "\u2192", lambda: self.tab.forward(),
            enabled_fn=lambda: bool(self.tab and self.tab.pos + 1 < len(self.tab.history)),
        ))
        self.btn_reload = self.form.add(_NavButton(
            (68, by_btn, 28, 28), "\u21bb", lambda: self.tab.reload(),
        ))
        self.btn_home = self.form.add(_NavButton(
            (98, by_btn, 28, 28), "\u2302", lambda: self.tab.go(P.HOME),
        ))
        self.bar = self.form.add(_PillBar(
            (134, by_bar, 728, 30), url, self.navigate, placeholder="Buscar o escribir una direccion",
        ))
        self.btn_star = self.form.add(_NavButton(
            (870, by_btn, 28, 28), "\u2606", self.bookmark,
            active_fn=lambda: self._is_bookmarked,
        ))
        self.btn_marks = self.form.add(_NavButton(
            (902, by_btn, 30, 28), "\u2630", lambda: self.tab.go("about:bookmarks"),
        ))
        self.layout_bar()
        self.new_tab(url, quiet=True)

    # ---- tabs ----
    def new_tab(self, url=P.HOME, quiet=False):
        t = Tab(self)
        self.tabs.append(t)
        self.tab = t
        self._tab_layout_key = None
        if not quiet:
            _sfx("click")
        t.go(url)

    def close_tab(self, t=None):
        t = t or self.tab
        _sfx("click")
        if len(self.tabs) == 1:
            t.go(P.HOME)
            return
        i = self.tabs.index(t)
        if t.page is not None:
            t.page.close()
        self.tabs.remove(t)
        self.tab = self.tabs[min(i, len(self.tabs) - 1)]
        self._tab_layout_key = None
        self._hover_tab = -1
        self._hover_close = -1
        self.sync_bar(self.tab)

    def tab_rects(self):
        key = (self.win.w, len(self.tabs))
        if key != self._tab_layout_key:
            n = max(1, len(self.tabs))
            avail = max(80, self.win.w - 46)
            w = min(210, max(72, (avail - 4 * (n - 1)) // n))
            y = 5
            h = TAB_H - 9
            rects = [pygame.Rect(8 + i * (w + 4), y, w, h) for i in range(len(self.tabs))]
            plus_x = 8 + len(self.tabs) * (w + 4) + 2
            plus = pygame.Rect(min(self.win.w - 34, plus_x), y, 26, h)
            self._tab_layout_key = key
            self._tab_layout_val = (rects, plus)
        return self._tab_layout_val

    # ---- geometry ----
    def layout_bar(self):
        w = self.win.w
        self.btn_marks.rect.x = max(210, w - 38)
        self.btn_star.rect.x = self.btn_marks.rect.x - 32
        self.bar.rect.x = 134
        self.bar.rect.w = max(72, self.btn_star.rect.x - 8 - self.bar.rect.x)
        self._tab_layout_key = None

    def page_area(self):
        top = TAB_H + TOOL_H
        return (0, top, max(40, self.win.w - SCROLLBAR), max(40, self.win.h - top - STATUS_H))

    def page_width(self):
        return self.page_area()[2]

    def resized(self, w, h):
        self.layout_bar()
        pw = self.page_width()
        for t in self.tabs:
            if t.page and t.page.doc is not None:
                t.page.relayout(pw)
        self.dirty_page = True

    def close(self):
        for t in self.tabs:
            if t.page is not None:
                t.page.close()
        return True

    # ---- callbacks ----
    def page_changed(self, page):
        self.dirty_page = True
        for t in self.tabs:
            if t.page is page:
                if page.status == "listo" and getattr(page, "fragment", None) and page.layout:
                    y = page.layout.anchors.get(page.fragment)
                    if y is not None:
                        t.scroll = max(0, y - 4)
                    page.fragment = None
                if page.status == "listo" and not page.loading and not getattr(page, "visited", False):
                    page.visited = True
                    store.visit(page.title, page.url)
                if t is self.tab:
                    self.sync_bar(t)

    def sync_bar(self, t):
        if t is self.tab:
            u = t.page.url if t.page else ""
            if t.page and not self.bar.focus:
                self.bar.set(u)
            if u.startswith("https://"):
                self.bar.scheme = "https"
            elif u.startswith(("about:", "file:")):
                self.bar.scheme = "about"
            else:
                self.bar.scheme = "http"
            self._is_bookmarked = bool(u and any(bu == u for _, bu in store.bookmarks()))
            self.btn_star.label = "\u2605" if self._is_bookmarked else "\u2606"
            title = (t.page.title if t.page else "") or "Navegador"
            self.win.set_title(title[:60] + " - Navegador")
        self.dirty_page = True

    def navigate(self, url):
        self.bar.focus = False
        _sfx("click")
        self.tab.go(url)

    def bookmark(self):
        p = self.tab.page
        if p:
            store.add_bookmark(p.title, p.url)
            self._is_bookmarked = True
            self.btn_star.label = "\u2605"
            self.dirty_page = True
            from desktop import wm
            wm.wm.toast("marcador guardado: " + p.title[:40])

    def tick(self, now):
        p = self.tab.page
        if p is not None and p.js is not None and not p.loading and time.ticks_diff(now, self._js_at) >= 100:
            self._js_at = now                        # the page's timers and promises, ten times a second
            if p.js.tick():
                self.tab.focus = None
                self.sync_bar(self.tab)              # the title may have changed
                self.dirty_page = True
        if p is not None:
            self._script_requests(p)
        loading_any = any(t.page is not None and t.page.loading for t in self.tabs)
        if loading_any and time.ticks_diff(now, self._anim_at) >= 65:
            self._anim_at = now
            self._load_phase = (self._load_phase + 1) % 24
            self.dirty_page = True
        if self.dirty_page:
            self.dirty_page = False
            return True
        return False

    def _script_requests(self, p):
        """What the page's scripts asked the browser to do."""
        if p.navigate_to:
            url, p.navigate_to = p.navigate_to, None
            self.tab.go(url)
        elif p.pending_submit is not None:
            node, p.pending_submit = p.pending_submit, None
            target = p.submit(node)
            if target:
                self.tab.go(*target)
        if p.alert:
            text, p.alert = p.alert, None
            from desktop import wm
            wm.wm.toast(text[:120])
        if p.scroll_request is not None:
            self.tab.scroll, p.scroll_request = max(0, p.scroll_request - 8), None
            self.dirty_page = True

    def js_event(self, node, kind, extra=None):
        """Tell the page's scripts; False when they cancelled what would happen next."""
        p = self.tab.page
        if p is None or p.js is None or node is None:
            return True
        ok = p.js.event(node, kind, extra)
        self.sync_bar(self.tab)
        self.dirty_page = True
        return ok

    # ---- drawing ----
    def draw(self, surf):
        w = self.win.w
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"

        # Liquid Glass tab strip
        strip_bg = (0, 0, 0) if contrast else ((22, 25, 34) if dark else (228, 233, 242))
        surf.fill(strip_bg, (0, 0, w, TAB_H))
        if not contrast:
            strip_tint = (26, 30, 42, 175) if dark else (244, 248, 255, 165)
            surf.blit(glass.panel(w, TAB_H, 0, 165, tint=strip_tint, border=False), (0, 0))

        rects, plus = self.tab_rects()
        f = ui.FONT()
        fh = f.get_height()
        sep_col = (255, 255, 255) if contrast else ((52, 58, 72) if dark else (198, 206, 220))
        hover_pill = (54, 54, 54) if contrast else ((40, 45, 58) if dark else (214, 221, 234))

        for i, (t, r) in enumerate(zip(self.tabs, rects)):
            active = t is self.tab
            hovered = i == self._hover_tab
            if active:
                if contrast:
                    ui.box(surf, r, (0, 0, 0), (255, 255, 0), 9)
                else:
                    tab_tint = (52, 58, 74, 235) if dark else (255, 255, 255, 240)
                    surf.blit(glass.panel(r.w, r.h, 9, 235, tint=tab_tint, border=True), r.topleft)
            elif hovered:
                ui.box(surf, r, hover_pill, None, 9)
            elif i + 1 < len(self.tabs) and self.tabs[i + 1] is not self.tab and (i + 1) != self._hover_tab:
                pygame.draw.line(surf, sep_col, (r.right + 2, r.y + 5), (r.right + 2, r.bottom - 5))

            loading = bool(t.page and t.page.loading)
            tx = r.x + 10
            if loading:
                dot_col = (255, 255, 0) if contrast else T.ACCENT
                pygame.draw.circle(surf, dot_col, (r.x + 13, r.centery), 3)
                tx += 11

            show_close = active or hovered or r.w >= 96
            right_reserve = 26 if show_close else 10
            label = (t.page.title if t.page else "") or "Nueva pestana"
            fg = T.TEXT if active else (T.TEXT if hovered else T.MUTED)
            ui.text(surf, label, tx, r.y + (r.h - fh) // 2, fg, f, max(12, r.right - tx - right_reserve))

            if show_close:
                cx = r.right - 13
                cy = r.centery
                if self._hover_close == i:
                    cbg = (210, 60, 60) if not contrast else (255, 255, 255)
                    pygame.draw.circle(surf, cbg, (cx, cy), 8)
                    cfg = (255, 255, 255) if not contrast else (0, 0, 0)
                else:
                    cfg = T.TEXT if active else T.MUTED
                ui.text(surf, "\u2715", cx, r.y + (r.h - fh) // 2, cfg, f, center=True)

        if self._hover_plus:
            ui.box(surf, plus, hover_pill, (255, 255, 255) if contrast else None, 8)
        ui.text(surf, "+", plus.centerx, plus.y + (plus.h - fh) // 2 - 1,
                T.TEXT if self._hover_plus else T.MUTED, ui.font(16, bold=True), center=True)

        # Unified toolbar chrome
        surf.fill(T.WIN_BG, (0, TAB_H, w, TOOL_H))
        pygame.draw.line(surf, T.DIVIDER, (0, TAB_H + TOOL_H - 1), (w, TAB_H + TOOL_H - 1))

        p = self.tab.page
        self.bar.loading = bool(p and p.loading)
        self.bar.load_phase = self._load_phase
        self.form.draw(surf)

        # Page content
        area = self.page_area()
        if self.source_mode and p is not None:
            maxs = self.max_scroll()
            self.tab.scroll = max(0, min(self.tab.scroll, maxs))
            self._draw_source(surf, area, p)
            self._draw_scrollbar(surf, area, maxs)
        elif p is not None:
            maxs = self.max_scroll()
            self.tab.scroll = max(0, min(self.tab.scroll, maxs))
            p.paint(surf, self.tab.scroll, area, self.tab.focus, self.tab.find or None)
            self._draw_scrollbar(surf, area, maxs)
        else:
            surf.fill(T.WIN_BG, area)

        if self.finding:
            self._draw_find_pill(surf, area)

        self._draw_hover_preview(surf, p)

    def _draw_find_pill(self, surf, area):
        ax, ay, aw, _ = area
        fw = min(300, max(160, aw - 24))
        fh = 32
        fx = ax + aw - fw - 10
        fy = ay + 10
        self._find_pill_rect = pygame.Rect(fx, fy, fw, fh)
        self._find_close_rect = pygame.Rect(fx + fw - 26, fy + 4, 22, 24)
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"
        if contrast:
            ui.box(surf, self._find_pill_rect, (0, 0, 0), (255, 255, 0), 12)
        else:
            surf.blit(glass.panel(fw, fh, 12, 230 if dark else 235, border=True), (fx, fy))
        f = ui.FONT()
        ty = fy + (fh - f.get_height()) // 2
        ui.text(surf, "Buscar:", fx + 12, ty, T.MUTED, f)
        qx = fx + 62
        qw = max(30, fw - 96)
        q = self.tab.find
        if q:
            ui.text(surf, q, qx, ty, T.TEXT, f, qw)
            cx = min(qx + qw, qx + ui.width(q, f) + 1)
        else:
            ui.text(surf, "texto...", qx, ty, T.MUTED, f, qw)
            cx = qx
        pygame.draw.line(surf, T.ACCENT, (cx, ty + 1), (cx, ty + f.get_height() - 2), 2)
        ui.text(surf, "\u2715", self._find_close_rect.centerx, ty, T.MUTED, f, center=True)

    def _draw_hover_preview(self, surf, p):
        msg = self.hover
        if not msg and p is not None and (p.loading or (p.status and p.status not in ("listo", "imagen"))):
            msg = p.status
        if not msg:
            return
        f = ui.font(12)
        max_pw = max(120, self.win.w - SCROLLBAR - 24)
        tw = ui.width(msg, f)
        # Bucket width to 32px steps so glass.panel cache never churns on URL changes
        pw = min(max_pw, max(128, ((tw + 24 + 31) // 32) * 32))
        ph = 24
        px = 10
        py = self.win.h - ph - 8
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"
        if contrast:
            ui.box(surf, (px, py, pw, ph), (0, 0, 0), (255, 255, 255), 11)
        else:
            tint = (26, 30, 42, 220) if dark else (248, 250, 255, 225)
            surf.blit(glass.panel(pw, ph, 11, 220, tint=tint, border=True), (px, py))
        fg = (255, 255, 255) if contrast else ((226, 232, 244) if dark else (32, 40, 56))
        ui.text(surf, msg, px + 11, py + (ph - f.get_height()) // 2, fg, f, pw - 22)

    def _source_lines(self, p):
        src = p.source or ""
        if self._source_cache is None or self._source_cache[0] is not p or self._source_cache[1] != len(src):
            self._source_cache = (p, len(src), src.split("\n"))
        return self._source_cache[2]

    def _draw_source(self, surf, area, p):
        ax, ay, aw, ah = area
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"
        bg = (0, 0, 0) if contrast else ((24, 26, 34) if dark else (249, 250, 248))
        gutter_bg = (0, 0, 0) if contrast else ((30, 33, 44) if dark else (238, 241, 247))
        num_col = (230, 230, 120) if contrast else ((112, 120, 138) if dark else (130, 138, 154))
        txt_col = (255, 255, 255) if contrast else ((220, 226, 238) if dark else (36, 40, 56))

        surf.fill(bg, area)
        gutter_w = 46
        surf.fill(gutter_bg, (ax, ay, gutter_w, ah))
        pygame.draw.line(surf, T.DIVIDER, (ax + gutter_w, ay), (ax + gutter_w, ay + ah))

        lines = self._source_lines(p)
        f = ui.MONO()
        rows = ah // 16 + 1
        start = self.tab.scroll // 16
        text_w = max(40, aw - gutter_w - 12)
        for i, line in enumerate(lines[start:start + rows]):
            y = ay + i * 16
            if y + 14 > ay + ah:
                break
            ui.text(surf, "%4d" % (start + i + 1), ax + 6, y, num_col, f)
            ui.text(surf, line.replace("\t", "    "), ax + gutter_w + 8, y, txt_col, f, text_w)

    def _draw_scrollbar(self, surf, area, maxs):
        ax, ay, aw, ah = area
        x = ax + aw
        mode = getattr(T, "mode", "claro")
        dark = mode == "oscuro"
        contrast = mode == "contraste"
        track = (0, 0, 0) if contrast else ((28, 31, 40) if dark else (238, 241, 247))
        surf.fill(track, (x, ay, SCROLLBAR, ah))
        if contrast:
            pygame.draw.line(surf, (255, 255, 255), (x, ay), (x, ay + ah))
        total = maxs + ah
        if maxs > 0:
            h = max(22, ah * ah // total)
            y = ay + (ah - h) * self.tab.scroll // maxs
            if contrast:
                thumb = (255, 255, 0) if (self._hover_scroll or self._dragging_scroll) else (255, 255, 255)
            elif dark:
                thumb = (128, 136, 156) if (self._hover_scroll or self._dragging_scroll) else (88, 95, 114)
            else:
                thumb = (132, 140, 158) if (self._hover_scroll or self._dragging_scroll) else (172, 180, 196)
            pygame.draw.rect(surf, thumb, (x + 3, y + 2, SCROLLBAR - 6, max(12, h - 4)), 0, 3)

    def max_scroll(self):
        p = self.tab.page
        ah = self.page_area()[3]
        if self.source_mode and p:
            return max(0, len(self._source_lines(p)) * 16 - ah)
        if p is None or p.layout is None:
            return 0
        return max(0, p.layout.height - ah + 16)

    # ---- input ----
    def scroll_by(self, dy):
        self.tab.scroll = max(0, min(self.max_scroll(), self.tab.scroll + dy))
        self.dirty_page = True

    def _scroll_to_y(self, py, area):
        frac = (py - area[1]) / max(1, area[3])
        frac = max(0.0, min(1.0, frac))
        self.tab.scroll = int(self.max_scroll() * frac)
        self.dirty_page = True

    def event(self, ev, pos):
        t = self.tab
        if ev.type == pygame.MOUSEBUTTONDOWN:
            if pos[1] < TAB_H:
                rects, plus = self.tab_rects()
                if plus.collidepoint(pos):
                    self.new_tab()
                    return True
                for i, (tab, r) in enumerate(zip(self.tabs, rects)):
                    if r.collidepoint(pos):
                        if ev.button == 2:
                            self.close_tab(tab)
                            return True
                        show_close = (tab is self.tab) or (i == self._hover_tab) or (r.w >= 96)
                        if show_close and pos[0] > r.right - 22:
                            self.close_tab(tab)
                        else:
                            if self.tab is not tab:
                                _sfx("click")
                            self.tab = tab
                            self.sync_bar(tab)
                        return True
                return False
            if pos[1] < TAB_H + TOOL_H:
                self.tab.focus = None
                return self.form.event(ev, pos)
            self.bar.focus = False
            if self.finding and ev.button == 1 and self._find_pill_rect.collidepoint(pos):
                if self._find_close_rect.collidepoint(pos):
                    self.finding = False
                    t.find = ""
                    self.dirty_page = True
                return True
            if ev.button == 4:
                self.scroll_by(-48)
                return True
            if ev.button == 5:
                self.scroll_by(48)
                return True
            area = self.page_area()
            if area[1] <= pos[1] < area[1] + area[3] and pos[0] >= area[2]:
                self._dragging_scroll = True
                self._scroll_to_y(pos[1], area)
                return True
            if ev.button == 1 and t.page and not self.source_mode and area[1] <= pos[1] < area[1] + area[3]:
                return self.click(pos[0] - area[0], pos[1] - area[1] + t.scroll, ev)
            return False

        if ev.type == pygame.MOUSEBUTTONUP:
            if self._dragging_scroll:
                self._dragging_scroll = False
                self.dirty_page = True
                return True
            return self.form.event(ev, pos)

        if ev.type == pygame.MOUSEMOTION:
            changed = False
            area = self.page_area()
            if self._dragging_scroll and pos:
                self._scroll_to_y(pos[1], area)
                return True

            # Tab strip hover
            nh_tab, nh_close, nh_plus = -1, -1, False
            if pos and pos[1] < TAB_H:
                rects, plus = self.tab_rects()
                if plus.collidepoint(pos):
                    nh_plus = True
                else:
                    for i, (tab, r) in enumerate(zip(self.tabs, rects)):
                        if r.collidepoint(pos):
                            nh_tab = i
                            show_close = (tab is self.tab) or (r.w >= 96) or (i == self._hover_tab)
                            if show_close and pos[0] > r.right - 22:
                                nh_close = i
                            break
            if (nh_tab, nh_close, nh_plus) != (self._hover_tab, self._hover_close, self._hover_plus):
                self._hover_tab, self._hover_close, self._hover_plus = nh_tab, nh_close, nh_plus
                changed = True

            # Toolbar widgets hover
            if self.form.event(ev, pos):
                changed = True

            # Scrollbar hover
            nh_scroll = bool(pos and area[1] <= pos[1] < area[1] + area[3] and pos[0] >= area[2])
            if nh_scroll != self._hover_scroll:
                self._hover_scroll = nh_scroll
                changed = True

            # Link hover preview
            hover = ""
            if pos and t.page and not self.source_mode and area[1] <= pos[1] < area[1] + area[3] and pos[0] < area[2]:
                if not (self.finding and self._find_pill_rect.collidepoint(pos)):
                    it = t.page.item_at(pos[0] - area[0], pos[1] - area[1] + t.scroll)
                    if it is not None and it.href:
                        hover = it.href
            if hover != self.hover:
                self.hover = hover
                changed = True

            return changed

        if ev.type != pygame.KEYDOWN:
            return self.form.event(ev, pos)
        return self.key(ev)

    def click(self, x, y, ev):
        t = self.tab
        it = t.page.item_at(x, y)
        if it is None:
            t.focus = None
            return True
        if it.node is not None and t.page.js is not None:
            if not self.js_event(it.node, "click"):
                return True                          # the page's script handled it
            it = t.page.item_at(x, y) or it          # the page may have changed under the mouse
            if it.kind == "widget" and it.node is not None and it.node.tag == "button" and \
                    it.node.attrs.get("type", "submit").lower() != "submit":
                return True
        if it.kind == "widget":
            return self.click_widget(it.node)
        if it.href and it.href.startswith("pyos-toggle:"):
            t.page.toggle(it.href)
            return True
        if it.href:
            self.follow(it.href, ui.ctrl(ev))
            return True
        return False

    def follow(self, href, new_tab=False):
        if href.startswith("javascript:"):
            p = self.tab.page
            if p is not None and p.js is not None:
                p.js.run_url(href[11:])            # a javascript: link runs in the page
                self.sync_bar(self.tab)
                self.dirty_page = True
            return
        if href.startswith("mailto:"):
            return
        cur = self.tab.page.url if self.tab.page else ""
        target = href if href.startswith("pyos-video:") else (self.tab.page.resolve(href) if self.tab.page else href)
        if target.startswith("pyos-video:") or target.lower().split("?")[0].endswith(VIDEO_KINDS):
            from desktop import wm                       # videos and songs: the player, not a download
            wm.wm.launch("videos", target[len("pyos-video:"):] if target.startswith("pyos-video:") else target)
            return
        if "#" in href and href.split("#")[0] == cur.split("#")[0] and self.tab.page and self.tab.page.layout:
            y = self.tab.page.layout.anchors.get(href.split("#", 1)[1])
            if y is not None:
                self.tab.scroll = max(0, y - 4)
                self.dirty_page = True
                return
        if new_tab:
            self.new_tab(href)
        else:
            _sfx("click")
            self.tab.go(href)

    def click_widget(self, node):
        p = self.tab.page
        st = p.widget_state(node)
        kind = st["kind"]
        if node.tag == "button" or kind in ("submit", "image"):
            if node.tag == "button" and node.attrs.get("type", "submit").lower() not in ("submit",):
                return True
            form = p.form_of(node)
            if form is not None and not self.js_event(form, "submit"):
                return True                          # the page's script sends the form itself
            target = p.submit(node)
            if target:
                url, data, method = target
                _sfx("click")
                self.tab.go(url, data, method)
            return True
        if kind == "checkbox":
            st["checked"] = not st["checked"]
        elif kind == "radio":
            name = node.attrs.get("name")
            form = p.form_of(node) or p.doc
            for other in form.iter("input"):
                if other.attrs.get("name") == name and other.attrs.get("type", "").lower() == "radio":
                    p.widget_state(other)["checked"] = other is node
        elif node.tag == "select":
            opts = list(node.iter("option"))
            values = [(o.attrs.get("value") or o.text_content().strip()) for o in opts]
            if values:
                i = values.index(st["value"]) if st["value"] in values else -1
                st["value"] = values[(i + 1) % len(values)]
        else:
            self.tab.focus = node
        self.dirty_page = True
        return True

    def key(self, ev):
        t = self.tab
        c = ui.ctrl(ev)
        alt = getattr(ev, "mod", 0) & pygame.KMOD_ALT
        k = ev.key
        if c and k == pygame.K_l:
            self.bar.focus = True
            self.bar.cursor = len(self.bar.text)
            self.dirty_page = True
            _sfx("click")
            return True
        if c and k == pygame.K_t:
            self.new_tab()
            self.bar.focus = True
            self.bar.set("")
            return True
        if c and k == pygame.K_w:
            self.close_tab()
            return True
        if c and k == pygame.K_TAB and len(self.tabs) > 1:
            step = -1 if ui.shift(ev) else 1
            idx = (self.tabs.index(t) + step) % len(self.tabs)
            self.tab = self.tabs[idx]
            self.sync_bar(self.tab)
            _sfx("click")
            return True
        if c and k == pygame.K_d:
            self.bookmark()
            _sfx("click")
            return True
        if c and k == pygame.K_u:
            self.source_mode = not self.source_mode
            t.scroll = 0
            self.dirty_page = True
            _sfx("click")
            return True
        if c and k == pygame.K_f:
            self.bar.focus = False
            t.focus = None
            t.find = ""
            self.finding = True
            self.dirty_page = True
            return True
        if (c and k == pygame.K_r) or k == pygame.K_F5:
            _sfx("click")
            t.reload()
            return True
        if (alt and k == pygame.K_LEFT) or (k == pygame.K_BACKSPACE and not self.bar.focus and t.focus is None
                                            and not self.finding):
            if t.pos > 0:
                _sfx("click")
            t.back()
            return True
        if alt and k == pygame.K_RIGHT:
            if t.pos + 1 < len(t.history):
                _sfx("click")
            t.forward()
            return True
        if self.bar.focus:
            if k == pygame.K_ESCAPE:
                self.bar.focus = False
                self.sync_bar(t)
                return True
            return self.bar.event(ev, None)
        if self.finding:
            if k == pygame.K_ESCAPE:
                self.finding = False
                t.find = ""
            elif k == pygame.K_RETURN:
                y = t.page.find_y(t.find, t.scroll + 4) if t.page else None
                if y is None and t.page:
                    y = t.page.find_y(t.find, -1)
                if y is not None:
                    t.scroll = max(0, y - 40)
            elif k == pygame.K_BACKSPACE:
                t.find = t.find[:-1]
            elif ev.unicode and ord(ev.unicode[0]) >= 32:
                t.find += ev.unicode
                y = t.page.find_y(t.find, t.scroll - 1) if t.page else None
                if y is not None and not (t.scroll <= y < t.scroll + self.page_area()[3] - 20):
                    t.scroll = max(0, y - 40)
            self.dirty_page = True
            return True
        if t.focus is not None:
            return self.type_into(t.focus, ev)
        ah = self.page_area()[3]
        if k == pygame.K_DOWN:
            self.scroll_by(40)
        elif k == pygame.K_UP:
            self.scroll_by(-40)
        elif k in (pygame.K_PAGEDOWN, pygame.K_SPACE):
            self.scroll_by(ah - 40)
        elif k == pygame.K_PAGEUP:
            self.scroll_by(-(ah - 40))
        elif k == pygame.K_HOME:
            t.scroll = 0
            self.dirty_page = True
        elif k == pygame.K_END:
            t.scroll = self.max_scroll()
            self.dirty_page = True
        else:
            return False
        return True

    def type_into(self, node, ev):
        p = self.tab.page
        st = p.widget_state(node)
        k = ev.key
        if k == pygame.K_ESCAPE:
            self.tab.focus = None
        elif k == pygame.K_RETURN and node.tag != "textarea":
            if not self.js_event(node, "keydown", {"key": "Enter", "code": "Enter", "keyCode": 13}):
                return True
            form = p.form_of(node)
            if form is not None and not self.js_event(form, "submit"):
                return True
            target = p.submit(node)
            if target:
                url, data, method = target
                _sfx("click")
                self.tab.go(url, data, method)
        elif k == pygame.K_RETURN:
            st["value"] += "\n"
        elif k == pygame.K_BACKSPACE:
            st["value"] = st["value"][:-1]
        elif k == pygame.K_TAB:
            fields = [n for n in (p.form_of(node) or p.doc).iter() if n.tag in ("input", "textarea")
                      and n.attrs.get("type", "text").lower() in ("text", "search", "email", "password", "url", "number", "tel")]
            if node in fields and len(fields) > 1:
                self.tab.focus = fields[(fields.index(node) + 1) % len(fields)]
        elif ui.ctrl(ev) and k == pygame.K_v:
            st["value"] += clipboard.get()
        elif ev.unicode and ord(ev.unicode[0]) >= 32:
            st["value"] += ev.unicode
        else:
            return False
        if p.js is not None:                         # the page's scripts see what is typed (search boxes...)
            p.js.set_value(node, st["value"])
        self.dirty_page = True
        return True
