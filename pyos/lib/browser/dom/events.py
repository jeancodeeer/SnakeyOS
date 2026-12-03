# Events: EventTarget (listeners, capture and bubbling) and the Event classes.
from js import rt
from js.rt import UNDEF, JSObject, JSFunction, truthy, throw_type
from browser.dom.core import S, DNode, Listeners, cls, new_this, guarded, opt, s, report


class Ev(JSObject):
    """An event: its fields are plain properties (pages set them too); the stop flags are here."""
    stop = False
    stopnow = False

    def __init__(self, proto):
        JSObject.__init__(self, proto)


# ---- EventTarget ----

def _et_ctor(F, this, *a):
    return JSObject(new_this("EventTarget"))


EventTarget = cls("EventTarget", ctor=_et_ctor)


def _capture(opts):
    if type(opts) is bool:
        return opts
    return truthy(opt(opts, "capture", False))


def listeners(t, make=False):
    x = t.x
    if type(x) is Listeners:
        return x.d
    if make and x is None:
        L = Listeners()
        t.x = L
        return L.d
    return None


@EventTarget.m("addEventListener", 2)
def add_listener(this, kind=UNDEF, f=UNDEF, opts=UNDEF, *_):
    if not isinstance(f, JSObject) or not isinstance(this, JSObject):
        return UNDEF
    kind = s(kind)
    cap = _capture(opts)
    once = isinstance(opts, JSObject) and truthy(opts.get("once"))
    if isinstance(opts, JSObject):
        sig = opts.get("signal")
        if isinstance(sig, JSObject):
            def gone(F, t, *a):
                remove_listener(this, kind, f, cap)
                return UNDEF
            add_listener(sig, "abort", rt_fn(gone))
    d = listeners(this, True)
    if d is None:
        return UNDEF
    lst = d.get(kind)
    if lst is None:
        lst = d[kind] = []
    for l in lst:
        if l[0] is f and l[1] == cap:
            return UNDEF
    lst.append([f, cap, once])
    return UNDEF


def rt_fn(code):
    from js.interp import native_fn
    return native_fn(code, "", 0)


@EventTarget.m("removeEventListener", 2)
def remove_listener(this, kind=UNDEF, f=UNDEF, opts=UNDEF, *_):
    d = listeners(this) if isinstance(this, JSObject) else None
    if not d:
        return UNDEF
    kind = s(kind)
    cap = _capture(opts)
    lst = d.get(kind)
    if lst:
        d[kind] = [l for l in lst if not (l[0] is f and l[1] == cap)]
    return UNDEF


def fire(t, ev, capture_phase):
    """The listeners of one target for one phase."""
    kind = ev.get("type")
    d = listeners(t)
    lst = d.get(kind) if d else None
    ev.put("currentTarget", t)
    if lst:
        phase = ev.get("eventPhase")
        for l in list(lst):
            if phase != 2 and l[1] != capture_phase:
                continue
            if l[2]:
                remove_listener(t, kind, l[0], l[1])
            f = l[0]
            if isinstance(f, JSFunction):
                guarded(f, t, ev)
            else:
                h = f.get("handleEvent")
                if isinstance(h, JSFunction):
                    guarded(h, f, ev)
            if ev.stopnow:
                return
    if not capture_phase and isinstance(kind, str):
        prop = t.get("on" + kind)
        if isinstance(prop, JSFunction):
            if guarded(prop, t, ev) is False:
                prevent(ev)


def prevent(ev):
    if truthy(ev.get("cancelable")):
        ev.put("defaultPrevented", True)


def dispatch(t, ev):
    """dispatchEvent: capture down to the target, the target, then bubbling up."""
    if not isinstance(ev, Ev):
        throw_type("Failed to execute 'dispatchEvent': parameter 1 is not of type 'Event'")
    w = S.w
    ev.put("target", t)
    path = []
    if type(t) is DNode:
        n = t.parent
        while n is not None:
            path.append(n)
            n = n.parent
        if path and path[-1] is w.doc:
            path.append(w.g)
        elif t is w.doc:
            path.append(w.g)
    ev.stop = ev.stopnow = False
    ev.put("eventPhase", 1)
    i = len(path) - 1
    while i >= 0 and not ev.stop:
        fire(path[i], ev, True)
        i -= 1
    ev.put("eventPhase", 2)
    if not ev.stop:
        fire(t, ev, False)
    ev.put("eventPhase", 3)
    if truthy(ev.get("bubbles")):
        for n in path:
            if ev.stop:
                break
            fire(n, ev, False)
    ev.put("eventPhase", 0)
    ev.put("currentTarget", None)
    return not truthy(ev.get("defaultPrevented"))


