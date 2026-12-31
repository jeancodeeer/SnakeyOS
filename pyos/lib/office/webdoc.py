# The Escritor's documents as web pages (.html) and as plain text (.txt).
import binascii
from office.xml import escape
from office.richtext import new_par, runs_of, join_runs, PLAIN, B, I, U, S, SIZE, COLOR, HL, FAM, LINK

TAGS = {"normal": "p", "titulo": "h1", "subtitulo": "p", "h1": "h2", "h2": "h3", "h3": "h4",
        "cita": "blockquote", "codigo": "pre"}
MIME = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg", "gif": "gif", "bmp": "bmp", "webp": "webp"}


def _runs(p):
    out, at = "", 0
    for n, f in runs_of(p):
        s = escape(p["text"][at:at + n]).replace("\n", "<br>")
        at += n
        css = ""
        if f[COLOR]:
            css += "color:#%02x%02x%02x;" % f[COLOR]
        if f[HL]:
            css += "background-color:#%02x%02x%02x;" % f[HL]
        if f[SIZE]:
            css += "font-size:%dpt;" % f[SIZE]
        if f[FAM] == "mono":
            css += "font-family:monospace;"
        if css:
            s = '<span style="%s">%s</span>' % (css, s)
        for flag, tag in ((f[B], "b"), (f[I], "i"), (f[U], "u"), (f[S], "s")):
            if flag:
                s = "<%s>%s</%s>" % (tag, s, tag)
        if f[LINK]:
            s = '<a href="%s">%s</a>' % (escape(f[LINK]), s)
        out += s
    return out


def _block(p):
    if p.get("image"):
        img = p["image"]
        data = binascii.b2a_base64(bytes(img["data"])).decode().replace("\n", "")
        return '<p style="text-align:%s"><img src="data:image/%s;base64,%s" width="%d" height="%d"></p>' % (
            p["align"], MIME.get(img.get("ext"), "png"), data, img["w"] * 4 / 3, img["h"] * 4 / 3)
    tag = "li" if p["list"] else TAGS.get(p["style"], "p")
    attrs = ' class="subtitulo"' if p["style"] == "subtitulo" else ""
    if p["align"] != "left":
        attrs += ' style="text-align:%s"' % p["align"]
    return "<%s%s>%s</%s>" % (tag, attrs, _runs(p) or "<br>", tag)


def to_html(pars, tables, title="Documento"):
    out = ['<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8"><title>%s</title>\n<style>body{font-family:'
           'Calibri,Helvetica,sans-serif;max-width:45em;margin:2em auto;padding:0 1em}table{border-collapse:collapse;'
           'width:100%%}td,th{border:1px solid #a8b0be;padding:4px 8px}.subtitulo{color:#606878;font-size:15pt}'
           '</style></head><body>' % escape(title)]
    stack = []                      # open lists
    i, n = 0, len(pars)

    def lists(depth, kind):
        while len(stack) > depth or (len(stack) == depth and depth and stack[-1] != kind):
            out.append("</%s>" % stack.pop())
        while len(stack) < depth:
            stack.append(kind)
            out.append("<%s>" % kind)

    while i < n:
        p = pars[i]
        if p["cell"]:
            lists(0, None)
            tid = p["cell"][0]
            out.append("<table>")
            row = cell = None
            while i < n and pars[i]["cell"] and pars[i]["cell"][0] == tid:
                p = pars[i]
                _, r, c = p["cell"]
                tag = "th" if r == 0 and tables.get(tid, {}).get("header") else "td"
                if (r, c) != cell:
                    if cell is not None:
                        out.append("</%s>" % ("th" if cell[0] == 0 and tables.get(tid, {}).get("header") else "td"))
                    if r != row:
                        out.append("</tr><tr>" if row is not None else "<tr>")
                        row = r
                    out.append("<%s>" % tag)
                    cell = (r, c)
                out.append(_block(p) if p["list"] or p.get("image") else _runs(p))
                i += 1
            out.append("</%s></tr></table>" % ("th" if cell[0] == 0 and tables.get(tid, {}).get("header") else "td"))
            continue
        if p["list"]:
            lists(p["level"] + 1, "ul" if p["list"] == "bullet" else "ol")
        else:
            lists(0, None)
        out.append(_block(p))
        i += 1
    lists(0, None)
    return "\n".join(out) + "\n</body></html>\n"


def _css(node):
    out = {}
    for part in (node.get("style") or "").split(";"):
        k, _, v = part.partition(":")
        if v:
            out[k.strip().lower()] = v.strip()
    return out


def _colour(v):
    if v and v.startswith("#") and len(v) == 7:
        try:
            return (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))
        except ValueError:
            pass
    return None


