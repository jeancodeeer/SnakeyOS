# Rich Word documents (.docx) for the Escritor: the paragraphs and tables of
# office/richtext.py, written as Word writes them and read back from files
# made by Word, LibreOffice or python-docx.
#
#   data = docx.save(pars, tables, title)
#   pars, tables = docx.load(data)
#
# Not kept: headers and footers, footnotes, floating frames, comments, tracked
# changes, merged cells (each is read as a normal cell), tables inside tables.
from office import zipper, word
from office.xml import escape, events
from office.richtext import (new_par, runs_of, join_runs, resolved, PLAIN, STYLES, STYLE_ORDER,
                             B, I, U, S, SIZE, COLOR, HL, FAM, LINK)

EMU = 12700                                    # EMUs in a point
BODY = 451                                     # points between the margins of the A4 page
WORD_ID = {"normal": "Normal", "titulo": "Title", "subtitulo": "Subtitle", "h1": "Heading1", "h2": "Heading2",
           "h3": "Heading3", "cita": "Quote", "codigo": "Code"}
WORD_NAME = {"normal": "Normal", "titulo": "Title", "subtitulo": "Subtitle", "h1": "heading 1", "h2": "heading 2",
             "h3": "heading 3", "cita": "Quote", "codigo": "Code"}
FONTS = {"sans": "Calibri", "mono": "Courier New"}
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp",
        "webp": "image/webp"}


def _styles():
    out = [HEAD, '<w:styles %s><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
           'w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="es-ES"/></w:rPr></w:rPrDefault></w:docDefaults>' % NS]
    for key in STYLE_ORDER:
        _, size, bold, italic, color, before, after, family = STYLES[key]
        level = {"h1": 0, "h2": 1, "h3": 2}.get(key)
        out.append('<w:style w:type="paragraph" w:styleId="%s"%s><w:name w:val="%s"/>%s<w:qFormat/>'
                   '<w:pPr><w:spacing w:before="%d" w:after="%d"/>%s</w:pPr><w:rPr>%s%s%s<w:color w:val="%s"/>'
                   '<w:sz w:val="%d"/></w:rPr></w:style>' % (
                       WORD_ID[key], ' w:default="1"' if key == "normal" else "", WORD_NAME[key],
                       "" if key == "normal" else '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/>',
                       before * 20, after * 20,
                       "" if level is None else '<w:keepNext/><w:outlineLvl w:val="%d"/>' % level,
                       '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New"/>' if family == "mono" else "",
                       "<w:b/>" if bold else "", "<w:i/>" if italic else "", word._hex(color), int(size * 2)))
    out.append('<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/></w:style></w:styles>')
    return "".join(out)


def _numbering():
    out = [HEAD, "<w:numbering %s>" % NS]
    for num, kind in ((1, "bullet"), (2, "number")):
        out.append('<w:abstractNum w:abstractNumId="%d">' % num)
        for lv in range(6):
            if kind == "bullet":
                fmt, text = "bullet", "\u2022\u2013\u00b7"[lv % 3]
            else:
                fmt, text = ("lowerLetter", "%%%d)" % (lv + 1)) if lv % 3 == 1 else ("decimal", "%%%d." % (lv + 1))
            out.append('<w:lvl w:ilvl="%d"><w:start w:val="1"/><w:numFmt w:val="%s"/><w:lvlText w:val="%s"/>'
                       '<w:pPr><w:ind w:left="%d" w:hanging="360"/></w:pPr></w:lvl>' % (lv, fmt, text, 480 * (lv + 1)))
        out.append("</w:abstractNum>")
    out.append('<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
               '<w:num w:numId="2"><w:abstractNumId w:val="2"/></w:num></w:numbering>')
    return "".join(out)


