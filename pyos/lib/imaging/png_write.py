# PNG encoder: pygame Surface -> PNG file, in Python.
#
# pygame.image.save (PyKernel) only writes BMP, and MicroPython 1.25 here is
# built without deflate compression (deflate.DeflateIO only reads), so the
# compression is done here too. Each row gets the PNG filter (None, Sub or
# Up) that leaves the smallest values, and the result is deflated with the
# fixed Huffman codes and run-length matches (distance 1), like zlib's
# Z_RLE strategy: flat colours and repeated rows, which is what drawings are
# made of, shrink a lot; photos stay close to their raw size. The per-byte
# loops use MicroPython's viper emitter; on ARM64 (no native emitter) they
# run as plain Python, so every stored value is masked to a byte.
#
#   png_write.save(surface, "/disk/Imagenes/dibujo.png")
#   data = png_write.encode(surface)
import micropython
import struct


@micropython.viper
def _filter_rows(src: ptr8, out: ptr8, cur: ptr8, prev: ptr8, w: int, h: int, bpp: int):
    """32-bit BGRA pixels -> PNG scanlines (RGB, or RGBA when bpp is 4), each
    starting with its filter type."""
    stride = w * bpp
    y = 0
    while y < h:
        s = y * w * 4
        i = 0
        x = 0
        while x < w:
            cur[i] = src[s + 2]
            cur[i + 1] = src[s + 1]
            cur[i + 2] = src[s]
            if bpp == 4:
                cur[i + 3] = src[s + 3]
            s += 4
            i += bpp
            x += 1
        # pick the filter with the smallest sum of |value| (as signed bytes)
        c0 = 0
        c1 = 0
        c2 = 0
        i = 0
        while i < stride:
            v = int(cur[i])
            d = v
            if d > 128:
                d = 256 - d
            c0 += d
            left = 0
            if i >= bpp:
                left = int(cur[i - bpp])
            d = (v - left) & 0xFF
            if d > 128:
                d = 256 - d
            c1 += d
            up = 0
            if y > 0:
                up = int(prev[i])
            d = (v - up) & 0xFF
            if d > 128:
                d = 256 - d
            c2 += d
            i += 1
        f = 0
        best = c0
        if c1 < best:
            f = 1
            best = c1
        if c2 < best and y > 0:
            f = 2
        o = y * (stride + 1)
        out[o] = f
        o += 1
        i = 0
        while i < stride:
            v = int(cur[i])
            if f == 1:
                if i >= bpp:
                    v = (v - int(cur[i - bpp])) & 0xFF
            elif f == 2:
                v = (v - int(prev[i])) & 0xFF
            out[o + i] = v
            prev[i] = cur[i]
            i += 1
        y += 1


@micropython.viper
def _deflate(src: ptr8, n: int, out: ptr8, code: ptr16, bits: ptr8) -> int:
    """One final deflate block with the fixed Huffman codes. code/bits hold
    the bit-reversed code of each literal (0..255), of the end of block (256)
    and of each match length L (256 + L, its extra bits included); matches
    are always at distance 1 (code 0: five zero bits). Returns bytes written."""
    o = 0
    bb = 3                                   # BFINAL = 1, BTYPE = 01 (fixed codes)
    nb = 3
    i = 0
    while i < n:
        v = int(src[i])
        if i > 0 and v == int(src[i - 1]):
            lim = n - i
            if lim > 258:
                lim = 258
            r = 1
            while r < lim and int(src[i + r]) == v:
                r += 1
            if r >= 3:
                bb |= int(code[256 + r]) << nb
                nb += int(bits[256 + r]) + 5
                i += r
                while nb >= 8:
                    out[o] = bb & 0xFF
                    o += 1
                    bb >>= 8
                    nb -= 8
                continue
        bb |= int(code[v]) << nb
        nb += int(bits[v])
        i += 1
        while nb >= 8:
            out[o] = bb & 0xFF
            o += 1
            bb >>= 8
            nb -= 8
    nb += 7                                  # end of block: seven zero bits
    while nb > 0:
        out[o] = bb & 0xFF
        o += 1
        bb >>= 8
        nb -= 8
    return o


