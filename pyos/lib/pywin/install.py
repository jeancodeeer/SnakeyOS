# Installing Windows programs in SnakeyOS, and what is installed.
#
# What is installed is read as Windows' "Programs and Features" does (Wine's
# dlls/appwiz.cpl/appwiz.c, ReadApplicationsFromRegistry, LGPL 2.1): the keys
# under ...\CurrentVersion\Uninstall with a DisplayName and a way to uninstall,
# skipping SystemComponent ones. The programs to start are the shortcuts (.lnk)
# installers leave in the Start menu.
#
#   install(path, done)     a package PyWin can read (Squirrel/Electron setup, .msi,
#                           .msix, .nupkg, .zip, .7z, NSIS, Inno Setup; see installers/)
#                           is unpacked by Python, a lone .exe is copied to
#                           C:\Program Files\<name>, any other installer (.exe) runs in
#                           PyWin (also NSIS / Inno Setup / 7-Zip ones Python could not read)
#   programs()              [{"key", "name", "publisher", "version", "icon", "uninstall", "location"}]
#   shortcuts()             [{"name", "target" (SnakeyOS path), "arguments", "workdir", "icon"}]
#   uninstall(program, done)
import json
import os

REGISTRY = "/disk/pywin/registro.json"
UNINSTALL = ("HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall",
             "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall",
             "HKEY_LOCAL_MACHINE\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall")
OWN = "snakeyos-uninstall "            # an UninstallString of SnakeyOS's own installs
INSTALLER_WORDS = ("setup", "install", "instal", "installer", "_inst", "-inst")
PACKAGES = (".zip", ".msi", ".msix", ".appx", ".msixbundle", ".appxbundle", ".nupkg", ".7z")   # always installed
INSTALLER_MARKS = (b"Nullsoft", b"NullsoftInst", b"Inno Setup", b"InstallShield", b"WiX", b"7zS.sfx",
                   b"Setup Factory")
_listeners = []


def on_change(fn):
    """fn() is called when something was installed or uninstalled (the launcher, PyWin's window)."""
    _listeners.append(fn)


def changed():
    for fn in list(_listeners):
        try:
            fn()
        except Exception:
            pass


# ---- the registry file (what PyWin's advapi32 keeps) ----

def _load():
    try:
        with open(REGISTRY) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(reg):
    try:
        os.mkdir("/disk/pywin")
    except OSError:
        pass
    with open(REGISTRY + ".tmp", "w") as f:              # never seen half written
        json.dump(reg, f)
    os.rename(REGISTRY + ".tmp", REGISTRY)


def _value(values, name):
    for k in values:
        if k.lower() == name.lower():
            v = values[k]
            return v[1] if isinstance(v, list) and len(v) == 2 else v
    return None


# ---- what is installed ----

def programs():
    reg = _load()
    out = []
    for root in UNINSTALL:
        prefix = root.lower() + "\\"
        for key in sorted(reg):
            low = key.lower()
            if not low.startswith(prefix) or "\\" in low[len(prefix):]:
                continue
            values = reg[key]
            if _value(values, "SystemComponent") == 1:
                continue
            name = _value(values, "DisplayName")
            if not name:
                continue
            if _value(values, "WindowsInstaller") == 1:
                command = "msiexec /x" + key.rsplit("\\", 1)[-1]
            else:
                command = _value(values, "UninstallString")
                if not command:
                    continue
            icon = _value(values, "DisplayIcon") or ""
            index = 0
            if "," in icon:
                icon, _, idx = icon.rpartition(",")
                try:
                    index = int(idx)
                except ValueError:
                    index = 0
            out.append({"key": key, "name": name, "publisher": _value(values, "Publisher") or "",
                        "version": _value(values, "DisplayVersion") or "", "icon": icon.strip('"'),
                        "icon_index": index, "uninstall": command,
                        "location": _value(values, "InstallLocation") or ""})
    return out


def _start_menus():
    from pywin import winpaths
    return [winpaths.folder(0x17, False), winpaths.folder(0x02, False)]