def _run(text, f):
    r = ""
    if f[FAM]:
        r += '<w:rFonts w:ascii="%s" w:hAnsi="%s"/>' % (FONTS[f[FAM]], FONTS[f[FAM]])
    if f[B]:
        r += "<w:b/>"
    if f[I]:
        r += "<w:i/>"
    if f[S]:
        r += "<w:strike/>"
    if f[COLOR]:
        r += '<w:color w:val="%s"/>' % word._hex(f[COLOR])
    if f[SIZE]:
        r += '<w:sz w:val="%d"/>' % int(f[SIZE] * 2)
    if f[U]:
        r += '<w:u w:val="single"/>'
    if f[HL]:
        r += '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % word._hex(f[HL])
    body, piece = "", ""
    for ch in text + "\0":
        if ch in "\n\t\0":
            if piece:
                body += '<w:t xml:space="preserve">%s</w:t>' % escape(piece)
            piece = ""
            body += {"\n": "<w:br/>", "\t": "<w:tab/>", "\0": ""}[ch]
        elif ch >= " ":
            piece += ch
    return "<w:r>%s%s</w:r>" % ("<w:rPr>%s</w:rPr>" % r if r else "", body)


def _drawing(rid, n, w, h):
    cx, cy = int(w * EMU), int(h * EMU)
    return ('<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/>'
            '<wp:docPr id="%d" name="Imagen %d"/><a:graphic><a:graphicData '
            'uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr '
            'id="%d" name="Imagen %d"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="%s"/><a:stretch>'
            '<a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/>'
            '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData>'
            '</a:graphic></wp:inline></w:drawing></w:r>' % (cx, cy, n, n, n, n, rid, cx, cy))


