# 7-Zip archives (.7z, and 7-Zip self-extractors: the archive after the
# .exe stub), read straight from the file. The layout is 7-Zip's 7zFormat.txt
# (public domain); the decoders are in compress/.
#
#   a = Archive(region)          ValueError if there is no 7z archive there
#   a.files: [File(name, size, is_dir, folder, offset)]
#   a.extract(sink, progress)    sink(file) -> an open file to write, or None to skip
#   find(region, start)          offset of a 7z signature in a self-extractor, or -1
import struct
from compress import RegionSource, DataError, skip
from pywin.installers.binfile import Unsupported, u32, u64

SIG = b"7z\xBC\xAF\x27\x1C"
MAX_HEADER = 64 << 20

ID_COPY = b"\x00"
ID_LZMA = b"\x03\x01\x01"
ID_LZMA2 = b"\x21"
ID_BCJ = b"\x03\x03\x01\x03"
ID_BCJ2 = b"\x03\x03\x01\x1B"
ID_DEFLATE = b"\x04\x01\x08"
ID_BZIP2 = b"\x04\x02\x02"
ID_AES = b"\x06\xF1\x07\x01"
ID_X86_NEW = b"\x04"            # xz-style BCJ ids some writers use
NAMES = {b"\x03\x03\x02\x05": "PPC", b"\x03\x03\x04\x01": "IA64", b"\x03\x03\x05\x01": "ARM",
         b"\x03\x03\x07\x01": "ARMT", b"\x03\x03\x08\x05": "SPARC", b"\x03\x04\x01": "PPMd",
         b"\x04\x01\x09": "Deflate64", b"\x0A": "ARM64", b"\x03": "Delta"}


def crc32(data, crc=0):
    try:
        import binascii
        return binascii.crc32(data, crc) & 0xFFFFFFFF
    except (ImportError, AttributeError):
        import zlib
        return zlib.crc32(data, crc) & 0xFFFFFFFF


class _Buf:
    """A header being parsed."""

    def __init__(self, data):
        self.d, self.p = data, 0

    def byte(self):
        if self.p >= len(self.d):
            raise DataError("cabecera 7z truncada")
        b = self.d[self.p]
        self.p += 1
        return b

    def take(self, n):
        if self.p + n > len(self.d):
            raise DataError("cabecera 7z truncada")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def num(self):
        first = self.byte()
        mask = 0x80
        v = 0
        for i in range(8):
            if first & mask == 0:
                return v | ((first & (mask - 1)) << (8 * i))
            v |= self.byte() << (8 * i)
            mask >>= 1
        return v

    def bits(self, n):
        out = []
        b = m = 0
        for _ in range(n):
            if m == 0:
                b, m = self.byte(), 0x80
            out.append(bool(b & m))
            m >>= 1
        return out

    def defined(self, n):
        all_ = self.byte()
        return [True] * n if all_ else self.bits(n)

    def digests(self, n):
        d = self.defined(n)
        return [u32(self.take(4)) if x else None for x in d]


class Coder:
    __slots__ = ("id", "n_in", "n_out", "props")


class Folder:
    def __init__(self):
        self.coders = []
        self.bind = []          # (in index, out index)
        self.packed = []        # in indexes fed by packed streams
        self.sizes = []         # every coder's out size
        self.pack_start = 0     # index of its first packed stream
        self.crc = None

    def total_out(self):
        return sum(c.n_out for c in self.coders)

    def main_out(self):
        bound = set(o for _, o in self.bind)
        for i in range(self.total_out()):
            if i not in bound:
                return i
        raise DataError("carpeta 7z danada")

    def size(self):
        return self.sizes[self.main_out()]


class File:
    __slots__ = ("name", "size", "is_dir", "folder", "offset", "attrib", "crc")

    def __repr__(self):
        return "<%s %d>" % (self.name, self.size)


