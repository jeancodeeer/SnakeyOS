# One running Electron app: its main process (a JavaScript realm with Node's
# modules and Electron's `electron` module), its windows (each one a page of
# SnakeyOS's own browser engine), and the messages between them.
#
#   rt = Runtime("/disk/Program Files/X/resources/app.asar", exe=".../X.exe")
#   rt.start()          runs package.json's "main", then app 'ready'
#   rt.pump()           timers, promises, IPC, page messages: call it often
#   rt.quit()
#
# Every realm swaps the engine's built-ins in and out (js/realm.py), so only one
# piece of JavaScript may run at a time: LOCK is held around everything that
# runs JavaScript here (the main process, a page loading, a page's events).
# The desktop's own thread only tries it (never waits), so it never freezes.
import _thread
import json
from js import rt
from js.rt import UNDEF, JSObject
from electron import node as N, jsobj as J, asar

LOCK = _thread.allocate_lock()
RUNNING = []                        # the apps that are running (the desktop pumps them)

try:
    RecursionError
except NameError:                   # MicroPython
    RecursionError = RuntimeError


def url_hook(url, data=None, method="GET", headers=None):
    """browser/page.py's fetch asks here first: files inside .asar archives, the apps' own protocols."""
    if url.startswith("file://"):
        from urllib.parse import unquote
        path = unquote(url[7:].split("?")[0].split("#")[0])
        if ".asar" not in path or asar.split(path) is None:
            return None
        from browser.page import Response
        from electron.main_api import _ctype
        try:
            return Response(url, 200, _ctype(path), asar.read(path))
        except OSError as e:
            return Response(url, 404, "text/html", ("<h1>No existe</h1><p>%s</p>" % e).encode(), str(e))
    if not RUNNING or ":" not in url[:20]:
        return None
    scheme = url.split(":", 1)[0].lower()
    for r in RUNNING:
        if scheme in r.protocols and LOCK.locked():
            got = r.protocol_fetch(url, method, headers, data)
            if got is not None:
                from browser.page import Response
                status, final, hdrs, body = got
                ctype = hdrs.get("content-type") or hdrs.get("Content-Type") or "text/html"
                return Response(final, status, ctype, body)
    return None


def _install_hook():
    try:
        from browser import page
    except ImportError:
        return
    if url_hook not in page.URL_HOOKS:
        page.URL_HOOKS.append(url_hook)


class AppError(Exception):
    """The app could not start: the message is for the user (Spanish), the JS error included."""


def read_package(app_path):
    try:
        return json.loads(asar.read(app_path + "/package.json").decode("utf-8"))
    except (OSError, ValueError):
        return None


