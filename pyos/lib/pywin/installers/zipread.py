# ZIP archives read straight from the file, entry by entry: a .nupkg, an
# .msix or a portable .zip can be far bigger than memory. The archive may
# sit inside a bigger file (an .exe with a zip appended or in a resource):
# offsets are corrected the way self-extracting archives need.
#
#   z = Zip(region)                 # ValueError if there is no zip there
#   for e in z.entries: e.name, e.size
#   z.read(e)                       # small entries: their bytes
#   z.extract(e, "/disk/x/file")    # any size, in pieces
from pywin.installers.binfile import (Inflater, Unsupported, copy_out, make_dirs, text, u16, u32, u64, CHUNK)

MAX_READ = 32 << 20                  # read() is for small things (manifests): refuse damaged sizes


class Entry:
    __slots__ = ("name", "method", "flags", "csize", "size", "local")

    def __repr__(self):
        return "<%s %d>" % (self.name, self.size)


def find_end(region):
    """Offset of the end-of-central-directory record, or -1."""
    n = min(region.size, 65536 + 22)
    tail = region.read_at(region.size - n, n)
    at = tail.rfind(b"PK\x05\x06")
    while at >= 0:
        if at + 22 <= len(tail) and at + 22 + u16(tail, at + 20) <= len(tail):
            return region.size - n + at
        at = tail.rfind(b"PK\x05\x06", 0, at)
    return -1


class Zip:
    def __init__(self, region):
        self.region = region
        end = find_end(region)
        if end < 0:
            raise ValueError("no es un archivo zip")
        rec = region.read_at(end, 22)
        count, cd_size, cd_off = u16(rec, 10), u32(rec, 12), u32(rec, 16)
        cd_at = end - cd_size
        if count == 0xFFFF or cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:      # ZIP64
            loc = region.read_at(end - 20, 20)
            if loc[:4] == b"PK\x06\x07":
                z64_off = u64(loc, 8)
                # where the ZIP64 record really is: right before the locator
                z64_at = end - 20 - 56
                rec64 = region.read_at(z64_at, 56)
                if rec64[:4] == b"PK\x06\x06":
                    count, cd_size, cd_off = u64(rec64, 32), u64(rec64, 40), u64(rec64, 48)
                    cd_at = z64_at - cd_size
                    self.delta = z64_at - z64_off
        if not hasattr(self, "delta"):
            self.delta = cd_at - cd_off           # bytes in front of the zip (a self-extractor's .exe)
        if cd_at < 0 or cd_size > region.size:
            raise ValueError("directorio zip danado")
        cd = region.read_at(cd_at, cd_size)
        self.entries = []
        at = 0
        for _ in range(count):
            if cd[at:at + 4] != b"PK\x01\x02":
                raise ValueError("directorio zip danado")
            e = Entry()
            e.flags, e.method = u16(cd, at + 8), u16(cd, at + 10)
            e.csize, e.size = u32(cd, at + 20), u32(cd, at + 24)
            nlen, xlen, clen = u16(cd, at + 28), u16(cd, at + 30), u16(cd, at + 32)
            e.local = u32(cd, at + 42)
            raw = cd[at + 46:at + 46 + nlen]
            e.name = text(raw) if e.flags & 0x800 else "".join(chr(b) for b in raw)
            if e.size == 0xFFFFFFFF or e.csize == 0xFFFFFFFF or e.local == 0xFFFFFFFF:
                self._zip64_extra(e, cd[at + 46 + nlen:at + 46 + nlen + xlen])
            self.entries.append(e)
            at += 46 + nlen + xlen + clen
        self.by_name = {}
        for e in self.entries:
            self.by_name[e.name.replace("\\", "/").lower()] = e

    @staticmethod
    def _zip64_extra(e, extra):
        i = 0
        while i + 4 <= len(extra):
            tag, n = u16(extra, i), u16(extra, i + 2)
            if tag == 1:
                k = i + 4
                if e.size == 0xFFFFFFFF:
                    e.size = u64(extra, k)
                    k += 8
                if e.csize == 0xFFFFFFFF:
                    e.csize = u64(extra, k)
                    k += 8
                if e.local == 0xFFFFFFFF:
                    e.local = u64(extra, k)
                return
            i += 4 + n

    def get(self, name):
        return self.by_name.get(name.lower())

    def names(self):
        return [e.name for e in self.entries]

    def data_at(self, e):
        """Where the entry's (compressed) bytes start, inside the region."""
        local = self.region.read_at(e.local + self.delta, 30)
        if local[:4] != b"PK\x03\x04":
            raise ValueError("entrada zip danada: " + e.name)
        return e.local + self.delta + 30 + u16(local, 26) + u16(local, 28)

    def is_dir(self, e):
        return e.name.endswith("/") or e.name.endswith("\\")

    def _reader(self, e):
        if e.flags & 1:
            raise Unsupported("el archivo %s esta cifrado (con contrasena)" % e.name)
        at = self.data_at(e)
        if e.method == 0:
            state = [at, e.size]

            def read(n):
                n = min(n, state[1])
                piece = self.region.read_at(state[0], n)
                state[0] += len(piece)
                state[1] -= len(piece)
                return piece
            return read
        if e.method == 8:
            return Inflater(self.region, at, e.csize).read
        names = {9: "Deflate64", 12: "BZIP2", 14: "LZMA", 93: "Zstandard", 95: "XZ", 98: "PPMd"}
        raise Unsupported("el archivo %s usa compresion %s, que PyWin aun no sabe descomprimir"
                          % (e.name, names.get(e.method, "#%d" % e.method)))

    def read(self, e):
        if isinstance(e, str):
            found = self.get(e)
            if found is None:
                raise KeyError(e)
            e = found
        if e.size > MAX_READ:
            raise ValueError("entrada zip demasiado grande: " + e.name)
        read = self._reader(e)
        out = b""
        while len(out) < e.size:
            piece = read(min(CHUNK, e.size - len(out)))
            if not piece:
                break
            out += piece
        return out

    def extract(self, e, path):
        """Write the entry to the file `path` (its folder is made). Bytes written."""
        if "/" in path:
            make_dirs(path.rsplit("/", 1)[0])
        read = self._reader(e)
        with open(path, "wb") as out:
            n = copy_out(read, e.size, out)
        if n != e.size:
            raise ValueError("el archivo %s esta incompleto en el paquete" % e.name)
        return n

    def region_of(self, e):
        """A stored (not compressed) entry, as a Region of the same file; else None."""
        if e.method != 0 or e.flags & 1:
            return None
        return self.region.sub(self.data_at(e), e.size)


def try_open(region):
    try:
        return Zip(region)
    except Exception:                         # struct errors on a damaged file too
        return None