def _read_folder(b):
    f = Folder()
    n_in = n_out = 0
    for _ in range(b.num()):
        flag = b.byte()
        c = Coder()
        c.id = bytes(b.take(flag & 0x0F))
        if flag & 0x10:
            c.n_in, c.n_out = b.num(), b.num()
        else:
            c.n_in = c.n_out = 1
        c.props = bytes(b.take(b.num())) if flag & 0x20 else b""
        if flag & 0x80:
            raise Unsupported("archivo 7z con metodos alternativos (formato antiguo) no soportado")
        f.coders.append(c)
        n_in += c.n_in
        n_out += c.n_out
    for _ in range(n_out - 1):
        f.bind.append((b.num(), b.num()))
    n_packed = n_in - (n_out - 1)
    if n_packed == 1:
        bound = set(i for i, _ in f.bind)
        f.packed = [i for i in range(n_in) if i not in bound][:1]
    else:
        f.packed = [b.num() for _ in range(n_packed)]
    return f


def _streams_info(b):
    """PackInfo / UnPackInfo / SubStreamsInfo -> dict."""
    info = {"pack_pos": 0, "pack_sizes": [], "folders": [], "sub_counts": None, "sub_sizes": None}
    while True:
        t = b.num()
        if t == 0:
            break
        if t == 6:                                  # PackInfo
            info["pack_pos"] = b.num()
            n = b.num()
            while True:
                k = b.num()
                if k == 0:
                    break
                if k == 9:
                    info["pack_sizes"] = [b.num() for _ in range(n)]
                elif k == 10:
                    b.digests(n)
                else:
                    b.take(b.num())
        elif t == 7:                                # UnPackInfo
            if b.num() != 11:
                raise DataError("cabecera 7z danada")
            n = b.num()
            if b.byte() != 0:
                raise Unsupported("archivo 7z con datos externos no soportado")
            folders = [_read_folder(b) for _ in range(n)]
            if b.num() != 12:
                raise DataError("cabecera 7z danada")
            for f in folders:
                f.sizes = [b.num() for _ in range(f.total_out())]
            while True:
                k = b.num()
                if k == 0:
                    break
                if k == 10:
                    for f, c in zip(folders, b.digests(n)):
                        f.crc = c
                else:
                    b.take(b.num())
            at = 0
            for f in folders:
                f.pack_start = at
                at += len(f.packed)
            info["folders"] = folders
        elif t == 8:                                # SubStreamsInfo
            folders = info["folders"]
            counts = [1] * len(folders)
            sizes = None
            k = b.num()
            if k == 13:
                counts = [b.num() for _ in folders]
                k = b.num()
            if k == 9:
                sizes = []
                for f, c in zip(folders, counts):
                    if c == 0:
                        continue
                    part = [b.num() for _ in range(c - 1)]
                    sizes += part + [f.size() - sum(part)]
                k = b.num()
            if sizes is None:
                sizes = []
                for f, c in zip(folders, counts):
                    if c == 1:
                        sizes.append(f.size())
            while k != 0:
                if k == 10:
                    n = sum(1 for f, c in zip(folders, counts) if not (c == 1 and f.crc is not None))
                    n = sum(c for f, c in zip(folders, counts) if not (c == 1 and f.crc is not None))
                    b.digests(n)
                else:
                    b.take(b.num())
                k = b.num()
            info["sub_counts"], info["sub_sizes"] = counts, sizes
        else:
            raise DataError("cabecera 7z danada")
    if info["sub_counts"] is None:
        info["sub_counts"] = [1] * len(info["folders"])
        info["sub_sizes"] = [f.size() for f in info["folders"]]
    return info


def _utf16_names(raw):
    out = []
    cur = []
    i = 0
    while i + 1 < len(raw):
        c = raw[i] | raw[i + 1] << 8
        i += 2
        if c == 0:
            out.append("".join(cur))
            cur = []
            continue
        if 0xD800 <= c < 0xDC00 and i + 1 < len(raw):
            lo = raw[i] | raw[i + 1] << 8
            if 0xDC00 <= lo < 0xE000:
                i += 2
                c = 0x10000 + ((c - 0xD800) << 10) + (lo - 0xDC00)
        cur.append(chr(c))
    return out