def save(pars, tables, title="Documento"):
    rels = [("rId1", "styles", "styles.xml", ""), ("rId2", "numbering", "numbering.xml", "")]
    media, exts = {}, {}

    def paragraph(p):
        ppr = '<w:pStyle w:val="%s"/>' % WORD_ID.get(p["style"], "Normal")
        if p.get("break"):
            ppr += "<w:pageBreakBefore/>"
        if p["list"]:
            ppr += '<w:numPr><w:ilvl w:val="%d"/><w:numId w:val="%d"/></w:numPr>' % (
                p["level"], 1 if p["list"] == "bullet" else 2)
        elif p["level"]:
            ppr += '<w:ind w:left="%d"/>' % (480 * p["level"])
        if p["align"] != "left":
            ppr += '<w:jc w:val="%s"/>' % ("both" if p["align"] == "justify" else p["align"])
        body = ""
        img = p.get("image")
        if img:
            n = len(media) + 1
            ext = img.get("ext", "png")
            name = "image%d.%s" % (n, ext)
            media["word/media/" + name] = bytes(img["data"])
            exts[ext] = MIME.get(ext, "image/png")
            rid = "rId%d" % (len(rels) + 1)
            rels.append((rid, "image", "media/" + name, ""))
            k = min(1.0, BODY / max(1, img["w"]))
            body = _drawing(rid, n, img["w"] * k, img["h"] * k)
        else:
            at = 0
            for n, f in runs_of(p):
                run = _run(p["text"][at:at + n], f)
                at += n
                if f[LINK]:
                    rid = "rId%d" % (len(rels) + 1)
                    rels.append((rid, "hyperlink", f[LINK], ' TargetMode="External"'))
                    run = '<w:hyperlink r:id="%s">%s</w:hyperlink>' % (rid, run)
                body += run
        return "<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (ppr, body)

    out, i, n = [], 0, len(pars)
    while i < n:
        cell = pars[i]["cell"]
        if not cell:
            out.append(paragraph(pars[i]))
            i += 1
            continue
        tid = cell[0]
        table = tables.get(tid) or {"cols": [1]}
        total = sum(table["cols"])
        widths = [int(BODY * 20 * c / total) for c in table["cols"]]
        grid = {}
        while i < n and pars[i]["cell"] and pars[i]["cell"][0] == tid:
            _, r, c = pars[i]["cell"]
            grid.setdefault(r, {}).setdefault(c, []).append(paragraph(pars[i]))
            i += 1
        sides = "".join(['<w:%s w:val="single" w:sz="4" w:color="A8B0BE"/>' % s
                         for s in ("top", "left", "bottom", "right", "insideH", "insideV")])
        t = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/><w:tblBorders>%s'
             '</w:tblBorders></w:tblPr><w:tblGrid>%s</w:tblGrid>'
             % (sides, "".join(['<w:gridCol w:w="%d"/>' % w for w in widths]))]
        for r in sorted(grid):
            head = r == 0 and table.get("header")
            t.append("<w:tr>%s" % ("<w:trPr><w:tblHeader/></w:trPr>" if head else ""))
            for c, w in enumerate(widths):
                t.append('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>' % (
                    w, '<w:shd w:val="clear" w:color="auto" w:fill="E8EEF8"/>' if head else "",
                    "".join(grid[r].get(c, [])) or "<w:p/>"))
            t.append("</w:tr>")
        t.append("</w:tbl>")
        out.append("".join(t))
        if i >= n or pars[i]["cell"]:                  # Word wants a paragraph between and after tables
            out.append("<w:p/>")
    document = (HEAD + '<w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" '
                'w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>' % (NS, "".join(out)))
    types = [HEAD, '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>']
    for ext, mime in exts.items():
        types.append('<Default Extension="%s" ContentType="%s"/>' % (ext, mime))
    main = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    for part, kind in (("document", "document.main"), ("styles", "styles"), ("numbering", "numbering")):
        types.append('<Override PartName="/word/%s.xml" ContentType="%s%s+xml"/>' % (part, main, kind))
    types.append('<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.'
                 'core-properties+xml"/></Types>')
    doc_rels = HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s' \
        '</Relationships>' % "".join(['<Relationship Id="%s" Type="%s%s" Target="%s"%s/>' % (
            rid, REL, kind, escape(target), extra) for rid, kind, target, extra in rels])
    files = {"[Content_Types].xml": "".join(types), "_rels/.rels": word.ROOT_RELS.replace(
        '\n<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        'extended-properties" Target="docProps/app.xml"/>', ""),
        "word/document.xml": document, "word/_rels/document.xml.rels": doc_rels, "word/styles.xml": _styles(),
        "word/numbering.xml": _numbering(), "docProps/core.xml": word._core(title)}
    files.update(media)
    return zipper.write(files)


# ---- reading ----

def _on(attrs):
    return attrs.get("w:val", "1") not in ("0", "false", "none")


def _rgb(v):
    if len(v) != 6 or v == "auto":
        return None
    try:
        return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))
    except ValueError:
        return None


def _style_key(name):
    n = name.lower().replace(" ", "")
    for key in STYLE_ORDER:
        if n == WORD_NAME[key].lower().replace(" ", "") or n == WORD_ID[key].lower():
            return key
    if n.startswith("heading") or n.startswith("t\u00edtulo") and n[-1:].isdigit():
        return "h3"
    return {"t\u00edtulo": "titulo", "intensequote": "cita"}.get(n, "normal")


def _read_styles(data):
    """{style id: (our style, list kind, level)}"""
    out, sid, name, num = {}, None, "", None
    for kind, tag, a, _ in events(data or b""):
        if kind == "start":
            if tag == "w:style":
                sid, name, num = a.get("w:styleId"), "", None
            elif tag == "w:name":
                name = a.get("w:val", "")
        elif kind == "end" and tag == "w:style" and sid:
            low = name.lower()
            lst = "bullet" if low.startswith("list bullet") else "number" if low.startswith("list number") else None
            level = int(low[-1]) - 1 if lst and low[-1].isdigit() else 0
            out[sid] = (_style_key(name or sid), lst, level)
            sid = None
    return out


