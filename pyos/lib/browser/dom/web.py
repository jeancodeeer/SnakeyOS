# What pages use besides the tree: timers, fetch and XMLHttpRequest,
# URL, text encoding, base64, Blob and FormData, storage, observers.
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, truthy, to_str, throw_type
from js.interp import new_promise, settle, resolve_promise, REJECTED
from browser.dom.core import (S, DNode, cls, new_this, guarded, opt, s, obj, fn, f0, resolved, rejected, report,
                              dom_error, throw_dom, to_js, kebab)
from browser.dom.events import Ev, make_event, dispatch, add_listener
from browser.dom import nodes


def now():
    """performance.now(): milliseconds since the page started."""
    from js import builtins2
    return builtins2.now_ms() - S.w.t0


# ---- timers ----

def add_timer(f, ms, args=(), every=0):
    w = S.w
    w.timer_id += 1
    tid = w.timer_id
    try:
        ms = rt.to_num(ms) if ms is not UNDEF else 0
    except rt.JSThrow:
        ms = 0
    if ms != ms or ms < 0:
        ms = 0
    if every:
        ms = max(10, ms)
    w.timers[tid] = [f, now() + ms, args, ms if every else 0]
    return tid


def _set_timeout(F, this, f=UNDEF, ms=UNDEF, *args):
    return add_timer(f, ms, args)


def _set_interval(F, this, f=UNDEF, ms=UNDEF, *args):
    return add_timer(f, ms, args, 1)


def _clear(F, this, tid=UNDEF, *a):
    w = S.w
    if type(tid) is float:
        tid = int(tid)
    w.timers.pop(tid, None)
    return UNDEF


def _raf(F, this, f=UNDEF, *a):
    w = S.w
    w.timer_id += 1
    w.rafs.append((w.timer_id, f))
    return w.timer_id


def _caf(F, this, tid=UNDEF, *a):
    w = S.w
    w.rafs = [r for r in w.rafs if r[0] != tid]
    return UNDEF


def _idle(F, this, f=UNDEF, *a):
    def run(f=f):
        if isinstance(f, JSFunction):
            dl = obj("didTimeout", False)
            dl.define("timeRemaining", f0(10))
            guarded(f, UNDEF, dl)
    return add_timer(run, 1)


def run_timer(t):
    f, args = t[0], t[2]
    if isinstance(f, JSFunction):
        guarded(f, UNDEF, *args)
    elif isinstance(f, JSObject):
        pass
    elif callable(f):
        try:
            f()
        except rt.JSThrow as e:
            report(e)
    elif f is not UNDEF and f is not None:
        try:
            import js
            js.run_script(s(f), "timer")
        except rt.JSThrow as e:
            report(e)


def tick(limit=200):
    """Due timers and animation frames (the browser calls this several times a second)."""
    w = S.w
    t = now()
    due = [(v[1], k) for k, v in w.timers.items() if v[1] <= t]
    ran = 0
    if due:
        due.sort()
        for _, k in due:
            v = w.timers.get(k)
            if v is None:
                continue
            if v[3]:
                v[1] = t + v[3]
            else:
                del w.timers[k]
            run_timer(v)
            ran += 1
            if ran >= limit:
                break
    if w.rafs:
        lst = w.rafs
        w.rafs = []
        for _, f in lst:
            if isinstance(f, JSFunction):
                guarded(f, UNDEF, t)
    return ran


# ---- Headers, Request, Response ----

class Hdrs(JSObject):
    h = None

    def __init__(self, proto):
        JSObject.__init__(self, proto)
        self.h = {}


def _fill_headers(hd, init):
    if isinstance(init, Hdrs):
        hd.h.update(init.h)
    elif type(init) is JSArray:
        for pair in init.a:
            if isinstance(pair, JSArray) and len(pair.a) >= 2:
                _h_append(hd, pair.a[0], pair.a[1])
    elif isinstance(init, JSObject):
        for k in rt.own_enum_keys(init):
            _h_append(hd, k, init.get(k))


def make_headers(init=UNDEF):
    hd = Hdrs(S.w.protos["Headers"])
    _fill_headers(hd, init)
    return hd


def _headers_ctor(F, this, init=UNDEF, *a):
    hd = Hdrs(new_this("Headers"))
    _fill_headers(hd, init)
    return hd


Headers = cls("Headers", ctor=_headers_ctor, guard=Hdrs)


@Headers.m("append", 2)
def _h_append(hd, k=UNDEF, v=UNDEF, *a):
    k = s(k).lower()
    v = s(v)
    hd.h[k] = hd.h[k] + ", " + v if k in hd.h else v
    return UNDEF


@Headers.m("set", 2)
def _h_set(hd, k=UNDEF, v=UNDEF, *a):
    hd.h[s(k).lower()] = s(v)
    return UNDEF


@Headers.m("get", 1)
def _h_get(hd, k=UNDEF, *a):
    return hd.h.get(s(k).lower(), None)


Headers.m("has", 1)(lambda hd, k=UNDEF, *a: s(k).lower() in hd.h)


@Headers.m("delete", 1)
def _h_del(hd, k=UNDEF, *a):
    hd.h.pop(s(k).lower(), None)
    return UNDEF


@Headers.m("forEach", 1)
def _h_each(hd, f=UNDEF, this=UNDEF, *a):
    for k, v in list(hd.h.items()):
        rt.call(f, this, v, k, hd)
    return UNDEF


def _values_iter(items):
    from js import builtins
    return builtins.py_iterator(iter(items))


