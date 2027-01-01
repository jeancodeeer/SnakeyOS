# Compressed files in Archivos: take out .zip, .tar, .tar.gz, .tgz and .gz,
# and make .zip or .tar. MicroPython here can decompress but not compress, so
# the .zip files are "stored" (every reader opens them).
#
# Everything goes to a temporary name first and gets its real one only when it
# is whole: a damaged archive or a full disk leaves nothing behind.
import os
import struct
import deflate
from desktop import fileops, places
from desktop.places import join, basename, parent, is_dir
from office.zipper import crc32

CHUNK = 65536
DAMAGED = "El archivo comprimido está dañado."


def stem(path):
    name = basename(path)
    for e in (".tar.gz", ".tgz", ".tar", ".zip", ".gz"):
        if name.lower().endswith(e) and len(name) > len(e):
            return name[:-len(e)]
    return name


def _safe(name):
    """The parts of a name inside an archive: never outside the folder."""
    out = []
    for p in name.replace("\\", "/").split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            raise fileops.OpError("El archivo intenta escribir fuera de la carpeta: no se extrae.")
        for c in places.BAD_CHARS:
            p = p.replace(c, "_")
        out.append(p.rstrip(". ") or "_")
    return out


def _zip_entries(f):
    """[(name, method, crc, packed, size, header offset)] from the directory at the end."""
    end = f.seek(0, 2)
    f.seek(max(0, end - 66000))
    tail = f.read()
    at = tail.rfind(b"PK\x05\x06")
    if at < 0:
        raise fileops.OpError(DAMAGED)
    count, size, start = struct.unpack_from("<HII", tail, at + 10)
    f.seek(start)
    d = f.read(size)
    out, at = [], 0
    for _ in range(count):
        if d[at:at + 4] != b"PK\x01\x02":
            raise fileops.OpError(DAMAGED)
        flags, method = struct.unpack_from("<HH", d, at + 8)
        crc, csize, usize, nlen, xlen, clen = struct.unpack_from("<IIIHHH", d, at + 16)
        local, = struct.unpack_from("<I", d, at + 42)
        name = d[at + 46:at + 46 + nlen]
        try:
            name = name.decode()
        except UnicodeError:
            name = "".join(chr(b) for b in name)
        if flags & 1:
            raise fileops.OpError("El ZIP tiene contraseña: no se puede abrir.")
        if method not in (0, 8):
            raise fileops.OpError("El ZIP usa una compresión que no se conoce.")
        out.append((name, method, crc, csize, usize, local))
        at += 46 + nlen + xlen + clen
    return out


def _write(job, path, read, size=None, crc=None):
    """A new file from read(n); size and crc, if known, are checked."""
    n, c = 0, 0
    with open(path, "wb") as out:
        while True:
            job.check()
            data = read(CHUNK if size is None else min(CHUNK, size - n))
            if not data:
                break
            if out.write(data) != len(data):
                raise OSError(28)
            n += len(data)
            if crc is not None:
                c = crc32(data, c)
            job.advance(len(data))
    if (size is not None and n != size) or (crc is not None and c != crc):
        raise fileops.OpError(DAMAGED)


def _dirs(base, parts):
    for p in parts:
        base = join(base, p)
        if not is_dir(base):
            os.mkdir(base)
    return base


def _free_name(folder, parts):
    return join(folder, places.unique(folder, parts[-1]))


def _unzip(job, src, into):
    with open(src, "rb") as f:
        entries = _zip_entries(f)
        job.total = sum(e[4] for e in entries)
        sp = places.space(into)
        if sp and job.total > sp[1]:
            raise OSError(28)
        for name, method, crc, csize, usize, local in entries:
            parts = _safe(name)
            if not parts:
                continue
            if name.endswith("/"):
                _dirs(into, parts)
                continue
            job.current = parts[-1]
            f.seek(local + 26)
            nlen, xlen = struct.unpack("<HH", f.read(4))
            f.seek(local + 30 + nlen + xlen)
            body = deflate.DeflateIO(f, deflate.RAW, 15) if method == 8 else f
            _write(job, _free_name(_dirs(into, parts[:-1]), parts), body.read, usize, crc)


