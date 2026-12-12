# JavaScript for SnakeyOS, all in Python: the same interface the browser used
# with the QuickJS engine it replaces (the old _js module).
#
#   ctx = js.Context(callback)        callback(name, json_text) -> json_text: what JS's __py() calls
#   ctx.eval(code, name="<script>", timeout_ms=3000, mem_extra=0) -> the result (None, bool, int, float,
#                                     str; objects come back as JSON text)
#   ctx.run_jobs(timeout_ms=1000)     waiting promise reactions; how many ran
#   ctx.memory(), ctx.gc(), ctx.close()
#   ctx.enter()                       make its realm the running one (every call above does it)
#   ctx.on_enter = f                  f() each time it is entered (the DOM points at its page)
#   js.set_clock(epoch_ms, tz_minutes, tsc_per_ms)
#
# Every Context is its own realm (js/realm.py): its own global object, top-level let/const,
# promise jobs and built-ins, so what one page changes never reaches another.
#
# A script that throws raises js.Error with JavaScript's message and stack.
# A script that runs past its time is stopped ("script stopped: it ran too long").
import time
from js import rt, interp, compiler, realm
from js.rt import UNDEF, JSObject, JSFunction, R
from js.lexer import JSSyntaxError


try:
    RecursionError
except NameError:                   # MicroPython
    RecursionError = RuntimeError

class JSError(Exception):
    pass


Error = JSError


_built = [False]
_last_stop = [""]


def _ticks():
    try:
        return time.ticks_ms()
    except AttributeError:
        return int(time.time() * 1000)


def _setup():
    if _built[0]:
        return
    from js import builtins, builtins2
    builtins.install_globals(_global_eval)
    from js import regexp
    realm.setup((rt, interp, builtins, builtins2, regexp))
    ns = _NS
    for mod in (rt, interp):
        for name in dir(mod):
            if not name.startswith("__"):
                ns[name] = getattr(mod, name)
    ns["regex"] = builtins2.regex
    ns["direct_eval"] = _direct_eval
    ns["LEX"] = R.lex
    ns["tmpl_strings"] = _tmpl_strings
    ns["iterate_await"] = _iterate_await
    _built[0] = True


_NS = {}
_SCRIPTS = {}            # big scripts (libraries), compiled once


def _tmpl_strings(k):
    tm = realm.current().tmpl
    a = tm.get(id(k))
    if a is None:
        cooked, raws = k
        a = rt.JSArray([UNDEF if c is None else c for c in cooked])
        raw = rt.JSArray(list(raws))
        a.p["raw"] = rt.Slot(raw, e=False, w=False, c=False)
        a.ks.append("raw")
        a.ext = False
        tm[id(k)] = a
    return a


def _iterate_await(v):
    rt.throw("SyntaxError", "for await is not supported here")


def run_script(src, name="<script>", want_value=False, env=None, this=None, strict=False):
    """Compile and run a script at the top level; with want_value, its completion value. env: direct eval
    code, run with its caller's names (an EnvObject) and this."""
    _setup()
    mode = 0 if env is None else (2 if strict else 1)
    key = (src, want_value, mode) if len(src) > 4096 or mode else None
    code = _SCRIPTS.get(key) if key is not None else None
    if code is None:
        try:
            code = compiler.compile_script(src, name, _NS, want_value, env is not None, strict)
            if key is not None:
                if len(_SCRIPTS) > 32:
                    _SCRIPTS.clear()
                _SCRIPTS[key] = code
        except JSSyntaxError as e:
            raise rt.JSThrow(rt.make_error("SyntaxError", "%s (%s %s)" % (e.msg, name, e.where())))
    if env is None:
        return code(None, R.glob)
    return code(env, this)


def _global_eval(src, name):
    """eval and new Function: the value of the code."""
    return run_script(src, name, True)


def _direct_eval(recs, this, strict, vt, code=UNDEF, *_):
    """eval(code) called by its own name: the code sees (and in sloppy code declares var in) the caller's
    scopes."""
    if type(code) is not str:
        return code
    return run_script(code, "eval", True, interp.EnvObject(recs, vt), this, strict)


