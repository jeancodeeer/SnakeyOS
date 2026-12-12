# Inno Setup installers unpacked without running them. The setup loader's
# offset table says where the compressed setup data is (setup-0: the
# header and its entries; setup-1: the files, in chunks). The layouts are
# the ones innoextract (zlib licence) documents for Inno Setup 5.5 and 6.x;
# re-implemented here, and checked as they are read: when something does
# not fit (another version), Unsupported says so and the setup runs in PyWin.
#
#   inst = Installer(region, pe)
#   inst.install(dest, fallback, progress) -> result dict (see installers/__init__)
import struct
from compress import RegionSource, DataError, read_all, skip
from pywin.installers.binfile import Unsupported, safe_rel, make_dirs, u32, u64

MAGIC_515 = b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a"
SIG = b"Inno Setup Setup Data ("
MIN_VERSION, MAX_VERSION = (5, 5, 0), (6, 99, 99)
FILE_STRINGS = 10                   # source, dest, font, assembly, components, tasks, languages, check, after, before
ROOTS = {"app": "INSTDIR", "pf": "PF", "pf32": "PF", "pf64": "PF", "commonpf": "PF", "commonpf32": "PF",
         "commonpf64": "PF", "autopf": "PF", "autopf32": "PF", "autopf64": "PF", "cf": "PF/Common Files",
         "cf32": "PF/Common Files", "cf64": "PF/Common Files", "commoncf": "PF/Common Files",
         "commoncf32": "PF/Common Files", "commoncf64": "PF/Common Files", "autocf": "PF/Common Files",
         "userappdata": "APPDATA", "commonappdata": "PROGRAMDATA", "autoappdata": "APPDATA",
         "localappdata": "LOCALAPPDATA", "userpf": "LOCALAPPDATA/Programs", "userdocs": "DOCUMENTS",
         "commondocs": "DOCUMENTS", "autodocs": "DOCUMENTS"}
MENUS = ("group", "autoprograms", "commonprograms", "userprograms", "autodesktop", "commondesktop",
         "userdesktop", "autostartmenu", "commonstartmenu", "userstartmenu")
# data entry flags (5.5 and 6.x)
F_UNINSTALLER, F_CALLS, F_ENCRYPTED, F_COMPRESSED = 1 << 3, 1 << 4, 1 << 6, 1 << 7


def version_of(raw):
    """'Inno Setup Setup Data (6.2.2) (u)' -> ((6, 2, 2), unicode) or None."""
    try:
        s = bytes(raw).split(b"\0", 1)[0].decode()
    except UnicodeError:
        return None
    i = s.find("(")
    j = s.find(")", i)
    if i < 0 or j < 0:
        return None
    try:
        parts = tuple(int(x) for x in s[i + 1:j].split(".")[:3])
    except ValueError:
        return None
    unicode = "(u)" in s[j:].lower() or parts >= (6, 0, 0)
    return parts + (0,) * (3 - len(parts)), unicode


def _offsets(region, pe):
    """(header offset, data offset) from the setup loader's table."""
    places = []
    for t, name, at, size in pe.resources():
        if t == 10 and name == 11111:
            places.append(at)
    head = region.read_at(0x30, 12)
    if head[:4] == b"Inno" and u32(head, 4) == (~u32(head, 8)) & 0xFFFFFFFF:
        places.append(u32(head, 4))
    for at in places:
        t = region.read_at(at, 64)
        if t[:12] == MAGIC_515:
            rev = u32(t, 12)
            if rev == 1:                    # 32-bit offsets
                h, d = u32(t, 32), u32(t, 36)
            else:                           # 64-bit offsets (Inno Setup 6.5)
                h, d = u64(t, 44), u64(t, 52)
            if region.read_at(h, len(SIG)) == SIG:
                return h, d
            for h, d in ((u32(t, 32), u32(t, 36)), (u64(t, 44), u64(t, 52)), (u64(t, 36), u64(t, 44))):
                if 0 < h < region.size and region.read_at(h, len(SIG)) == SIG:
                    return h, d
        elif t[:6] == b"rDlPtS":
            raise Unsupported("es un instalador de Inno Setup demasiado antiguo para PyWin")
    # no table: look for the header itself
    pos = 0
    while pos < region.size:
        chunk = region.read_at(pos, (1 << 20) + 64)
        i = chunk.find(SIG)
        if i >= 0:
            return pos + i, None
        pos += 1 << 20
    raise Unsupported("no se encontraron los datos de Inno Setup dentro del instalador")


