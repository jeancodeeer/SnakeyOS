# Saving and opening documents for the office apps: the format comes from
# the file's extension, as in Office ("informe.docx", "cuentas.xlsx").
#
# write() never leaves a half-written document: the new contents go to a
# temporary file beside it, which takes the document's name only once it is
# complete. If the machine stops in the middle, read() finds one or the other.
import os

TMP = ".tmp~"


def ext(path):
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def with_ext(path, extension):
    """path with its extension changed (or added)."""
    folder, sep, name = path.rpartition("/")
    base = name.rsplit(".", 1)[0] if "." in name else name
    return (folder + "/" if sep else "") + base + "." + extension


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_dir(path):
    try:
        return bool(os.stat(path)[0] & 0x4000)
    except OSError:
        return path == "/"


def make_folder(folder):
    """Create a folder and the ones above it."""
    done = ""
    for part in folder.strip("/").split("/"):
        done += "/" + part
        try:
            os.mkdir(done)
        except OSError:
            pass


def write(path, data):
    if isinstance(data, str):
        data = data.encode()
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    if folder and not exists(folder):
        make_folder(folder)
    tmp = path + TMP
    try:
        with open(tmp, "wb") as f:
            n = f.write(data)
            if n is not None and n != len(data):       # a full disk can write only a part
                raise OSError(28)
            f.flush()
        if os.stat(tmp)[6] != len(data):
            raise OSError(28)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        os.rename(tmp, path)
    except OSError:                                    # a file system that does not replace on rename
        os.remove(path)
        os.rename(tmp, path)
    if hasattr(os, "sync"):
        os.sync()


def read(path):
    try:
        f = open(path, "rb")
    except OSError:
        tmp = path + TMP                               # stopped between the two steps of write()
        if not exists(tmp):
            raise
        os.rename(tmp, path)
        f = open(path, "rb")
    with f:
        return f.read()
