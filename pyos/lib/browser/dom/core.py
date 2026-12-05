# The pieces every part of the DOM uses: the node object, the classes page
# scripts see (made once as templates, copied for each page so one page's
# changes to HTMLElement.prototype never reach the next), and small helpers
# to make JavaScript values from Python.
from js import rt
from js.rt import (UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, R, OBJECT_PROTO, FUNCTION_PROTO,
                   to_str, throw_type)
from js.interp import native_fn, new_promise, settle, resolve_promise, FULFILLED, REJECTED
from js.rt import FuncInfo


class State:
    """The page whose scripts are running (one at a time; each page has its own realm, see js/realm.py)."""
    w = None


S = State


class DNode(JSObject):
    """A node of the page as scripts see it: element, text, comment, fragment, document."""
    # defaults live on the class: a text node only stores what it uses
    nt = 1                  # nodeType
    parent = None
    kids = ()               # the children (a list for nodes that can have them)
    jkids = None            # childNodes: a JavaScript array over kids (live)
    data = ""               # text and comments
    tag = ""                # elements: localName
    tname = ""              # tagName
    ns = None
    attrs = None            # {name: value}
    val = None              # an input's value, when set by a script or the user
    chk = None              # a checkbox's checked, when set
    sel = None              # an option's selected
    shadow = None
    content = None          # <template>: its fragment
    cl = None               # classList
    st = None               # style
    ran = False             # a <script> that already ran
    host = None             # a shadow root's element
    hn = None               # the browser's html.Node for this element (after the last sync)
    name = ""               # nodeName for non-elements

    def __init__(self, proto, nt):
        JSObject.__init__(self, proto)
        self.nt = nt


class Listeners:
    """An event target's listeners: {type: [[fn, capture, once], ...]}."""
    __slots__ = ("d",)

    def __init__(self):
        self.d = {}


# ---- classes ----

ORDER = []
SPECS = {}


def _illegal(F, this, *a):
    throw_type("Illegal constructor")


class Spec:
    """A class page scripts see: its constructor, prototype members and static members."""

    def __init__(self, name, parent=None, ctor=None, n=0, guard=None, base=None):
        self.name = name
        self.parent = parent            # the name of another Spec
        self.base = base                # or a function () -> (proto, ctor) of a built-in parent
        self.guard = guard              # the Python class `this` must be, for methods
        self.tmpl = JSObject(None)
        self.stat = JSObject(None)
        self.info = FuncInfo(ctor or _illegal, name, n, "native", True)

    def m(self, name, n=0, static=False, raw=False):
        """Decorator: a method. f(this, *args), or with raw f(F, this, *args)."""
        def deco(f):
            if raw:
                code = f
            else:
                guard = self.guard
                if guard is None:
                    def code(F, this, *a):
                        return f(this, *a)
                else:
                    def code(F, this, *a):
                        if not isinstance(this, guard):
                            throw_type("Illegal invocation")
                        return f(this, *a)
            hidden(self.stat if static else self.tmpl, name, native_fn(code, name if type(name) is str else
                                                                       "[%s]" % name.desc, n))
            return f
        return deco

    def get(self, name, setter=None):
        """Decorator: an accessor; the getter is f(this), the setter setter(this, v)."""
        def deco(f):
            self.acc(name, f, setter)
            return f
        return deco

    def acc(self, name, fget, fset=None, static=False):
        guard = self.guard

        def g(F, this, *a):
            if guard is not None and not isinstance(this, guard):
                throw_type("Illegal invocation")
            return fget(this)
        s = None
        if fset is not None:
            def s(F, this, v=UNDEF, *a):
                if guard is not None and not isinstance(this, guard):
                    throw_type("Illegal invocation")
                fset(this, v)
                return UNDEF
        o = self.stat if static else self.tmpl
        if name not in o.p:
            o.ks.append(name)
        o.p[name] = Slot(acc=True, get=native_fn(g, "get " + name, 0),
                         set=native_fn(s, "set " + name, 1) if s is not None else None, e=False)

    def const(self, name, v, static=True):
        o = self.stat if static else self.tmpl
        if name not in o.p:
            o.ks.append(name)
        o.p[name] = Slot(v, e=True, w=False, c=False)


def cls(name, parent=None, ctor=None, n=0, guard=None, base=None):
    s = Spec(name, parent, ctor, n, guard, base)
    if parent is not None and guard is None:
        s.guard = SPECS[parent].guard
    SPECS[name] = s
    ORDER.append(s)
    return s


def hidden(o, name, v):
    """A non-enumerable property (as methods are)."""
    if name not in o.p:
        o.ks.append(name)
    o.p[name] = Slot(v, e=False)


def _copy(src, dst):
    for k in src.ks:
        v = src.p[k]
        if type(v) is Slot:
            v = Slot(v.v, v.get, v.set, v.acc, v.e, v.w, v.c)
        if k not in dst.p:
            dst.ks.append(k)
        dst.p[k] = v


