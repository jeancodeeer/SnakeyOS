"""Office formats: the documents SnakeyOS writes open in real office software.

    python tools/test_office.py

Runs pyos/lib/office on this PC (CPython) and checks the files with the
reference libraries (pip install python-docx openpyxl python-pptx) and,
if it is installed, LibreOffice (converts each one to PDF). Also reads
files those libraries wrote (compressed, as Office writes them).
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pyos" / "lib"))
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402
from office import word, excel, powerpoint  # noqa: E402
from office import calc, docx as odocx, webdoc, pdfout, richtext, files  # noqa: E402

check = T.check
PARS = [{"text": "Informe", "style": "titulo", "bold": True, "align": "center", "color": (200, 40, 40)},
        {"text": "Sección", "style": "subtitulo", "bold": True, "align": "left", "color": (40, 120, 220)},
        {"text": "Texto con ñ, á y <&>.", "style": "normal", "bold": False, "align": "right", "color": (0, 0, 0)}]
CELLS = {(0, 0): "Producto", (1, 0): "Precio", (0, 1): "Pan", (1, 1): "1.5", (0, 2): "Leche", (1, 2): "2",
         (1, 3): "=sum(B2:B3)", (1, 4): "=B4**2"}
SLIDES = [{"title": "Presentación", "body": "Uno\nDos"}, {"title": "Fin", "body": "Gracias"}]
THEME = ((24, 30, 48), (255, 255, 255), (210, 216, 232), (255, 200, 80))


PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c489"
                    "0000000d49444154789c63f8cfc0f01f0005000201" "3c6e5a0d0000000049454e44ae426082")


def sheet_of(cells):
    sh = calc.Sheet()
    sh.cells = {p: v.replace("sum(", "SUM(").replace("**", "^") for p, v in cells.items()}
    return sh


def spreadsheet(tmp):
    """The Hoja's formulas, recalculation and workbooks."""
    a = calc.Sheet()
    a.cells = {(0, 0): "10", (0, 1): "20", (0, 2): "=SUM(A1:A2)*2", (1, 0): "=SI(A3>50;\"si\";\"no\")",
               (1, 1): "=B3", (1, 2): "=B2", (2, 0): "=1/0", (3, 0): "=VLOOKUP(20;A1:B2;1;0)", (4, 0): "=Hoja2!A1+1"}
    for i in range(1, 3000):
        a.cells[(5, i)] = "=F%d+1" % i
    b = calc.Sheet("Hoja2")
    b.cells = {(0, 0): "=Hoja1!A1*3"}
    book = calc.Book([a, b])
    v = book.value
    check("calc: functions, other sheets and errors", (v(0, 2), v(1, 0), v(3, 0), v(4, 0), v(2, 0)) ==
          (60, "si", 20, 31, "#DIV/0!"))
    check("calc: a circle is reported, a long chain is not", v(1, 1) == "#CIRC!" and v(5, 2999) == 2999)
    check("calc: copying moves only free references",
          calc.moved("=A1+$B$2+C$3", 1, 2) == "=B3+$B$2+D$3")
    a.cells = {(0, 0): "Mes", (1, 0): "Ventas", (0, 1): "Ene", (1, 1): "1234.5", (1, 2): "=SUMA(B2:B2)"}
    a.fmt = {(0, 0): {"b": True, "bg": (10, 20, 30)}, (1, 1): {"num": "money", "al": "c"}}
    a.widths, a.freeze = {0: 140}, 1
    book.dirty()
    data = excel.save(book)
    back = excel.load(data)
    s = back.sheets[0]
    check("xlsx: sheets, formats, widths and frozen rows survive", [x.name for x in back.sheets] == ["Hoja1", "Hoja2"]
          and s.fmt == a.fmt and s.widths == a.widths and s.freeze == 1 and s.cells[(1, 2)] == "=SUM(B2:B2)")
    csv = excel.to_csv(book, 0)
    check("csv: values out and back", excel.from_csv(csv).sheets[0].cells[(1, 2)] == "1234.5"
          and excel.from_csv('a;"b;c"\n1;2\n').sheets[0].cells[(1, 0)] == "b;c")
    try:
        import openpyxl
    except ImportError:
        return
    (tmp / "s.xlsx").write_bytes(data)
    wb = openpyxl.load_workbook(str(tmp / "s.xlsx"))
    ws = wb["Hoja1"]
    check("openpyxl: the Hoja's sheets, styles and formula", wb.sheetnames == ["Hoja1", "Hoja2"] and ws["A1"].font.b
          and ws.freeze_panes == "A2" and ws["B3"].value == "=SUM(B2:B2)" and "€" in ws["B2"].number_format)


