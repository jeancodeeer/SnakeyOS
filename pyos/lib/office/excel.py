# Excel workbooks (.xlsx) and CSV for the Hoja, in and out of the engine of
# office/calc.py: several sheets, formulas, number formats, bold, italic,
# colours, alignment, column widths and frozen rows. Charts, merged cells
# and conditional formats are not kept.
from office import zipper
from office.calc import Book, Sheet, Err, col_name, parse_ref, tokens, moved, literal, show
from office.xml import escape, events

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
# our number formats -> (Excel's format id, its code when it is not built in)
NUM = {"int": (1, None), "dec": (2, None), "thousands": (4, None), "percent": (10, None),
       "money": (164, '#,##0.00\\ "€"'), "date": (14, None)}


def _rgb(color):
    return "FF%02X%02X%02X" % tuple(color[:3])


def _styles(used):
    """styles.xml for these formats (tuples of sorted items); xf 0 is plain."""
    fonts, fills, xfs = ['<font><sz val="11"/><name val="Calibri"/></font>'], [
        '<fill><patternFill patternType="none"/></fill>', '<fill><patternFill patternType="gray125"/></fill>'], [
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>']
    for key in used:
        f = dict(key)
        font = "<font>%s%s<sz val=\"11\"/>%s<name val=\"Calibri\"/></font>" % (
            "<b/>" if f.get("b") else "", "<i/>" if f.get("i") else "",
            '<color rgb="%s"/>' % _rgb(f["fg"]) if f.get("fg") else "")
        if font not in fonts:
            fonts.append(font)
        fill = 0
        if f.get("bg"):
            x = '<fill><patternFill patternType="solid"><fgColor rgb="%s"/></patternFill></fill>' % _rgb(f["bg"])
            if x not in fills:
                fills.append(x)
            fill = fills.index(x)
        al = {"l": "left", "c": "center", "r": "right"}.get(f.get("al"))
        xfs.append('<xf numFmtId="%d" fontId="%d" fillId="%d" borderId="0" xfId="0" applyNumberFormat="1" '
                   'applyFont="1" applyFill="1"%s' % (NUM.get(f.get("num"), (0, None))[0], fonts.index(font), fill,
                   ' applyAlignment="1"><alignment horizontal="%s"/></xf>' % al if al else "/>"))
    return (HEAD + '<styleSheet %s><numFmts count="1"><numFmt numFmtId="164" formatCode="%s"/></numFmts>'
            '<fonts count="%d">%s</fonts><fills count="%d">%s</fills><borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="%d">%s</cellXfs></styleSheet>' % (NS, escape(NUM["money"][1]), len(fonts),
                                                               "".join(fonts), len(fills), "".join(fills),
                                                               len(xfs), "".join(xfs)))


def to_excel_formula(raw):
    """Our '=suma(A1;A3)' as Excel stores it: 'SUM(A1,A3)'."""
    from office.calc import ALIASES
    toks = tokens(raw[1:])
    out = []
    for k, (kind, s) in enumerate(toks):
        if kind == "word" and k + 1 < len(toks) and toks[k + 1][1] == "(":
            s = ALIASES.get(s.upper(), s.upper())
        elif s == ";":
            s = ","
        elif s == "**":
            s = "^"
        out.append(s)
    return "".join(out)


def save(book):
    """The bytes of an .xlsx with every sheet."""
    used, files, sheets = [], {}, []
    for n, sh in enumerate(book.sheets):
        rows = {}
        for p in set(sh.cells) | set(sh.fmt):
            rows.setdefault(p[1], []).append(p[0])
        body = []
        for r in sorted(rows):
            out = []
            for c in sorted(rows[r]):
                raw, f = sh.cells.get((c, r), ""), sh.fmt.get((c, r))
                s = ""
                if f:
                    key = tuple(sorted(f.items()))
                    if key not in used:
                        used.append(key)
                    s = ' s="%d"' % (used.index(key) + 1)
                ref = '%s%d"%s' % (col_name(c), r + 1, s)
                if raw.startswith("="):
                    v = book.value(c, r, n)
                    fx = "<f>%s</f>" % escape(to_excel_formula(raw))
                    if isinstance(v, Err):
                        out.append('<c r="%s t="e">%s<v>%s</v></c>' % (ref, fx, "#VALUE!" if v == "#CIRC!" else v))
                    elif isinstance(v, bool):
                        out.append('<c r="%s t="b">%s<v>%d</v></c>' % (ref, fx, v))
                    elif isinstance(v, (int, float)):
                        out.append('<c r="%s>%s<v>%s</v></c>' % (ref, fx, repr(v)))
                    else:
                        out.append('<c r="%s t="str">%s<v>%s</v></c>' % (ref, fx, escape(v)))
                elif raw == "":
                    out.append('<c r="%s/>' % ref)
                elif not isinstance(literal(raw), str):
                    out.append('<c r="%s><v>%s</v></c>' % (ref, repr(literal(raw))))
                else:
                    out.append('<c r="%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, escape(raw)))
            body.append('<row r="%d"%s>%s</row>' % (r + 1, ' hidden="1"' if r in sh.hidden else "", "".join(out)))
        cols = "".join(['<col min="%d" max="%d" width="%.2f" customWidth="1"/>' % (c + 1, c + 1, w / 7)
                        for c, w in sorted(sh.widths.items())])
        pane = ""
        if sh.freeze:
            pane = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="%d" topLeftCell="A%d" '
                    'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' % (sh.freeze, sh.freeze + 1))
        files["xl/worksheets/sheet%d.xml" % (n + 1)] = HEAD + "<worksheet %s>%s%s<sheetData>%s</sheetData></worksheet>" % (
            NS, pane, "<cols>%s</cols>" % cols if cols else "", "".join(body))
        sheets.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(sh.name), n + 1, n + 1))
    count = len(book.sheets)
    rels = "".join(['<Relationship Id="rId%d" Type="%sworksheet" Target="worksheets/sheet%d.xml"/>' % (k, REL, k)
                    for k in range(1, count + 1)])
    rels += '<Relationship Id="rId%d" Type="%sstyles" Target="styles.xml"/>' % (count + 1, REL)
    types = "".join(['<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="%sworksheet+xml"/>' % (k, MIME)
                     for k in range(1, count + 1)])
    package = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
    all_files = {
        "[Content_Types].xml": HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="%ssheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="%sstyles+xml"/>%s</Types>' % (MIME, MIME, types),
        "_rels/.rels": HEAD + package % ('<Relationship Id="rId1" Type="%sofficeDocument" '
                                         'Target="xl/workbook.xml"/>' % REL),
        "xl/workbook.xml": HEAD + "<workbook %s %s><sheets>%s</sheets></workbook>" % (NS, RNS, "".join(sheets)),
        "xl/_rels/workbook.xml.rels": HEAD + package % rels,
        "xl/styles.xml": _styles(used),
    }
    all_files.update(files)
    return zipper.write(all_files)


