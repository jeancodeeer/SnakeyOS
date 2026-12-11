# bzip2 decoder (the format of Julian Seward's bzip2, written again here).
# Block by block: the Huffman/MTF decoding and the inverse BWT run in viper.
#
#   Bzip2Reader(src)              .bz2 data ("BZh9..."), several streams one after another
#   Bzip2Reader(src, nsis=True)   NSIS's variant: no stream header, no CRCs,
#                                 a byte 0x31 before each block and 0x17 at the end
from array import array
from compress import DataError
try:
    import micropython
except ImportError:                     # CPython: the viper functions run as plain Python
    import builtins

    class micropython:
        @staticmethod
        def viper(f):
            return f
    for _name in ("ptr8", "ptr16", "ptr32"):
        if not hasattr(builtins, _name):
            setattr(builtins, _name, object)

TG = 330                 # per Huffman table: [0] min length, [1..20] limit+1, [21..40] delta, [43..] symbols
NEED = 1100000           # input kept ahead of a block (a 900k block packs to less)


# st: 0 bit position (in), 1 number of selectors, 2 EOB symbol, 3 max block size,
#     4 block size (out), 5 result (0 ok, 1 damaged), 6 input bytes that may be read
@micropython.viper
def _huff(st: ptr32, inb: ptr8, tabs: ptr32, sel: ptr8, unseq: ptr8, mtf: ptr8, tt: ptr32, counts: ptr32) -> int:
    bp = int(st[0])
    nsel = int(st[1])
    eob = int(st[2])
    maxn = int(st[3])
    blim = int(st[6]) << 3                 # no symbol starts past here (input end)
    n = 0
    gno = -1
    gleft = 0
    tb = 0
    run = 0
    rn = 1
    res = 0
    while True:
        if gleft == 0:
            gno += 1
            if gno >= nsel:
                res = 1
                break
            gleft = 50
            tb = int(sel[gno]) * 330
        gleft -= 1
        if bp >= blim:
            res = 1
            break
        zn = int(tabs[tb])
        zv = 0
        k = 0
        while k < zn:
            zv = (zv << 1) | ((int(inb[bp >> 3]) >> (7 - (bp & 7))) & 1)
            bp += 1
            k += 1
        while True:
            if zn > 20:
                res = 1
                break
            if zv < int(tabs[tb + zn]):
                break
            zn += 1
            zv = (zv << 1) | ((int(inb[bp >> 3]) >> (7 - (bp & 7))) & 1)
            bp += 1
        if res:
            break
        sym = int(tabs[tb + 43 + ((zv + int(tabs[tb + 20 + zn])) & 0xFFFFFFFF)])
        if sym <= 1:
            run += (sym + 1) * rn
            rn = rn << 1
            if run > maxn:
                res = 1
                break
            continue
        if run > 0:
            b = int(unseq[int(mtf[0])])
            if n + run > maxn:
                res = 1
                break
            counts[b] = int(counts[b]) + run
            while run > 0:
                tt[n] = b
                n += 1
                run -= 1
            rn = 1
        if sym == eob:
            break
        idx = sym - 1
        v = int(mtf[idx])
        while idx > 0:
            mtf[idx] = mtf[idx - 1]
            idx -= 1
        mtf[0] = v
        b = int(unseq[v])
        if n >= maxn:
            res = 1
            break
        counts[b] = int(counts[b]) + 1
        tt[n] = b
        n += 1
    st[0] = bp
    st[4] = n
    st[5] = res
    return res


@micropython.viper
def _bwt(tt: ptr32, n: int, counts: ptr32):
    """counts[] -> starts; then tt[start[b]++] |= i << 8."""
    s = 0
    b = 0
    while b < 256:
        c = int(counts[b])
        counts[b] = s
        s += c
        b += 1
    i = 0
    while i < n:
        b = int(tt[i]) & 0xFF
        j = int(counts[b])
        tt[j] = int(tt[j]) | (i << 8)
        counts[b] = j + 1
        i += 1


# os: 0 tPos, 1 bytes of the block left, 2 last byte, 3 run length, 4 repeats left,
#     5 output position (in/out), 6 output limit
@micropython.viper
def _unrle(os: ptr32, tt: ptr32, out: ptr8) -> int:
    t = int(os[0])
    left = int(os[1])
    last = int(os[2])
    run = int(os[3])
    rep = int(os[4])
    p = int(os[5])
    lim = int(os[6])
    while p < lim:
        if rep > 0:
            out[p] = last
            p += 1
            rep -= 1
            continue
        if left == 0:
            break
        t = int(tt[t])
        ch = t & 0xFF
        t = t >> 8
        left -= 1
        if run == 4:
            rep = ch
            run = 0
            continue
        if ch == last:
            run += 1
        else:
            last = ch
            run = 1
        out[p] = ch
        p += 1
    os[0] = t
    os[1] = left
    os[2] = last
    os[3] = run
    os[4] = rep
    os[5] = p
    return p