class Runtime:
    def __init__(self, app_path, exe=None, args=(), ui=None):
        self.app_path = app_path.rstrip("/")
        pkg = read_package(self.app_path)
        if pkg is None:
            raise AppError("No se encontro package.json en %s" % self.app_path)
        self.pkg = pkg
        self.name = pkg.get("productName") or pkg.get("name") or "Electron"
        self.version = pkg.get("version") or "0.0.0"
        self.exe = exe or (N.install_dir(self.app_path) + "/" + self.name + ".exe")
        root = N.ROOT.rstrip("/")
        self.paths = {"home": root, "appData": root + "/AppData", "userData": root + "/AppData/" + self.name,
                      "temp": root + "/AppData/Local/Temp", "exe": self.exe, "module": self.exe,
                      "desktop": root + "/Escritorio", "documents": root + "/Documentos",
                      "downloads": root + "/Descargas", "music": root + "/Musica", "pictures": root + "/Imagenes",
                      "videos": root + "/Videos", "recent": root + "/AppData/Microsoft/Windows/Recent"}
        self.paths["sessionData"] = self.paths["userData"]
        self.paths["logs"] = self.paths["userData"] + "/logs"
        self.paths["crashDumps"] = self.paths["userData"] + "/Crashpad"
        self.args = list(args)
        self.ui = ui                        # the desktop (window.DesktopUI) or None: no windows (tests)
        self.alive = True
        self.ready = False
        self.inbox = []                     # Python callables to run in the main realm
        self.windows = {}                   # id -> window.WindowHost
        self.contents = {}                  # id -> window.WebContents
        self.next_id = 1
        self.log = []                       # (level, text): the main process's console
        self.fatal = None                   # the error that stopped the app
        self.protocols = {}                 # scheme -> (kind, JS handler): protocol.handle & co.
        self.on_quit = None
        self.ctx = None
        self.env = None
        self.api = None
        _install_hook()

    # ---- start ----
    def info(self):
        root = N.ROOT.rstrip("/")
        env = {"APPDATA": "C:\\AppData", "LOCALAPPDATA": "C:\\AppData\\Local", "USERPROFILE": "C:\\",
               "HOMEDRIVE": "C:", "HOMEPATH": "\\", "TEMP": "C:\\AppData\\Local\\Temp",
               "TMP": "C:\\AppData\\Local\\Temp", "USERNAME": "usuario", "COMPUTERNAME": "SNAKEYOS",
               "OS": "Windows_NT", "PATH": "C:\\Windows\\System32", "SystemRoot": "C:\\Windows",
               "ProgramFiles": "C:\\Program Files", "LANG": "es_ES.UTF-8", "NODE_ENV": "production"}
        return {"exe": self.exe, "argv": self.args, "env": env, "home": root, "name": self.name,
                "temp": self.paths["temp"], "resources": N.dirname(self.app_path)}

    def start(self):
        """Run the app's main script and say it is ready. Raises AppError with the reason."""
        import js
        from electron import main_api
        with LOCK:
            self.ctx = js.Context(None)
            self.env = N.NodeEnv(self.ctx, self.app_path, "browser", self.info())
            self.env.on_console = self._console
            self.env.on_fatal = self._fatal
            self.env.on_exit = lambda code: self.quit()
            self.env.protocol_fetch = self.protocol_fetch
            self.api = main_api.ElectronMain(self)
            self.env.electron = self.api.exports
            try:
                self.ctx.call(self.env.require_main, 600000)
            except js.Error as e:
                self.fatal = str(e)
                raise AppError(str(e))
            except RecursionError:
                raise AppError("RangeError: Maximum call stack size exceeded")
            self._run_jobs()
            self.ctx.call(self.api.become_ready, 60000)
            self._run_jobs()
        RUNNING.append(self)

    def _console(self, level, text):
        self.log.append((level, text))
        if len(self.log) > 400:
            del self.log[:100]
        try:
            from pywin.process import _debug
            _debug("[electron %s] %s" % (self.name, text[:300]))
        except Exception:
            pass

    def _fatal(self, text):
        self.fatal = text
        if self.ui is not None and not self.ready:
            self.ui.error(self.name, text)

    # ---- running ----
    def _run_jobs(self):
        try:
            self.ctx.run_jobs(2000)
        except Exception as e:
            self._console("error", "promesas: %s" % e)

    def main_call(self, f, timeout=10000):
        """Run f() in the main realm (LOCK held by the caller); JS errors are reported, not raised."""
        import js
        try:
            return self.ctx.call(f, timeout)
        except js.Error as e:
            self.env.log("error", "Uncaught " + str(e))
            if self.fatal is None:
                self.fatal = str(e)
        return None

    def pump(self):
        """One round: messages for the main process, its timers and promises, then each page's messages.
        The caller holds LOCK. True when something ran."""
        if not self.alive:
            return False
        did = False
        if self.inbox:
            items, self.inbox[:] = list(self.inbox), []
            for f in items:
                self.main_call(f)
            did = True
        if R_jobs(self):
            self._run_jobs()
            did = True
        if self.env.timers and self.env.next_due() == 0:
            self.main_call(self.env.run_timers)
            self._run_jobs()
            did = True
        for wc in list(self.contents.values()):
            if wc.service():
                did = True
        return did

    def post(self, f):
        """Run f() in the main realm at the next pump."""
        self.inbox.append(f)

    def busy(self):
        return bool(self.inbox) or (self.env is not None and self.env.next_due() == 0) or \
            any(wc.pending() for wc in self.contents.values())

    def run_for(self, ms, until=None):
        """Pump for a while without the desktop (tests, the console)."""
        import time
        t0 = N._ticks()
        while N._diff(N._ticks(), t0) < ms and self.alive:
            with LOCK:
                self.pump()
            if until is not None and until():
                return True
            try:
                time.sleep_ms(5)
            except AttributeError:
                time.sleep(0.005)
        return until() if until is not None else False

    # ---- custom protocols (protocol.handle, registerFileProtocol...) ----
    def protocol_fetch(self, url, method="GET", headers=None, body=None):
        """(status, url, headers, bytes) when one of the app's protocol handlers serves url, else None."""
        scheme = url.split(":", 1)[0].lower()
        h = self.protocols.get(scheme)
        if h is None:
            return None
        return self.api.serve_protocol(h, url, method, headers or {}, body)

    # ---- the end ----
    def quit(self):
        if not self.alive:
            return
        self.alive = False
        for w in list(self.windows.values()):
            w.destroy(emit=False)
        for wc in list(self.contents.values()):
            wc.close()
        if self in RUNNING:
            RUNNING.remove(self)
        try:
            self.ctx.close()
        except Exception:
            pass
        if self.on_quit is not None:
            self.on_quit()


def R_jobs(runtime):
    """Promise jobs waiting in the main realm."""
    r = runtime.ctx.realm if runtime.ctx is not None else None
    return bool(r is not None and r.jobs)


def pump_all(now=None):
    """The desktop calls this every frame: every running app, when JavaScript is free."""
    if not RUNNING or not LOCK.acquire(0):
        return False
    try:
        did = False
        for r in list(RUNNING):
            try:
                if r.pump():
                    did = True
            except Exception as e:
                r._console("error", "runtime: %r" % e)
        return did
    finally:
        LOCK.release()
