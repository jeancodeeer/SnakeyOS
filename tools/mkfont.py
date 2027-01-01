"""Turn TrueType fonts into small glyph atlases that PyKernel can draw.

    python tools/mkfont.py            # writes pyos/share/fonts/*.pkf

This runs on the host (it needs Pillow): PyKernel has no TrueType rasteriser,
so each font is drawn once here, at a few sizes, into an 8-bit alpha image.
On the machine, pygame.font reads the .pkf file and copies glyphs from it.

The interface is set in Inter and code in JetBrains Mono (both SIL OFL); any glyph
they lack comes from DejaVu. On Debian or Ubuntu:

    apt install fonts-inter fonts-jetbrains-mono fonts-dejavu-core

MKFONT_ROOT=dir reads them from an unpacked package tree instead of /.
Every font keeps DejaVu's line height, so a window laid out for it still fits.

File format (.pkf):
    b"PKF2"  + 4-byte length + JSON header  + the alpha atlas, zero runs packed
    header: {"size", "ascent", "height", "w", "h",
             "glyphs": {"<codepoint>": [x, y, w, h, left, top, advance]}}
"""
import json
import os
import shutil
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "pyos" / "share" / "fonts"            # the fonts belong to SnakeyOS
TREE = Path(os.environ.get("MKFONT_ROOT", "/"))
DEJAVU = "usr/share/fonts/truetype/dejavu/"
INTER = "usr/share/fonts/opentype/inter/"
JETBRAINS = "usr/share/fonts/truetype/jetbrains-mono/"

FONTS = {                              # name -> (main font, where missing glyphs come from)
    "sans": (INTER + "Inter-Regular.otf", DEJAVU + "DejaVuSans.ttf"),
    "sans-bold": (INTER + "Inter-SemiBold.otf", DEJAVU + "DejaVuSans-Bold.ttf"),
    "mono": (JETBRAINS + "JetBrainsMono-Regular.ttf", DEJAVU + "DejaVuSansMono.ttf"),
    "mono-bold": (JETBRAINS + "JetBrainsMono-Bold.ttf", DEJAVU + "DejaVuSansMono-Bold.ttf"),
}
SANS_SIZES = (11, 13, 14, 15, 16, 18, 20, 24, 32, 44)          # keep equal to SIZES in pygame/font.py
SIZES = {"sans": SANS_SIZES, "sans-bold": SANS_SIZES, "mono": (13, 15), "mono-bold": (13, 15)}


def span(first, last):
    return [chr(c) for c in range(first, last + 1)]


CHARS = span(32, 126) + span(160, 255) + span(0x100, 0x17F) + list(
    "•–—‘’‚“”„†‡…‰′″‹›€™−←↑→↓↔↕↵↶↷↺↻⇧✓✔✕✖★☆●○◉■□▪▫◆◇▶◀▲▼▸◂▴▾❚"
    "─│┌┐└┘├┤┬┴┼█░▒▓⌂⌘⌫☰♠♥♦♣♪♫☀☁☾✎✂⌨⌕≈≠≤≥≡∞√∑∏∂∫∆Ω⚠\ufffd")
TEXT_CHARS = [c for c in span(0x391, 0x3CE) if c != "\u03a2"] + span(0x401, 0x401) + span(0x410, 0x451)   # Greek, Cyrillic
TEXT_MAX = 24                          # larger sizes are for clocks and titles: Latin is enough
BOX = set(span(0x2500, 0x259F))        # line drawing must fill the cell: always DejaVu's


def zero_rle(data):
    """Runs of zero bytes become (0, length); everything else is copied.
    Simple enough to decode in a few lines on the machine."""
    out, i, n = bytearray(), 0, len(data)
    while i < n:
        if data[i] == 0:
            j = i
            while j < n and data[j] == 0 and j - i < 255:
                j += 1
            out += bytes((0, j - i))
            i = j
        else:
            out.append(data[i])
            i += 1
    return bytes(out)


def draws(font, ch):
    """Whether the font has a glyph for ch (the missing-glyph box means it has not)."""
    missing = font.getmask("\U0010fff0")
    mask = font.getmask(ch)
    return mask.size != missing.size or bytes(mask) != bytes(missing)


def build(name, files, size):
    main, spare = (ImageFont.truetype(str(TREE / f if (TREE / f).is_file() else Path("/") / f), size) for f in files)
    ascent, descent = spare.getmetrics()
    height = ascent + descent
    shift = ascent - main.getmetrics()[0]                      # both sit on the same baseline
    cell = round(spare.getlength("0"))
    glyphs, images = {}, []
    for ch in CHARS + (TEXT_CHARS if size <= TEXT_MAX else []):
        own = ch not in BOX and draws(main, ch)
        if not own and not draws(spare, ch):
            print("%s-%d: no glyph for %r" % (name, size, ch))
            continue
        font, dy = (main, shift) if own else (spare, 0)
        left, top, right, bottom = font.getbbox(ch)
        w, h = max(0, right - left), max(0, bottom - top)
        img = Image.new("L", (max(1, w), max(1, h)))
        ImageDraw.Draw(img).text((-left, -top), ch, font=font, fill=255)
        advance = cell if name.startswith("mono") else round(font.getlength(ch))
        if ch in "0123456789":                                 # figures of one width: a clock must not jump
            wide = max(round(font.getlength(c)) for c in "0123456789")
            left += (wide - advance + 1) // 2
            advance = wide
        images.append((ch, img, w, h, left, top + dy, advance))
    # pack glyphs in rows
    atlas_w = 512
    x = y = row_h = 0
    for ch, img, w, h, left, top, adv in images:
        if x + w + 1 > atlas_w:
            x, y, row_h = 0, y + row_h + 1, 0
        glyphs[str(ord(ch))] = [x, y, w, h, left, top, adv]
        x += w + 1
        row_h = max(row_h, h)
    atlas_h = y + row_h + 1
    atlas = Image.new("L", (atlas_w, atlas_h))
    for ch, img, w, h, left, top, adv in images:
        gx, gy = glyphs[str(ord(ch))][:2]
        if w and h:
            atlas.paste(img, (gx, gy))
    header = json.dumps({"size": size, "ascent": ascent, "height": height, "w": atlas_w, "h": atlas_h,
                         "glyphs": glyphs}, separators=(",", ":")).encode()
    data = b"PKF2" + struct.pack("<I", len(header)) + header + zero_rle(atlas.tobytes())
    (OUT / ("%s-%d.pkf" % (name, size))).write_bytes(data)
    return len(data)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, file in FONTS.items():
        for size in SIZES[name]:
            total += build(name, file, size)
    for package, licence in (("dejavu-core", "DejaVu"), ("inter", "Inter"), ("jetbrains-mono", "JetBrainsMono")):
        for tree in (TREE, Path("/")):
            f = tree / ("usr/share/doc/fonts-%s/copyright" % package)
            if f.is_file():
                shutil.copy(f, ROOT / "pyfs" / "licenses" / (licence + ".txt"))
                break
    print("fonts: %d bytes in %s" % (total, OUT))


if __name__ == "__main__":
    main()
