# Small helpers to build the JavaScript values Node's and Electron's modules
# are made of, from Python: objects with native methods, classes scripts can
# extend (`class Win extends BrowserWindow`, `util.inherits(X, EventEmitter)`),
# bytes as Uint8Array, Node-style errors, and Python <-> JS data.
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, OBJECT_PROTO, FUNCTION_PROTO, R
from js.interp import native_fn, new_promise, settle, resolve_promise, then_native, FULFILLED, REJECTED


def s(v):
    return v if type(v) is str else rt.to_str(v)


def hidden(o, name, v):
    """A non-enumerable property (as methods are)."""
    if name not in o.p:
        o.ks.append(name)
    o.p[name] = Slot(v, e=False)


def store(box, key, v):
    """box[key] = v as an expression (MicroPython's lists have no __setitem__)."""
    box[key] = v


def put(o, name, v):
    """A plain enumerable property."""
    o.define(name, v)


def getter(o, name, f, setf=None):
    """An accessor: f(this) and setf(this, v)."""
    g = native_fn(lambda F, this, *a: f(this), "get " + name, 0)
    st = None
    if setf is not None:
        def code(F, this, v=UNDEF, *a):
            setf(this, v)
            return UNDEF
        st = native_fn(code, "set " + name, 1)
    if name not in o.p:
        o.ks.append(name)
    o.p[name] = Slot(acc=True, get=g, set=st, e=False)


def method(o, name, f, n=0):
    """o.name = a native function f(this, *args)."""
    hidden(o, name, native_fn(lambda F, this, *a: f(this, *a), name, n))


def methods(o, table):
    """Several methods: {name: f(this, *args)}."""
    for name in table:
        method(o, name, table[name])
    return o


def func(f, name="", n=0):
    """A native function that ignores `this`: f(*args)."""
    return native_fn(lambda F, this, *a: f(*a), name, n)


def new(proto=None):
    return JSObject(OBJECT_PROTO if proto is None else proto)


def obj(d=None, **kw):
    """A plain object from Python keyword values (already JS values)."""
    o = JSObject(OBJECT_PROTO)
    if d:
        for k in d:
            o.define(k, d[k])
    for k in kw:
        o.define(k, kw[k])
    return o


def module(table):
    """A module's exports: {name: native function or value}; callables become functions."""
    o = JSObject(OBJECT_PROTO)
    for k in table:
        v = table[k]
        if callable(v) and not isinstance(v, JSObject):
            v = func(v, k)
        o.define(k, v)
    return o


def klass(name, init, proto_parent=None, ctor_parent=None, n=0, call_ok=False):
    """A constructor scripts can call with new and extend.
    init(this, *args) fills the new object (made with the subclass's prototype).
    With call_ok, calling it on an existing `this` (old-style EventEmitter.call(this)) also works."""
    proto = JSObject(OBJECT_PROTO if proto_parent is None else proto_parent)

    def code(F, this, *args):
        if this is MISSING:
            nt = rt.take_newtarget()
            p = nt.get("prototype") if isinstance(nt, JSObject) else proto
            this = JSObject(p if isinstance(p, JSObject) else proto)
            init(this, *args)
            return this
        if call_ok and isinstance(this, JSObject):
            init(this, *args)
            return UNDEF
        if call_ok:
            o = JSObject(proto)
            init(o, *args)
            return o
        rt.throw_type("Class constructor %s cannot be invoked without 'new'" % name)
    C = native_fn(code, name, n, True, ctor_parent)
    C.p["prototype"] = Slot(proto, e=False, w=False, c=False)
    C.ks.append("prototype")
    hidden(proto, "constructor", C)
    return C, proto


def call(f, this, *args):
    if isinstance(f, JSFunction):
        return f.info.code(f, this, *args)
    rt.throw_type("%s is not a function" % rt._show(f))


def callable_(v):
    return isinstance(v, JSFunction)


# ---- errors ----

def error(kind, msg, **props):
    e = rt.make_error(kind, msg)
    for k in props:
        e.define(k, props[k])
    return e


def throw(kind, msg, **props):
    raise rt.JSThrow(error(kind, msg, **props))


ERRNO = {2: "ENOENT", 13: "EACCES", 17: "EEXIST", 20: "ENOTDIR", 21: "EISDIR", 39: "ENOTEMPTY", 1: "EPERM",
         22: "EINVAL", 28: "ENOSPC", 5: "EIO", 9: "EBADF", 38: "ENOSYS"}
TEXT = {"ENOENT": "no such file or directory", "EACCES": "permission denied", "EEXIST": "file already exists",
        "ENOTDIR": "not a directory", "EISDIR": "illegal operation on a directory", "ENOTEMPTY": "directory not empty",
        "EPERM": "operation not permitted", "EINVAL": "invalid argument", "ENOSPC": "no space left on device",
        "EIO": "i/o error", "EBADF": "bad file descriptor", "ENOSYS": "function not implemented"}
