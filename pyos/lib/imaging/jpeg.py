# Baseline JPEG decoder: the Huffman decoding, the inverse DCT and the colour
# conversion are compiled by MicroPython's viper emitter (on ARM64, where there
# is no native emitter, _decode_scan runs as plain Python and the others in C).
# Supports 8-bit baseline (SOF0/SOF1), grayscale or YCbCr, any subsampling,
# restart markers. Progressive JPEGs raise ValueError.
import micropython
from kernel import arch as _arch   # ARM64: C versions of the viper functions
from array import array
import pygame

ZIGZAG = bytes((0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6,
                7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38,
                31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63))


@micropython.viper
def _idct(blk: ptr32, out: ptr8, stride: int, off: int):
    """Integer inverse DCT of 64 coefficients (stb_image style), writes 8x8 bytes."""
    tmp = blk
    for i in range(8):
        s0 = int(tmp[i]); s1 = int(tmp[8 + i]); s2 = int(tmp[16 + i]); s3 = int(tmp[24 + i])
        s4 = int(tmp[32 + i]); s5 = int(tmp[40 + i]); s6 = int(tmp[48 + i]); s7 = int(tmp[56 + i])
        if s0 & 0x80000000:
            s0 -= 0x100000000
        if s1 & 0x80000000:
            s1 -= 0x100000000
        if s2 & 0x80000000:
            s2 -= 0x100000000
        if s3 & 0x80000000:
            s3 -= 0x100000000
        if s4 & 0x80000000:
            s4 -= 0x100000000
        if s5 & 0x80000000:
            s5 -= 0x100000000
        if s6 & 0x80000000:
            s6 -= 0x100000000
        if s7 & 0x80000000:
            s7 -= 0x100000000
        p2 = s2; p3 = s6
        p1 = (p2 + p3) * 2217
        t2 = p1 + p3 * (-7567)
        t3 = p1 + p2 * 3135
        p2 = s0; p3 = s4
        t0 = (p2 + p3) * 4096
        t1 = (p2 - p3) * 4096
        x0 = t0 + t3; x3 = t0 - t3; x1 = t1 + t2; x2 = t1 - t2
        t0 = s7; t1 = s5; t2 = s3; t3 = s1
        p3 = t0 + t2; p4 = t1 + t3; p1 = t0 + t3; p2 = t1 + t2
        p5 = (p3 + p4) * 4816
        t0 = t0 * 1223; t1 = t1 * 8410; t2 = t2 * 12586; t3 = t3 * 6149
        p1 = p5 + p1 * (-3685); p2 = p5 + p2 * (-10497); p3 = p3 * (-8034); p4 = p4 * (-1597)
        t3 += p1 + p4; t2 += p2 + p3; t1 += p2 + p4; t0 += p1 + p3
        x0 += 512; x1 += 512; x2 += 512; x3 += 512
        tmp[i] = (x0 + t3) >> 10
        tmp[56 + i] = (x0 - t3) >> 10
        tmp[8 + i] = (x1 + t2) >> 10
        tmp[48 + i] = (x1 - t2) >> 10
        tmp[16 + i] = (x2 + t1) >> 10
        tmp[40 + i] = (x2 - t1) >> 10
        tmp[24 + i] = (x3 + t0) >> 10
        tmp[32 + i] = (x3 - t0) >> 10
    for r in range(8):
        b = r * 8
        s0 = int(tmp[b]); s1 = int(tmp[b + 1]); s2 = int(tmp[b + 2]); s3 = int(tmp[b + 3])
        s4 = int(tmp[b + 4]); s5 = int(tmp[b + 5]); s6 = int(tmp[b + 6]); s7 = int(tmp[b + 7])
        if s0 & 0x80000000:
            s0 -= 0x100000000
        if s1 & 0x80000000:
            s1 -= 0x100000000
        if s2 & 0x80000000:
            s2 -= 0x100000000
        if s3 & 0x80000000:
            s3 -= 0x100000000
        if s4 & 0x80000000:
            s4 -= 0x100000000
        if s5 & 0x80000000:
            s5 -= 0x100000000
        if s6 & 0x80000000:
            s6 -= 0x100000000
        if s7 & 0x80000000:
            s7 -= 0x100000000
        p2 = s2; p3 = s6
        p1 = (p2 + p3) * 2217
        t2 = p1 + p3 * (-7567)
        t3 = p1 + p2 * 3135
        p2 = s0; p3 = s4
        t0 = (p2 + p3) * 4096
        t1 = (p2 - p3) * 4096
        x0 = t0 + t3; x3 = t0 - t3; x1 = t1 + t2; x2 = t1 - t2
        t0 = s7; t1 = s5; t2 = s3; t3 = s1
        p3 = t0 + t2; p4 = t1 + t3; p1 = t0 + t3; p2 = t1 + t2
        p5 = (p3 + p4) * 4816
        t0 = t0 * 1223; t1 = t1 * 8410; t2 = t2 * 12586; t3 = t3 * 6149
        p1 = p5 + p1 * (-3685); p2 = p5 + p2 * (-10497); p3 = p3 * (-8034); p4 = p4 * (-1597)
        t3 += p1 + p4; t2 += p2 + p3; t1 += p2 + p4; t0 += p1 + p3
        bias = 65536 + (128 << 17)
        x0 += bias; x1 += bias; x2 += bias; x3 += bias
        vals0 = (x0 + t3) >> 17
        vals7 = (x0 - t3) >> 17
        vals1 = (x1 + t2) >> 17
        vals6 = (x1 - t2) >> 17
        vals2 = (x2 + t1) >> 17
        vals5 = (x2 - t1) >> 17
        vals3 = (x3 + t0) >> 17
        vals4 = (x3 - t0) >> 17
        o = off + r * stride
        out[o] = 0 if vals0 < 0 else (255 if vals0 > 255 else vals0)
        out[o + 1] = 0 if vals1 < 0 else (255 if vals1 > 255 else vals1)
        out[o + 2] = 0 if vals2 < 0 else (255 if vals2 > 255 else vals2)
        out[o + 3] = 0 if vals3 < 0 else (255 if vals3 > 255 else vals3)
        out[o + 4] = 0 if vals4 < 0 else (255 if vals4 > 255 else vals4)
        out[o + 5] = 0 if vals5 < 0 else (255 if vals5 > 255 else vals5)
        out[o + 6] = 0 if vals6 < 0 else (255 if vals6 > 255 else vals6)
        out[o + 7] = 0 if vals7 < 0 else (255 if vals7 > 255 else vals7)
