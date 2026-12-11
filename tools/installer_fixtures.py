"""Archives and installers built in Python for tools/test_installers.py:
7z archives (a small 7z writer), NSIS installers (header, string table,
script entries, solid/non-solid data), an Inno Setup installer (loader
table, setup-0 blocks, setup-1 chunks), and the encoders the decoders are
checked against when CPython has none (BCJ2, NSIS's bzip2 variant, Inno's
call filter). Everything is made at test time: no binaries are committed.
"""
import bz2
import lzma
import struct
import zlib


# ---- 7z ----

def _num(v):
    """7z's variable-length number."""
    for n in range(9):
        if n == 8 or v < (1 << (7 * (n + 1))):
            break
    if n == 0:
        return bytes([v])
    if n == 8:
        return b"\xFF" + v.to_bytes(8, "little")
    first = (0xFF << (8 - n)) & 0xFF
    high = v >> (8 * n)
    return bytes([first | high]) + (v & ((1 << (8 * n)) - 1)).to_bytes(n, "little")


def _bits(flags):
    out = bytearray()
    for i in range(0, len(flags), 8):
        b = 0
        for j, f in enumerate(flags[i:i + 8]):
            if f:
                b |= 0x80 >> j
        out.append(b)
    return bytes(out)


def lzma1_props(lc=3, lp=0, pb=2, dict_size=1 << 20):
    return bytes([(pb * 5 + lp) * 9 + lc]) + dict_size.to_bytes(4, "little")


def lzma1_raw(data, lc=3, lp=0, pb=2, dict_size=1 << 20, x86=False):
    f = [{"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": lc, "lp": lp, "pb": pb}]
    if x86:
        f.insert(0, {"id": lzma.FILTER_X86})
    return lzma.compress(data, format=lzma.FORMAT_RAW, filters=f)


