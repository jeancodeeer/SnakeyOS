# Calculadora: basic, scientific and programmer modes, a unit converter and a
# history. The mathematics is in media/calcengine.py; keys work like the buttons.
import pygame
from desktop import theme as T, ui, clipboard
from desktop.wm import App
from media import kit
from media import calcengine as E

ORANGE = (240, 143, 22)
OPC = (ORANGE, (255, 168, 56), (255, 255, 255))
BASIC = (("C", "%", "⌫", "÷"), ("7", "8", "9", "×"), ("4", "5", "6", "-"),
         ("1", "2", "3", "+"), ("±", "0", ".", "="))
SCI = (("sin", "cos", "tan", "DEG"), ("asin", "acos", "atan", "!"), ("ln", "log", "raíz", "^"),
       ("pi", "e", "(", ")"))
PROG = (("A", "B", "C ", "D"), ("E", "F", "(", ")"), ("AND", "OR", "XOR", "NOT"), ("<<", ">>", "mod", "C"),
        ("7", "8", "9", "÷"), ("4", "5", "6", "×"), ("1", "2", "3", "-"), ("0", "⌫", "=", "+"))
BASES = (("HEX", 16), ("DEC", 10), ("OCT", 8), ("BIN", 2))
OPERATORS = ("+", "-", "×", "÷", "^", "mod", "AND", "OR", "XOR", "<<", ">>")
CONV = (("7", "8", "9"), ("4", "5", "6"), ("1", "2", "3"), ("±", "0", "."), ("C", "⌫", "⇅"))


