# LZMA and LZMA2 decoders (the algorithm of Igor Pavlov's LZMA SDK, public
# domain, written again here). Streams: the dictionary is a ring buffer no
# bigger than the dictionary size (or the whole output, when it is known
# and smaller), the compressed bytes are read 64 KiB at a time.
#
#   LzmaReader(src, props, size=None)     props: 5 bytes (lc/lp/pb, dict size)
#   Lzma2Reader(src, dict_size)
#   decompress_alone(data)                .lzma files (13-byte header)
#   props_dict_size(prop_byte)            LZMA2's one property byte -> bytes
#
# The decoding loop (_run) is compiled by viper; it also runs as plain Python.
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

IN_CHUNK = 65536
MARGIN = 64              # the most input one symbol can need (with room to spare)
LIT = 1846               # where the literal probabilities start
MAX_WINDOW = 256 << 20


# st[]: 0 range, 1 code, 2 in pos, 3 in limit, 4 out pos, 5 out limit,
#       6 window size, 7 state, 8-11 rep0-3, 12 lc, 13 lp mask, 14 pb mask,
#       15 bytes of a match still to copy, 16 bytes decoded (low 32 bits),
#       17 window full (has wrapped), 18 result, 19 input is final and the
#       size unknown (stop where the input ends)
# probs[]: 0 is_match[192] 192 is_rep[12] 204 rep_g0 216 rep_g1 228 rep_g2
#       240 rep0_long[192] 432 pos_slot[4*64] 688 spec_pos[114] 802 align[16]
#       818 len[514] 1332 rep_len[514] 1846 literals
# Returns 0 (stopped at a limit), 1 (end marker), 2 (damaged data) or 3 (input over).
@micropython.viper
def _run(st: ptr32, inb: ptr8, win: ptr8, probs: ptr16) -> int:
    rng = int(st[0])
    code = int(st[1])
    ip = int(st[2])
    ilim = int(st[3])
    pos = int(st[4])
    olim = int(st[5])
    wsize = int(st[6])
    state = int(st[7])
    rep0 = int(st[8])
    rep1 = int(st[9])
    rep2 = int(st[10])
    rep3 = int(st[11])
    lc = int(st[12])
    lpm = int(st[13])
    pbm = int(st[14])
    rem = int(st[15])
    total = int(st[16])
    full = int(st[17])
    res = 0
    # a match cut short by the output limit last time
    while rem > 0 and pos < olim:
        src = pos - rep0 - 1
        if src < 0:
            src += wsize
        win[pos] = win[src]
        pos += 1
        total += 1
        rem -= 1
    fin = int(st[19])
    while pos < olim and ip <= ilim:
        if fin != 0 and ip == ilim and code == 0:
            res = 3                         # all the input used up: the end (no marker)
            break
        ps = total & pbm
        # is_match
        p = (state << 4) + ps
        pr = int(probs[p])
        bound = (rng >> 11) * pr
        if code < bound:
            rng = bound
            probs[p] = pr + ((2048 - pr) >> 5)
            bit = 0
        else:
            rng -= bound
            code -= bound
            probs[p] = pr - (pr >> 5)
            bit = 1
        if rng < 0x1000000:
            rng = rng << 8
            code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
            ip += 1
        if bit == 0:
            # a literal
            prev = 0
            if pos > 0:
                prev = int(win[pos - 1])
            elif full:
                prev = int(win[wsize - 1])
            base = 1846 + 0x300 * (((total & lpm) << lc) + (prev >> (8 - lc)))
            sym = 1
            if state >= 7:
                src = pos - rep0 - 1
                if src < 0:
                    src += wsize
                mb = int(win[src])
                while sym < 0x100:
                    mbit = (mb >> 7) & 1
                    mb = mb << 1
                    p = base + ((1 + mbit) << 8) + sym
                    pr = int(probs[p])
                    bound = (rng >> 11) * pr
                    if code < bound:
                        rng = bound
                        probs[p] = pr + ((2048 - pr) >> 5)
                        bit = 0
                    else:
                        rng -= bound
                        code -= bound
                        probs[p] = pr - (pr >> 5)
                        bit = 1
                    if rng < 0x1000000:
                        rng = rng << 8
                        code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                        ip += 1
                    sym = (sym << 1) | bit
                    if mbit != bit:
                        break
            while sym < 0x100:
                p = base + sym
                pr = int(probs[p])
                bound = (rng >> 11) * pr
                if code < bound:
                    rng = bound
                    probs[p] = pr + ((2048 - pr) >> 5)
                    sym = sym << 1
                else:
                    rng -= bound
                    code -= bound
                    probs[p] = pr - (pr >> 5)
                    sym = (sym << 1) | 1
                if rng < 0x1000000:
                    rng = rng << 8
                    code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                    ip += 1
            win[pos] = sym & 0xFF
            pos += 1
            total += 1
            if state < 4:
                state = 0
            elif state < 10:
                state -= 3
            else:
                state -= 6
            continue
        # is_rep
        p = 192 + state
        pr = int(probs[p])
        bound = (rng >> 11) * pr
        if code < bound:
            rng = bound
            probs[p] = pr + ((2048 - pr) >> 5)
            bit = 0
        else:
            rng -= bound
            code -= bound
            probs[p] = pr - (pr >> 5)
            bit = 1
        if rng < 0x1000000:
            rng = rng << 8
            code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
            ip += 1
        if bit == 0:
            lbase = 818                     # a new match
        else:
            lbase = 1332                    # a repeated distance
            if total == 0 and full == 0:
                res = 2
                break
            # rep_g0
            p = 204 + state
            pr = int(probs[p])
            bound = (rng >> 11) * pr
            if code < bound:
                rng = bound
                probs[p] = pr + ((2048 - pr) >> 5)
                bit = 0
            else:
                rng -= bound
                code -= bound
                probs[p] = pr - (pr >> 5)
                bit = 1
            if rng < 0x1000000:
                rng = rng << 8
                code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                ip += 1
            if bit == 0:
                # rep0_long
                p = 240 + (state << 4) + ps
                pr = int(probs[p])
                bound = (rng >> 11) * pr
                if code < bound:
                    rng = bound
                    probs[p] = pr + ((2048 - pr) >> 5)
                    bit = 0
                else:
                    rng -= bound
                    code -= bound
                    probs[p] = pr - (pr >> 5)
                    bit = 1
                if rng < 0x1000000:
                    rng = rng << 8
                    code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                    ip += 1
                if bit == 0:                # a short rep: one byte
                    if state < 7:
                        state = 9
                    else:
                        state = 11
                    src = pos - rep0 - 1
                    if src < 0:
                        src += wsize
                    win[pos] = win[src]
                    pos += 1
                    total += 1
                    continue
            else:
                # rep_g1
                p = 216 + state
                pr = int(probs[p])
                bound = (rng >> 11) * pr
                if code < bound:
                    rng = bound
                    probs[p] = pr + ((2048 - pr) >> 5)
                    bit = 0
                else:
                    rng -= bound
                    code -= bound
                    probs[p] = pr - (pr >> 5)
                    bit = 1
                if rng < 0x1000000:
                    rng = rng << 8
                    code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                    ip += 1
                if bit == 0:
                    dist = rep1
                else:
                    # rep_g2
                    p = 228 + state
                    pr = int(probs[p])
                    bound = (rng >> 11) * pr
                    if code < bound:
                        rng = bound
                        probs[p] = pr + ((2048 - pr) >> 5)
                        bit = 0
                    else:
                        rng -= bound
                        code -= bound
                        probs[p] = pr - (pr >> 5)
                        bit = 1
                    if rng < 0x1000000:
                        rng = rng << 8
                        code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                        ip += 1
                    if bit == 0:
                        dist = rep2
                    else:
                        dist = rep3
                        rep3 = rep2
                    rep2 = rep1
                rep1 = rep0
                rep0 = dist
            if state < 7:
                state = 8
            else:
                state = 11
        # the length: choice, choice2, low[ps][8], mid[ps][8], high[256]
        p = lbase
        pr = int(probs[p])
        bound = (rng >> 11) * pr
        if code < bound:
            rng = bound
            probs[p] = pr + ((2048 - pr) >> 5)
            bit = 0
        else:
            rng -= bound
            code -= bound
            probs[p] = pr - (pr >> 5)
            bit = 1
        if rng < 0x1000000:
            rng = rng << 8
            code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
            ip += 1
        if bit == 0:
            tb = lbase + 2 + (ps << 3)
            lim = 8
            add = 0
        else:
            p = lbase + 1
            pr = int(probs[p])
            bound = (rng >> 11) * pr
            if code < bound:
                rng = bound
                probs[p] = pr + ((2048 - pr) >> 5)
                bit = 0
            else:
                rng -= bound
                code -= bound
                probs[p] = pr - (pr >> 5)
                bit = 1
            if rng < 0x1000000:
                rng = rng << 8
                code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                ip += 1
            if bit == 0:
                tb = lbase + 130 + (ps << 3)
                lim = 8
                add = 8
            else:
                tb = lbase + 258
                lim = 256
                add = 16
        m = 1
        while m < lim:
            p = tb + m
            pr = int(probs[p])
            bound = (rng >> 11) * pr
            if code < bound:
                rng = bound
                probs[p] = pr + ((2048 - pr) >> 5)
                m = m << 1
            else:
                rng -= bound
                code -= bound
                probs[p] = pr - (pr >> 5)
                m = (m << 1) | 1
            if rng < 0x1000000:
                rng = rng << 8
                code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                ip += 1
        ln = m - lim + add
        if lbase == 818:
            # a new distance
            rep3 = rep2
            rep2 = rep1
            rep1 = rep0
            if state < 7:
                state = 7
            else:
                state = 10
            ls = ln
            if ls > 3:
                ls = 3
            tb = 432 + (ls << 6)
            m = 1
            while m < 64:
                p = tb + m
                pr = int(probs[p])
                bound = (rng >> 11) * pr
                if code < bound:
                    rng = bound
                    probs[p] = pr + ((2048 - pr) >> 5)
                    m = m << 1
                else:
                    rng -= bound
                    code -= bound
                    probs[p] = pr - (pr >> 5)
                    m = (m << 1) | 1
                if rng < 0x1000000:
                    rng = rng << 8
                    code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                    ip += 1
            slot = m - 64
            if slot < 4:
                dist = slot
            else:
                nd = (slot >> 1) - 1
                dist = (2 | (slot & 1)) << nd
                if slot < 14:
                    tb = 688 + dist - slot - 1
                    nb = nd
                else:
                    nb = nd - 4
                    d2 = 0
                    while nb > 0:
                        rng = rng >> 1
                        d2 = d2 << 1
                        if code >= rng:
                            code -= rng
                            d2 |= 1
                        if rng < 0x1000000:
                            rng = rng << 8
                            code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                            ip += 1
                        nb -= 1
                    dist = (dist + (d2 << 4)) & 0xFFFFFFFF
                    tb = 802
                    nb = 4
                m = 1
                k = 0
                while k < nb:
                    p = tb + m
                    pr = int(probs[p])
                    bound = (rng >> 11) * pr
                    if code < bound:
                        rng = bound
                        probs[p] = pr + ((2048 - pr) >> 5)
                        m = m << 1
                    else:
                        rng -= bound
                        code -= bound
                        probs[p] = pr - (pr >> 5)
                        m = (m << 1) | 1
                        dist |= 1 << k
                    if rng < 0x1000000:
                        rng = rng << 8
                        code = ((code << 8) | int(inb[ip])) & 0xFFFFFFFF
                        ip += 1
                    k += 1
                if dist == 0xFFFFFFFF:
                    res = 1                 # the end marker
                    break
            rep0 = dist
            if dist >= wsize or (full == 0 and dist >= pos):
                res = 2
                break
        # copy the match
        rem = ln + 2
        while rem > 0 and pos < olim:
            src = pos - rep0 - 1
            if src < 0:
                src += wsize
            win[pos] = win[src]
            pos += 1
            total += 1
            rem -= 1
    st[0] = rng
    st[1] = code
    st[2] = ip
    st[4] = pos
    st[7] = state
    st[8] = rep0
    st[9] = rep1
    st[10] = rep2
    st[11] = rep3
    st[15] = rem
    st[16] = total & 0xFFFFFFFF
    st[18] = res
    return res


