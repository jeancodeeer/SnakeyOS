# pyos-app
# name: Hoja de calculo
# icon: sheet
# mode: window
#
# A spreadsheet: click a cell, type, Enter. A cell that starts with '='
# is a Python expression; A1, B2... are the values of other cells, and
# sum(A1:A5) adds a column. Saved like Excel does: .xlsx (Excel, LibreOffice
# and Google Sheets open it, formulas included), and also .csv or .pdf.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App as Base

COLS, ROWS = 26, 100
CW, RH = 96, 25
ROW_W = 46
TB_H = 44
FB_H = 38
SB_H = 24
HEAD = TB_H + FB_H

_ERRORS = ("#DIV/0!", "#CIRC!", "#ERR", "#REF!")


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _agg(fn):
    """max/min that work on a list (A1:A5) or on separate numbers, like Excel's."""
    def f(*args):
        vals = args[0] if len(args) == 1 and isinstance(args[0], list) else list(args)
        nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
        return fn(nums) if nums else 0
    return f


def _avg(*args):
    vals = args[0] if len(args) == 1 and isinstance(args[0], list) else list(args)
    nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return (sum(nums) / len(nums)) if nums else 0


def _sum_fn(*args):
    vals = args[0] if len(args) == 1 and isinstance(args[0], list) else list(args)
    return sum(v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool))


def cell_name(c, r):
    name = ""
    n = c + 1
    while n:
        n, rest = divmod(n - 1, 26)
        name = chr(65 + rest) + name
    return "%s%d" % (name, r + 1)


def _parse_ref(word):
    n = len(word)
    if n < 2 or n > 7:
        return None
    i = 0
    while i < n and word[i].isalpha():
        i += 1
    if i == 0 or i > 2 or i == n:
        return None
    rest = word[i:]
    if not rest.isdigit():
        return None
    row = int(rest) - 1
    if row < 0 or row >= 10000:
        return None
    col = 0
    for ch in word[:i].upper():
        col = col * 26 + (ord(ch) - 64)
    col -= 1
    if col < 0 or col >= 100:
        return None
    return col, row


def _is_finite_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (v == v) and abs(v) != float("inf")


def _parse_literal(raw):
    if not raw or "_" in raw:
        return raw
    try:
        if any(ch in raw for ch in ".eE"):
            v = float(raw)
            return v if (v == v and abs(v) != float("inf")) else raw
        return int(raw)
    except ValueError:
        return raw


def _palette():
    mode = getattr(T, "mode", "claro")
    acc = T.ACCENT
    if mode == "contraste":
        return {
            "grid_bg": (0, 0, 0),
            "row_alt": (0, 0, 0),
            "grid_line": (128, 128, 128),
            "hdr_bg": (22, 22, 22),
            "hdr_border": (255, 255, 255),
            "hdr_active_bg": (0, 70, 160),
            "hdr_active_fg": (255, 255, 0),
            "sel_border": (255, 255, 0),
            "sel_fill": (0, 56, 130),
            "fx_bg": (32, 32, 32),
            "fx_fg": (255, 255, 0),
            "err": (255, 110, 110),
            "formula_dot": (0, 255, 160),
            "pill_bg": (24, 24, 24),
        }
    if mode == "oscuro":
        sel_border = tuple(min(255, c + 65) for c in acc[:3])
        return {
            "grid_bg": T.FIELD,
            "row_alt": (36, 40, 50),
            "grid_line": T.DIVIDER,
            "hdr_bg": (34, 37, 47),
            "hdr_border": (64, 70, 84),
            "hdr_active_bg": T.SELECT,
            "hdr_active_fg": (236, 242, 255),
            "sel_border": sel_border,
            "sel_fill": T.SELECT,
            "fx_bg": T.SELECT,
            "fx_fg": sel_border,
            "err": (255, 118, 112),
            "formula_dot": (72, 212, 120),
            "pill_bg": (46, 51, 64),
        }
    return {
        "grid_bg": T.FIELD,
        "row_alt": (247, 249, 253),
        "grid_line": T.DIVIDER,
        "hdr_bg": (237, 240, 247),
        "hdr_border": (208, 214, 226),
        "hdr_active_bg": T.SELECT,
        "hdr_active_fg": acc,
        "sel_border": acc,
        "sel_fill": T.SELECT,
        "fx_bg": T.SELECT,
        "fx_fg": acc,
        "err": (210, 48, 48),
        "formula_dot": (38, 166, 86),
        "pill_bg": (232, 237, 246),
    }


