# Compressing data in the zlib format (RFC 1950 and 1951). MicroPython's
# deflate module only reads it; this writes it: matches found with a hash of
# the last place each three bytes appeared, sent with the fixed Huffman codes.
#
#   z = squeeze.compress(data)        any zlib reads it back
import struct
import micropython
from array import array


def _reversed(v, n):
    r = 0
    for _ in range(n):
        r = (r << 1) | (v & 1)
        v >>= 1
    return r


_tables = None


def _make():
    """Codes already with their bits turned round, as (code << 5) | how many bits."""
    global _tables
    sym = array("I", [0] * 288)
    for v in range(288):
        if v < 144:
            c, n = 0x30 + v, 8
        elif v < 256:
            c, n = 0x190 + v - 144, 9
        elif v < 280:
            c, n = v - 256, 7
        else:
            c, n = 0xC0 + v - 280, 8
        sym[v] = (_reversed(c, n) << 5) | n
    length = array("I", [0] * 259)                 # the symbol of each length with its extra bits
    base, code = 3, 257
    for extra in (0,) * 8 + (1,) * 4 + (2,) * 4 + (3,) * 4 + (4,) * 4 + (5,) * 4:
        s = sym[code]
        for k in range(1 << extra):
            if base + k <= 258:
                length[base + k] = (((s >> 5) | (k << (s & 31))) << 5) | ((s & 31) + extra)
        base += 1 << extra
        code += 1
    length[258] = sym[285]
    dbase = array("I", [0] * 30)                   # first distance of each distance code
    dextra = array("I", [0] * 30)
    dcode = array("I", [0] * 30)
    base = 1
    for d in range(30):
        extra = 0 if d < 4 else d // 2 - 1
        dbase[d], dextra[d], dcode[d] = base, extra, _reversed(d, 5)
        base += 1 << extra
    near = bytearray(512)                          # the code of a distance: near[d-1] or near[256 + (d-1 >> 7)]
    for d in range(30):
        for v in range(dbase[d] - 1, dbase[d] - 1 + (1 << dextra[d])):
            if v < 256:
                near[v] = d
            else:
                near[256 + (v >> 7)] = d
    _tables = sym, length, dbase, dextra, dcode, near
    return _tables


@micropython.viper
def _squeeze(src: ptr8, n: int, dst: ptr8, head: ptr32, tabs: ptr32, near: ptr8, start: int, state: ptr32) -> int:
    """Compress src from start for a while; returns where it stopped. state: bits, count, output place."""
    bits = state[0]
    cnt = state[1]
    o = state[2]
    stop = start + 65536
    if stop > n:
        stop = n
    i = start
    while i < stop:
        best = 0
        dist = 0
        if i + 3 < n:
            h = (((src[i] << 16) | (src[i + 1] << 8) | src[i + 2]) * 0x9E5F >> 7) & 8191
            j = head[h] - 1
            head[h] = i + 1
            if j >= 0 and i - j <= 32768 and src[j] == src[i] and src[j + 1] == src[i + 1] and src[j + 2] == src[i + 2]:
                top = n - i
                if top > 258:
                    top = 258
                best = 3
                while best < top and src[j + best] == src[i + best]:
                    best += 1
                dist = i - j
        if best:
            e = tabs[288 + best]
            bits |= (e >> 5) << cnt
            cnt += e & 31
            while cnt >= 8:
                dst[o] = bits
                o += 1
                bits >>= 8
                cnt -= 8
            v = dist - 1
            c = near[v] if v < 256 else near[256 + (v >> 7)]
            bits |= tabs[607 + c] << cnt
            cnt += 5
            bits |= (dist - tabs[547 + c]) << cnt
            cnt += tabs[577 + c]
            i += best
        else:
            e = tabs[src[i]]
            bits |= (e >> 5) << cnt
            cnt += e & 31
            i += 1
        while cnt >= 8:
            dst[o] = bits
            o += 1
            bits >>= 8
            cnt -= 8
    state[0] = bits
    state[1] = cnt
    state[2] = o
    return i


@micropython.viper
def _adler(src: ptr8, n: int, out: ptr32):
    a = 1
    b = 0
    i = 0
    while i < n:
        e = i + 5000
        if e > n:
            e = n
        while i < e:
            a += src[i]
            b += a
            i += 1
        a %= 65521
        b %= 65521
    out[0] = a
    out[1] = b


def compress(data, pause=None):
    sym, length, dbase, dextra, dcode, near = _tables or _make()
    tabs = array("I", list(sym) + list(length) + list(dbase) + list(dextra) + list(dcode))
    n = len(data)
    out = bytearray(n + n // 6 + 64)               # 9 bits a byte at the very worst
    out[0], out[1] = 0x78, 0x01
    head = array("I", [0] * 8192)
    state = array("I", [3, 3, 2])                  # last block, fixed codes
    i = 0
    while i < n:
        i = _squeeze(data, n, out, head, tabs, near, i, state)
        if pause is not None:
            pause()
    bits, cnt, o = state[0], state[1] + 7, state[2]    # the end code is seven zeros
    while cnt > 0:
        out[o] = bits & 255
        bits >>= 8
        cnt -= 8
        o += 1
    ab = array("I", [0, 0])
    _adler(data, n, ab)
    out[o:o + 4] = struct.pack(">HH", ab[1], ab[0])
    return bytes(memoryview(out)[:o + 4])
