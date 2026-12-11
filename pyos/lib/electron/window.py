# Electron's windows on SnakeyOS: each BrowserWindow is a desktop window with
# no browser chrome, showing a page of SnakeyOS's own browser engine
# (browser/page.py: HTML, CSS, layout, a DOM and a JavaScript realm per page)
# instead of Chromium.
#
#   WindowHost      the Python side of one BrowserWindow (size, title, visible...)
#   WebContents     the page in it: loads URLs (file:// inside app.asar, the app's
#                   own protocols, https://), runs the preload script, carries IPC
#   ElectronPage    browser.page.Page that loads under the runtime's LOCK
#   ElectronView    the desktop window (desktop/apps/browser.py's page machinery)
#   DesktopUI       what the runtime asks of the desktop (windows, dialogs, toasts)
from js import rt
from js.rt import UNDEF
from electron import jsobj as J, asar
from electron.runtime import LOCK

DEFAULT_W, DEFAULT_H = 800, 600


def _ticks():
    from electron.node import _ticks as t
    return t()


# ---- the page ----

def _page_class():
    from browser import page as P

    class ElectronPage(P.Page):
        """A browser page whose loading and scripts run under the runtime's LOCK, with its WebContents' hooks."""

        def __init__(self, url, on_change, wc):
            P.Page.__init__(self, url, on_change)
            self.wc = wc
            self.on_scripts = wc.page_realm_ready          # browser/script.py calls it before the page's scripts

        def _load(self, data, method):
            with LOCK:
                ok = True
                try:
                    P.Page._load(self, data, method)
                except Exception as e:
                    ok = False
                    self.wc.load_error = repr(e)
                if self.error and self.url.startswith(("http:", "https:")):
                    ok = False
                    self.wc.load_error = self.error
                self.wc.page_loaded(self, ok)

        def _run_scripts(self):
            # an Electron app's page always gets its realm (preload, IPC), whatever the browser's settings say
            from browser import script
            self.status = "ejecutando JavaScript..."
            self._changed()
            try:
                js = script.Scripts(self)
                self.js = js
                if js.start():
                    js.sync()
                self.status = "listo" if not js.errors else "listo (%d errores de JavaScript)" % js.errors
            except Exception as e:
                self.status = "JavaScript: %r" % e
                self.wc.load_error = self.wc.load_error or ("JavaScript: %r" % e)
            self._changed()
    return ElectronPage


_PAGE = []


def ElectronPage(url, on_change, wc):
    if not _PAGE:
        _PAGE.append(_page_class())
    return _PAGE[0](url, on_change, wc)


class WebContents:
    def __init__(self, runtime, prefs, host=None):
        self.runtime = runtime
        self.id = runtime.next_id
        runtime.next_id += 1
        runtime.contents[self.id] = self
        self.host = host
        self.prefs = prefs                  # preload, nodeIntegration, contextIsolation, sandbox...
        self.js = None                      # the main realm's webContents object (main_api)
        self.page = None
        self.url = ""
        self.title = ""
        self.loading = False
        self.load_error = None
        self.history = []
        self.queue = []                     # what waits for the page realm: ipc, replies, executeJavaScript
        self.renderer = None                # renderer.Renderer of the current page
        self.destroyed = False
        self.width = DEFAULT_W
        self.ticked = 0
        self.css = []                       # insertCSS texts (applied to every page)
        self.console = []                   # (level, text) of the page's console
        self.first_load = True

    # ---- loading ----
    def load(self, url, record=True):
        """Start loading url (from the main realm). page_loaded() tells the main process when done."""
        if self.destroyed:
            return
        if self.page is not None:
            self._close_page()
        self.url = url
        self.loading = True
        self.load_error = None
        if record:
            self.history.append(url)
        self.queue = [q for q in self.queue if q[0] == "css"]
        self.page = ElectronPage(url, self._changed, self)
        view = self.view()
        if view is not None:
            view.page_switched()
        self.page.load(self.width)

    def view(self):
        h = self.host
        return h.view if h is not None else None

    def _changed(self, page):
        if page is not self.page:
            return
        if page.title and page.title != page.url:
            self.title = page.title
        v = self.view()
        if v is not None:
            v.page_changed(page)

    def page_realm_ready(self, scripts):
        """browser/script.py: the page's realm and DOM exist, its scripts have not run yet."""
        from electron import renderer
        self.renderer = renderer.Renderer(self, scripts)
        self.renderer.start()

    def page_loaded(self, page, ok):
        """In the page's loading thread (LOCK held): tell the main process."""
        if page is not self.page:
            return
        self.loading = False
        if page.js is not None and self.renderer is None:
            pass
        if page.title and page.title != page.url:
            self.title = page.title
        err = self.load_error
        api = self.runtime.api
        self.runtime.post(lambda: api.page_loaded(self, ok, err))

    def navigate(self, url):
        """The user followed a link in the page: the main process may stop it (will-navigate)."""
        api = self.runtime.api
        self.runtime.post(lambda: api.navigate_request(self, url))

    # ---- the page realm ----
    def pending(self):
        return bool(self.queue)

    def send(self, item):
        self.queue.append(item)

    def service(self):
        """Deliver what waits for the page (LOCK held). True when something ran."""
        p = self.page
        if p is None or self.renderer is None or p.js is None or p.js.ctx is None or p.js.busy or \
                self.renderer.scripts is not p.js:
            return False
        headless = self.view() is None
        now = _ticks()
        tick = headless and now - self.ticked >= 50
        if not self.queue and not tick:
            return False
        js = p.js
        js.busy = True
        try:
            items, self.queue = self.queue, []
            for it in items:
                self.renderer.deliver(it)
            try:
                js.ctx.run_jobs(500)
                if tick:
                    self.ticked = now
                    js.ctx.call(js.win.tick, 1500)
                    js.ctx.run_jobs(500)
            except Exception as e:
                js.log.append(("error", "timer: %s" % e))
            if js.changed():
                js.sync()
                v = self.view()
                if v is not None:
                    v.dirty_page = True
        finally:
            js.busy = False
        return bool(items) or tick

    def page_log(self):
        p = self.page
        return list(p.js.log) if p is not None and p.js is not None else []

    def _close_page(self):
        p, self.page = self.page, None
        self.renderer = None
        if p is not None:
            try:
                p.close()
            except Exception:
                pass

    def close(self):
        if self.destroyed:
            return
        self.destroyed = True
        self._close_page()
        self.runtime.contents.pop(self.id, None)


