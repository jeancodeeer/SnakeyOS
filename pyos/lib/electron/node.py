# Node.js for Electron apps, on SnakeyOS's JavaScript engine (pyos/lib/js):
# the module system (CommonJS require, node_modules, package.json "main" and
# "exports", .json files) and the core built-ins, all written in Python as
# native objects of the engine, the way the browser's DOM is (browser/dom).
#
#   env = NodeEnv(ctx, "/disk/Program Files/X/resources/app.asar", kind="browser")
#   env.require_main()                  runs package.json's "main"
#   env.run_timers()                    timers that are due (the runtime calls it often)
#
# One NodeEnv per realm: the main process has one; a page with a preload
# script (or nodeIntegration) has its own, smaller one.
#
# Paths are SnakeyOS paths ("/disk/..."): "C:\\x" and backslashes are accepted
# and turned into them. Reads work anywhere, also inside .asar archives (as in
# Electron); writes only under /disk and never inside the app's own folder.
import time
from js import rt
from js.rt import UNDEF, JSObject, JSArray, JSFunction, R, OBJECT_PROTO
from js.interp import native_fn
from electron import asar, jsobj as J
from electron.jsobj import s, hidden, method, func

ROOT = "/disk"                      # C:\ (tests point it somewhere else)
NODE_VERSION = "20.18.0"
ELECTRON_VERSION = "33.2.0"
CHROME_VERSION = "130.0.6723.137"


def _ticks():
    try:
        return time.ticks_ms()
    except AttributeError:
        return int(time.time() * 1000)


def _diff(a, b):
    try:
        return time.ticks_diff(a, b)
    except AttributeError:
        return a - b


# ---- paths ----

def host_path(p):
    """A path as an app gives it (maybe C:\\..., file://..., with backslashes) -> a SnakeyOS path."""
    p = s(p) if not isinstance(p, JSObject) else s(p.get("href") if p.get("href") is not UNDEF else p)
    if p.startswith("file://"):
        from urllib.parse import unquote
        p = unquote(p[7:])
        if len(p) > 2 and p[0] == "/" and p[2] == ":":
            p = p[1:]
    p = p.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":" and p[0].isalpha():
        p = ROOT + "/" + p[2:].lstrip("/")
    return p


def normalize(p):
    if not p:
        return "."
    absolute = p.startswith("/")
    trail = p.endswith("/")
    out = []
    for part in p.split("/"):
        if part == "" or part == ".":
            continue
        if part == "..":
            if out and out[-1] != "..":
                out.pop()
            elif not absolute:
                out.append("..")
            continue
        out.append(part)
    r = ("/" if absolute else "") + "/".join(out)
    if not r:
        return "/" if absolute else "."
    if trail and r != "/":
        r += "/"
    return r


def join(*parts):
    ps = [x for x in parts if x]
    return normalize("/".join(ps)) if ps else "."


def resolve(cwd, *parts):
    r = ""
    for p in reversed(parts):
        if not p:
            continue
        r = p + ("/" + r if r else "")
        if p.startswith("/"):
            break
    if not r.startswith("/"):
        r = cwd + ("/" + r if r else "")
    r = normalize(r)
    return r.rstrip("/") or "/"


def dirname(p):
    if not p:
        return "."
    q = p.rstrip("/")
    if not q:
        return "/"
    i = q.rfind("/")
    if i < 0:
        return "."
    return q[:i].rstrip("/") or "/"


def basename(p, ext=None):
    b = p.rstrip("/").rsplit("/", 1)[-1]
    if ext and b.endswith(ext) and b != ext:
        b = b[:-len(ext)]
    return b


def extname(p):
    b = basename(p)
    i = b.rfind(".")
    return "" if i <= 0 else b[i:]