def _block(region, at):
    """One compressed block of setup-0 (4 KiB pieces, each with its CRC) -> (bytes, next offset)."""
    head = region.read_at(at, 9)
    if len(head) < 9:
        raise Unsupported("los datos de Inno Setup estan incompletos")
    stored, compressed = u32(head, 4), head[8]
    if stored > 256 << 20 or at + 9 + stored > region.size:
        raise Unsupported("los datos de Inno Setup estan danados")
    raw = region.read_at(at + 9, stored)
    parts = []
    p = 0
    while p < len(raw):
        n = min(4096, len(raw) - p - 4)
        if n <= 0:
            break
        parts.append(raw[p + 4:p + 4 + n])
        p += 4 + n
    data = b"".join(parts)
    if compressed:
        from compress import lzma, BytesSource
        try:
            data = read_all(lzma.LzmaReader(BytesSource(data[5:]), data[:5], None))
        except DataError:
            raise Unsupported("no se pudo descomprimir la cabecera de Inno Setup")
    return data, at + 9 + stored


class _Reader:
    def __init__(self, data, at, unicode):
        self.d, self.p, self.u = data, at, unicode

    def string(self):
        n = u32(self.d, self.p)
        if n > 1 << 20 or self.p + 4 + n > len(self.d) or (self.u and n & 1):
            raise ValueError("no es una cadena")
        raw = self.d[self.p + 4:self.p + 4 + n]
        self.p += 4 + n
        if self.u:
            return _utf16(raw)
        return "".join(chr(c) for c in raw)

    def skip(self, n):
        if self.p + n > len(self.d):
            raise ValueError("fin de los datos")
        self.p += n


def _utf16(raw):
    out = []
    i = 0
    while i + 1 < len(raw):
        c = raw[i] | raw[i + 1] << 8
        i += 2
        if 0xD800 <= c < 0xDC00 and i + 1 < len(raw):
            lo = raw[i] | raw[i + 1] << 8
            if 0xDC00 <= lo < 0xE000:
                i += 2
                c = 0x10000 + ((c - 0xD800) << 10) + (lo - 0xDC00)
        out.append(chr(c))
    return "".join(out)


# ---- data entries (where each file's bytes are) ----

class Data:
    __slots__ = ("start", "offset", "size", "chunk_size", "flags")


def _data_layouts():
    """(start offset size, checksum size, flags size, trailing bytes) to try."""
    out = []
    for start in (4, 8):
        for check in (20, 32, 16, 4):
            for flags in (2, 1, 4):
                for extra in (0, 1):
                    out.append((start, check, flags, extra))
    return out


def _data_entries(raw, exe_size):
    for start, check, flags, extra in _data_layouts():
        size = 4 + 4 + start + 8 + 8 + 8 + check + 8 + 8 + flags + extra
        if not raw or len(raw) % size:
            continue
        out = []
        ok = True
        for at in range(0, len(raw), size):
            d = Data()
            first, last = u32(raw, at), u32(raw, at + 4)
            p = at + 8
            d.start = u32(raw, p) if start == 4 else u64(raw, p)
            p += start
            d.offset, d.size, d.chunk_size = u64(raw, p), u64(raw, p + 8), u64(raw, p + 16)
            p += 24 + check + 16
            d.flags = int.from_bytes(bytes(raw[p:p + flags]), "little")
            if (first > last or last > 1000 or d.start > exe_size or d.chunk_size > exe_size
                    or d.size > 1 << 40 or d.offset > 1 << 40 or d.flags >> 12):
                ok = False
                break
            out.append(d)
        if ok:
            return out
    raise Unsupported("esta version de Inno Setup guarda sus archivos de una forma que PyWin no conoce")


# ---- file entries ----

def _file_at(b, p, nstr, flags):
    """A file entry at p -> (source, dest, location, end) or None."""
    r = _Reader(b.d, p, b.u)
    try:
        strs = [r.string() for _ in range(nstr)]
        r.skip(20)                                     # Windows versions
        loc = u32(r.d, r.p)
        perm = struct.unpack_from("<h", r.d, r.p + 16)[0]
        r.skip(4 + 4 + 8 + 2 + flags)
        ftype = r.d[r.p]
        r.skip(1)
    except (ValueError, IndexError, struct.error):
        return None
    dest = strs[1]
    if not dest or "{" not in dest or ftype > 3 or not -1 <= perm < 4096:
        return None
    return strs[0], dest, loc, r.p


