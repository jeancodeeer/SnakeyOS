# GIF decoder (first frame): LZW in Python, transparency kept; the palette
# lookup for every pixel is viper (plain Python on ARM64).
import micropython
from array import array
import pygame
from pygame.constants import SRCALPHA


@micropython.viper
def _paint(buf: ptr8, w: int, h: int, pix: ptr8, npix: int, fw: int, x0: int, y0: int,
           rows: ptr32, nrows: int, pal: ptr8, npal: int, transparent: int):
    """Palette indices (frame rows in file order, rows[i] = the row they go to) -> BGRA."""
    src_row = 0
    while src_row < nrows:
        y = y0 + int(rows[src_row])
        if y < h:
            k = src_row * fw
            x = 0
            while x < fw:
                if k >= npix or x0 + x >= w:
                    break
                c = int(pix[k])
                if c != transparent and c < npal:
                    o = (y * w + x0 + x) * 4
                    buf[o] = pal[3 * c + 2]
                    buf[o + 1] = pal[3 * c + 1]
                    buf[o + 2] = pal[3 * c]
                    buf[o + 3] = 255
                k += 1
                x += 1
        src_row += 1


def _lzw(data, min_size, npixels):
    clear, end = 1 << min_size, (1 << min_size) + 1
    size = min_size + 1
    table = [bytes([i]) for i in range(clear)] + [b"", b""]
    out = bytearray()
    prev = None
    acc = nbits = 0
    i = 0
    n = len(data)
    while len(out) < npixels:
        while nbits < size:
            if i >= n:
                return out
            acc |= data[i] << nbits
            nbits += 8
            i += 1
        code = acc & ((1 << size) - 1)
        acc >>= size
        nbits -= size
        if code == clear:
            size = min_size + 1
            table = table[:clear + 2]
            prev = None
            continue
        if code == end:
            break
        if prev is None:
            entry = table[code]
        elif code < len(table):
            entry = table[code]
            table.append(prev + entry[:1])
        else:
            entry = prev + prev[:1]
            table.append(entry)
        out += entry
        prev = entry
        if len(table) == (1 << size) and size < 12:
            size += 1
    return out


def decode(data):
    data = bytes(data)
    if data[:4] != b"GIF8":
        raise ValueError("not a GIF")
    w, h = data[6] | (data[7] << 8), data[8] | (data[9] << 8)
    flags = data[10]
    i = 13
    gct = None
    if flags & 0x80:
        n = 3 << ((flags & 7) + 1)
        gct = data[i:i + n]
        i += n
    transparent = None
    surf = pygame.Surface((w, h), SRCALPHA)
    surf.fill((0, 0, 0, 0))
    while i < len(data):
        b = data[i]
        if b == 0x21:                                       # extension
            label = data[i + 1]
            i += 2
            if label == 0xF9 and data[i] >= 4 and data[i + 1] & 1:
                transparent = data[i + 4]
            while data[i]:
                i += data[i] + 1
            i += 1
        elif b == 0x2C:                                     # image
            x0, y0 = data[i + 1] | (data[i + 2] << 8), data[i + 3] | (data[i + 4] << 8)
            fw, fh = data[i + 5] | (data[i + 6] << 8), data[i + 7] | (data[i + 8] << 8)
            f = data[i + 9]
            i += 10
            palette = gct
            if f & 0x80:
                n = 3 << ((f & 7) + 1)
                palette = data[i:i + n]
                i += n
            interlaced = f & 0x40
            min_size = data[i]
            i += 1
            chunks = bytearray()
            while data[i]:
                chunks += data[i + 1:i + 1 + data[i]]
                i += data[i] + 1
            pixels = _lzw(chunks, min_size, fw * fh)
            rows = list(range(fh))
            if interlaced:
                rows = list(range(0, fh, 8)) + list(range(4, fh, 8)) + list(range(2, fh, 4)) + list(range(1, fh, 2))
            if palette is not None:
                pal = bytes(palette)
                _paint(surf._buf, w, h, pixels, len(pixels), fw, x0, y0, array("I", rows), len(rows),
                       pal, len(pal) // 3, -1 if transparent is None else transparent)
            return surf
        else:
            break
    return surf


def load(path):
    with open(path, "rb") as f:
        return decode(f.read())