def relative(cwd, a, b):
    a, b = resolve(cwd, a), resolve(cwd, b)
    if a == b:
        return ""
    pa = [x for x in a.split("/") if x]
    pb = [x for x in b.split("/") if x]
    i = 0
    while i < len(pa) and i < len(pb) and pa[i] == pb[i]:
        i += 1
    return "/".join([".."] * (len(pa) - i) + pb[i:])


# ---- the environment ----

class NodeEnv:
    def __init__(self, ctx, app_path, kind="browser", info=None, sandbox=False):
        self.ctx = ctx
        self.app_path = app_path            # the app's folder (or .asar)
        self.kind = kind                    # "browser" (the main process) or "renderer"
        self.info = info or {}              # exe path, argv, app name, user data folder...
        self.sandbox = sandbox              # a sandboxed preload: only a few modules
        self.cwd = dirname(app_path) if app_path.endswith(".asar") else app_path
        self.install_dir = install_dir(app_path)    # read-only for the app
        self.builtins = {}                  # name -> exports (made on first require)
        self.makers = {}                    # name -> f(env) -> exports
        self.cache = J.new()                # require.cache: filename -> module
        self.main_module = None
        self.timers = {}                    # id -> [due, fn, args, interval or None, ref]
        self.next_timer = 1
        self.console_lines = []             # what the app printed (the last ones)
        self.on_console = None              # f(level, text)
        self.on_fatal = None                # f(text): an exception nobody caught
        self.electron = None                # require('electron'): set by the runtime
        self.exit_code = None
        self.t0 = _ticks()
        from electron import builtins as B
        B.register(self)
        self._install_globals()

    # ---- what the app sees everywhere ----
    def _install_globals(self):
        g = R.glob
        self.process = self.builtin("process")
        if self.kind == "browser" or self.info.get("node_integration"):
            for name in ("process", "Buffer"):
                J.hidden(g, name, self.builtin("process") if name == "process" else
                         self.builtin("buffer").get("Buffer"))
            J.hidden(g, "global", g)
        if self.kind == "browser":
            con = self.builtin("console")
            J.hidden(g, "console", con)
            t = self.builtin("timers")
            for name in ("setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate",
                         "clearImmediate"):
                J.hidden(g, name, t.get(name))
            J.hidden(g, "queueMicrotask", func(lambda f=UNDEF, *a: J.microtask(lambda: self.guard(f)),
                                               "queueMicrotask", 1))
            J.hidden(g, "structuredClone", func(lambda v=UNDEF, *a: J.json_value(J.json_text(v)),
                                                "structuredClone", 1))
            u = self.builtin("url")
            J.hidden(g, "URL", u.get("URL"))
            J.hidden(g, "URLSearchParams", u.get("URLSearchParams"))
            ut = self.builtin("util")
            J.hidden(g, "TextEncoder", ut.get("TextEncoder"))
            J.hidden(g, "TextDecoder", ut.get("TextDecoder"))
            J.hidden(g, "fetch", self.builtin("_fetch").get("fetch"))
            J.hidden(g, "performance", self.builtin("perf_hooks").get("performance"))
            J.hidden(g, "crypto", self.builtin("crypto").get("webcrypto"))
            J.hidden(g, "atob", func(_atob, "atob", 1))
            J.hidden(g, "btoa", func(_btoa, "btoa", 1))

    # ---- calling into the app ----
    def guard(self, f, this=UNDEF, *args):
        """Call an app function; an exception goes to process 'uncaughtException' or is reported."""
        try:
            return J.call(f, this, *args)
        except rt.JSThrow as e:
            self.uncaught(e.value)
        return UNDEF

    def uncaught(self, err):
        p = self.process
        try:
            from electron.builtins import ee_count, ee_emit
            if p is not None and ee_count(p, "uncaughtException"):
                ee_emit(p, "uncaughtException", err, "uncaughtException")
                return
        except rt.JSThrow as e2:
            err = e2.value
        text = J.error_text(err)
        self.log("error", "Uncaught " + text)
        if self.on_fatal is not None:
            self.on_fatal(text)

    def log(self, level, text):
        self.console_lines.append((level, text[:2000]))
        if len(self.console_lines) > 400:
            del self.console_lines[:100]
        h = self.on_console
        if h is not None:
            h(level, text)

    # ---- timers ----
    def add_timer(self, fn, ms, args, repeat):
        ms = 0 if ms is UNDEF else rt.to_num(ms)
        if ms != ms or ms < 1:
            ms = 1 if repeat else 0
        tid = self.next_timer
        self.next_timer += 1
        self.timers[tid] = [_ticks() + int(ms), fn, args, int(ms) if repeat else None, True]
        return tid

    def run_timers(self, limit=50):
        """Run the timers that are due; how many ran."""
        if not self.timers:
            return 0
        now = _ticks()
        due = sorted((t[0], tid) for tid, t in self.timers.items() if _diff(now, t[0]) >= 0)
        n = 0
        for _, tid in due[:limit]:
            t = self.timers.get(tid)
            if t is None:
                continue
            if t[3] is None:
                del self.timers[tid]
            else:
                t[0] = now + max(1, t[3])
            n += 1
            self.guard(t[1], UNDEF, *t[2])
        return n

    def next_due(self):
        """ms until the next timer (None: none)."""
        if not self.timers:
            return None
        now = _ticks()
        return max(0, min(_diff(t[0], now) for t in self.timers.values()))

    # ---- modules ----
    def builtin(self, name):
        if name.startswith("node:"):
            name = name[5:]
        m = self.builtins.get(name)
        if m is None:
            maker = self.makers.get(name)
            if maker is None:
                return None
            m = maker(self)
            self.builtins[name] = m
        return m

    def is_builtin(self, name):
        if name.startswith("node:"):
            name = name[5:]
        return name in self.makers and not name.startswith("_")

    SANDBOX_OK = ("electron", "events", "timers", "url", "path", "util", "buffer", "process")

    def require_from(self, request, from_dir, parent=None):
        request = s(request)
        if request == "electron" or request == "electron/main" or request == "electron/renderer" or \
                request == "electron/common":
            if self.electron is None:
                J.throw("Error", "Cannot find module 'electron'", code="MODULE_NOT_FOUND")
            return self.electron
        if self.is_builtin(request):
            if self.sandbox and request.replace("node:", "") not in self.SANDBOX_OK:
                J.throw("Error", "module not found: %s (un preload aislado (sandbox) solo puede usar "
                        "electron, events, timers y url)" % request, code="MODULE_NOT_FOUND")
            return self.builtin(request)
        if self.sandbox:
            J.throw("Error", "module not found: %s" % request, code="MODULE_NOT_FOUND")
        filename = self.resolve_file(request, from_dir)
        return self.load(filename, parent).get("exports")

    def resolve_file(self, request, from_dir):
        request = host_path(request)
        if request.startswith(("./", "../", "/")) or request in (".", ".."):
            base = resolve(from_dir, request) if not request.startswith("/") else normalize(request)
            r = self._try_file(base) or self._try_dir(base)
            if r:
                return r
        else:
            name, sub = _split_package(request)
            d = from_dir
            while True:
                if basename(d) != "node_modules":
                    pkg_dir = d.rstrip("/") + "/node_modules/" + name
                    if asar.stat(pkg_dir) is not None:
                        r = self._resolve_package(pkg_dir, sub)
                        if r:
                            return r
                if d == "/" or not d:
                    break
                d = dirname(d)
        J.throw("Error", "Cannot find module '%s'" % request, code="MODULE_NOT_FOUND")

    def _try_file(self, p):
        st = asar.stat(p)
        if st is not None and st[0] == "file":
            return p
        for ext in (".js", ".json", ".cjs", ".node"):
            st = asar.stat(p + ext)
            if st is not None and st[0] == "file":
                return p + ext
        return None

    def _try_dir(self, p):
        st = asar.stat(p)
        if st is None or st[0] != "dir":
            return None
        pkg = self._package(p)
        main = pkg.get("main") if pkg else None
        if main:
            m = resolve(p, main)
            r = self._try_file(m) or self._try_index(m)
            if r:
                return r
        return self._try_index(p)

    def _try_index(self, p):
        for name in ("index.js", "index.json", "index.cjs", "index.node"):
            st = asar.stat(p + "/" + name)
            if st is not None and st[0] == "file":
                return p + "/" + name
        return None

    def _package(self, d):
        try:
            import json
            return json.loads(asar.read(d + "/package.json").decode("utf-8"))
        except (OSError, ValueError):
            return None

    def _resolve_package(self, pkg_dir, sub):
        pkg = self._package(pkg_dir)
        if pkg and pkg.get("exports") is not None:
            target = _exports_target(pkg["exports"], "." + ("/" + sub if sub else ""))
            if target:
                r = self._try_file(resolve(pkg_dir, target))
                if r:
                    return r
        if sub:
            base = pkg_dir + "/" + sub
            return self._try_file(base) or self._try_dir(base)
        return self._try_dir(pkg_dir)

    def load(self, filename, parent=None):
        m = self.cache.get(filename)
        if isinstance(m, JSObject):
            return m
        m = self.new_module(filename, parent)
        self.cache.define(filename, m)
        try:
            self._compile_into(m, filename)
        except BaseException:
            self.cache.remove(filename)
            raise
        m.put("loaded", True)
        return m

    def new_module(self, filename, parent=None):
        m = J.new(self.builtin("module").get("prototype"))
        m.define("id", filename)
        m.define("path", dirname(filename))
        m.define("filename", filename)
        m.define("exports", J.new())
        m.define("loaded", False)
        m.define("children", JSArray([]))
        m.define("paths", JSArray([]))
        m.define("parent", parent if parent is not None else None)
        if isinstance(parent, JSObject):
            ch = parent.get("children")
            if isinstance(ch, JSArray):
                ch.a.append(m)
        J.hidden(m, "require", self.make_require(m))
        return m

    def make_require(self, m):
        d = dirname(s(m.get("filename")))

        def req(F, this, request=UNDEF, *a):
            if type(request) is not str:
                J.throw("TypeError", "The \"id\" argument must be of type string")
            return self.require_from(request, d, m)
        r = native_fn(req, "require", 1)

        def res(F, this, request=UNDEF, *a):
            request = s(request)
            if self.is_builtin(request) or request == "electron":
                return request
            return self.resolve_file(request, d)
        J.hidden(r, "resolve", native_fn(res, "resolve", 1))
        J.hidden(r.get("resolve"), "paths", func(lambda *a: JSArray([d + "/node_modules"]), "paths", 1))
        J.hidden(r, "cache", self.cache)
        if self.main_module is not None:
            J.hidden(r, "main", self.main_module)
        return r

    def _compile_into(self, m, filename):
        ext = extname(filename).lower()
        if ext == ".node":
            J.throw("Error", "%s es un modulo nativo de Node (.node, codigo maquina compilado para Windows): "
                    "SnakeyOS solo ejecuta el JavaScript de las aplicaciones Electron y no puede cargarlo."
                    % filename, code="ERR_DLOPEN_FAILED")
        try:
            data = asar.read(filename)
        except OSError as e:
            raise J.fs_error(J.os_code(e), "open", filename)
        text = data.decode("utf-8")
        if text.startswith("\ufeff"):
            text = text[1:]
        if ext == ".json":
            try:
                m.put("exports", J.json_value(text))
            except rt.JSThrow as e:
                J.throw("SyntaxError", "%s: %s" % (filename, J.error_text(e.value)))
            return
        self.run_module_source(m, text, filename)

    def run_module_source(self, m, text, filename):
        if text.startswith("#!"):
            text = "//" + text
        if _looks_esm(text):
            from electron import esm
            text = esm.to_commonjs(text, filename)
        import js
        try:
            wrapper = js.run_script("(function (exports, require, module, __filename, __dirname) {" + text +
                                    "\n})", filename, True)
        except rt.JSThrow:
            raise
        J.call(wrapper, m.get("exports"), m.get("exports"), m.get("require"), m, filename, dirname(filename))

    def require_main(self):
        """Run the app: package.json's "main" (index.js when there is none)."""
        pkg = self._package(self.app_path) or {}
        main = pkg.get("main") or "index.js"
        filename = self._try_file(resolve(self.app_path, main)) or self._try_dir(resolve(self.app_path, main))
        if not filename:
            J.throw("Error", "Cannot find module '%s' (package.json \"main\")" % resolve(self.app_path, main),
                    code="MODULE_NOT_FOUND")
        m = self.new_module(filename, None)
        self.main_module = m
        J.hidden(m.get("require"), "main", m)
        J.hidden(self.process, "mainModule", m)
        self.cache.define(filename, m)
        J.hidden(m, "id", ".")
        self._compile_into(m, filename)
        m.put("loaded", True)
        return m

    def run_script_as_module(self, text, filename):
        """A preload script: run like a module, with this environment's require."""
        m = self.new_module(filename, None)
        self.run_module_source(m, text, filename)
        return m