def _file_entries(block, unicode, n_data):
    """Find the [Files] entries: files inside the setup have an empty source
    name, a destination such as {app}\\x.exe and a data entry; files from the
    disk (external) a source and no data entry. The entry's size is learnt
    from two in a row."""
    for strict in (True, False):
        found = _file_scan(block, unicode, n_data, strict)
        if found:
            return found
    return []


def _file_scan(block, unicode, n_data, strict):
    def good(e):
        if e is None:
            return False
        if not strict:
            return e[2] < n_data or e[2] == 0xFFFFFFFF
        return (e[0] == "" and e[2] < n_data) or (e[0] != "" and e[2] == 0xFFFFFFFF)
    b = _Reader(block, 0, unicode)
    mark = b"{\x00" if unicode else b"{"
    i = block.find(mark)
    while i >= 0:
        p = i - 8
        if p >= 0 and u32(block, p) == 0 and 0 < u32(block, i - 4) < 4096:
            for nstr in (FILE_STRINGS, FILE_STRINGS + 1, FILE_STRINGS + 2, FILE_STRINGS + 3):
                for flags in (4, 5, 3, 6, 8, 2):
                    e = _file_at(b, p, nstr, flags)
                    if not good(e):
                        continue
                    nxt = _file_at(b, e[3], nstr, flags)
                    if good(nxt) or (nxt is None and e[2] < n_data):
                        out = [e]
                        while True:
                            e = _file_at(b, out[-1][3], nstr, flags)
                            if not good(e):
                                break
                            out.append(e)
                        return out
        i = block.find(mark, i + 1)
    return []


def _icons(block, unicode, start):
    """(shortcut name, target) pairs from the [Icons] entries after the files."""
    out = []
    b = _Reader(block, 0, unicode)
    mark = b"{\x00" if unicode else b"{"
    i = block.find(mark, start)
    while i >= 0:
        try:
            b.p = i - 4
            name = b.string()
            if name.startswith("{") and name[1:].split("}", 1)[0].lower() in MENUS:
                target = b.string()
                if target.lower().endswith(".exe") and target.startswith("{"):
                    out.append((name.replace("/", "\\").rsplit("\\", 1)[-1], target))
                    i = block.find(mark, b.p)
                    continue
        except (ValueError, IndexError, struct.error):
            pass
        i = block.find(mark, i + 1)
    return out


def split_root(path):
    """'{app}\\bin\\a.exe' -> ('INSTDIR', 'bin/a.exe'); root None: not copied."""
    if not path.startswith("{"):
        return None, ""
    j = path.find("}")
    if j < 0:
        return None, ""
    rest = path[j + 1:]
    if "{" in rest:
        return None, ""
    return ROOTS.get(path[1:j].lower()), safe_rel(rest.replace("\\", "/"))