# ---- reading ----

def _color(a):
    v = a.get("rgb")
    if v and len(v) == 8:
        return (int(v[2:4], 16), int(v[4:6], 16), int(v[6:8], 16))
    return None


def _num_kind(num_id, code):
    for kind, (n, _) in NUM.items():
        if n == num_id and code is None:
            return kind
    if num_id in (15, 16, 17, 22):
        return "date"
    if num_id == 3:
        return "thousands"
    if num_id == 9:
        return "percent"
    if code:
        low = code.lower()
        if "%" in low:
            return "percent"
        if "€" in low or "$" in low and "[$-" not in low:
            return "money"
        if "y" in low or "d" in low:
            return "date"
        if "#,##" in low:
            return "thousands"
        if "0.0" in low:
            return "dec"
    return None


def _read_styles(data):
    """The format dict of every xf, in order."""
    codes, fonts, fills, xfs = {}, [], [], []
    section = None
    for kind, name, a, _ in events(data or b""):
        if kind == "end":
            if name == section:
                section = None
            continue
        if kind != "start":
            continue
        if name in ("fonts", "fills", "cellXfs"):
            section = name
        elif name == "numFmt":
            codes[int(a.get("numFmtId", 0))] = a.get("formatCode", "")
        elif section == "fonts":
            if name == "font":
                fonts.append({})
            elif fonts and name in ("b", "i") and a.get("val", "1") not in ("0", "false"):
                fonts[-1][name] = True
            elif fonts and name == "color" and _color(a) not in (None, (0, 0, 0)):
                fonts[-1]["fg"] = _color(a)
        elif section == "fills":
            if name == "fill":
                fills.append({})
            elif fills and name == "fgColor" and _color(a):
                fills[-1]["bg"] = _color(a)
        elif section == "cellXfs":
            if name == "xf":
                f = {}
                k = int(a.get("fontId", 0))
                if k < len(fonts):
                    f.update(fonts[k])
                k = int(a.get("fillId", 0))
                if 1 < k < len(fills):
                    f.update(fills[k])
                num = int(a.get("numFmtId", 0))
                num = _num_kind(num, codes.get(num))
                if num:
                    f["num"] = num
                xfs.append(f)
            elif name == "alignment" and xfs:
                al = {"left": "l", "center": "c", "right": "r"}.get(a.get("horizontal"))
                if al:
                    xfs[-1]["al"] = al
    return xfs