Headers.m("entries")(lambda hd, *a: _values_iter([JSArray([k, v]) for k, v in sorted(hd.h.items())]))
Headers.m("keys")(lambda hd, *a: _values_iter(sorted(hd.h)))
Headers.m("values")(lambda hd, *a: _values_iter([v for k, v in sorted(hd.h.items())]))
Headers.m(rt.SYM_ITERATOR)(lambda hd, *a: _values_iter([JSArray([k, v]) for k, v in sorted(hd.h.items())]))
Headers.m("getSetCookie")(lambda hd, *a: JSArray([]))


class Resp(JSObject):
    body = ""

    def __init__(self, proto):
        JSObject.__init__(self, proto)


def make_response(body, status=200, headers=UNDEF, url="", proto=None, status_text=""):
    r = Resp(proto or S.w.protos["Response"])
    r.body = body
    r.define("status", status)
    r.define("statusText", status_text)
    r.define("headers", make_headers(headers))
    r.define("url", url)
    r.define("redirected", False)
    r.define("type", "basic")
    r.define("bodyUsed", False)
    return r


def body_text(b):
    """A request body as text."""
    if b is None or b is UNDEF:
        return None
    if type(b) is str:
        return b
    if isinstance(b, USP):
        return usp_string(b)
    if isinstance(b, FD):
        return "&".join(_enc(s(k)) + "=" + _enc(s(v) if type(v) is str else _part_text(v)) for k, v in b.entries)
    if isinstance(b, BlobObj):
        return b.text
    data = bytes_of(b)
    if data is not None:
        return _decode(data)
    return s(b)


def _resp_ctor(F, this, body=UNDEF, init=UNDEF, *a):
    st = opt(init, "status")
    return make_response("" if body is UNDEF or body is None else body_text(body),
                         200 if st is UNDEF else st, opt(init, "headers"), "", new_this("Response"),
                         s(opt(init, "statusText", "")) if opt(init, "statusText") is not UNDEF else "")


Response = cls("Response", ctor=_resp_ctor, n=2, guard=Resp)


def _ok(r):
    st = r.get("status")
    return type(st) in (int, float) and 200 <= st < 300


Response.acc("ok", _ok)
Response.acc("body", lambda r: None)


def _used(r):
    r.put("bodyUsed", True)
    return r.body


Response.m("text")(lambda r, *a: resolved(_used(r)))


def parse_json(text):
    """JSON text -> a JavaScript value: Python's own parser first (much faster), the engine's for the rest."""
    import json
    try:
        return to_js(json.loads(text))
    except Exception:
        from js import builtins
        return builtins.json_parse(None, None, text)


@Response.m("json")
def _r_json(r, *a):
    try:
        return resolved(parse_json(_used(r)))
    except rt.JSThrow as e:
        return rejected(e.value)


Response.m("arrayBuffer")(lambda r, *a: resolved(_buffer(_used(r).encode())))
Response.m("bytes")(lambda r, *a: resolved(_uint8(_used(r).encode())))


@Response.m("blob")
def _r_blob(r, *a):
    hd = r.get("headers")
    t = hd.h.get("content-type", "") if isinstance(hd, Hdrs) else ""
    return resolved(make_blob(_used(r), t))


@Response.m("clone")
def _r_clone(r, *a):
    hd = r.get("headers")
    return make_response(r.body, r.get("status"), hd, r.get("url"), r.proto)


Response.m("json", 2, static=True)(
    lambda this, data=UNDEF, init=UNDEF, *a: make_response(_stringify(data), 200 if opt(init, "status") is UNDEF
                                                          else opt(init, "status"), opt(init, "headers")))
Response.m("error", 0, static=True)(lambda this, *a: make_response("", 0))
Response.m("redirect", 2, static=True)(lambda this, u=UNDEF, *a: make_response("", 302, UNDEF, s(u)))


def _stringify(v):
    from js import builtins
    r = builtins.json_stringify(None, None, v)
    return "" if r is UNDEF else r


def _req_ctor(F, this, url=UNDEF, init=UNDEF, *a):
    o = JSObject(new_this("Request"))
    if isinstance(url, JSObject) and not isinstance(url, URLObj) and url.get("url") is not UNDEF \
            and url.get("method") is not UNDEF:
        src = url
        url = src.get("url")
        merged = obj("method", src.get("method"), "headers", src.get("headers"), "body", src.get("body"),
                     "signal", src.get("signal"))
        if isinstance(init, JSObject):
            for k in rt.own_enum_keys(init):
                merged.put(k, init.get(k))
        init = merged
    o.define("url", S.w.resolve(s(url)))
    m = opt(init, "method")
    o.define("method", "GET" if m is UNDEF or m is None else s(m).upper())
    o.define("headers", make_headers(opt(init, "headers")))
    b = opt(init, "body")
    o.define("body", None if b is UNDEF else b)
    sig = opt(init, "signal")
    o.define("signal", None if sig is UNDEF else sig)
    for k, v in (("credentials", "same-origin"), ("mode", "cors"), ("cache", "default"), ("redirect", "follow"),
                 ("referrer", "about:client"), ("integrity", ""), ("keepalive", False)):
        o.define(k, v)
    return o


Request = cls("Request", ctor=_req_ctor, n=2)
Request.m("clone")(lambda r, *a: _req_ctor_plain(r))
Request.m("text")(lambda r, *a: resolved(body_text(r.get("body")) or ""))
Request.m("json")(lambda r, *a: resolved(parse_json(body_text(r.get("body")) or "null")))


def _req_ctor_plain(r):
    from js.rt import R
    R.newtarget = S.w.ctors["Request"]
    return _req_ctor(None, MISSING, r)