class Bzip2Reader:
    def __init__(self, src, nsis=False):
        self.src, self.nsis = src, nsis
        self.inb = bytearray()
        self.bp = 0                     # bit position in inb
        self.src_done = False
        self.pad = 0                    # zeros after the data (a damaged block may read on)
        self.level = 9
        self.tt = None
        self.os = array("I", [0] * 8)
        self.out = bytearray(65536)
        self.in_block = False
        self.done = False
        self.need_header = not nsis

    # ---- bits ----
    def _ensure(self, nbytes):
        have = len(self.inb) - self.pad - (self.bp >> 3)
        if have >= nbytes or self.src_done:
            return
        cut = self.bp >> 3
        if cut > 0:
            self.inb = self.inb[cut:]
            self.bp -= cut * 8
        while len(self.inb) - (self.bp >> 3) < nbytes and not self.src_done:
            piece = self.src.read(max(65536, nbytes))
            if not piece:
                self.src_done = True
                self.pad = 64
                self.inb += bytes(64)
            else:
                self.inb += piece

    def _bits(self, n):
        v = 0
        inb = self.inb
        bp = self.bp
        if (bp + n + 7) >> 3 > len(inb) - self.pad:
            raise DataError("datos bzip2 truncados")
        for _ in range(n):
            v = (v << 1) | ((inb[bp >> 3] >> (7 - (bp & 7))) & 1)
            bp += 1
        self.bp = bp
        return v

    # ---- blocks ----
    def _stream_header(self):
        self._ensure(4)
        if len(self.inb) - self.pad - (self.bp >> 3) < 4:
            return False
        if self._bits(24) != 0x425A68:          # "BZh"
            raise DataError("no es un archivo bzip2")
        lv = self._bits(8) - 0x30
        if not 1 <= lv <= 9:
            raise DataError("no es un archivo bzip2")
        self.level = lv
        return True

    def _block(self):
        """Read the next block into tt. False at the end of the data."""
        self._ensure(NEED)
        if self.nsis:
            m = self._bits(8)
            if m == 0x17:
                return False
            if m != 0x31:
                raise DataError("datos bzip2 (NSIS) danados")
        else:
            m = self._bits(48)
            if m == 0x177245385090:
                self._bits(32)                  # the stream's CRC
                self.bp = (self.bp + 7) & ~7    # streams are byte aligned
                self.need_header = True
                return None
            if m != 0x314159265359:
                raise DataError("datos bzip2 danados")
            self._bits(32)                      # the block's CRC
            if self._bits(1):
                raise DataError("bloques bzip2 'aleatorizados' (bzip2 0.9) no soportados")
        orig = self._bits(24)
        used = self._bits(16)
        unseq = bytearray(256)
        nuse = 0
        for i in range(16):
            if used & (0x8000 >> i):
                bits = self._bits(16)
                for j in range(16):
                    if bits & (0x8000 >> j):
                        unseq[nuse] = i * 16 + j
                        nuse += 1
        if nuse == 0:
            raise DataError("datos bzip2 danados")
        alpha = nuse + 2
        ngroups = self._bits(3)
        nsel = self._bits(15)
        if not 2 <= ngroups <= 6 or nsel == 0:
            raise DataError("datos bzip2 danados")
        order = list(range(ngroups))
        sel = bytearray(nsel)
        for i in range(nsel):
            j = 0
            while self._bits(1):
                j += 1
                if j >= ngroups:
                    raise DataError("datos bzip2 danados")
            v = order.pop(j)
            order.insert(0, v)
            sel[i] = v
        tabs = array("I", [0] * (TG * ngroups))
        for g in range(ngroups):
            lens = []
            cur = self._bits(5)
            for _ in range(alpha):
                while True:
                    if not 1 <= cur <= 20:
                        raise DataError("datos bzip2 danados")
                    if not self._bits(1):
                        break
                    cur += -1 if self._bits(1) else 1
                lens.append(cur)
            self._table(tabs, g * TG, lens)
        if self.tt is None:
            self.tt = _zeros(self.level * 100000)
        counts = array("I", [0] * 256)
        st = array("I", [self.bp, nsel, nuse + 1, self.level * 100000, 0, 0, max(0, len(self.inb) - 8)])
        mtf = bytearray(range(256))
        if _huff(st, self.inb, tabs, sel, unseq, mtf, self.tt, counts):
            raise DataError("datos bzip2 danados")
        self.bp = st[0]
        if (self.bp >> 3) > len(self.inb) - self.pad:
            raise DataError("datos bzip2 truncados")
        n = st[4]
        if orig >= n:
            raise DataError("datos bzip2 danados")
        _bwt(self.tt, n, counts)
        o = self.os
        o[0] = self.tt[orig] >> 8
        o[1] = n
        o[2] = 0x100                            # no byte yet
        o[3] = 0
        o[4] = 0
        return True

    @staticmethod
    def _table(tabs, at, lens):
        lo, hi = min(lens), max(lens)
        tabs[at] = lo
        perm = []
        code = 0
        for ln in range(lo, hi + 1):
            first = code
            start = len(perm)
            for s in range(len(lens)):
                if lens[s] == ln:
                    perm.append(s)
                    code += 1
            tabs[at + ln] = code                        # codes of this length are < this
            tabs[at + 20 + ln] = (start - first) & 0xFFFFFFFF
            code <<= 1
        for ln in range(hi + 1, 21):
            tabs[at + ln] = 0xFFFFFFFF
        for i, s in enumerate(perm):
            tabs[at + 43 + i] = s

    def read(self, n):
        out = []
        got = 0
        o = self.os
        while got < n and not self.done:
            if not self.in_block:
                if self.need_header:
                    self.need_header = False
                    if not self._stream_header():
                        self.done = True
                        break
                r = self._block()
                if r is None:
                    continue
                if not r:
                    self.done = True
                    break
                self.in_block = True
            o[5] = 0
            o[6] = min(len(self.out), n - got)
            k = _unrle(o, self.tt, self.out)
            if k:
                out.append(bytes(self.out[:k]))
                got += k
            if o[1] == 0 and o[4] == 0:
                self.in_block = False
        return b"".join(out)


def _zeros(n):
    a = array("I", [0] * 1024)
    while len(a) < n:
        a = a + a
    return a[:n]


def decompress(data, nsis=False):
    from compress import BytesSource, read_all
    return read_all(Bzip2Reader(BytesSource(data), nsis))