@EventTarget.m("dispatchEvent", 1)
def _dispatch(this, ev=UNDEF, *_):
    return dispatch(this, ev)


# ---- the Event classes ----

def _init_event(e, kind, init):
    from browser.dom import web
    e.define("type", s(kind))
    e.define("bubbles", truthy(opt(init, "bubbles", False)))
    e.define("cancelable", truthy(opt(init, "cancelable", False)))
    e.define("composed", truthy(opt(init, "composed", False)))
    e.define("defaultPrevented", False)
    e.define("target", None)
    e.define("currentTarget", None)
    e.define("eventPhase", 0)
    e.define("timeStamp", web.now())
    e.define("isTrusted", False)


def make_event(proto_name, kind, init=UNDEF):
    """An event of one of our classes, made from Python."""
    e = Ev(S.w.protos[proto_name])
    _init_event(e, kind, init)
    _EXTRA[proto_name](e, init)
    return e


def _ev_ctor(name):
    def ctor(F, this, kind=UNDEF, init=UNDEF, *_):
        e = Ev(new_this(name))
        _init_event(e, kind, init)
        _EXTRA[name](e, init)
        return e
    return ctor


_EXTRA = {}


def _event_class(name, parent, extra):
    def run(e, init):
        if parent is not None:
            _EXTRA[parent](e, init)
        if extra is not None:
            extra(e, init)
    _EXTRA[name] = run
    return cls(name, parent, _ev_ctor(name), 1, guard=Ev)


def _num(init, k):
    v = opt(init, k, 0)
    return v if type(v) in (int, float) else (rt.to_num(v) if v is not UNDEF and v is not None else 0)


Event = _event_class("Event", None, None)
for _i, _k in enumerate(("NONE", "CAPTURING_PHASE", "AT_TARGET", "BUBBLING_PHASE")):
    Event.const(_k, _i)
    Event.const(_k, _i, static=False)


@Event.m("preventDefault")
def _pd(this, *a):
    prevent(this)
    return UNDEF


@Event.m("stopPropagation")
def _sp(this, *a):
    this.stop = True
    return UNDEF


@Event.m("stopImmediatePropagation")
def _sip(this, *a):
    this.stop = this.stopnow = True
    return UNDEF


@Event.m("composedPath")
def _cp(this, *a):
    out = []
    n = this.get("target")
    while isinstance(n, DNode):
        out.append(n)
        n = n.parent
    out.append(S.w.g)
    return rt.JSArray(out)


@Event.m("initEvent", 3)
def _init(this, kind=UNDEF, bubbles=UNDEF, cancelable=UNDEF, *_):
    this.put("type", s(kind))
    this.put("bubbles", truthy(bubbles))
    this.put("cancelable", truthy(cancelable))
    return UNDEF


Event.acc("returnValue", lambda e: not truthy(e.get("defaultPrevented")),
          lambda e, v: prevent(e) if not truthy(v) else None)
Event.acc("srcElement", lambda e: e.get("target"))
Event.acc("cancelBubble", lambda e: e.stop, lambda e, v: setattr(e, "stop", truthy(v)))


def _custom(e, init):
    d = opt(init, "detail")
    e.define("detail", None if d is UNDEF else d)


CustomEvent = _event_class("CustomEvent", "Event", _custom)


@CustomEvent.m("initCustomEvent", 4)
def _icu(this, kind=UNDEF, b=UNDEF, c=UNDEF, detail=UNDEF, *_):
    _init(this, kind, b, c)
    this.put("detail", detail)
    return UNDEF


def _ui(e, init):
    e.define("view", S.w.g)
    d = opt(init, "detail", 0)
    e.define("detail", d if d is not UNDEF and d is not None else 0)


UIEvent = _event_class("UIEvent", "Event", _ui)


def _mouse(e, init):
    for k in ("clientX", "clientY", "screenX", "screenY", "pageX", "pageY", "offsetX", "offsetY", "button",
              "buttons", "movementX", "movementY"):
        e.define(k, _num(init, k))
    for k in ("ctrlKey", "shiftKey", "altKey", "metaKey"):
        e.define(k, truthy(opt(init, k, False)))
    r = opt(init, "relatedTarget", None)
    e.define("relatedTarget", None if r is UNDEF else r)
    e.define("x", e.get("clientX"))
    e.define("y", e.get("clientY"))


MouseEvent = _event_class("MouseEvent", "UIEvent", _mouse)


@MouseEvent.m("getModifierState", 1)
def _gms(this, *a):
    return False


def _pointer(e, init):
    e.define("pointerId", 1)
    e.define("pointerType", "mouse")
    e.define("isPrimary", True)
    e.define("width", 1)
    e.define("height", 1)
    e.define("pressure", 0)