NUM = {v: k for k, v in ERRNO.items()}


def fs_error(code, syscall, path, dest=None):
    msg = "%s: %s, %s '%s'" % (code, TEXT.get(code, code), syscall, path)
    if dest is not None:
        msg += " -> '%s'" % dest
    e = error("Error", msg, errno=-NUM.get(code, 5), code=code, syscall=syscall, path=path)
    if dest is not None:
        e.define("dest", dest)
    return rt.JSThrow(e)


def os_code(ex):
    """The Node error code for a Python OSError (or our archive's errors, which start with it)."""
    a = getattr(ex, "args", ())
    if a and type(a[0]) is int:
        return ERRNO.get(a[0], "EIO")
    text = str(ex)
    head = text.split(":", 1)[0].strip()
    if head in TEXT:
        return head
    if "No such file" in text or "ENOENT" in text:
        return "ENOENT"
    return "EIO"


# ---- data ----

def to_js(v):
    """Python data (dicts, lists, str, numbers, bytes) -> JavaScript."""
    t = type(v)
    if v is None:
        return None
    if t is dict:
        o = JSObject(OBJECT_PROTO)
        for k in v:
            o.define(str(k), to_js(v[k]))
        return o
    if t is list or t is tuple:
        return JSArray([to_js(x) for x in v])
    if t is int:
        return v if -rt.MAX_SAFE <= v <= rt.MAX_SAFE else float(v)
    if t is bytes or t is bytearray:
        return u8(v)
    return v


def to_py(v, depth=0):
    """JavaScript -> plain Python (objects: their own enumerable keys)."""
    if v is UNDEF:
        return None
    if depth > 40:
        return None
    if type(v) is JSArray:
        return [to_py(x, depth + 1) for x in v.a]
    if isinstance(v, JSFunction):
        return None
    b = bytes_of(v)
    if b is not None:
        return b
    if isinstance(v, JSObject):
        return {k: to_py(v.get(k), depth + 1) for k in rt.own_enum_keys(v) if type(k) is str}
    if type(v) is float and v == int(v) and -9e15 < v < 9e15:
        return int(v)
    return v


def array(items):
    return JSArray(list(items))


def u8(data, proto=None):
    """A Uint8Array over a copy of the bytes (with `proto`: a Buffer)."""
    from js import builtins2
    a = rt.construct(builtins2.TYPED_CTORS["Uint8Array"], [builtins2.new_buffer(bytearray(data))])
    if proto is not None:
        a.proto = proto
    return a


def bytes_of(v):
    """The bytes of a typed array, ArrayBuffer or DataView; None for anything else."""
    from js import builtins2
    if isinstance(v, builtins2.TypedArray):
        return bytes(v.buf.x[v.off:v.off + v.length * v.size])
    if isinstance(v, JSObject) and v.cls == "ArrayBuffer" and isinstance(v.x, (bytes, bytearray)):
        return bytes(v.x)
    if isinstance(v, JSObject) and v.cls == "DataView":
        buf = v.get("buffer")
        if isinstance(buf, JSObject) and isinstance(buf.x, (bytes, bytearray)):
            off = int(rt.to_int(v.get("byteOffset")))
            return bytes(buf.x[off:off + int(rt.to_int(v.get("byteLength")))])
    return None


def json_text(v):
    """JSON.stringify(v) (None when it gives undefined)."""
    from js import builtins
    r = builtins.json_stringify(None, None, v)
    return None if r is UNDEF else r


def json_value(text):
    from js import builtins
    if text is None:
        return UNDEF
    return builtins.json_parse(None, None, text)


# ---- promises ----

def resolved(v=UNDEF):
    p = new_promise()
    resolve_promise(p, v)
    return p


def rejected(e):
    p = new_promise()
    settle(p, REJECTED, e)
    return p


def pending():
    return new_promise()


def resolve(p, v):
    resolve_promise(p, v)


def reject(p, e):
    settle(p, REJECTED, e)


def when(v, ok, err):
    """ok(value) / err(reason) once v (a promise or a plain value) settles."""
    if isinstance(v, JSObject) and type(v.x).__name__ == "PromiseState":
        then_native(v, ok, err)
    elif isinstance(v, JSObject) and isinstance(v.get("then"), JSFunction):
        p = new_promise()
        resolve_promise(p, v)
        then_native(p, ok, err)
    else:
        ok(v)


def microtask(pyf):
    R.jobs.append((pyf, None, None))


def error_text(v):
    """An exception value as text, with its stack."""
    try:
        if isinstance(v, JSObject):
            name = v.get("name")
            msg = v.get("message")
            text = "%s: %s" % (s(name) if name is not UNDEF else "Error", s(msg) if msg is not UNDEF else "")
            st = v.get("stack")
            if type(st) is str and st and st not in text:
                text += "\n" + st
            return text
        return "Uncaught " + rt.to_str(v)
    except Exception:
        return "Error"