def from_html(text):
    """(paragraphs, tables). Pictures are read only from data: addresses."""
    from browser import html
    pars, tables = [], {}
    inline = {"b": B, "strong": B, "i": I, "em": I, "u": U, "s": S, "strike": S, "del": S}
    styles = {"h1": "titulo", "h2": "h1", "h3": "h2", "h4": "h3", "h5": "h3", "h6": "h3", "blockquote": "cita",
              "pre": "codigo", "p": "normal", "div": "normal", "li": "normal"}
    state = {"par": None, "cell": None, "tid": 0}

    def open_par(**kw):
        state["par"] = new_par(cell=state["cell"], **kw)
        state["runs"] = []
        pars.append(state["par"])

    def close_par():
        p = state["par"]
        if p is not None:
            runs = state["runs"]
            if runs and p["style"] != "codigo" and p["text"].endswith(" "):
                p["text"] = p["text"][:-1]
                runs[-1] = (runs[-1][0] - 1, runs[-1][1])
            p["runs"] = join_runs(runs)
        state["par"] = None

    def add(s, f, pre):
        if not pre:
            words = " ".join(s.split())
            if s[:1].isspace():
                words = " " + words
            if s[-1:].isspace() and words.strip():
                words += " "
            s = words
            p = state["par"]
            if p is None or not p["text"] or p["text"].endswith((" ", "\n")):
                s = s.lstrip(" ")
        if not s:
            return
        if state["par"] is None:
            open_par()
        state["par"]["text"] += s
        state["runs"].append((len(s), tuple(f)))

    def walk(node, f, lst, level, pre, align):
        if node.tag is None:
            return add(node.text, f, pre)
        tag = node.tag
        if tag in ("head", "script", "style", "title"):
            return
        css = _css(node)
        align = css.get("text-align", align)
        align = align if align in ("left", "center", "right", "justify") else "left"
        f = list(f)
        if tag in inline:
            f[inline[tag]] = True
        if css.get("font-weight") == "bold":
            f[B] = True
        if _colour(css.get("color")):
            f[COLOR] = _colour(css.get("color"))
        if _colour(css.get("background-color")):
            f[HL] = _colour(css.get("background-color"))
        if css.get("font-size", "").endswith("pt"):
            try:
                f[SIZE] = int(float(css["font-size"][:-2]))
            except ValueError:
                pass
        if "monospace" in css.get("font-family", "") or tag == "code":
            f[FAM] = "mono"
        if tag == "a" and node.get("href"):
            f[LINK] = node.get("href")
        if tag == "br":
            if state["par"] is not None and state["par"]["text"]:
                add("\n", f, True)
            return
        if tag == "img":
            src = node.get("src") or ""
            if src.startswith("data:image/") and ";base64," in src:
                data = binascii.a2b_base64(src.split(",", 1)[1])
                ext = src[11:src.find(";")].replace("jpeg", "jpg")
                try:
                    w, h = float(node.get("width")) * 0.75, float(node.get("height")) * 0.75
                except (TypeError, ValueError):
                    w, h = 240, 180
                close_par()
                open_par(align=align, image={"data": data, "ext": ext, "w": w, "h": h})
                close_par()
            return
        if tag == "table":
            close_par()
            _table(node, f, align)
            return
        if tag in ("ul", "ol"):
            close_par()
            for child in node.children:
                if child.tag:
                    walk(child, f, "bullet" if tag == "ul" else "number", 0 if lst is None else level + 1, pre, align)
            close_par()
            return
        block = tag in styles
        if block:
            close_par()
            style = "subtitulo" if "subtitulo" in node.classes() else styles[tag]
            open_par(style=style, align=align, list=lst if tag == "li" else None,
                     level=min(5, level) if tag == "li" else 0)
        for child in node.children:
            walk(child, f, lst, level, pre or tag == "pre", align)
        if block:
            close_par()

    def _table(node, f, align):
        rows = [r for r in node.iter("tr")]
        cells = [[c for c in r.children if c.tag in ("td", "th")] for r in rows]
        ncols = max([len(r) for r in cells] or [0])
        if not ncols or state["cell"]:
            return
        state["tid"] += 1
        tid = state["tid"]
        tables[tid] = {"cols": [1] * ncols, "header": any(c.tag == "th" for c in cells[0])}
        for r, row in enumerate([r for r in cells if r]):
            for c in range(ncols):
                state["cell"] = (tid, r, c)
                before = len(pars)
                if c < len(row):
                    for child in row[c].children:
                        walk(child, f, None, 0, False, _css(row[c]).get("text-align", "left"))
                close_par()
                if len(pars) == before:
                    open_par()
                    close_par()
        state["cell"] = None

    walk(html.parse(text), PLAIN, None, 0, False, "left")
    close_par()
    if not pars or pars[-1]["cell"]:
        pars.append(new_par())
    return pars, tables


def to_text(pars, tables):
    out = []
    prev = None
    for p in pars:
        s = p["text"]
        if p["list"]:
            s = "    " * p["level"] + ("- " if p["list"] == "bullet" else "1. ") + s
        cell = p["cell"]
        if cell and prev and prev[:2] == cell[:2]:
            out[-1] += ("\t" if prev != cell else " ") + s
        else:
            out.append(s)
        prev = cell
    return "\r\n".join(out) + "\r\n"


def from_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.endswith("\n"):
        text = text[:-1]
    return [new_par(t) for t in text.split("\n")], {}