def _read_sheet(data, sh, shared, xfs):
    ref = kind_attr = style = None
    value = formula = inside = None
    masters, si = {}, None
    for kind, name, a, text in events(data):
        if kind == "start":
            if name == "c":
                ref, kind_attr, style = a.get("r"), a.get("t", "n"), a.get("s")
                value = formula = None
                si = None
            elif name == "f":
                inside, formula = "f", ""
                if a.get("t") == "shared":
                    si = a.get("si")
            elif name in ("v", "t"):
                inside, value = name, value or ""
            elif name == "col" and a.get("customWidth") in ("1", "true"):
                for c in range(int(a["min"]) - 1, min(int(a["max"]), 200)):
                    sh.widths[c] = max(24, min(500, int(float(a.get("width", 10)) * 7)))
            elif name == "pane" and a.get("state") == "frozen":
                sh.freeze = min(20, int(float(a.get("ySplit", "0"))))
            elif name == "row" and a.get("hidden") in ("1", "true"):
                sh.hidden.add(int(a.get("r", "1")) - 1)
        elif kind == "end":
            if name in ("v", "f", "t"):
                inside = None
            elif name == "c" and ref:
                p = parse_ref(ref)[:2]
                if si is not None:                      # Excel writes a filled formula only once
                    if formula:
                        masters[si] = (formula, p)
                    elif si in masters:
                        first, at = masters[si]
                        formula = moved(first, p[0] - at[0], p[1] - at[1])
                if formula:
                    sh.cells[p] = "=" + formula.replace("_xlfn.", "")
                elif value is not None:
                    if kind_attr == "s":
                        i = int(value)
                        sh.cells[p] = shared[i] if i < len(shared) else ""
                    elif kind_attr == "b":
                        sh.cells[p] = "VERDADERO" if value == "1" else "FALSO"
                    elif value:
                        sh.cells[p] = value
                if style and int(style) < len(xfs) and xfs[int(style)]:
                    sh.fmt[p] = xfs[int(style)]
                ref = None
        elif kind == "text" and inside:
            if inside == "f":
                formula += text
            else:
                value = (value or "") + text


def load(data):
    """A Book from the bytes of an .xlsx."""
    files = zipper.read(data)
    shared = []
    cur, inside = None, False
    for kind, name, attrs, text in events(files.get("xl/sharedStrings.xml", b"")):
        if kind == "start" and name == "si":
            cur = ""
        elif kind == "start" and name == "t":
            inside = True
        elif kind == "end" and name == "t":
            inside = False
        elif kind == "end" and name == "si":
            shared.append(cur)
        elif kind == "text" and inside and cur is not None:
            cur += text
    xfs = _read_styles(files.get("xl/styles.xml"))
    targets = {}
    for kind, name, a, _ in events(files.get("xl/_rels/workbook.xml.rels", b"")):
        if kind == "start" and name == "Relationship":
            t = a.get("Target", "")
            targets[a.get("Id")] = t.lstrip("/") if t.startswith("/") else "xl/" + t
    sheets = []
    for kind, name, a, _ in events(files.get("xl/workbook.xml", b"")):
        if kind == "start" and name == "sheet":
            part = targets.get(a.get("r:id"))
            if part in files:
                sh = Sheet(a.get("name", "Hoja%d" % (len(sheets) + 1)))
                _read_sheet(files[part], sh, shared, xfs)
                sheets.append(sh)
    if not sheets:
        raise ValueError("el libro no tiene hojas")
    return Book(sheets)


# ---- CSV (one sheet) ----

