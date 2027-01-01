# PNG files, read and written fast enough for whole screenshots: the row
# filters and the pixel conversions run as viper code, the compression is the
# squeeze module's.
#
#   png.save(surface, "/disk/Imagenes/a.png")      RGB, or RGBA when some pixel is transparent
#   data = png.encode(surface)
#   surface = png.load("/disk/Imagenes/a.png")     every colour type and depth, interlaced too
#
# encode(..., pause=fn) calls fn now and then, so a thread can let others run.
import struct
import micropython
from binascii import crc32

SIGNATURE = b"\x89PNG\r\n\x1a\n"


@micropython.viper
def _opaque(src: ptr32, n: int) -> int:
    for i in range(n):
        if (src[i] >> 24) & 255 != 255:
            return 0
    return 1


@micropython.viper
def _row_out(src: ptr32, off: int, w: int, dst: ptr8, ch: int):
    """One row of 0xAARRGGBB pixels as R, G, B (and A) bytes."""
    o = 0
    for x in range(w):
        p = src[off + x]
        dst[o] = (p >> 16) & 255
        dst[o + 1] = (p >> 8) & 255
        dst[o + 2] = p & 255
        if ch == 4:
            dst[o + 3] = (p >> 24) & 255
        o += ch


@micropython.viper
def _filter(cur: ptr8, prev: ptr8, n: int, bpp: int, out: ptr8, o: int):
    """Write the filter byte and the row, with the filter (none, left, up) that
    leaves the smallest numbers: that is what compresses best."""
    s1 = 0
    s2 = 0
    for i in range(n):
        a = cur[i]
        l = 0
        if i >= bpp:
            l = cur[i - bpp]
        d = (a - l) & 255
        s1 += d if d < 128 else 256 - d
        d = (a - prev[i]) & 255
        s2 += d if d < 128 else 256 - d
    if s2 <= s1:
        out[o] = 2
        for i in range(n):
            out[o + i + 1] = (cur[i] - prev[i]) & 255
    else:
        out[o] = 1
        for i in range(n):
            if i >= bpp:
                out[o + i + 1] = (cur[i] - cur[i - bpp]) & 255
            else:
                out[o + i + 1] = cur[i]


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc32(body, crc32(kind)) & 0xFFFFFFFF)


def encode(surface, pause=None):
    from media import squeeze
    w, h = surface.get_size()
    buf = surface._buf
    ch = 3 if _opaque(buf, w * h) else 4
    n = w * ch
    cur, prev = bytearray(n), bytearray(n)
    raw = bytearray((n + 1) * h)
    for y in range(h):
        _row_out(buf, y * w, w, cur, ch)
        _filter(cur, prev, n, ch, raw, y * (n + 1))
        cur, prev = prev, cur
        if pause is not None and y & 15 == 15:
            pause()
    return b"".join((SIGNATURE, _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2 if ch == 3 else 6, 0, 0, 0)),
                     _chunk(b"IDAT", squeeze.compress(raw, pause)), _chunk(b"IEND", b"")))


def save(surface, path, pause=None):
    data = encode(surface, pause)
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


@micropython.viper
def _unfilter(raw: ptr8, i: int, n: int, bpp: int, cur: ptr8, prev: ptr8):
    kind = raw[i]
    i += 1
    if kind == 0:
        for x in range(n):
            cur[x] = raw[i + x]
    elif kind == 1:
        for x in range(n):
            l = 0
            if x >= bpp:
                l = cur[x - bpp]
            cur[x] = (raw[i + x] + l) & 255
    elif kind == 2:
        for x in range(n):
            cur[x] = (raw[i + x] + prev[x]) & 255
    elif kind == 3:
        for x in range(n):
            l = 0
            if x >= bpp:
                l = cur[x - bpp]
            cur[x] = (raw[i + x] + ((l + prev[x]) >> 1)) & 255
    else:
        for x in range(n):
            a = 0
            c = 0
            if x >= bpp:
                a = cur[x - bpp]
                c = prev[x - bpp]
            b = prev[x]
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
            if pa <= pb and pa <= pc:
                b = a
            elif pb > pc:
                b = c
            cur[x] = (raw[i + x] + b) & 255


