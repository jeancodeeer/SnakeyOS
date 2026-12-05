# Realms: every page (every js.Context) has its own global object and its own built-ins, so a page that
# adds to Array.prototype or replaces window.fetch changes nothing for the other tabs or the next page.
#
# The built-in objects (prototypes, constructors, their methods, Math, JSON...) stay the same Python
# objects in every realm: the engine keeps naming them directly (rt.ARRAY_PROTO, builtins.MATH...).
# What a realm owns is their contents: the property table, the key order, the prototype, whether
# they can grow and their internal data. Entering a realm swaps those in (five pointers per built-in);
# a new realm starts from copies of the contents the built-ins had right after they were installed.
#
#   r = realm.new()       a fresh realm (the copies: a few hundred small tables)
#   realm.enter(r)        make it the running one (nothing to do if it already is)
#   realm.drop(r)         forget it (a closed page)
from js import rt
from js.rt import R, JSObject, JSArray, JSFunction, Slot

_OBJS = []          # the built-in objects
_ARRS = []          # the arrays among them (Array.prototype): their elements belong to the realm too
_PRISTINE = []      # per built-in: (p, ks, proto, ext, x) as installed, never live
_SLOTS = []         # per built-in: the keys whose values are Slots (they change in place: copied)
_ARR0 = []          # the arrays' elements as installed
_cur = [None]


class Realm:
    __slots__ = ("st", "arrs", "lex", "jobs", "tmpl", "dead")

    def __init__(self):
        self.st = None
        self.arrs = None
        self.lex = {}           # the top-level let/const/class
        self.jobs = []          # waiting promise reactions
        self.tmpl = {}          # template-literal string arrays (one per call site)
        self.dead = False


def _walk(roots):
    """Every JS object reachable from roots."""
    seen = {}
    out = []
    stack = list(roots)
    while stack:
        o = stack.pop()
        if id(o) in seen:
            continue
        seen[id(o)] = True
        out.append(o)
        if o.proto is not None:
            stack.append(o.proto)
        for k in o.p:
            v = o.p[k]
            if type(v) is Slot:
                for w in (v.v, v.get, v.set):
                    if isinstance(w, JSObject):
                        stack.append(w)
            elif isinstance(v, JSObject):
                stack.append(v)
        if isinstance(o.x, JSObject):
            stack.append(o.x)
        if isinstance(o, JSFunction):
            for w in (o.home, o.this, o.bound):
                if isinstance(w, JSObject):
                    stack.append(w)
        if isinstance(o, JSArray):
            for w in o.a:
                if isinstance(w, JSObject):
                    stack.append(w)
    return out


def _module_objects(mods):
    """JS objects the engine keeps in module globals (prototypes not reachable from the global object)."""
    out = []
    for m in mods:
        for name in dir(m):
            v = getattr(m, name)
            if isinstance(v, JSObject):
                out.append(v)
            elif type(v) in (list, tuple):
                for w in v:
                    if isinstance(w, JSObject):
                        out.append(w)
            elif type(v) is dict:
                for w in v.values():
                    if isinstance(w, JSObject):
                        out.append(w)
    return out


def _copy_table(p, keys):
    p = dict(p)
    for k in keys:
        s = p[k]
        p[k] = Slot(s.v, s.get, s.set, s.acc, s.e, s.w, s.c)
    return p


def setup(mods):
    """Called once the built-ins are installed: remember them and their contents."""
    objs = _walk([R.glob] + _module_objects(mods))
    _OBJS[:] = objs
    for o in objs:
        keys = [k for k in o.ks if type(o.p.get(k)) is Slot]
        _SLOTS.append(keys)
        _PRISTINE.append((_copy_table(o.p, keys), list(o.ks), o.proto, o.ext, o.x))
        if isinstance(o, JSArray):
            _ARRS.append(o)
            _ARR0.append(list(o.a))


def new():
    """A fresh realm: copies of the built-ins' contents as installed."""
    r = Realm()
    st = []
    add = st.append
    for t, keys in zip(_PRISTINE, _SLOTS):
        p = t[0]
        if keys:
            p = dict(p)
            for k in keys:
                s = p[k]
                p[k] = Slot(s.v, s.get, s.set, s.acc, s.e, s.w, s.c)
        else:
            p = dict(p) if p else {}
        add((p, list(t[1]), t[2], t[3], t[4]))
    r.st = st
    r.arrs = [list(a) for a in _ARR0]
    return r


def current():
    return _cur[0]


def enter(r):
    """Make r the running realm."""
    cur = _cur[0]
    if cur is r:
        return False
    objs = _OBJS
    if cur is not None and not cur.dead:
        cur.st = [(o.p, o.ks, o.proto, o.ext, o.x) for o in objs]
        cur.arrs = [a.a for a in _ARRS]
    for o, t in zip(objs, r.st):
        o.p, o.ks, o.proto, o.ext, o.x = t
    for a, items in zip(_ARRS, r.arrs):
        a.a = items
    r.st = None             # live now: the objects hold it
    r.arrs = None
    R.lex = r.lex
    R.jobs = r.jobs
    _cur[0] = r
    return True


def drop(r):
    r.dead = True
    r.st = None
    r.arrs = None
    r.jobs[:] = []
    r.lex = {}
    r.tmpl = {}


def count():
    return len(_OBJS)
