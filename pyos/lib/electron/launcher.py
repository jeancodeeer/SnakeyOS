# Opening an Electron program from the desktop (PyWin's list, a shortcut, the
# Files app): its main process starts in a thread of its own, so the desktop
# never waits; if it fails, the JavaScript error is shown in a dialog.
import _thread
from electron import find_app


def start(path, args=(), on_exit=None):
    """Run the Electron app at path (its .exe, folder or .asar). The Runtime, or None if it is not one."""
    from electron.runtime import Runtime, AppError
    from electron.window import DesktopUI, explain
    from desktop import wm
    app = find_app(path)
    name = path.rstrip("/").rsplit("/", 1)[-1]
    if app is None:
        wm.wm.later(lambda: explain("No se pudo abrir " + name, "No es una aplicacion Electron: no se encontro "
                                    "resources/app.asar ni una carpeta con package.json."))
        return None
    exe = path if path.lower().endswith(".exe") else None
    try:
        r = Runtime(app, exe=exe, args=args, ui=DesktopUI())
    except AppError as e:
        msg = str(e)
        wm.wm.later(lambda: explain("No se pudo abrir " + name, msg))
        return None
    if on_exit is not None:
        r.on_quit = lambda: wm.wm.later(lambda: on_exit(0))
    wm.wm.toast("Abriendo %s con el motor web de SnakeyOS..." % r.name)

    def go():
        try:
            r.start()
        except AppError as e:
            msg = ("%s no pudo arrancar en el motor web de SnakeyOS (que sustituye a Chromium y Node). "
                   "Error de JavaScript del proceso principal:\n%s" % (r.name, e))
            wm.wm.later(lambda: explain("No se pudo abrir " + r.name, msg))
            r.alive = False
            if on_exit is not None:
                wm.wm.later(lambda: on_exit(1))
            return
        except Exception as e:
            msg = "%s: error interno del motor Electron de SnakeyOS: %r" % (r.name, e)
            wm.wm.later(lambda: explain("No se pudo abrir " + r.name, msg))
            r.alive = False
            return
        if not r.windows:
            wm.wm.later(lambda: wm.wm.toast("%s se esta ejecutando (sin ventanas por ahora)" % r.name))
    try:
        _thread.stack_size(512 * 1024)              # the app's JavaScript needs room, like a page's
    except Exception:
        pass
    _thread.start_new_thread(go, ())
    try:
        _thread.stack_size(0)
    except Exception:
        pass
    return r