@micropython.viper
def _widen(src: ptr8, n: int, depth: int, ctype: int, dst: ptr8):
    """n samples of 1, 2, 4 or 16 bits as bytes (grey levels stretched to 0-255)."""
    if depth == 16:
        for k in range(n):
            dst[k] = src[k * 2]
        return
    top = (1 << depth) - 1
    for k in range(n):
        bit = k * depth
        v = (src[bit >> 3] >> (8 - depth - (bit & 7))) & top
        if ctype == 0:
            v = v * 255 // top
        dst[k] = v


@micropython.viper
def _row_in(src: ptr8, w: int, ctype: int, pal: ptr32, dst: ptr32, off: int, step: int, key: int):
    """One row of samples into 0xAARRGGBB pixels, `step` pixels apart."""
    full = 0xFF << 24
    if ctype == 3:
        for x in range(w):
            dst[off + x * step] = pal[src[x]]
    elif ctype == 2:
        for x in range(w):
            rgb = (src[x * 3] << 16) | (src[x * 3 + 1] << 8) | src[x * 3 + 2]
            dst[off + x * step] = 0 if rgb == key else (full | rgb)
    elif ctype == 6:
        for x in range(w):
            j = x * 4
            dst[off + x * step] = (src[j + 3] << 24) | (src[j] << 16) | (src[j + 1] << 8) | src[j + 2]
    elif ctype == 4:
        for x in range(w):
            g = src[x * 2]
            dst[off + x * step] = (src[x * 2 + 1] << 24) | (g << 16) | (g << 8) | g
    else:
        for x in range(w):
            g = src[x]
            rgb = (g << 16) | (g << 8) | g
            dst[off + x * step] = 0 if rgb == key else (full | rgb)


ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def decode(data):
    import deflate
    import io
    import pygame
    if data[:8] != SIGNATURE:
        raise ValueError("no es un PNG")
    pos, idat, palette, trns = 8, [], b"", None
    w = h = 0
    while pos + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if not w or not h or not channels or not idat:
        raise ValueError("PNG incompleto o dañado")
    raw = deflate.DeflateIO(io.BytesIO(b"".join(idat)), deflate.ZLIB).read()
    idat = None
    alpha = ctype in (4, 6) or trns is not None
    surf = pygame.Surface((w, h), pygame.SRCALPHA if alpha else 0)
    pal, key = bytearray(1024), -1
    if ctype == 3:
        for k in range(len(palette) // 3):
            a = trns[k] if trns is not None and k < len(trns) else 255
            pal[k * 4:k * 4 + 4] = bytes((palette[k * 3 + 2], palette[k * 3 + 1], palette[k * 3], a))
    elif trns is not None and ctype in (0, 2):                 # one colour means "transparent"
        shift = 8 if depth == 16 else 0
        vals = [struct.unpack_from(">H", trns, i)[0] >> shift for i in range(0, 6 if ctype == 2 else 2, 2)]
        if ctype == 0:
            if depth < 8:
                vals[0] = vals[0] * 255 // ((1 << depth) - 1)
            vals = vals * 3
        key = (vals[0] << 16) | (vals[1] << 8) | vals[2]
    bits = channels * depth
    bpp = max(1, bits // 8)
    i = 0
    for x0, y0, dx, dy in (ADAM7 if interlace else ((0, 0, 1, 1),)):
        pw, ph = (w - x0 + dx - 1) // dx, (h - y0 + dy - 1) // dy
        if pw <= 0 or ph <= 0:
            continue
        n = (pw * bits + 7) // 8
        cur, prev = bytearray(n), bytearray(n)
        wide = bytearray(pw * channels) if depth != 8 else None
        for y in range(ph):
            if i + 1 + n > len(raw):
                break                                          # cut short: show what there is
            _unfilter(raw, i, n, bpp, cur, prev)
            i += n + 1
            line = cur
            if wide is not None:
                _widen(cur, pw * channels, depth, ctype, wide)
                line = wide
            _row_in(line, pw, ctype, pal, surf._buf, (y0 + y * dy) * w + x0, dx, key)
            cur, prev = prev, cur
    return surf


def load(path):
    with open(path, "rb") as f:
        return decode(f.read())
