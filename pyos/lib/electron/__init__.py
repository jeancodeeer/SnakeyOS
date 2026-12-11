# Electron apps on SnakeyOS, without Chromium.
#
# An Electron app is JavaScript and HTML (resources/app.asar, or resources/app/)
# plus a copy of Chromium and Node. SnakeyOS keeps the first part and brings
# its own second part: the app's main process runs on SnakeyOS's JavaScript
# engine (pyos/lib/js) with Node's modules written in Python (node.py,
# builtins.py, more.py) and Electron's API (main_api.py); each BrowserWindow is
# a window of SnakeyOS's own browser engine (window.py, renderer.py).
#
#   import electron
#   electron.find_app("/disk/Program Files/Claude/Claude.exe")   -> ".../resources/app.asar" or None
#   electron.start(path)                    launch it on the desktop (launcher.py)
#   electron.run(path, ms=5000)             run it without the desktop (the console, tests)
#
# How far an app gets depends on how much of the web platform its pages use:
# see README / the report in tools/test_electron.py.
from electron import asar


def _stat(p):
    return asar.stat(p)


def find_app(path):
    """The app (a folder or .asar with package.json) for an Electron program: its .exe, its folder,
    its resources folder, an .asar file, or an unpacked app folder. None when it is not one."""
    path = path.rstrip("/")
    st = _stat(path)
    if st is None:
        return None
    if st[0] == "file" and not path.lower().endswith(".asar"):
        path = path.rsplit("/", 1)[0] or "/"            # an .exe: look at its folder
        st = _stat(path)
    if path.lower().endswith(".asar"):
        return path if _stat(path + "/package.json") else None
    candidates = (path + "/resources/app.asar", path + "/resources/app", path + "/app.asar", path + "/app",
                  path + "/resources/default_app.asar")
    for c in candidates:
        if _stat(c + "/package.json"):
            return c
    if _stat(path + "/package.json") and _looks_electron(path):
        return path
    return None


def _looks_electron(path):
    """An unpacked app folder: package.json whose main script uses electron."""
    import json
    try:
        pkg = json.loads(asar.read(path + "/package.json").decode("utf-8"))
    except (OSError, ValueError):
        return False
    deps = {}
    for k in ("dependencies", "devDependencies"):
        deps.update(pkg.get(k) or {})
    if "electron" in deps:
        return True
    main = pkg.get("main") or "index.js"
    try:
        return b"electron" in asar.read(path + "/" + main)[:200000]
    except OSError:
        return False


def start(path, args=(), on_exit=None):
    from electron import launcher
    return launcher.start(path, args, on_exit)


def run(path, ms=5000, args=(), until=None):
    """Run an app without the desktop for `ms` milliseconds; the Runtime (its log, windows, pages)."""
    from electron.runtime import Runtime
    app = find_app(path) or path
    r = Runtime(app, args=args)
    r.start()
    r.run_for(ms, None if until is None else (lambda: until(r)))
    return r
