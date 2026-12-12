# JavaScript for the browser: the page's scripts run in the JavaScript
# engine written in Python (pyos/lib/js) against a DOM also written in
# Python (browser/dom), built on the engine's own objects.
#
#   js = Scripts(page)
#   js.start()          the page's tree goes to the DOM, its scripts run, DOMContentLoaded, load
#   js.tick()           timers and promises (call it a few times a second); True if the page changed
#   js.event(node, "click")   the user clicked node: False if the page cancelled the default
#   js.close()
#
# When scripts change the tree, sync() takes it back from the DOM and the
# page is laid out again. Everything the DOM cannot do by itself (the
# network, cookies, where things are on screen...) comes here: the methods
# after the "host" line.
import json
from urllib.parse import urlsplit

MAX_SCRIPT_BYTES = 6 << 20          # all the scripts of a page together
SCRIPT_TIME_MS = 4000               # one script at most
SCRIPT_MEMORY = 32 << 20            # what one script may add to the page's memory (a runaway loop stops here)
# trackers and ads: nothing on the page needs them, and they cost time
BLOCKED = ("googletagmanager.com", "google-analytics.com", "doubleclick.net", "googlesyndication.com",
           "facebook.net", "connect.facebook", "hotjar.com", "segment.com", "segment.io", "scorecardresearch.com",
           "quantserve.com", "adsystem", "amazon-adsystem", "criteo", "taboola", "outbrain", "newrelic.com",
           "nr-data.net", "clarity.ms", "mixpanel", "fullstory", "optimizely", "chartbeat", "adnxs", "pubmatic",
           "rubiconproject", "moatads", "cookielaw.org", "onetrust", "cookiebot", "sentry-cdn", "browser.sentry")
JS_TYPES = ("", "text/javascript", "application/javascript", "module", "text/ecmascript", "application/ecmascript",
            "text/jscript", "application/x-javascript")


def available():
    try:
        import js  # noqa: F401
        return True
    except ImportError:
        return False


