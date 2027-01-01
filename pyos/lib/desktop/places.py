# The user's folders, the trash, and opening a file with the right app.
import os

ROOT = "/disk"
NAMES = ("Escritorio", "Documentos", "Descargas", "Imagenes", "Musica")
TRASH_NAME = ".Papelera"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_dir(path):
    try:
        return os.stat(path)[0] & 0x4000 != 0
    except OSError:
        return False


def home():
    """Where the user's folders live: the hard disk (in RAM if there is none)."""
    return ROOT


def path(name):
    return home() + "/" + name


def desktop():
    return path("Escritorio")


def trash():
    return path(TRASH_NAME)


def ensure():
    """Create the user's folders the first time, with a welcome note."""
    base = home()
    for d in (base,) + tuple(base + "/" + n for n in NAMES + (TRASH_NAME,)):
        try:
            os.mkdir(d)
        except OSError:
            pass
    welcome = desktop() + "/Bienvenida.txt"
    if not _exists(welcome) and not _exists(base + "/.bienvenida"):
        with open(welcome, "w") as f:
            f.write("Bienvenido a SnakeyOS.\n\n"
                    "- Clic derecho en el escritorio: nueva carpeta, nuevo documento, fondo.\n"
                    "- Doble clic en un icono para abrirlo; arrástralo para moverlo.\n"
                    "- El botón SnakeyOS (arriba a la izquierda) abre el lanzador.\n"
                    "- Las apps son archivos .py: instala más desde la Tienda.\n")
        with open(base + "/.bienvenida", "w") as f:
            f.write("1")


def unique(folder, name):
    """name, or 'name 2', 'name 3'... so nothing is overwritten."""
    if not _exists(folder + "/" + name):
        return name
    stem, dot, ext = name.rpartition(".") if "." in name[1:] else (name, "", "")
    i = 2
    while True:
        candidate = "%s %d%s%s" % (stem, i, dot, ext)
        if not _exists(folder + "/" + candidate):
            return candidate
        i += 1


def join(folder, name):
    return ("/" if folder == "/" else folder.rstrip("/") + "/") + name


def new_folder(folder, name="Carpeta nueva"):
    name = unique(folder, name)
    os.mkdir(join(folder, name))
    return name


def new_file(folder, name="Documento nuevo.txt", text=""):
    name = unique(folder, name)
    with open(join(folder, name), "w") as f:
        f.write(text)
    return name


BAD_CHARS = '\\/:*?"<>|'


def check_name(name):
    """Why this name cannot be used on the disk (Spanish text), or None if it can."""
    if not name or name in (".", ".."):
        return "Escribe un nombre."
    for c in name:
        if c in BAD_CHARS or ord(c) < 32:
            return "El nombre no puede llevar ninguno de estos signos:  \\ / : * ? \" < > |"
    if name[-1] in ". ":
        return "El nombre no puede acabar en punto ni en espacio."
    if len(name) > 200:
        return "El nombre es demasiado largo."
    return None


def rename(folder, old, new):
    """Rename without ever overwriting: a taken name becomes 'name 2'. Returns the new name."""
    new = new.strip().replace("/", "-")
    if not new or new == old:
        return old
    why = check_name(new)
    if why:
        raise ValueError(why)
    if new.lower() != old.lower():             # only the case changes: FAT says it "exists"
        new = unique(folder, new)
    os.rename(join(folder, old), join(folder, new))
    return new


# ---- mounted volumes ----

def mounts():
    """Where the file systems hang: ["/", "/disk", ...]."""
    try:
        import vfs
        return [m[1] for m in vfs.mount()]
    except Exception:
        out = ["/", "/disk"]
        try:
            if os.statvfs("/usb") != os.statvfs("/"):
                out.append("/usb")
        except (OSError, AttributeError):
            pass
        return out


def mount_of(path_):
    """The volume a path is on: '/', '/disk', '/usb'..."""
    best = "/"
    for m in mounts():
        if m != "/" and (path_ == m or path_.startswith(m + "/")) and len(m) > len(best):
            best = m
    return best


def space(path_):
    """(total, free) bytes of the volume a path is on, or None."""
    try:
        st = os.statvfs(path_)
        block = st[1] or st[0]
        return st[2] * block, st[3] * block
    except (OSError, AttributeError, IndexError):
        return None


def label(path_):
    """The name people see for a path: 'Imágenes' for /disk/Imagenes, 'Disco' for /disk."""
    fixed = {"/": "Sistema", "/disk": "Disco", "/usb": "Memoria USB", trash(): "Papelera",
             path("Imagenes"): "Imágenes", path("Musica"): "Música"}
    return fixed.get(path_) or path_.rstrip("/").rsplit("/", 1)[-1]


def parent(path_):
    return path_.rstrip("/").rsplit("/", 1)[0] or "/"


def basename(path_):
    return path_.rstrip("/").rsplit("/", 1)[-1]


def protected(path_):
    """Folders the system needs: they cannot be renamed, moved or deleted."""
    p = path_.rstrip("/") or "/"
    return p in ("/", ROOT, ROOT + "/boot", ROOT + "/EFI", ROOT + "/system", "/usb", "/dev", "/proc", trash()) or p in [path(n) for n in NAMES] or p in mounts()


def real_time(t):
    """Is t a date? (before 1990 or in the future: the disk did not note one)"""
    import time
    return 631152000 < t < time.time() + 172800


def mtime(path_):
    """When a file was last changed (seconds since 1970), or None if the disk does not say."""
    try:
        t = os.stat(path_)[8]
        return t if real_time(t) else None
    except OSError:
        return None


# ---- the trash: things keep their name; .origen.json remembers where they were ----

ORIGINS = ".origen.json"