class Installer:
    def __init__(self, region, pe):
        self.region = region
        h, d = _offsets(region, pe)
        v = version_of(region.read_at(h, 64))
        if v is None:
            raise Unsupported("no se reconoce la version de Inno Setup")
        self.version, self.unicode = v
        txt = "%d.%d.%d" % self.version
        if not (MIN_VERSION <= self.version <= MAX_VERSION):
            raise Unsupported("Inno Setup %s no esta soportado (PyWin lee las versiones 5.5 y 6.x)" % txt)
        if not self.unicode:
            raise Unsupported("Inno Setup %s (no Unicode) no esta soportado" % txt)
        self.header, nxt = _block(region, h + 64)
        raw, end = _block(region, nxt)
        self.data = _data_entries(raw, region.size)
        if d is None:
            d = self._find_data(end)
        self.data_at = d
        r = _Reader(self.header, 0, self.unicode)
        try:
            strs = [r.string() for _ in range(11)]
        except ValueError:
            strs = [""] * 11
        self.app_name, self.publisher, self.app_version, self.default_dir = strs[0], strs[4], strs[9], strs[10]
        self.files = _file_entries(self.header, self.unicode, len(self.data))
        if not self.files:
            raise Unsupported("no se encontro la lista de archivos de Inno Setup %s" % txt)
        self.icons = _icons(self.header, self.unicode, self.files[-1][3])

    def _find_data(self, after):
        """No offset table: setup-1 starts at the first chunk after setup-0."""
        first = min([d.start for d in self.data] or [0])
        at = self.region.read_at(after, 1 << 20).find(b"zlb\x1a")
        if at < 0:
            raise Unsupported("no se encontraron los archivos de Inno Setup")
        return after + at - first

    def _chunk(self, d):
        at = self.data_at + d.start
        if self.region.read_at(at, 4) != b"zlb\x1a":
            raise Unsupported("los datos de Inno Setup estan danados")
        if d.flags & F_ENCRYPTED:
            raise Unsupported("el instalador de Inno Setup esta cifrado con contrasena")
        src = RegionSource(self.region, at + 4, d.chunk_size)
        if not d.flags & F_COMPRESSED:
            return src
        b = self.region.read_at(at + 4, 6)
        from compress import lzma
        if b[0] == 0x78 and (b[0] << 8 | b[1]) % 31 == 0:
            from compress import inflate
            return inflate.InflateReader(src, zlib=True)
        if b[:3] == b"BZh":
            from compress import bzip2
            return bzip2.Bzip2Reader(src)
        if b[0] <= 40 and (b[1] == 1 or b[1] >= 0xE0):
            src.read(1)
            return lzma.Lzma2Reader(src, lzma.props_dict_size(b[0]))
        props = src.read(5)
        return lzma.LzmaReader(src, props, None)

    def extract(self, wanted, sink, progress=None):
        """wanted: {data index: [target...]}. Chunk by chunk, in order."""
        from compress import bcj
        chunks = {}
        for i in wanted:
            d = self.data[i]
            if d.flags & F_UNINSTALLER:
                continue
            chunks.setdefault(d.start, []).append(i)
        count = 0
        for start in sorted(chunks):
            items = sorted(chunks[start], key=lambda i: self.data[i].offset)
            r = self._chunk(self.data[items[0]])
            pos = 0
            for i in items:
                d = self.data[i]
                if d.offset < pos:
                    r = self._chunk(d)                  # the same bytes again: start over
                    pos = 0
                pos += skip(r, d.offset - pos)
                outs = [o for o in (sink(t) for t in wanted[i]) if o is not None]
                left = d.size
                done = 0
                while left > 0:
                    k = min(65536, left)
                    piece = r.read(k)
                    while len(piece) < k:
                        more = r.read(k - len(piece))
                        if not more:
                            break
                        piece += more
                    if not piece:
                        break
                    if d.flags & F_CALLS:
                        piece = bytearray(piece)
                        bcj.inno_calls(piece, done)
                    for o in outs:
                        o.write(piece)
                    left -= len(piece)
                    done += len(piece)
                for o in outs:
                    o.close()
                pos += done
                if left:
                    raise Unsupported("los archivos del instalador de Inno Setup estan incompletos")
                count += len(wanted[i])
                if progress:
                    progress(wanted[i][0][1])
        return count


def install(region, pe, dest, fallback, progress=None):
    from pywin import installers
    inst = Installer(region, pe)
    name = inst.app_name.strip()
    if not name or "{" in name:
        name = fallback
    name = safe_rel(name).replace("/", " ") or fallback
    folder = dest.folder(name)
    roots = {"INSTDIR": folder}

    def root(sym):
        if sym not in roots:
            first, _, rest = sym.partition("/")
            roots[sym] = dest.root(first) + ("/" + rest if rest else "")
        return roots[sym]

    wanted = {}
    seen = set()
    for source, dst, loc, _ in inst.files:
        if loc >= len(inst.data):
            continue
        sym, rel = split_root(dst)
        if sym is None or not rel:
            continue
        target = root(sym) + "/" + rel
        if target.lower() in seen:
            continue
        seen.add(target.lower())
        wanted.setdefault(loc, []).append((target, rel))
    if not wanted:
        raise Unsupported("el instalador de Inno Setup no copia ningun archivo que PyWin sepa colocar")

    def sink(t):
        make_dirs(t[0].rsplit("/", 1)[0])
        return open(t[0], "wb")
    count = inst.extract(wanted, sink, progress)
    shortcuts = []
    for link, target in inst.icons:
        sym, rel = split_root(target)
        if sym is None or not rel or "unins" in rel.lower():
            continue
        host = root(sym) + "/" + rel
        if host.lower() in seen and (link, host) not in shortcuts:     # Start menu and desktop: one each
            shortcuts.append((link, host))
    exe = shortcuts[0][1] if shortcuts else installers._main_exe(folder, [name])
    res = installers._result(name, folder, exe, count, inst.publisher, inst.app_version)
    res["shortcuts"] = shortcuts
    return res