def _ones(n):
    """array('H') of n times 1024 (a probability of one half)."""
    a = array("H", [1024] * 64)
    while len(a) < n:
        a = a + a
    return a[:n]


def parse_props(props):
    """5 property bytes -> (lc, lp, pb, dict_size)."""
    if len(props) < 5:
        raise DataError("propiedades LZMA incompletas")
    d = props[0]
    if d >= 9 * 5 * 5:
        raise DataError("propiedades LZMA no validas")
    lc, d = d % 9, d // 9
    lp, pb = d % 5, d // 5
    return lc, lp, pb, props[1] | props[2] << 8 | props[3] << 16 | props[4] << 24


def props_dict_size(b):
    """LZMA2's dictionary size byte -> bytes."""
    if b > 40:
        raise DataError("tamano de diccionario LZMA2 no valido")
    if b == 40:
        return 0xFFFFFFFF
    return (2 | (b & 1)) << (b // 2 + 11)


class _Core:
    """The decoder's state: window, probabilities, input buffer."""

    def __init__(self, src, dict_size, size=None):
        self.src = src
        w = max(dict_size, 4096)
        if size is not None:
            w = min(w, max(size, 1))
        if w > MAX_WINDOW:
            raise DataError("diccionario LZMA demasiado grande (%d MB)" % (dict_size >> 20))
        self.win = bytearray(w)
        self.st = array("I", [0] * 20)
        self.st[6] = w
        self.inb = bytearray(IN_CHUNK + MARGIN * 2)
        self.ilen = 0                       # bytes in inb
        self.src_done = False
        self.probs = None
        self.lc = -1
        self.open_end = size is None

    def set_props(self, lc, lp, pb):
        if lc + lp > 12:
            raise DataError("propiedades LZMA no soportadas")
        n = LIT + (0x300 << (lc + lp))
        if self.probs is None or len(self.probs) < n:
            self.probs = _ones(n)
        self.lc = lc
        st = self.st
        st[12], st[13], st[14] = lc, (1 << lp) - 1, (1 << pb) - 1

    def reset_state(self):
        p = self.probs
        p[0:len(p)] = _ones(len(p))
        st = self.st
        for i in (7, 8, 9, 10, 11, 15):
            st[i] = 0

    def reset_dict(self):
        st = self.st
        st[4] = st[16] = st[17] = 0

    def fill(self, limit=None):
        """Top up the input buffer (to `limit` more bytes at most)."""
        st = self.st
        ip = st[2]
        left = self.ilen - ip
        if ip > 0:
            self.inb[0:left] = self.inb[ip:self.ilen]
            st[2] = 0
            self.ilen = left
        want = IN_CHUNK - left
        if limit is not None:
            want = min(want, limit)
        while want > 0 and not self.src_done:
            piece = self.src.read(want)
            if not piece:
                self.src_done = True
                break
            self.inb[self.ilen:self.ilen + len(piece)] = piece
            self.ilen += len(piece)
            want -= len(piece)
        # zeros after the data: a damaged stream may read a little past it
        end = self.ilen + MARGIN
        self.inb[self.ilen:end] = bytes(end - self.ilen)

    def init_range(self):
        """The range coder's first 5 bytes (from the input buffer)."""
        st = self.st
        ip = st[2]
        b = self.inb
        if self.ilen - ip < 5:
            raise DataError("datos LZMA truncados")
        if b[ip] != 0:
            raise DataError("datos LZMA danados")
        st[0] = 0xFFFFFFFF
        st[1] = b[ip + 1] << 24 | b[ip + 2] << 16 | b[ip + 3] << 8 | b[ip + 4]
        st[2] = ip + 5

    def step(self, want, final_input):
        """Decode up to `want` bytes into the window (not past its end).
        Returns (start, end, result) of the bytes made."""
        st = self.st
        w = st[6]
        if st[4] >= w:
            st[4] = 0
            st[17] = 1
        start = st[4]
        st[5] = min(w, start + want)
        st[3] = self.ilen if final_input else max(0, self.ilen - MARGIN)
        st[19] = 1 if final_input and self.open_end else 0
        r = _run(st, self.inb, self.win, self.probs)
        return start, st[4], r


class LzmaReader:
    """Raw LZMA data (no header) with its 5 property bytes. size: the bytes
    it decodes to, if known (else up to the end marker or the input's end)."""

    def __init__(self, src, props, size=None):
        lc, lp, pb, dsize = parse_props(props)
        self.c = _Core(src, dsize, size)
        self.c.set_props(lc, lp, pb)
        self.left = size
        self.done = size == 0
        self.started = False

    def read(self, n):
        if self.done or n <= 0:
            return b""
        c = self.c
        if not self.started:
            c.fill()
            c.init_range()
            self.started = True
        if self.left is not None:
            n = min(n, self.left)
        out = []
        got = 0
        while got < n:
            if c.ilen - c.st[2] < MARGIN and not c.src_done:
                c.fill()
            start, end, r = c.step(n - got, c.src_done)
            if end > start:
                out.append(bytes(c.win[start:end]))
                got += end - start
            if r == 2:
                raise DataError("datos LZMA danados")
            if r == 1 or r == 3:
                self.done = True
                break
            if end == start and c.src_done and c.st[15] == 0 and c.st[2] >= c.ilen:
                # the input is over
                if self.left is not None and self.left - got > 0:
                    raise DataError("datos LZMA truncados")
                self.done = True
                break
        if self.left is not None:
            self.left -= got
            if self.left <= 0:
                self.done = True
        return b"".join(out)


class Lzma2Reader:
    def __init__(self, src, dict_size, size=None):
        self.c = _Core(src, dict_size, size)
        self.c.open_end = False
        self.src = src
        self.chunk_left = 0             # bytes still to come out of this chunk
        self.copy_left = 0              # ... of an uncompressed chunk
        self.done = False
        self.need_dict = True
        self.need_props = True

    def _byte(self):
        b = self.src.read(1)
        if not b:
            raise DataError("datos LZMA2 truncados")
        return b[0]

    def _header(self):
        c = self._byte()
        if c == 0:
            self.done = True
            return
        if c == 1 or c == 2:
            if c == 1:
                self.c.reset_dict()
                self.need_dict = False
            elif self.need_dict:
                raise DataError("datos LZMA2 danados")
            self.copy_left = (self._byte() << 8 | self._byte()) + 1
            return
        if c < 0x80:
            raise DataError("datos LZMA2 danados")
        size = ((c & 0x1F) << 16) + (self._byte() << 8) + self._byte() + 1
        packed = (self._byte() << 8 | self._byte()) + 1
        mode = (c >> 5) & 3
        if mode == 3:
            self.c.reset_dict()
            self.need_dict = False
        elif self.need_dict:
            raise DataError("datos LZMA2 danados")
        if mode >= 2:
            d = self._byte()
            if d >= 9 * 5 * 5:
                raise DataError("propiedades LZMA2 no validas")
            lc, d = d % 9, d // 9
            lp, pb = d % 5, d // 5
            if lc + lp > 4:
                raise DataError("propiedades LZMA2 no validas")
            self.c.set_props(lc, lp, pb)
            self.need_props = False
        elif self.need_props:
            raise DataError("datos LZMA2 danados")
        if mode >= 1:
            self.c.reset_state()
        # the chunk's compressed bytes, all in the buffer
        core = self.c
        core.st[2] = 0
        core.ilen = 0
        core.src_done = False
        core.fill(packed)
        if core.ilen < packed:
            raise DataError("datos LZMA2 truncados")
        core.src_done = True
        core.init_range()
        self.chunk_left = size

    def read(self, n):
        out = []
        got = 0
        c = self.c
        st = c.st
        while got < n and not self.done:
            if self.chunk_left == 0 and self.copy_left == 0:
                self._header()
                continue
            if self.copy_left:
                w = st[6]
                if st[4] >= w:
                    st[4] = 0
                    st[17] = 1
                k = min(self.copy_left, n - got, w - st[4])
                piece = self.src.read(k)
                if len(piece) < k:
                    raise DataError("datos LZMA2 truncados")
                p = st[4]
                c.win[p:p + k] = piece
                st[4] = p + k
                st[16] = (st[16] + k) & 0xFFFFFFFF
                self.copy_left -= k
                out.append(piece)
                got += k
                continue
            start, end, r = c.step(min(n - got, self.chunk_left), True)
            if r != 0 or (end == start and st[15] == 0):
                raise DataError("datos LZMA2 danados")
            out.append(bytes(c.win[start:end]))
            got += end - start
            self.chunk_left -= end - start
        return b"".join(out)


def decompress_alone(data):
    """An .lzma file (props, 64-bit size, data) -> bytes."""
    from compress import BytesSource, read_all
    size = int.from_bytes(bytes(data[5:13]), "little")
    if size == (1 << 64) - 1:
        size = None
    return read_all(LzmaReader(BytesSource(data[13:]), bytes(data[:5]), size))
