# Node's core modules for Electron apps, as native objects of the JavaScript
# engine: events, path, buffer, util, process, console, timers, fs, module.
# The rest (os, crypto, url, child_process, stream, http...) are in more.py.
#
# register(env) tells a NodeEnv how to make each one; it is made the first
# time the app requires it.
import json
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, R, OBJECT_PROTO
from js.interp import native_fn
from electron import asar, jsobj as J
from electron.jsobj import s, hidden, method, func
from electron import node as N


def register(env):
    m = env.makers
    m.update({"events": make_events, "path": make_path, "path/posix": make_path, "path/win32": make_path,
              "buffer": make_buffer, "util": make_util, "util/types": lambda e: make_util(e).get("types"),
              "process": make_process, "console": make_console, "timers": make_timers,
              "timers/promises": make_timer_promises, "fs": make_fs, "original-fs": make_fs,
              "fs/promises": lambda e: e.builtin("fs").get("promises"), "module": make_module})
    from electron import more
    more.register(env)


def sym(name):
    from js import builtins
    v = builtins.SYMBOL_REGISTRY.get(name)
    if v is None:
        v = builtins.SYMBOL_REGISTRY[name] = rt.Symbol(name)
    return v


def opt(o, k, default=UNDEF):
    if isinstance(o, JSObject):
        v = o.get(k)
        return default if v is UNDEF else v
    return default


def arg_fn(v, what="callback"):
    if not isinstance(v, JSFunction):
        J.throw("TypeError", "The \"%s\" argument must be of type function. Received %s" % (what, rt.typeof(v)),
                code="ERR_INVALID_ARG_TYPE")
    return v


# ---- events ----

EE = {}             # realm-independent cache is not possible: one EventEmitter per env (env.builtins)


def _events(this, make=True):
    if not isinstance(this, JSObject):
        J.throw("TypeError", "EventEmitter method called on a non-object")
    ev = this.p.get("_events")
    if type(ev) is Slot:
        ev = ev.v
    if not isinstance(ev, JSObject):
        if not make:
            return None
        ev = JSObject(None)
        hidden(this, "_events", ev)
    return ev


def _list(this, t):
    ev = _events(this, False)
    if ev is None:
        return None
    a = ev.p.get(rt.to_key(t))
    if type(a) is Slot:
        a = a.v
    return a if isinstance(a, JSArray) and a.a else None


def ee_on(this, t=UNDEF, f=UNDEF, prepend=False, once=False):
    arg_fn(f, "listener")
    k = rt.to_key(t)
    if _list(this, "newListener") is not None:
        ee_emit(this, "newListener", t, f)
    ev = _events(this)
    a = ev.p.get(k)
    if type(a) is Slot:
        a = a.v
    if not isinstance(a, JSArray):
        a = JSArray([])
        ev.define(k, a)
    item = f
    if once:
        fired = [False]

        def w(F, this2, *args):
            if fired[0]:
                return UNDEF
            fired[0] = True
            ee_off(this2, t, item)
            return J.call(f, this2, *args)
        item = native_fn(w, "bound onceWrapper", 0)
        hidden(item, "listener", f)
    if prepend:
        a.a.insert(0, item)
    else:
        a.a.append(item)
    return this


def ee_off(this, t=UNDEF, f=UNDEF, *x):
    a = _list(this, t)
    if a is None:
        return this
    for i in range(len(a.a) - 1, -1, -1):
        g = a.a[i]
        if g is f or (isinstance(g, JSFunction) and g.p.get("listener") is not None and
                      _slotv(g.p.get("listener")) is f):
            del a.a[i]
            if _list(this, "removeListener") is not None:
                ee_emit(this, "removeListener", t, f)
            break
    return this


def _slotv(v):
    return v.v if type(v) is Slot else v


def ee_emit(this, t=UNDEF, *args):
    a = _list(this, t)
    if a is None:
        if t == "error":
            err = args[0] if args else UNDEF
            if isinstance(err, JSObject):
                raise rt.JSThrow(err)
            J.throw("Error", "Unhandled error. (%s)" % (s(err) if err is not UNDEF else "undefined"),
                    code="ERR_UNHANDLED_ERROR")
        return False
    for f in list(a.a):
        J.call(f, this, *args)
    return True


def ee_count(this, t):
    a = _list(this, t)
    return 0 if a is None else len(a.a)


def ee_listeners(this, t=UNDEF, raw=False):
    a = _list(this, t)
    if a is None:
        return JSArray([])
    out = []
    for g in a.a:
        inner = g.p.get("listener") if isinstance(g, JSFunction) else None
        out.append(_slotv(inner) if (inner is not None and not raw) else g)
    return JSArray(out)


def ee_remove_all(this, t=UNDEF, *x):
    ev = _events(this, False)
    if ev is None:
        return this
    if t is UNDEF:
        hidden(this, "_events", JSObject(None))
    else:
        ev.remove(rt.to_key(t))
    return this


def ee_names(this, *x):
    ev = _events(this, False)
    if ev is None:
        return JSArray([])
    return JSArray([k for k in ev.ks if isinstance(_slotv(ev.p.get(k)), JSArray) and _slotv(ev.p.get(k)).a])


def ee_init(this, *a):
    if not isinstance(this.p.get("_events"), (JSObject, Slot)):
        hidden(this, "_events", JSObject(None))
    if "_maxListeners" not in this.p:
        hidden(this, "_maxListeners", UNDEF)


def ee_proto_methods(proto):
    J.methods(proto, {
        "on": lambda this, t=UNDEF, f=UNDEF, *a: ee_on(this, t, f),
        "addListener": lambda this, t=UNDEF, f=UNDEF, *a: ee_on(this, t, f),
        "prependListener": lambda this, t=UNDEF, f=UNDEF, *a: ee_on(this, t, f, True),
        "once": lambda this, t=UNDEF, f=UNDEF, *a: ee_on(this, t, f, False, True),
        "prependOnceListener": lambda this, t=UNDEF, f=UNDEF, *a: ee_on(this, t, f, True, True),
        "off": ee_off, "removeListener": ee_off,
        "emit": ee_emit,
        "removeAllListeners": ee_remove_all,
        "listeners": lambda this, t=UNDEF, *a: ee_listeners(this, t),
        "rawListeners": lambda this, t=UNDEF, *a: ee_listeners(this, t, True),
        "listenerCount": lambda this, t=UNDEF, *a: ee_count(this, t),
        "eventNames": ee_names,
        "setMaxListeners": lambda this, n=UNDEF, *a: (hidden(this, "_maxListeners", n), this)[1],
        "getMaxListeners": lambda this, *a: 10 if this.get("_maxListeners") is UNDEF else this.get("_maxListeners"),
    })


def make_events(env):
    C, proto = J.klass("EventEmitter", ee_init, call_ok=True)
    ee_proto_methods(proto)
    hidden(C, "EventEmitter", C)
    hidden(C, "defaultMaxListeners", 10)
    hidden(C, "captureRejections", False)
    hidden(C, "errorMonitor", sym("events.errorMonitor"))
    hidden(C, "captureRejectionSymbol", sym("nodejs.rejection"))

    def once(emitter=UNDEF, name=UNDEF, *a):
        p = J.pending()

        def got(F, this, *args):
            J.resolve(p, JSArray(list(args)))
            return UNDEF
        if name != "error":
            def bad(F, this, e=UNDEF, *x):
                J.reject(p, e)
                return UNDEF
            if isinstance(emitter, JSObject) and isinstance(emitter.get("once"), JSFunction):
                rt.callm(emitter, "once", "error", native_fn(bad, "", 1))
        rt.callm(emitter, "once", name, native_fn(got, "", 0))
        return p
    hidden(C, "once", func(once, "once", 2))
    hidden(C, "listenerCount", func(lambda e=UNDEF, t=UNDEF, *a: ee_count(e, t), "listenerCount", 2))
    hidden(C, "getEventListeners", func(lambda e=UNDEF, t=UNDEF, *a: ee_listeners(e, t), "getEventListeners", 2))
    hidden(C, "setMaxListeners", func(lambda *a: UNDEF, "setMaxListeners", 1))
    hidden(C, "addAbortListener", func(lambda *a: J.obj(), "addAbortListener", 2))
    env.EE, env.EE_PROTO = C, proto
    return C


def new_emitter(env, proto=None):
    """An EventEmitter object made from Python (process, app, ipcMain...)."""
    env.builtin("events")
    o = JSObject(proto or env.EE_PROTO)
    ee_init(o)
    return o


# ---- path ----

