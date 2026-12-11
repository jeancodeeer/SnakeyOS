# The window: the page's global object filled with the DOM, and what the
# browser (browser/script.py) calls: load the tree, run around each script,
# the ready events, timers, user events, and the tree back for layout.
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, R, truthy, to_str, throw_type
from browser.dom.core import (S, DNode, cls, build_classes, new_this, guarded, opt, s, obj, fn, f0, resolved,
                              rejected, pending, report, microtask, dom_error, to_js, to_py)
from browser.dom import events, nodes, web, select
from browser.dom.events import make_event, dispatch
from browser.html import MAX_DEPTH as _MAX_DEPTH

_IDENT_FIRST = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _ident(t):
    if not t or t[0] not in _IDENT_FIRST:
        return False
    for c in t:
        if not (c.isalpha() or c.isdigit() or c == "_" or c == "$"):
            return False
    return True


class Window:
    def __init__(self, host, url, width=1000, height=640):
        S.w = self
        self.host = host
        self.g = R.glob
        self.protos = {}
        self.ctors = {}
        self.dirty = False
        self.timers = {}
        self.timer_id = 0
        self.rafs = []
        self.observers = []
        self.mutations_pending = False
        self.ce_defs = {}
        self.ce_waits = {}
        self.exposed = set()
        from js import builtins2
        self.t0 = builtins2.now_ms()
        build_classes(self)
        self.doc = nodes.new_document()
        self.loc = JSObject(self.protos["Location"])
        self._set_location(url)
        self._install(width, height)
        self.doc.put("activeElement", None)

    # ---- helpers the DOM uses ----
    def href(self):
        return _loc_href(self.loc)

    def resolve(self, u):
        if u.startswith(("javascript:", "data:", "blob:", "mailto:", "tel:", "about:")):
            return u
        from urllib.parse import urljoin
        try:
            return urljoin(self.base_uri(), u)
        except Exception:
            return u

    def base_uri(self):
        for el in select.descendants(self.doc):
            if el.tag == "base" and "href" in el.attrs:
                from urllib.parse import urljoin
                return urljoin(self.href(), el.attrs["href"])
            if el.tag == "body":
                break
        return self.href()

    def document_element(self):
        return nodes.doc_element(self.doc)

    def body(self):
        return nodes._child(self.doc, "body")

    def host_error(self, text):
        self.host.error(text)

    def selection(self):
        o = obj("rangeCount", 0, "isCollapsed", True, "type", "None", "anchorNode", None, "focusNode", None)
        for k in ("removeAllRanges", "addRange", "collapse", "collapseToEnd", "collapseToStart", "empty",
                  "selectAllChildren", "extend", "setBaseAndExtent", "removeRange"):
            o.define(k, f0())
        o.define("toString", f0(""))
        o.define("getRangeAt", fn(lambda F, t, *a: nodes._crange(self.doc), "getRangeAt", 1))
        return o

    def _set_location(self, url):
        parts = web.url_parts(url) or {"protocol": "about:", "hostname": "", "port": "", "pathname": url[6:],
                                       "search": "", "hash": "", "username": "", "password": ""}
        for k, v in parts.items():
            self.loc.put(k, v)

    # ---- the global object ----
    def _install(self, width, height):
        g = self.g
        g.proto = self.protos["Window"]
        g.x = None
        d = rt.define_value
        for name in self.ctors:
            if name in ("Window", "Location", "History"):
                continue
            d(g, name, self.ctors[name])
        for k, v in (("window", g), ("self", g), ("globalThis", g), ("top", g), ("parent", g), ("frames", g),
                     ("opener", None), ("frameElement", None), ("length", 0), ("document", self.doc),
                     ("location", self.loc), ("HTMLDocument", self.ctors["Document"]),
                     ("Window", self.ctors["Window"]), ("Location", self.ctors["Location"]),
                     ("History", self.ctors["History"])):
            d(g, k, v)
        d(g, "history", self._history())
        d(g, "performance", self._performance())
        d(g, "console", self._console())
        d(g, "navigator", self._navigator())
        d(g, "screen", obj("width", 1024, "height", 768, "availWidth", 1024, "availHeight", 700, "colorDepth", 24,
                           "pixelDepth", 24, "orientation", _with_events(obj("type", "landscape-primary",
                                                                             "angle", 0))))
        for k, v in (("innerWidth", width), ("innerHeight", height), ("outerWidth", 1024), ("outerHeight", 768),
                     ("devicePixelRatio", 1), ("scrollX", 0), ("scrollY", 0), ("pageXOffset", 0),
                     ("pageYOffset", 0), ("screenX", 0), ("screenY", 0), ("screenLeft", 0), ("screenTop", 0),
                     ("isSecureContext", True), ("origin", _loc_origin(self.loc)), ("name", ""), ("closed", False),
                     ("status", ""), ("crossOriginIsolated", False)):
            d(g, k, v)
        d(g, "visualViewport", _with_events(obj("width", width, "height", height, "scale", 1, "offsetTop", 0,
                                                "offsetLeft", 0, "pageTop", 0, "pageLeft", 0)))
        for k in ("scrollTo", "scrollBy", "scroll", "focus", "blur", "print", "stop", "close", "moveTo", "resizeTo",
                  "moveBy", "resizeBy", "captureEvents", "releaseEvents"):
            d(g, k, f0())
        host = self.host
        for k, code, n in (
                ("open", lambda F, t, u=UNDEF, *a: host.open(self.resolve(s(u))) if u is not UNDEF and u else None,
                 1),
                ("alert", lambda F, t, m=UNDEF, *a: host.alert("" if m is UNDEF else s(m)) or UNDEF, 1),
                ("confirm", lambda F, t, m=UNDEF, *a: bool(host.confirm("" if m is UNDEF else s(m))), 1),
                ("prompt", lambda F, t, m=UNDEF, dv=UNDEF, *a: None if dv is UNDEF else s(dv), 2),
                ("postMessage", _post_message, 2),
                ("getSelection", lambda F, t, *a: self.selection(), 0),
                ("getComputedStyle", web.computed_style, 1),
                ("matchMedia", _match_media, 1),
                ("setTimeout", web._set_timeout, 2), ("setInterval", web._set_interval, 2),
                ("clearTimeout", web._clear, 1), ("clearInterval", web._clear, 1),
                ("requestAnimationFrame", web._raf, 1), ("cancelAnimationFrame", web._caf, 1),
                ("requestIdleCallback", web._idle, 1), ("cancelIdleCallback", web._clear, 1),
                ("queueMicrotask", _queue_microtask, 1), ("structuredClone", _structured_clone, 1),
                ("reportError", lambda F, t, e=UNDEF, *a: report(rt.JSThrow(e)) or UNDEF, 1),
                ("fetch", web._fetch, 2), ("btoa", web._btoa, 1), ("atob", web._atob, 1),
                ("setImmediate", lambda F, t, f=UNDEF, *a: web.add_timer(f, 0, a), 1)):
            d(g, k, fn(code, k, n))
        d(g, "crypto", _crypto())
        d(g, "localStorage", web.Store(self.protos["Storage"], True))
        d(g, "sessionStorage", web.Store(self.protos["Storage"], False))
        d(g, "customElements", self._custom_elements())
        d(g, "CSS", _css())
        d(g, "NodeFilter", obj("SHOW_ALL", 0xFFFFFFFF, "SHOW_ELEMENT", 1, "SHOW_ATTRIBUTE", 2, "SHOW_TEXT", 4,
                               "SHOW_COMMENT", 128, "SHOW_DOCUMENT", 256, "SHOW_DOCUMENT_FRAGMENT", 1024,
                               "FILTER_ACCEPT", 1, "FILTER_REJECT", 2, "FILTER_SKIP", 3))
        d(g, "Image", _image_ctor())
        d(g, "Option", _option_ctor())
        idb = obj()
        idb.define("open", fn(_idb_open, "open", 2))
        idb.define("deleteDatabase", fn(_idb_open, "deleteDatabase", 1))
        idb.define("databases", fn(lambda F, t, *a: resolved(JSArray([])), "databases"))
        d(g, "indexedDB", idb)
        caches = obj()
        caches.define("open", fn(lambda F, t, *a: rejected(rt.make_error("Error", "no Cache API")), "open"))
        caches.define("match", fn(lambda F, t, *a: resolved(), "match"))
        caches.define("has", fn(lambda F, t, *a: resolved(False), "has"))
        caches.define("delete", fn(lambda F, t, *a: resolved(False), "delete"))
        caches.define("keys", fn(lambda F, t, *a: resolved(JSArray([])), "keys"))
        d(g, "caches", caches)
        for k in ("onload", "onerror", "onresize", "onpopstate", "onhashchange", "onmessage", "onunload",
                  "onbeforeunload", "onfocus", "onblur", "onscroll", "onkeydown", "onkeyup", "onclick",
                  "onunhandledrejection", "onpageshow", "onpagehide", "onstorage", "ononline", "onoffline"):
            d(g, k, None)

    def _history(self):
        h = JSObject(self.protos["History"])
        h.define("state", None)
        h.define("scrollRestoration", "auto")
        return h

    def _performance(self):
        p = obj("timeOrigin", self.t0, "timing", obj("navigationStart", self.t0),
                "navigation", obj("type", 0, "redirectCount", 0))
        p.define("now", fn(lambda F, t, *a: web.now(), "now"))
        for k in ("mark", "measure", "clearMarks", "clearMeasures", "clearResourceTimings",
                  "setResourceTimingBufferSize", "addEventListener", "removeEventListener"):
            p.define(k, f0())
        for k in ("getEntriesByType", "getEntriesByName", "getEntries"):
            p.define(k, fn(lambda F, t, *a: JSArray([]), k))
        p.define("toJSON", fn(lambda F, t, *a: obj("timeOrigin", self.t0), "toJSON"))
        return p

    def _console(self):
        c = obj()
        for level in ("log", "info", "warn", "error", "debug", "trace", "dir", "table", "dirxml"):
            c.define(level, fn(_logger(self, level), level))
        counts = {}

        def count(F, t, label=UNDEF, *a):
            k = "default" if label is UNDEF else s(label)
            counts[k] = counts.get(k, 0) + 1
            self.host.log_line("log", "%s: %d" % (k, counts[k]))
            return UNDEF
        c.define("count", fn(count, "count"))

        def check(F, t, cond=UNDEF, *a):
            if not truthy(cond):
                _logger(self, "error")(F, t, "Assertion failed:", *a)
            return UNDEF
        c.define("assert", fn(check, "assert"))
        for k in ("group", "groupCollapsed", "groupEnd", "time", "timeEnd", "timeLog", "countReset", "clear",
                  "profile", "profileEnd", "timeStamp"):
            c.define(k, f0())
        return c

    def _navigator(self):
        host = self.host
        ua = host.user_agent() or "Mozilla/5.0 (SnakeyOS) PyKernel"
        n = obj("userAgent", ua, "appName", "Netscape", "appVersion", "5.0", "appCodeName", "Mozilla",
                "platform", "SnakeyOS", "language", "es-ES", "languages", JSArray(["es-ES", "es", "en"]),
                "onLine", True, "cookieEnabled", True, "vendor", "", "product", "Gecko", "productSub", "20030107",
                "hardwareConcurrency", 1, "maxTouchPoints", 0, "deviceMemory", 2, "webdriver", False,
                "doNotTrack", "1", "pdfViewerEnabled", False, "plugins", JSArray([]), "mimeTypes", JSArray([]))
        clip = obj()
        clip.define("writeText", fn(lambda F, t, x=UNDEF, *a: host.clipboard(s(x)) or resolved(), "writeText", 1))
        clip.define("readText", fn(lambda F, t, *a: resolved(host.clipboard_read() or ""), "readText"))
        clip.define("write", fn(lambda F, t, *a: resolved(), "write"))
        clip.define("read", fn(lambda F, t, *a: resolved(JSArray([])), "read"))
        n.define("clipboard", clip)
        n.define("sendBeacon", f0(True))
        n.define("vibrate", f0(False))
        n.define("javaEnabled", f0(False))
        n.define("share", fn(lambda F, t, *a: rejected(dom_error("NotAllowedError", "no")), "share"))
        n.define("canShare", f0(False))
        n.define("registerProtocolHandler", f0())
        n.define("getGamepads", fn(lambda F, t, *a: JSArray([]), "getGamepads"))
        sw = obj("controller", None, "ready", pending())
        sw.define("register", fn(lambda F, t, *a: rejected(rt.make_error("Error", "no service workers")),
                                 "register"))
        sw.define("getRegistrations", fn(lambda F, t, *a: resolved(JSArray([])), "getRegistrations"))
        sw.define("getRegistration", fn(lambda F, t, *a: resolved(), "getRegistration"))
        sw.define("addEventListener", f0())
        sw.define("removeEventListener", f0())
        n.define("serviceWorker", sw)
        perm = obj()
        perm.define("query", fn(lambda F, t, *a: resolved(_with_events(obj("state", "denied"))), "query"))
        n.define("permissions", perm)
        md = obj()
        md.define("getUserMedia", fn(lambda F, t, *a: rejected(dom_error("NotAllowedError", "no")), "getUserMedia"))
        md.define("enumerateDevices", fn(lambda F, t, *a: resolved(JSArray([])), "enumerateDevices"))
        md.define("addEventListener", f0())
        n.define("mediaDevices", md)
        geo = obj()

        def get_pos(F, t, ok=UNDEF, no=UNDEF, *a):
            if isinstance(no, JSFunction):
                guarded(no, UNDEF, obj("code", 1, "message", "denied", "PERMISSION_DENIED", 1))
            return UNDEF
        geo.define("getCurrentPosition", fn(get_pos, "getCurrentPosition", 2))
        geo.define("watchPosition", fn(lambda F, t, *a: get_pos(F, t, *a) or 0, "watchPosition", 2))
        geo.define("clearWatch", f0())
        n.define("geolocation", geo)
        st = obj()
        st.define("estimate", fn(lambda F, t, *a: resolved(obj("quota", 0, "usage", 0)), "estimate"))
        st.define("persist", fn(lambda F, t, *a: resolved(False), "persist"))
        st.define("persisted", fn(lambda F, t, *a: resolved(False), "persisted"))
        n.define("storage", st)
        uad = obj("brands", JSArray([]), "mobile", False, "platform", "SnakeyOS")
        uad.define("getHighEntropyValues", fn(lambda F, t, *a: resolved(obj()), "getHighEntropyValues"))
        n.define("userAgentData", uad)
        n.define("connection", _with_events(obj("effectiveType", "4g", "saveData", False, "downlink", 10,
                                                "rtt", 50)))
        n.define("locks", obj())
        n.define("credentials", obj())
        return n

    def _custom_elements(self):
        w = self
        ce = obj()

        def define(F, t, name=UNDEF, c=UNDEF, *a):
            name = s(name).lower()
            if not isinstance(c, JSFunction):
                throw_type("Failed to execute 'define' on 'CustomElementRegistry': parameter 2 is not a "
                           "constructor.")
            if name in w.ce_defs:
                raise rt.JSThrow(dom_error("NotSupportedError", "the name \"%s\" has already been used" % name))
            w.ce_defs[name] = c
            for r in w.ce_waits.pop(name, []):
                rt.call(r, UNDEF, c)
            proto = c.get("prototype")
            for el in select.descendants(w.doc):
                if el.tag == name and isinstance(proto, JSObject):
                    el.proto = proto
                    cb = el.get("connectedCallback")
                    if isinstance(cb, JSFunction):
                        guarded(cb, el)
            return UNDEF
        ce.define("define", fn(define, "define", 2))
        ce.define("get", fn(lambda F, t, name=UNDEF, *a: w.ce_defs.get(s(name).lower(), UNDEF), "get", 1))

        def get_name(F, t, c=UNDEF, *a):
            for k, v in w.ce_defs.items():
                if v is c:
                    return k
            return None
        ce.define("getName", fn(get_name, "getName", 1))

        def when(F, t, name=UNDEF, *a):
            name = s(name).lower()
            if name in w.ce_defs:
                return resolved(w.ce_defs[name])
            p = pending()
            from js.interp import resolve_promise

            def res(F2, t2, v=UNDEF, *a2):
                resolve_promise(p, v)
                return UNDEF
            w.ce_waits.setdefault(name, []).append(fn(res, "", 1))
            return p
        ce.define("whenDefined", fn(when, "whenDefined", 1))
        ce.define("upgrade", f0())
        return ce

    # ---- what the browser calls ----
    def load(self, root):
        """The page's tree (the browser's html root) becomes `document`. Returns {id(html node): node}."""
        record = {}
        el = nodes.from_html(root, record)
        el.parent = self.doc
        self.doc.kids.append(el)
        self.doc.put("activeElement", self.body())
        self.dirty = False
        return record

    def expose_ids(self):
        """Elements with an id are also global variables (window.menu, or just menu), as in browsers."""
        g = self.g
        for el in select.descendants(self.doc):
            i = el.attrs.get("id")
            if not i or i in self.exposed or not _ident(i) or i in g.p:
                continue
            self.exposed.add(i)
            if R.lex.get(i, MISSING) is not MISSING:
                continue
            g.p[i] = _id_slot(g, self.doc, i)
            g.ks.append(i)

    def before(self, el):
        self.expose_ids()
        self.doc.put("currentScript", el)

    def after(self):
        self.doc.put("currentScript", None)

    def ready(self):
        doc = self.doc
        for sc in select.descendants(doc):
            if sc.tag == "script":
                sc.ran = True                 # the browser ran those already
        doc.put("readyState", "interactive")
        dispatch(doc, make_event("Event", "readystatechange"))
        dispatch(doc, make_event("Event", "DOMContentLoaded", obj("bubbles", True)))
        doc.put("readyState", "complete")
        dispatch(doc, make_event("Event", "readystatechange"))
        dispatch(self.g, make_event("Event", "load"))
        dispatch(self.g, make_event("PageTransitionEvent", "pageshow"))

    def tick(self):
        return web.tick()

    def pending_timers(self):
        return len(self.timers) + len(self.rafs)

    def dump(self, html):
        """The tree back to the browser: a new html root and {id(html node): node}."""
        record = {}
        root = self.document_element()
        self.dirty = False
        if root is None:
            return None, record
        holder = html.Node("document")
        _dump(root, holder, html.Node, record)
        return holder.children[0], record

    def event(self, el, kind, extra=None):
        """The user did something: events for it; whether the page let the default happen."""
        x = to_js(extra or {})
        bubbles_cancel = (("bubbles", True), ("cancelable", True))
        if kind in ("click", "mousedown", "mouseup", "dblclick", "contextmenu", "auxclick"):
            init = obj("bubbles", True, "cancelable", True, "button", 0)
            name = "MouseEvent"
        elif kind in ("keydown", "keyup", "keypress"):
            init = obj("bubbles", True, "cancelable", True)
            name = "KeyboardEvent"
        elif kind in ("input", "change"):
            init = obj("bubbles", True)
            name = "InputEvent"
        elif kind == "submit":
            init = obj("bubbles", True, "cancelable", True)
            name = "SubmitEvent"
        else:
            init = obj(*[v for kv in bubbles_cancel for v in kv])
            name = "Event"
        if kind not in ("input", "change"):
            for k in rt.own_enum_keys(x):
                init.put(k, x.get(k))
        ev = make_event(name, kind, init)
        ev.put("isTrusted", True)
        if kind == "click":
            n = el
            while n is not None:
                if n.nt == 1 and select.matches(n, "a,button,input,select,textarea,[tabindex]"):
                    self.doc.put("activeElement", n)
                    break
                n = n.parent
            # pointer events come before the click, as in browsers
            for k in ("pointerdown", "mousedown", "pointerup", "mouseup"):
                dispatch(el, make_event("PointerEvent" if k[0] == "p" else "MouseEvent", k,
                                        obj("bubbles", True, "cancelable", True, "button", 0)))
        ok = dispatch(el, ev)
        if ok and kind == "click":
            if el.tag == "input" and el.attrs.get("type", "").lower() in ("checkbox", "radio"):
                radio = el.attrs.get("type", "").lower() == "radio"
                nodes._set_checked(el, True if radio else not nodes.is_checked(el))
                dispatch(el, make_event("InputEvent", "input", obj("bubbles", True)))
                dispatch(el, make_event("Event", "change", obj("bubbles", True)))
            label = nodes._closest(el, "label") if el.nt == 1 else None
            if label is not None:
                ctl = nodes._control(label)
                if ctl is not None and ctl is not el:
                    nodes._click(ctl)
        return ok

    def set_value(self, el, value):
        el.val = s(value)
        dispatch(el, make_event("InputEvent", "input", obj("bubbles", True, "inputType", "insertText")))
        dispatch(el, make_event("Event", "change", obj("bubbles", True)))

    def resize(self, width, height):
        rt.define_value(self.g, "innerWidth", width)
        rt.define_value(self.g, "innerHeight", height)
        dispatch(self.g, make_event("UIEvent", "resize"))

    def stats(self):
        return {"elements": len(select.descendants(self.doc)), "timers": len(self.timers),
                "frames": len(self.rafs), "observers": len(self.observers),
                "records": sum(len(o.records) for o in self.observers), "selectors": len(select._cache)}

    def close(self):
        self.timers = {}
        self.rafs = []
        self.observers = []
        if S.w is self:
            S.w = None