_idct = _arch.fast(_idct, 'jpeg_idct')


@micropython.viper
def _ycc(dst: ptr8, y: ptr8, cb: ptr8, cr: ptr8, w: int, h: int, ystride: int, cstride: int, hs: int, vs: int):
    """YCbCr planes -> BGRA pixels. hs/vs: chroma subsampling shifts."""
    for row in range(h):
        yo = row * ystride
        co = (row >> vs) * cstride
        d = row * w * 4
        for col in range(w):
            yy = int(y[yo + col]) << 16
            b = int(cb[co + (col >> hs)]) - 128
            r = int(cr[co + (col >> hs)]) - 128
            R = (yy + r * 91881 + 32768) >> 16
            G = (yy - b * 22554 - r * 46802 + 32768) >> 16
            B = (yy + b * 116130 + 32768) >> 16
            dst[d] = 0 if B < 0 else (255 if B > 255 else B)
            dst[d + 1] = 0 if G < 0 else (255 if G > 255 else G)
            dst[d + 2] = 0 if R < 0 else (255 if R > 255 else R)
            dst[d + 3] = 255
            d += 4
_ycc = _arch.fast(_ycc, 'jpeg_ycc')


@micropython.viper
def _gray(dst: ptr8, y: ptr8, w: int, h: int, ystride: int):
    for row in range(h):
        yo = row * ystride
        d = row * w * 4
        for col in range(w):
            v = y[yo + col]
            dst[d] = v
            dst[d + 1] = v
            dst[d + 2] = v
            dst[d + 3] = 255
            d += 4
_gray = _arch.fast(_gray, 'jpeg_gray')


# A Huffman table as 819 ints (one array per table, see _table):
#   [0, 512)    9-bit lookahead: (length << 8) | symbol for codes up to 9 bits, 0 if none
#   [512, 529)  first code of each length (index = length)
#   [529, 546)  last code of each length + 1 (0: no code of that length)
#   [546, 563)  where the symbols of each length start in the symbol list
#   [563, 819)  the symbols
_T_MIN, _T_MAX, _T_PTR, _T_SYM, _T_SIZE = 512, 529, 546, 563, 819


def _table(counts, symbols):
    t = array("i", [0] * _T_SIZE)
    code = k = 0
    for length in range(1, 17):
        n = counts[length - 1]
        t[_T_MIN + length] = code
        t[_T_PTR + length] = k
        for _ in range(n):
            if length <= 9 and code < (1 << length):
                first = code << (9 - length)
                for e in range(first, first + (1 << (9 - length))):
                    if not t[e]:
                        t[e] = (length << 8) | symbols[k]
            t[_T_SYM + k] = symbols[k]
            code += 1
            k += 1
        if n:
            t[_T_MAX + length] = code
        code <<= 1
    return t