def install_dir(app_path):
    """The folder the app was installed in: X for X/resources/app.asar or X/resources/app, else the app folder."""
    d = dirname(app_path) if app_path.endswith(".asar") else app_path
    if basename(d) == "resources" and (app_path.endswith(".asar") or basename(app_path) == "app"):
        return dirname(d)
    if app_path.endswith(".asar"):
        return d
    if basename(app_path) == "app" and basename(dirname(app_path)) == "resources":
        return dirname(dirname(app_path))
    return app_path


def _split_package(request):
    parts = request.split("/")
    if request.startswith("@") and len(parts) > 1:
        return parts[0] + "/" + parts[1], "/".join(parts[2:])
    return parts[0], "/".join(parts[1:])


CONDITIONS = ("electron", "node", "require", "default")


def _exports_target(exp, sub):
    """package.json "exports" -> the file for `sub` ("." or "./x"), for require() in Node."""
    if isinstance(exp, str):
        return exp if sub == "." else None
    if isinstance(exp, list):
        for e in exp:
            r = _exports_target(e, sub)
            if r:
                return r
        return None
    if not isinstance(exp, dict):
        return None
    if any(k.startswith(".") for k in exp):
        if sub in exp:
            return _condition(exp[sub])
        for k in exp:                                   # "./*" patterns
            if "*" in k:
                pre, post = k.split("*", 1)
                if sub.startswith(pre) and sub.endswith(post) and len(sub) >= len(pre) + len(post):
                    star = sub[len(pre):len(sub) - len(post)]
                    t = _condition(exp[k])
                    return t.replace("*", star) if t else None
        return None
    return _condition(exp) if sub == "." else None


def _condition(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        for e in v:
            r = _condition(e)
            if r:
                return r
        return None
    if isinstance(v, dict):
        for c in CONDITIONS:
            if c in v:
                r = _condition(v[c])
                if r:
                    return r
    return None


def _looks_esm(text):
    """Module syntax (import/export statements) at the start of a line."""
    for kw in ("import ", "export ", "import{", "export{", "export*"):
        if text.startswith(kw) or ("\n" + kw) in text:
            return True
    return False


def _atob(v=UNDEF, *a):
    import binascii
    try:
        return "".join(chr(b) for b in binascii.a2b_base64(s(v).strip()))
    except Exception:
        J.throw("Error", "The string to be decoded is not correctly encoded.")


def _btoa(v=UNDEF, *a):
    import binascii
    t = s(v)
    if any(ord(c) > 255 for c in t):
        J.throw("Error", "Invalid character")
    return binascii.b2a_base64(bytes(ord(c) for c in t)).decode().strip()