def _id_slot(g, doc, i):
    def getter(F, t, *a):
        return nodes._gid(doc, i)

    def setter(F, t, v=UNDEF, *a):
        g.p[i] = v
        return UNDEF
    return Slot(acc=True, get=fn(getter, i), set=fn(setter, i, 1), e=False)


def _dump(n, parent, Node, record, depth=0):
    if depth >= _MAX_DEPTH:
        # nested deeper than the browser's tree goes (see html.MAX_DEPTH): just the text
        t = []
        nodes._text_into(n, t)
        if t:
            parent.children.append(Node(None, None, parent, "".join(t)))
        return
    a = dict(n.attrs)
    if n.val is not None:
        a["value"] = n.val
    if n.chk is not None:
        if n.chk:
            a["checked"] = ""
        else:
            a.pop("checked", None)
    h = Node(n.tag, a, parent)
    parent.children.append(h)
    record[id(h)] = n
    n.hn = h
    kids = n.kids
    if n.shadow is not None:
        kids = n.shadow.kids + kids
    for c in kids:
        if c.nt == 3:
            if c.data:
                h.children.append(Node(None, None, h, c.data))
        elif c.nt == 1:
            _dump(c, h, Node, record, depth + 1)


# ---- small pieces of the window ----

def _with_events(o):
    for k in ("addEventListener", "removeEventListener"):
        o.define(k, f0())
    o.define("dispatchEvent", f0(True))
    o.define("onchange", None)
    return o