def _fetch(F, this, inp=UNDEF, init=UNDEF, *a):
    w = S.w
    req = _req_ctor_plain(inp) if init is UNDEF else _req_ctor_with(inp, init)
    p = new_promise()
    sig = req.get("signal")
    if isinstance(sig, JSObject) and truthy(sig.get("aborted")):
        settle(p, REJECTED, dom_error("AbortError", "The operation was aborted."))
        return p

    def go():
        if isinstance(sig, JSObject) and truthy(sig.get("aborted")):
            settle(p, REJECTED, dom_error("AbortError", "The operation was aborted."))
            return
        hd = req.get("headers")
        r = w.host.fetch(req.get("url"), req.get("method"), hd.h if isinstance(hd, Hdrs) else {},
                         body_text(req.get("body")))
        if not r or r.get("error"):
            settle(p, REJECTED, rt.make_error("TypeError", "Failed to fetch: " + (r.get("error") if r else
                                                                                   req.get("url"))))
            return
        resolve_promise(p, make_response(r["body"], r["status"], to_js(r["headers"]), r["url"]))
    add_timer(go, 0)
    return p


def _req_ctor_with(inp, init):
    from js.rt import R
    R.newtarget = S.w.ctors["Request"]
    return _req_ctor(None, MISSING, inp, init)


# ---- XMLHttpRequest ----

class XHR(JSObject):
    m = "GET"
    u = ""
    h = None
    rh = None
    aborted = False

    def __init__(self, proto):
        JSObject.__init__(self, proto)


def _xhr_ctor(F, this, *a):
    x = XHR(new_this("XMLHttpRequest"))
    x.h = {}
    for k, v in (("readyState", 0), ("status", 0), ("statusText", ""), ("responseText", ""), ("response", ""),
                 ("responseType", ""), ("responseURL", ""), ("responseXML", None), ("timeout", 0),
                 ("withCredentials", False)):
        x.define(k, v)
    x.define("upload", JSObject(S.w.protos["EventTarget"]))
    return x


XMLHttpRequest = cls("XMLHttpRequest", "EventTarget", _xhr_ctor, guard=XHR)
for _i, _k in enumerate(("UNSENT", "OPENED", "HEADERS_RECEIVED", "LOADING", "DONE")):
    XMLHttpRequest.const(_k, _i)
    XMLHttpRequest.const(_k, _i, static=False)


@XMLHttpRequest.m("open", 3)
def _x_open(x, method=UNDEF, url=UNDEF, *a):
    x.m = s(method).upper()
    x.u = S.w.resolve(s(url))
    x.aborted = False
    x.put("readyState", 1)
    return UNDEF


@XMLHttpRequest.m("setRequestHeader", 2)
def _x_srh(x, k=UNDEF, v=UNDEF, *a):
    x.h[s(k).lower()] = s(v)
    return UNDEF


@XMLHttpRequest.m("getResponseHeader", 1)
def _x_grh(x, k=UNDEF, *a):
    return x.rh.get(s(k).lower(), None) if x.rh else None


@XMLHttpRequest.m("getAllResponseHeaders")
def _x_garh(x, *a):
    return "\r\n".join("%s: %s" % kv for kv in x.rh.items()) if x.rh else ""


XMLHttpRequest.m("overrideMimeType", 1)(lambda x, *a: UNDEF)


@XMLHttpRequest.m("abort")
def _x_abort(x, *a):
    x.aborted = True
    return UNDEF


@XMLHttpRequest.m("send", 1)
def _x_send(x, body=UNDEF, *a):
    w = S.w
    text = body_text(body)

    def go():
        if x.aborted:
            return
        r = w.host.fetch(x.u, x.m, x.h, text)
        if not r or r.get("error"):
            x.put("readyState", 4)
            dispatch(x, make_event("ProgressEvent", "error"))
            dispatch(x, make_event("ProgressEvent", "loadend"))
            return
        x.rh = r.get("headers") or {}
        x.put("status", r["status"])
        x.put("statusText", "OK" if r["status"] == 200 else "")
        x.put("responseURL", r["url"])
        x.put("responseText", r["body"])
        rtype = x.get("responseType")
        if rtype == "json":
            try:
                resp = parse_json(r["body"])
            except rt.JSThrow:
                resp = None
        elif rtype == "arraybuffer":
            resp = _buffer(r["body"].encode())
        elif rtype == "blob":
            resp = make_blob(r["body"], x.rh.get("content-type", ""))
        elif rtype == "document":
            resp = parse_document(r["body"])
        else:
            resp = r["body"]
        x.put("response", resp)
        x.put("readyState", 4)
        dispatch(x, make_event("Event", "readystatechange"))
        dispatch(x, make_event("ProgressEvent", "load"))
        dispatch(x, make_event("ProgressEvent", "loadend"))
    add_timer(go, 0)
    return UNDEF


# ---- AbortController, DOMException, WebSocket ----

def _signal(proto=None):
    sg = JSObject(proto or S.w.protos["AbortSignal"])
    sg.define("aborted", False)
    sg.define("reason", UNDEF)
    sg.define("onabort", None)
    return sg


def abort(sg, reason=UNDEF):
    if truthy(sg.get("aborted")):
        return
    sg.put("aborted", True)
    sg.put("reason", dom_error("AbortError", "signal is aborted without reason") if reason is UNDEF else reason)
    dispatch(sg, make_event("Event", "abort"))


AbortSignal = cls("AbortSignal", "EventTarget", lambda F, this, *a: _signal(new_this("AbortSignal")))


@AbortSignal.m("throwIfAborted")
def _tia(sg, *a):
    if truthy(sg.get("aborted")):
        raise rt.JSThrow(sg.get("reason"))
    return UNDEF


@AbortSignal.m("timeout", 1, static=True)
def _as_timeout(this, ms=UNDEF, *a):
    sg = _signal()
    add_timer(lambda: abort(sg, dom_error("TimeoutError", "signal timed out")), ms)
    return sg


