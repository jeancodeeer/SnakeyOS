# SnakeyOS settings, kept on the disk in /disk/etc/pyos.json.
import json

PATH = "/disk/etc/pyos.json"
_values = None


def _read(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _load():
    global _values
    if _values is None:
        _values = _read(PATH)
        if _values is None:                  # cut off while saving: the new copy may be whole
            _values = _read(PATH + ".tmp") or {}
    return _values


def get(key, default=None):
    return _load().get(key, default)


def set(key, value):
    _load()[key] = value
    try:
        write_safely(PATH, json.dumps(_values))
    except OSError:
        pass


def write_safely(path, text):
    """Write a whole file so that a crash leaves the old one or the new one:
    a temporary file first, then a rename over the old one."""
    import os
    try:
        os.mkdir(path.rsplit("/", 1)[0])
    except OSError:
        pass
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    if hasattr(os, "sync"):
        os.sync()
    try:
        os.rename(tmp, path)
    except OSError:                          # a file system that will not rename over a file
        os.remove(path)
        os.rename(tmp, path)
    if hasattr(os, "sync"):
        os.sync()