class Scripts:
    def __init__(self, page):
        self.page = page
        self.ctx = None
        self.win = None            # the DOM (browser.dom.Window)
        self.nodes = {}            # id(html.Node) -> the DOM's node
        self.log = []              # the page's console (for a developer view)
        self.errors = 0
        self.used = 0              # bytes of script run
        self.rects = None          # id(DOM node) -> [x, y, w, h], from the layout (made when asked)
        self.busy = False

    # ---- start ----
    def start(self):
        import js as _js
        import time
        try:
            from kernel import timer
            per_ms = timer.tsc_per_ms or timer.calibrate()
        except Exception:
            per_ms = 0
        try:
            from pyos import settings
            tz = settings.get("zona_minutos") or 0
        except Exception:
            tz = 0
        _js.set_clock(time.time() * 1000, tz, per_ms)
        self.ctx = _js.Context(None)
        self.ctx.on_error = self._unhandled
        self.ctx.on_enter = self._entered
        self.busy = True
        try:
            from browser import dom
            root = self.page.doc.find("html") or self.page.doc
            self.win = self.ctx.call(lambda: dom.Window(self, self.page.url, self.page.width or 1000), 10000)
            self.nodes = self.win.load(root)
            hook = getattr(self.page, "on_scripts", None)
            if hook is not None:
                hook(self)                              # an Electron window: its preload, before the page's scripts
            for node in list(self.page.doc.iter("script")):
                self.run_script_node(node)
                self.ctx.run_jobs(500, SCRIPT_MEMORY)
            self.ctx.call(self.win.ready, SCRIPT_TIME_MS)
            self.ctx.run_jobs(1000, SCRIPT_MEMORY)
            for _ in range(5):                          # the first timers (setTimeout 0, frames)
                self.ctx.call(self.win.tick, 2000)
                self.ctx.run_jobs(500, SCRIPT_MEMORY)
        finally:
            self.busy = False
        return self.changed()

    def _entered(self):
        # the DOM's code finds the running page here: one realm runs at a time, this one now
        if self.win is not None:
            from browser.dom.core import S
            S.w = self.win

    def _enter(self):
        """Before using the DOM outside a ctx call: this page's realm (another tab may have run)."""
        if self.ctx is not None:
            self.ctx.enter()

    def run_script_node(self, node):
        a = node.attrs
        kind = a.get("type", "").lower().strip()
        if kind not in JS_TYPES:
            return                                      # JSON, templates, other languages
        if "nomodule" in a:
            return                                      # for old browsers only (polyfills): a modern engine skips them
        src = a.get("src")
        if src:
            url = self.page.resolve(src)
            code = self.load(url)
            if code is None:
                return
            name = url
        else:
            code = node.text_content()
            name = "inline"
        if not code.strip():
            return
        self.used += len(code)
        if self.used > MAX_SCRIPT_BYTES:
            return
        try:
            self._enter()
            self.win.before(self.nodes.get(id(node)))
            self.ctx.run(code, name, SCRIPT_TIME_MS, SCRIPT_MEMORY)   # the code itself: parsed once, no copies
        except Exception as e:
            self.errors += 1
            self.log.append(("error", "%s: %s" % (name, e)))
        finally:
            self.win.after()

    def load(self, url):
        if any(b in url for b in BLOCKED):
            self.log.append(("info", "bloqueado (rastreador): " + url))
            return None
        from browser import page as pagemod
        r = pagemod.fetch(url)
        if r.status != 200:
            self.log.append(("error", "no se pudo cargar %s (%s)" % (url, r.status)))
            return None
        return pagemod.decode(r.body, r.ctype)

    # ---- the tree, both ways ----
    def changed(self):
        return bool(self.win is not None and self.win.dirty)

    def sync(self):
        """Take the tree back from the DOM and lay the page out again."""
        from browser import html
        self._enter()
        root, self.nodes = self.win.dump(html)
        if root is None:
            return
        doc = self.page.doc
        old = doc.find("html")
        holder = old.parent if old is not None else doc
        holder.children = [c for c in holder.children if c is not old]
        root.parent = holder
        holder.children.append(root)
        t = doc.find("title")
        if t is not None:
            self.page.title = " ".join(t.text_content().split())[:80] or self.page.url
        self.page.restyle()
        self.rects = None

    # ---- while the page is open ----
    def tick(self):
        if self.ctx is None or self.busy:
            return False
        self.busy = True
        try:
            self.ctx.call(self.win.tick, 1500)
            self.ctx.run_jobs(500, SCRIPT_MEMORY)
            if self.changed():
                self.sync()
                return True
        except Exception as e:
            self.log.append(("error", "timer: %s" % e))
        finally:
            self.busy = False
        return False

    def element(self, node):
        """The DOM's node for one of the page's html.Nodes (or the nearest element around it)."""
        while node is not None:
            el = self.nodes.get(id(node))
            if el is not None:
                return el
            node = node.parent
        return None

    def event(self, node, kind, extra=None):
        """Tell the page the user did something; False if it cancelled the default."""
        el = self.element(node)
        if el is None or self.ctx is None or self.busy:
            return True
        self.busy = True
        try:
            ok = self.ctx.call(lambda: self.win.event(el, kind, extra), 3000)
            self.ctx.run_jobs(500, SCRIPT_MEMORY)
            self.ctx.call(self.win.tick, 1500)
            self.ctx.run_jobs(500, SCRIPT_MEMORY)
            if self.changed():
                self.sync()
            return ok is not False
        except Exception as e:
            self.log.append(("error", "%s: %s" % (kind, e)))
            return True
        finally:
            self.busy = False

    def set_value(self, node, value):
        el = self.element(node)
        if el is not None and self.ctx is not None and not self.busy:
            try:
                self.ctx.call(lambda: self.win.set_value(el, value), 2000)
            except Exception:
                pass

    def run_url(self, code):
        """A javascript: link the user followed."""
        if self.ctx is None or self.busy:
            return
        self.busy = True
        try:
            from urllib.parse import unquote
            self.ctx.run(unquote(code), "javascript:", SCRIPT_TIME_MS)
            self.ctx.run_jobs(500, SCRIPT_MEMORY)
            if self.changed():
                self.sync()
        except Exception as e:
            self.errors += 1
            self.log.append(("error", "javascript: %s" % e))
        finally:
            self.busy = False

    def close(self):
        if self.win is not None:
            self._enter()
            self.win.close()
            self.win = None
        if self.ctx is not None:
            self.ctx.close()
            self.ctx = None

    def _unhandled(self, e):
        self.error("Uncaught (in promise) %s" % e)

    # ---- host: what the page's DOM asks the browser for ----
    def parse_fragment(self, text):
        """innerHTML: html.Nodes for the text."""
        from browser import html
        doc = html.parse("<body>" + text + "</body>")
        body = doc.find("body")
        return [] if body is None else body.children

    def parse_document(self, text):
        from browser import html
        return html.parse(text).find("html")

    def load_script(self, url):
        return self.load(url)

    def fetch(self, url, method="GET", headers=None, body=None):
        """fetch() and XMLHttpRequest: {status, url, headers, body} or {error}."""
        from browser import page as pagemod
        if any(b in url for b in BLOCKED):
            return {"error": "blocked"}
        r = pagemod.fetch(url, body.encode() if isinstance(body, str) else None, method, headers or {})
        if r.status == 0:
            return {"error": r.error or "network"}
        return {"status": r.status, "url": r.url, "headers": {"content-type": r.ctype},
                "body": pagemod.decode(r.body, r.ctype) if r.body else ""}

    def cookie_get(self):
        from browser import store
        return store.cookies_for(self.page.url) or ""

    def cookie_set(self, text):
        from browser import store
        store.set_cookie(self.page.url, text)

    def _origin(self):
        u = urlsplit(self.page.url)
        return "%s_%s" % (u.scheme, u.netloc.replace(":", "_"))

    def storage_load(self):
        try:
            with open("/disk/browser/storage_%s.json" % self._origin()) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def storage_save(self, data):
        try:
            import os
            try:
                os.mkdir("/disk/browser")
            except OSError:
                pass
            text = json.dumps(data)
            if len(text) < (5 << 20):                    # localStorage's usual limit
                with open("/disk/browser/storage_%s.json" % self._origin(), "w") as f:
                    f.write(text)
        except OSError:
            pass

    def log_line(self, level, text):
        self.log.append((level, text[:500]))
        if len(self.log) > 300:
            del self.log[:100]

    def error(self, text):
        self.errors += 1
        self.log.append(("error", text[:800]))

    def user_agent(self):
        from browser import page as pagemod
        return pagemod.JS_USER_AGENT

    def media(self, query):
        from browser import css
        q = query.strip()
        if q.startswith("@media"):
            q = q[6:]
        return css._media_ok(q.lower(), self.page.width or 1000)

    def rect(self, el):
        if self.rects is None:
            self.rects = self._make_rects()
        return self.rects.get(id(el)) or (0, 0, 0, 0)

    def _make_rects(self):
        """Where each element is: the box around the things drawn for it and inside it."""
        out = {}
        lay = self.page.layout
        if lay is None:
            return out
        nodes = self.nodes
        for it in lay.items:
            n = it.node
            while n is not None:
                el = nodes.get(id(n))
                if el is not None:
                    k = id(el)
                    r = out.get(k)
                    if r is None:
                        out[k] = [it.x, it.y, it.w, it.h]
                    else:
                        x0, y0 = min(r[0], it.x), min(r[1], it.y)
                        x1, y1 = max(r[0] + r[2], it.x + it.w), max(r[1] + r[3], it.y + it.h)
                        out[k] = [x0, y0, x1 - x0, y1 - y0]
                n = n.parent
        return out

    def style(self, el):
        """getComputedStyle: the browser's style for the element, as CSS text."""
        n = el.hn
        st = (n.style if n is not None else None) or {}
        out = {}
        for k, v in st.items():
            if k == "--":
                for name, val in v.items():
                    out[name] = val
            elif isinstance(v, tuple) and len(v) == 3:
                out[k] = "rgb(%d, %d, %d)" % v
            elif isinstance(v, int):
                out[k] = "%dpx" % v
            elif isinstance(v, str):
                out[k] = v
        out.setdefault("display", "inline")
        out.setdefault("visibility", "visible")
        out.setdefault("opacity", "1")
        out.setdefault("position", "static")
        return out

    def navigate(self, url):
        self.page.navigate_to = url
        self.page._changed()

    def open(self, url):
        self.page.navigate_to = url
        self.page._changed()

    def url_changed(self, url):
        self.page.url = url
        self.page._changed()

    def submit(self, el):
        n = el.hn
        if n is not None:
            self.page.pending_submit = n

    def alert(self, text):
        self.log.append(("alert", text))
        self.page.alert = text

    def confirm(self, text):
        self.log.append(("confirm", text))
        return True

    def clipboard(self, text):
        try:
            from desktop import clipboard
            clipboard.set(text)
        except Exception:
            pass

    def clipboard_read(self):
        try:
            from desktop import clipboard
            return clipboard.get()
        except Exception:
            return ""

    def scroll_to(self, el):
        r = self.rect(el)
        if r and r[3]:
            self.page.scroll_request = r[1]

    def document_write(self, text):
        self.log.append(("info", "document.write (%d chars) ignored" % len(text)))