def _logger(w, level):
    def log(F, t, *args):
        parts = []
        for x in args:
            if type(x) is str:
                parts.append(x)
                continue
            try:
                if isinstance(x, JSObject) and not isinstance(x, JSFunction):
                    if x.get("stack") is not UNDEF and x.get("message") is not UNDEF:
                        parts.append(to_str(x))
                        continue
                    from js import builtins
                    r = builtins.json_stringify(None, None, x)
                    parts.append(to_str(x) if r is UNDEF else r)
                else:
                    parts.append(to_str(x))
            except Exception:
                parts.append("[object]")
        w.host.log_line(level, " ".join(parts))
        return UNDEF
    return log


def _post_message(F, this, data=UNDEF, *a):
    w = S.w

    def deliver():
        dispatch(w.g, make_event("MessageEvent", "message", obj("data", data)))
    web.add_timer(deliver, 0)
    return UNDEF


def _queue_microtask(F, this, f=UNDEF, *a):
    if not isinstance(f, JSFunction):
        throw_type("Failed to execute 'queueMicrotask': parameter 1 is not of type 'Function'.")
    microtask(lambda: guarded(f, UNDEF))
    return UNDEF


def _structured_clone(F, this, v=UNDEF, *a):
    return _clone(v, {})


def _clone(v, memo):
    if not isinstance(v, JSObject):
        return v
    if isinstance(v, JSFunction):
        raise rt.JSThrow(dom_error("DataCloneError", "function could not be cloned."))
    k = id(v)
    if k in memo:
        return memo[k]
    if type(v) is JSArray:
        out = JSArray([])
        memo[k] = out
        out.a = [_clone(x, memo) for x in v.a]
        return out
    if v.cls == "Date":
        out = JSObject(v.proto, "Date")
        out.x = v.x
        return out
    if v.cls in ("Map", "Set"):
        from js import builtins
        out = rt.construct(v.get("constructor"), [])
        memo[k] = out
        for item in rt.iterate(v):
            if v.cls == "Map":
                pair = rt.spread(item)
                rt.callm(out, "set", _clone(pair[0], memo), _clone(pair[1], memo))
            else:
                rt.callm(out, "add", _clone(item, memo))
        return out
    out = JSObject(rt.OBJECT_PROTO)
    memo[k] = out
    for key in rt.own_enum_keys(v):
        rt.define_value(out, key, _clone(v.get(key), memo))
    return out