@AbortSignal.m("abort", 1, static=True)
def _as_abort(this, reason=UNDEF, *a):
    sg = _signal()
    abort(sg, reason)
    return sg


@AbortSignal.m("any", 1, static=True)
def _as_any(this, lst=UNDEF, *a):
    sg = _signal()
    for x in rt.iterate(lst) if lst is not UNDEF else ():
        if isinstance(x, JSObject):
            add_listener(x, "abort", fn(lambda F, t, *a: abort(sg) or UNDEF))
    return sg


def _ac_ctor(F, this, *a):
    o = JSObject(new_this("AbortController"))
    o.define("signal", _signal())
    return o


AbortController = cls("AbortController", ctor=_ac_ctor)


@AbortController.m("abort", 1)
def _ac_abort(c, reason=UNDEF, *a):
    sg = c.get("signal")
    if isinstance(sg, JSObject):
        abort(sg, reason)
    return UNDEF


def _error_base():
    from js import builtins
    return rt.ERROR_PROTO, builtins.ERROR


_DOM_CODES = {"IndexSizeError": 1, "HierarchyRequestError": 3, "WrongDocumentError": 4,
              "InvalidCharacterError": 5, "NotFoundError": 8, "NotSupportedError": 9, "InvalidStateError": 11,
              "SyntaxError": 12, "InvalidAccessError": 15, "SecurityError": 18, "NetworkError": 19,
              "AbortError": 20, "QuotaExceededError": 22, "TimeoutError": 23, "DataCloneError": 25}


def _domex_ctor(F, this, msg=UNDEF, name=UNDEF, *a):
    e = JSObject(new_this("DOMException"))
    e.p["message"] = Slot("" if msg is UNDEF else s(msg), e=False)
    e.ks.append("message")
    n = "Error" if name is UNDEF else s(name)
    e.p["name"] = Slot(n, e=False)
    e.ks.append("name")
    e.p["code"] = Slot(_DOM_CODES.get(n, 0), e=False)
    e.ks.append("code")
    e.p["stack"] = Slot("", e=False)
    e.ks.append("stack")
    return e


DOMException = cls("DOMException", ctor=_domex_ctor, n=2, base=_error_base)


def _ws_ctor(F, this, url=UNDEF, *a):
    o = JSObject(new_this("WebSocket"))
    o.define("url", s(url))
    o.define("readyState", 3)
    o.define("protocol", "")
    o.define("bufferedAmount", 0)
    o.define("binaryType", "blob")

    def fail():
        dispatch(o, make_event("Event", "error"))
        dispatch(o, make_event("Event", "close"))
    add_timer(fail, 0)
    return o


WebSocket = cls("WebSocket", "EventTarget", _ws_ctor, 1)
WebSocket.m("send")(lambda o, *a: UNDEF)
WebSocket.m("close")(lambda o, *a: UNDEF)
for _i, _k in enumerate(("CONNECTING", "OPEN", "CLOSING", "CLOSED")):
    WebSocket.const(_k, _i)
EventSource = cls("EventSource", "WebSocket", _ws_ctor, 1)


# ---- URL ----

def url_parts(url, base=None):
    """URL text -> its parts, or None when it is not a URL."""
    from urllib.parse import urlsplit, urljoin
    try:
        if base:
            url = urljoin(base, url)
        u = urlsplit(url)
    except Exception:
        return None
    if not u.scheme or (u.scheme in ("http", "https") and not u.netloc):
        return None
    host = u.netloc.rsplit("@", 1)[-1]
    if host.startswith("["):
        hostname, port = host, ""
    else:
        hostname, _, port = host.partition(":")
    path = u.path or ("/" if u.scheme in ("http", "https", "file") else "")
    return {"protocol": u.scheme + ":", "hostname": hostname.lower(), "port": port, "pathname": path,
            "search": ("?" + u.query) if u.query else "", "hash": ("#" + u.fragment) if u.fragment else "",
            "username": "", "password": ""}


class URLObj(JSObject):
    sp = None

    def __init__(self, proto):
        JSObject.__init__(self, proto)


def _url_fill(o, parts):
    for k, v in parts.items():
        o.put(k, v)


def _url_ctor(F, this, url=UNDEF, base=UNDEF, *a):
    o = URLObj(new_this("URL"))
    b = None
    if base is not UNDEF:
        b = _href(base) if isinstance(base, URLObj) else s(base)
    parts = url_parts(_href(url) if isinstance(url, URLObj) else s(url), b)
    if parts is None:
        throw_type("Failed to construct 'URL': Invalid URL")
    for k, v in parts.items():
        o.define(k, v)
    return o


def _host(o):
    port = o.get("port")
    return s(o.get("hostname")) + (":" + s(port) if port else "")


def _href(o):
    user = o.get("username")
    return s(o.get("protocol")) + "//" + (s(user) + "@" if user else "") + _host(o) + s(o.get("pathname")) + \
        s(o.get("search")) + s(o.get("hash"))


def _set_href(o, v):
    parts = url_parts(s(v))
    if parts is None:
        throw_type("Invalid URL")
    _url_fill(o, parts)
    o.sp = None


URL = cls("URL", ctor=_url_ctor, n=2, guard=URLObj)


def _search_params(o):
    if o.sp is None:
        sp = make_usp(o.get("search"))

        def changed(o=o, sp=sp):
            t = usp_string(sp)
            o.put("search", "?" + t if t else "")
        sp.changed = changed
        o.sp = sp
    return o.sp


URL.acc("searchParams", _search_params)
URL.acc("host", _host)
URL.acc("origin", lambda o: s(o.get("protocol")) + "//" + _host(o))
URL.acc("href", _href, _set_href)
URL.m("toString")(lambda o, *a: _href(o))
URL.m("toJSON")(lambda o, *a: _href(o))