def writer_documents(tmp):
    """The Escritor's documents, and a safe save."""
    ed = richtext.Editor()
    ed.insert("Título")
    ed.set_style("titulo")
    ed.enter()
    ed.toggle(richtext.B)
    ed.insert("negrita")
    ed.toggle(richtext.B)
    ed.insert(" y normal")
    ed.enter()
    ed.toggle_list("number")
    ed.insert("uno")
    ed.enter()
    ed.insert("dos")
    ed.enter()
    ed.enter()
    ed.insert_table(2, 2)
    ed.insert("A")
    ed.next_cell(1)
    ed.insert("B")
    words = [p["text"] for p in ed.pars]
    pars, tables = odocx.load(odocx.save(ed.pars, ed.tables))
    check("escritor docx: same text, styles, lists and table",
          [p["text"] for p in pars] == words and pars[0]["style"] == "titulo" and pars[2]["list"] == "number"
          and len(tables) == 1 and pars[1]["runs"][0][1][richtext.B])
    back = webdoc.from_html(webdoc.to_html(ed.pars, ed.tables))
    check("escritor html: read back the same text", [p["text"] for p in back[0]] == words)
    ed.go(0, 0)
    ed.find("normal")
    check("escritor: find, replace all and undo", ed.text_of() == "normal" and ed.replace_all("o", "0") > 0
          and ed.undo() and [p["text"] for p in ed.pars] == words)
    path = str(tmp / "seguro.txt")
    files.write(path, "uno")
    files.write(path, "dos")
    check("save: replaces the file and leaves no temporary", files.read(path) == b"dos"
          and not (tmp / "seguro.txt.tmp~").exists())
    pdf = pdfout.save(ed.pars, ed.tables, "x")
    check("escritor pdf: a PDF", pdf.startswith(b"%PDF-1.4"))
    try:
        import docx
        import pypdf
    except ImportError:
        return
    (tmp / "w.docx").write_bytes(odocx.save(ed.pars, ed.tables))
    (tmp / "w.pdf").write_bytes(pdf)
    d = docx.Document(str(tmp / "w.docx"))
    check("python-docx: the Escritor's styles and table", d.paragraphs[0].style.name == "Title"
          and d.paragraphs[1].runs[0].bold and d.tables[0].cell(0, 1).text == "B")
    check("pypdf: the text of the exported PDF", "negrita y normal" in
          " ".join(pypdf.PdfReader(str(tmp / "w.pdf")).pages[0].extract_text().split()))
    (tmp / "p.png").write_bytes(PNG)
    d = docx.Document()
    d.add_heading("Cabecera", 1)
    d.add_paragraph("punto", style="List Bullet")
    run = d.add_paragraph().add_run("cursiva")
    run.italic = True
    d.add_table(rows=1, cols=2).cell(0, 0).text = "celda"
    d.add_picture(str(tmp / "p.png"))
    d.save(str(tmp / "ext.docx"))
    pars, tables = odocx.load((tmp / "ext.docx").read_bytes())
    check("reads python-docx headings, lists, italics, tables and pictures",
          pars[0]["style"] == "h1" and pars[1]["list"] == "bullet" and pars[2]["runs"][0][1][richtext.I]
          and len(tables) == 1 and any(p["image"] for p in pars))


def main():
    tmp = Path(tempfile.mkdtemp())
    docx_data = word.to_docx(PARS, "Informe")
    xlsx_data = excel.save(calc.Book([sheet_of(CELLS)]))
    pptx_data = powerpoint.to_pptx(SLIDES, THEME)
    (tmp / "a.docx").write_bytes(docx_data)
    (tmp / "a.xlsx").write_bytes(xlsx_data)
    (tmp / "a.pptx").write_bytes(pptx_data)
    check("docx: read back the same", word.from_docx(docx_data) == PARS)
    check("xlsx: read back the same", excel.load(xlsx_data).sheets[0].cells == sheet_of(CELLS).cells)
    check("pptx: read back the same", powerpoint.from_pptx(pptx_data)[0] == SLIDES)
    check("pdf: a PDF", word.to_pdf(PARS).startswith(b"%PDF-1.4"))
    try:
        import docx
        import openpyxl
        import pptx
    except ImportError:
        print("(python-docx / openpyxl / python-pptx not installed: skipping their checks)")
    else:
        d = docx.Document(str(tmp / "a.docx"))
        check("python-docx: styles and text", [(p.style.name, p.text) for p in d.paragraphs] ==
              [("Title", "Informe"), ("Heading 1", "Sección"), ("Normal", "Texto con ñ, á y <&>.")])
        ws = openpyxl.load_workbook(str(tmp / "a.xlsx")).active
        check("openpyxl: values and Excel formulas", ws["B2"].value == 1.5 and ws["B4"].value == "=SUM(B2:B3)"
              and ws["B5"].value == "=B4^2")
        p = pptx.Presentation(str(tmp / "a.pptx"))
        check("python-pptx: two slides with their text",
              [[s.text_frame.text for s in sl.shapes if s.has_text_frame] for sl in p.slides] ==
              [["Presentación", "Uno\nDos"], ["Fin", "Gracias"]])
        d2 = docx.Document()
        d2.add_heading("De Word", 0)
        d2.add_paragraph("normal")
        d2.save(str(tmp / "b.docx"))
        check("reads a .docx written by python-docx", [p["text"] for p in word.from_docx((tmp / "b.docx").read_bytes())]
              == ["De Word", "normal"])
        wb = openpyxl.Workbook()
        wb.active["A1"] = "hola"
        wb.active["B1"] = "=SUM(1,2)"
        wb.save(str(tmp / "b.xlsx"))
        check("reads an .xlsx written by openpyxl", excel.load((tmp / "b.xlsx").read_bytes()).sheets[0].cells ==
              {(0, 0): "hola", (1, 0): "=SUM(1,2)"})
    writer_documents(tmp)
    spreadsheet(tmp)
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if office:
        for name in ("a.docx", "a.xlsx", "a.pptx"):
            subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(tmp / "lo"), str(tmp / name)],
                           capture_output=True, timeout=180)
            check("LibreOffice opens %s" % name, (tmp / "lo" / name.replace(name[-4:], "pdf")).is_file())
    print("%d/%d passed" % (sum(T.CHECKS), len(T.CHECKS)))
    return all(T.CHECKS)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