def shortcuts():
    """The program shortcuts in the Start menu (and its folders)."""
    from pywin import shortcut
    from pywin.process import to_host
    out = []
    seen = set()
    stack = [f for f in _start_menus()]
    while stack:
        folder = stack.pop()
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            path = folder + "/" + name
            try:
                is_dir = os.stat(path)[0] & 0x4000
            except OSError:
                continue
            if is_dir:
                stack.append(path)
                continue
            if not name.lower().endswith(".lnk"):
                continue
            try:
                with open(path, "rb") as f:
                    info = shortcut.read(f.read())
            except (OSError, ValueError):
                continue
            target = to_host(info["target"]) if info["target"] else ""
            low = target.lower()
            if not low.endswith(".exe") or "unins" in low.rsplit("/", 1)[-1]:
                continue                                    # uninstallers and links to documents
            if low in seen:
                continue
            seen.add(low)
            out.append({"name": name[:-4], "target": target, "arguments": info["arguments"],
                        "workdir": to_host(info["workdir"]) if info["workdir"] else "",
                        "icon": to_host(info["icon"]) if info["icon"] else target, "link": path})
    out.sort(key=lambda s: s["name"].lower())
    return out


def launch(item):
    """Start an installed program (a shortcut dict)."""
    from pywin import host
    args = item.get("arguments") or ""
    host.start(item["target"], tuple(_split(args)) if args else ())


# ---- installing ----

def is_installer(path):
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith(PACKAGES):
        return True
    if any(w in name for w in INSTALLER_WORDS):
        return True
    try:
        with open(path, "rb") as f:
            head = f.read(2 << 20)
        return any(m in head for m in INSTALLER_MARKS)
    except OSError:
        return False


def _nice_name(path):
    name = path.rsplit("/", 1)[-1]
    if "." in name:
        name = name.rsplit(".", 1)[0]
    for junk in ("-portable", "_portable", " portable", "-win64", "_win64", "-x64", "_x64", "-win32"):
        i = name.lower().find(junk)
        if i > 0:
            name = name[:i]
    return name.replace("_", " ").strip() or "Programa"


def install(path, done=None):
    """Install a Windows program. done(ok, message) is called at the end (perhaps later).
    Packages PyWin can read (Squirrel/Electron setups, .msi, .msix, .nupkg, .zip, .7z,
    zip and 7-Zip self-extractors, NSIS and Inno Setup) are unpacked by Python; other
    installers run in PyWin, and so do NSIS / Inno Setup / 7-Zip ones it could not read."""
    done = done or (lambda ok, msg: None)
    try:
        from pywin import installers
        info = installers.detect(path)
    except Exception as e:
        done(False, "No se pudo instalar: %s" % _why(e))
        return
    try:
        if info["can_unpack"] and info["kind"] in installers.TRY_FIRST:
            def work():
                try:
                    return _unpack(path, info)
                except installers.Unsupported as e:
                    raise _Fallback(str(e))
            _background(work, done, lambda why: _not_unpacked(path, info, why, done))
        elif info["can_unpack"]:
            _background(lambda: _unpack(path, info), done)
        elif info["kind"] == "exe" and not is_installer(path):
            msg = _install_copy(path)
            if info["bits"] == 32:
                msg += " (programa de 32 bits: PyWin lo ejecuta en su modo de 32 bits)"
            done(True, msg)
        else:
            # an installer PyWin cannot unpack: it runs in PyWin, 64-bit or 32-bit
            note = info["note"]
            if info["bits"] == 32:
                note = ((note + " ") if note else "") + ("Es un %s de 32 bits: se ha ejecutado en el modo de "
                                                         "32 bits de PyWin." % info["label"])
            _run_installer(path, done, note)
    except Exception as e:
        done(False, "No se pudo instalar: %s" % _why(e))


class _Fallback(Exception):
    """Python could not unpack the installer: it is run in PyWin instead (the message says why)."""


def _not_unpacked(path, info, why, done):
    """Python could not read the installer: it runs in PyWin (64-bit, or 32-bit mode)."""
    note = "PyWin no pudo extraer sus archivos (%s)." % why
    if info["bits"] == 32:
        note += " Es un %s de 32 bits: se ha ejecutado en el modo de 32 bits de PyWin." % info["label"]
    _run_installer(path, done, note)