def _lzma2_prop(dict_size):
    for p in range(41):
        if (2 | (p & 1)) << (p // 2 + 11) >= dict_size:
            return p
    return 40


class _RC:
    """LZMA's range encoder (for BCJ2's bits)."""

    def __init__(self):
        self.low, self.range, self.cache, self.csize, self.out = 0, 0xFFFFFFFF, 0, 1, bytearray()

    def bit(self, probs, i, bit):
        p = probs[i]
        bound = (self.range >> 11) * p
        if bit == 0:
            self.range = bound
            probs[i] = p + ((2048 - p) >> 5)
        else:
            self.low += bound
            self.range -= bound
            probs[i] = p - (p >> 5)
        while self.range < 1 << 24:
            self.range <<= 8
            self._shift()

    def _shift(self):
        if self.low < 0xFF000000 or self.low >= 1 << 32:
            carry = self.low >> 32
            temp = self.cache
            while True:
                self.out.append((temp + carry) & 0xFF)
                temp = 0xFF
                self.csize -= 1
                if self.csize == 0:
                    break
            self.cache = (self.low >> 24) & 0xFF
        self.csize += 1
        self.low = (self.low & 0x00FFFFFF) << 8

    def flush(self):
        for _ in range(5):
            self._shift()
        return bytes(self.out)


def bcj2_encode(data):
    """-> (main, call, jump, rc) streams; every CALL/JMP/Jcc is converted (bit 1)."""
    main, call, jump = bytearray(), bytearray(), bytearray()
    rc = _RC()
    probs = [1024] * 258
    prev = 0
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        main.append(b)
        if (b & 0xFE) == 0xE8 or (prev == 0x0F and (b & 0xF0) == 0x80):
            if i + 1 == n:
                break
            pi = prev if b == 0xE8 else 256 if b == 0xE9 else 257
            if i + 5 > n:
                rc.bit(probs, pi, 0)
                prev = b
                i += 1
                continue
            rc.bit(probs, pi, 1)
            rel = int.from_bytes(data[i + 1:i + 5], "little")
            v = (rel + i + 5) & 0xFFFFFFFF
            (call if b == 0xE8 else jump).extend(v.to_bytes(4, "big"))
            prev = data[i + 4]
            i += 5
            continue
        prev = b
        i += 1
    return bytes(main), bytes(call), bytes(jump), rc.flush()


def sevenz_bytes(files, method="lzma2", solid=True, encode_header=True, dirs=(), empty=()):
    """A .7z: files {name: bytes}; method copy / lzma / lzma2 / bcj-lzma2 / bcj2 / bzip2 / deflate."""
    names = list(files)
    packs = []              # packed streams
    folders = []            # (coders bytes, n unpack sizes list, bind pairs, packed indexes, n packed)
    groups = [names] if solid else [[n] for n in names]
    groups = [g for g in groups if g]
    for g in groups:
        data = b"".join(files[n] for n in g)
        if method == "copy":
            packs.append(data)
            folders.append(([(b"\x00", b"", 1, 1)], [len(data)], [], None))
        elif method == "lzma":
            packs.append(lzma1_raw(data))
            folders.append(([(b"\x03\x01\x01", lzma1_props(), 1, 1)], [len(data)], [], None))
        elif method == "lzma2":
            packs.append(lzma.compress(data, format=lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA2,
                                                                               "dict_size": 1 << 20}]))
            folders.append(([(b"\x21", bytes([_lzma2_prop(1 << 20)]), 1, 1)], [len(data)], [], None))
        elif method == "bcj-lzma2":
            packs.append(lzma.compress(data, format=lzma.FORMAT_RAW, filters=[
                {"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA2, "dict_size": 1 << 20}]))
            folders.append(([(b"\x03\x03\x01\x03", b"", 1, 1), (b"\x21", bytes([_lzma2_prop(1 << 20)]), 1, 1)],
                            [len(data), len(data)], [(0, 1)], None))
        elif method == "bcj2":
            m, c, j, r = bcj2_encode(data)
            packs += [lzma1_raw(m), lzma1_raw(c), lzma1_raw(j), r]
            folders.append(([(b"\x03\x03\x01\x1B", b"", 4, 1), (b"\x03\x01\x01", lzma1_props(), 1, 1),
                             (b"\x03\x01\x01", lzma1_props(), 1, 1), (b"\x03\x01\x01", lzma1_props(), 1, 1)],
                            [len(data), len(m), len(c), len(j)], [(0, 1), (1, 2), (2, 3)], [4, 5, 6, 3]))
        elif method == "bzip2":
            packs.append(bz2.compress(data))
            folders.append(([(b"\x04\x02\x02", b"", 1, 1)], [len(data)], [], None))
        elif method == "deflate":
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            packs.append(c.compress(data) + c.flush())
            folders.append(([(b"\x04\x01\x08", b"", 1, 1)], [len(data)], [], None))
    npacks_per = [len(f[3]) if f[3] else 1 for f in folders]

    def streams_info(packs, folders, pack_pos, substreams):
        h = b"\x06" + _num(pack_pos) + _num(len(packs)) + b"\x09" + b"".join(_num(len(p)) for p in packs) + b"\x00"
        h += b"\x07\x0B" + _num(len(folders)) + b"\x00"
        for coders, sizes, binds, packed in folders:
            h += _num(len(coders))
            for cid, props, n_in, n_out in coders:
                flag = len(cid) | (0x10 if n_in != 1 or n_out != 1 else 0) | (0x20 if props else 0)
                h += bytes([flag]) + cid
                if flag & 0x10:
                    h += _num(n_in) + _num(n_out)
                if props:
                    h += _num(len(props)) + props
            for i, o in binds:
                h += _num(i) + _num(o)
            if packed:
                h += b"".join(_num(p) for p in packed)
        h += b"\x0C"
        for coders, sizes, binds, packed in folders:
            h += b"".join(_num(s) for s in sizes)
        h += b"\x00"
        if substreams is not None:
            h += b"\x08\x0D" + b"".join(_num(len(g)) for g in substreams)
            h += b"\x09"
            for g in substreams:
                for n in g[:-1]:
                    h += _num(len(files[n]))
            h += b"\x00"
        return h + b"\x00"
    # pack streams in the order the folders use them
    body = b"".join(packs)
    all_names = list(dirs) + names + list(empty)
    head = b"\x01\x04" + streams_info(packs, folders, 0, groups)
    n = len(all_names)
    head += b"\x05" + _num(n)
    is_empty = [x in dirs or x in empty for x in all_names]
    prop = _bits(is_empty)
    head += b"\x0E" + _num(len(prop)) + prop
    ef = _bits([x in empty for x in all_names if x in dirs or x in empty])
    head += b"\x0F" + _num(len(ef)) + ef
    nm = b"\x00" + b"".join(x.encode("utf-16-le") + b"\0\0" for x in all_names)
    head += b"\x11" + _num(len(nm)) + nm
    head += b"\x00\x00"
    # files must be in the order of their streams: dirs first is fine (empty streams use none)
    if encode_header:
        packed_head = lzma1_raw(head)
        hinfo = b"\x17" + streams_info([packed_head], [([(b"\x03\x01\x01", lzma1_props(), 1, 1)],
                                                          [len(head)], [], None)], len(body), None)
        body += packed_head
        head = hinfo
    start = struct.pack("<QQI", len(body), len(head), zlib.crc32(head))
    return (b"7z\xBC\xAF\x27\x1C\x00\x04" + struct.pack("<I", zlib.crc32(start)) + start + body + head)


# ---- NSIS ----

def bz2_to_nsis(data):
    """A one-block .bz2 -> NSIS's bzip2 (no header, no CRCs, 0x31 / 0x17 markers)."""
    raw = bz2.compress(data, 9)
    bits = "".join(format(b, "08b") for b in raw)
    end = None
    for p in range(len(bits) - 80, len(bits) - 88, -1):
        if bits[p:p + 48] == format(0x177245385090, "048b"):
            end = p
            break
    assert end is not None and bits[32:80] == format(0x314159265359, "048b")
    out = format(0x31, "08b") + bits[32 + 48 + 32 + 1:end] + format(0x17, "08b")
    out += "0" * ((-len(out)) % 8)
    return bytes(int(out[i:i + 8], 2) for i in range(0, len(out), 8))


class NsisScript:
    """A compiled NSIS script: string table and entries. version 3 (Unicode or
    ANSI, codes 1-4) or 2 (ANSI, codes 252-255)."""
    VARS = {"$INSTDIR": 21, "$OUTDIR": 22, "$PLUGINSDIR": 26, "$TEMP": 25, "$0": 0}
    SHELLS = {"$PROGRAMFILES": 0x26, "$SMPROGRAMS": 0x17, "$DESKTOP": 0x10, "$SYSDIR": 0x25}

    def __init__(self, unicode=True, version=3):
        self.unicode, self.version = unicode, version
        self.strings = bytearray(b"\0\0" if unicode else b"\0")
        self.offsets = {"": 0}
        self.entries = []

    def _code(self, kind):
        if self.version == 3:
            return {"lang": 1, "shell": 2, "var": 3, "skip": 4}[kind]
        return {"skip": 252, "var": 253, "shell": 254, "lang": 255}[kind]

    def _short(self, b1, b2):
        if self.unicode:
            return struct.pack("<H", b1 | b2 << 8)
        return bytes([b1, b2])

    def string(self, s):
        """Text with $VARS / $SHELL folders -> its offset in the table."""
        if s in self.offsets:
            return self.offsets[s]
        out = bytearray()
        i = 0
        while i < len(s):
            hit = None
            for name in sorted(list(self.VARS) + list(self.SHELLS), key=len, reverse=True):
                if s.startswith(name, i):
                    hit = name
                    break
            if hit in self.VARS:
                n = self.VARS[hit]
                out += self._char(self._code("var")) + self._short((n & 0x7F) | 0x80, (n >> 7) | 0x80)
                i += len(hit)
            elif hit in self.SHELLS:
                c = self.SHELLS[hit]
                out += self._char(self._code("shell")) + self._short(c, c)
                i += len(hit)
            else:
                out += self._char(ord(s[i]))
                i += 1
        out += self._char(0)
        at = len(self.strings) // (2 if self.unicode else 1)
        self.strings += out
        self.offsets[s] = at
        return at

    def _char(self, c):
        return struct.pack("<H", c) if self.unicode else bytes([c])

    def op(self, which, *params):
        p = list(params) + [0] * (6 - len(params))
        self.entries.append(struct.pack("<7i", which, *p))

    # the commands the unpacker follows
    def set_out_path(self, path):
        self.op(11, self.string(path), 1)

    def file(self, name, pos):
        self.op(20, 0, self.string(name), pos)

    def strcpy(self, var, value):
        self.op(25, self.VARS[var], self.string(value))

    def shortcut(self, link, target):
        self.op(45 if self.version == 2 else 47, self.string(link), self.string(target), 0, self.string(target))

    def write_reg(self, key, name, value):
        self.op(51 if self.version == 2 else 53, -2147483646, self.string(key), self.string(name),
                self.string(value), 1, 1)

    def header(self, install_dir=""):
        self.string(install_dir)
        entries = b"".join(self.entries)
        fixed = bytearray(300)
        e_at = len(fixed)
        s_at = e_at + len(entries)
        strings = bytes(self.strings)
        strings += b"\0" * ((-len(strings)) % 4)
        l_at = s_at + len(strings)
        lang = struct.pack("<HIIi", 1033, 0, 0, 0)
        c_at = l_at + len(lang)
        blocks = [(e_at, 0), (e_at, 0), (e_at, len(self.entries)), (s_at, 0), (l_at, 1), (c_at, 0), (c_at, 0),
                  (c_at, 0)]
        struct.pack_into("<I", fixed, 0, 0)
        for i, (o, n) in enumerate(blocks):
            struct.pack_into("<II", fixed, 4 + 8 * i, o, n)
        struct.pack_into("<i", fixed, 280, self.offsets.get(install_dir, 0))
        return bytes(fixed) + entries + strings + lang


def nsis_installer(script, files_data, method="lzma", solid=True, x86=False, install_dir=""):
    """An NSIS setup .exe: a PE stub, then the first header at a 512-byte
    boundary and the data. files_data: the data blocks, in position order."""
    from test_installers import build_pe
    header = script.header(install_dir)

    def pack(data):
        if method == "lzma":
            flag = b"\x01" if x86 else b""
            return flag + lzma1_props(dict_size=1 << 23) + lzma1_raw(data, dict_size=1 << 23, x86=x86)
        if method == "bzip2":
            return bz2_to_nsis(data)
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        return c.compress(data) + c.flush()
    if solid:
        stream = struct.pack("<I", len(header)) + header
        for d in files_data:
            stream += struct.pack("<I", len(d)) + d
        data = pack(stream)
    else:
        ph = pack(header)
        data = struct.pack("<I", len(ph) | 0x80000000) + ph
        for d in files_data:
            pd = pack(d)
            data += struct.pack("<I", len(pd) | 0x80000000) + pd
    stub = build_pe(32, [(3, 1, b"icon")])
    pad = b"\0" * ((-len(stub)) % 512)
    fh = struct.pack("<I", 0) + b"\xEF\xBE\xAD\xDENullsoftInst" + struct.pack("<II", len(header), 28 + len(data) + 4)
    return build_pe(32, [(3, 1, b"icon")], overlay=pad + fh + data + b"\0\0\0\0")


def positions(blocks, solid, method="lzma", x86=False):
    """Where each data block is (what EW_EXTRACTFILE stores)."""
    out = []
    at = 0
    for d in blocks:
        out.append(at)
        if solid:
            at += 4 + len(d)
        else:
            if method == "lzma":
                n = len((b"\x01" if x86 else b"") + lzma1_props(dict_size=1 << 23) +
                        lzma1_raw(d, dict_size=1 << 23, x86=x86))
            elif method == "bzip2":
                n = len(bz2_to_nsis(d))
            else:
                c = zlib.compressobj(9, zlib.DEFLATED, -15)
                n = len(c.compress(d) + c.flush())
            at += 4 + n
    return out


# ---- Inno Setup ----

def inno_calls_encode(buf, offset):
    """Inno Setup 5.2+'s call filter (encoding), one 64 KiB block."""
    buf = bytearray(buf)
    size = len(buf)
    if size < 5:
        return bytes(buf)
    i = 0
    while i < size - 4:
        if buf[i] in (0xE8, 0xE9):
            i += 1
            if buf[i + 3] in (0, 0xFF):
                addr = (offset + i + 4) & 0xFFFFFF
                rel = buf[i] | buf[i + 1] << 8 | buf[i + 2] << 16
                if rel & 0x800000:
                    buf[i + 3] ^= 0xFF
                rel = (rel + addr) & 0xFFFFFFFF
                buf[i], buf[i + 1], buf[i + 2] = rel & 0xFF, (rel >> 8) & 0xFF, (rel >> 16) & 0xFF
            i += 4
        else:
            i += 1
    return bytes(buf)


def _istr(s):
    raw = s.encode("utf-16-le")
    return struct.pack("<I", len(raw)) + raw


def _inno_block(data):
    """A setup-0 block: LZMA1 (5 property bytes + raw data), in 4 KiB pieces with CRCs."""
    packed = lzma1_props() + lzma1_raw(data)
    body = b""
    for i in range(0, len(packed), 4096):
        piece = packed[i:i + 4096]
        body += struct.pack("<I", zlib.crc32(piece)) + piece
    head = struct.pack("<IB", len(body), 1)
    return struct.pack("<I", zlib.crc32(head)) + head + body


def inno_installer(app, files, icons, version="6.2.2", calls=()):
    """files: [(dest like '{app}\\x.exe', bytes)]; icons: [(name, target)]."""
    from test_installers import build_pe
    header = b"".join(_istr(s) for s in (app["name"], app["name"] + " " + app["version"], "{ID}", "(c)",
                                           app["publisher"], "https://x", "", "", "", app["version"],
                                           "{autopf}\\" + app["name"], app["name"], "setup"))
    header += struct.pack("<16I", 1, 300, 0, 0, 0, 0, 0, len(files), len(files), len(icons), 0, 0, 0, 0, 0, 0)
    header += b"\x01" * 37                                  # the rest of the header (options, colours...)
    header += _istr("english") + _istr("English") + b"\0" * 40      # a language entry (skipped by the reader)
    for i, (dest, _) in enumerate(files):
        header += b"".join(_istr(s) for s in ("", dest, "", "", "", "", "", "", "", ""))
        header += b"\0" * 20 + struct.pack("<IIQh", i, 0x20, 0, -1) + b"\0\0\0\0" + b"\0"
    for name, target in icons:
        header += b"".join(_istr(s) for s in (name, target, "", "{app}", "", "", "", "", "", "", "", "", "", ""))
        header += b"\0" * 20 + struct.pack("<iiBH", 0, 1, 0, 0) + b"\0"
    # setup-1: one solid LZMA chunk (and a second, stored)
    chunk = b""
    entries = b""
    stored = b""
    for i, (dest, data) in enumerate(files):
        flags = 1 << 7
        body = data
        if i in calls:
            flags |= 1 << 4
            body = b"".join(inno_calls_encode(data[k:k + 65536], k) for k in range(0, len(data), 65536))
        if dest.endswith(".txt"):                       # .txt files: in a second chunk, stored
            stored_off = len(stored)
            stored += body
            entries += struct.pack("<IIIQQQ", 0, 0, 0x7FFFFFFF, stored_off, len(data), 0) + b"\0" * 20 + \
                b"\0" * 16 + struct.pack("<H", flags & ~(1 << 7))
            continue
        entries += struct.pack("<IIIQQQ", 0, 0, 0, len(chunk), len(data), 0) + b"\0" * 20 + b"\0" * 16 + \
            struct.pack("<H", flags)
        chunk += body
    packed = lzma1_props() + lzma1_raw(chunk)
    setup1 = b"zlb\x1a" + packed
    second = len(setup1)
    setup1 += b"zlb\x1a" + stored
    # fix the chunk offsets/sizes: entries are 74 bytes
    e = bytearray(entries)
    for k in range(0, len(e), 74):
        start = struct.unpack_from("<I", e, k + 8)[0]
        if start == 0x7FFFFFFF:
            struct.pack_into("<I", e, k + 8, second)
            struct.pack_into("<Q", e, k + 28, len(stored))
        else:
            struct.pack_into("<Q", e, k + 28, len(packed))
    setup0 = ("Inno Setup Setup Data (%s) (u)" % version).encode().ljust(64, b"\0")
    setup0 += _inno_block(header) + _inno_block(bytes(e))
    # the loader table in RCDATA 11111 points at setup-0 and setup-1 in the overlay
    stub = build_pe(32, [(3, 1, b"icon"), (10, 11111, b"\0" * 44)])
    h_at = len(stub)
    d_at = h_at + len(setup0)
    table = b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a" + struct.pack("<IIIIIII", 1, d_at + len(setup1), 0, 0, 0, h_at, d_at)
    table += struct.pack("<I", zlib.crc32(table))
    return build_pe(32, [(3, 1, b"icon"), (10, 11111, table)], overlay=setup0 + setup1)


def small_nsis():
    """A small NSIS 3 setup (solid LZMA) for the QEMU test: MiApp.exe and datos\\leeme.txt."""
    from test_installers import fake_exe_body
    blocks = [fake_exe_body(b"nsis"), b"Hola desde NSIS\r\n" * 20]
    pos = positions(blocks, True)
    s = NsisScript(True, 3)
    s.set_out_path("$INSTDIR")
    s.file("MiApp.exe", pos[0])
    s.set_out_path("$INSTDIR\\datos")
    s.file("leeme.txt", pos[1])
    s.write_reg("Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\MiApp", "DisplayName", "Mi App NSIS")
    s.shortcut("$SMPROGRAMS\\Mi App NSIS\\Mi App.lnk", "$INSTDIR\\MiApp.exe")
    return nsis_installer(s, blocks, "lzma", True)
