# Pieces of big files, read without loading them whole: Windows installers
# are often hundreds of MB, more than is wise to keep in memory at once.
#
#   r = Region(open(path, "rb"), 0, size)   # bytes [0, size) of the file
#   r.read_at(off, n), r.sub(off, n)
#   Inflater(r, off, csize).read(n)          # raw deflate data, streamed
#   inflate_raw(data, history)               # one MSZIP block (cabinets)
#
# Runs on MicroPython (deflate module) and on CPython (zlib), so the
# installers can be tested on a PC.
import struct

CHUNK = 64 * 1024


class Unsupported(Exception):
    """An installer (or a part of it) PyWin cannot handle: the message says why, in Spanish."""


def u16(b, at=0):
    return struct.unpack_from("<H", b, at)[0]


def u32(b, at=0):
    return struct.unpack_from("<I", b, at)[0]


def u64(b, at=0):
    return struct.unpack_from("<Q", b, at)[0]


def file_size(path):
    import os
    return os.stat(path)[6]


class Region:
    """Bytes [start, start + size) of an open file."""

    def __init__(self, f, start=0, size=None):
        if size is None:
            f.seek(0, 2)
            size = f.tell() - start
        self.f, self.start, self.size = f, start, size

    def read_at(self, off, n):
        if off < 0 or n <= 0 or off >= self.size:
            return b""
        n = min(n, self.size - off)
        self.f.seek(self.start + off)
        out = self.f.read(n)
        # a FAT read may come back short: keep asking until it is all here
        while len(out) < n:
            more = self.f.read(n - len(out))
            if not more:
                break
            out += more
        return out

    def sub(self, off, size):
        size = max(0, min(size, self.size - off))
        return Region(self.f, self.start + off, size)

    def stream_from(self, off):
        """The file, positioned at `off`: for readers that pull bytes themselves."""
        self.f.seek(self.start + off)
        return self.f


def open_region(path):
    return Region(open(path, "rb"), 0, file_size(path))


class Inflater:
    """Raw deflate data at `off` of a region (zip entries), read out in pieces.
    Nothing else may read the region's file until this one is finished."""

    def __init__(self, region, off, csize):
        self.region, self.pos, self.left = region, off, csize
        self.d = self.z = None
        try:
            import deflate                                     # MicroPython
            self.d = deflate.DeflateIO(region.stream_from(off), deflate.RAW, 15)
        except ImportError:
            import zlib                                        # CPython
            self.z = zlib.decompressobj(-15)
            self.buf = b""

    def read(self, n):
        if self.d is not None:
            out = self.d.read(n)
            while out and len(out) < n:
                more = self.d.read(n - len(out))
                if not more:
                    break
                out += more
            return out or b""
        while len(self.buf) < n and not self.z.eof:
            if self.z.unconsumed_tail:
                piece = self.z.unconsumed_tail
            else:
                if self.left <= 0:
                    break
                piece = self.region.read_at(self.pos, min(CHUNK, self.left))
                if not piece:
                    break
                self.pos += len(piece)
                self.left -= len(piece)
            self.buf += self.z.decompress(piece, CHUNK * 4)
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


def inflate_all(data):
    """A whole raw deflate stream (no header) -> its bytes."""
    try:
        import deflate
        import io
        return deflate.DeflateIO(io.BytesIO(data), deflate.RAW, 15).read()
    except ImportError:
        import zlib
        return zlib.decompress(data, -15)


def inflate_raw(data, history=b""):
    """One deflate stream that may point back into `history` (up to 32 KiB of
    what came before), as MSZIP blocks in cabinets do. MicroPython's deflate
    takes no preset dictionary, so the history goes in front as a stored
    block (deflate data is byte aligned there) and is cut off again."""
    if not history:
        return inflate_all(data)
    h = history[-32768:]
    n = len(h)
    out = inflate_all(b"\x00" + struct.pack("<HH", n, n ^ 0xFFFF) + bytes(h) + bytes(data))
    return out[n:]


def make_dirs(path):
    """mkdir -p (MicroPython has no os.makedirs)."""
    import os
    built = "" if path.startswith("/") else "."
    for part in path.split("/"):
        if not part:
            continue
        built += "/" + part
        try:
            os.mkdir(built)
        except OSError:
            pass


def copy_out(read, n, out):
    """Copy n bytes from read(k) into the file out. The bytes actually copied."""
    done = 0
    while done < n:
        piece = read(min(CHUNK, n - done))
        if not piece:
            break
        out.write(piece)
        done += len(piece)
    return done


def safe_rel(name):
    """An archive's file name as a safe relative path (no "..", no drive, no
    leading "/"), or "" when nothing is left."""
    parts = []
    for p in name.replace("\\", "/").split("/"):
        p = p.strip()
        if not p or p == "." or p == ".." or ":" in p:
            continue
        parts.append(p)
    return "/".join(parts)


def text(raw):
    """Bytes that should be UTF-8 (else Latin-1) -> str."""
    try:
        return raw.decode()
    except UnicodeError:
        return "".join(chr(b) for b in raw)


def utf16(raw):
    out = []
    for i in range(0, len(raw) - 1, 2):
        c = raw[i] | raw[i + 1] << 8
        if c == 0:
            break
        out.append(chr(c))
    return "".join(out)


def xml_unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
            .replace("&amp;", "&"))


def xml_tag(xml, tag):
    """Text of the first <tag>...</tag> (any namespace prefix), or ""."""
    i = 0
    while True:
        i = xml.find("<", i)
        if i < 0:
            return ""
        j = i + 1
        k = j
        while k < len(xml) and xml[k] not in " />\t\r\n":
            k += 1
        name = xml[j:k]
        if name.rsplit(":", 1)[-1] == tag:
            close = xml.find(">", k)
            if close < 0:
                return ""
            if xml[close - 1] == "/":
                return ""
            end = xml.find("</", close)
            return xml_unescape(xml[close + 1:end].strip()) if end >= 0 else ""
        i = k


def xml_elements(xml, tag):
    """The attribute dicts of every <tag ...> (any namespace prefix)."""
    out = []
    i = 0
    while True:
        i = xml.find("<", i)
        if i < 0:
            return out
        k = i + 1
        while k < len(xml) and xml[k] not in " />\t\r\n":
            k += 1
        name = xml[i + 1:k]
        end = xml.find(">", k)
        if end < 0:
            return out
        if name.rsplit(":", 1)[-1] == tag:
            out.append(xml_attrs(xml[k:end]))
        i = end


def xml_attrs(s):
    out = {}
    i = 0
    n = len(s)
    while i < n:
        eq = s.find("=", i)
        if eq < 0:
            break
        key = s[i:eq].strip()
        if ":" in key and not key.startswith("xmlns"):
            key = key.rsplit(":", 1)[1]                      # uap10:Foo -> Foo
        q = eq + 1
        while q < n and s[q] in " \t\r\n":
            q += 1
        if q >= n or s[q] not in "\"'":
            break
        close = s.find(s[q], q + 1)
        if close < 0:
            break
        out[key] = xml_unescape(s[q + 1:close])
        i = close + 1
    return out