class App(Base):
    title = "Hoja de calculo"
    size = (820, 560)

    def __init__(self, win, path="/disk/Documentos/hoja.xlsx"):
        Base.__init__(self, win)
        self.path = path
        self.cells = {}
        self.max_cols = COLS
        self.max_rows = ROWS
        self.sel = (0, 0)
        self.scroll_c = 0
        self.scroll_r = 0
        self.editing = None
        self.edit_mode = "quick"
        self.cursor = 0
        self.modified = False
        self._val_cache = {}
        self._visiting = set()
        self._stats_text = "0 celdas"
        self._last_click = (0, None)
        self.msg = ""

        self.form = ui.Form()
        self.btn_new = self.form.add(ui.Button((0, 0, 60, 28), "Nuevo", self.new_sheet))
        self.btn_open = self.form.add(ui.Button((0, 0, 64, 28), "Abrir", self.ask_open))
        self.btn_pdf = self.form.add(ui.Button((0, 0, 48, 28), "PDF", self.export_pdf))
        self.btn_save_as = self.form.add(ui.Button((0, 0, 106, 28), "Guardar como", self.ask_save))
        self.btn_save = self.form.add(ui.Button((0, 0, 80, 28), "Guardar", self.save, primary=True))

        self.badge_rect = pygame.Rect(10, TB_H + 5, 56, 28)
        self.fx_rect = pygame.Rect(72, TB_H + 5, 32, 28)
        self.fbar_rect = pygame.Rect(110, TB_H + 5, 400, 28)
        self.pill_rect = pygame.Rect(12, 8, 200, 28)

        self.load()
        self._layout()
        self._update_title()

    def _layout(self):
        w = self.win.w
        y = 8
        rx = w - 10
        compact = w < 540
        for btn, bw, hide in (
            (self.btn_save, 80, False),
            (self.btn_save_as, 106, False),
            (self.btn_open, 64, False),
            (self.btn_pdf, 48, compact),
            (self.btn_new, 60, compact),
        ):
            btn.visible = not hide
            if btn.visible:
                rx -= bw
                btn.rect = pygame.Rect(rx, y, bw, 28)
                rx -= 6

        pill_w = max(80, min(260, rx - 16))
        self.pill_rect = pygame.Rect(12, y, pill_w, 28)
        self.badge_rect = pygame.Rect(10, TB_H + 5, 56, 28)
        self.fx_rect = pygame.Rect(72, TB_H + 5, 32, 28)
        self.fbar_rect = pygame.Rect(110, TB_H + 5, max(80, w - 120), 28)
        self._clamp_scroll()

    def resized(self, w, h):
        self._layout()
        self._ensure_visible()

    def _vis_cols(self):
        return max(1, (self.win.w - ROW_W - 10) // CW)

    def _vis_rows(self):
        return max(1, (self.win.h - HEAD - RH - SB_H - 10) // RH)

    def _clamp_scroll(self):
        vc = self._vis_cols()
        vr = self._vis_rows()
        self.scroll_c = max(0, min(max(0, self.max_cols - vc), self.scroll_c))
        self.scroll_r = max(0, min(max(0, self.max_rows - vr), self.scroll_r))

    def _ensure_visible(self):
        c, r = self.sel
        vc = self._vis_cols()
        vr = self._vis_rows()
        if c < self.scroll_c:
            self.scroll_c = c
        elif c >= self.scroll_c + vc:
            self.scroll_c = c - vc + 1
        if r < self.scroll_r:
            self.scroll_r = r
        elif r >= self.scroll_r + vr:
            self.scroll_r = r - vr + 1
        self._clamp_scroll()

    def _update_title(self):
        name = self.path.rsplit("/", 1)[-1] if self.path else "hoja.xlsx"
        if hasattr(self.win, "set_title"):
            self.win.set_title(("*" if self.modified else "") + name + " - Hoja de calculo")

    def _invalidate_cache(self):
        self._val_cache.clear()
        self._visiting.clear()
        self._refresh_stats()

    def _refresh_stats(self):
        count = 0
        total = 0.0
        num_count = 0
        for (c, r), raw in self.cells.items():
            if raw != "":
                count += 1
                v = self.value(c, r)
                if _is_finite_num(v):
                    total += v
                    num_count += 1
        if num_count > 0:
            if total == int(total):
                s_tot = str(int(total))
            else:
                s_tot = "%.6g" % total
            self._stats_text = "%d celdas · Suma: %s" % (count, s_tot)
        else:
            self._stats_text = "%d celdas" % count

    # ---- files: .xlsx like Excel, and .csv, .pdf ----
    def load(self, path=None):
        from office import excel, files
        path = path or self.path
        try:
            data = files.read(path)
        except OSError:
            self._invalidate_cache()
            return                                        # a new sheet
        try:
            if files.ext(path) == "xlsx":
                loaded = excel.from_xlsx(data)
            else:
                loaded = excel.from_csv(data.decode())
        except Exception as e:
            self.msg = "No se pudo abrir: %s" % e
            _sfx("error")
            return
        self.cells = loaded
        self.path = path
        self.editing = None
        self.sel = (0, 0)
        self.scroll_c = 0
        self.scroll_r = 0
        self.modified = False
        max_c = max([c for c, _ in self.cells] + [0]) + 1
        max_r = max([r for _, r in self.cells] + [0]) + 1
        self.max_cols = max(COLS, max_c)
        self.max_rows = max(ROWS, max_r)
        self._invalidate_cache()
        self._update_title()
        self.msg = "Abierto: %s" % path

    def new_sheet(self):
        def do_new():
            self.cells = {}
            self.max_cols = COLS
            self.max_rows = ROWS
            self.sel = (0, 0)
            self.scroll_c = 0
            self.scroll_r = 0
            self.editing = None
            self.modified = False
            self._invalidate_cache()
            self._update_title()
            self.msg = "Hoja nueva"
            _sfx("click")

        if self.modified and self.cells:
            ui.confirm("Nueva hoja", "Descartar los cambios sin guardar?", do_new)
        else:
            do_new()

    def write(self, path):
        from office import excel, files
        kind = files.ext(path)
        if kind == "xlsx":
            data = excel.to_xlsx(self.cells, self.value, "Hoja1")
        elif kind == "pdf":
            data = self.pdf(path.rsplit("/", 1)[-1])
        else:
            data = excel.to_csv(self.cells, self.value)
        files.write(path, data)

    def save(self):
        self.commit()
        try:
            self.write(self.path)
            self.modified = False
            self._update_title()
            self.msg = "Guardado en " + self.path
            _sfx("click")
        except OSError as e:
            self.msg = "No se pudo guardar: %s" % e
            _sfx("error")

    def export_pdf(self):
        from office import files
        self.commit()
        default_pdf = files.with_ext(self.path, "pdf")

        def chosen(p):
            if files.ext(p) != "pdf":
                p = files.with_ext(p, "pdf")
            try:
                self.write(p)
                self.msg = "Exportado PDF: " + p
                _sfx("click")
            except OSError as e:
                self.msg = "No se pudo exportar: %s" % e
                _sfx("error")

        ui.ask("Exportar PDF", "Ruta del PDF:", default_pdf, chosen)

    def ask_save(self):
        from office import files
        self.commit()

        def chosen(p):
            if files.ext(p) not in ("xlsx", "csv", "pdf"):
                p = files.with_ext(p, "xlsx")
            if files.ext(p) == "pdf":                      # a PDF is an export: keep editing the sheet
                try:
                    self.write(p)
                    self.msg = "Exportado: " + p
                    _sfx("click")
                except OSError as e:
                    self.msg = "No se pudo exportar: %s" % e
                    _sfx("error")
                return
            self.path = p
            self.save()

        ui.ask("Guardar como", "Ruta (.xlsx, .csv o .pdf):", self.path, chosen)

    def ask_open(self):
        self.commit()
        ui.ask("Abrir", "Ruta de la hoja (.xlsx o .csv):", self.path, lambda p: self.load(p))

    def pdf(self, title):
        """The sheet as a table in a PDF (values, not formulas), like Excel's export."""
        from pyos.printing import PDF, _pdf_string, _info
        from office import word
        used = [k for k in self.cells]
        cols = max([c for c, _ in used] + [0]) + 1
        rows = max([r for _, r in used] + [0]) + 1
        cw = min(64, max(28, (595 - 80) // max(1, cols)))
        rh, left, top = 16, 40, 800
        pdf = PDF()
        pages_obj = pdf.reserve()
        font = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        per_page = (top - 40) // rh
        kids = []
        for first in range(0, rows, per_page):
            out = bytearray(b"0.8 g 0.5 w\n")
            n = min(per_page, rows - first)
            for k in range(n + 1):                                 # the grid
                y = top - k * rh
                out += b"%d %d m %d %d l S\n" % (left, y, left + cols * cw, y)
            for c in range(cols + 1):
                out += b"%d %d m %d %d l S\n" % (left + c * cw, top, left + c * cw, top - n * rh)
            out += b"0 g\n"
            for k in range(n):
                for c in range(cols):
                    v = self.value(c, first + k) if (c, first + k) in self.cells else ""
                    s = ("%.6g" % v) if isinstance(v, float) else str(v)
                    while s and word.text_width(s, 9) > cw - 6:
                        s = s[:-1]
                    num = isinstance(v, (int, float)) and not isinstance(v, bool)
                    x = left + c * cw + (cw - 3 - word.text_width(s, 9) if num else 3)
                    out += b"BT /F1 9 Tf %.1f %d Td " % (x, top - k * rh - 12) + _pdf_string(s) + b" Tj ET\n"
            stream = pdf.stream("", bytes(out))
            kids.append(pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                                "/Resources << /Font << /F1 %d 0 R >> >> >>" % (pages_obj, stream, font)))
        pdf.set(pages_obj, "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids)))
        root = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)
        return pdf.output(root, _info(pdf, title))

    # ---- formula evaluation (cached + cycle-safe) ----
    def value(self, c, r, depth=0):
        key = (c, r)
        if key in self._val_cache:
            return self._val_cache[key]
        raw = self.cells.get(key)
        if not raw:
            return ""
        if not raw.startswith("="):
            val = _parse_literal(raw)
            self._val_cache[key] = val
            return val
        if key in self._visiting:
            return "#CIRC!"
        self._visiting.add(key)
        try:
            val = self._eval_formula(raw[1:].strip())
        finally:
            self._visiting.discard(key)
        self._val_cache[key] = val
        return val

    def _eval_formula(self, expr):
        if not expr:
            return ""
        env = {
            "__builtins__": {},
            "sum": _sum_fn, "SUM": _sum_fn,
            "max": _agg(max), "MAX": _agg(max),
            "min": _agg(min), "MIN": _agg(min),
            "abs": abs, "ABS": abs,
            "round": round, "ROUND": round,
            "average": _avg, "AVERAGE": _avg,
            "len": len, "int": int, "float": float, "str": str,
        }
        out = []
        i, n = 0, len(expr)
        range_idx = 0
        while i < n:
            ch = expr[i]
            if ch in ('"', "'"):
                q = ch
                j = i + 1
                while j < n:
                    if expr[j] == "\\" and j + 1 < n:
                        j += 2
                    elif expr[j] == q:
                        j += 1
                        break
                    else:
                        j += 1
                out.append(expr[i:j])
                i = j
            elif ch.isalpha() or ch == "_":
                j = i + 1
                while j < n and (expr[j].isalnum() or expr[j] == "_"):
                    j += 1
                word = expr[i:j]
                ref_a = _parse_ref(word)
                # Check for cell range A1:B5
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if ref_a is not None and k < n and expr[k] == ":":
                    m = k + 1
                    while m < n and expr[m] == " ":
                        m += 1
                    p = m
                    while p < n and expr[p].isalnum():
                        p += 1
                    ref_b = _parse_ref(expr[m:p])
                    if ref_b is not None:
                        ca, ra = ref_a
                        cb, rb = ref_b
                        c0, c1 = min(ca, cb), max(ca, cb)
                        r0, r1 = min(ra, rb), max(ra, rb)
                        if (c1 - c0 + 1) * (r1 - r0 + 1) > 10000:
                            return "#ERR"
                        vals = []
                        for x in range(c0, c1 + 1):
                            for y in range(r0, r1 + 1):
                                v = self.value(x, y)
                                if isinstance(v, str) and v in _ERRORS:
                                    return v
                                if v != "":
                                    vals.append(v)
                        rname = "__rng_%d" % range_idx
                        range_idx += 1
                        env[rname] = vals
                        out.append(rname)
                        i = p
                        continue
                # Check single cell ref (not followed by '(' like a function call)
                if ref_a is not None and (k >= n or expr[k] != "("):
                    v = self.value(ref_a[0], ref_a[1])
                    if isinstance(v, str) and v in _ERRORS:
                        return v
                    env[word] = 0 if v == "" else v
                out.append(word)
                i = j
            else:
                out.append(ch)
                i += 1

        compiled = "".join(out)
        try:
            res = eval(compiled, env)
        except ZeroDivisionError:
            return "#DIV/0!"
        except Exception:
            return "#ERR"
        if isinstance(res, float) and not _is_finite_num(res):
            return "#ERR"
        return res

    @staticmethod
    def _sum(values):
        return _sum_fn(values)

    # ---- rendering (macOS Numbers Liquid Glass) ----
    def draw(self, surf):
        pal = _palette()
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)

        # Toolbar (Liquid Glass)
        surf.blit(glass.panel(w, TB_H, radius=0, alpha=195, border=True), (0, 0))
        name = self.path.rsplit("/", 1)[-1] if self.path else "hoja.xlsx"
        pill_label = ("%s *" % name) if self.modified else name
        ui.box(surf, self.pill_rect, pal["pill_bg"], T.FIELD_BORDER, 8)
        ui.text(surf, pill_label, self.pill_rect.x + 10, self.pill_rect.y + 6,
                T.TEXT, ui.font(12, True), max_w=self.pill_rect.w - 20)
        self.form.draw(surf)

        # Formula Bar (Liquid Glass)
        surf.blit(glass.panel(w, FB_H, radius=0, alpha=150, border=True), (0, TB_H))
        c, r = self.sel
        ui.box(surf, self.badge_rect, T.ACCENT, None, 8)
        f_bold = ui.font(12, True)
        ui.text(surf, cell_name(c, r), self.badge_rect.centerx,
                self.badge_rect.y + (self.badge_rect.h - f_bold.get_height()) // 2,
                T.ACCENT_TEXT, f_bold, max_w=self.badge_rect.w - 8, center=True)

        shown = self.editing if self.editing is not None else self.cells.get(self.sel, "")
        is_formula = shown.startswith("=")
        fx_border = pal["sel_border"] if (self.editing is not None and is_formula) else T.FIELD_BORDER
        ui.box(surf, self.fx_rect, pal["fx_bg"], fx_border, 8)
        ui.text(surf, "fx", self.fx_rect.centerx,
                self.fx_rect.y + (self.fx_rect.h - f_bold.get_height()) // 2,
                pal["fx_fg"], f_bold, center=True)

        fb = self.fbar_rect
        ui.box(surf, fb, T.FIELD, pal["sel_border"] if self.editing is not None else T.FIELD_BORDER, 8)
        f = ui.FONT()
        ty = fb.y + (fb.h - f.get_height()) // 2
        inner_w = max(8, fb.w - 16)
        if self.editing is not None:
            before = self.editing[:self.cursor]
            shift_x = max(0, ui.width(before, f) - inner_w)
            if self.editing:
                img = ui.render(self.editing, T.TEXT, f)
                surf.blit(img, (fb.x + 8, ty), (shift_x, 0, inner_w, img.get_height()))
            cx_bar = fb.x + 8 + ui.width(before, f) - shift_x
            pygame.draw.line(surf, pal["sel_border"], (cx_bar, ty + 1), (cx_bar, ty + f.get_height() - 2), 2)
        elif shown:
            ui.text(surf, shown, fb.x + 8, ty, T.TEXT, f, max_w=inner_w)
        else:
            ui.text(surf, "Valor o formula (=A1*2, =sum(A1:A5))", fb.x + 8, ty, T.MUTED, f, max_w=inner_w)

        # Grid geometry
        grid_y = HEAD
        grid_bottom = h - SB_H
        grid_h = max(RH, grid_bottom - grid_y)
        vis_cols = min(self.max_cols - self.scroll_c, (w - ROW_W + CW - 1) // CW)
        vis_rows = min(self.max_rows - self.scroll_r, max(0, (grid_h - RH + RH - 1) // RH))
        full_grid_w = min(w - ROW_W, vis_cols * CW)
        full_grid_h = min(grid_h - RH, vis_rows * RH)

        # Grid base & subtle alternating row fills (fast batch drawing)
        pygame.draw.rect(surf, pal["grid_bg"], (ROW_W, grid_y + RH, full_grid_w, full_grid_h))
        if pal["row_alt"] != pal["grid_bg"]:
            for j in range(vis_rows):
                rr = self.scroll_r + j
                if rr % 2 == 1:
                    ry = grid_y + RH + j * RH
                    rh_draw = min(RH, grid_bottom - ry)
                    if rh_draw > 0:
                        pygame.draw.rect(surf, pal["row_alt"], (ROW_W, ry, full_grid_w, rh_draw))

        # Highlight selected cell background before text & grid lines
        if self.editing is None and self.scroll_r <= r < self.scroll_r + vis_rows and self.scroll_c <= c < self.scroll_c + vis_cols:
            ry = grid_y + RH + (r - self.scroll_r) * RH
            rh_draw = min(RH, grid_bottom - ry)
            cx = ROW_W + (c - self.scroll_c) * CW
            cw_draw = min(CW, w - cx)
            if rh_draw > 2 and cw_draw > 2:
                pygame.draw.rect(surf, pal["sel_fill"], (cx, ry, cw_draw, rh_draw))

        # Grid lines (single pass horizontal & vertical)
        line_col = pal["grid_line"]
        for i in range(vis_cols + 1):
            lx = ROW_W + i * CW
            if lx < w:
                pygame.draw.line(surf, line_col, (lx, grid_y + RH), (lx, grid_y + RH + full_grid_h))
        for j in range(vis_rows + 1):
            ly = grid_y + RH + j * RH
            if ly <= grid_bottom:
                pygame.draw.line(surf, line_col, (ROW_W, ly), (ROW_W + full_grid_w, ly))

        # Corner & Column headers
        pygame.draw.rect(surf, pal["hdr_bg"], (0, grid_y, ROW_W, RH))
        pygame.draw.line(surf, pal["hdr_border"], (0, grid_y + RH - 1), (ROW_W, grid_y + RH - 1))
        pygame.draw.line(surf, pal["hdr_border"], (ROW_W - 1, grid_y), (ROW_W - 1, grid_bottom))

        f_hdr = ui.font(12, True)
        f_hdr_norm = ui.font(12, False)
        for i in range(vis_cols):
            cc = self.scroll_c + i
            x = ROW_W + i * CW
            cw_draw = min(CW, w - x)
            if cw_draw <= 0:
                break
            active_c = (cc == c)
            bg = pal["hdr_active_bg"] if active_c else pal["hdr_bg"]
            fg = pal["hdr_active_fg"] if active_c else T.MUTED
            hf = f_hdr if active_c else f_hdr_norm
            pygame.draw.rect(surf, bg, (x, grid_y, cw_draw, RH))
            pygame.draw.line(surf, pal["hdr_border"], (x + cw_draw - 1, grid_y), (x + cw_draw - 1, grid_y + RH - 1))
            pygame.draw.line(surf, pal["hdr_border"], (x, grid_y + RH - 1), (x + cw_draw, grid_y + RH - 1))
            if active_c:
                pygame.draw.rect(surf, pal["sel_border"], (x, grid_y + RH - 2, cw_draw, 2))
            if cw_draw >= 24:
                lbl = cell_name(cc, 0)[:-1]
                ui.text(surf, lbl, x + cw_draw // 2, grid_y + (RH - hf.get_height()) // 2, fg, hf, center=True)

        # Row headers
        for j in range(vis_rows):
            rr = self.scroll_r + j
            y = grid_y + RH + j * RH
            rh_draw = min(RH, grid_bottom - y)
            if rh_draw <= 0:
                break
            active_r = (rr == r)
            bg = pal["hdr_active_bg"] if active_r else pal["hdr_bg"]
            fg = pal["hdr_active_fg"] if active_r else T.MUTED
            hf = f_hdr if active_r else f_hdr_norm
            pygame.draw.rect(surf, bg, (0, y, ROW_W, rh_draw))
            pygame.draw.line(surf, pal["hdr_border"], (0, y + rh_draw - 1), (ROW_W - 1, y + rh_draw - 1))
            pygame.draw.line(surf, pal["hdr_border"], (ROW_W - 1, y), (ROW_W - 1, y + rh_draw))
            if active_r:
                pygame.draw.rect(surf, pal["sel_border"], (ROW_W - 2, y, 2, rh_draw))
            if rh_draw >= 14:
                ui.text(surf, str(rr + 1), ROW_W // 2, y + (rh_draw - hf.get_height()) // 2, fg, hf, center=True)

        # Cell values (cached — zero formula evaluation in draw loop after first pass)
        text_y_off = (RH - f.get_height()) // 2
        for j in range(vis_rows):
            rr = self.scroll_r + j
            y = grid_y + RH + j * RH
            if y + 12 > grid_bottom:
                break
            for i in range(vis_cols):
                cc = self.scroll_c + i
                x = ROW_W + i * CW
                cw_draw = min(CW, w - x)
                if cw_draw < 16:
                    break
                key = (cc, rr)
                if self.editing is not None and key == self.sel:
                    continue
                raw = self.cells.get(key)
                if not raw:
                    continue
                v = self.value(cc, rr)
                if v == "":
                    continue
                is_err = isinstance(v, str) and v in _ERRORS
                s = ("%.6g" % v) if isinstance(v, float) else str(v)
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                fg = pal["err"] if is_err else T.TEXT
                cf = f_hdr if is_err else f
                avail = max(4, cw_draw - 10)
                if num:
                    tw = min(avail, ui.width(s, cf))
                    ui.text(surf, s, x + cw_draw - tw - 5, y + text_y_off, fg, cf, avail)
                else:
                    ui.text(surf, s, x + 5, y + text_y_off, fg, cf, avail)
                if raw.startswith("="):
                    pygame.draw.rect(surf, pal["formula_dot"], (x + 2, y + 2, 3, 3))

        # Active cell selection box (and inline editing text if editing)
        if self.scroll_c <= c < self.scroll_c + vis_cols and self.scroll_r <= r < self.scroll_r + vis_rows:
            cx = ROW_W + (c - self.scroll_c) * CW
            cy = grid_y + RH + (r - self.scroll_r) * RH
            cw_draw = min(CW, w - cx)
            rh_draw = min(RH, grid_bottom - cy)
            if cw_draw > 4 and rh_draw > 4:
                if self.editing is not None:
                    pygame.draw.rect(surf, T.FIELD, (cx + 1, cy + 1, cw_draw - 2, rh_draw - 2))
                    avail = max(4, cw_draw - 10)
                    before = self.editing[:self.cursor]
                    sx = max(0, ui.width(before, f) - avail)
                    if self.editing:
                        img = ui.render(self.editing, T.TEXT, f)
                        surf.blit(img, (cx + 5, cy + text_y_off), (sx, 0, avail, img.get_height()))
                    cur_x = cx + 5 + ui.width(before, f) - sx
                    pygame.draw.line(surf, pal["sel_border"], (cur_x, cy + 4), (cur_x, cy + rh_draw - 4), 2)
                pygame.draw.rect(surf, pal["sel_border"], (cx, cy, cw_draw, rh_draw), 2)
                if self.editing is None and cw_draw > 8 and rh_draw > 8:
                    pygame.draw.rect(surf, pal["sel_border"], (cx + cw_draw - 4, cy + rh_draw - 4, 5, 5))

        # Subtle scrollbars
        vr_full = self._vis_rows()
        if self.max_rows > vr_full and grid_h > RH + 20:
            track_h = grid_h - RH - 8
            bh = max(20, track_h * vr_full // self.max_rows)
            by = grid_y + RH + 4 + (track_h - bh) * self.scroll_r // max(1, self.max_rows - vr_full)
            pygame.draw.rect(surf, T.MUTED, (w - 6, by, 4, bh), 0, 2)
        vc_full = self._vis_cols()
        if self.max_cols > vc_full and w > ROW_W + 20:
            track_w = w - ROW_W - 12
            bw = max(24, track_w * vc_full // self.max_cols)
            bx = ROW_W + 4 + (track_w - bw) * self.scroll_c // max(1, self.max_cols - vc_full)
            pygame.draw.rect(surf, T.MUTED, (bx, grid_bottom - 6, bw, 4), 0, 2)

        # Status bar (Liquid Glass)
        surf.blit(glass.panel(w, SB_H, radius=0, alpha=185, border=True), (0, h - SB_H))
        f_stat = ui.font(11)
        sy = h - SB_H + (SB_H - f_stat.get_height()) // 2
        stats_w = ui.width(self._stats_text, f_stat) + 20
        hint = self.msg or "= para formulas: =A1*2  =sum(A1:A5)  ·  F2 editar  ·  Ctrl+S guardar"
        ui.text(surf, hint, 12, sy, T.MUTED, f_stat, max_w=max(40, w - stats_w - 20))
        ui.text(surf, self._stats_text, w - stats_w + 8, sy, T.MUTED, f_stat)

    # ---- editing & events ----
    def commit(self):
        if self.editing is None:
            return
        old = self.cells.get(self.sel, "")
        if self.editing != old:
            if self.editing:
                self.cells[self.sel] = self.editing
            else:
                self.cells.pop(self.sel, None)
            self.modified = True
            self._invalidate_cache()
            self._update_title()
        self.editing = None

    def _start_edit(self, text=None, mode="text", cursor=None):
        if text is None:
            text = self.cells.get(self.sel, "")
        self.editing = text
        self.edit_mode = mode
        self.cursor = len(text) if cursor is None else max(0, min(len(text), cursor))

    def _move_sel(self, dx, dy):
        c, r = self.sel
        nc = max(0, min(self.max_cols - 1, c + dx))
        nr = max(0, min(self.max_rows - 1, r + dy))
        self.sel = (nc, nr)
        self._ensure_visible()

    def _copy_cell(self):
        raw = self.cells.get(self.sel, "")
        clipboard.set(raw)
        self.msg = "Copiado %s" % cell_name(*self.sel)
        _sfx("click")

    def _cut_cell(self):
        raw = self.cells.get(self.sel, "")
        clipboard.set(raw)
        if self.sel in self.cells:
            self.cells.pop(self.sel, None)
            self.modified = True
            self._invalidate_cache()
            self._update_title()
        self.msg = "Cortado %s" % cell_name(*self.sel)
        _sfx("click")

    def _paste_cell(self):
        text = clipboard.get().split("\n")[0].rstrip("\r")
        if self.editing is not None:
            self.editing = self.editing[:self.cursor] + text + self.editing[self.cursor:]
            self.cursor += len(text)
            return
        if text:
            self.cells[self.sel] = text
        else:
            self.cells.pop(self.sel, None)
        self.modified = True
        self._invalidate_cache()
        self._update_title()
        self.msg = "Pegado en %s" % cell_name(*self.sel)
        _sfx("click")

    def _clear_cell(self):
        if self.sel in self.cells:
            self.cells.pop(self.sel, None)
            self.modified = True
            self._invalidate_cache()
            self._update_title()
            self.msg = "Borrado %s" % cell_name(*self.sel)

    def _cell_context_menu(self):
        try:
            from desktop import wm
            items = [
                ("Editar (F2)", lambda: self._start_edit(mode="text")),
                ("Copiar", self._copy_cell),
                ("Cortar", self._cut_cell),
                ("Pegar", self._paste_cell),
                None,
                ("Borrar celda", self._clear_cell),
            ]
            wm.wm.context_menu(wm.wm.mouse, items)
        except Exception:
            pass

    def event(self, ev, pos):
        # Route toolbar button events first
        if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            any_down = any(getattr(w, "down", False) for w in self.form.widgets)
            if pos is None or pos[1] < TB_H or any_down:
                if self.form.event(ev, pos):
                    return True

        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            # Scroll wheel
            if ev.button in (4, 5):
                step = -1 if ev.button == 4 else 1
                if ui.shift(ev):
                    self.scroll_c += step * 2
                else:
                    self.scroll_r += step * 3
                self._clamp_scroll()
                return True

            # Click fx pill -> start formula
            if ui.inside(self.fx_rect, pos) and ev.button == 1:
                if self.editing is None:
                    cur = self.cells.get(self.sel, "")
                    self._start_edit(cur if cur.startswith("=") else ("=" + cur), mode="text")
                elif not self.editing.startswith("="):
                    self.editing = "=" + self.editing
                    self.cursor += 1
                return True

            # Click formula bar -> start text editing at clicked offset
            if ui.inside(self.fbar_rect, pos) and ev.button == 1:
                if self.editing is None:
                    self._start_edit(mode="text")
                f = ui.FONT()
                inner_w = max(8, self.fbar_rect.w - 16)
                before = self.editing[:self.cursor]
                shift_x = max(0, ui.width(before, f) - inner_w)
                x_rel = pos[0] - (self.fbar_rect.x + 8) + shift_x
                i = 0
                while i < len(self.editing) and ui.width(self.editing[:i + 1], f) < x_rel:
                    i += 1
                self.cursor = i
                return True

            # Click grid / headers
            grid_bottom = self.win.h - SB_H
            if HEAD <= pos[1] < grid_bottom:
                # Click column header
                if pos[1] < HEAD + RH and pos[0] > ROW_W:
                    self.commit()
                    cc = self.scroll_c + (pos[0] - ROW_W) // CW
                    cc = max(0, min(self.max_cols - 1, cc))
                    self.sel = (cc, self.sel[1])
                    self._ensure_visible()
                    return True
                # Click row header
                if pos[1] >= HEAD + RH and pos[0] <= ROW_W:
                    self.commit()
                    rr = self.scroll_r + (pos[1] - HEAD - RH) // RH
                    rr = max(0, min(self.max_rows - 1, rr))
                    self.sel = (self.sel[0], rr)
                    self._ensure_visible()
                    return True
                # Click cell
                if pos[1] >= HEAD + RH and pos[0] > ROW_W:
                    cc = self.scroll_c + (pos[0] - ROW_W) // CW
                    rr = self.scroll_r + (pos[1] - HEAD - RH) // RH
                    cc = max(0, min(self.max_cols - 1, cc))
                    rr = max(0, min(self.max_rows - 1, rr))
                    target = (cc, rr)
                    if ev.button == 3:
                        self.commit()
                        self.sel = target
                        self._ensure_visible()
                        self._cell_context_menu()
                        return True
                    if ev.button == 1:
                        now = time.ticks_ms()
                        double = (
                            self.editing is None
                            and self._last_click[1] == target
                            and time.ticks_diff(now, self._last_click[0]) < 420
                        )
                        self._last_click = (now, target)
                        self.commit()
                        self.sel = target
                        self._ensure_visible()
                        if double:
                            self._start_edit(mode="text")
                        return True

        if ev.type == pygame.KEYDOWN:
            k = ev.key
            ctrl = ui.ctrl(ev)
            sh = ui.shift(ev)

            if ctrl:
                if k == pygame.K_s:
                    if sh:
                        self.ask_save()
                    else:
                        self.save()
                    return True
                if k == pygame.K_o:
                    self.ask_open()
                    return True
                if k == pygame.K_n:
                    self.new_sheet()
                    return True
                if k == pygame.K_c:
                    if self.editing is not None:
                        clipboard.set(self.editing)
                        self.msg = "Copiado texto"
                    else:
                        self._copy_cell()
                    return True
                if k == pygame.K_x:
                    if self.editing is not None:
                        clipboard.set(self.editing)
                        self.editing, self.cursor = "", 0
                    else:
                        self._cut_cell()
                    return True
                if k == pygame.K_v:
                    self._paste_cell()
                    return True
                if k == pygame.K_HOME:
                    self.commit()
                    self.sel = (0, 0)
                    self._ensure_visible()
                    return True

            if k == pygame.K_RETURN:
                self.commit()
                self._move_sel(0, -1 if sh else 1)
                return True

            if k == pygame.K_TAB:
                self.commit()
                self._move_sel(-1 if sh else 1, 0)
                return True

            if k == pygame.K_ESCAPE:
                if self.editing is not None:
                    self.editing = None
                    return True
                return False

            if k == pygame.K_F2:
                if self.editing is None:
                    self._start_edit(mode="text")
                else:
                    self.edit_mode = "text"
                return True

            if self.editing is not None:
                if k == pygame.K_LEFT:
                    if self.edit_mode == "text":
                        self.cursor = max(0, self.cursor - 1)
                    else:
                        self.commit()
                        self._move_sel(-1, 0)
                    return True
                if k == pygame.K_RIGHT:
                    if self.edit_mode == "text":
                        self.cursor = min(len(self.editing), self.cursor + 1)
                    else:
                        self.commit()
                        self._move_sel(1, 0)
                    return True
                if k in (pygame.K_UP, pygame.K_DOWN):
                    self.commit()
                    self._move_sel(0, -1 if k == pygame.K_UP else 1)
                    return True
                if k == pygame.K_HOME:
                    self.cursor = 0
                    return True
                if k == pygame.K_END:
                    self.cursor = len(self.editing)
                    return True
                if k == pygame.K_BACKSPACE:
                    if self.cursor > 0:
                        self.editing = self.editing[:self.cursor - 1] + self.editing[self.cursor:]
                        self.cursor -= 1
                    return True
                if k == pygame.K_DELETE:
                    if self.cursor < len(self.editing):
                        self.editing = self.editing[:self.cursor] + self.editing[self.cursor + 1:]
                    return True
                if ui.is_text_key(ev):
                    self.editing = self.editing[:self.cursor] + ev.unicode + self.editing[self.cursor:]
                    self.cursor += len(ev.unicode)
                    return True
                return False

            # Navigation & quick edit when not editing
            moves = {
                pygame.K_UP: (0, -1),
                pygame.K_DOWN: (0, 1),
                pygame.K_LEFT: (-1, 0),
                pygame.K_RIGHT: (1, 0),
                pygame.K_PAGEUP: (0, -max(1, self._vis_rows() - 1)),
                pygame.K_PAGEDOWN: (0, max(1, self._vis_rows() - 1)),
            }
            if k in moves:
                dx, dy = moves[k]
                self._move_sel(dx, dy)
                return True
            if k == pygame.K_HOME:
                self.sel = (0, self.sel[1])
                self._ensure_visible()
                return True
            if k == pygame.K_END:
                used_c = [cc for cc, rr in self.cells if rr == self.sel[1]]
                self.sel = (max(used_c) if used_c else 0, self.sel[1])
                self._ensure_visible()
                return True
            if k == pygame.K_DELETE:
                self._clear_cell()
                return True
            if k == pygame.K_BACKSPACE:
                cur = self.cells.get(self.sel, "")
                self._start_edit(cur[:-1], mode="text")
                return True
            if ui.is_text_key(ev):
                self._start_edit(ev.unicode, mode="quick")
                return True
            return False

        return self.form.event(ev, pos)

    def close(self):
        self.commit()
        return True