class Archive:
    def __init__(self, region):
        self.region = region
        head = region.read_at(0, 32)
        if len(head) < 32 or head[:6] != SIG:
            raise ValueError("no es un archivo 7z")
        if crc32(head[12:32]) != u32(head, 8):
            raise ValueError("cabecera 7z danada")
        off, size, crc = u64(head, 12), u64(head, 20), u32(head, 28)
        self.base = 32
        self.files = []
        self.folders = []
        if size == 0:
            return
        if size > MAX_HEADER or 32 + off + size > region.size:
            raise Unsupported("el archivo 7z esta incompleto o danado")
        data = region.read_at(32 + off, size)
        if crc32(data) != crc:
            raise Unsupported("la cabecera del archivo 7z esta danada (CRC)")
        b = _Buf(data)
        t = b.num()
        for _ in range(4):                           # headers packed (LZMA) inside headers
            if t != 0x17:
                break
            info = _streams_info(b)
            if not info["folders"]:
                raise DataError("cabecera 7z danada")
            self._set_streams(info)
            from compress import read_all
            data = read_all(self.folder_reader(0), MAX_HEADER)
            b = _Buf(data)
            t = b.num()
        if t != 1:
            raise DataError("cabecera 7z danada")
        self._header(b)

    def _set_streams(self, info):
        self.pack_pos = info["pack_pos"]
        self.pack_sizes = info["pack_sizes"]
        self.folders = info["folders"]
        self.info = info

    def _header(self, b):
        info = {"pack_pos": 0, "pack_sizes": [], "folders": [], "sub_counts": [], "sub_sizes": []}
        while True:
            t = b.num()
            if t == 0:
                break
            if t == 2:                               # ArchiveProperties
                while b.num() != 0:
                    b.take(b.num())
            elif t == 3:                             # AdditionalStreamsInfo
                _streams_info(b)
            elif t == 4:
                info = _streams_info(b)
            elif t == 5:
                self._files(b, info)
            else:
                raise DataError("cabecera 7z danada")
        self._set_streams(info)

    def _files(self, b, info):
        n = b.num()
        empty = [False] * n
        empty_file = None
        anti = None
        names = []
        attrib = [None] * n
        while True:
            t = b.num()
            if t == 0:
                break
            size = b.num()
            end = b.p + size
            if t == 14:
                empty = b.bits(n)
            elif t == 15:
                empty_file = b.bits(sum(empty))
            elif t == 16:
                anti = b.bits(sum(empty))
            elif t == 17:
                if b.byte() != 0:
                    raise Unsupported("archivo 7z con nombres externos no soportado")
                names = _utf16_names(b.take(end - b.p))
            elif t == 21:
                d = b.defined(n)
                if b.byte() == 0:
                    for i in range(n):
                        if d[i]:
                            attrib[i] = u32(b.take(4))
            b.p = end
        files = []
        sizes = info["sub_sizes"]
        counts = info["sub_counts"]
        # the non-empty files go through the folders' substreams in order
        stream = []
        si = 0
        for fi, c in enumerate(counts):
            off = 0
            for _ in range(c):
                stream.append((fi, off, sizes[si]))
                off += sizes[si]
                si += 1
        k = ei = 0
        for i in range(n):
            f = File()
            f.name = names[i] if i < len(names) else "archivo%d" % i
            f.attrib = attrib[i]
            f.crc = None
            if not empty[i]:
                if k >= len(stream):
                    raise DataError("cabecera 7z danada")
                f.folder, f.offset, f.size = stream[k]
                f.is_dir = False
                k += 1
            else:
                f.folder, f.offset, f.size = -1, 0, 0
                is_file = empty_file[ei] if empty_file is not None and ei < len(empty_file) else False
                is_anti = anti[ei] if anti is not None and ei < len(anti) else False
                f.is_dir = not is_file
                ei += 1
                if is_anti:
                    continue
            if attrib[i] is not None and attrib[i] & 0x10:
                f.is_dir = True
            files.append(f)
        self.files = files

    # ---- decoding ----
    def _pack_offset(self, index):
        return self.base + self.pack_pos + sum(self.pack_sizes[:index])

    def folder_reader(self, fi):
        f = self.folders[fi]
        starts = []
        at = 0
        for c in f.coders:
            starts.append((at, 0))
            at += c.n_in
        out_starts = []
        at = 0
        for c in f.coders:
            out_starts.append(at)
            at += c.n_out

        def coder_of_out(o):
            for ci in range(len(f.coders)):
                if out_starts[ci] <= o < out_starts[ci] + f.coders[ci].n_out:
                    return ci
            raise DataError("carpeta 7z danada")

        def in_reader(i):
            for bi, bo in f.bind:
                if bi == i:
                    return reader_of(coder_of_out(bo))
            if i not in f.packed:
                raise DataError("carpeta 7z danada")
            pi = f.pack_start + f.packed.index(i)
            return RegionSource(self.region, self._pack_offset(pi), self.pack_sizes[pi])

        def reader_of(ci):
            c = f.coders[ci]
            ins = [in_reader(starts[ci][0] + k) for k in range(c.n_in)]
            return _decoder(c, ins, f.sizes[out_starts[ci]])
        return reader_of(coder_of_out(f.main_out()))

    def extract(self, sink, progress=None):
        """sink(file) -> a file open for writing (or None to skip it). The
        number of files written."""
        count = 0
        by_folder = {}
        for f in self.files:
            if f.is_dir:
                continue
            if f.folder < 0:
                out = sink(f)
                if out is not None:
                    out.close()
                    count += 1
                continue
            by_folder.setdefault(f.folder, []).append(f)
        for fi in sorted(by_folder):
            r = self.folder_reader(fi)
            pos = 0
            for f in sorted(by_folder[fi], key=lambda x: x.offset):
                if f.offset > pos:
                    pos += skip(r, f.offset - pos)
                out = sink(f)
                left = f.size
                while left > 0:
                    piece = r.read(min(65536, left))
                    if not piece:
                        if out is not None:
                            out.close()
                        raise Unsupported("el archivo 7z esta incompleto o danado")
                    if out is not None:
                        out.write(piece)
                    left -= len(piece)
                pos += f.size
                if out is not None:
                    out.close()
                    count += 1
                    if progress:
                        progress(f.name)
        return count