@URL.m("canParse", 2, static=True)
def _can_parse(this, u=UNDEF, b=UNDEF, *a):
    return url_parts(s(u), None if b is UNDEF else s(b)) is not None


@URL.m("parse", 2, static=True)
def _url_parse(this, u=UNDEF, b=UNDEF, *a):
    from js.rt import R
    try:
        R.newtarget = S.w.ctors["URL"]
        return _url_ctor(None, MISSING, u, b)
    except rt.JSThrow:
        return None


@URL.m("createObjectURL", 1, static=True)
def _cou(this, *a):
    import random
    return "blob:pyos/%08x" % random.getrandbits(32)


URL.m("revokeObjectURL", 1, static=True)(lambda this, *a: UNDEF)


class USP(JSObject):
    pairs = None
    changed = None

    def __init__(self, proto):
        JSObject.__init__(self, proto)
        self.pairs = []


def _form_decode(t):
    from js import builtins
    t = t.replace("+", " ")
    try:
        return builtins._decode(t, "")
    except rt.JSThrow:
        return t


def make_usp(init=UNDEF, proto=None):
    o = USP(proto or S.w.protos["URLSearchParams"])
    if isinstance(init, USP):
        o.pairs = [list(p) for p in init.pairs]
    elif type(init) is str:
        q = init[1:] if init[:1] == "?" else init
        for part in q.split("&"):
            if part:
                k, eq, v = part.partition("=")
                o.pairs.append([_form_decode(k), _form_decode(v)])
    elif isinstance(init, JSObject):
        if isinstance(init.get(rt.SYM_ITERATOR), JSFunction):
            for pair in rt.iterate(init):
                lst = rt.spread(pair)
                if len(lst) == 2:
                    o.pairs.append([s(lst[0]), s(lst[1])])
        else:
            for k in rt.own_enum_keys(init):
                o.pairs.append([k, s(init.get(k))])
    elif init is not UNDEF and init is not None:
        return make_usp(s(init), proto)
    return o


def _enc(t):
    from js import builtins
    return builtins._encode(t, builtins._URI_UNESCAPED).replace("%20", "+")


def usp_string(o):
    return "&".join(_enc(k) + "=" + _enc(v) for k, v in o.pairs)


URLSearchParams = cls("URLSearchParams", ctor=lambda F, this, init=UNDEF, *a:
                      make_usp(init, new_this("URLSearchParams")), guard=USP)


def _usp_changed(o):
    if o.changed is not None:
        o.changed()


@URLSearchParams.m("append", 2)
def _usp_append(o, k=UNDEF, v=UNDEF, *a):
    o.pairs.append([s(k), s(v)])
    _usp_changed(o)
    return UNDEF


@URLSearchParams.m("set", 2)
def _usp_set(o, k=UNDEF, v=UNDEF, *a):
    k, v = s(k), s(v)
    out, done = [], False
    for p in o.pairs:
        if p[0] == k:
            if not done:
                out.append([k, v])
                done = True
        else:
            out.append(p)
    if not done:
        out.append([k, v])
    o.pairs = out
    _usp_changed(o)
    return UNDEF


@URLSearchParams.m("get", 1)
def _usp_get(o, k=UNDEF, *a):
    k = s(k)
    for p in o.pairs:
        if p[0] == k:
            return p[1]
    return None


URLSearchParams.m("getAll", 1)(lambda o, k=UNDEF, *a: JSArray([p[1] for p in o.pairs if p[0] == s(k)]))


@URLSearchParams.m("has", 2)
def _usp_has(o, k=UNDEF, v=UNDEF, *a):
    k = s(k)
    for p in o.pairs:
        if p[0] == k and (v is UNDEF or p[1] == s(v)):
            return True
    return False


@URLSearchParams.m("delete", 2)
def _usp_del(o, k=UNDEF, v=UNDEF, *a):
    k = s(k)
    o.pairs = [p for p in o.pairs if not (p[0] == k and (v is UNDEF or p[1] == s(v)))]
    _usp_changed(o)
    return UNDEF


@URLSearchParams.m("sort")
def _usp_sort(o, *a):
    o.pairs.sort(key=lambda p: p[0])
    _usp_changed(o)
    return UNDEF


@URLSearchParams.m("forEach", 1)
def _usp_each(o, f=UNDEF, this=UNDEF, *a):
    for k, v in list(o.pairs):
        rt.call(f, this, v, k, o)
    return UNDEF


URLSearchParams.m("entries")(lambda o, *a: _values_iter([JSArray([k, v]) for k, v in o.pairs]))
URLSearchParams.m(rt.SYM_ITERATOR)(lambda o, *a: _values_iter([JSArray([k, v]) for k, v in o.pairs]))
URLSearchParams.m("keys")(lambda o, *a: _values_iter([k for k, v in o.pairs]))
URLSearchParams.m("values")(lambda o, *a: _values_iter([v for k, v in o.pairs]))
URLSearchParams.m("toString")(lambda o, *a: usp_string(o))
URLSearchParams.acc("size", lambda o: len(o.pairs))


# ---- bytes and text ----

def _buffer(data):
    from js import builtins2
    return builtins2.new_buffer(bytearray(data))


def _uint8(data):
    from js import builtins2
    return rt.construct(builtins2.TYPED_CTORS["Uint8Array"], [_buffer(data)])


