# Programs built on Chromium (Electron apps such as Claude, Slack or VS Code;
# CEF apps; WebView2 apps). They install fine, but running them needs what
# PyWin does not have yet: several sandboxed processes talking through
# pipes and shared memory, a GPU process, and thousands of Windows functions.
# Better to say so plainly than to crash halfway through.
import os


def _names(folder):
    try:
        return set(n.lower() for n in os.listdir(folder))
    except OSError:
        return set()


def kind(folder):
    """'Electron', 'Chromium (CEF)', 'Chromium' or 'WebView2' for a program's folder, else None."""
    names = _names(folder)
    if not names:
        return None
    if "resources" in names:
        res = _names(folder + "/resources")
        if "app.asar" in res or ("app" in res and "electron.asar" in res) or "default_app.asar" in res:
            return "Electron"
    if "libcef.dll" in names:
        return "Chromium (CEF)"
    snapshot = "v8_context_snapshot.bin" in names or "snapshot_blob.bin" in names
    if ("icudtl.dat" in names and snapshot) or "chrome_elf.dll" in names or \
            ("libegl.dll" in names and "libglesv2.dll" in names and snapshot):
        return "Chromium"
    if "webview2loader.dll" in names or "msedgewebview2.exe" in names:
        return "WebView2"
    return None


def kind_of_exe(path):
    return kind(path.rsplit("/", 1)[0] or "/")


def message(name, what):
    """The honest explanation, in Spanish, for a program of kind `what`."""
    base = name.rsplit("/", 1)[-1]
    if what == "WebView2":
        engine = "usa Microsoft Edge WebView2 (Chromium) para dibujar su ventana"
    else:
        engine = "es una aplicacion %s (un navegador Chromium empaquetado)" % what
    return ("%s %s. PyWin todavia no puede ejecutar aplicaciones Chromium/Electron: necesitan varios "
            "procesos aislados que se comunican entre si, un proceso de GPU y miles de funciones de Windows "
            "que aun no tiene. El programa esta instalado, pero no se puede abrir por ahora. "
            "Si tiene version web, usala en el Navegador de SnakeyOS." % (base, engine))