def make_path(env):
    cwd = lambda: env.cwd                           # noqa: E731
    hp = N.host_path

    def parse(p=UNDEF, *a):
        p = hp(p)
        root = "/" if p.startswith("/") else ""
        base = N.basename(p)
        ext = N.extname(p)
        d = N.dirname(p) if "/" in p.rstrip("/") or root else ""
        return J.obj(root=root, dir=d, base=base, ext=ext, name=base[:len(base) - len(ext)] if ext else base)

    def fmt(o=UNDEF, *a):
        d = s(opt(o, "dir", opt(o, "root", "")))
        base = opt(o, "base", UNDEF)
        base = s(base) if base is not UNDEF else s(opt(o, "name", "")) + s(opt(o, "ext", ""))
        if not d:
            return base
        return d + base if d.endswith("/") else d + "/" + base

    p = J.module({
        "sep": "/", "delimiter": ";",
        "normalize": lambda x=UNDEF, *a: N.normalize(hp(x)),
        "join": lambda *parts: N.join(*[hp(x) for x in parts]),
        "resolve": lambda *parts: N.resolve(cwd(), *[hp(x) for x in parts]),
        "dirname": lambda x=UNDEF, *a: N.dirname(hp(x)),
        "basename": lambda x=UNDEF, e=UNDEF, *a: N.basename(hp(x), None if e is UNDEF else s(e)),
        "extname": lambda x=UNDEF, *a: N.extname(hp(x)),
        "isAbsolute": lambda x=UNDEF, *a: hp(x).startswith("/"),
        "relative": lambda a=UNDEF, b=UNDEF, *x: N.relative(cwd(), hp(a), hp(b)),
        "toNamespacedPath": lambda x=UNDEF, *a: x,
        "parse": parse, "format": fmt,
        "matchesGlob": lambda x=UNDEF, g=UNDEF, *a: _glob(hp(x), s(g)),
    })
    p.define("posix", p)
    p.define("win32", p)
    return p


def _glob(path, pattern):
    import re
    rx = "^" + "".join(".*" if c == "*" else "." if c == "?" else ("\\" + c if c in ".^$+{}[]()|\\" else c)
                       for c in pattern) + "$"
    return re.match(rx, path) is not None


# ---- buffer: Buffer is a Uint8Array with more methods, as in Node ----

def encode(text, enc="utf8"):
    import binascii
    enc = (enc or "utf8").lower().replace("-", "")
    if enc in ("utf8", "", "undefined"):
        return text.encode("utf-8")
    if enc == "hex":
        t = "".join(c for c in text if c in "0123456789abcdefABCDEF")
        return binascii.unhexlify(t[:len(t) & ~1])
    if enc in ("base64", "base64url"):
        t = text.strip().replace("-", "+").replace("_", "/").replace("\n", "").replace("=", "")
        t += "=" * (-len(t) % 4)
        try:
            return binascii.a2b_base64(t)
        except Exception:
            return b""
    if enc in ("latin1", "binary", "ascii"):
        return bytes((ord(c) & 0xFF) for c in text)
    if enc in ("utf16le", "ucs2"):
        out = bytearray()
        for c in text:
            o = ord(c)
            if o > 0xFFFF:
                o -= 0x10000
                for u in (0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)):
                    out += bytes((u & 0xFF, u >> 8))
            else:
                out += bytes((o & 0xFF, o >> 8))
        return bytes(out)
    J.throw("TypeError", "Unknown encoding: " + enc, code="ERR_UNKNOWN_ENCODING")


def decode(data, enc="utf8"):
    import binascii
    enc = (enc or "utf8").lower().replace("-", "")
    if enc in ("utf8", "", "undefined"):
        try:
            return bytes(data).decode("utf-8")
        except UnicodeError:
            return "".join(chr(b) if b < 128 else "\ufffd" for b in data)
    if enc == "hex":
        return binascii.hexlify(bytes(data)).decode()
    if enc == "base64":
        return binascii.b2a_base64(bytes(data)).decode().replace("\n", "")
    if enc == "base64url":
        return binascii.b2a_base64(bytes(data)).decode().replace("\n", "").replace("+", "-").replace(
            "/", "_").rstrip("=")
    if enc in ("latin1", "binary"):
        return "".join(chr(b) for b in data)
    if enc == "ascii":
        return "".join(chr(b & 0x7F) for b in data)
    if enc in ("utf16le", "ucs2"):
        units = [data[i] | (data[i + 1] << 8) for i in range(0, len(data) - 1, 2)]
        out = []
        i = 0
        while i < len(units):
            u = units[i]
            if 0xD800 <= u < 0xDC00 and i + 1 < len(units):
                out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[i + 1] - 0xDC00)))
                i += 2
                continue
            out.append(chr(u))
            i += 1
        return "".join(out)
    J.throw("TypeError", "Unknown encoding: " + enc, code="ERR_UNKNOWN_ENCODING")


def enc_of(v, default="utf8"):
    if type(v) is str:
        return v
    if isinstance(v, JSObject):
        e = v.get("encoding")
        if type(e) is str:
            return e
    return default