class Calculator(App):
    title = "Calculadora"
    size = (420, 600)

    def __init__(self, win):
        App.__init__(self, win)
        self.mode = 0               # básica, científica, programador, conversor
        self.expr = ""
        self.done = False           # expr is a result: a digit starts afresh
        self.error = ""
        self.above = ""             # the sum that gave the result
        self.degrees = True
        self.base = 10
        self.history = []           # (sum, result, was programmer)
        self.showing_history = False
        self.family, self.a, self.b = 0, 0, 1
        self.amount = "1"
        self.layout()

    # ---- the widgets of the current mode ----
    def layout(self):
        w, h = self.win.w, self.win.h
        self.form = ui.Form()
        add = self.form.add
        add(kit.Tabs((10, 8, w - 20, 28), ("Básica", "Científica", "Programador", "Conversor"),
                     lambda: self.mode, self.set_mode))
        if self.mode == 3:
            return self.layout_converter(w, h)
        dh = max(96, min(130, h // 5))
        self.card = pygame.Rect(10, 44, w - 20, dh)
        add(kit.Btn((self.card.x + 6, self.card.y + 6, 80, 24), label="Historial", flat=True,
                    on_click=self.toggle_history, active=lambda: self.showing_history))
        y = self.card.bottom + 8
        if self.showing_history:
            return self.layout_history(y, w, h)
        if self.mode == 2:
            for i, (name, base) in enumerate(BASES):
                add(_BaseRow((10, y + i * 22, w - 20, 21), self, name, base))
            y += 4 * 22 + 6
        rows = BASIC if self.mode != 2 else PROG
        if self.mode == 1:
            rows = SCI + BASIC
        self.grid(rows, pygame.Rect(10, y, w - 20, h - y - 10))

    def grid(self, rows, area):
        gap = 6
        n = len(rows)
        bh = (area.h - gap * (n - 1)) // n
        for j, row in enumerate(rows):
            bw = (area.w - gap * (len(row) - 1)) / len(row)
            for i, key in enumerate(row):
                rect = (area.x + int(i * (bw + gap)), area.y + j * (bh + gap), int(bw), bh)
                k = key.strip()
                if self.mode == 2 and (key == "C " or k in ("A", "B", "D", "E", "F")):
                    enabled = lambda: self.base == 16
                elif self.mode == 2 and k.isdigit():
                    enabled = lambda k=k: int(k) < self.base
                else:
                    enabled = None
                label = (lambda: "DEG" if self.degrees else "RAD") if k == "DEG" else {"⌫": "←", "⇅": "↔"}.get(k, k)
                op = k in ("÷", "×", "-", "+", "=") and self.mode != 3
                self.form.add(kit.Btn(rect, label=label, enabled=enabled, round=10,
                                      colors=OPC if op else None,
                                      on_click=lambda k=key: self.press(k)))

    def layout_history(self, y, w, h):
        self.hist = ui.ListBox((10, y, w - 20, h - y - 46), [], None, lambda item: self.recall())
        self.hist.items = [("%s = %s" % (s, r),) for s, r, p in reversed(self.history)]
        self.form.add(self.hist)
        self.form.add(kit.Btn((10, h - 38, (w - 26) // 2, 30), label="Usar resultado", primary=True,
                              on_click=self.recall, enabled=lambda: bool(self.history)))
        self.form.add(kit.Btn((16 + (w - 26) // 2, h - 38, (w - 26) // 2, 30), label="Borrar historial",
                              on_click=self.clear_history, enabled=lambda: bool(self.history)))

    def layout_converter(self, w, h):
        add = self.form.add
        cw = (w - 20 - 3 * 4) // 4
        for i, (name, units) in enumerate(E.UNITS):
            add(kit.Btn((10 + (i % 4) * (cw + 4), 44 + (i // 4) * 30, cw, 26), label=name,
                        active=lambda i=i: self.family == i, on_click=lambda i=i: self.set_family(i)))
        units = E.UNITS[self.family][1]
        half = (w - 26) // 2
        self.card = pygame.Rect(10, 108, w - 20, 74)
        y = self.card.bottom + 20
        rh = 26
        for side in (0, 1):
            for i, (name, f) in enumerate(units):
                add(kit.Btn((10 + side * (half + 6), y + i * rh, half, rh - 3), label=name,
                            active=lambda s=side, i=i: (self.b if s else self.a) == i,
                            on_click=lambda s=side, i=i: self.set_unit(s, i)))
        y += len(units) * rh + 8
        self.grid(CONV, pygame.Rect(10, y, w - 20, max(100, h - y - 10)))

    def resized(self, w, h):
        self.layout()

    def set_mode(self, m):
        if (m == 2) != (self.mode == 2):
            # carry an integer result across, drop anything else
            try:
                v = E.evaluate(self.expr, self.degrees, self.base if self.mode == 2 else None)
                self.expr = E.in_base(int(v), self.base) if m == 2 else str(int(v))
                self.done = True
            except (E.CalcError, ValueError, OverflowError):
                self.expr = ""
            self.above = self.error = ""
        self.mode = m
        self.showing_history = False
        self.layout()
        self.redraw()

    def set_family(self, i):
        self.family, self.a, self.b = i, 0, 1
        self.layout()
        self.redraw()

    def set_unit(self, side, i):
        if side:
            self.b = i
        else:
            self.a = i
        self.redraw()

    def toggle_history(self):
        self.showing_history = not self.showing_history
        self.layout()
        self.redraw()

    def recall(self):
        i = self.hist.selected
        if not self.history:
            return
        s, r, prog = self.history[-1 - (i if i >= 0 else 0)]
        if prog != (self.mode == 2):
            self.mode = 2 if prog else 0
            self.base = 10
        elif prog:
            self.base = 10
        self.expr, self.done, self.above, self.error = r, True, s, ""
        self.toggle_history()

    def clear_history(self):
        self.history = []
        self.layout()
        self.redraw()

    # ---- keys ----
    def press(self, k):
        self.error = ""
        if self.mode == 3:
            return self.press_converter(k)
        if k == "C ":                   # the hex digit, not "clear"
            k = "C_DIGIT"
        if k == "DEG":
            self.degrees = not self.degrees
        elif k == "C":
            self.expr, self.above, self.done = "", "", False
        elif k == "⌫":
            if self.done:
                self.expr, self.above, self.done = "", "", False
            else:
                for word in E.FUNCS:
                    if self.expr.endswith(word + "("):
                        self.expr = self.expr[:-len(word) - 1]
                        break
                else:
                    for word in E.WORDS:
                        if self.expr.endswith(word):
                            self.expr = self.expr[:-len(word)]
                            break
                    else:
                        self.expr = self.expr[:-1]
                self.expr = self.expr.rstrip()
        elif k == "=":
            self.equals()
        elif k == "±":
            e = self.expr
            if e.startswith("-(") and e.endswith(")"):
                self.expr = e[2:-1]
            elif e.startswith("-") and e[1:].replace(".", "").isdigit():
                self.expr = e[1:]
            elif e.replace(".", "").isdigit():
                self.expr = "-" + e
            elif e:
                self.expr = "-(" + e + ")"
        else:
            k = "C" if k == "C_DIGIT" else k
            word = k in ("AND", "OR", "XOR", "mod", "<<", ">>")
            operator = k in OPERATORS or k in ("!", "%")
            if self.done:
                if not operator:
                    self.expr = ""
                self.above, self.done = "", False
            if k in E.FUNCS:
                k += "("
            elif k == ".":
                tail = self.expr
                while tail and tail[-1].isdigit():
                    tail = tail[:-1]
                if tail.endswith("."):
                    return
                if not self.expr or not self.expr[-1].isdigit():
                    k = "0."
            elif k in OPERATORS and k != "-":
                # a second operator replaces the first
                e = self.expr.rstrip()
                for o in OPERATORS:
                    if e.endswith(o):
                        self.expr = e[:-len(o)].rstrip()
                        break
                if not self.expr:
                    self.expr = "0"
            if len(self.expr) < 120:
                self.expr += " %s " % k if word else (k + " " if k == "NOT" else k)
        self.redraw()

    def equals(self):
        if not self.expr or self.done:
            return
        base = self.base if self.mode == 2 else None
        try:
            v = E.evaluate(self.expr, self.degrees, base)
        except E.CalcError as e:
            self.error = str(e)
            kit.sfx("error")
            return
        shown = E.in_base(v, base) if base else E.fmt(v)
        self.history.append((self.expr, E.fmt(v), bool(base)))
        del self.history[:-60]
        self.above, self.expr, self.done = self.expr + " =", shown, True

    def press_converter(self, k):
        if k == "C":
            self.amount = ""
        elif k == "⌫":
            self.amount = self.amount[:-1]
        elif k == "±":
            self.amount = self.amount[1:] if self.amount.startswith("-") else "-" + self.amount
        elif k == "⇅":
            self.a, self.b = self.b, self.a
        elif len(self.amount) < 15 and (k != "." or "." not in self.amount):
            self.amount += k
        self.redraw()

    def converted(self):
        try:
            return E.fmt(E.convert(float(self.amount), self.family, self.a, self.b))
        except (ValueError, OverflowError):
            return "0"

    def value(self):
        """What the expression is worth right now, or None."""
        try:
            if self.expr:
                return E.evaluate(self.expr, self.degrees, self.base if self.mode == 2 else None)
        except E.CalcError:
            pass
        return None

    def set_base(self, base):
        v = self.value()
        self.base = base
        self.expr = E.in_base(v, base) if v is not None else ""
        self.done, self.above = v is not None, ""
        self.redraw()

    def copy(self):
        text = self.converted() if self.mode == 3 else (self.expr or "0")
        clipboard.set(text)
        self.above = "Copiado"
        self.redraw()

    def paste(self):
        text = (clipboard.get() or "").strip().replace("*", "×").replace("/", "÷")
        base = self.base if self.mode == 2 else None
        try:
            E.tokens(text, base)
        except E.CalcError:
            self.error = "El portapapeles no es una expresión"
            return self.redraw()
        if self.mode == 3:
            try:
                float(text)
                self.amount = text[:15]
            except ValueError:
                self.error = "El portapapeles no es un número"
        else:
            self.expr = (("" if self.done else self.expr) + text)[:120]
            self.done = False
        self.redraw()

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if ui.ctrl(ev):
                if k == pygame.K_c:
                    self.copy()
                elif k == pygame.K_v:
                    self.paste()
                elif k == pygame.K_h and self.mode != 3:
                    self.toggle_history()
                else:
                    return False
                return True
            if k in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", pygame.K_RETURN)):
                self.press("=")
            elif k == pygame.K_BACKSPACE:
                self.press("⌫")
            elif k == pygame.K_ESCAPE or k == getattr(pygame, "K_DELETE", -1):
                if self.showing_history:
                    self.toggle_history()
                else:
                    self.press("C")
            else:
                c = ev.unicode
                c = {"*": "×", "x": "×", "/": "÷", ",": "."}.get(c, c)
                if c == "=":
                    self.press("=")
                elif c and self.mode == 2:
                    u = c.upper()
                    if u in "0123456789ABCDEF"[:self.base]:
                        self.press("C " if u == "C" else u)
                    elif c in "+-×÷()":
                        self.press(c)
                    elif c in "&|<>":
                        self.press({"&": "AND", "|": "OR", "<": "<<", ">": ">>"}[c])
                    else:
                        return False
                elif c and c in "0123456789.+-×÷^!%()e":
                    self.press(c)
                elif c == "p":
                    self.press("pi")
                else:
                    return False
            return True
        return self.form.event(ev, pos)

    # ---- drawing ----
    def draw(self, surf):
        surf.fill(T.WIN_BG)
        c = self.card
        ui.box(surf, c, T.FIELD, T.FIELD_BORDER, 12)
        if self.mode == 3:
            units = E.UNITS[self.family][1]
            self.line(surf, "%s %s =" % (self.amount or "0", units[self.a][0]), c.y + 10, ui.font(13), T.MUTED)
            self.line(surf, "%s %s" % (self.converted(), units[self.b][0]), c.y + 32, None, T.TEXT)
            ui.text(surf, "De", c.x + 4, c.bottom + 3, T.MUTED, ui.font(11, True))
            ui.text(surf, "A", c.centerx + 7, c.bottom + 3, T.MUTED, ui.font(11, True))
        else:
            self.line(surf, self.above, c.y + 34, ui.font(13), T.MUTED)
            shown = self.expr or "0"
            self.line(surf, shown, c.bottom - 70, None, T.TEXT)
            if self.error:
                self.line(surf, self.error, c.bottom - 18, ui.font(12), T.RED)
            elif not self.done and self.expr:
                v = self.value()
                if v is not None:
                    self.line(surf, "= " + (E.in_base(v, self.base) if self.mode == 2 else E.fmt(v)),
                              c.bottom - 18, ui.font(12), T.MUTED)
        self.form.draw(surf)
        if self.showing_history and not self.history:
            ui.text(surf, "Todavía no hay operaciones", self.hist.rect.centerx, self.hist.rect.y + 30, T.MUTED,
                    center=True)

    def line(self, surf, text, y, f, color):
        """Right-aligned in the display, the biggest font that fits, else its end."""
        if not text:
            return
        c = self.card
        room = c.w - 24
        if f is None:
            for size in (44, 32, 24, 18):
                f = ui.font(size, True)
                if ui.width(text, f) <= room:
                    break
        while len(text) > 2 and ui.width(text, f) > room:
            text = "…" + text[2:]
        ui.text(surf, text, c.right - 12 - ui.width(text, f), y, color, f)


class _BaseRow(ui.Widget):
    """The value in one base; a click types in that base."""

    def __init__(self, rect, app, name, base):
        ui.Widget.__init__(self, rect)
        self.app, self.name, self.base = app, name, base

    def draw(self, surf):
        on = self.app.base == self.base
        if on:
            ui.box(surf, self.rect, T.SELECT, None, 6)
        v = self.app.value()
        s = E.in_base(v if v is not None else 0, self.base)
        f = ui.font(13, mono=True)
        ui.text(surf, self.name, self.rect.x + 8, self.rect.y + 3, T.ACCENT if on else T.MUTED, ui.font(11, True))
        while len(s) > 2 and ui.width(s, f) > self.rect.w - 60:
            s = "…" + s[2:]
        ui.text(surf, s, self.rect.x + 48, self.rect.y + 3, T.TEXT, f)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            self.app.set_base(self.base)
            return True
        return False