@micropython.viper
def _decode_scan(data: ptr8, n: int, pos: int, dc: ptr32, ac: ptr32, comp: ptr32, ncomp: int,
                 zz: ptr8, blk: ptr32, blko, planes, mx: int, my: int, restart: int) -> int:
    """The entropy-coded data of a baseline scan: Huffman decoding, dequantising
    and the inverse DCT of every block into its component's plane.
    dc/ac: the Huffman tables of all components one after the other (_T_SIZE
    ints each); comp: 8 ints per component (h, v, plane stride, DC table offset,
    AC table offset, quantisation table in natural order (64 ints, in comp after
    the component records), DC prediction, -). Returns 0, or -1 for a bad code.
    Written so that it also gives the same result as plain Python (ARM64):
    blk is array('i') there, so no value relies on 32-bit wrap-around."""
    acc = 0                     # bits read ahead; only the low nb bits are valid
    nb = 0
    left = restart              # MCUs until the next restart marker
    by = 0
    while by < my:
        bx = 0
        while bx < mx:
            if restart != 0:
                if left == 0:
                    acc = 0
                    nb = 0
                    while pos + 1 < n:
                        if int(data[pos]) == 0xFF:
                            m = int(data[pos + 1])
                            if m >= 0xD0 and m <= 0xD7:
                                break
                        pos += 1
                    pos += 2
                    c = 0
                    while c < ncomp:
                        comp[c * 8 + 6] = 0
                        c += 1
                    left = restart
                left -= 1
            c = 0
            while c < ncomp:
                cb = c * 8
                ch = int(comp[cb])
                cv = int(comp[cb + 1])
                stride = int(comp[cb + 2])
                dco = int(comp[cb + 3])
                aco = int(comp[cb + 4])
                qo = int(comp[cb + 5])
                plane = planes[c]
                v = 0
                while v < cv:
                    u = 0
                    while u < ch:
                        k = 0
                        while k < 64:
                            blk[k] = 0
                            k += 1
                        k = 0
                        while k < 64:
                            # at least 16 bits ahead (zeros at a marker or past the end)
                            if nb < 16:
                                while nb <= 24:
                                    b = 0
                                    if pos < n:
                                        b = int(data[pos])
                                        if b == 0xFF:
                                            nxt = 0
                                            if pos + 1 < n:
                                                nxt = int(data[pos + 1])
                                            if nxt == 0:
                                                pos += 2
                                            else:
                                                b = 0
                                        else:
                                            pos += 1
                                    acc = (acc << 8) | b
                                    nb += 8
                            if k == 0:
                                tab = dc
                                to = dco
                            else:
                                tab = ac
                                to = aco
                            e = int(tab[to + ((acc >> (nb - 9)) & 511)])
                            if e != 0:
                                ln = e >> 8
                                sym = e & 255
                            else:
                                sym = -1
                                ln = 10
                                while ln <= 16:
                                    code = (acc >> (nb - ln)) & ((1 << ln) - 1)
                                    if code >= int(tab[to + 512 + ln]) and code < int(tab[to + 529 + ln]):
                                        sym = int(tab[to + 563 + int(tab[to + 546 + ln]) + code -
                                                      int(tab[to + 512 + ln])])
                                        break
                                    ln += 1
                                if sym < 0:
                                    return -1
                            nb -= ln
                            acc &= (1 << nb) - 1
                            if k == 0:
                                s = sym
                                r = 0
                            else:
                                s = sym & 15
                                r = sym >> 4
                                if s == 0:
                                    if r != 15:
                                        break
                                    k += 16
                                    continue
                                k += r
                                if k > 63:
                                    break
                            val = 0
                            if s != 0:
                                if s > 16:
                                    return -1
                                if nb < s:
                                    while nb <= 24:
                                        b = 0
                                        if pos < n:
                                            b = int(data[pos])
                                            if b == 0xFF:
                                                nxt = 0
                                                if pos + 1 < n:
                                                    nxt = int(data[pos + 1])
                                                if nxt == 0:
                                                    pos += 2
                                                else:
                                                    b = 0
                                            else:
                                                pos += 1
                                        acc = (acc << 8) | b
                                        nb += 8
                                val = (acc >> (nb - s)) & ((1 << s) - 1)
                                nb -= s
                                acc &= (1 << nb) - 1
                                if val < (1 << (s - 1)):
                                    val = val - (1 << s) + 1
                            if k == 0:
                                # signed 32-bit, whether the load gave it back signed or not
                                pred = ((int(comp[cb + 6]) + 0x80000000) & 0xFFFFFFFF) - 0x80000000
                                pred += val
                                comp[cb + 6] = pred
                                blk[0] = pred * int(comp[qo])
                            else:
                                z = int(zz[k])
                                blk[z] = val * int(comp[qo + z])
                            k += 1
                        _idct(blko, plane, stride, ((by * cv + v) * 8) * stride + (bx * ch + u) * 8)
                        u += 1
                    v += 1
                c += 1
            bx += 1
        by += 1
    return 0