def bytes_of(v):
    """The bytes of an ArrayBuffer, a typed array or a DataView; None for anything else."""
    from js import builtins2
    if isinstance(v, builtins2.TypedArray):
        return bytes(v.buf.x[v.off:v.off + v.length * v.size])
    if isinstance(v, JSObject):
        if v.cls == "ArrayBuffer" and isinstance(v.x, (bytes, bytearray)):
            return bytes(v.x)
        if v.cls == "DataView":
            buf = v.get("buffer")
            if isinstance(buf, JSObject) and isinstance(buf.x, (bytes, bytearray)):
                off = rt.to_int(v.get("byteOffset"))
                n = rt.to_int(v.get("byteLength"))
                return bytes(buf.x[int(off):int(off + n)])
    return None


def _decode(data):
    try:
        return data.decode("utf-8")
    except Exception:
        return "".join(chr(b) if b < 128 else "�" for b in data)


TextEncoder = cls("TextEncoder", ctor=lambda F, this, *a: JSObject(new_this("TextEncoder")))
TextEncoder.acc("encoding", lambda o: "utf-8")


@TextEncoder.m("encode", 1)
def _te_encode(o, t=UNDEF, *a):
    return _uint8(("" if t is UNDEF else s(t)).encode("utf-8"))


@TextEncoder.m("encodeInto", 2)
def _te_into(o, t=UNDEF, dest=UNDEF, *a):
    data = s(t).encode("utf-8")
    n = min(len(data), int(rt.to_int(dest.get("length"))) if isinstance(dest, JSObject) else 0)
    for i in range(n):
        dest.put(str(i), data[i])
    return obj("read", len(s(t)) if n == len(data) else n, "written", n)


def _td_ctor(F, this, enc=UNDEF, *a):
    o = JSObject(new_this("TextDecoder"))
    o.define("encoding", "utf-8" if enc is UNDEF else s(enc).lower())
    o.define("fatal", False)
    o.define("ignoreBOM", False)
    return o


TextDecoder = cls("TextDecoder", ctor=_td_ctor)


@TextDecoder.m("decode", 1)
def _td_decode(o, b=UNDEF, *a):
    if b is UNDEF or b is None:
        return ""
    data = bytes_of(b)
    if data is None:
        return ""
    enc = o.get("encoding")
    if enc in ("latin1", "iso-8859-1", "windows-1252", "ascii", "us-ascii"):
        return "".join(chr(x) for x in data)
    return _decode(data)


def _btoa(F, this, t=UNDEF, *a):
    import binascii
    t = s(t)
    try:
        data = bytes(ord(c) for c in t) if t else b""
        if any(ord(c) > 255 for c in t):
            raise ValueError
    except ValueError:
        throw_dom("InvalidCharacterError", "The string to be encoded contains characters outside of the Latin1 "
                                           "range.")
    return binascii.b2a_base64(data).decode().strip()


def _atob(F, this, t=UNDEF, *a):
    import binascii
    t = "".join(s(t).split())
    t = t.rstrip("=")
    t += "=" * (-len(t) % 4)
    try:
        data = binascii.a2b_base64(t)
    except Exception:
        throw_dom("InvalidCharacterError", "The string to be decoded is not correctly encoded.")
    return "".join(chr(b) for b in data)


class BlobObj(JSObject):
    text = ""

    def __init__(self, proto):
        JSObject.__init__(self, proto)


def make_blob(text, kind="", proto=None):
    b = BlobObj(proto or S.w.protos["Blob"])
    b.text = text
    b.define("type", kind)
    return b


def _part_text(p):
    if isinstance(p, BlobObj):
        return p.text
    if type(p) is str:
        return p
    data = bytes_of(p)
    if data is not None:
        return _decode(data)
    return s(p)


def _blob_ctor(F, this, parts=UNDEF, opts=UNDEF, *a):
    text = "".join(_part_text(p) for p in rt.iterate(parts)) if parts is not UNDEF else ""
    t = opt(opts, "type")
    return make_blob(text, "" if t is UNDEF else s(t), new_this("Blob"))


Blob = cls("Blob", ctor=_blob_ctor, n=2, guard=BlobObj)
Blob.acc("size", lambda b: len(b.text.encode()))
Blob.m("text")(lambda b, *a: resolved(b.text))
Blob.m("arrayBuffer")(lambda b, *a: resolved(_buffer(b.text.encode())))
Blob.m("bytes")(lambda b, *a: resolved(_uint8(b.text.encode())))


@Blob.m("slice", 3)
def _blob_slice(b, x=UNDEF, y=UNDEF, t=UNDEF, *a):
    n = len(b.text)
    i = int(rt.to_index(x, n, 0))
    j = int(rt.to_index(y, n, n))
    return make_blob(b.text[i:j], "" if t is UNDEF else s(t))


def _file_ctor(F, this, parts=UNDEF, name=UNDEF, opts=UNDEF, *a):
    text = "".join(_part_text(p) for p in rt.iterate(parts)) if parts is not UNDEF else ""
    t = opt(opts, "type")
    b = make_blob(text, "" if t is UNDEF else s(t), new_this("File"))
    b.define("name", s(name))
    from js import builtins2
    b.define("lastModified", builtins2.now_ms())
    return b


File = cls("File", "Blob", _file_ctor, 2)


class FD(JSObject):
    entries = None

    def __init__(self, proto):
        JSObject.__init__(self, proto)
        self.entries = []


def _fd_ctor(F, this, form=UNDEF, *a):
    f = FD(new_this("FormData"))
    if type(form) is DNode and form.tag == "form":
        for e in nodes.form_elements(form):
            name = e.attrs.get("name")
            if not name or "disabled" in e.attrs or e.tag == "button":
                continue
            t = e.attrs.get("type", "").lower()
            if t in ("submit", "button", "reset", "image", "file"):
                continue
            if t in ("checkbox", "radio") and not nodes.is_checked(e):
                continue
            f.entries.append([name, s(e.get("value"))])
    return f


FormData = cls("FormData", ctor=_fd_ctor, guard=FD)