def build_classes(w):
    """This page's copies of the classes: w.protos[name], w.ctors[name]."""
    protos, ctors = w.protos, w.ctors
    for s in ORDER:
        if s.parent is not None:
            pp, pc = protos[s.parent], ctors[s.parent]
        elif s.base is not None:
            pp, pc = s.base()
        else:
            pp, pc = OBJECT_PROTO, FUNCTION_PROTO
        proto = JSObject(pp)
        _copy(s.tmpl, proto)
        C = JSFunction(s.info, None, None, pc)
        C.p["prototype"] = Slot(proto, e=False, w=False, c=False)
        C.ks.append("prototype")
        _copy(s.stat, C)
        proto.p["constructor"] = Slot(C, e=False)
        proto.ks.append("constructor")
        protos[s.name] = proto
        ctors[s.name] = C


def new_this(default_name):
    """In a constructor: the prototype `new` asked for (a subclass's), or throw when called without new."""
    nt = rt.take_newtarget()
    if nt is UNDEF:
        throw_type("Failed to construct '%s': Please use the 'new' operator" % default_name)
    p = nt.get("prototype")
    return p if isinstance(p, JSObject) else S.w.protos[default_name]


# ---- values ----

def fn(code, name="", n=0):
    """A native function: code(F, this, *args)."""
    return native_fn(code, name, n)


def f0(value=UNDEF):
    """A function that ignores its arguments and returns value."""
    return native_fn(lambda F, this, *a: value, "", 0)


def obj(*kv):
    return rt.obj(*kv)


def arr(items):
    return JSArray(items)


def opt(o, k, default=UNDEF):
    """o[k] when o is an object (options bags)."""
    if isinstance(o, JSObject):
        return o.get(k)
    return default


def s(v):
    """String(v)."""
    return v if type(v) is str else to_str(v)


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


def dom_error(name, msg):
    """A DOMException (a page script can catch it and read .name)."""
    w = S.w
    e = JSObject(w.protos["DOMException"])
    e.define("message", msg)
    e.define("name", name)
    e.p["stack"] = Slot("", e=False)
    e.ks.append("stack")
    return e


def throw_dom(name, msg):
    raise rt.JSThrow(dom_error(name, msg))


def to_js(v):
    """A Python value (from json.loads, or a dict of ours) -> a JavaScript value."""
    t = type(v)
    if t is dict:
        o = JSObject(OBJECT_PROTO)
        p, ks = o.p, o.ks
        for k, x in v.items():
            if k not in p:
                ks.append(k)
            p[k] = to_js(x)
        return o
    if t is list or t is tuple:
        return JSArray([to_js(x) for x in v])
    if t is int:
        return v if -rt.MAX_SAFE <= v <= rt.MAX_SAFE else float(v)
    return v


def to_py(v):
    """A JavaScript value -> plain Python (objects become dicts of their own enumerable keys)."""
    if v is UNDEF:
        return None
    if type(v) is JSArray:
        return [to_py(x) for x in v.a]
    if isinstance(v, JSFunction):
        return None
    if isinstance(v, JSObject):
        return {k: to_py(v.get(k)) for k in rt.own_enum_keys(v)}
    return v


def report(e):
    """A page script's exception that nobody caught: to the page's console."""
    w = S.w
    if w is None:
        return
    v = e.value if isinstance(e, rt.JSThrow) else rt.catch(e)
    try:
        text = to_str(v)
        if isinstance(v, JSObject):
            st = v.get("stack")
            if type(st) is str and st:
                text += "\n" + st
    except Exception:
        text = "Error"
    w.host_error(text)


def guarded(f, this, *args):
    """Call a page's function; its exceptions go to the console (as browsers do with listeners and timers)."""
    try:
        return f.info.code(f, this, *args)
    except rt.JSThrow as e:
        report(e)
    except RecursionError as e:
        report(e)
    except MemoryError as e:
        report(e)
    except Exception as e:          # a bug in the DOM: logged, the page goes on
        report(e)
    return UNDEF


try:
    RecursionError
except NameError:                   # MicroPython
    RecursionError = RuntimeError


def microtask(pyf):
    """Run pyf() as a promise job (after the current script, before timers)."""
    R.jobs.append((pyf, None, None))


def kebab(name):
    """backgroundColor -> background-color (custom properties are kept as they are)."""
    if name[:2] == "--":
        return name
    out = []
    for c in name:
        if "A" <= c <= "Z":
            out.append("-")
            out.append(c.lower())
        else:
            out.append(c)
    r = "".join(out)
    if r[:7] == "webkit-" or r[:4] == "moz-" or r[:3] == "ms-":
        r = "-" + r
    return r


def camel(name):
    """data-foo-bar -> fooBar."""
    parts = name.split("-")
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])
