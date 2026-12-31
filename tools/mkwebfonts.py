"""The web browser's fonts: Liberation Sans, Serif and Mono (as wide as Arial, Times
New Roman and Courier New, what pages are designed for), drawn at the sizes pages
use into small glyph atlases that browser/webfont.py reads.

    python tools/mkwebfonts.py            # writes pyos/share/fonts/web/*.pkw

Runs on the host, with Pillow and the fonts-liberation and fonts-dejavu packages
(DejaVu draws the symbols Liberation lacks).

File: b"PKW1", then zlib of: size, ascent, height, atlas width, atlas height, number of
glyphs (six u16), one record per glyph (u32 code, u16 x, y, w, h, advance in 1/64 px,
i8 left, i8 top) and the 8-bit coverage of the atlas.
"""
import shutil
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "pyos" / "share" / "fonts" / "web"
LIB = Path("/usr/share/fonts/truetype/liberation")
DEJA = Path("/usr/share/fonts/truetype/dejavu")
TEXT = (11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 28, 32, 40, 48)
FONTS = {  # name: (file, the one with more symbols, sizes)
    "sans": ("LiberationSans-Regular.ttf", "DejaVuSans.ttf", TEXT),
    "sans-bold": ("LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", TEXT),
    "serif": ("LiberationSerif-Regular.ttf", "DejaVuSerif.ttf", (12, 14, 16, 18, 20, 24, 28, 32, 40)),
    "serif-bold": ("LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf", (12, 14, 16, 18, 20, 24, 28, 32, 40)),
    "mono": ("DejaVuSansMono.ttf", "DejaVuSans.ttf", (11, 12, 13, 14, 16)),
    "mono-bold": ("DejaVuSansMono-Bold.ttf", "DejaVuSans-Bold.ttf", (11, 12, 13, 14, 16)),
}
SYMBOLS = ("‐‑‒–—―‘’‚“”„†‡•…‰′″‹›⁄€№™←↑→↓↔↵⇒⇐∂∆∏∑−√∞∫≈≠≤≥◊■□▪▫▲△▶►▼▽◀◆○●◦★☆☐☑☒✓✔✕✖✗✦❤➔➜➤⋮⋯☰♥♦♣♠♪♫⌘⏎¿¡₂₃⁴"
           "┌┐└┘├┤┬┴┼─│═║█░▒▓⚠⚡☀☁☎✉✎✏✂⚙⚑")
CHARS = [chr(c) for c in list(range(32, 127)) + list(range(160, 0x180)) + list(range(0x391, 0x3CA)) +
         list(range(0x401, 0x452))] + list(SYMBOLS)


def covered(path):
    """The characters a TrueType file has a glyph for."""
    probe = ImageFont.truetype(str(path), 40)
    missing = bytes(probe.getmask("\uffff"))
    return {c for c in CHARS if c in " \xa0\xad" or bytes(probe.getmask(c)) != missing}


def build(name, main, extra, size):
    f, f2 = ImageFont.truetype(str(main[0]), size), ImageFont.truetype(str(extra[0]), max(8, size - size // 9))
    ascent, descent = f.getmetrics()
    base2 = f2.getmetrics()[0]
    records, boxes = [], []
    aw, x, y, row = 512, 0, 0, 0
    for ch in dict.fromkeys(CHARS):
        if ch in main[1]:
            font, dy = f, 0
        elif ch in extra[1]:
            font, dy = f2, ascent - base2
        else:
            continue
        left, top, right, bottom = font.getbbox(ch)
        w, h = max(0, right - left), max(0, bottom - top)
        if x + w + 1 > aw:
            x, y, row = 0, y + row + 1, 0
        records.append(struct.pack("<IHHHHHbb", ord(ch), x, y, w, h, round(font.getlength(ch) * 64),
                                   left, max(-128, min(127, top + dy))))
        boxes.append((ch, font, x, y, w, h, left, top))
        x += w + 1
        row = max(row, h)
    ah = y + row + 1
    atlas = Image.new("L", (aw, ah))
    for ch, font, x, y, w, h, left, top in boxes:
        if w and h:
            glyph = Image.new("L", (w, h))
            ImageDraw.Draw(glyph).text((-left, -top), ch, font=font, fill=255)
            atlas.paste(glyph, (x, y))
    head = struct.pack("<6H", size, ascent, ascent + descent, aw, ah, len(records))
    data = b"PKW1" + zlib.compress(head + b"".join(records) + atlas.tobytes(), 9)
    (OUT / ("%s-%d.pkw" % (name, size))).write_bytes(data)
    return len(data)


def main():
    if not features.check("freetype2"):
        sys.exit("Pillow without FreeType")
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, (a, b, sizes) in FONTS.items():
        pa, pb = (LIB if a.startswith("Lib") else DEJA) / a, DEJA / b
        one, two = (pa, covered(pa)), (pb, covered(pb))
        for size in sizes:
            total += build(name, one, two, size)
    lic = Path("/usr/share/doc/fonts-liberation/copyright")
    if lic.is_file():
        shutil.copy(lic, ROOT / "pyfs" / "licenses" / "Liberation.txt")
    print("web fonts: %d bytes in %s" % (total, OUT))


if __name__ == "__main__":
    main()