def _match_media(F, this, q=UNDEF, *a):
    q = s(q)
    m = obj("media", q, "matches", bool(S.w.host.media(q)), "onchange", None)
    for k in ("addListener", "removeListener", "addEventListener", "removeEventListener"):
        m.define(k, f0())
    m.define("dispatchEvent", f0(True))
    return m


def _crypto():
    import random

    def grv(F, t, a=UNDEF, *x):
        if isinstance(a, JSObject):
            n = int(rt.to_int(a.get("length")))
            for i in range(n):
                a.put(str(i), random.getrandbits(32))
        return a

    def uuid(F, t, *x):
        h = "%08x%08x%08x%08x" % tuple(random.getrandbits(32) for _ in range(4))
        return "%s-%s-4%s-%x%s-%s" % (h[:8], h[8:12], h[13:16], 8 + random.getrandbits(2), h[17:20], h[20:32])
    c = obj("subtle", obj())
    c.define("getRandomValues", fn(grv, "getRandomValues", 1))
    c.define("randomUUID", fn(uuid, "randomUUID"))
    return c


def _css():
    def esc(F, t, v=UNDEF, *a):
        out = []
        for ch in s(v):
            out.append(ch if ch.isalpha() or ch.isdigit() or ch in "-_" or ord(ch) > 127 else "\\" + ch)
        return "".join(out)
    c = obj()
    c.define("supports", f0(False))
    c.define("escape", fn(esc, "escape", 1))
    return c