def trash_info():
    """{name in the trash: [original path, when]}"""
    import json
    for f_name in (ORIGINS, ORIGINS + ".nuevo"):
        try:
            with open(join(trash(), f_name)) as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            pass
    return {}


def save_trash_info(info):
    import json
    p = join(trash(), ORIGINS)
    with open(p + ".nuevo", "w") as f:         # whole first, then in its place
        json.dump(info, f)
    if _exists(p):
        os.remove(p)
    os.rename(p + ".nuevo", p)


def trash_items():
    try:
        return [n for n in os.listdir(trash()) if not n.startswith(ORIGINS)]
    except OSError:
        return []


def to_trash(path_):
    """Move a file or folder to the trash (deleting from the trash removes it).
    Returns its name there. Nothing is lost if it cannot be done: OSError."""
    t = trash()
    if path_.startswith(t + "/"):
        remove(path_)
        return None
    from desktop import fileops
    return fileops.trash_one(path_)


def remove(path_):
    if is_dir(path_):
        for n in os.listdir(path_):
            remove(join(path_, n))
        os.rmdir(path_)
    else:
        os.remove(path_)


def empty_trash():
    """Delete for good what is in the trash; returns how many things there were."""
    t = trash()
    count, problem = 0, None
    for n in trash_items():
        try:
            remove(join(t, n))
            count += 1
        except OSError as e:
            problem = e
    if problem:
        raise problem
    save_trash_info({})
    return count


def copy(src, dst_folder):
    """Copy a file or folder into dst_folder (never overwriting); returns the new name."""
    from desktop import fileops
    return fileops.copy_one(src, dst_folder)


IMAGES = (".png", ".bmp", ".gif", ".jpg", ".jpeg", ".webp", ".svg")
_KINDS = {}
for _k, _exts in (("image", IMAGES), ("sound", (".wav", ".mp3", ".m4a", ".aac")),
                  ("video", (".mp4", ".m4v", ".mov")), ("web", (".html", ".htm")), ("python", (".py",)),
                  ("sheet", (".csv", ".xlsx")), ("document", (".docx",)), ("slides", (".pptx",)),
                  ("pdf", (".pdf",)), ("exe", (".exe",)), ("archive", (".zip", ".tar", ".gz", ".tgz")),
                  ("binary", (".bin", ".img", ".iso", ".mpy", ".pkf", ".dll", ".dat"))):
    for _e in _exts:
        _KINDS[_e] = _k


def ext(name):
    """'.txt' for 'Notas.TXT' ('' if there is none)."""
    name = name.rsplit("/", 1)[-1]
    i = name.rfind(".")
    return name[i:].lower() if i > 0 else ""


def kind_of_name(name):
    """The kind a file's name says, without touching the disk."""
    return _KINDS.get(ext(name), "text")


def kind(path_):
    """What a path is, for icons: folder, image, sound, web, app, python, text..."""
    if is_dir(path_):
        return "folder"
    k = kind_of_name(path_)
    if k == "python":
        from desktop import apps
        return "app" if apps.read_header(path_) else "python"
    return k


# ---- which app opens what ----

_OPENERS = {"image": ("images", "paint"), "sound": ("music", "videos"), "video": ("videos",),
            "web": ("browser", "editor", "bloc"), "python": ("editor", "bloc"), "app": ("editor", "bloc"),
            "sheet": ("hoja", "bloc"), "document": ("escritor",), "slides": ("presentaciones",),
            "pdf": ("browser",), "exe": ("pywin",), "archive": (), "text": ("bloc", "editor", "escritor"),
            "binary": ("editor",)}


def openers(path_):
    """The names of the apps that can open a file, the usual one first."""
    from desktop import apps
    k = kind(path_)
    have = apps.app_files()
    out = [n for n in _OPENERS.get(k, ()) if n in apps.BUILTIN or n in have]
    if ext(path_) == ".m4a":
        out = ["videos", "music"]
    chosen = default_app(path_)
    if chosen:
        out = [chosen] + [n for n in out if n != chosen]
    for n in ("bloc", "editor"):               # anything can be looked at as text
        if n not in out and k != "folder" and (n in apps.BUILTIN or n in have):
            out.append(n)
    return out


def default_app(path_):
    """The app the user chose for this kind of file, or None."""
    from pyos import config
    from desktop import apps
    n = (config.get("apps_por_defecto") or {}).get(ext(path_))
    return n if n and (n in apps.BUILTIN or n in apps.app_files()) else None


def set_default_app(path_, name):
    """Always open files with this extension with app `name` (None: as the system does)."""
    from pyos import config
    d = dict(config.get("apps_por_defecto") or {})
    if name:
        d[ext(path_)] = name
    else:
        d.pop(ext(path_), None)
    config.set("apps_por_defecto", d)


def open_with(path_, name):
    from desktop import wm
    if name == "pywin":
        from pywin import host
        return host.start(path_)
    return wm.wm.launch(name, "file://" + path_ if name == "browser" else path_)


def open_path(path_):
    """Open a file or folder with the app that suits it."""
    from desktop import wm, apps
    k = kind(path_)
    w = wm.wm
    if k == "folder":
        return w.launch("files", path_)
    if k == "archive" and ext(path_) in (".zip", ".tar", ".gz", ".tgz"):
        from desktop import archives
        return archives.ask_extract(path_)
    chosen = default_app(path_)
    if k == "app" and not chosen:
        name = apps.install(path_) if not path_.startswith(("/apps/", "/disk/apps/")) else path_.rsplit("/", 1)[-1][:-3]
        apps.scan()
        return w.launch(name)
    return open_with(path_, chosen or (openers(path_) or ["editor"])[0])
