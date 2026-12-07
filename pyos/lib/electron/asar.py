# Electron's .asar archives: the app's JavaScript, HTML and pictures packed in
# one file (resources/app.asar), like a tar without compression.
#
#   [4 bytes: 4][4 bytes: header size H]          a Chromium "pickle" holding one uint32
#   [4 bytes: H - 4][4 bytes: JSON length][JSON]  the header: a pickle holding a string
#   the files' bytes, one after another, from byte 8 + H
#
# The JSON is a tree: {"files": {"name": {"files": {...}}            a folder
#                                 "name": {"size": n, "offset": "k"} a file at 8 + H + k
#                                 "name": {"link": "other/path"}     a symbolic link
#                                 "name": {"size": n, "unpacked": true}  kept outside, in
#                                                                     app.asar.unpacked/name
# Nothing is read whole: the header once, then each file by seeking to it.
#
#   a = Archive("/disk/Program Files/X/resources/app.asar")
#   a.read("package.json"), a.listdir("node_modules"), a.stat("dist") -> ("dir", 0)
#
# Paths that go through an archive (".../app.asar/dist/index.html") are what
# Electron's own fs understands: stat(), read(), listdir() below do the same.
import json
import os
import struct


class AsarError(OSError):
    pass


def _u32(b, i):
    return struct.unpack_from("<I", b, i)[0]


class Archive:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            head = f.read(16)
            if len(head) < 16 or _u32(head, 0) != 4:
                raise AsarError("%s no es un archivo .asar" % path)
            size = _u32(head, 4)                     # the header pickle
            json_len = _u32(head, 12)
            if json_len > size or size > 256 << 20:
                raise AsarError("%s: cabecera .asar danada" % path)
            f.seek(16)
            text = f.read(json_len)
        self.base = 8 + size
        self.tree = json.loads(text.decode("utf-8"))
        try:
            self.mtime = os.stat(path)[8]
        except OSError:
            self.mtime = 0

    # ---- the tree ----
    def _walk(self, inner, follow=True, depth=0):
        node = self.tree
        parts = [p for p in inner.split("/") if p and p != "."]
        i = 0
        while i < len(parts):
            p = parts[i]
            kids = node.get("files")
            if kids is None:
                return None
            if p == "..":
                return None
            node = kids.get(p)
            if node is None:
                return None
            if "link" in node and (follow or i + 1 < len(parts)):
                if depth > 16:
                    return None
                target = node["link"].strip("/") + "/" + "/".join(parts[i + 1:])
                return self._walk(target, follow, depth + 1)
            i += 1
        return node

    def entry(self, inner, follow=True):
        """The header's dict for a path inside the archive, or None."""
        return self._walk(inner, follow)

    def stat(self, inner, follow=True):
        """("dir", 0), ("file", size), ("link", 0) or None."""
        e = self._walk(inner, follow)
        if e is None:
            return None
        if "files" in e:
            return ("dir", 0)
        if "link" in e:
            return ("link", 0)
        return ("file", int(e.get("size", 0)))

    def listdir(self, inner):
        e = self._walk(inner)
        if e is None or "files" not in e:
            raise AsarError("ENOENT: no such directory in archive: " + inner)
        return list(e["files"].keys())

    def read(self, inner):
        e = self._walk(inner)
        if e is None:
            raise AsarError("ENOENT: no such file in archive: " + inner)
        if "files" in e:
            raise AsarError("EISDIR: is a directory: " + inner)
        if e.get("unpacked"):
            with open(self.path + ".unpacked/" + inner.strip("/"), "rb") as f:
                return f.read()
        size = int(e.get("size", 0))
        with open(self.path, "rb") as f:
            f.seek(self.base + int(e.get("offset", "0")))
            data = f.read(size)
        if len(data) != size:
            raise AsarError("EIO: archive is cut short: " + inner)
        return data

    def unpacked(self, inner):
        e = self._walk(inner)
        return bool(e is not None and e.get("unpacked"))


# ---- paths that may go through an archive ----

_open = {}          # archive path -> Archive


def archive(path):
    a = _open.get(path)
    if a is None:
        a = Archive(path)
        if len(_open) > 8:
            _open.clear()
        _open[path] = a
    return a


def _is_file(path):
    try:
        return not (os.stat(path)[0] & 0x4000)
    except OSError:
        return False


def split(path):
    """(archive path, path inside it) when `path` goes through an .asar file, else None."""
    i = path.find(".asar")
    while i >= 0:
        end = i + 5
        if end == len(path) or path[end] == "/":
            head = path[:end]
            if _is_file(head):
                return head, path[end + 1:]
        i = path.find(".asar", end)
    return None


def stat(path):
    """("dir"|"file", size, mtime) for a real or archived path, or None."""
    s = split(path)
    if s is not None:
        try:
            a = archive(s[0])
        except (OSError, ValueError):
            return None
        if not s[1]:
            return ("dir", 0, a.mtime)
        st = a.stat(s[1])
        return None if st is None else (st[0], st[1], a.mtime)
    try:
        st = os.stat(path)
    except OSError:
        return None
    return ("dir" if st[0] & 0x4000 else "file", st[6], st[8])


def read(path):
    s = split(path)
    if s is not None:
        return archive(s[0]).read(s[1])
    with open(path, "rb") as f:
        return f.read()


def listdir(path):
    s = split(path)
    if s is not None:
        return archive(s[0]).listdir(s[1])
    return os.listdir(path)


def build(files):
    """An .asar's bytes for {path: bytes} (tests, and apps unpacked by hand)."""
    tree = {"files": {}}
    blobs = []
    offset = 0
    for name in sorted(files):
        data = files[name]
        node = tree
        parts = name.strip("/").split("/")
        for p in parts[:-1]:
            node = node["files"].setdefault(p, {"files": {}})
        node["files"][parts[-1]] = {"size": len(data), "offset": str(offset)}
        blobs.append(data)
        offset += len(data)
    text = json.dumps(tree).encode()
    pad = (4 - len(text) % 4) % 4
    header = struct.pack("<II", len(text) + pad + 4, len(text)) + text + b"\0" * pad
    return struct.pack("<II", 4, len(header)) + header + b"".join(blobs)