def _to_python(v):
    if v is UNDEF or v is None:
        return None
    t = type(v)
    if t is bool or t is str:
        return v
    if t is int:
        return v
    if t is float:
        if -9e15 < v < 9e15 and v == int(v):
            return int(v)
        return v
    if isinstance(v, JSObject):
        from js import builtins
        try:
            s = builtins.json_stringify(None, None, v)
        except rt.JSThrow:
            return None
        return None if s is UNDEF else s
    return rt.to_str(v) if t is not rt.Symbol else str(v)


def _error_text(e):
    v = e.value
    if isinstance(v, JSObject):
        try:
            name = rt.to_str(v.get("name"))
            msg = rt.to_str(v.get("message"))
            st = v.get("stack")
            text = "%s: %s" % (name, msg)
            if type(st) is str and st:
                text += "\n" + st
            return text
        except Exception:
            return "Error"
    try:
        return "Uncaught " + rt.to_str(v)
    except Exception:
        return "Uncaught exception"


def set_clock(epoch_ms, tz_minutes=0, tsc_per_ms=0):
    from js import builtins2
    base = float(epoch_ms)
    t0 = _ticks()
    builtins2.CLOCK["tz"] = int(tz_minutes)
    builtins2.CLOCK["now"] = lambda: int(base + (_ticks() - t0))


def last_stop():
    return _last_stop[0]


class Context:
    def __init__(self, callback=None):
        _setup()
        # its own realm: a global object and built-ins of its own (see realm.py)
        self.realm = realm.new()
        self.callback = callback
        self.closed = False
        self.on_error = None            # on_error(text): a promise rejected that nobody handled
        self.on_enter = None            # on_enter(): this context's scripts are about to run

        def unhandled(e):
            h = self.on_error
            if h is not None:
                try:
                    h(str(e))
                except Exception:
                    pass
        self._unhandled = unhandled
        self.enter()
        from js.interp import native_fn

        def py(F, this, name=UNDEF, arg=UNDEF, *_):
            cb = self.callback
            if cb is None:
                return None
            r = cb(rt.to_str(name), None if arg is None or arg is UNDEF else rt.to_str(arg))
            return None if r is None else r
        R.glob.define("__py", native_fn(py, "__py", 2))

    def enter(self):
        """Make this context's realm the running one (every call into it does this)."""
        self._check_open()
        if realm.enter(self.realm):
            _NS["LEX"] = R.lex
        R.on_error = self._unhandled
        R.ticks_ms = _ticks
        h = self.on_enter
        if h is not None:
            h()

    def _check_open(self):
        if self.closed:
            raise ValueError("JavaScript context is closed")

    def _run(self, f, timeout):
        self.enter()
        R.deadline = (_ticks() + int(timeout)) if timeout and timeout > 0 else 0
        try:
            return f()
        except rt.Interrupted as e:
            _last_stop[0] = "time"
            raise Error("script stopped: it ran too long\n" + str(e.why))
        except rt.JSThrow as e:
            raise Error(_error_text(e))
        except RecursionError as e:
            if not rt.is_recursion(e):
                raise Error("InternalError: %s" % e)
            raise Error("RangeError: Maximum call stack size exceeded")
        except (rt.BreakTo, rt.ContinueTo, rt.GenReturn):
            raise Error("SyntaxError: illegal break or continue")
        finally:
            R.deadline = 0

    def eval(self, code, name="<script>", timeout_ms=3000, mem_extra=0):
        self._check_open()

        def go():
            return _to_python(_global_eval(code, name))
        return self._run(go, timeout_ms)

    def run(self, code, name="<script>", timeout_ms=3000, mem_extra=0):
        """Run a script (no value)."""
        self._check_open()
        return self._run(lambda: (run_script(code, name), None)[1], timeout_ms)

    def call(self, f, timeout_ms=3000):
        """Run a Python function that runs JavaScript (the DOM's): with the time limit, errors as js.Error."""
        self._check_open()
        return self._run(f, timeout_ms)

    def run_jobs(self, timeout_ms=1000, mem_extra=0):
        self.enter()
        R.deadline = _ticks() + int(timeout_ms)
        try:
            return interp.run_jobs()
        except rt.Interrupted:
            return 0
        finally:
            R.deadline = 0

    def memory(self):
        try:
            import gc
            return gc.mem_alloc()
        except (ImportError, AttributeError):
            return 0

    def gc(self):
        try:
            import gc
            gc.collect()
        except ImportError:
            pass

    def close(self):
        self.closed = True
        self.callback = None
        self.on_error = None
        self.on_enter = None
        realm.drop(self.realm)