class WindowHost:
    """One BrowserWindow."""

    def __init__(self, runtime, opts):
        self.runtime = runtime
        self.id = runtime.next_id
        runtime.next_id += 1
        runtime.windows[self.id] = self
        self.opts = opts
        self.title = opts.get("title") or runtime.name
        self.w = int(opts.get("width") or DEFAULT_W)
        self.h = int(opts.get("height") or DEFAULT_H)
        self.x = opts.get("x")
        self.y = opts.get("y")
        self.visible = opts.get("show", True) is not False
        self.destroyed = False
        self.focused = False
        self.view = None                    # ElectronView, once on the desktop
        self.desktop_win = None
        self.js = None                      # the main realm's BrowserWindow object
        prefs = opts.get("webPreferences") or {}
        self.wc = WebContents(runtime, prefs, self)
        self.wc.width = max(200, self.w - 12)
        self.ready_shown = False
        if self.visible:
            self.show()

    def show(self):
        self.visible = True
        if self.view is None and self.runtime.ui is not None and not self.destroyed:
            self.runtime.ui.open_window(self)

    def hide(self):
        self.visible = False
        if self.runtime.ui is not None and self.desktop_win is not None:
            self.runtime.ui.minimize(self)

    def set_title(self, t):
        self.title = t
        if self.desktop_win is not None:
            self.desktop_win.set_title(t)

    def request_close(self):
        """The user closed the window: the main process may refuse ('close' event). True to close."""
        if self.destroyed:
            return True
        api = self.runtime.api
        if not LOCK.acquire(0):
            return True
        try:
            allowed = [True]
            self.runtime.main_call(lambda: allowed.__setitem__(0, api.window_close_event(self)))
        finally:
            LOCK.release()
        if not allowed[0]:
            return False
        self.view = None
        self.desktop_win = None
        self.runtime.post(lambda: api.window_closed(self))
        return True

    def close(self):
        """win.close() from the app (the 'close' event was already asked)."""
        if self.runtime.ui is not None and self.desktop_win is not None:
            self.runtime.ui.close_window(self)
        self.view = None
        self.desktop_win = None

    def destroy(self, emit=True):
        if self.destroyed:
            return
        self.destroyed = True
        if self.runtime.ui is not None and self.desktop_win is not None:
            self.runtime.ui.close_window(self)
        self.view = None
        self.desktop_win = None
        self.wc.close()
        self.runtime.windows.pop(self.id, None)


# ---- the desktop window ----

