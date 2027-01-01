# Instantáneas: copies of the user's settings and documents, kept on the disk
# in /disk/.instantaneas/<date>/, to go back to after a mistake.
#
# A snapshot is its files plus manifest.json, written last: a folder without a
# manifest is a copy that was cut off and is never offered nor restored from.
import json
import os
import time

from pyos import config

ROOT = "/disk"
STORE = ".instantaneas"
# what a snapshot holds; "etc" is the settings and the user accounts
ALWAYS = ("etc", "Escritorio", "Documentos")
EXTRA = ("Imagenes", "Musica", "Descargas")
MARGIN = 256 * 1024                          # disk space that is never filled


def _store():
    return ROOT + "/" + STORE


def _walk(rel, out):
    """Collect (path relative to the disk, size) of every file under rel."""
    try:
        st = os.stat(ROOT + "/" + rel)
    except OSError:
        return
    if st[0] & 0x4000:
        for name in sorted(os.listdir(ROOT + "/" + rel)):
            _walk(rel + "/" + name, out)
    elif not rel.endswith(".tmp"):
        out.append((rel, st[6]))


def _mkdirs(path):
    parts = path.split("/")[1:-1]
    done = ""
    for p in parts:
        done += "/" + p
        try:
            os.mkdir(done)
        except OSError:
            pass


def _copy(source, target):
    """Copy through a temporary file, so the target is never left half written."""
    _mkdirs(target)
    tmp = target + ".tmp"
    with open(source, "rb") as a:
        with open(tmp, "wb") as b:
            while True:
                piece = a.read(16384)
                if not piece:
                    break
                b.write(piece)
    try:
        os.rename(tmp, target)
    except OSError:
        os.remove(target)
        os.rename(tmp, target)


def _remove(path):
    try:
        if os.stat(path)[0] & 0x4000:
            for name in os.listdir(path):
                _remove(path + "/" + name)
            os.rmdir(path)
        else:
            os.remove(path)
    except OSError:
        pass


def free_bytes():
    st = os.statvfs(ROOT)
    return (st[0] or st[1]) * st[3]


def listing():
    """The complete snapshots, newest first: dicts with id, label, when, files, size."""
    out = []
    try:
        names = os.listdir(_store())
    except OSError:
        return out
    for name in sorted(names, reverse=True):
        try:
            with open(_store() + "/" + name + "/manifest.json") as f:
                m = json.load(f)
            m["id"] = name
            out.append(m)
        except (OSError, ValueError):
            pass
    return out


def create(label="", extra=False, progress=None):
    """Make a snapshot now. extra: also pictures, music and downloads.
    progress(done, total) is called file by file. Returns its manifest."""
    files = []
    for folder in ALWAYS + (EXTRA if extra else ()):
        _walk(folder, files)
    size = sum(n for _, n in files)
    if size + MARGIN > free_bytes():
        raise OSError("no hay sitio: hacen falta %d KB y quedan %d KB" % ((size + MARGIN) >> 10, free_bytes() >> 10))
    t = time.localtime()
    name = base = "%04d%02d%02d-%02d%02d%02d" % t[:6]
    n = 1
    _mkdirs(_store() + "/x")
    while True:
        try:
            os.mkdir(_store() + "/" + name)
            break
        except OSError:
            n += 1
            if n > 99:
                raise
            name = "%s-%02d" % (base, n)
    folder = _store() + "/" + name
    try:
        for i, (rel, _) in enumerate(files):
            _copy(ROOT + "/" + rel, folder + "/files/" + rel)
            if progress:
                progress(i + 1, len(files))
        manifest = {"label": label, "when": "%02d/%02d/%04d %02d:%02d" % (t[2], t[1], t[0], t[3], t[4]),
                    "files": [rel for rel, _ in files], "size": size}
        config.write_safely(folder + "/manifest.json", json.dumps(manifest))
    except Exception:
        _remove(folder)
        raise
    manifest["id"] = name
    return manifest


def restore(ident, progress=None, safety=True):
    """Put back every file of a snapshot. Files made since then stay. With
    safety, what is there now is saved in a new snapshot first."""
    found = [m for m in listing() if m["id"] == ident]
    if not found:
        raise ValueError("esa instantánea no existe o está incompleta")
    m = found[0]
    folder = _store() + "/" + ident + "/files/"
    for rel in m["files"]:                        # all of it must be there before touching anything
        if ".." in rel.split("/"):
            raise ValueError("instantánea dañada")
        os.stat(folder + rel)
    if safety:
        create("Antes de restaurar", any(r.split("/")[0] in EXTRA for r in m["files"]))
    for i, rel in enumerate(m["files"]):
        _copy(folder + rel, ROOT + "/" + rel)
        if progress:
            progress(i + 1, len(m["files"]))
    if hasattr(os, "sync"):
        os.sync()
    reload_settings()
    return len(m["files"])


def reload_settings():
    """Use the restored settings and accounts without a restart."""
    config._values = None
    try:
        from kernel import users
        users._accounts = None
    except ImportError:
        pass


def delete(ident):
    if "/" in ident or ident in ("", ".", ".."):
        raise ValueError("nombre no válido")
    _remove(_store() + "/" + ident)