def _read_numbering(data):
    """{numId: {level: "bullet" | "number"}}"""
    kinds, nums, cur, lvl, num = {}, {}, None, 0, None
    for kind, tag, a, _ in events(data or b""):
        if kind != "start":
            continue
        if tag == "w:abstractNum":
            cur = a.get("w:abstractNumId")
            kinds[cur] = {}
        elif tag == "w:lvl":
            lvl = int(a.get("w:ilvl", "0"))
        elif tag == "w:numFmt" and cur is not None:
            kinds[cur][lvl] = "bullet" if a.get("w:val") == "bullet" else "number"
        elif tag == "w:num":
            num = a.get("w:numId")
        elif tag == "w:abstractNumId" and num is not None:
            nums[num] = a.get("w:val")
    return {n: kinds.get(v, {}) for n, v in nums.items()}


def _read_rels(data):
    return {a.get("Id"): a.get("Target", "") for kind, tag, a, _ in events(data or b"")
            if kind == "start" and tag == "Relationship"}


def load(data):
    """(paragraphs, tables) of a .docx."""
    files = zipper.read(data)
    doc = files.get("word/document.xml")
    if doc is None:
        raise ValueError("no es un documento de Word")
    styles = _read_styles(files.get("word/styles.xml"))
    numbering = _read_numbering(files.get("word/numbering.xml"))
    rels = _read_rels(files.get("word/_rels/document.xml.rels"))
    pars, tables = [], {}
    par = fmt = link = None
    runs, depth, row, col, tid = [], 0, -1, -1, 0
    in_t = in_rpr = in_ppr = in_del = False
    size_px = None
    images = []
    for kind, tag, a, text in events(doc):
        if kind == "start":
            if tag == "w:tbl":
                depth += 1
                if depth == 1:
                    tid += 1
                    row = -1
                    tables[tid] = {"cols": [], "header": False}
            elif tag == "w:gridCol" and depth == 1:
                tables[tid]["cols"].append(int(float(a.get("w:w", "1000"))) or 1000)
            elif tag == "w:tr" and depth == 1:
                row, col = row + 1, -1
            elif tag == "w:tblHeader" and depth == 1 and row == 0:
                tables[tid]["header"] = True
            elif tag == "w:tc" and depth == 1:
                col += 1
            elif tag == "w:p":
                par = new_par()
                runs, images = [], []
                if depth:
                    par["cell"] = (tid, row, max(0, col))
            elif par is None:
                continue
            elif tag == "w:pPr":
                in_ppr = True
            elif tag == "w:pStyle":
                key, lst, level = styles.get(a.get("w:val")) or (_style_key(a.get("w:val", "")), None, 0)
                par["style"], par["list"], par["level"] = key, lst or par["list"], level or par["level"]
            elif tag == "w:jc":
                v = a.get("w:val", "left")
                v = {"both": "justify", "start": "left", "end": "right"}.get(v, v)
                par["align"] = v if v in ("left", "center", "right", "justify") else "left"
            elif tag == "w:pageBreakBefore":
                par["break"] = _on(a)
            elif tag == "w:ilvl":
                par["level"] = min(5, int(a.get("w:val", "0")))
            elif tag == "w:numId":
                levels = numbering.get(a.get("w:val")) or {}
                par["list"] = levels.get(par["level"], levels.get(0))
            elif tag == "w:hyperlink":
                link = rels.get(a.get("r:id"))
            elif tag == "w:del":
                in_del = True
            elif tag == "w:r":
                fmt = list(PLAIN)
                fmt[LINK] = link
            elif tag == "w:rPr" and not in_ppr:
                in_rpr = True
            elif in_rpr and fmt is not None:
                if tag == "w:b":
                    fmt[B] = _on(a)
                elif tag == "w:i":
                    fmt[I] = _on(a)
                elif tag == "w:u":
                    fmt[U] = _on(a)
                elif tag in ("w:strike", "w:dstrike"):
                    fmt[S] = _on(a)
                elif tag == "w:color":
                    fmt[COLOR] = _rgb(a.get("w:val", ""))
                elif tag == "w:sz":
                    fmt[SIZE] = max(4, int(float(a.get("w:val", "22")) / 2))
                elif tag == "w:shd":
                    fmt[HL] = _rgb(a.get("w:fill", ""))
                elif tag == "w:highlight":
                    fmt[HL] = {"yellow": (255, 242, 80), "green": (120, 240, 120), "cyan": (120, 236, 244),
                               "magenta": (250, 150, 240), "red": (255, 120, 120), "blue": (130, 160, 255),
                               "lightGray": (214, 216, 222)}.get(a.get("w:val"))
                elif tag == "w:rFonts":
                    face = a.get("w:ascii", "").lower()
                    if "courier" in face or "mono" in face or "consol" in face:
                        fmt[FAM] = "mono"
            elif tag == "w:t":
                in_t = True
            elif tag in ("w:tab", "w:br", "w:cr") and fmt is not None and not in_ppr:
                if a.get("w:type") == "page":
                    par["break"] = True
                else:
                    runs.append(("\t" if tag == "w:tab" else "\n", tuple(fmt)))
            elif tag == "wp:extent":
                size_px = (int(a.get("cx", "0")) / EMU, int(a.get("cy", "0")) / EMU)
            elif tag == "a:blip":
                target = rels.get(a.get("r:embed"), "")
                blob = files.get(target.lstrip("/") if target.startswith("/") else "word/" + target)
                if blob and size_px:
                    images.append({"data": bytes(blob), "ext": target.rsplit(".", 1)[-1].lower(),
                                   "w": size_px[0], "h": size_px[1]})
        elif kind == "end":
            if tag == "w:t":
                in_t = False
            elif tag == "w:rPr":
                in_rpr = False
            elif tag == "w:pPr":
                in_ppr = False
            elif tag == "w:r":
                fmt = None
            elif tag == "w:hyperlink":
                link = None
            elif tag == "w:del":
                in_del = False
            elif tag == "w:tbl":
                depth -= 1
                if not depth:
                    _finish_table(pars, tables, tid)
            elif tag == "w:p" and par is not None:
                # what the style already says is not a format of its own
                st = STYLES[par["style"]]
                out = []
                for piece, f in runs:
                    f = list(f)
                    if f[SIZE] and f[SIZE] == int(st[1]):
                        f[SIZE] = None
                    if f[COLOR] in (st[4], (0, 0, 0)):
                        f[COLOR] = None
                    par["text"] += piece
                    out.append((len(piece), tuple(f)))
                par["runs"] = join_runs(out)
                for k, img in enumerate(images):       # a picture has a paragraph of its own
                    if k == 0 and not par["text"]:
                        par["image"] = img
                    else:
                        pars.append(new_par(image=img, align=par["align"], cell=par["cell"]))
                pars.append(par)
                par = None
        elif kind == "text" and in_t and not in_del and par is not None and fmt is not None:
            runs.append((text, tuple(fmt)))
    if not pars or pars[-1]["cell"]:
        pars.append(new_par())
    return pars, tables


def _finish_table(pars, tables, tid):
    """Every cell of the table has a paragraph, in row and column order."""
    mine = [p for p in pars if p["cell"] and p["cell"][0] == tid]
    if not mine:
        del tables[tid]
        return
    start = len(pars) - len(mine)
    table = tables[tid]
    ncols = max(len(table["cols"]), max([p["cell"][2] for p in mine]) + 1)
    table["cols"] += [1000] * (ncols - len(table["cols"]))
    grid = {}
    for p in mine:
        grid.setdefault(p["cell"][1:], []).append(p)
    full = []
    for r in range(max([p["cell"][1] for p in mine]) + 1):
        for c in range(ncols):
            full += grid.get((r, c)) or [new_par(cell=(tid, r, c))]
    pars[start:] = full