def to_csv(book, sheet=0, sep=","):
    sh = book.sheets[sheet]
    cols, rows = sh.used()
    lines = []
    for r in range(rows):
        row = []
        for c in range(cols):
            raw = sh.cells.get((c, r), "")
            s = show(book.value(c, r, sheet)) if raw.startswith("=") else raw
            if sep in s or '"' in s or "\n" in s:
                s = '"' + s.replace('"', '""') + '"'
            row.append(s)
        lines.append(sep.join(row))
    return "\r\n".join(lines) + "\r\n" if lines else ""


def from_csv(text, sep=None):
    """A Book from CSV; ';' and tab are guessed too, quoted fields may span lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if sep is None:
        first = text.split("\n", 1)[0]
        sep = max((",", ";", "\t"), key=first.count)
    sh = Sheet()
    c = r = 0
    i, n = 0, len(text)
    while i < n:
        if text[i] == '"':
            out = []
            i += 1
            while i < n:
                j = text.find('"', i)
                if j < 0:
                    j = n
                out.append(text[i:j])
                i = j + 1
                if text[i:i + 1] == '"':
                    out.append('"')
                    i += 1
                else:
                    break
            field = "".join(out)
        else:
            field = ""
        j = i
        while j < n and text[j] != sep and text[j] != "\n":
            j += 1
        field += text[i:j]
        if field:
            sh.cells[(c, r)] = field
        if j < n and text[j] == sep:
            c += 1
        else:
            c, r = 0, r + 1
        i = j + 1
    return Book([sh])


def to_pdf(book, sheet=0, title="Hoja"):
    """The sheet as a table (values as shown), on as many pages as it needs."""
    from pyos.printing import PDF, _info
    from office import word, pdfout
    sh = book.sheets[sheet]
    cols, rows = sh.used()
    cols, rows = max(cols, 1), [r for r in range(max(rows, 1)) if r not in sh.hidden]
    widths = [sh.widths.get(c, 96) * 0.7 for c in range(cols)]
    wide = sum(widths) > 515
    pw, ph = (842, 595) if wide else (595, 842)
    groups, group, w = [], [], 0                     # columns that fit on one page
    for c in range(cols):
        if group and w + widths[c] > pw - 80:
            groups.append(group)
            group, w = [], 0
        group.append(c)
        w += widths[c]
    groups.append(group)
    pdf = PDF()
    pages_obj = pdf.reserve()
    ids = [pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % n)
           for n in ("Helvetica", "Helvetica-Bold")]
    kids, rh = [], 16
    per_page = (ph - 80) // rh
    for group in groups:
        for first in range(0, len(rows), per_page):
            out = bytearray(b"0.5 w\n")
            y = ph - 40
            for r in rows[first:first + per_page]:
                x = 40
                for c in group:
                    f = sh.fmt.get((c, r)) or {}
                    cw = widths[c]
                    if f.get("bg"):
                        out += b"%s rg %.1f %.1f %.1f %d re f\n" % (pdfout._color(f["bg"]), x, y - rh, cw, rh)
                    out += b"0.75 G %.1f %.1f %.1f %d re S\n" % (x, y - rh, cw, rh)
                    v = book.value(c, r, sheet)
                    s = show(v, f) if v != "" else ""
                    bold = bool(f.get("b"))
                    while s and word.text_width(s, 9, bold) > cw - 6:
                        s = s[:-1]
                    if s:
                        al = f.get("al") or ("r" if isinstance(v, (int, float)) else "l")
                        tw = word.text_width(s, 9, bold)
                        tx = x + (3 if al == "l" else cw - tw - 3 if al == "r" else (cw - tw) / 2)
                        out += (b"BT /F%d 9 Tf %s rg %.1f %.1f Td " % (2 if bold else 1,
                                pdfout._color(f.get("fg") or (0, 0, 0)), tx, y - rh + 4) +
                                pdfout._string(s) + b" Tj ET\n")
                    x += cw
                y -= rh
            stream = pdf.stream("", bytes(out))
            kids.append(pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R /Resources "
                                "<< /Font << /F1 %d 0 R /F2 %d 0 R >> >> >>" % (pages_obj, pw, ph, stream,
                                                                                ids[0], ids[1])))
    pdf.set(pages_obj, "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids)))
    root = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)
    return pdf.output(root, _info(pdf, title))
