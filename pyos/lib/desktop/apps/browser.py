# The web browser window: tabs (reorder, reopen, restore), address bar with
# suggestions, bookmarks, history, downloads, find in page, text selection,
# zoom, page information, forms and scrolling. The browser's own screens are
# in browser/views.py.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App
from browser import page as P, store, views
from browser.textindex import TextIndex

TOOL_H = 44
TAB_H = 34
STATUS_H = 0
SCROLLBAR = 12

VIDEO_KINDS = (".mp4", ".m4v", ".mov", ".m4a", ".mp3")
ZOOMS = (0.75, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0)
FIND_COLOR, FOUND_COLOR, SEL_COLOR = (255, 226, 120), (255, 160, 40), (170, 205, 255)


def complete_url(text):
    """What was typed in an address box, as a URL: an address or a search."""
    url = text.strip()
    if not url or "://" in url or url.startswith(("about:", "data:", "file:")):
        return url
    if url == "localhost" or url.startswith(("localhost:", "localhost/")):
        return "http://" + url
    if url.startswith("/"):
        return "file://" + url
    if " " in url or "." not in url:
        from urllib.parse import quote_plus
        return "https://www.google.com/search?q=" + quote_plus(url)      # words: a search
    return ("http://" if url.split("/")[0].split(":")[0].replace(".", "").isdigit() else "https://") + url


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
        self.progress = 0.0
        self.scheme = "about"
        self.selected = False          # the whole address is selected: typing replaces it
        self.note = ""                 # shown at the right: the zoom

    def take_focus(self):
        self.focus = True
        self.cursor = len(self.text)
        self.selected = bool(self.text)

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

        # what kind of address it is (a click on it: page information)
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
            col = T.RED
            pygame.draw.polygon(surf, col, [(gx, gy - 6), (gx - 6, gy + 5), (gx + 6, gy + 5)], 1)
            pygame.draw.line(surf, col, (gx, gy - 2), (gx, gy + 1))

        f = ui.FONT()
        left_pad = 28
        note_w = ui.width(self.note, f) + 8 if self.note else 0
        inner = max(8, r.w - left_pad - 14 - note_w)
        y = r.y + (r.h - f.get_height()) // 2
        if self.note:
            ui.text(surf, self.note, r.right - 12 - note_w + 8, y, T.MUTED, f)

        if not self.text and self.placeholder and not self.focus:
            ui.text(surf, self.placeholder, r.x + left_pad, y, T.MUTED, f, inner)
        elif self.focus:
            before = self.text[:self.cursor]
            shift_x = max(0, ui.width(before, f) - inner)
            img = ui.render(self.text, T.TEXT, f) if self.text else None
            if img:
                if self.selected:
                    surf.fill(T.SELECT, (r.x + left_pad, y, min(inner, img.get_width()), f.get_height()))
                surf.blit(img, (r.x + left_pad, y), (shift_x, 0, inner, img.get_height()))
            cx = r.x + left_pad + ui.width(before, f) - shift_x
            pygame.draw.line(surf, T.ACCENT, (cx, y + 1), (cx, y + f.get_height() - 2), 2)
        else:
            ui.text(surf, self.text, r.x + left_pad, y, T.TEXT, f, inner)

        if self.loading and r.w > rad * 2 + 12:          # how far the page is
            tw = r.w - rad * 2
            bar_col = (255, 255, 0) if contrast else T.ACCENT
            pygame.draw.rect(surf, bar_col, (r.x + rad, r.bottom - 3, int(tw * min(1.0, self.progress)), 2))

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            inside = ui.inside(self.rect, pos)
            if inside and not self.focus:
                self.take_focus()
            elif inside:
                self.selected = False
                f, x, i = ui.FONT(), max(0, pos[0] - self.rect.x - 28), 0
                while i < len(self.text) and ui.width(self.text[:i + 1], f) < x:
                    i += 1
                self.cursor = i
            else:
                self.focus = self.selected = False
            return inside
        if self.selected and ev.type == pygame.KEYDOWN:
            self.selected = False
            if ui.ctrl(ev) and ev.key in (pygame.K_c, pygame.K_x):
                clipboard.set(self.text)
                if ev.key == pygame.K_x:
                    self.set("")
                else:
                    self.selected = True
                return True
            if ev.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                self.set("")
                return True
            if (ui.is_text_key(ev) and not ui.ctrl(ev)) or (ui.ctrl(ev) and ev.key == pygame.K_v):
                self.set("")
        return ui.Field.event(self, ev, pos)