@FormData.m("append", 2)
def _fd_append(f, k=UNDEF, v=UNDEF, *a):
    f.entries.append([s(k), v if isinstance(v, BlobObj) else s(v)])
    return UNDEF


@FormData.m("set", 2)
def _fd_set(f, k=UNDEF, v=UNDEF, *a):
    _fd_del(f, k)
    return _fd_append(f, k, v)


@FormData.m("get", 1)
def _fd_get(f, k=UNDEF, *a):
    k = s(k)
    for e in f.entries:
        if e[0] == k:
            return e[1]
    return None


FormData.m("getAll", 1)(lambda f, k=UNDEF, *a: JSArray([e[1] for e in f.entries if e[0] == s(k)]))
FormData.m("has", 1)(lambda f, k=UNDEF, *a: any(e[0] == s(k) for e in f.entries))


@FormData.m("delete", 1)
def _fd_del(f, k=UNDEF, *a):
    k = s(k)
    f.entries = [e for e in f.entries if e[0] != k]
    return UNDEF


@FormData.m("forEach", 1)
def _fd_each(f, fn_=UNDEF, this=UNDEF, *a):
    for k, v in list(f.entries):
        rt.call(fn_, this, v, k, f)
    return UNDEF


FormData.m("entries")(lambda f, *a: _values_iter([JSArray([k, v]) for k, v in f.entries]))
FormData.m(rt.SYM_ITERATOR)(lambda f, *a: _values_iter([JSArray([k, v]) for k, v in f.entries]))
FormData.m("keys")(lambda f, *a: _values_iter([e[0] for e in f.entries]))
FormData.m("values")(lambda f, *a: _values_iter([e[1] for e in f.entries]))


def parse_document(text):
    d = nodes.new_document()
    root = S.w.host.parse_document(s(text))
    if root is not None:
        from browser import html
        if not any(c.tag == "body" for c in root.children):
            body = html.Node("body", {}, root)
            body.children = [c for c in root.children if c.tag != "head"]
            for c in body.children:
                c.parent = body
            root.children = [c for c in root.children if c.tag == "head"] + [body]
        if not any(c.tag == "head" for c in root.children):
            root.children.insert(0, html.Node("head", {}, root))
        el = nodes.from_html(root)
        nodes.insert(d, el, None, False)
    return d


# ---- storage ----

class Store(JSObject):
    d = None
    local = False

    def __init__(self, proto, local):
        JSObject.__init__(self, proto)
        self.local = local
        self.d = {}
        if local:
            got = S.w.host.storage_load()
            if isinstance(got, dict):
                self.d = {str(k): str(v) for k, v in got.items()}

    def save(self):
        if self.local:
            S.w.host.storage_save(self.d)

    def get(self, k, recv=None):
        v = JSObject.get(self, k, recv)
        if v is UNDEF and type(k) is str:
            x = self.d.get(k)
            if x is not None:
                return x
        return v

    def own(self, k):
        v = self.p.get(k, MISSING)
        if v is MISSING and type(k) is str:
            x = self.d.get(k)
            if x is not None:
                return x
        return v

    def put(self, k, v, recv=None):
        if type(k) is str:
            self.d[k] = s(v)
            self.save()
        else:
            JSObject.put(self, k, v, recv)

    def remove(self, k):
        if type(k) is str and k in self.d:
            del self.d[k]
            self.save()
            return True
        return JSObject.remove(self, k)

    def has(self, k):
        return (type(k) is str and k in self.d) or JSObject.has(self, k)

    def own_keys(self):
        return list(self.d) + JSObject.own_keys(self)


Storage = cls("Storage", guard=Store)
Storage.acc("length", lambda st: len(st.d))


@Storage.m("key", 1)
def _st_key(st, i=UNDEF, *a):
    ks = list(st.d)
    i = rt.to_int(i)
    return ks[int(i)] if 0 <= i < len(ks) else None


Storage.m("getItem", 1)(lambda st, k=UNDEF, *a: st.d.get(s(k), None))


@Storage.m("setItem", 2)
def _st_set(st, k=UNDEF, v=UNDEF, *a):
    st.d[s(k)] = s(v)
    st.save()
    return UNDEF


@Storage.m("removeItem", 1)
def _st_remove(st, k=UNDEF, *a):
    if st.d.pop(s(k), None) is not None:
        st.save()
    return UNDEF


@Storage.m("clear")
def _st_clear(st, *a):
    st.d = {}
    st.save()
    return UNDEF


# ---- observers ----

class MO(JSObject):
    fn = None
    targets = None
    records = None

    def __init__(self, proto, f):
        JSObject.__init__(self, proto)
        self.fn = f
        self.targets = []
        self.records = []


def _mo_ctor(F, this, f=UNDEF, *a):
    if not isinstance(f, JSFunction):
        throw_type("Failed to construct 'MutationObserver': parameter 1 is not of type 'Function'.")
    return MO(new_this("MutationObserver"), f)


MutationObserver = cls("MutationObserver", ctor=_mo_ctor, n=1, guard=MO)


@MutationObserver.m("observe", 2)
def _mo_observe(o, node=UNDEF, opts=UNDEF, *a):
    if type(node) is not DNode:
        throw_type("Failed to execute 'observe' on 'MutationObserver': parameter 1 is not of type 'Node'.")
    if not isinstance(opts, JSObject):
        opts = obj()
    o.targets = [t for t in o.targets if t[0] is not node] + [(node, opts)]
    w = S.w
    if o not in w.observers:
        w.observers.append(o)
    return UNDEF


@MutationObserver.m("disconnect")
def _mo_disconnect(o, *a):
    o.targets = []
    w = S.w
    if o in w.observers:
        w.observers.remove(o)
    return UNDEF


