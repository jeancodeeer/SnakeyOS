# PNG decoder with the per-pixel loops compiled by MicroPython's viper emitter.
# pygame.image.load (PyKernel) undoes the row filters and swaps the channels
# one byte at a time in Python, which costs ~0.5 s for a 64x64 icon in QEMU;
# this gives the same pixels much faster. Same formats as pygame.image.load:
# 8-bit depth, grey / RGB / palette / grey+alpha / RGBA, not interlaced.
# Anything else goes to pygame.image.load. On ARM64 (no native emitter) the
# viper functions run as plain Python, so every value is masked to a byte.
#
#   png.load(path_or_bytes) -> pygame Surface
import micropython
import struct


@micropython.viper
def _unfilter(buf: ptr8, h: int, stride: int, bpp: int) -> int:
    """Undo the row filters in place. buf holds h rows of 1 + stride bytes,
    each starting with its filter type. Returns 1 for an unknown filter."""
    prev = -1                                   # where the previous row's bytes start
    row = 0
    while row < h:
        d = row * (stride + 1) + 1
        f = int(buf[d - 1])
        if f == 1:
            x = bpp
            while x < stride:
                buf[d + x] = (int(buf[d + x]) + int(buf[d + x - bpp])) & 0xFF
                x += 1
        elif f == 2:
            if prev >= 0:
                x = 0
                while x < stride:
                    buf[d + x] = (int(buf[d + x]) + int(buf[prev + x])) & 0xFF
                    x += 1
        elif f == 3:
            x = 0
            while x < stride:
                left = 0
                if x >= bpp:
                    left = int(buf[d + x - bpp])
                up = 0
                if prev >= 0:
                    up = int(buf[prev + x])
                buf[d + x] = (int(buf[d + x]) + ((left + up) >> 1)) & 0xFF
                x += 1
        elif f == 4:
            x = 0
            while x < stride:
                a = 0
                c = 0
                if x >= bpp:
                    a = int(buf[d + x - bpp])
                    if prev >= 0:
                        c = int(buf[prev + x - bpp])
                b = 0
                if prev >= 0:
                    b = int(buf[prev + x])
                p = a + b - c
                pa = p - a
                if pa < 0:
                    pa = 0 - pa
                pb = p - b
                if pb < 0:
                    pb = 0 - pb
                pc = p - c
                if pc < 0:
                    pc = 0 - pc
                pred = c
                if pa <= pb and pa <= pc:
                    pred = a
                elif pb <= pc:
                    pred = b
                buf[d + x] = (int(buf[d + x]) + pred) & 0xFF
                x += 1
        elif f != 0:
            return 1
        prev = d
        row += 1
    return 0


@micropython.viper
def _to_bgra(src: ptr8, out: ptr8, w: int, h: int, stride: int, ctype: int,
             pal: ptr8, npal: int, trns: ptr8, ntrns: int):
    """Unfiltered rows (each after its filter byte) -> 32-bit BGRA pixels."""
    o = 0
    row = 0
    while row < h:
        s = row * (stride + 1) + 1
        x = 0
        while x < w:
            if ctype == 6:
                r = int(src[s])
                g = int(src[s + 1])
                b = int(src[s + 2])
                a = int(src[s + 3])
                s += 4
            elif ctype == 2:
                r = int(src[s])
                g = int(src[s + 1])
                b = int(src[s + 2])
                a = 255
                s += 3
            elif ctype == 3:
                k = int(src[s])
                r = 0
                g = 0
                b = 0
                if k < npal:
                    r = int(pal[k * 3])
                    g = int(pal[k * 3 + 1])
                    b = int(pal[k * 3 + 2])
                a = 255
                if k < ntrns:
                    a = int(trns[k])
                s += 1
            elif ctype == 4:
                r = int(src[s])
                g = r
                b = r
                a = int(src[s + 1])
                s += 2
            else:
                r = int(src[s])
                g = r
                b = r
                a = 255
                s += 1
            out[o] = b
            out[o + 1] = g
            out[o + 2] = r
            out[o + 3] = a
            o += 4
            x += 1
        row += 1


_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def decode(data):
    """A PNG file's bytes -> pygame Surface (None if this decoder cannot read it)."""
    import pygame
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    idat = []
    palette = trns = None
    w = h = depth = ctype = interlace = -1
    n = len(data)
    while pos + 8 <= n:
        length, kind = struct.unpack_from(">I4s", data, pos)
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = bytes(body)
        elif kind == b"tRNS":
            trns = bytes(body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    if depth != 8 or interlace != 0 or ctype not in _CHANNELS or w <= 0 or h <= 0:
        return None
    if ctype == 3 and palette is None:
        return None
    import deflate
    import io
    bpp = _CHANNELS[ctype]
    stride = w * bpp
    raw = bytearray(deflate.DeflateIO(io.BytesIO(b"".join(idat)), deflate.ZLIB).read())
    if len(raw) < h * (stride + 1):
        return None
    if _unfilter(raw, h, stride, bpp):
        return None
    alpha = ctype in (4, 6) or trns is not None
    surf = pygame.Surface((w, h), pygame.SRCALPHA if alpha else 0)
    pal = palette or b"\0\0\0"
    tr = trns if (trns is not None and ctype == 3) else b"\0"
    _to_bgra(raw, surf._buf, w, h, stride, ctype, pal, len(pal) // 3,
             tr, len(trns) if (trns is not None and ctype == 3) else 0)
    return surf


def load(path_or_bytes):
    """Like pygame.image.load for PNG files, only faster."""
    data = path_or_bytes
    if isinstance(data, str):
        with open(data, "rb") as f:
            data = f.read()
    surf = decode(data)
    if surf is None:
        import io
        import pygame
        surf = pygame.image.load(io.BytesIO(data), "image.png")
    return surf