PointerEvent = _event_class("PointerEvent", "MouseEvent", _pointer)
WheelEvent = _event_class("WheelEvent", "MouseEvent",
                          lambda e, init: [e.define(k, _num(init, k)) for k in ("deltaX", "deltaY", "deltaZ",
                                                                                 "deltaMode")])


def _key(e, init):
    k = opt(init, "key", "")
    e.define("key", "" if k is UNDEF or k is None else s(k))
    c = opt(init, "code", "")
    e.define("code", "" if c is UNDEF or c is None else s(c))
    kc = _num(init, "keyCode")
    e.define("keyCode", kc)
    e.define("which", kc)
    e.define("charCode", _num(init, "charCode"))
    e.define("location", 0)
    for k in ("ctrlKey", "shiftKey", "altKey", "metaKey", "repeat", "isComposing"):
        e.define(k, truthy(opt(init, k, False)))


KeyboardEvent = _event_class("KeyboardEvent", "UIEvent", _key)
KeyboardEvent.m("getModifierState", 1)(lambda this, *a: False)


def _focus(e, init):
    r = opt(init, "relatedTarget", None)
    e.define("relatedTarget", None if r is UNDEF else r)


FocusEvent = _event_class("FocusEvent", "UIEvent", _focus)


def _input(e, init):
    d = opt(init, "data", None)
    e.define("data", None if d is UNDEF else d)
    t = opt(init, "inputType", "")
    e.define("inputType", "" if t is UNDEF else t)
    e.define("isComposing", False)


InputEvent = _event_class("InputEvent", "UIEvent", _input)
CompositionEvent = _event_class("CompositionEvent", "UIEvent", _input)


def _submit(e, init):
    b = opt(init, "submitter", None)
    e.define("submitter", None if b is UNDEF else b)


SubmitEvent = _event_class("SubmitEvent", "Event", _submit)


def _error(e, init):
    m = opt(init, "message", "")
    e.define("message", "" if m is UNDEF else m)
    er = opt(init, "error", None)
    e.define("error", None if er is UNDEF else er)
    for k in ("filename",):
        e.define(k, "")
    e.define("lineno", 0)
    e.define("colno", 0)


ErrorEvent = _event_class("ErrorEvent", "Event", _error)


def _message(e, init):
    e.define("data", opt(init, "data"))
    e.define("origin", "")
    e.define("lastEventId", "")
    e.define("source", None)
    e.define("ports", rt.JSArray([]))


MessageEvent = _event_class("MessageEvent", "Event", _message)


def _progress(e, init):
    e.define("loaded", _num(init, "loaded"))
    e.define("total", _num(init, "total"))
    e.define("lengthComputable", truthy(opt(init, "lengthComputable", False)))


ProgressEvent = _event_class("ProgressEvent", "Event", _progress)


def _popstate(e, init):
    st = opt(init, "state", None)
    e.define("state", None if st is UNDEF else st)


PopStateEvent = _event_class("PopStateEvent", "Event", _popstate)
HashChangeEvent = _event_class("HashChangeEvent", "Event",
                               lambda e, init: [e.define("oldURL", s(opt(init, "oldURL", ""))),
                                                e.define("newURL", s(opt(init, "newURL", "")))])
PageTransitionEvent = _event_class("PageTransitionEvent", "Event",
                                   lambda e, init: e.define("persisted", False))
AnimationEvent = _event_class("AnimationEvent", "Event", None)
TransitionEvent = _event_class("TransitionEvent", "Event", None)
TouchEvent = _event_class("TouchEvent", "UIEvent",
                          lambda e, init: [e.define(k, rt.JSArray([])) for k in ("touches", "targetTouches",
                                                                                 "changedTouches")])
DragEvent = _event_class("DragEvent", "MouseEvent", lambda e, init: e.define("dataTransfer", None))
ClipboardEvent = _event_class("ClipboardEvent", "Event", lambda e, init: e.define("clipboardData", None))
StorageEvent = _event_class("StorageEvent", "Event", None)

EVENT_CLASSES = ("Event", "CustomEvent", "UIEvent", "MouseEvent", "PointerEvent", "WheelEvent", "KeyboardEvent",
                 "FocusEvent", "InputEvent", "CompositionEvent", "SubmitEvent", "ErrorEvent", "MessageEvent",
                 "ProgressEvent", "PopStateEvent", "HashChangeEvent", "PageTransitionEvent", "AnimationEvent",
                 "TransitionEvent", "TouchEvent", "DragEvent", "ClipboardEvent", "StorageEvent")