@MutationObserver.m("takeRecords")
def _mo_take(o, *a):
    r = o.records
    o.records = []
    return JSArray(r)


def _io_ctor(F, this, f=UNDEF, opts=UNDEF, *a):
    o = JSObject(new_this("IntersectionObserver"))
    o.x = f
    root = opt(opts, "root", None)
    o.define("root", None if root is UNDEF else root)
    m = opt(opts, "rootMargin")
    o.define("rootMargin", "0px" if m is UNDEF else s(m))
    o.define("thresholds", JSArray([0]))
    return o


IntersectionObserver = cls("IntersectionObserver", ctor=_io_ctor, n=2)


# Everything is "in view": lazy loaders show their content straight away.
@IntersectionObserver.m("observe", 1)
def _io_observe(o, el=UNDEF, *a):
    f = o.x

    def run():
        if type(el) is not DNode or not isinstance(f, JSFunction):
            return
        x, y, w, h = nodes.rect_of(el)
        r = nodes._dom_rect(x, y, w, h)
        entry = obj("target", el, "isIntersecting", True, "intersectionRatio", 1, "boundingClientRect", r,
                    "intersectionRect", r, "rootBounds", None, "time", now())
        guarded(f, o, JSArray([entry]), o)
    add_timer(run, 0)
    return UNDEF


for _k in ("unobserve", "disconnect"):
    IntersectionObserver.m(_k)(lambda o, *a: UNDEF)
IntersectionObserver.m("takeRecords")(lambda o, *a: JSArray([]))


def _ro_ctor(F, this, f=UNDEF, *a):
    o = JSObject(new_this("ResizeObserver"))
    o.x = f
    return o


ResizeObserver = cls("ResizeObserver", ctor=_ro_ctor, n=1)


@ResizeObserver.m("observe", 1)
def _ro_observe(o, el=UNDEF, *a):
    f = o.x

    def run():
        if type(el) is not DNode or not isinstance(f, JSFunction):
            return
        x, y, w, h = nodes.rect_of(el)
        size = JSArray([obj("inlineSize", w, "blockSize", h)])
        entry = obj("target", el, "contentRect", nodes._dom_rect(x, y, w, h), "borderBoxSize", size,
                    "contentBoxSize", size)
        guarded(f, o, JSArray([entry]), o)
    add_timer(run, 0)
    return UNDEF


for _k in ("unobserve", "disconnect"):
    ResizeObserver.m(_k)(lambda o, *a: UNDEF)


# ---- small classes ----

DOMParser = cls("DOMParser", ctor=lambda F, this, *a: JSObject(new_this("DOMParser")))
DOMParser.m("parseFromString", 2)(lambda o, t=UNDEF, *a: parse_document(t))
XMLSerializer = cls("XMLSerializer", ctor=lambda F, this, *a: JSObject(new_this("XMLSerializer")))
XMLSerializer.m("serializeToString", 1)(
    lambda o, n=UNDEF, *a: nodes.html_of(n, True) if type(n) is DNode else "")


def _worker_ctor(F, this, *a):
    throw_type("Web Workers are not supported")


Worker = cls("Worker", "EventTarget", _worker_ctor)
SharedWorker = cls("SharedWorker", "EventTarget", _worker_ctor)


def _bc_ctor(F, this, name=UNDEF, *a):
    o = JSObject(new_this("BroadcastChannel"))
    o.define("name", s(name))
    return o


BroadcastChannel = cls("BroadcastChannel", "EventTarget", _bc_ctor, 1)
BroadcastChannel.m("postMessage")(lambda o, *a: UNDEF)
BroadcastChannel.m("close")(lambda o, *a: UNDEF)


def _mc_ctor(F, this, *a):
    o = JSObject(new_this("MessageChannel"))
    for k in ("port1", "port2"):
        port = JSObject(S.w.protos["EventTarget"])
        port.define("postMessage", f0())
        port.define("start", f0())
        port.define("close", f0())
        port.define("onmessage", None)
        o.define(k, port)
    p1, p2 = o.get("port1"), o.get("port2")

    def poster(target):
        def post(F, this, data=UNDEF, *a):
            def deliver():
                dispatch(target, make_event("MessageEvent", "message", obj("data", data)))
            add_timer(deliver, 0)
            return UNDEF
        return fn(post, "postMessage", 1)
    p1.put("postMessage", poster(p2))
    p2.put("postMessage", poster(p1))
    return o


MessageChannel = cls("MessageChannel", ctor=_mc_ctor)


def _notification_ctor(F, this, *a):
    return JSObject(new_this("Notification"))


Notification = cls("Notification", "EventTarget", _notification_ctor, 1)
Notification.const("permission", "denied")
Notification.m("requestPermission", 0, static=True)(lambda this, *a: resolved("denied"))


class CStyle(JSObject):
    m = None

    def __init__(self, m):
        JSObject.__init__(self, rt.OBJECT_PROTO)
        self.m = m

    def get(self, k, recv=None):
        if type(k) is str:
            if k == "length":
                return len(self.m)
            v = self.m.get(k if k[:2] == "--" else kebab(k))
            if v is not None:
                return v
            v = JSObject.get(self, k, recv)
            return "" if v is UNDEF else v
        return JSObject.get(self, k, recv)


def computed_style(F, this, el=UNDEF, *a):
    m = {}
    if type(el) is DNode and el.nt == 1:
        got = S.w.host.style(el) or {}
        m.update(got)
        m.update(nodes.parse_style(el.attrs.get("style")))
    o = CStyle(m)
    o.define("getPropertyValue", fn(lambda F, t, n=UNDEF, *a: m.get(s(n), ""), "getPropertyValue", 1))
    o.define("getPropertyPriority", f0(""))
    return o