def _view_class():
    import time
    import pygame
    from desktop import theme as T, ui
    from desktop.apps import browser as BR

    class _ETab(BR.Tab):
        """The browser's tab, over a WebContents: going somewhere asks the main process first."""

        def __init__(self, view, wc):
            BR.Tab.__init__(self, view)
            self.wc = wc

        @property
        def page(self):
            return self.wc.page

        @page.setter
        def page(self, v):
            pass

        def go(self, url, data=None, method="GET", record=True):
            self.wc.navigate(url)

        def back(self):
            if len(self.wc.history) > 1:
                self.wc.history.pop()
                self.wc.navigate(self.wc.history.pop())

        def forward(self):
            pass

        def reload(self):
            if self.wc.url:
                self.wc.navigate(self.wc.url)

    class ElectronView(BR.Browser):
        title = "Electron"
        size = (DEFAULT_W, DEFAULT_H)

        def __init__(self, win, host):                     # noqa: the browser's chrome is left out on purpose
            from desktop.wm import App
            App.__init__(self, win)
            self.host = host
            host.view = self
            host.desktop_win = win
            self.form = ui.Form()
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
            self._find_close_rect = pygame.Rect(0, 0, 0, 0)
            self._find_pill_rect = pygame.Rect(0, 0, 0, 0)
            self.tab = _ETab(self, host.wc)
            self.tabs = [self.tab]
            self.bar = None
            win.set_title(host.title)

        # geometry: the whole window is the page
        def page_area(self):
            return (0, 0, max(40, self.win.w - BR.SCROLLBAR), max(40, self.win.h))

        def layout_bar(self):
            pass

        def resized(self, w, h):
            pw = self.page_width()
            self.host.wc.width = pw
            p = self.tab.page
            if p is not None and p.doc is not None:
                p.relayout(pw)
            self.dirty_page = True
            api = self.host.runtime.api
            self.host.w, self.host.h = w, h
            self.host.runtime.post(lambda: api.window_event(self.host, "resize"))

        def close(self):
            return self.host.request_close()

        def page_switched(self):
            self.tab.scroll = 0
            self.tab.focus = None
            self.dirty_page = True

        def page_changed(self, page):
            self.dirty_page = True
            if page.title and page.title != page.url and not self.host.opts.get("title"):
                self.host.title = page.title
                self.win.set_title(page.title)

        def sync_bar(self, t):
            self.dirty_page = True

        def bookmark(self):
            pass

        def tick(self, now):
            if not LOCK.acquire(0):
                return False
            try:
                return BR.Browser.tick(self, now)
            finally:
                LOCK.release()

        def js_event(self, node, kind, extra=None):
            if not LOCK.acquire(0):
                return True
            try:
                return BR.Browser.js_event(self, node, kind, extra)
            finally:
                LOCK.release()

        def type_into(self, node, ev):
            if not LOCK.acquire(0):
                return False
            try:
                return BR.Browser.type_into(self, node, ev)
            finally:
                LOCK.release()

        def follow(self, href, new_tab=False):
            if href.startswith("javascript:"):
                if LOCK.acquire(0):
                    try:
                        BR.Browser.follow(self, href, new_tab)
                    finally:
                        LOCK.release()
                return
            p = self.tab.page
            target = p.resolve(href) if p is not None else href
            if "#" in href and p is not None and href.split("#")[0] in ("", p.url.split("#")[0]) and p.layout:
                y = p.layout.anchors.get(href.split("#", 1)[1])
                if y is not None:
                    self.tab.scroll = max(0, y - 4)
                    self.dirty_page = True
                    return
            api = self.host.runtime.api
            wc = self.host.wc
            if new_tab:
                self.host.runtime.post(lambda: api.open_window_request(wc, target))
            else:
                wc.navigate(target)

        def draw(self, surf):
            area = self.page_area()
            p = self.tab.page
            if p is None or p.layout is None:
                surf.fill(T.WIN_BG)
                msg = "Cargando %s..." % self.host.runtime.name if p is None or p.loading else (p.status or "")
                ui.text(surf, msg, self.win.w // 2, self.win.h // 2 - 8, T.MUTED, ui.font(14), center=True)
                return
            maxs = self.max_scroll()
            self.tab.scroll = max(0, min(self.tab.scroll, maxs))
            p.paint(surf, self.tab.scroll, area, self.tab.focus, None)
            self._draw_scrollbar(surf, area, maxs)

        def event(self, ev, pos):
            t = self.tab
            if ev.type == pygame.MOUSEBUTTONDOWN:
                if ev.button == 4:
                    self.scroll_by(-48)
                    return True
                if ev.button == 5:
                    self.scroll_by(48)
                    return True
                area = self.page_area()
                if pos[0] >= area[2]:
                    self._dragging_scroll = True
                    self._scroll_to_y(pos[1], area)
                    return True
                if ev.button == 1 and t.page is not None and t.page.layout is not None:
                    return self.click(pos[0] - area[0], pos[1] - area[1] + t.scroll, ev)
                return False
            if ev.type == pygame.MOUSEBUTTONUP:
                if self._dragging_scroll:
                    self._dragging_scroll = False
                    return True
                return False
            if ev.type == pygame.MOUSEMOTION:
                area = self.page_area()
                if self._dragging_scroll and pos:
                    self._scroll_to_y(pos[1], area)
                    return True
                h = bool(pos and pos[0] >= area[2])
                if h != self._hover_scroll:
                    self._hover_scroll = h
                    return True
                return False
            if ev.type == pygame.KEYDOWN:
                return self.key(ev)
            return False

        def key(self, ev):
            t = self.tab
            k = ev.key
            if (ui.ctrl(ev) and k == pygame.K_r) or k == pygame.K_F5:
                t.reload()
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
    return ElectronView


_VIEW = []


def view_class():
    if not _VIEW:
        _VIEW.append(_view_class())
    return _VIEW[0]


class DesktopUI:
    """The desktop as the runtime sees it. Everything here runs in the desktop's thread (wm.later)."""

    def __init__(self):
        from desktop import wm
        self.wm = wm
        if hook_desktop not in wm.TICKERS:
            wm.TICKERS.append(hook_desktop)

    def _later(self, f):
        self.wm.wm.later(f)

    def open_window(self, host):
        def go():
            if host.destroyed or host.view is not None:
                return
            from desktop import theme as T
            cls = view_class()
            sw, sh = T.SCREEN
            cls.size = (min(host.w, sw - 20), min(host.h, sh - 80))
            cls.title = host.title
            win = self.wm.wm.open(cls, host, name="electron")
            if host.x is not None and host.y is not None:
                win.x, win.y = int(host.x), int(host.y)
            host.wc.width = max(200, win.w - 12)
            p = host.wc.page
            if p is not None and p.doc is not None:
                p.relayout(host.wc.width)
        self._later(go)

    def close_window(self, host):
        win = host.desktop_win

        def go():
            if win is not None and win in self.wm.wm.windows:
                win.app.host = _Closed()                    # its close() must not ask the app again
                self.wm.wm.close(win)
        self._later(go)

    def minimize(self, host):
        win = host.desktop_win
        self._later(lambda: win is not None and self.wm.wm.minimize(win))

    def focus(self, host):
        win = host.desktop_win
        self._later(lambda: win is not None and win in self.wm.wm.windows and self.wm.wm.focus(win))

    def maximize(self, host):
        win = host.desktop_win
        self._later(lambda: win is not None and not win.maximized and win.toggle_maximize())

    def error(self, name, text):
        self._later(lambda: explain("No se pudo abrir " + name, text))

    def toast(self, text):
        self._later(lambda: self.wm.wm.toast(text[:120]))

    def message_box(self, title, message, buttons, done):
        """A dialog with the app's buttons; done(index) (Escape: the last one)."""
        def go():
            from desktop.dialog import Dialog
            pairs = tuple((b, i) for i, b in enumerate(buttons or ["Aceptar"]))
            d = Dialog(self.wm.wm, title, message[:300], None, pairs, lambda v: done(
                len(pairs) - 1 if v is False else (0 if v is True else v)))
            self.wm.wm.dialog = d
            self.wm.wm.dirty = True
        self._later(go)

    def ask_path(self, title, default, done):
        self._later(lambda: self.wm.wm.ask(title, "Ruta del archivo:", default, lambda v: done(v)))

    def open_external(self, url):
        self._later(lambda: self.wm.wm.launch("browser", url))

    def open_path(self, path):
        def go():
            from desktop import places
            places.open_path(path)
        self._later(go)

    def dark(self):
        from desktop import theme as T
        return getattr(T, "mode", "claro") == "oscuro"

    def screen(self):
        from desktop import theme as T
        return T.SCREEN


class _Closed:
    def request_close(self):
        return True


def hook_desktop(now):
    """wm.TICKERS: the running Electron apps get a turn every frame."""
    from electron import runtime
    return runtime.pump_all(now)


def explain(title, text):
    """A dialog with a long message (an app's JavaScript error), wrapped over several lines."""
    from desktop import wm, ui, theme as T
    from desktop.dialog import Dialog
    w = wm.wm
    d = Dialog(w, title, "", None, (("Aceptar", 1),), lambda v: None)
    d.rect.w = min(T.SCREEN[0] - 40, 640)
    d.rect.x = (T.SCREEN[0] - d.rect.w) // 2
    for wid in d.form.widgets:
        wid.rect.x += d.rect.w - 420
    lines = []
    for para in text.split("\n")[:14]:
        lines += ui.wrap(para, d.rect.w - 40, ui.font(13))
    lines = lines[:22]
    grow = max(0, 18 * len(lines) - 18)
    d.rect.h += grow
    d.rect.y = max(0, d.rect.y - grow // 2)
    for wid in d.form.widgets:
        wid.rect.y += grow
    d._bg_key = None
    plain = d.draw

    def draw(scr):
        plain(scr)
        for k, line in enumerate(lines):
            ui.text(scr, line, d.rect.x + 20, d.rect.y + 44 + 18 * k, T.MUTED, ui.font(13), d.rect.w - 40)
    d.draw = draw
    w.dialog = d
    w.dirty = True