class _Copy:
    def __init__(self, src, size):
        self.src, self.left = src, size

    def read(self, n):
        n = min(n, self.left)
        out = self.src.read(n) if n > 0 else b""
        self.left -= len(out)
        return out


def _decoder(c, ins, size):
    from compress import lzma, bcj
    cid = c.id
    if cid == ID_AES:
        raise Unsupported("el archivo 7z esta cifrado con contrasena")
    if cid == ID_BCJ2:
        from compress import bcj2
        return bcj2.Bcj2Reader(ins[0], ins[1], ins[2], ins[3], size)
    if len(ins) != 1:
        raise Unsupported("metodo de compresion 7z no soportado")
    src = ins[0]
    if cid == ID_COPY:
        return _Copy(src, size)
    if cid == ID_LZMA:
        return lzma.LzmaReader(src, c.props, size)
    if cid == ID_LZMA2:
        if len(c.props) < 1:
            raise DataError("propiedades LZMA2 incompletas")
        return lzma.Lzma2Reader(src, lzma.props_dict_size(c.props[0]), size)
    if cid == ID_BCJ or cid == ID_X86_NEW:
        return _Copy(bcj.X86Reader(src), size)
    if cid == ID_DEFLATE:
        from compress import inflate
        return _Copy(inflate.InflateReader(src), size)
    if cid == ID_BZIP2:
        from compress import bzip2
        return _Copy(bzip2.Bzip2Reader(src), size)
    raise Unsupported("el archivo 7z usa el metodo %s, que PyWin no sabe descomprimir"
                      % NAMES.get(cid, "0x" + "".join("%02x" % x for x in cid)))


def find(region, start=0, limit=16 << 20):
    """Where a 7z archive starts after `start` (a self-extractor's stub), or -1."""
    pos = start
    end = min(region.size, start + limit)
    while pos < end:
        chunk = region.read_at(pos, 65536 + 32)
        i = chunk.find(SIG)
        while i >= 0:
            head = region.read_at(pos + i, 32)
            if len(head) == 32 and crc32(head[12:32]) == u32(head, 8):
                return pos + i
            i = chunk.find(SIG, i + 1)
        pos += 65536
    return -1
