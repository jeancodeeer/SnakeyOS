# The Escritor's "Exportar a PDF": the same page layout as on the screen,
# written with the standard PDF fonts (Helvetica, Courier), so the text can
# be selected and searched. Characters outside Windows-1252 become "?".
from office import fonts, word
from office.richtext import layout, resolved, runs_of, Page, PLAIN, U, S, HL, LINK, load_picture

CP1252 = {0x20AC: 128, 0x201A: 130, 0x201E: 132, 0x2026: 133, 0x2018: 145, 0x2019: 146, 0x201C: 147,
          0x201D: 148, 0x2022: 149, 0x2013: 150, 0x2014: 151, 0x2122: 153, 0x0152: 140, 0x0153: 156}


def _string(text):
    out = bytearray(b"(")
    for ch in text:
        c = ord(ch)
        c = CP1252.get(c, c)
        if c in (40, 41, 92):
            out.append(92)
        out.append(32 if c < 32 else c if c < 256 else 63)
    out.append(41)
    return bytes(out)


def _color(c):
    return b"%.3f %.3f %.3f" % (c[0] / 255, c[1] / 255, c[2] / 255)


try:
    import micropython

    @micropython.viper
    def _rgb(src: ptr8, dst: ptr8, n: int):
        """BGRA pixels to RGB over a white page."""
        i = 0
        while i < n:
            o = i * 4
            a = int(src[o + 3])
            w = 255 * (255 - a)
            d = i * 3
            dst[d] = (src[o + 2] * a + w) // 255
            dst[d + 1] = (src[o + 1] * a + w) // 255
            dst[d + 2] = (src[o] * a + w) // 255
            i += 1
except (ImportError, AttributeError, SyntaxError, NameError):
    _rgb = None


def _image(pdf, img, w, h):
    """The number of the image object."""
    data = bytes(img["data"])
    if data[:2] == b"\xff\xd8":                       # a JPEG goes in as it is
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                ph, pw, parts = data[i + 5] << 8 | data[i + 6], data[i + 7] << 8 | data[i + 8], data[i + 9]
                if parts not in (1, 3):
                    break
                return pdf.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s "
                                  "/BitsPerComponent 8 /Filter /DCTDecode"
                                  % (pw, ph, "DeviceRGB" if parts == 3 else "DeviceGray"), data)
            i += 2 + (data[i + 2] << 8 | data[i + 3])
    try:
        surf = load_picture(img)
        sw, sh = surf.get_size()
        if sw > w * 2.5 and _rgb:                     # enough for 180 dpi on paper
            surf = fonts.shrink(surf, w * 2.5, h * 2.5)
            sw, sh = surf.get_size()
        out = bytearray(sw * sh * 3)
        _rgb(surf._buf, out, sw * sh)
    except Exception:
        return None
    return pdf.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                      "/BitsPerComponent 8" % (sw, sh), bytes(out))


def save(pars, tables, title="Documento"):
    from pyos.printing import PDF, _info
    page = Page()
    segs, cells, count, _ = layout(pars, tables, page)
    pdf = PDF()
    pages_obj = pdf.reserve()
    names = ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Courier",
             "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique")
    font_ids = [pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % n)
                for n in names]
    sheets = [bytearray() for _ in range(count)]
    pictures, used = {}, [[] for _ in range(count)]
    height, step = page.h, page.step()

    def rect(sheet, x, y, w, h, color, stroke=False):
        sheets[sheet].extend(_color(color) + (b" RG 0.6 w " if stroke else b" rg ") +
                             b"%.2f %.2f %.2f %.2f re %s\n" % (x, height - y - h, w, h, b"S" if stroke else b"f"))

    for tid, r, c, x, y, w, h in cells:
        k = int(y // step)
        if r == 0 and tables.get(tid, {}).get("header"):
            rect(k, x, y - k * step, w, h, (232, 238, 248))
        rect(k, x, y - k * step, w, h, (168, 176, 190), True)

    for seg in segs:
        k = int(seg.y // step)
        par = pars[seg.p]
        lines = par["_l"][3]
        y = seg.y - k * step
        if par["style"] == "cita":
            rect(k, seg.x + 8, y, 2, seg.h, (190, 200, 216))
        for n in range(seg.first, seg.last):
            ln = lines[n]
            x0, base = seg.x + ln.x, y + ln.asc
            if par.get("image"):
                key = id(par["image"]["data"])
                if key not in pictures:
                    pictures[key] = (len(pictures) + 1, _image(pdf, par["image"], ln.w, ln.h))
                num, obj = pictures[key]
                if obj:
                    used[k].append((num, obj))
                    sheets[k].extend(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q\n"
                                     % (ln.w, ln.h, x0, height - y - ln.h, num))
                y += ln.h
                continue
            pieces = list(ln.frags)
            if n == seg.first and seg.label:
                m = resolved(par, runs_of(par)[0][1] if par["runs"] else PLAIN)
                w = fonts.measure(seg.label, "sans", m[1], m[3])
                pieces.insert(0, [-8 - w, 0, seg.label, PLAIN[:1] + (False,) * 3 + PLAIN[4:], w])
            for f in pieces:
                fam, bold, italic, size, color = resolved(par, f[3])
                x = x0 + f[0]
                if f[3][HL]:
                    rect(k, x, y, f[4], ln.h, f[3][HL])
                s = f[2].rstrip(" \t") or f[2][:1].replace("\t", " ")      # a lone space too: for copying the text
                if s:
                    index = (4 if fam == "mono" else 0) + (1 if bold else 0) + (2 if italic else 0)
                    real = len(s) * 0.6 * size if fam == "mono" else word.text_width(s, size, bold)
                    want = fonts.measure(s, fam, bold, size)
                    scale = max(60, min(140, 100 * want / real)) if real else 100
                    sheets[k].extend(b"BT /F%d %.2f Tf %s rg %.1f Tz %.2f %.2f Td "
                                     % (index + 1, size, _color(color), scale, x, height - base) +
                                     # the space after it does not show, but copying the text needs it
                                     _string(s + " " if len(s) < len(f[2]) else s) + b" Tj ET\n")
                if f[3][U] or f[3][LINK]:
                    rect(k, x, base + 1.5, f[4], max(0.6, size / 18), color)
                if f[3][S]:
                    rect(k, x, base - size * 0.28, f[4], max(0.6, size / 18), color)
            y += ln.h
    kids = []
    for k, content in enumerate(sheets):
        stream = pdf.stream("", bytes(content))
        res = "/Font << %s >>" % " ".join("/F%d %d 0 R" % (i + 1, n) for i, n in enumerate(font_ids))
        if used[k]:
            res += " /XObject << %s >>" % " ".join("/Im%d %d 0 R" % u for u in dict(used[k]).items())
        kids.append(pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R /Resources "
                            "<< %s >> >>" % (pages_obj, page.w, page.h, stream, res)))
    pdf.set(pages_obj, "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids)))
    root = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)
    return pdf.output(root, _info(pdf, title))