def _exactly(s, n):
    out = b""
    while len(out) < n:
        d = s.read(n - len(out))
        if not d:
            raise fileops.OpError(DAMAGED)
        out += d
    return out


def _untar(job, s, into):
    longname = None
    while True:
        job.check()
        h = _exactly(s, 512)
        if h == bytes(512):
            return
        try:
            size = int(h[124:136].rstrip(b" \0").strip() or b"0", 8)
        except ValueError:
            raise fileops.OpError(DAMAGED)
        kind = h[156:157]
        pad = (512 - size % 512) % 512
        if kind in (b"L", b"x", b"g"):
            data = _exactly(s, size + pad)[:size]
            if kind == b"L":
                longname = data.rstrip(b"\0").decode()
            elif kind == b"x":
                for line in data.decode().split("\n"):
                    if " path=" in line:
                        longname = line.split(" path=", 1)[1]
            continue
        name = h[:100].split(b"\0")[0].decode()
        prefix = h[345:500].split(b"\0")[0].decode() if h[257:262] == b"ustar" else ""
        name = longname or (prefix + "/" + name if prefix else name)
        longname = None
        parts = _safe(name)
        if kind == b"5" and parts:
            _dirs(into, parts)
        left = [size]

        def read(n):
            d = s.read(min(n, left[0])) if left[0] else b""
            left[0] -= len(d)
            return d
        if kind in (b"0", b"\0", b"7") and parts:
            job.current = parts[-1]
            _write(job, _free_name(_dirs(into, parts[:-1]), parts), read, size)
        while left[0]:                      # links and devices: skipped
            if not read(CHUNK):
                raise fileops.OpError(DAMAGED)
        if pad:
            _exactly(s, pad)


def _unpack(job, src, into):
    low = src.lower()
    try:
        if low.endswith(".zip"):
            _unzip(job, src, into)
            return
        with open(src, "rb") as f:
            if low.endswith(".tar"):
                _untar(job, f, into)
                return
            z = deflate.DeflateIO(f, deflate.GZIP, 15)
            if low.endswith((".tar.gz", ".tgz")):
                _untar(job, z, into)
            else:
                _write(job, join(into, stem(src)), z.read)
    except (ValueError, EOFError, UnicodeError):
        raise fileops.OpError(DAMAGED)
    except OSError as e:
        if e.args and e.args[0] == 22:      # what deflate says about bad data
            raise fileops.OpError(DAMAGED)
        raise


def _finished(job, what, out):
    job.made.append(out)
    job.changed.add(parent(out))
    fileops.note(what, [("created", out)])


def extract_job(src, folder):
    """A Job that takes an archive out into a new folder (a .gz: one file) in `folder`."""
    def work(job):
        job.current = src
        tmp = fileops.temp_path(folder)
        os.mkdir(tmp)
        try:
            _unpack(job, src, tmp)
            low = src.lower()
            one = low.endswith(".gz") and not low.endswith(".tar.gz")
            out = join(folder, places.unique(folder, stem(src)))
            if one:
                os.rename(join(tmp, stem(src)), out)
                os.rmdir(tmp)
            else:
                os.rename(tmp, out)
        except BaseException:
            fileops._discard(tmp)
            raise
        _finished(job, "Extraer", out)
    return fileops.Job("extract", [src], folder, work=work, title="Extrayendo")


def _walk(path, name, out):
    d = is_dir(path)
    out.append((path, name + "/" if d else name, 0 if d else os.stat(path)[6]))
    if d:
        for n in os.listdir(path):
            _walk(join(path, n), name + "/" + n, out)