def _image_ctor():
    def code(F, this, w=UNDEF, h=UNDEF, *a):
        rt.take_newtarget()
        i = nodes.make_element("img")
        if w is not UNDEF:
            nodes.set_attr(i, "width", s(w))
        if h is not UNDEF:
            nodes.set_attr(i, "height", s(h))
        return i
    from js.interp import native_fn
    f = native_fn(code, "Image", 2, True)
    f.p["prototype"] = Slot(S.w.protos["HTMLImageElement"], e=False, w=False, c=False)
    f.ks.append("prototype")
    return f


def _option_ctor():
    def code(F, this, text=UNDEF, value=UNDEF, d=UNDEF, sel=UNDEF, *a):
        rt.take_newtarget()
        o = nodes.make_element("option")
        if text is not UNDEF:
            nodes.set_text(o, s(text))
        if value is not UNDEF:
            nodes.set_attr(o, "value", s(value))
        if truthy(sel):
            nodes._set_selected(o, True)
        return o
    from js.interp import native_fn
    f = native_fn(code, "Option", 4, True)
    f.p["prototype"] = Slot(S.w.protos["HTMLOptionElement"], e=False, w=False, c=False)
    f.ks.append("prototype")
    return f


def _idb_open(F, this, *a):
    r = JSObject(S.w.protos["EventTarget"])
    for k in ("result", "error", "onsuccess", "onerror", "onupgradeneeded", "onblocked"):
        r.define(k, None)
    r.define("readyState", "pending")

    def fail():
        r.put("error", dom_error("NotSupportedError", "IndexedDB is not available"))
        r.put("readyState", "done")
        dispatch(r, make_event("Event", "error"))
    web.add_timer(fail, 0)
    return r