def decode(data):
    data = bytes(data)
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    qt, ht, comps = {}, {}, []
    w = h = 0
    restart = 0
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        i += 2
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        length = (data[i] << 8) | data[i + 1]
        seg = data[i + 2:i + length]
        if marker == 0xDB:                                   # quantisation tables
            j = 0
            while j < len(seg):
                pq, tq = seg[j] >> 4, seg[j] & 15
                if pq:
                    qt[tq] = [(seg[j + 1 + 2 * k] << 8) | seg[j + 2 + 2 * k] for k in range(64)]
                    j += 129
                else:
                    qt[tq] = list(seg[j + 1:j + 65])
                    j += 65
        elif marker == 0xC4:                                 # Huffman tables
            j = 0
            while j < len(seg):
                tc, th = seg[j] >> 4, seg[j] & 15
                counts = seg[j + 1:j + 17]
                symbols = seg[j + 17:j + 17 + sum(counts)]
                ht[(tc, th)] = _table(counts, symbols)
                j += 17 + sum(counts)
        elif marker in (0xC0, 0xC1):
            h, w = (seg[1] << 8) | seg[2], (seg[3] << 8) | seg[4]
            for k in range(seg[5]):
                c = seg[6 + 3 * k:9 + 3 * k]
                comps.append({"id": c[0], "h": c[1] >> 4, "v": c[1] & 15, "q": c[2]})
        elif marker in (0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            raise ValueError("progressive or lossless JPEG is not supported")
        elif marker == 0xDD:
            restart = (seg[0] << 8) | seg[1]
        elif marker == 0xDA:                                 # start of scan
            n = seg[0]
            for k in range(n):
                cid, tables = seg[1 + 2 * k], seg[2 + 2 * k]
                for c in comps:
                    if c["id"] == cid:
                        c["dc"], c["ac"] = ht[(0, tables >> 4)], ht[(1, tables & 15)]
            return _scan(data, i + length, w, h, comps, qt, restart)
        elif marker == 0xD9:
            break
        i += length
    raise ValueError("JPEG without image data")


def _scan(data, pos, w, h, comps, qt, restart):
    hmax = max(c["h"] for c in comps)
    vmax = max(c["v"] for c in comps)
    mcux, mcuy = 8 * hmax, 8 * vmax
    mx, my = (w + mcux - 1) // mcux, (h + mcuy - 1) // mcuy
    n = len(comps)
    # the tables each component uses, one after the other; the component
    # records, then their quantisation tables in natural order
    dc, ac, dco, aco = array("i"), array("i"), {}, {}
    info = array("i", [0] * (72 * n))
    planes = []
    for ci, c in enumerate(comps):
        if id(c["dc"]) not in dco:
            dco[id(c["dc"])] = len(dc)
            dc.extend(c["dc"])
        if id(c["ac"]) not in aco:
            aco[id(c["ac"])] = len(ac)
            ac.extend(c["ac"])
        c["stride"] = mx * c["h"] * 8
        c["plane"] = bytearray(c["stride"] * my * c["v"] * 8)
        planes.append(c["plane"])
        q = qt[c["q"]]
        qo = 8 * n + 64 * ci
        for k in range(64):
            info[qo + ZIGZAG[k]] = q[k]
        for k, v in enumerate((c["h"], c["v"], c["stride"], dco[id(c["dc"])], aco[id(c["ac"])], qo)):
            info[8 * ci + k] = v
    blk = array("i", [0] * 64)
    if _decode_scan(data, len(data), pos, dc, ac, info, n, ZIGZAG, blk, blk, planes, mx, my, restart):
        raise ValueError("bad Huffman code")
    surf = pygame.Surface((w, h))
    if len(comps) == 1:
        _gray(surf._buf, comps[0]["plane"], w, h, comps[0]["stride"])
    else:
        y, cb, cr = comps[0], comps[1], comps[2]
        hs = {1: 0, 2: 1, 4: 2}.get(hmax // cb["h"], 0)
        vs = {1: 0, 2: 1, 4: 2}.get(vmax // cb["v"], 0)
        _ycc(surf._buf, y["plane"], cb["plane"], cr["plane"], w, h, y["stride"], cb["stride"], hs, vs)
    return surf


def load(path):
    with open(path, "rb") as f:
        return decode(f.read())