def _why(e):
    from pywin.installers import Unsupported
    if isinstance(e, Unsupported):
        return str(e)
    if isinstance(e, MemoryError):
        return "no hay memoria suficiente para este paquete"
    if isinstance(e, OSError):
        return "error de disco (%s): puede que no quede espacio" % e
    return repr(e)


def _background(work, done, fallback=None):
    """work() -> message, in a thread while the desktop runs (big packages take
    a while); done(ok, message) is then called in the desktop's loop. If work
    raises _Fallback, fallback(why) is called there instead."""
    try:
        from desktop import wm as W
        desk = W.wm if W.wm is not None and W.wm.running else None
    except Exception:
        desk = None

    def body():
        try:
            r = (True, work())
        except _Fallback as e:
            r = (None, str(e))
        except Exception as e:
            r = (False, "No se pudo instalar: %s" % _why(e))

        def finish():
            if r[0] is None:
                if fallback is not None:
                    fallback(r[1])
                else:
                    done(False, "No se pudo instalar: " + r[1])
            else:
                done(*r)
        if desk is None:
            finish()
        else:
            desk.later(finish)
    if desk is None:
        body()
        return
    import _thread
    try:
        _thread.stack_size(32 * 1024)
    except Exception:
        pass
    _thread.start_new_thread(body, ())


# where the roots of an .msi are (installers/msi.py) -> CSIDL
MSI_ROOTS = {"PF": 0x26, "LOCALAPPDATA": 0x1C, "APPDATA": 0x1A, "PROGRAMDATA": 0x23, "PROGRAMS": 0x17,
             "STARTMENU": 0x16, "DESKTOP": 0x10, "DOCUMENTS": 0x05, "SYSTEM": 0x25, "WINDOWS": 0x24}


class _Dest:
    def folder(self, name):
        return _program_folder(name)

    def root(self, sym):
        from pywin import winpaths
        if sym in MSI_ROOTS:
            return winpaths.folder(MSI_ROOTS[sym])
        return winpaths.unix_folder("Temp")

    def temp(self):
        from pywin import winpaths
        return winpaths.unix_folder("Temp/pywin-instalar")


def _unpack(path, info):
    from pywin import installers, winpaths
    res = installers.unpack(path, info, _Dest())
    if not res["exe"]:
        raise installers.Unsupported("el paquete no contiene ningun programa .exe")
    _register(res["name"], res["folder"], res["exe"], res["publisher"], res["version"], res.get("shortcuts"))
    msg = "%s instalado en %s" % (res["name"], winpaths.windows(res["folder"]))
    if res.get("missing"):
        msg += " (faltan %d archivos)" % res["missing"]
    if res["chromium"] == "Electron":
        msg += ". Es una aplicacion Electron: se abrira con el motor web de SnakeyOS (compatibilidad parcial)"
    elif res["chromium"]:
        msg += (". Aviso: es una aplicacion %s y PyWin todavia no puede abrir aplicaciones Chromium"
                % res["chromium"])
    return msg


def _program_folder(name):
    from pywin import winpaths
    base = winpaths.folder(0x26)
    folder = base + "/" + name
    winpaths._make(folder)
    return folder


def _register(name, folder, exe, publisher="", version="", links=None):
    """The Uninstall key and the Start menu shortcuts, as an installer leaves them.
    links: [(name, program)] the installer's own shortcuts (NSIS, Inno Setup), else one for exe."""
    from pywin import winpaths, shortcut
    win_exe = winpaths.windows(exe)
    key = UNINSTALL[0] + "\\" + name
    reg = _load()
    reg[key] = {"DisplayName": [1, name], "DisplayIcon": [1, win_exe], "InstallLocation": [1, winpaths.windows(folder)],
                "UninstallString": [1, OWN + name], "Publisher": [1, publisher or "SnakeyOS (PyWin)"], "NoModify": [4, 1]}
    if version:
        reg[key]["DisplayVersion"] = [1, version]
    _save(reg)
    menu = winpaths.folder(0x17)
    made = set()
    for title, target in (links or [(name, exe)]):
        link = "".join(c for c in title if c not in '\\/:*?"<>|').strip(" .") or "Programa"
        if link.lower() in made:
            continue
        made.add(link.lower())
        win_target = winpaths.windows(target)
        with open(menu + "/" + link + ".lnk", "wb") as f:
            f.write(shortcut.write(win_target, workdir=winpaths.windows(target.rsplit("/", 1)[0]), description=title,
                                   icon=win_target))
    changed()