# ---- Window, Location, History: classes for the global object, location and history ----

WindowClass = cls("Window", "EventTarget")


def _loc_host(o):
    port = o.get("port")
    return s(o.get("hostname")) + (":" + s(port) if port else "")


def _loc_origin(o):
    p = s(o.get("protocol"))
    if p in ("about:", "data:", "file:"):
        return "null" if p != "file:" else "file://"
    return p + "//" + _loc_host(o)


def _loc_href(o):
    p = s(o.get("protocol"))
    if p == "about:":
        return "about:" + s(o.get("pathname"))
    return p + "//" + _loc_host(o) + s(o.get("pathname")) + s(o.get("search")) + s(o.get("hash"))


def _navigate(o, v):
    w = S.w
    url = w.resolve(s(v))
    if url.startswith("javascript:"):
        return
    cur = w.href()
    if url.split("#")[0] == cur.split("#")[0] and "#" in url:
        old = cur
        w._set_location(url)
        w.host.url_changed(url)
        dispatch(w.g, make_event("HashChangeEvent", "hashchange", obj("oldURL", old, "newURL", url)))
        return
    w.host.navigate(url)


Location = cls("Location")
Location.acc("href", _loc_href, _navigate)
Location.acc("host", _loc_host)
Location.acc("origin", _loc_origin)
Location.m("assign", 1)(lambda o, u=UNDEF, *a: _navigate(o, u) or UNDEF)
Location.m("replace", 1)(lambda o, u=UNDEF, *a: _navigate(o, u) or UNDEF)
Location.m("reload")(lambda o, *a: S.w.host.navigate(_loc_href(o)) or UNDEF)
Location.m("toString")(lambda o, *a: _loc_href(o))
Location.acc("ancestorOrigins", lambda o: JSArray([]))

History = cls("History")
History.acc("length", lambda h: h.x or 1)


def _push(h, state=UNDEF, title=UNDEF, url=UNDEF, *a):
    w = S.w
    h.put("state", None if state is UNDEF else state)
    if url is not UNDEF and url is not None:
        u = w.resolve(s(url))
        w._set_location(u)
        w.host.url_changed(u)
    return UNDEF


@History.m("pushState", 3)
def _push_state(h, *a):
    h.x = (h.x or 1) + 1
    return _push(h, *a)


History.m("replaceState", 3)(_push)
for _k in ("back", "forward", "go"):
    History.m(_k)(lambda h, *a: UNDEF)