def make_buffer(env):
    from js import builtins2
    U8 = builtins2.TYPED_CTORS["Uint8Array"]
    u8proto = U8.get("prototype")
    proto = JSObject(u8proto)

    def buf(data):
        return J.u8(data, proto)

    def from_(v=UNDEF, enc=UNDEF, length=UNDEF, *a):
        if type(v) is str:
            return buf(encode(v, s(enc) if enc is not UNDEF else "utf8"))
        if isinstance(v, JSObject) and v.cls == "ArrayBuffer":
            view = rt.construct(U8, [v] + ([enc] if enc is not UNDEF else []) +
                                ([length] if length is not UNDEF else []))
            view.proto = proto
            return view
        b = J.bytes_of(v)
        if b is not None:
            return buf(b)
        if isinstance(v, JSArray):
            return buf(bytes(int(rt.to_int(x)) & 0xFF for x in v.a))
        if isinstance(v, JSObject):
            if v.get("type") == "Buffer" and isinstance(v.get("data"), JSArray):
                return from_(v.get("data"))
            n = v.get("length")
            if n is not UNDEF:
                return buf(bytes(int(rt.to_int(v.get(str(i)))) & 0xFF for i in range(int(rt.to_int(n)))))
            prim = rt.to_primitive(v, "string")
            if type(prim) is str:
                return from_(prim, enc)
        J.throw("TypeError", "The first argument must be of type string or an instance of Buffer, ArrayBuffer, "
                "or Array or an Array-like Object.", code="ERR_INVALID_ARG_TYPE")

    def alloc(n=UNDEF, fill=UNDEF, enc=UNDEF, *a):
        n = int(rt.to_int(n))
        if n < 0 or n > (1 << 30):
            J.throw("RangeError", "The value of \"size\" is out of range.", code="ERR_OUT_OF_RANGE")
        if fill is UNDEF or fill == 0:
            return buf(bytes(n))
        pat = encode(fill, s(enc) if enc is not UNDEF else "utf8") if type(fill) is str else (
            J.bytes_of(fill) or bytes((int(rt.to_int(fill)) & 0xFF,)))
        if not pat:
            return buf(bytes(n))
        return buf((pat * (n // len(pat) + 1))[:n])

    def code(F, this, v=UNDEF, enc=UNDEF, *a):            # the old `new Buffer(x)` / `Buffer(x)`
        if type(v) in (int, float):
            return alloc(v)
        return from_(v, enc)
    C = native_fn(code, "Buffer", 2, True)
    C.p["prototype"] = Slot(proto, e=False, w=False, c=False)
    C.ks.append("prototype")
    C.proto = U8
    hidden(proto, "constructor", C)

    def is_buf(v=UNDEF, *a):
        return isinstance(v, JSObject) and v.proto is proto

    def concat(lst=UNDEF, total=UNDEF, *a):
        parts = [J.bytes_of(x) or b"" for x in (lst.a if isinstance(lst, JSArray) else [])]
        data = b"".join(parts)
        if total is not UNDEF:
            n = int(rt.to_int(total))
            data = data[:n] + bytes(max(0, n - len(data)))
        return buf(data)

    def byte_length(v=UNDEF, enc=UNDEF, *a):
        if type(v) is str:
            return len(encode(v, s(enc) if enc is not UNDEF else "utf8"))
        b = J.bytes_of(v)
        return len(b) if b is not None else 0

    def compare(a=UNDEF, b=UNDEF, *x):
        a, b = J.bytes_of(a) or b"", J.bytes_of(b) or b""
        return 0 if a == b else (-1 if a < b else 1)
    for name, f, n in (("from", from_, 3), ("alloc", alloc, 3), ("allocUnsafe", alloc, 1),
                       ("allocUnsafeSlow", alloc, 1), ("isBuffer", is_buf, 1), ("concat", concat, 2),
                       ("byteLength", byte_length, 2), ("compare", compare, 2),
                       ("isEncoding", lambda e=UNDEF, *a: s(e).lower().replace("-", "") in (
                           "utf8", "hex", "base64", "base64url", "latin1", "binary", "ascii", "utf16le", "ucs2"), 1)):
        hidden(C, name, func(f, name, n))
    hidden(C, "poolSize", 8192)

    def data(this):
        b = J.bytes_of(this)
        if b is None:
            J.throw("TypeError", "argument must be a buffer")
        return b

    def to_string(this, enc=UNDEF, start=UNDEF, end=UNDEF, *a):
        b = data(this)
        st = 0 if start is UNDEF else max(0, int(rt.to_int(start)))
        en = len(b) if end is UNDEF else min(len(b), int(rt.to_int(end)))
        return decode(b[st:en], "utf8" if enc is UNDEF else s(enc))

    def sub(this, start=UNDEF, end=UNDEF, *a):
        v = J.call(u8proto.get("subarray"), this, start, end)
        v.proto = proto
        return v

    def write(this, text=UNDEF, off=UNDEF, length=UNDEF, enc=UNDEF, *a):
        if type(off) is str:
            enc, off = off, UNDEF
        elif type(length) is str:
            enc, length = length, UNDEF
        o = 0 if off is UNDEF else int(rt.to_int(off))
        b = encode(s(text), "utf8" if enc is UNDEF else s(enc))
        n = min(len(b), this.length - o)
        if length is not UNDEF:
            n = min(n, int(rt.to_int(length)))
        for i in range(max(0, n)):
            this.buf.x[this.off + o + i] = b[i]
        return max(0, n)

    def copy(this, target=UNDEF, ts=UNDEF, ss=UNDEF, se=UNDEF, *a):
        b = data(this)
        t0 = 0 if ts is UNDEF else int(rt.to_int(ts))
        s0 = 0 if ss is UNDEF else int(rt.to_int(ss))
        s1 = len(b) if se is UNDEF else int(rt.to_int(se))
        chunk = b[s0:s1][:max(0, target.length - t0)]
        for i, x in enumerate(chunk):
            target.buf.x[target.off + t0 + i] = x
        return len(chunk)

    def index_of(this, v=UNDEF, start=UNDEF, enc=UNDEF, *a):
        b = data(this)
        st = 0 if start is UNDEF else int(rt.to_int(start))
        if type(v) in (int, float):
            needle = bytes((int(v) & 0xFF,))
        elif type(v) is str:
            needle = encode(v, "utf8" if enc is UNDEF else s(enc))
        else:
            needle = J.bytes_of(v) or b""
        return b.find(needle, st)

    def to_json(this, *a):
        return J.obj(type="Buffer", data=JSArray(list(data(this))))

    def equals(this, other=UNDEF, *a):
        return data(this) == (J.bytes_of(other) or b"")
    J.methods(proto, {"toString": to_string, "toLocaleString": to_string, "slice": sub, "subarray": sub,
                      "write": write, "copy": copy, "indexOf": index_of, "toJSON": to_json, "equals": equals,
                      "includes": lambda this, v=UNDEF, st=UNDEF, e=UNDEF, *a: index_of(this, v, st, e) >= 0,
                      "compare": lambda this, o=UNDEF, *a: compare(this, o),
                      "inspect": lambda this, *a: "<Buffer %s>" % " ".join("%02x" % x for x in data(this)[:50])})
    import struct
    for name, fmt, size in (("UInt8", "B", 1), ("Int8", "b", 1), ("UInt16LE", "<H", 2), ("UInt16BE", ">H", 2),
                            ("Int16LE", "<h", 2), ("Int16BE", ">h", 2), ("UInt32LE", "<I", 4),
                            ("UInt32BE", ">I", 4), ("Int32LE", "<i", 4), ("Int32BE", ">i", 4),
                            ("FloatLE", "<f", 4), ("FloatBE", ">f", 4), ("DoubleLE", "<d", 8),
                            ("DoubleBE", ">d", 8)):
        def rd(this, off=UNDEF, *a, fmt=fmt, size=size):
            o = 0 if off is UNDEF else int(rt.to_int(off))
            if o < 0 or o + size > this.length:
                J.throw("RangeError", "The value of \"offset\" is out of range.", code="ERR_OUT_OF_RANGE")
            return struct.unpack(fmt, data(this)[o:o + size])[0]

        def wr(this, v=UNDEF, off=UNDEF, *a, fmt=fmt, size=size):
            o = 0 if off is UNDEF else int(rt.to_int(off))
            x = rt.to_num(v)
            packed = struct.pack(fmt, x if fmt[-1] in "fd" else int(x))
            for i in range(size):
                this.buf.x[this.off + o + i] = packed[i]
            return o + size
        method(proto, "read" + name, rd, 1)
        method(proto, "write" + name, wr, 2)
        if name.startswith("UInt"):
            method(proto, "readUint" + name[4:], rd, 1)
            method(proto, "writeUint" + name[4:], wr, 2)
    env.Buffer, env.buffer_proto = C, proto
    return J.module({"Buffer": C, "kMaxLength": 1 << 30, "constants": J.obj(MAX_LENGTH=1 << 30,
                                                                             MAX_STRING_LENGTH=1 << 28),
                     "SlowBuffer": C, "atob": N._atob, "btoa": N._btoa,
                     "isUtf8": lambda v=UNDEF, *a: _is_utf8(J.bytes_of(v) or b""),
                     "Blob": J.func(lambda *a: J.throw("Error", "Blob no esta disponible"), "Blob")})


def _is_utf8(b):
    try:
        bytes(b).decode("utf-8")
        return True
    except UnicodeError:
        return False


def to_buffer(env, data):
    env.builtin("buffer")
    return J.u8(data, env.buffer_proto)


# ---- util: format and inspect ----

def inspect(v, depth=2, seen=None, top=True, colors=False):
    if v is UNDEF:
        return "undefined"
    if v is None:
        return "null"
    t = type(v)
    if t is bool:
        return "true" if v else "false"
    if t is str:
        return v if top else "'" + v.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n") + "'"
    if t is int or t is float:
        return rt.to_str(v)
    if t is rt.Symbol:
        return "Symbol(%s)" % v.desc
    if not isinstance(v, JSObject):
        return rt.to_str(v)
    seen = seen or []
    if any(x is v for x in seen):
        return "[Circular *1]"
    custom = v.get(sym("nodejs.util.inspect.custom"))
    if isinstance(custom, JSFunction):
        try:
            r = J.call(custom, v, depth, J.obj())
            if type(r) is str:
                return r
            return inspect(r, depth, seen, top)
        except rt.JSThrow:
            pass
    if isinstance(v, JSFunction):
        name = v.info.name
        kind = "class" if v.info.kind == "class" else "Function"
        return "[%s: %s]" % (kind, name) if name else "[%s (anonymous)]" % kind
    cls = v.cls
    if cls == "Error" or _is_error(v):
        st = v.get("stack")
        head = "%s: %s" % (s(v.get("name")), s(v.get("message")))
        return head + ("\n" + st if type(st) is str and st and not st.startswith(head) else "")
    if cls == "Date":
        try:
            return s(rt.callm(v, "toISOString"))
        except rt.JSThrow:
            return "Invalid Date"
    if cls == "RegExp":
        return s(rt.callm(v, "toString"))
    b = J.bytes_of(v)
    if b is not None:
        name = "Buffer" if v.proto is not None and isinstance(v.proto.get("constructor"), JSFunction) and \
            v.proto.get("constructor").info.name == "Buffer" else (v.cls or "Uint8Array")
        if name == "Buffer":
            return "<Buffer %s%s>" % (" ".join("%02x" % x for x in b[:50]), " ..." if len(b) > 50 else "")
        return "%s(%d) [ %s ]" % (name, len(b), ", ".join(str(x) for x in b[:100]))
    if type(v.x).__name__ == "PromiseState":
        st = v.x
        return "Promise { %s }" % ("<pending>" if st.state == 0 else inspect(st.value, depth - 1, seen, False))
    if depth < 0:
        return "[Array]" if isinstance(v, JSArray) else "[Object]"
    seen = seen + [v]
    if isinstance(v, JSArray):
        items = [inspect(x, depth - 1, seen, False) if x is not rt.HOLE else "<empty>" for x in v.a[:100]]
        if len(v.a) > 100:
            items.append("... %d more items" % (len(v.a) - 100))
        return "[]" if not items else "[ " + ", ".join(items) + " ]"
    if cls in ("Map", "Set"):
        try:
            entries = JSArray([])
            it = rt.callm(v, "entries")
            while True:
                r = rt.callm(it, "next")
                if rt.truthy(r.get("done")):
                    break
                entries.a.append(r.get("value"))
            if cls == "Set":
                return "Set(%d) { %s }" % (len(entries.a), ", ".join(
                    inspect(e.get("0"), depth - 1, seen, False) for e in entries.a))
            return "Map(%d) { %s }" % (len(entries.a), ", ".join(
                "%s => %s" % (inspect(e.get("0"), depth - 1, seen, False), inspect(e.get("1"), depth - 1, seen, False))
                for e in entries.a))
        except rt.JSThrow:
            pass
    keys = [k for k in rt.own_enum_keys(v)]
    parts = []
    for k in keys[:60]:
        try:
            val = v.get(k)
        except rt.JSThrow:
            val = "[Getter]"
        ks = k if (type(k) is str and _ident(k)) else ("'%s'" % k if type(k) is str else "[%s]" % inspect(k))
        parts.append("%s: %s" % (ks, inspect(val, depth - 1, seen, False)))
    prefix = ""
    c = v.proto.get("constructor") if v.proto is not None else None
    if isinstance(c, JSFunction) and c.info.name and c.info.name != "Object":
        prefix = c.info.name + " "
    elif v.proto is None:
        prefix = "[Object: null prototype] "
    if not parts:
        return prefix + "{}"
    return prefix + "{ " + ", ".join(parts) + " }"


def _is_error(v):
    p = v.proto
    while p is not None:
        if p is rt.ERROR_PROTO:
            return True
        p = p.proto
    return False


def _ident(k):
    if not k or not (k[0].isalpha() or k[0] in "_$"):
        return False
    return all(c.isalpha() or c.isdigit() or c in "_$" for c in k)


def format_args(args):
    if not args:
        return ""
    first = args[0]
    rest = list(args[1:])
    out = []
    if type(first) is str and "%" in first:
        i = 0
        text = first
        buf = []
        while i < len(text):
            c = text[i]
            if c == "%" and i + 1 < len(text):
                d = text[i + 1]
                if d == "%":
                    buf.append("%")
                    i += 2
                    continue
                if d in "sdifjoOc" and rest:
                    v = rest.pop(0)
                    if d == "s":
                        buf.append(v if type(v) is str else inspect(v, 1, None, True))
                    elif d in "di":
                        n = rt.to_num(v) if not isinstance(v, JSObject) else float("nan")
                        buf.append(rt.to_str(int(n)) if n == n and d == "i" else rt.to_str(n))
                    elif d == "f":
                        buf.append(rt.to_str(rt.to_num(v)))
                    elif d == "j":
                        try:
                            buf.append(J.json_text(v) or "undefined")
                        except rt.JSThrow:
                            buf.append("[Circular]")
                    elif d == "c":
                        pass
                    else:
                        buf.append(inspect(v, 4, None, False))
                    i += 2
                    continue
            buf.append(c)
            i += 1
        out.append("".join(buf))
    else:
        out.append(first if type(first) is str else inspect(first))
    for v in rest:
        out.append(v if type(v) is str else inspect(v))
    return " ".join(out)


def make_util(env):
    def inherits(ctor=UNDEF, sup=UNDEF, *a):
        p = ctor.get("prototype")
        p.proto = sup.get("prototype")
        hidden(ctor, "super_", sup)
        return UNDEF

    custom = sym("nodejs.util.promisify.custom")

    def promisify(f=UNDEF, *a):
        arg_fn(f, "original")
        c = f.get(custom)
        if isinstance(c, JSFunction):
            return c

        def code(F, this, *args):
            p = J.pending()

            def cb(F2, this2, err=UNDEF, *vals):
                if err is not UNDEF and err is not None:
                    J.reject(p, err)
                else:
                    J.resolve(p, vals[0] if len(vals) == 1 else (JSArray(list(vals)) if vals else UNDEF))
                return UNDEF
            try:
                J.call(f, this, *(list(args) + [native_fn(cb, "", 2)]))
            except rt.JSThrow as e:
                J.reject(p, e.value)
            return p
        return native_fn(code, f.info.name, 0)

    def callbackify(f=UNDEF, *a):
        def code(F, this, *args):
            cb = args[-1] if args else UNDEF
            arg_fn(cb, "last argument")
            r = J.call(f, this, *args[:-1])
            J.when(r, lambda v: env.guard(cb, UNDEF, None, v), lambda e: env.guard(cb, UNDEF, e))
            return UNDEF
        return native_fn(code, "callbackified", 0)

    def is_type(cls_names):
        return lambda v=UNDEF, *a: isinstance(v, JSObject) and v.cls in cls_names

    types = J.module({
        "isPromise": lambda v=UNDEF, *a: isinstance(v, JSObject) and type(v.x).__name__ == "PromiseState",
        "isDate": is_type(("Date",)), "isRegExp": is_type(("RegExp",)), "isMap": is_type(("Map",)),
        "isSet": is_type(("Set",)), "isNativeError": lambda v=UNDEF, *a: isinstance(v, JSObject) and _is_error(v),
        "isTypedArray": lambda v=UNDEF, *a: J.bytes_of(v) is not None and not (isinstance(v, JSObject) and
                                                                                 v.cls in ("ArrayBuffer", "DataView")),
        "isUint8Array": lambda v=UNDEF, *a: J.bytes_of(v) is not None and isinstance(v, JSObject) and
        v.cls not in ("ArrayBuffer", "DataView"),
        "isArrayBuffer": is_type(("ArrayBuffer",)), "isAnyArrayBuffer": is_type(("ArrayBuffer",)),
        "isAsyncFunction": lambda v=UNDEF, *a: isinstance(v, JSFunction) and v.info.kind in ("async", "asyncarrow"),
        "isGeneratorFunction": lambda v=UNDEF, *a: isinstance(v, JSFunction) and v.info.kind in ("gen", "asyncgen"),
        "isProxy": lambda v=UNDEF, *a: False, "isBoxedPrimitive": lambda *a: False,
    })

    def deep_equal(a=UNDEF, b=UNDEF, *x):
        try:
            return J.json_text(a) == J.json_text(b)
        except rt.JSThrow:
            return a is b

    insp = func(lambda v=UNDEF, o=UNDEF, *a: inspect(v, int(rt.to_int(opt(o, "depth", 2))) if
                                                    opt(o, "depth", 2) is not None else 20, None, False),
                "inspect", 2)
    hidden(insp, "custom", sym("nodejs.util.inspect.custom"))
    hidden(insp, "defaultOptions", J.obj(depth=2, colors=False))
    pfy = func(promisify, "promisify", 1)
    hidden(pfy, "custom", custom)
    TE, TD = make_text_codecs(env)
    u = J.module({
        "format": lambda *a: format_args(a), "formatWithOptions": lambda o=UNDEF, *a: format_args(a),
        "inspect": insp, "inherits": inherits, "promisify": pfy, "callbackify": callbackify,
        "deprecate": lambda f=UNDEF, *a: f, "debuglog": lambda *a: J.func(lambda *b: UNDEF, "debug"),
        "debug": lambda *a: J.func(lambda *b: UNDEF, "debug"),
        "isDeepStrictEqual": deep_equal, "types": types,
        "isArray": lambda v=UNDEF, *a: isinstance(v, JSArray),
        "isString": lambda v=UNDEF, *a: type(v) is str, "isFunction": lambda v=UNDEF, *a: isinstance(v, JSFunction),
        "isObject": lambda v=UNDEF, *a: isinstance(v, JSObject) and not isinstance(v, JSFunction),
        "isError": lambda v=UNDEF, *a: isinstance(v, JSObject) and _is_error(v),
        "isPrimitive": lambda v=UNDEF, *a: not isinstance(v, JSObject),
        "isBuffer": lambda v=UNDEF, *a: isinstance(v, JSObject) and v.proto is getattr(env, "buffer_proto", 0),
        "TextEncoder": TE, "TextDecoder": TD,
        "stripVTControlCharacters": lambda v=UNDEF, *a: _strip_ansi(s(v)),
        "toUSVString": lambda v=UNDEF, *a: s(v),
        "getSystemErrorName": lambda n=UNDEF, *a: J.ERRNO.get(-int(rt.to_int(n)), "Unknown system error"),
        "parseArgs": lambda *a: J.obj(values=J.obj(), positionals=JSArray([])),
        "styleText": lambda f=UNDEF, t=UNDEF, *a: t,
        "aborted": lambda *a: J.pending(),
    })
    return u


def _strip_ansi(t):
    out = []
    i = 0
    while i < len(t):
        if t[i] == "\x1b" and i + 1 < len(t) and t[i + 1] == "[":
            j = i + 2
            while j < len(t) and not t[j].isalpha():
                j += 1
            i = j + 1
            continue
        out.append(t[i])
        i += 1
    return "".join(out)


def make_text_codecs(env):
    if getattr(env, "text_codecs", None):
        return env.text_codecs

    def te_init(this, *a):
        pass
    TE, tep = J.klass("TextEncoder", te_init)
    J.getter(tep, "encoding", lambda this: "utf-8")
    method(tep, "encode", lambda this, t=UNDEF, *a: J.u8(("" if t is UNDEF else s(t)).encode("utf-8")), 1)

    def encode_into(this, t=UNDEF, dest=UNDEF, *a):
        b = s(t).encode("utf-8")
        n = min(len(b), dest.length)
        for i in range(n):
            dest.buf.x[dest.off + i] = b[i]
        return J.obj(read=len(s(t)) if n == len(b) else n, written=n)
    method(tep, "encodeInto", encode_into, 2)

    def td_init(this, label=UNDEF, o=UNDEF, *a):
        this.x = ["utf8" if label is UNDEF else s(label), rt.truthy(opt(o, "fatal", False))]
    TD, tdp = J.klass("TextDecoder", td_init)
    J.getter(tdp, "encoding", lambda this: "utf-8" if this.x[0].lower().replace("-", "") == "utf8" else this.x[0])

    def td_decode(this, v=UNDEF, *a):
        b = J.bytes_of(v) or b""
        enc = this.x[0].lower().replace("-", "")
        if enc in ("utf8", "unicode11utf8"):
            if this.x[1]:
                try:
                    return b.decode("utf-8")
                except UnicodeError:
                    J.throw("TypeError", "The encoded data was not valid for encoding utf-8")
            if b[:3] == b"\xef\xbb\xbf":
                b = b[3:]
            return decode(b, "utf8")
        if enc in ("utf16le", "utf16"):
            return decode(b, "utf16le")
        return decode(b, "latin1")
    method(tdp, "decode", td_decode, 1)
    env.text_codecs = (TE, TD)
    return TE, TD


# ---- console ----

def make_console(env):
    counts = {}
    timers = {}
    indent = [""]

    def out(level):
        def f(*a):
            text = format_args(a)
            if indent[0]:
                text = "\n".join(indent[0] + line for line in text.split("\n"))
            env.log(level, text)
            return UNDEF
        return f

    def count(label=UNDEF, *a):
        k = "default" if label is UNDEF else s(label)
        counts[k] = counts.get(k, 0) + 1
        env.log("info", "%s: %d" % (k, counts[k]))

    def time_(label=UNDEF, *a):
        timers["default" if label is UNDEF else s(label)] = N._ticks()

    def time_end(label=UNDEF, *a):
        k = "default" if label is UNDEF else s(label)
        if k in timers:
            env.log("info", "%s: %dms" % (k, N._diff(N._ticks(), timers.pop(k))))

    def assert_(cond=UNDEF, *a):
        if not rt.truthy(cond):
            env.log("error", "Assertion failed" + (": " + format_args(a) if a else ""))

    def group(*a):
        if a:
            env.log("info", indent[0] + format_args(a))
        indent[0] += "  "
    return J.module({"log": out("log"), "info": out("info"), "warn": out("warn"), "error": out("error"),
                     "debug": out("debug"), "trace": out("debug"), "dir": lambda v=UNDEF, *a: env.log("log", inspect(v)),
                     "table": lambda v=UNDEF, *a: env.log("log", inspect(v)), "count": count,
                     "countReset": lambda l=UNDEF, *a: counts.pop("default" if l is UNDEF else s(l), None),
                     "time": time_, "timeEnd": time_end, "timeLog": time_end, "assert": assert_,
                     "group": group, "groupCollapsed": group,
                     "groupEnd": lambda *a: indent.__setitem__(0, indent[0][:-2]),
                     "clear": lambda *a: UNDEF, "profile": lambda *a: UNDEF, "profileEnd": lambda *a: UNDEF})


# ---- timers ----

def make_timers(env):
    tproto = J.new()

    def timer_obj(tid):
        o = JSObject(tproto)
        o.x = tid
        return o

    def tid_of(v):
        if isinstance(v, JSObject) and type(v.x) is int:
            return v.x
        if type(v) in (int, float):
            return int(v)
        return None

    def unref(this, *a):
        t = env.timers.get(this.x)
        if t is not None:
            t[4] = False
        return this

    def ref(this, *a):
        t = env.timers.get(this.x)
        if t is not None:
            t[4] = True
        return this

    def refresh(this, *a):
        t = env.timers.get(this.x)
        if t is not None:
            t[0] = N._ticks() + (t[3] or 0)
        return this
    J.methods(tproto, {"unref": unref, "ref": ref, "refresh": refresh,
                       "hasRef": lambda this, *a: bool(env.timers.get(this.x, [0, 0, 0, 0, False])[4]),
                       "close": lambda this, *a: (env.timers.pop(this.x, None), this)[1]})
    method(tproto, rt.SYM_TO_PRIMITIVE, lambda this, *a: this.x)

    def set_timeout(f=UNDEF, ms=UNDEF, *args):
        arg_fn(f)
        return timer_obj(env.add_timer(f, ms, args, False))

    def set_interval(f=UNDEF, ms=UNDEF, *args):
        arg_fn(f)
        return timer_obj(env.add_timer(f, ms, args, True))

    def set_immediate(f=UNDEF, *args):
        arg_fn(f)
        return timer_obj(env.add_timer(f, 0, args, False))

    def clear(v=UNDEF, *a):
        tid = tid_of(v)
        if tid is not None:
            env.timers.pop(tid, None)
        return UNDEF
    return J.module({"setTimeout": set_timeout, "setInterval": set_interval, "setImmediate": set_immediate,
                     "clearTimeout": clear, "clearInterval": clear, "clearImmediate": clear})


def make_timer_promises(env):
    def later(ms, value):
        p = J.pending()
        env.add_timer(J.func(lambda *a: J.resolve(p, value)), ms, (), False)
        return p
    return J.module({"setTimeout": lambda ms=UNDEF, v=UNDEF, *a: later(ms, v),
                     "setImmediate": lambda v=UNDEF, *a: later(0, v),
                     "scheduler": J.module({"wait": lambda ms=UNDEF, *a: later(ms, UNDEF),
                                            "yield": lambda *a: later(0, UNDEF)})})


# ---- process ----

def make_process(env):
    info = env.info
    p = new_emitter(env)
    exe = info.get("exe", "/disk/electron.exe")
    hidden(p, "title", info.get("name", "electron"))
    p.define("platform", "win32")
    p.define("arch", "x64")
    p.define("version", "v" + N.NODE_VERSION)
    p.define("versions", J.obj(node=N.NODE_VERSION, electron=N.ELECTRON_VERSION, chrome=N.CHROME_VERSION,
                               v8="13.0.245.20-electron.0", uv="1.48.0", zlib="1.3.0.1", modules="130",
                               openssl="0.0.0", napi="9", snakeyos="1"))
    p.define("argv", J.to_js([exe] + list(info.get("argv", []))))
    p.define("argv0", exe)
    p.define("execPath", exe)
    p.define("execArgv", JSArray([]))
    p.define("env", J.to_js(info.get("env", {})))
    p.define("pid", info.get("pid", 4321))
    p.define("ppid", 4)
    p.define("type", env.kind)
    p.define("resourcesPath", info.get("resources", N.dirname(env.app_path)))
    p.define("release", J.obj(name="node", lts="Iron"))
    p.define("features", J.obj(inspector=False, ipv6=True, tls=False))
    p.define("config", J.obj(variables=J.obj()))
    p.define("exitCode", UNDEF)
    p.define("noDeprecation", False)
    p.define("throwDeprecation", False)
    p.define("traceDeprecation", False)
    if env.kind == "renderer":
        p.define("sandboxed", bool(env.sandbox))
        p.define("contextIsolated", bool(info.get("context_isolation", True)))
        p.define("isMainFrame", True)

    def write_to(level):
        def w(this, chunk=UNDEF, *a):
            text = s(chunk) if J.bytes_of(chunk) is None else decode(J.bytes_of(chunk))
            env.log(level, text.rstrip("\n"))
            for x in a:
                if isinstance(x, JSFunction):
                    env.guard(x)
            return True
        return w
    for name, level in (("stdout", "log"), ("stderr", "error")):
        st = new_emitter(env)
        st.define("isTTY", False)
        st.define("columns", 80)
        st.define("fd", 1 if name == "stdout" else 2)
        method(st, "write", write_to(level), 1)
        method(st, "end", lambda this, *a: UNDEF)
        p.define(name, st)
    stdin = new_emitter(env)
    stdin.define("isTTY", False)
    for m in ("resume", "pause", "setEncoding", "setRawMode", "unref", "ref"):
        method(stdin, m, lambda this, *a: this)
    p.define("stdin", stdin)

    def cwd(*a):
        return env.cwd

    def chdir(d=UNDEF, *a):
        d = N.resolve(env.cwd, N.host_path(d))
        st = asar.stat(d)
        if st is None or st[0] != "dir":
            raise J.fs_error("ENOENT", "chdir", d)
        env.cwd = d

    def exit_(code=UNDEF, *a):
        c = p.get("exitCode") if code is UNDEF else code
        env.exit_code = 0 if c is UNDEF or c is None else int(rt.to_int(c))
        try:
            ee_emit(p, "exit", env.exit_code)
        except rt.JSThrow:
            pass
        h = getattr(env, "on_exit", None)
        if h is not None:
            h(env.exit_code)
        return UNDEF

    def next_tick(f=UNDEF, *args):
        arg_fn(f)
        J.microtask(lambda: env.guard(f, UNDEF, *args))
        return UNDEF

    def hrtime(prev=UNDEF, *a):
        import time
        try:
            ns = time.ticks_us() * 1000
        except AttributeError:
            ns = int(time.time() * 1e9)
        sec, nsec = ns // 1000000000, ns % 1000000000
        if isinstance(prev, JSArray) and len(prev.a) == 2:
            sec -= int(rt.to_int(prev.a[0]))
            nsec -= int(rt.to_int(prev.a[1]))
            if nsec < 0:
                sec -= 1
                nsec += 1000000000
        return JSArray([sec, nsec])
    hr = func(hrtime, "hrtime", 1)

    def hr_big(*a):
        v = hrtime()
        ns = v.a[0] * 1000000000 + v.a[1]
        big = R.glob.get("BigInt")
        return J.call(big, UNDEF, ns) if isinstance(big, JSFunction) else ns
    hidden(hr, "bigint", func(hr_big, "bigint"))

    def mem(*a):
        try:
            import gc
            used, free = gc.mem_alloc(), gc.mem_free()
        except (ImportError, AttributeError):
            used, free = 64 << 20, 64 << 20
        return J.obj(rss=used + free, heapTotal=used + free, heapUsed=used, external=0, arrayBuffers=0)
    mu = func(mem, "memoryUsage")
    hidden(mu, "rss", func(lambda *a: mem().get("rss"), "rss"))
    J.methods(p, {"cwd": lambda this, *a: cwd(), "chdir": lambda this, d=UNDEF, *a: chdir(d),
                  "exit": lambda this, c=UNDEF, *a: exit_(c), "reallyExit": lambda this, c=UNDEF, *a: exit_(c),
                  "abort": lambda this, *a: exit_(134), "crash": lambda this, *a: exit_(134),
                  "hang": lambda this, *a: UNDEF,
                  "nextTick": lambda this, f=UNDEF, *a: next_tick(f, *a),
                  "uptime": lambda this, *a: N._diff(N._ticks(), env.t0) / 1000.0,
                  "cpuUsage": lambda this, *a: J.obj(user=0, system=0),
                  "resourceUsage": lambda this, *a: J.obj(userCPUTime=0, systemCPUTime=0, maxRSS=0),
                  "emitWarning": lambda this, w=UNDEF, *a: env.log("warn", "(node) Warning: " + (
                      s(w.get("message")) if isinstance(w, JSObject) else s(w))),
                  "umask": lambda this, *a: 0o22, "kill": lambda this, *a: True,
                  "binding": lambda this, n=UNDEF, *a: J.throw("Error", "No such module: " + s(n)),
                  "setUncaughtExceptionCaptureCallback": lambda this, *a: UNDEF,
                  "hasUncaughtExceptionCaptureCallback": lambda this, *a: False,
                  "getSystemMemoryInfo": lambda this, *a: J.obj(total=1 << 20, free=1 << 19, swapTotal=0, swapFree=0),
                  "getProcessMemoryInfo": lambda this, *a: J.resolved(J.obj(private=0, shared=0, residentSet=0)),
                  "getHeapStatistics": lambda this, *a: J.obj(totalHeapSize=0, usedHeapSize=0, heapSizeLimit=1 << 30),
                  "getCPUUsage": lambda this, *a: J.obj(percentCPUUsage=0, idleWakeupsPerSecond=0),
                  "getCreationTime": lambda this, *a: 0,
                  "getBlinkMemoryInfo": lambda this, *a: J.obj(allocated=0, total=0),
                  "takeHeapSnapshot": lambda this, *a: False, "setFdLimit": lambda this, *a: UNDEF,
                  "getActiveResourcesInfo": lambda this, *a: JSArray([])})
    hidden(p, "hrtime", hr)
    hidden(p, "memoryUsage", mu)
    p.define("allowedNodeEnvironmentFlags", JSObject(OBJECT_PROTO))
    hidden(p, "_events", JSObject(None))
    env.process = p
    return p


# ---- fs ----

def _stat_proto(env):
    sp = getattr(env, "stat_proto", None)
    if sp is not None:
        return sp
    sp = J.new()
    J.methods(sp, {"isFile": lambda this, *a: this.x == "file", "isDirectory": lambda this, *a: this.x == "dir",
                   "isSymbolicLink": lambda this, *a: False, "isBlockDevice": lambda this, *a: False,
                   "isCharacterDevice": lambda this, *a: False, "isFIFO": lambda this, *a: False,
                   "isSocket": lambda this, *a: False})
    env.stat_proto = sp
    return sp


def _date(ms):
    from js import builtins2
    o = JSObject(builtins2.DATE.get("prototype"), "Date")
    o.x = float(ms)
    return o


def make_stats(env, st):
    kind, size, mtime = st
    o = JSObject(_stat_proto(env))
    o.x = kind
    ms = float(mtime) * 1000
    if ms < 946684800000:                   # clocks that count from 2000 (MicroPython's epoch)
        ms += 946684800000
    for k, v in (("dev", 1), ("ino", 0), ("mode", 0o40755 if kind == "dir" else 0o100644), ("nlink", 1),
                 ("uid", 0), ("gid", 0), ("rdev", 0), ("size", size), ("blksize", 4096),
                 ("blocks", (size + 511) // 512), ("atimeMs", ms), ("mtimeMs", ms), ("ctimeMs", ms),
                 ("birthtimeMs", ms)):
        o.define(k, v)
    for k in ("atime", "mtime", "ctime", "birthtime"):
        o.define(k, _date(ms))
    return o


def make_dirent(env, name, kind, parent):
    o = JSObject(_stat_proto(env))
    o.x = kind
    o.define("name", name)
    o.define("parentPath", parent)
    o.define("path", parent)
    return o


def make_fs(env):
    import os
    hp = N.host_path
    install_dir = env.install_dir

    def full(p):
        if p is UNDEF or p is None:
            J.throw("TypeError", "The \"path\" argument must be of type string or an instance of Buffer or URL.",
                    code="ERR_INVALID_ARG_TYPE")
        b = J.bytes_of(p)
        q = hp(b.decode() if b is not None else p)
        return N.resolve(env.cwd, q)

    def check_write(path, syscall):
        root = N.ROOT.rstrip("/") + "/"
        inside_app = (install_dir.rstrip("/") + "/" != root and      # an app lying loose in /disk: only its archive
                      (path == install_dir or path.startswith(install_dir.rstrip("/") + "/")))
        if not path.startswith(root) or inside_app or asar.split(path) is not None:
            raise J.fs_error("EACCES" if not inside_app else "EPERM", syscall, path)

    def stat_(path, syscall="stat"):
        st = asar.stat(path)
        if st is None:
            raise J.fs_error("ENOENT", syscall, path)
        return st

    def exists(p=UNDEF, *a):
        try:
            return asar.stat(full(p)) is not None
        except rt.JSThrow:
            return False

    def read_file(p=UNDEF, o=UNDEF, *a):
        if type(p) in (int, float):                         # a file descriptor
            data = fds_read_all(int(p))
        else:
            path = full(p)
            st = stat_(path, "open")
            if st[0] == "dir":
                raise J.fs_error("EISDIR", "read", path)
            try:
                data = asar.read(path)
            except OSError as e:
                raise J.fs_error(J.os_code(e), "open", path)
        enc = enc_of(o, None)
        if enc is None or enc is UNDEF:
            return to_buffer(env, data)
        return decode(data, enc)

    def data_of(d, o):
        b = J.bytes_of(d)
        if b is not None:
            return b
        return encode(s(d), enc_of(o) if not isinstance(o, JSObject) or o.get("encoding") not in (UNDEF, None)
                      else "utf8")

    def write_file(p=UNDEF, d=UNDEF, o=UNDEF, *a, mode="wb"):
        if type(p) in (int, float):
            return fds_write(int(p), data_of(d, o))
        path = full(p)
        check_write(path, "open")
        flag = opt(o, "flag", "w")
        if type(flag) is str and flag.startswith("a"):
            mode = "ab"
        try:
            with open(path, mode) as f:
                f.write(data_of(d, o))
        except OSError as e:
            raise J.fs_error(J.os_code(e), "open", path)
        return UNDEF

    def mkdir(p=UNDEF, o=UNDEF, *a):
        path = full(p)
        recursive = rt.truthy(opt(o, "recursive", False))
        check_write(path, "mkdir")
        st = asar.stat(path)
        if st is not None:
            if recursive and st[0] == "dir":
                return UNDEF
            raise J.fs_error("EEXIST", "mkdir", path)
        if not recursive:
            if asar.stat(N.dirname(path)) is None:
                raise J.fs_error("ENOENT", "mkdir", path)
            os.mkdir(path)
            return UNDEF
        first = None
        parts = path.strip("/").split("/")
        cur = ""
        for part in parts:
            cur += "/" + part
            if asar.stat(cur) is None:
                check_write(cur, "mkdir")
                try:
                    os.mkdir(cur)
                except OSError as e:
                    raise J.fs_error(J.os_code(e), "mkdir", cur)
                first = first or cur
        return first if first else UNDEF

    def readdir(p=UNDEF, o=UNDEF, *a):
        path = full(p)
        st = stat_(path, "scandir")
        if st[0] != "dir":
            raise J.fs_error("ENOTDIR", "scandir", path)
        try:
            names = sorted(asar.listdir(path))
        except OSError as e:
            raise J.fs_error(J.os_code(e), "scandir", path)
        if rt.truthy(opt(o, "withFileTypes", False)):
            out = []
            for n in names:
                sub = asar.stat(path + "/" + n)
                out.append(make_dirent(env, n, sub[0] if sub else "file", path))
            return JSArray(out)
        if rt.truthy(opt(o, "recursive", False)):
            out = []

            def walk(d, prefix):
                for n in sorted(asar.listdir(d)):
                    out.append(prefix + n)
                    sub = asar.stat(d + "/" + n)
                    if sub and sub[0] == "dir":
                        walk(d + "/" + n, prefix + n + "/")
            walk(path, "")
            return JSArray(out)
        return JSArray(names)

    def stat(p=UNDEF, o=UNDEF, *a):
        if type(p) in (int, float):
            return fstat(p)
        path = full(p)
        st = asar.stat(path)
        if st is None:
            if opt(o, "throwIfNoEntry", True) is False:
                return UNDEF
            raise J.fs_error("ENOENT", "stat", path)
        return make_stats(env, st)

    def unlink(p=UNDEF, *a):
        path = full(p)
        check_write(path, "unlink")
        st = stat_(path, "unlink")
        if st[0] == "dir":
            raise J.fs_error("EPERM", "unlink", path)
        os.remove(path)
        return UNDEF

    def remove_tree(path):
        st = asar.stat(path)
        if st is None:
            return
        if st[0] == "dir":
            for n in os.listdir(path):
                remove_tree(path + "/" + n)
            os.rmdir(path)
        else:
            os.remove(path)

    def rm(p=UNDEF, o=UNDEF, *a):
        path = full(p)
        check_write(path, "rm")
        st = asar.stat(path)
        if st is None:
            if rt.truthy(opt(o, "force", False)):
                return UNDEF
            raise J.fs_error("ENOENT", "rm", path)
        if st[0] == "dir" and not rt.truthy(opt(o, "recursive", False)):
            J.throw("Error", "Path is a directory: rm returned EISDIR (is a directory) " + path,
                    code="ERR_FS_EISDIR")
        try:
            remove_tree(path)
        except OSError as e:
            raise J.fs_error(J.os_code(e), "rm", path)
        return UNDEF

    def rmdir(p=UNDEF, o=UNDEF, *a):
        path = full(p)
        check_write(path, "rmdir")
        if rt.truthy(opt(o, "recursive", False)):
            return rm(p, J.obj(recursive=True, force=True))
        try:
            os.rmdir(path)
        except OSError as e:
            raise J.fs_error(J.os_code(e), "rmdir", path)
        return UNDEF

    def rename(a=UNDEF, b=UNDEF, *x):
        pa, pb = full(a), full(b)
        check_write(pa, "rename")
        check_write(pb, "rename")
        try:
            if asar.stat(pb) is not None and asar.stat(pb)[0] == "file":
                os.remove(pb)
            os.rename(pa, pb)
        except OSError as e:
            raise J.fs_error(J.os_code(e), "rename", pa, pb)
        return UNDEF

    def copy_file(a=UNDEF, b=UNDEF, *x):
        pa, pb = full(a), full(b)
        check_write(pb, "copyfile")
        try:
            data = asar.read(pa)
            with open(pb, "wb") as f:
                f.write(data)
        except OSError as e:
            raise J.fs_error(J.os_code(e), "copyfile", pa, pb)
        return UNDEF

    def cp(a=UNDEF, b=UNDEF, o=UNDEF, *x):
        pa, pb = full(a), full(b)
        st = stat_(pa, "cp")
        if st[0] == "dir":
            if not rt.truthy(opt(o, "recursive", False)):
                J.throw("Error", "Recursive option is required to copy a directory", code="ERR_FS_EISDIR")
            mkdir(pb, J.obj(recursive=True))
            for n in asar.listdir(pa):
                cp(pa + "/" + n, pb + "/" + n, o)
            return UNDEF
        return copy_file(pa, pb)

    def access(p=UNDEF, mode=UNDEF, *a):
        path = full(p)
        stat_(path, "access")
        if mode is not UNDEF and int(rt.to_int(mode)) & 2:
            check_write(path, "access")
        return UNDEF

    def realpath(p=UNDEF, *a):
        path = full(p)
        stat_(path, "lstat")
        return path

    def mkdtemp(prefix=UNDEF, *a):
        from electron import more
        base = full(prefix)
        while True:
            cand = base + "".join("abcdefghijklmnopqrstuvwxyz0123456789"[b % 36] for b in more.random_bytes(6))
            if asar.stat(cand) is None:
                mkdir(cand, J.obj(recursive=True))
                return cand

    def truncate(p=UNDEF, n=UNDEF, *a):
        path = full(p)
        check_write(path, "open")
        data = asar.read(path)[:0 if n is UNDEF else int(rt.to_int(n))]
        with open(path, "wb") as f:
            f.write(data)
        return UNDEF

    # file descriptors: the whole file in memory, written back on close
    fds = {}
    next_fd = [10]

    def open_(p=UNDEF, flags=UNDEF, *a):
        path = full(p)
        fl = "r" if flags is UNDEF else s(flags)
        if fl.startswith(("w", "a")) or "+" in fl:
            check_write(path, "open")
        if fl.startswith("w"):
            data = bytearray()
        else:
            try:
                data = bytearray(asar.read(path))
            except OSError:
                if fl.startswith("r"):
                    raise J.fs_error("ENOENT", "open", path)
                data = bytearray()
        fd = next_fd[0]
        next_fd[0] += 1
        fds[fd] = [path, data, len(data) if fl.startswith("a") else 0, fl != "r", False]
        return fd

    def fd_get(fd):
        f = fds.get(int(rt.to_int(fd)))
        if f is None:
            raise J.fs_error("EBADF", "read", str(fd))
        return f

    def fds_read_all(fd):
        return bytes(fd_get(fd)[1])

    def fds_write(fd, data, pos=None):
        f = fd_get(fd)
        at = f[2] if pos is None else pos
        f[1][at:at + len(data)] = data
        f[2] = at + len(data)
        f[4] = True
        return len(data)

    def read_(fd=UNDEF, buf=UNDEF, off=UNDEF, length=UNDEF, pos=UNDEF, *a):
        f = fd_get(fd)
        if isinstance(off, JSObject):
            o = off
            off, length, pos = opt(o, "offset", 0), opt(o, "length", UNDEF), opt(o, "position", None)
        off = 0 if off is UNDEF else int(rt.to_int(off))
        n = (buf.length - off) if length is UNDEF else int(rt.to_int(length))
        at = f[2] if pos is UNDEF or pos is None else int(rt.to_int(pos))
        chunk = f[1][at:at + n]
        for i, x in enumerate(chunk):
            buf.buf.x[buf.off + off + i] = x
        if pos is UNDEF or pos is None:
            f[2] = at + len(chunk)
        return len(chunk)

    def write_(fd=UNDEF, d=UNDEF, off=UNDEF, length=UNDEF, pos=UNDEF, *a):
        b = J.bytes_of(d)
        if b is None:
            return fds_write(fd, s(d).encode("utf-8"), None if type(off) not in (int, float) else int(off))
        o = 0 if off is UNDEF else int(rt.to_int(off))
        n = len(b) - o if length is UNDEF else int(rt.to_int(length))
        return fds_write(fd, b[o:o + n], None if pos is UNDEF or pos is None else int(rt.to_int(pos)))

    def close_(fd=UNDEF, *a):
        f = fds.pop(int(rt.to_int(fd)), None)
        if f is not None and f[4]:
            with open(f[0], "wb") as out:
                out.write(bytes(f[1]))
        return UNDEF

    def fstat(fd=UNDEF, *a):
        f = fd_get(fd)
        return make_stats(env, ("file", len(f[1]), 0))

    sync = {"readFile": read_file, "writeFile": write_file, "mkdir": mkdir, "readdir": readdir,
            "stat": stat, "lstat": stat, "unlink": unlink, "rm": rm, "rmdir": rmdir, "rename": rename,
            "copyFile": copy_file, "cp": cp, "access": access, "realpath": realpath, "mkdtemp": mkdtemp,
            "truncate": truncate, "open": open_, "read": read_, "write": write_, "close": close_, "fstat": fstat,
            "appendFile": lambda p=UNDEF, d=UNDEF, o=UNDEF, *a: write_file(p, d, o, mode="ab"),
            "chmod": lambda *a: UNDEF, "chown": lambda *a: UNDEF, "utimes": lambda *a: UNDEF,
            "fsync": lambda *a: UNDEF, "fdatasync": lambda *a: UNDEF, "futimes": lambda *a: UNDEF,
            "lutimes": lambda *a: UNDEF, "lchown": lambda *a: UNDEF,
            "readlink": lambda p=UNDEF, *a: _raise(J.fs_error("EINVAL", "readlink", full(p))),
            "symlink": lambda a=UNDEF, b=UNDEF, *x: _raise(J.fs_error("EPERM", "symlink", full(a))),
            "link": lambda a=UNDEF, b=UNDEF, *x: copy_file(a, b),
            "opendir": lambda p=UNDEF, *a: _dir_obj(env, readdir(p, J.obj(withFileTypes=True)), full(p))}
    fs = J.new()
    promises = J.new()
    for name in sync:
        f = sync[name]
        fs.define(name + "Sync", func(f, name + "Sync"))

        def cb_version(*args, f=f):
            args = list(args)
            cb = args.pop() if args and isinstance(args[-1], JSFunction) else None
            try:
                r = f(*args)
                err = None
            except rt.JSThrow as e:
                err, r = e.value, UNDEF
            if cb is not None:
                env.add_timer(J.func(lambda *x: (cb.info.code(cb, UNDEF, err, r) if err is None else
                                                 cb.info.code(cb, UNDEF, err))), 0, (), False)
            return UNDEF
        fs.define(name, func(cb_version, name))

        def pr_version(*args, f=f):
            try:
                return J.resolved(f(*args))
            except rt.JSThrow as e:
                return J.rejected(e.value)
        if name not in ("read", "write", "close", "fstat", "open"):
            promises.define(name, func(pr_version, name))
    promises.define("open", func(lambda p=UNDEF, fl=UNDEF, *a: _file_handle(env, sync, p, fl), "open"))
    promises.define("constants", _constants())
    fs.define("existsSync", func(exists, "existsSync"))

    def exists_cb(p=UNDEF, cb=UNDEF, *a):
        v = exists(p)
        if isinstance(cb, JSFunction):
            env.add_timer(J.func(lambda *x: cb.info.code(cb, UNDEF, v)), 0, (), False)
        return UNDEF
    fs.define("exists", func(exists_cb, "exists"))
    hidden(fs.get("realpathSync"), "native", fs.get("realpathSync"))
    hidden(fs.get("realpath"), "native", fs.get("realpath"))
    fs.define("promises", promises)
    fs.define("constants", _constants())
    for k in ("F_OK", "R_OK", "W_OK", "X_OK"):
        fs.define(k, _constants().get(k))
    fs.define("Stats", J.klass("Stats", lambda this, *a: None)[0])
    fs.define("Dirent", J.klass("Dirent", lambda this, *a: None)[0])

    def watch(*a):
        w = new_emitter(env)
        method(w, "close", lambda this, *x: UNDEF)
        method(w, "ref", lambda this, *x: this)
        method(w, "unref", lambda this, *x: this)
        return w
    fs.define("watch", func(watch, "watch"))
    fs.define("watchFile", func(lambda *a: watch(), "watchFile"))
    fs.define("unwatchFile", func(lambda *a: UNDEF, "unwatchFile"))
    fs.define("createReadStream", func(lambda p=UNDEF, o=UNDEF, *a: _read_stream(env, read_file, p, o),
                                       "createReadStream"))
    fs.define("createWriteStream", func(lambda p=UNDEF, o=UNDEF, *a: _write_stream(env, write_file, p, o),
                                        "createWriteStream"))
    return fs


def _raise(e):
    raise e


def _constants():
    return J.obj(F_OK=0, R_OK=4, W_OK=2, X_OK=1, O_RDONLY=0, O_WRONLY=1, O_RDWR=2, O_CREAT=0x100, O_EXCL=0x400,
                 O_TRUNC=0x200, O_APPEND=8, S_IFMT=0o170000, S_IFREG=0o100000, S_IFDIR=0o40000,
                 COPYFILE_EXCL=1, COPYFILE_FICLONE=2, UV_FS_O_FILEMAP=0)


def _dir_obj(env, entries, path):
    d = J.new()
    it = [0]

    def read_sync(this, *a):
        if it[0] >= len(entries.a):
            return None
        it[0] += 1
        return entries.a[it[0] - 1]
    J.methods(d, {"readSync": read_sync, "read": lambda this, *a: J.resolved(read_sync(this)),
                  "closeSync": lambda this, *a: UNDEF, "close": lambda this, *a: J.resolved()})
    d.define("path", path)
    return d


def _file_handle(env, sync, p, flags):
    try:
        fd = sync["open"](p, flags)
    except rt.JSThrow as e:
        return J.rejected(e.value)
    h = J.new()
    h.define("fd", fd)

    def wrap(f):
        def m(this, *a):
            try:
                return J.resolved(f(*a))
            except rt.JSThrow as e:
                return J.rejected(e.value)
        return m
    J.methods(h, {"readFile": wrap(lambda o=UNDEF, *a: sync["readFile"](fd, o)),
                  "writeFile": wrap(lambda d=UNDEF, o=UNDEF, *a: sync["write"](fd, d)),
                  "write": wrap(lambda *a: sync["write"](fd, *a)),
                  "read": wrap(lambda *a: J.obj(bytesRead=sync["read"](fd, *a), buffer=a[0] if a else UNDEF)),
                  "stat": wrap(lambda *a: sync["fstat"](fd)), "close": wrap(lambda *a: sync["close"](fd)),
                  "sync": wrap(lambda *a: UNDEF), "truncate": wrap(lambda *a: UNDEF)})
    return J.resolved(h)


def _read_stream(env, read_file, p, o):
    from electron import more
    st = more.new_readable(env)
    st.define("path", p)
    enc = enc_of(o, None)

    def go(*a):
        try:
            data = read_file(p, enc if enc else UNDEF)
        except rt.JSThrow as e:
            ee_emit(st, "error", e.value)
            return UNDEF
        ee_emit(st, "open", 3)
        ee_emit(st, "ready")
        more.readable_push(st, data)
        more.readable_push(st, None)
        return UNDEF
    env.add_timer(J.func(go), 0, (), False)
    return st


def _write_stream(env, write_file, p, o):
    from electron import more
    chunks = []
    flags = opt(o, "flags", "w")
    if type(flags) is str and flags.startswith("a"):
        chunks.append(None)

    def write(chunk):
        b = J.bytes_of(chunk)
        chunks.append(b if b is not None else s(chunk).encode("utf-8"))

    def final():
        append = chunks and chunks[0] is None
        data = b"".join(c for c in chunks if c is not None)
        write_file(p, J.u8(data), J.obj(flag="a" if append else "w"))
    st = more.new_writable(env, write, final)
    st.define("path", p)
    st.define("bytesWritten", 0)
    env.add_timer(J.func(lambda *a: ee_emit(st, "open", 3)), 0, (), False)
    return st


# ---- module ----

def make_module(env):
    def init(this, id_=UNDEF, parent=UNDEF, *a):
        this.define("id", id_)
        this.define("exports", J.new())
    C, proto = J.klass("Module", init)

    def create_require(filename=UNDEF, *a):
        f = N.host_path(filename)
        m = env.new_module(f if not f.endswith("/") else f + "index.js", None)
        return m.get("require")
    names = [n for n in sorted(env.makers) if not n.startswith("_")]
    for name, v in (("createRequire", func(create_require, "createRequire", 1)),
                    ("builtinModules", J.to_js(names)),
                    ("isBuiltin", func(lambda n=UNDEF, *a: env.is_builtin(s(n)), "isBuiltin", 1)),
                    ("_cache", env.cache), ("_extensions", J.obj()), ("globalPaths", JSArray([])),
                    ("_resolveFilename", func(lambda r=UNDEF, parent=UNDEF, *a: env.resolve_file(
                        s(r), N.dirname(s(parent.get("filename"))) if isinstance(parent, JSObject) else env.cwd),
                        "_resolveFilename")),
                    ("_load", func(lambda r=UNDEF, parent=UNDEF, *a: env.require_from(
                        r, N.dirname(s(parent.get("filename"))) if isinstance(parent, JSObject) else env.cwd),
                        "_load")),
                    ("wrap", func(lambda src=UNDEF, *a: "(function (exports, require, module, __filename, "
                                  "__dirname) { " + s(src) + "\n});", "wrap")),
                    ("_nodeModulePaths", func(lambda d=UNDEF, *a: JSArray([s(d) + "/node_modules"]), "")),
                    ("syncBuiltinESMExports", func(lambda *a: UNDEF, "")),
                    ("register", func(lambda *a: UNDEF, "register")),
                    ("enableCompileCache", func(lambda *a: J.obj(), ""))):
        hidden(C, name, v)
    hidden(C, "Module", C)
    method(proto, "require", lambda this, r=UNDEF, *a: env.require_from(r, N.dirname(s(this.get("filename"))), this))
    return C