def _install_copy(path):
    """A program that is just an .exe (and maybe its DLLs next to it): copied into Program Files."""
    name = _nice_name(path)
    folder = _program_folder(name)
    src = path.rsplit("/", 1)[0]
    try:
        siblings = [n for n in os.listdir(src) if n.lower().endswith(".dll")]
    except OSError:
        siblings = []
    for n in [path.rsplit("/", 1)[-1]] + siblings:
        with open(src + "/" + n, "rb") as a, open(folder + "/" + n, "wb") as b:
            while True:
                chunk = a.read(65536)
                if not chunk:
                    break
                b.write(chunk)
    exe = folder + "/" + path.rsplit("/", 1)[-1]
    _register(name, folder, exe)
    from pywin import winpaths
    return "%s instalado en %s" % (name, winpaths.windows(folder))


def _run_installer(path, done, note=""):
    """A real installer: it runs in PyWin; what it leaves (Uninstall key, shortcuts) shows up after.
    note: why PyWin could not unpack it itself (said if it fails)."""
    from pywin import host
    before = set(p["key"] for p in programs())
    before_links = set(s["link"] for s in shortcuts())

    def finished(code):
        new = [p for p in programs() if p["key"] not in before]
        links = [s for s in shortcuts() if s["link"] not in before_links]
        changed()
        if new or links:
            names = ", ".join([p["name"] for p in new] or [s["name"] for s in links])
            done(True, "Instalado: " + names)
        elif code == 0:
            done(True, "El instalador ha terminado")
        else:
            done(False, "El instalador ha terminado con el codigo %#x" % code + (". " + note if note else ""))
    host.start(path, (), on_exit=finished)


# ---- uninstalling ----

def _split(command):
    """A Windows command line -> its parts (quotes keep spaces)."""
    out, cur, quoted = [], [], False
    for c in command:
        if c == '"':
            quoted = not quoted
        elif c == " " and not quoted:
            if cur:
                out.append("".join(cur))
                cur = []
        else:
            cur.append(c)
    if cur:
        out.append("".join(cur))
    return out


def _remove_tree(path):
    try:
        names = os.listdir(path)
    except OSError:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    for n in names:
        _remove_tree(path + "/" + n)
    try:
        os.rmdir(path)
    except OSError:
        pass


def _is_standard(path):
    """A special folder itself (Program Files, AppData...): never removed whole."""
    from pywin import winpaths
    low = path.rstrip("/").lower()
    if low in ("", "/disk"):
        return True
    return any(low == ("/disk/" + sub).rstrip("/").lower() for sub in winpaths.CSIDL.values())


def uninstall(program, done=None):
    done = done or (lambda ok, msg: None)
    cmd = program["uninstall"]
    from pywin.process import to_host
    if cmd.startswith(OWN):
        if program["location"] and not _is_standard(to_host(program["location"])):
            _remove_tree(to_host(program["location"]))
        reg = _load()
        reg.pop(program["key"], None)
        _save(reg)
        for s in shortcuts():
            if program["location"] and s["target"].lower().startswith(to_host(program["location"]).lower()):
                try:
                    os.remove(s["link"])
                except OSError:
                    pass
        changed()
        done(True, "%s desinstalado" % program["name"])
        return
    if cmd.lower().startswith("msiexec"):
        done(False, "Los programas de Windows Installer (.msi) todavia no se pueden desinstalar")
        return
    parts = _split(cmd)
    if not parts:
        done(False, "No se sabe como desinstalar %s" % program["name"])
        return
    from pywin import host

    def finished(code):
        changed()
        gone = all(p["key"] != program["key"] for p in programs())
        done(gone or code == 0, ("%s desinstalado" % program["name"]) if gone else
             "El desinstalador ha terminado (codigo %#x)" % code)
    host.start(to_host(parts[0]), tuple(parts[1:]), on_exit=finished)