class Tab:
    def __init__(self, browser):
        self.browser = browser
        self.history, self.pos = [], -1
        self.page = None
        self.scroll = 0
        self.focus = None              # form control with the keyboard
        self.sel = None                # (anchor, end) characters selected in the page
        self.zoom = 1.0
        self.content_h = 0             # height of the browser's own screens

    def go(self, url, data=None, method="GET", record=True):
        url = complete_url(url)
        if not url:
            return
        if record:
            self.history = self.history[:self.pos + 1] + [url]
            self.pos = len(self.history) - 1
        frag = url.split("#", 1)[1] if "#" in url else None
        if self.page is not None:
            self.page.close()                      # its scripts stop
        self.page = P.Page(url.split("#")[0] if not url.startswith("about:") else url, self.browser.page_changed)
        self.page.fragment = frag
        self.page.zoom = self.zoom
        self.scroll = 0
        self.focus = None
        self.sel = None
        if url in views.NATIVE:
            self.page.title = "Nueva pestaña" if url == "about:newtab" else store.TITLES[url]
            self.page.loading = False
            self.page.status = "listo"
        else:
            self.page.load(self.browser.page_width(), data, method)
        self.browser.view_changed(self)

    @property
    def url(self):
        return self.page.url if self.page else ""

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
        self.closed = []               # closed tabs, to bring back: (history, pos, index)
        self.dirty_page = True
        self.hover = ""
        self.mouse = (-1, -1)
        self.hits = []                 # clickable areas of the browser's own screens
        self.hero_rect = pygame.Rect(0, 0, 0, 0)
        self.hero = ui.Field((0, 0, 10, 10), "", self.navigate)
        self.filter = ui.Field((0, 0, 10, 10), "")
        self.source_mode = False
        self.finding = False
        self.find = ""
        self._find_i = 0
        self._matches = []
        self._index_cache = (None, None)
        self._find_key = None
        self.info_open = False
        self._info_rect = pygame.Rect(0, 0, 0, 0)
        self._sug = []                 # (title, url, kind) under the box being typed in
        self._sug_rects = []
        self._sug_box = pygame.Rect(0, 0, 0, 0)
        self._sug_sel = -1
        self._sug_text = None
        self._sug_hidden = True
        self._press = None             # mouse held on the page: (point, item, character, button)
        self._dragged = False
        self._click_at = 0
        self._tab_drag = None
        self._is_bookmarked = False
        self._js_at = time.ticks_ms()
        self._anim_at = self._js_at
        self._hover_tab = -1
        self._hover_close = -1
        self._hover_plus = False
        self._hover_scroll = False
        self._dragging_scroll = False
        self._tab_layout_key = None
        self._tab_layout_val = ([], pygame.Rect(0, 0, 26, 24))
        self._source_cache = None      # (page_obj, source_len, lines)
        self._find_rects = {}
        self._new_downloads = False
        saved = store.session()
        old = [u for u in saved.get("tabs", []) if not u.startswith("about:")]
        self.old_session = old or None
        self._saved = None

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
        self.btn_reload = self.form.add(_NavButton((68, by_btn, 28, 28), "\u21bb", self.reload_or_stop))
        self.btn_home = self.form.add(_NavButton((98, by_btn, 28, 28), "\u2302", self.home))
        self.bar = self.form.add(_PillBar(
            (134, by_bar, 728, 30), "", self.navigate, placeholder="Buscar o escribir una dirección",
        ))
        self.btn_star = self.form.add(_NavButton(
            (838, by_btn, 28, 28), "\u2606", self.bookmark,
            active_fn=lambda: self._is_bookmarked,
        ))
        self.btn_down = self.form.add(_NavButton(
            (870, by_btn, 28, 28), "", lambda: self.show("about:downloads"),
            active_fn=lambda: self._new_downloads,
        ))
        self.btn_menu = self.form.add(_NavButton((902, by_btn, 30, 28), "\u2630", self.main_menu))
        self.layout_bar()
        self.new_tab(url, quiet=True)

    # ---- tabs ----
    def new_tab(self, url="about:newtab", quiet=False, at=None):
        t = Tab(self)
        self.tabs.insert(len(self.tabs) if at is None else at, t)
        self.tab = t
        self._tab_layout_key = None
        if not quiet:
            _sfx("click")
        t.go(url)
        return t

    def select_tab(self, t):
        if t is not self.tab:
            _sfx("click")
            self.tab = t
            self.bar.focus = False
            self.view_changed(t)

    def close_tab(self, t=None):
        t = t or self.tab
        _sfx("click")
        i = self.tabs.index(t)
        if t.url != "about:newtab":
            self.closed.append((t.history, t.pos, i))
            del self.closed[:-20]
        if t.page is not None:
            t.page.close()
        self.tabs.remove(t)
        self._tab_layout_key = None
        self._hover_tab = -1
        self._hover_close = -1
        if not self.tabs:
            self.new_tab(P.HOME, quiet=True)
            return
        if t is self.tab:
            self.tab = self.tabs[min(i, len(self.tabs) - 1)]
        self.view_changed(self.tab)

    def reopen_tab(self):
        if not self.closed:
            return
        history, pos, i = self.closed.pop()
        t = self.new_tab(history[pos], at=min(i, len(self.tabs)))
        t.history, t.pos = history, pos

    def duplicate_tab(self, t):
        self.new_tab(t.url, at=self.tabs.index(t) + 1)

    def close_others(self, keep):
        for t in list(self.tabs):
            if t is not keep:
                self.close_tab(t)
        self.select_tab(keep)

    def restore_session(self):
        urls, self.old_session = self.old_session or [], None
        first = self.tab
        for u in urls[:12]:
            self.new_tab(u, quiet=True)
        if urls and first.url.startswith("about:"):
            self.close_tab(first)
        self.dirty_page = True

    def save_session(self):
        urls = tuple(t.url for t in self.tabs if t.url and not t.url.startswith(("about:", "data:")))
        state = (urls, self.tabs.index(self.tab))
        if state != self._saved and (urls or self._saved):
            self._saved = state
            store.save_session(list(urls), state[1])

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
        self.btn_menu.rect.x = max(240, w - 38)
        self.btn_down.rect.x = self.btn_menu.rect.x - 30
        self.btn_star.rect.x = self.btn_down.rect.x - 30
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
                t.sel = None
        self.dirty_page = True

    def close(self):
        self.save_session()
        for t in self.tabs:
            if t.page is not None:
                t.page.close()
        return True

    # ---- state ----
    def view_changed(self, t):
        """Another page is in front."""
        if t is self.tab:
            url = t.url
            self.bar.focus = False
            self.info_open = False
            self._sug_hidden = True
            self.hover = ""
            self.filter.text, self.filter.cursor, self.filter.focus = "", 0, False
            self.hero.text, self.hero.cursor = "", 0
            self.hero.focus = url in ("about:home", "about:newtab")
            if url == "about:downloads":
                self._new_downloads = False
            self.sync_bar(t)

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
                    if not page.net_error and not page.download:
                        store.visit(page.title, page.url)
                if page.download and not getattr(page, "announced", False):
                    page.announced = True
                    self._new_downloads = True
                    from desktop import wm
                    wm.wm.toast("Descargado: " + page.download.rsplit("/", 1)[-1])
                if t is self.tab:
                    self.sync_bar(t)

    def sync_bar(self, t):
        if t is self.tab:
            u = t.url
            if not self.bar.focus:
                self.bar.set("" if u in ("about:home", "about:newtab") else u)
            if u.startswith("https://") and not t.page.net_error:
                self.bar.scheme = "https"
            elif u.startswith(("about:", "file:")):
                self.bar.scheme = "about"
            else:
                self.bar.scheme = "http"
            self.bar.note = "%d %%" % round(t.zoom * 100) if t.zoom != 1.0 else ""
            self._is_bookmarked = bool(u and store.is_bookmarked(u))
            self.btn_star.label = "\u2605" if self._is_bookmarked else "\u2606"
            title = (t.page.title if t.page else "") or "Navegador"
            self.win.set_title(title[:60] + " - Navegador")
        self.dirty_page = True

    # ---- actions ----
    def navigate(self, url):
        if not url.strip():
            return
        self.bar.focus = False
        self._sug_hidden = True
        _sfx("click")
        self.tab.go(url)

    def open_url(self, url):
        _sfx("click")
        self.tab.go(url)

    def show(self, url):
        """One of the browser's screens: here if the tab is empty, in a new one if not."""
        if self.tab.url.startswith("about:"):
            self.tab.go(url)
        else:
            self.new_tab(url)

    def home(self):
        self.tab.go(P.HOME)

    def reload(self):
        self.tab.reload()

    def reload_or_stop(self):
        p = self.tab.page
        if p and p.loading:
            p.cancel()
        else:
            self.tab.reload()

    def focus_hero(self):
        self.hero.focus = True
        self.bar.focus = False

    def focus_filter(self):
        self.filter.focus = True
        self.bar.focus = False

    def bookmark(self):
        url = self.tab.url
        if not url or url in views.NATIVE:
            return
        from desktop import wm
        if store.is_bookmarked(url):
            store.remove_bookmark(url)
            wm.wm.toast("Marcador quitado")
        else:
            store.add_bookmark(self.tab.page.title, url)
            wm.wm.toast("Marcador guardado: " + self.tab.page.title[:40])
        self.sync_bar(self.tab)

    def unbookmark(self, url):
        store.remove_bookmark(url)
        self.sync_bar(self.tab)

    def rename_bookmark(self, title, url):
        from desktop import wm
        def done(name):
            store.rename_bookmark(url, name)
            self.dirty_page = True
            wm.wm.dirty = True
        wm.wm.ask("Renombrar marcador", url[:60], title, done)

    def forget(self, url):
        store.remove_history(url)
        self.dirty_page = True

    def forget_download(self, path):
        store.remove_download(path)
        self.dirty_page = True

    def ask_clear_history(self):
        from desktop import wm
        def done(yes):
            if yes:
                store.clear_history()
                self.dirty_page = True
                wm.wm.dirty = True
        wm.wm.confirm("Borrar historial", "Se olvidarán todas las páginas visitadas.", done)

    def open_file(self, path):
        from desktop import wm
        low = path.lower()
        if low.endswith(VIDEO_KINDS):
            wm.wm.launch("videos", path)
        elif low.endswith((".html", ".htm", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg")):
            self.new_tab("file://" + path)
        else:
            wm.wm.launch("files", path.rsplit("/", 1)[0])

    def open_downloads_folder(self):
        import os
        try:
            os.mkdir("/disk/Descargas")
        except OSError:
            pass
        from desktop import wm
        wm.wm.launch("files", "/disk/Descargas")

    def save_url(self, url):
        """Save what an address holds into Descargas (images, links)."""
        import _thread
        def work():
            from desktop import wm
            page = P.Page(url)
            r = P.fetch(url)
            if r.status == 200:
                page.relayout = lambda width=None: None
                page._download(r)
            def told():
                if page.download:
                    self._new_downloads = True
                    self.dirty_page = True
                    wm.wm.toast("Descargado: " + page.download.rsplit("/", 1)[-1])
                else:
                    wm.wm.toast("error: no se pudo descargar")
            wm.wm.later(told)
        _thread.start_new_thread(work, ())

    def set_zoom(self, step):
        """step -1 or 1: one notch; 0: normal. Only the text changes size."""
        t = self.tab
        if t.url in views.NATIVE:
            return
        i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - t.zoom))
        z = 1.0 if not step else ZOOMS[max(0, min(len(ZOOMS) - 1, i + step))]
        if z != t.zoom:
            t.zoom = t.page.zoom = z
            if not t.page.loading:
                t.page.relayout()
            t.sel = None
            self.sync_bar(t)

    def view_source(self):
        self.source_mode = not self.source_mode
        self.tab.scroll = 0
        self.dirty_page = True

    def start_find(self):
        if self.tab.url in views.NATIVE:
            if self.tab.url in ("about:bookmarks", "about:history"):
                self.focus_filter()
            return
        self.bar.focus = False
        self.tab.focus = None
        self.finding = True
        self.find = ""
        self.dirty_page = True

    def toggle_info(self):
        self.info_open = not self.info_open
        self.dirty_page = True

    def _menu(self, items):
        from desktop import wm
        wm.wm.context_menu(pygame.mouse.get_pos(), items)

    def main_menu(self):
        items = [("Nueva pestaña   Ctrl+T", lambda: self.new_tab())]
        if self.closed:
            items.append(("Reabrir pestaña cerrada   Ctrl+Mayús+T", self.reopen_tab))
        items += [None, ("Marcadores", lambda: self.show("about:bookmarks")),
                  ("Historial   Ctrl+H", lambda: self.show("about:history")),
                  ("Descargas   Ctrl+J", lambda: self.show("about:downloads")), None]
        if self.tab.url not in views.NATIVE:
            items += [("Buscar en la página   Ctrl+F", self.start_find),
                      ("Ampliar texto   Ctrl++", lambda: self.set_zoom(1)),
                      ("Reducir texto   Ctrl+-", lambda: self.set_zoom(-1)),
                      ("Tamaño normal   Ctrl+0", lambda: self.set_zoom(0)),
                      ("Información de la página", self.toggle_info),
                      ("Ver código fuente   Ctrl+U", self.view_source)]
        else:
            items.pop()
        self._menu(items)

    def tab_menu(self, t):
        items = [("Recargar", t.reload), ("Duplicar", lambda: self.duplicate_tab(t)), None,
                 ("Cerrar pestaña", lambda: self.close_tab(t))]
        if len(self.tabs) > 1:
            items.append(("Cerrar las demás", lambda: self.close_others(t)))
        if self.closed:
            items.append(("Reabrir pestaña cerrada", self.reopen_tab))
        self._menu(items)

    def page_menu(self, it):
        t = self.tab
        items = []
        if it is not None and it.href and not it.href.startswith(("javascript:", "pyos-")):
            url = t.page.resolve(it.href)
            items += [("Abrir enlace", lambda: self.follow(it.href)),
                      ("Abrir enlace en pestaña nueva", lambda: self.follow(it.href, True)),
                      ("Copiar dirección del enlace", lambda: clipboard.set(url)),
                      ("Descargar enlace", lambda: self.save_url(url)), None]
        if it is not None and it.kind == "image" and not it.data.startswith("svg:"):
            img = it.data
            items += [("Abrir imagen en pestaña nueva", lambda: self.new_tab(img)),
                      ("Copiar dirección de la imagen", lambda: clipboard.set(img)),
                      ("Guardar imagen", lambda: self.save_url(img)), None]
        picked = self.selection_text()
        if picked:
            short = " ".join(picked.split())
            items += [("Copiar   Ctrl+C", self.copy_selection),
                      ("Buscar \u00ab%s\u00bb" % (short[:18] + ("…" if len(short) > 18 else "")),
                       lambda: self.new_tab(short)), None]
        if t.pos > 0:
            items.append(("Atrás", t.back))
        if t.pos + 1 < len(t.history):
            items.append(("Adelante", t.forward))
        items += [("Recargar", t.reload), ("Seleccionar todo", self.select_all),
                  ("Quitar de marcadores" if self._is_bookmarked else "Añadir a marcadores", self.bookmark),
                  ("Copiar dirección", lambda: clipboard.set(t.url)),
                  ("Información de la página", self.toggle_info), ("Ver código fuente", self.view_source)]
        self._menu(items)

    # ---- text of the page ----
    def index(self):
        p = self.tab.page
        lay = p.layout if p else None
        if self._index_cache[0] is not lay:
            self._index_cache = (lay, TextIndex(lay))
        return self._index_cache[1]

    def selection_text(self):
        s = self.tab.sel
        if not s:
            return ""
        return self.index().text[min(s):max(s)]

    def copy_selection(self):
        text = self.selection_text()
        if text:
            clipboard.set(text)

    def select_all(self):
        self.tab.sel = (0, len(self.index().text))
        self.dirty_page = True

    def _marks(self):
        """What to highlight: {id(run): [(x0, x1, colour)]}, and the matches."""
        out = {}
        ix = None
        if self.finding and self.find:
            ix = self.index()
            key = (ix, self.find)
            if self._find_key != key:
                self._find_key = key
                self._matches = ix.find(self.find)
                top = self.tab.scroll                  # the first one in view or below
                self._find_i = 0
                for i, (a, b) in enumerate(self._matches):
                    first = next(ix.spans(a, b), None)
                    if first and first[0].y >= top:
                        self._find_i = i
                        break
                self._show_match()
            for i, (a, b) in enumerate(self._matches):
                for it, x0, x1 in ix.spans(a, b):
                    out.setdefault(id(it), []).append((x0, x1, FOUND_COLOR if i == self._find_i else FIND_COLOR))
        else:
            self._matches = []
            self._find_key = None
        s = self.tab.sel
        if s and s[0] != s[1]:
            ix = ix or self.index()
            for it, x0, x1 in ix.spans(min(s), max(s)):
                out.setdefault(id(it), []).append((x0, x1, SEL_COLOR))
        return out

    def _show_match(self):
        if self._matches:
            first = next(self.index().spans(*self._matches[self._find_i]), None)
            ah = self.page_area()[3]
            if first and not (self.tab.scroll + 50 <= first[0].y < self.tab.scroll + ah - 30):
                self.tab.scroll = max(0, min(self.max_scroll(), first[0].y - ah // 3))

    def find_next(self, step=1):
        if self._matches:
            self._find_i = (self._find_i + step) % len(self._matches)
            self._show_match()
        self.dirty_page = True

    def stop_find(self):
        self.finding = False
        self.find = ""
        self.dirty_page = True

    # ---- suggestions ----
    def _typing(self):
        """The address box being typed in, and where: (field, rect) or (None, None)."""
        if self.bar.focus:
            return self.bar, self.bar.rect
        if self.hero.focus and self.tab.url in ("about:home", "about:newtab"):
            return self.hero, self.hero_rect
        return None, None

    def _update_suggestions(self):
        field = self._typing()[0]
        text = field.text.strip() if field else ""
        if not text or self._sug_hidden:
            self._sug, self._sug_rects, self._sug_text = [], [], None
            return
        if text != self._sug_text:
            self._sug_text = text
            self._sug_sel = -1
            url = complete_url(text)
            if url.startswith("https://www.google.com/search?q="):
                first = (text, "Buscar en la web", "search")
            else:
                first = (text, url, "go")
            self._sug = [first] + [(t, u, "mark" if mark else "old") for t, u, mark in store.suggestions(text)]

    def _take_suggestion(self, i):
        title, url, kind = self._sug[i]
        self.navigate(title if kind in ("search", "go") else url)

    def overlay_open(self):
        return bool(self._sug) or self.info_open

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
        if loading_any and time.ticks_diff(now, self._anim_at) >= 100:
            self._anim_at = now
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

        # Page content first: the tabs and toolbar cover what scrolls above it
        p = self.tab.page
        area = self.page_area()
        url = self.tab.url
        self.hits = []
        if url in views.NATIVE:
            surf.fill(T.WIN_BG, area)
            self.tab.scroll = max(0, min(self.tab.scroll, self.max_scroll()))
            if url in ("about:home", "about:newtab"):
                self.tab.content_h = views.new_tab(self, surf, area, self.tab.scroll)
            else:
                self.tab.content_h = views.listing(self, surf, area, self.tab.scroll, url)
        elif self.source_mode and p is not None:
            self.tab.scroll = max(0, min(self.tab.scroll, self.max_scroll()))
            self._draw_source(surf, area, p)
        elif p is not None and p.net_error and not p.loading:
            surf.fill(T.WIN_BG, area)
            views.error_page(self, surf, area, p.url, p.net_error)
        elif p is not None:
            marks = self._marks()
            self.tab.scroll = max(0, min(self.tab.scroll, self.max_scroll()))
            p.paint(surf, self.tab.scroll, area, self.tab.focus, marks)
        else:
            surf.fill(T.WIN_BG, area)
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
            label = (t.page.title if t.page else "") or "Nueva pestaña"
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
        loading = bool(p and p.loading)
        self.bar.loading = loading
        self.bar.progress = p.progress if p else 0
        self.btn_reload.label = "\u2715" if loading else "\u21bb"
        self.form.draw(surf)
        r = self.btn_down.rect                               # the downloads arrow
        col = T.ACCENT if self._new_downloads else T.TEXT
        pygame.draw.line(surf, col, (r.centerx, r.y + 7), (r.centerx, r.y + 17), 2)
        pygame.draw.polygon(surf, col, [(r.centerx - 5, r.y + 13), (r.centerx + 5, r.y + 13), (r.centerx, r.y + 18)])
        pygame.draw.line(surf, col, (r.centerx - 7, r.y + 21), (r.centerx + 7, r.y + 21), 2)

        self._draw_scrollbar(surf, area, self.max_scroll())

        if self.finding:
            self._draw_find(surf, area)
        self._draw_hover_preview(surf, p)
        if self.info_open:
            self._info_rect = views.page_info(self, surf, self.bar.rect.x, self.bar.rect.bottom + 6, p)
        self._update_suggestions()
        if self._sug:
            anchor = self._typing()[1]
            self._sug_box, self._sug_rects = views.suggestions(self, surf, anchor, self._sug, self._sug_sel)

    def _draw_find(self, surf, area):
        ax, ay, aw, _ = area
        fw, fh = min(360, aw - 24), 36
        fx, fy = ax + aw - fw - 10, ay + 8
        box = pygame.Rect(fx, fy, fw, fh)
        ui.box(surf, box, T.WIN_BG, T.FIELD_BORDER, 10)
        f = ui.FONT()
        ty = fy + (fh - f.get_height()) // 2
        self._find_rects = {"box": box,
                            "prev": pygame.Rect(fx + fw - 92, fy + 5, 26, 26),
                            "next": pygame.Rect(fx + fw - 62, fy + 5, 26, 26),
                            "close": pygame.Rect(fx + fw - 32, fy + 5, 26, 26)}
        count = ""
        if self.find:
            count = "%d de %d" % (self._find_i + 1, len(self._matches)) if self._matches else "Sin resultados"
        cw = ui.width(count, f)
        qw = max(30, fw - 112 - cw)
        if self.find:
            ui.text(surf, self.find, fx + 12, ty, T.TEXT, f, qw)
            cx = fx + 12 + min(qw, ui.width(self.find, f) + 1)
        else:
            ui.text(surf, "Buscar en la página", fx + 14, ty, T.MUTED, f, qw)
            cx = fx + 12
        pygame.draw.line(surf, T.ACCENT, (cx, ty + 1), (cx, ty + f.get_height() - 2), 2)
        ui.text(surf, count, fx + fw - 100 - cw, ty, T.MUTED, f)
        for name in ("prev", "next", "close"):
            r = self._find_rects[name]
            if r.collidepoint(self.mouse):
                ui.box(surf, r, T.SELECT, None, 7)
            x, y = r.centerx, r.centery
            if name == "prev":
                pygame.draw.polygon(surf, T.TEXT, [(x - 5, y + 3), (x + 5, y + 3), (x, y - 4)])
            elif name == "next":
                pygame.draw.polygon(surf, T.TEXT, [(x - 5, y - 3), (x + 5, y - 3), (x, y + 4)])
            else:
                ui.text(surf, "\u2715", x, ty, T.TEXT, f, center=True)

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
        if self.tab.url in views.NATIVE:
            return max(0, self.tab.content_h - ah)
        if self.source_mode and p:
            return max(0, len(self._source_lines(p)) * 16 - ah)
        if p is None or p.layout is None or (p.net_error and not p.loading):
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

    def _tab_at(self, pos):
        for i, r in enumerate(self.tab_rects()[0]):
            if r.collidepoint(pos):
                return i
        return -1

    def _page_point(self, pos):
        area = self.page_area()
        return pos[0] - area[0], pos[1] - area[1] + self.tab.scroll

    def _in_page(self, pos):
        x, y, w, h = self.page_area()
        return x <= pos[0] < x + w and y <= pos[1] < y + h

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEBUTTONDOWN:
            self.mouse = pos
            return self.mouse_down(ev, pos)
        if ev.type == pygame.MOUSEBUTTONUP:
            return self.mouse_up(ev, pos)
        if ev.type == pygame.MOUSEMOTION:
            self.mouse = pos or (-1, -1)
            return self.mouse_move(ev, pos)
        if ev.type != pygame.KEYDOWN:
            return self.form.event(ev, pos)
        done = self.key(ev)
        if done:
            self.dirty_page = True
        return done

    def mouse_down(self, ev, pos):
        t = self.tab
        self.dirty_page = True
        if ev.button in (4, 5):
            self._sug_hidden = True
            self.info_open = False
            self.scroll_by(-48 if ev.button == 4 else 48)
            return True
        if self._sug:                                  # the list is on top of everything
            for i, r in enumerate(self._sug_rects):
                if r.collidepoint(pos):
                    self._take_suggestion(i)
                    return True
            if not self._sug_box.collidepoint(pos):
                self._sug_hidden = True
                self._sug = []
        if self.info_open and not self._info_rect.collidepoint(pos):
            self.info_open = False
            if pos[1] >= TAB_H + TOOL_H:
                return True
        if pos[1] < TAB_H:
            rects, plus = self.tab_rects()
            if plus.collidepoint(pos):
                self.new_tab()
                return True
            i = self._tab_at(pos)
            if i < 0:
                return False
            tab, r = self.tabs[i], rects[i]
            if ev.button == 2:
                self.close_tab(tab)
            elif ev.button == 3:
                self.tab_menu(tab)
            elif ((tab is self.tab) or (i == self._hover_tab) or r.w >= 96) and pos[0] > r.right - 22:
                self.close_tab(tab)
            else:
                self.select_tab(tab)
                self._tab_drag = (tab, pos[0])
            return True
        if pos[1] < TAB_H + TOOL_H:
            t.focus = None
            self.hero.focus = self.filter.focus = False
            r = self.bar.rect
            if r.collidepoint(pos) and pos[0] < r.x + 28 and t.url not in views.NATIVE:
                self.toggle_info()
                return True
            if r.collidepoint(pos) and ev.button == 3:
                self._menu([("Copiar dirección", lambda: clipboard.set(t.url)),
                            ("Pegar e ir", lambda: self.navigate(clipboard.get().split("\n")[0]))])
                return True
            was = self.bar.focus
            handled = self.form.event(ev, pos)
            if self.bar.focus and not was:
                self._sug_hidden = True
            elif was and not self.bar.focus:
                self.sync_bar(t)
            return handled
        if self.bar.focus:
            self.bar.focus = self.bar.selected = False
            self.sync_bar(t)
        if self.finding and self._find_rects and self._find_rects["box"].collidepoint(pos):
            if self._find_rects["close"].collidepoint(pos):
                self.stop_find()
            elif self._find_rects["prev"].collidepoint(pos):
                self.find_next(-1)
            elif self._find_rects["next"].collidepoint(pos):
                self.find_next(1)
            return True
        area = self.page_area()
        if area[1] <= pos[1] < area[1] + area[3] and pos[0] >= area[2]:
            self._dragging_scroll = True
            self._scroll_to_y(pos[1], area)
            return True
        if not self._in_page(pos):
            return False
        if t.url in views.NATIVE or (t.page and t.page.net_error and not t.page.loading):
            self.filter.focus = False
            for r, fn, menu in reversed(self.hits):
                if r.collidepoint(pos):
                    if ev.button == 3:
                        if menu:
                            self._menu(menu)
                    elif ev.button == 2 and menu:
                        menu[1][1]()                       # "open in a new tab"
                    elif ev.button == 1:
                        fn()
                    break
            return True
        if not t.page or self.source_mode:
            return False
        x, y = self._page_point(pos)
        it = t.page.item_at(x, y)
        if ev.button == 3:
            self.page_menu(it)
            return True
        if it is not None and it.kind == "widget":
            t.sel = None
            return self.click(x, y, ev)
        if ev.button == 2:
            if it is not None and it.href:
                self.follow(it.href, True)
            return True
        if ev.button != 1:
            return False
        ix = self.index()
        at = ix.position(x, y)
        now = time.ticks_ms()
        if time.ticks_diff(now, self._click_at) < 400 and it is not None and it.kind == "text" and not it.href:
            t.sel = ix.word(at)                             # double click: the word
            self._press = None
        else:
            t.sel = None
            self._press = (pos, it, at)
            self._dragged = False
        self._click_at = now
        return True

    def mouse_up(self, ev, pos):
        self._tab_drag = None
        if self._dragging_scroll:
            self._dragging_scroll = False
            self.dirty_page = True
            return True
        if self._press and ev.button == 1:
            (start, it, _), self._press = self._press, None
            if not self._dragged:
                self.click(*(self._page_point(start) + (ev,)))
            self.dirty_page = True
            return True
        return self.form.event(ev, pos)

    def mouse_move(self, ev, pos):
        t = self.tab
        area = self.page_area()
        if self._dragging_scroll and pos:
            self._scroll_to_y(pos[1], area)
            return True
        held = any(getattr(ev, "buttons", (0,)))
        if self._tab_drag and pos:
            if not held:
                self._tab_drag = None
            else:
                tab = self._tab_drag[0]
                i = self._tab_at((pos[0], 12))
                if tab in self.tabs and 0 <= i != self.tabs.index(tab):
                    self.tabs.remove(tab)
                    self.tabs.insert(i, tab)
                    self._hover_tab = i
                    self.dirty_page = True
                return True
        if self._press and pos:
            if not held:
                self._press = None
            else:
                start, it, at = self._press
                if self._dragged or abs(pos[0] - start[0]) + abs(pos[1] - start[1]) > 4:
                    self._dragged = True
                    if pos[1] < area[1] + 20:
                        self.scroll_by(-30)
                    elif pos[1] > area[1] + area[3] - 20:
                        self.scroll_by(30)
                    t.sel = (at, self.index().position(*self._page_point(pos)))
                    self.dirty_page = True
                return True
        changed = False
        nh_tab, nh_close, nh_plus = -1, -1, False
        if pos and pos[1] < TAB_H:
            rects, plus = self.tab_rects()
            if plus.collidepoint(pos):
                nh_plus = True
            else:
                nh_tab = self._tab_at(pos)
                if nh_tab >= 0 and pos[0] > rects[nh_tab].right - 22:
                    nh_close = nh_tab
        if (nh_tab, nh_close, nh_plus) != (self._hover_tab, self._hover_close, self._hover_plus):
            self._hover_tab, self._hover_close, self._hover_plus = nh_tab, nh_close, nh_plus
            changed = True
        if self.form.event(ev, pos):
            changed = True
        nh_scroll = bool(pos and area[1] <= pos[1] < area[1] + area[3] and pos[0] >= area[2])
        if nh_scroll != self._hover_scroll:
            self._hover_scroll = nh_scroll
            changed = True
        hover = ""
        if pos and (self._sug or self.finding):
            changed = True
        if pos and t.url in views.NATIVE:
            over = -1
            for i, (r, fn, menu) in enumerate(self.hits):
                if r.collidepoint(pos):
                    over = i
            if over != getattr(self, "_over", -1):
                self._over = over
                changed = True
        elif pos and t.page and not self.source_mode and self._in_page(pos):
            it = t.page.item_at(*self._page_point(pos))
            if it is not None and it.href and not it.href.startswith(("javascript:", "pyos-")):
                hover = t.page.resolve(it.href)
        if hover != self.hover:
            self.hover = hover
            changed = True
        if changed:
            self.dirty_page = True
        return changed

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
            if self.tab.page and self.tab.page.js is None:
                from desktop import wm
                wm.wm.toast("JavaScript está desactivado en Configuración")
            return
        if href.startswith(("mailto:", "tel:")):
            from desktop import wm
            clipboard.set(href.split(":", 1)[1])
            wm.wm.toast("Copiado: " + href.split(":", 1)[1][:60])
            return
        cur = self.tab.url
        target = href if href.startswith("pyos-video:") else (self.tab.page.resolve(href) if self.tab.page else href)
        if target.startswith("pyos-video:") or target.lower().split("?")[0].endswith(VIDEO_KINDS):
            from desktop import wm                       # videos and songs: the player, not a download
            wm.wm.launch("videos", target[len("pyos-video:"):] if target.startswith("pyos-video:") else target)
            return
        if "#" in href and target.split("#")[0] == cur.split("#")[0] and self.tab.page and self.tab.page.layout:
            y = self.tab.page.layout.anchors.get(href.split("#", 1)[1])
            if y is not None:
                self.tab.scroll = max(0, y - 4)
                self.dirty_page = True
                return
        if new_tab:
            self.new_tab(target)
        else:
            _sfx("click")
            self.tab.go(target)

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
            self.info_open = False
            self.hero.focus = self.filter.focus = False
            self.bar.take_focus()
            self._sug_hidden = True
            return True
        if c and k == pygame.K_t:
            if ui.shift(ev):
                self.reopen_tab()
            else:
                self.new_tab()
            return True
        if c and k == pygame.K_w:
            self.close_tab()
            return True
        if c and k == pygame.K_TAB and len(self.tabs) > 1:
            step = -1 if ui.shift(ev) else 1
            self.select_tab(self.tabs[(self.tabs.index(t) + step) % len(self.tabs)])
            return True
        if c and k == pygame.K_d:
            self.bookmark()
            return True
        if c and k == pygame.K_h:
            self.show("about:history")
            return True
        if c and k == pygame.K_j:
            self.show("about:downloads")
            return True
        if c and k == pygame.K_u:
            self.view_source()
            return True
        if c and k == pygame.K_f:
            self.start_find()
            return True
        if c and k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.set_zoom(1)
            return True
        if c and k in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.set_zoom(-1)
            return True
        if c and k == pygame.K_0:
            self.set_zoom(0)
            return True
        if (c and k == pygame.K_r) or k == pygame.K_F5:
            _sfx("click")
            t.reload()
            return True
        typing = self.bar.focus or self.hero.focus or self.filter.focus or t.focus is not None or self.finding
        if (alt and k == pygame.K_LEFT) or (k == pygame.K_BACKSPACE and (not typing or (
                self.hero.focus and not self.hero.text and not self.bar.focus))):
            t.back()
            return True
        if alt and k == pygame.K_RIGHT:
            t.forward()
            return True
        if k == pygame.K_ESCAPE:
            if self.info_open:
                self.info_open = False
            elif self._sug:
                self._sug_hidden = True
                self._sug = []
            elif self.finding:
                self.stop_find()
            elif self.bar.focus:
                self.bar.focus = self.bar.selected = False
                self.sync_bar(t)
            elif t.focus is not None:
                t.focus = None
            elif t.page and t.page.loading:
                t.page.cancel()
            else:
                t.sel = None
            return True
        field = self._typing()[0]
        if field is not None:
            if self._sug and k in (pygame.K_DOWN, pygame.K_UP):
                n = len(self._sug)
                self._sug_sel = (self._sug_sel + (1 if k == pygame.K_DOWN else -1)) % n
                return True
            if k == pygame.K_RETURN and self._sug and self._sug_sel >= 0:
                self._take_suggestion(self._sug_sel)
                return True
            done = field.event(ev, None)
            if done and k != pygame.K_RETURN:
                self._sug_hidden = False
                self._update_suggestions()
            return done
        if self.filter.focus:
            done = self.filter.event(ev, None)
            t.scroll = 0
            return done
        if self.finding:
            if k == pygame.K_RETURN:
                self.find_next(-1 if ui.shift(ev) else 1)
            elif k == pygame.K_BACKSPACE:
                self.find = self.find[:-1]
            elif c and k == pygame.K_v:
                self.find += clipboard.get().split("\n")[0]
            elif ui.is_text_key(ev):
                self.find += ev.unicode
            elif k in (pygame.K_UP, pygame.K_DOWN):
                self.scroll_by(-40 if k == pygame.K_UP else 40)
            return True
        if t.focus is not None:
            return self.type_into(t.focus, ev)
        if c and k == pygame.K_c:
            self.copy_selection()
            return True
        if c and k == pygame.K_a and t.url not in views.NATIVE:
            self.select_all()
            return True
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
        elif k == pygame.K_END:
            t.scroll = self.max_scroll()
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