def _copy(job, path, out, size):
    left = size
    with open(path, "rb") as a:
        while left:
            job.check()
            d = a.read(min(CHUNK, left))
            if not d:
                raise OSError(5)
            if out.write(d) != len(d):
                raise OSError(28)
            left -= len(d)
            job.advance(len(d))


def _zip(job, items, out):
    central = bytearray()
    at = 0
    for path, name, size in items:
        job.current = path
        crc = 0
        if size:
            with open(path, "rb") as a:
                while True:
                    job.check()
                    d = a.read(CHUNK)
                    if not d:
                        break
                    crc = crc32(d, crc)
        raw = name.encode()
        head = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0x0800, 0, 0, 0x5C21, crc, size, size, len(raw), 0) + raw
        out.write(head)
        if not name.endswith("/"):
            _copy(job, path, out, size)
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0x0800, 0, 0, 0x5C21, crc, size, size,
                               len(raw), 0, 0, 0, 0, 0, at) + raw
        at += len(head) + size
    out.write(central)
    end = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(items), len(items), len(central), at, 0)
    if out.write(end) != len(end):
        raise OSError(28)


def _tar(job, items, out):
    for path, name, size in items:
        job.current = path
        raw = name.encode()
        if len(raw) > 99:
            out.write(_header(b"././@LongLink", len(raw) + 1, b"L"))
            out.write(raw + bytes(512 - len(raw) % 512))
        out.write(_header(raw[:99], size, b"5" if name.endswith("/") else b"0"))
        if size:
            _copy(job, path, out, size)
            out.write(bytes((512 - size % 512) % 512))
    if out.write(bytes(1024)) != 1024:
        raise OSError(28)


def _header(name, size, kind):
    h = bytearray(512)

    def put(at, data):
        h[at:at + len(data)] = data
    put(0, name)
    put(100, b"0000644\0" if kind != b"5" else b"0000755\0")
    put(108, b"0000000\0")
    put(116, b"0000000\0")
    put(124, ("%011o\0" % size).encode())
    put(136, b"00000000000\0")
    put(148, b"        ")
    put(156, kind)
    put(257, b"ustar\x0000")
    put(148, ("%06o\0 " % sum(h)).encode())
    return h


def create_job(paths, dest):
    """A Job that packs these files and folders into `dest` (.zip or .tar)."""
    def work(job):
        items = []
        for p in paths:
            job.check()
            _walk(p, basename(p), items)
        job.total = sum(i[2] for i in items)
        folder = parent(dest)
        tmp = fileops.temp_path(folder)
        try:
            with open(tmp, "wb") as out:
                (_tar if dest.lower().endswith(".tar") else _zip)(job, items, out)
            out_path = join(folder, places.unique(folder, basename(dest)))
            os.rename(tmp, out_path)
        except BaseException:
            fileops._discard(tmp)
            raise
        _finished(job, "Comprimir", out_path)
    return fileops.Job("compress", paths, parent(dest), work=work, title="Comprimiendo")


def ask_compress(paths, folder):
    from desktop import wm
    first = basename(paths[0]) if len(paths) == 1 else "Archivos"
    i = first.rfind(".")
    name = (first[:i] if i > 0 and not is_dir(paths[0]) else first) + ".zip"

    def done(n):
        n = n.strip() or name
        if not n.lower().endswith((".zip", ".tar")):
            n += ".zip"
        why = places.check_name(n)
        if why:
            wm.wm.toast("error: " + why)
            return
        fileops.start(create_job(paths, join(folder, n)))
    wm.wm.ask("Comprimir", "Nombre del archivo (.zip o .tar):", name, done)


def ask_extract(path):
    """A double click on an archive."""
    from desktop import wm

    def done(ok):
        if ok:
            fileops.start(extract_job(path, parent(path)))
    wm.wm.confirm("¿Extraer «%s»?" % basename(path), "Se creará una carpeta a su lado.", done)