@micropython.viper
def _adler32(buf: ptr8, n: int) -> int:
    a = 1
    b = 0
    i = 0
    while i < n:
        end = i + 5552
        if end > n:
            end = n
        while i < end:
            a += int(buf[i])
            b += a
            i += 1
        a = a % 65521
        b = b % 65521
    return (b << 16) | a


_tables = []


def _rev(c, n):
    r = 0
    for _ in range(n):
        r = (r << 1) | (c & 1)
        c >>= 1
    return r


def _codes():
    """The fixed Huffman tables, built once (see _deflate)."""
    if _tables:
        return _tables
    import array
    code = array.array("H", bytes(2 * 515))
    bits = bytearray(515)

    def sym(s):                              # literal/length symbol -> (code, bits)
        if s < 144:
            return _rev(0x30 + s, 8), 8
        if s < 256:
            return _rev(0x190 + s - 144, 9), 9
        if s < 280:
            return _rev(s - 256, 7), 7
        return _rev(0xC0 + s - 280, 8), 8
    for v in range(257):
        code[v], bits[v] = sym(v)
    base = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
            131, 163, 195, 227, 258)
    extra = (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0)
    for k in range(len(base)):
        c, nb = sym(257 + k)
        top = base[k + 1] if k + 1 < len(base) else 259
        for length in range(base[k], top):
            if length > 258:
                break
            code[256 + length] = c | ((length - base[k]) << nb)
            bits[256 + length] = nb + extra[k]
    _tables.extend((code, bits))
    return _tables


def _stored(raw):
    """Deflate 'stored' blocks: the bytes as they are, 65535 at a time."""
    out = bytearray()
    mv = memoryview(raw)
    n = len(raw)
    pos = 0
    while True:
        k = min(65535, n - pos)
        out += struct.pack("<BHH", 1 if pos + k >= n else 0, k, k ^ 0xFFFF)
        out += mv[pos:pos + k]
        pos += k
        if pos >= n:
            return bytes(out)


def _crc32(data, crc=0):
    try:
        import binascii
        return binascii.crc32(data, crc) & 0xFFFFFFFF
    except (ImportError, AttributeError):
        from office.zipper import crc32       # a table in Python
        return crc32(data, crc)


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", _crc32(body, _crc32(kind)))


def _bgra(surface):
    buf = getattr(surface, "_buf", None)     # PyKernel's pygame: 32-bit BGRA rows
    if buf is not None:
        return buf
    import pygame                            # pygame on a PC
    return bytearray(pygame.image.tobytes(surface, "BGRA"))


def encode(surface, alpha=None):
    """The bytes of a PNG file with the surface's pixels. alpha None keeps the
    alpha channel only for surfaces that have one (SRCALPHA)."""
    w, h = surface.get_size()
    if alpha is None:
        try:
            import pygame
            alpha = bool(surface.get_flags() & pygame.SRCALPHA)
        except Exception:
            alpha = False
    bpp = 4 if alpha else 3
    stride = w * bpp
    raw = bytearray(h * (stride + 1))
    _filter_rows(_bgra(surface), raw, bytearray(stride), bytearray(stride), w, h, bpp)
    code, bits = _codes()
    z = bytearray(len(raw) + (len(raw) >> 3) + 64)
    n = _deflate(raw, len(raw), z, code, bits)
    adler = _adler32(raw, len(raw))
    if n <= len(raw):
        body = bytes(memoryview(z)[:n])
    else:
        body = _stored(raw)                  # noise: plain copies are smaller
    zdata = b"\x78\x01" + body + struct.pack(">I", adler & 0xFFFFFFFF)
    del raw, z
    return (b"\x89PNG\r\n\x1a\n" +
            _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if alpha else 2, 0, 0, 0)) +
            _chunk(b"IDAT", zdata) + _chunk(b"IEND", b""))


def save(surface, path, alpha=None):
    data = encode(surface, alpha)
    with open(path, "wb") as f:
        f.write(data)
    return len(data)
