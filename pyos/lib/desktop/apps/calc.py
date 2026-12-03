# Calculator: macOS Liquid Glass calculator with keyboard, clipboard, and safe math.
# "Cientifica" adds trigonometry (degrees or radians), logarithms, powers,
# roots and factorials; "Historial" lists the last results to reuse them
# (Ctrl+H). Keys: digits, + - * / ^ ! % = Enter, Backspace, Esc.
import math
import time
import pygame
from desktop import theme as T, ui, glass
from desktop.wm import App

LAYOUT = (
    ("C", "util"), ("±", "util"), ("%", "util"), ("÷", "op"),
    ("7", "digit"), ("8", "digit"), ("9", "digit"), ("×", "op"),
    ("4", "digit"), ("5", "digit"), ("6", "digit"), ("-", "op"),
    ("1", "digit"), ("2", "digit"), ("3", "digit"), ("+", "op"),
    ("0", "digit"), (".", "digit"), ("⌫", "util"), ("=", "op"),
)

# scientific keys, in rows of three, shown left of the basic ones
SCI_LAYOUT = (
    ("sin", "fn"), ("cos", "fn"), ("tan", "fn"),
    ("ln", "fn"), ("log", "fn"), ("π", "fn"),
    ("√", "fn"), ("x²", "fn"), ("x^y", "op"),
    ("1/x", "fn"), ("n!", "fn"), ("e", "fn"),
    ("10^x", "fn"), ("e^x", "fn"), ("Rad", "fn"),
)

_KEY_NORMALIZE = {
    "*": "×",
    "/": "÷",
    "<-": "⌫",
    "AC": "C",
    "c": "C",
    ",": ".",
    "^": "x^y",
    "!": "n!",
    "\r": "=",
    "\n": "=",
}


def _build_kp_map():
    m = {}
    pairs = (
        ("K_KP0", "0"), ("K_KP1", "1"), ("K_KP2", "2"), ("K_KP3", "3"), ("K_KP4", "4"),
        ("K_KP5", "5"), ("K_KP6", "6"), ("K_KP7", "7"), ("K_KP8", "8"), ("K_KP9", "9"),
        ("K_KP_PERIOD", "."), ("K_KP_PLUS", "+"), ("K_KP_MINUS", "-"),
        ("K_KP_MULTIPLY", "×"), ("K_KP_DIVIDE", "÷"), ("K_KP_ENTER", "="), ("K_KP_EQUALS", "="),
    )
    for attr, val in pairs:
        code = getattr(pygame, attr, None)
        if code is not None:
            m[code] = val
    return m


_KP_MAP = _build_kp_map()


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _to_num(s):
    if not s or s in ("-", ".", "-.", "Error"):
        return 0.0
    return float(s)


def _fmt(v):
    if math.isnan(v) or math.isinf(v):
        return "Error"
    if v == 0:
        return "0"
    if isinstance(v, int) or (abs(v) < 1e12 and v == int(v)):
        return str(int(v))
    s = "%.12g" % v
    if "." in s and "e" not in s and "E" not in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def _apply(lhs, op, rhs):
    try:
        if op == "+":
            res = lhs + rhs
        elif op == "-":
            res = lhs - rhs
        elif op == "×":
            res = lhs * rhs
        elif op == "÷":
            if rhs == 0:
                return False, 0.0
            res = lhs / rhs
        elif op == "^":
            if lhs == 0 and rhs < 0:
                return False, 0.0
            res = lhs ** rhs
            if isinstance(res, complex):
                return False, 0.0
        else:
            return False, 0.0
        if math.isnan(res) or math.isinf(res):
            return False, 0.0
        return True, res
    except (OverflowError, ZeroDivisionError, ValueError, TypeError):
        return False, 0.0


def _unary(name, v, degrees):
    """(ok, value) of a scientific key applied to v."""
    try:
        if name in ("sin", "cos", "tan"):
            x = v * math.pi / 180.0 if degrees else v
            if name == "tan" and degrees and abs((v % 180) - 90) < 1e-9:
                return False, 0.0
            res = getattr(math, name)(x)
            if abs(res) < 1e-12:
                res = 0.0
            elif abs(res - round(res)) < 1e-12:
                res = float(round(res))
        elif name == "ln":
            res = math.log(v)
        elif name == "log":
            res = math.log(v) / math.log(10)
            if abs(res - round(res)) < 1e-12:
                res = float(round(res))
        elif name == "√":
            if v < 0:
                return False, 0.0
            res = math.sqrt(v)
        elif name == "x²":
            res = v * v
        elif name == "1/x":
            if v == 0:
                return False, 0.0
            res = 1.0 / v
        elif name == "n!":
            if v < 0 or v != int(v) or v > 170:
                return False, 0.0
            res = 1
            for i in range(2, int(v) + 1):
                res *= i
            if res > 10 ** 15:
                res = float(res)
        elif name == "10^x":
            res = 10.0 ** v
        elif name == "e^x":
            res = math.exp(v)
        else:
            return False, 0.0
        if isinstance(res, float) and (math.isnan(res) or math.isinf(res)):
            return False, 0.0
        return True, res
    except (OverflowError, ZeroDivisionError, ValueError):
        return False, 0.0


def _palette():
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        return {
            "bg": (0, 0, 0),
            "card_bg": (0, 0, 0),
            "card_border": (255, 255, 255),
            "expr": (230, 230, 120),
            "val": (255, 255, 255),
            "err": (255, 95, 87),
            "util": ((0, 0, 0), (48, 48, 48), (90, 90, 90), (255, 255, 255), (230, 230, 120)),
            "digit": ((0, 0, 0), (48, 48, 48), (90, 90, 90), (255, 255, 255), (255, 255, 255)),
            "op": ((0, 0, 0), (56, 44, 0), (96, 76, 0), (255, 255, 0), (255, 255, 0)),
            "op_active": ((255, 255, 0), (255, 255, 255), (0, 0, 0)),
            "badge_bg": (255, 255, 0),
            "badge_fg": (0, 0, 0),
            "sheen": False,
        }
    if mode == "oscuro":
        return {
            "bg": (28, 30, 38),
            "card_bg": (20, 22, 29),
            "card_border": (60, 66, 80),
            "expr": T.MUTED,
            "val": (244, 246, 252),
            "err": T.RED,
            "util": ((80, 84, 96), (98, 103, 118), (118, 124, 140), (96, 102, 116), (244, 246, 252)),
            "digit": ((50, 54, 66), (66, 71, 86), (82, 88, 106), (66, 72, 86), (244, 246, 252)),
            "op": ((246, 148, 24), (255, 168, 56), (214, 122, 14), None, (255, 255, 255)),
            "op_active": ((246, 248, 252), (246, 148, 24), (234, 128, 12)),
            "badge_bg": (58, 66, 86),
            "badge_fg": (232, 238, 250),
            "sheen": True,
        }
    return {
        "bg": T.WIN_BG,
        "card_bg": (255, 255, 255),
        "card_border": T.FIELD_BORDER,
        "expr": T.MUTED,
        "val": T.TEXT,
        "err": T.RED,
        "util": ((216, 221, 230), (202, 208, 220), (186, 193, 208), (194, 200, 214), T.TEXT),
        "digit": ((255, 255, 255), (236, 240, 248), (218, 224, 236), (206, 212, 224), T.TEXT),
        "op": ((245, 146, 22), (255, 166, 52), (216, 122, 14), None, (255, 255, 255)),
        "op_active": ((255, 255, 255), (245, 146, 22), (228, 126, 12)),
        "badge_bg": T.SELECT,
        "badge_fg": T.ACCENT,
        "sheen": True,
    }


class _KeyAlias:
    """Expose legacy button labels (*, /, <-) for automation/robot hooks."""

    def __init__(self, label, rect):
        self.label = label
        self.rect = rect


class _CalcButton(ui.Widget):
    """macOS Liquid Glass pill button for digits, utilities, and operators."""

    def __init__(self, rect, label, kind, on_click, app):
        ui.Widget.__init__(self, rect)
        self.label = label
        self.kind = kind
        self.on_click = on_click
        self.app = app
        self.hover = False
        self.down = False

    def _draw_backspace(self, surf, cx, cy, color):
        pts = (
            (cx - 10, cy),
            (cx - 4, cy - 6),
            (cx + 9, cy - 6),
            (cx + 9, cy + 6),
            (cx - 4, cy + 6),
        )
        pygame.draw.polygon(surf, color, pts, 2)
        pygame.draw.line(surf, color, (cx - 1, cy - 3), (cx + 5, cy + 3), 2)
        pygame.draw.line(surf, color, (cx - 1, cy + 3), (cx + 5, cy - 3), 2)

    def draw(self, surf):
        r = self.rect
        pal = _palette()
        pressed = self.down or (self.app._flash_key == self.label)
        active_op = (
            self.kind == "op"
            and self.label != "="
            and (self.app.op == self.label or (self.app.op == "^" and self.label == "x^y"))
            and self.app._awaiting_rhs
            and not self.app.just_evaled
        )

        if active_op and not pressed:
            fill, border, fg = pal["op_active"]
        else:
            norm, hov, dn, border, fg = pal[self.kind]
            fill = dn if pressed else (hov if self.hover else norm)

        rad = min(r.w // 2, r.h // 2, 24)
        ui.box(surf, r, fill, border, rad)

        if pal["sheen"] and not active_op and r.w > 16 and r.h > 12:
            inset = max(6, rad // 2)
            hi = tuple(min(255, c + (36 if self.kind == "op" else 14)) for c in fill)
            pygame.draw.line(surf, hi, (r.x + inset, r.y + 1), (r.right - inset - 1, r.y + 1))

        if self.label == "⌫":
            self._draw_backspace(surf, r.centerx, r.centery, fg)
            return

        if self.kind == "op":
            f = ui.font(20, bold=True)
        elif self.kind == "util":
            f = ui.font(15, bold=True)
        else:
            f = ui.font(17, bold=False)

        ty = r.y + (r.h - f.get_height()) // 2
        ui.text(surf, self.label, r.centerx, ty, fg, f, r.w - 8, center=True)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            self.down = True
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.down:
            self.down = False
            if ui.inside(self.rect, pos) and self.on_click:
                self.on_click()
            return True
        return False


class Calculator(App):
    title = "Calculadora"
    size = (300, 396)
    resizable = True

    def __init__(self, win):
        App.__init__(self, win)
        self.sci = False
        self.degrees = True
        self.history = []          # [(expression, result)], newest last
        self.expr = ""
        self.current = "0"
        self.result = "0"
        self.ans = 0
        self.acc = None
        self.op = None
        self.last_op = None
        self.last_rhs = None
        self.fresh = True
        self.just_evaled = False
        self._awaiting_rhs = False
        self._flash_key = None
        self._flash_at = 0
        self._copied_at = None

        self.card_rect = pygame.Rect(12, 10, 276, 90)
        self.form = ui.Form()
        self._buttons = {}
        for label, kind in LAYOUT:
            btn = _CalcButton((0, 0, 40, 40), label, kind, lambda k=label: self.press(k), self)
            self.form.add(btn)
            self._buttons[label] = btn

        for label, kind in SCI_LAYOUT:
            btn = _CalcButton((0, 0, 40, 40), label, "util" if kind == "fn" else "op",
                              lambda k=label: self.press(k), self)
            btn.visible = False
            self.form.add(btn)
            self._buttons[label] = btn
        self._mode_rect = pygame.Rect(0, 0, 10, 10)
        self._hist_rect = pygame.Rect(0, 0, 10, 10)

        self._aliases = [
            _KeyAlias("*", self._buttons["×"].rect),
            _KeyAlias("/", self._buttons["÷"].rect),
            _KeyAlias("<-", self._buttons["⌫"].rect),
        ]
        self._layout(self.win.w, self.win.h)

    def _layout(self, w, h):
        pad = 12
        gap = 8
        card_h = max(68, min(104, int(h * 0.24)))
        self.card_rect = pygame.Rect(pad, 10, max(120, w - 2 * pad), card_h)

        f = ui.font(11, bold=True)
        mw = ui.width("Basica", f) + 16
        self._mode_rect = pygame.Rect(self.card_rect.x + 10, self.card_rect.y + 8, mw, f.get_height() + 6)
        self._hist_rect = pygame.Rect(self._mode_rect.right + 6, self._mode_rect.y,
                                      ui.width("Historial", f) + 16, self._mode_rect.h)

        top = self.card_rect.bottom + 12
        ncols = 7 if self.sci else 4
        avail_w = max(120, w - 2 * pad - (ncols - 1) * gap)
        avail_h = max(120, h - top - pad - 4 * gap)
        bw = avail_w // ncols
        bh = avail_h // 5
        rem_x = (w - 2 * pad - (bw * ncols + gap * (ncols - 1))) // 2
        x0 = pad + max(0, rem_x)
        for i, (label, _) in enumerate(SCI_LAYOUT):
            btn = self._buttons[label]
            btn.visible = self.sci
            col, row = i % 3, i // 3
            btn.rect = pygame.Rect(x0 + col * (bw + gap), top + row * (bh + gap), bw, bh)
        if self.sci:
            x0 += 3 * (bw + gap)

        for i, (label, _) in enumerate(LAYOUT):
            col, row = i % 4, i // 4
            bx = x0 + col * (bw + gap)
            by = top + row * (bh + gap)
            self._buttons[label].rect = pygame.Rect(bx, by, bw, bh)

        self._aliases[0].rect = self._buttons["×"].rect
        self._aliases[1].rect = self._buttons["÷"].rect
        self._aliases[2].rect = self._buttons["⌫"].rect

    def resized(self, w, h):
        self._layout(w, h)

    def toggle_sci(self):
        self.sci = not self.sci
        try:
            if self.sci:
                self._sci_extra = 3 * max(56, (self.win.w - 24) // 4 + 8)
                self.win.resize(self.win.w + self._sci_extra, self.win.h)
            else:
                self.win.resize(max(260, self.win.w - getattr(self, "_sci_extra", 0)), self.win.h)
        except Exception:
            pass
        self._layout(self.win.w, self.win.h)
        _sfx("click")

    def _remember(self, expr, value):
        self.history.append((expr.rstrip(" ="), _fmt(value)))
        if len(self.history) > 40:
            del self.history[0]

    def _recall(self, s):
        self.acc = None if self.op is None else self.acc
        self.current = s
        self.result = s
        self.fresh = True
        self.just_evaled = self.op is None
        self._awaiting_rhs = False
        _sfx("click")

    def show_history(self):
        from desktop import wm
        if not self.history:
            items = [("(sin calculos todavia)", lambda: None)]
        else:
            items = []
            for expr, res in reversed(self.history[-14:]):
                label = "%s = %s" % (expr, res)
                if len(label) > 44:
                    label = label[:41] + "..."
                items.append((label, lambda r=res: self._recall(r)))
            items += [None, ("Copiar el historial", self._copy_history),
                      ("Borrar el historial", lambda: self.history.clear())]
        mx, my = wm.wm.mouse
        wm.wm.context_menu((mx, my), items)

    def _copy_history(self):
        from desktop import clipboard
        clipboard.set("\n".join("%s = %s" % h for h in self.history))

    def _set_error(self):
        self.current = "Error"
        self.result = "Error"
        self.acc = None
        self.op = None
        self.last_op = None
        self.last_rhs = None
        self.fresh = True
        self.just_evaled = True
        self._awaiting_rhs = False
        _sfx("error")

    def press(self, k):
        k = _KEY_NORMALIZE.get(k, k)

        if k == "Rad":
            self.degrees = not self.degrees
            self._buttons["Rad"].label = "Rad" if self.degrees else "Deg"
            _sfx("click")
            return

        if k in ("π", "e"):
            v = math.pi if k == "π" else math.e
            if self.just_evaled or self.current == "Error":
                self.acc = None
                self.op = None
                self.expr = ""
                self.just_evaled = False
            self.current = self.result = _fmt(v)
            self.fresh = True
            self._awaiting_rhs = False
            _sfx("click")
            return

        if k in ("sin", "cos", "tan", "ln", "log", "√", "x²", "1/x", "n!", "10^x", "e^x"):
            if self.current == "Error":
                _sfx("error")
                return
            v = _to_num(self.current)
            ok, res = _unary(k, v, self.degrees)
            shown = {"x²": "sqr", "1/x": "1/", "n!": "fact", "10^x": "10^", "e^x": "e^"}.get(k, k)
            label = "%s(%s)" % (shown, _fmt(v))
            if not ok:
                self.expr = label
                self._set_error()
                return
            s = _fmt(res)
            prefix = "%s %s " % (_fmt(self.acc), self.op) if self.op is not None and self.acc is not None else ""
            self.expr = prefix + label + ("" if prefix else " =")
            if not prefix:
                self._remember(label, res)
            self.current = s
            self.result = s
            self.fresh = True
            self.just_evaled = not prefix
            self._awaiting_rhs = False
            if self.just_evaled:
                self.acc = None
                self.op = None
            self.ans = res
            _sfx("click")
            return

        if k == "x^y":
            k = "^"

        if k == "C":
            self.expr = ""
            self.current = "0"
            self.result = "0"
            self.acc = None
            self.op = None
            self.last_op = None
            self.last_rhs = None
            self.fresh = True
            self.just_evaled = False
            self._awaiting_rhs = False
            _sfx("click")
            return

        if k == "⌫":
            if self.current == "Error":
                self.press("C")
                return
            if self.just_evaled:
                self.expr = ""
                self.current = "0"
                self.result = "0"
                self.fresh = True
                self.just_evaled = False
                self._awaiting_rhs = False
            elif self.fresh:
                self.current = "0"
                self.result = "0"
            elif len(self.current) <= 1 or (len(self.current) == 2 and self.current.startswith("-")):
                self.current = "0"
                self.result = "0"
                self.fresh = True
            else:
                self.current = self.current[:-1]
                self.result = self.current
            _sfx("click")
            return

        if k in "0123456789":
            if self.current == "Error" or self.just_evaled:
                self.acc = None
                self.op = None
                self.expr = ""
                self.just_evaled = False
                self.current = k
                self.fresh = (k == "0")
            elif self.fresh:
                self.current = k
                self.fresh = (k == "0")
            else:
                digits = len(self.current.lstrip("-").replace(".", ""))
                if digits < 16:
                    if self.current == "0":
                        self.current = k
                    elif self.current == "-0":
                        self.current = "-" + k
                    else:
                        self.current += k
            self._awaiting_rhs = False
            self.result = self.current
            _sfx("click")
            return

        if k == ".":
            if self.current == "Error" or self.just_evaled:
                self.acc = None
                self.op = None
                self.expr = ""
                self.just_evaled = False
                self.current = "0."
                self.fresh = False
            elif self.fresh:
                self.current = "0."
                self.fresh = False
            elif "." not in self.current:
                self.current += "."
            self._awaiting_rhs = False
            self.result = self.current
            _sfx("click")
            return

        if k == "±":
            if self.current == "Error":
                _sfx("error")
                return
            if self.current not in ("0", "0.0"):
                self.current = self.current[1:] if self.current.startswith("-") else "-" + self.current
                self.result = self.current
            self._awaiting_rhs = False
            if self.just_evaled:
                self.expr = ""
                self.just_evaled = False
            _sfx("click")
            return

        if k == "%":
            if self.current == "Error":
                _sfx("error")
                return
            val = _to_num(self.current)
            if self.acc is not None and self.op in ("+", "-"):
                val = self.acc * (val / 100.0)
            else:
                val = val / 100.0
            s = _fmt(val)
            if s == "Error":
                self._set_error()
                return
            self.current = s
            self.result = s
            self.fresh = True
            self._awaiting_rhs = False
            if self.just_evaled:
                self.expr = ""
                self.just_evaled = False
            _sfx("click")
            return

        if k in ("+", "-", "×", "÷", "^"):
            if self.current == "Error":
                _sfx("error")
                return
            cur_val = _to_num(self.current)
            if self.op is not None and not self._awaiting_rhs:
                ok, res_val = _apply(self.acc, self.op, cur_val)
                if not ok:
                    self._set_error()
                    return
                s = _fmt(res_val)
                self.acc = res_val
                self.current = s
                self.result = s
                self.ans = res_val
            else:
                self.acc = cur_val
            self.op = k
            self.fresh = True
            self.just_evaled = False
            self._awaiting_rhs = True
            self.expr = "%s %s" % (_fmt(self.acc), k)
            _sfx("click")
            return

        if k == "=":
            if self.current == "Error":
                _sfx("error")
                return
            if self.op is not None:
                lhs = self.acc
                rhs = _to_num(self.current)
                op = self.op
                ok, res_val = _apply(lhs, op, rhs)
                self.expr = "%s %s %s =" % (_fmt(lhs), op, _fmt(rhs))
                if not ok:
                    self._set_error()
                    return
                s = _fmt(res_val)
                self._remember(self.expr, res_val)
                self.current = s
                self.result = s
                self.ans = res_val
                self.last_op = op
                self.last_rhs = rhs
                self.acc = None
                self.op = None
                self.fresh = True
                self.just_evaled = True
                self._awaiting_rhs = False
                _sfx("click")
                return

            if self.last_op is not None and self.last_rhs is not None:
                lhs = _to_num(self.current)
                op = self.last_op
                rhs = self.last_rhs
                ok, res_val = _apply(lhs, op, rhs)
                self.expr = "%s %s %s =" % (_fmt(lhs), op, _fmt(rhs))
                if not ok:
                    self._set_error()
                    return
                s = _fmt(res_val)
                self.current = s
                self.result = s
                self.ans = res_val
                self.fresh = True
                self.just_evaled = True
                self._awaiting_rhs = False
                _sfx("click")
                return

            val = _to_num(self.current)
            s = _fmt(val)
            self.current = s
            self.result = s
            self.ans = val
            self.fresh = True
            self.just_evaled = True
            self._awaiting_rhs = False
            _sfx("click")
            return

        _sfx("error")

    def _copy_result(self):
        try:
            from desktop import clipboard
            clipboard.set(self.result)
            self._copied_at = time.ticks_ms()
            _sfx("click")
        except Exception:
            _sfx("error")

    def _paste_number(self):
        try:
            from desktop import clipboard
            raw = clipboard.get().strip().replace(",", ".")
            if not raw:
                return False
            val = float(raw)
            s = _fmt(val)
            if s == "Error":
                _sfx("error")
                return True
            if self.just_evaled or self.current == "Error":
                self.acc = None
                self.op = None
                self.expr = ""
                self.just_evaled = False
            self.current = s
            self.result = s
            self.fresh = False
            self._awaiting_rhs = False
            _sfx("click")
            return True
        except Exception:
            _sfx("error")
            return True

    def _pick_value_font(self, text, max_w):
        for size in (34, 28, 24, 20, 16, 13):
            f = ui.font(size, bold=True)
            if ui.width(text, f) <= max_w:
                return f, text
        f = ui.font(13, bold=True)
        return f, ui.fit(text, max_w, f)

    def tick(self, now_ms):
        dirty = False
        if self._flash_key is not None and time.ticks_diff(now_ms, self._flash_at) >= 95:
            self._flash_key = None
            dirty = True
        if self._copied_at is not None and time.ticks_diff(now_ms, self._copied_at) >= 1200:
            self._copied_at = None
            dirty = True
        return dirty

    def draw(self, surf):
        pal = _palette()
        surf.fill(pal["bg"])

        cr = self.card_rect
        ui.box(surf, cr, pal["card_bg"], pal["card_border"], 14)
        if pal["sheen"] and cr.w > 24 and cr.h > 20:
            surf.blit(glass.panel(cr.w, cr.h, radius=14, alpha=34, border=False), cr.topleft)

        inner_w = max(40, cr.w - 28)
        pf = ui.font(11, bold=True)
        for rect, label, on in ((self._mode_rect, "Basica" if self.sci else "Cientifica", self.sci),
                                (self._hist_rect, "Historial", False)):
            ui.box(surf, rect, pal["badge_bg"] if on else pal["card_bg"], pal["card_border"], rect.h // 2)
            ui.text(surf, label, rect.centerx, rect.y + 3, pal["badge_fg"] if on else pal["expr"], pf,
                    rect.w - 6, center=True)
        badge_w = self._hist_rect.right - cr.x - 4
        if self._copied_at is not None:
            bf = ui.font(11, bold=True)
            label = "Copiado"
            bw = ui.width(label, bf) + 14
            bh = bf.get_height() + 4
            bx, by = self._hist_rect.right + 6, cr.y + 10
            ui.box(surf, (bx, by, bw, bh), pal["badge_bg"], None, bh // 2)
            ui.text(surf, label, bx + 7, by + 2, pal["badge_fg"], bf)
            badge_w += bw + 8

        if self.expr:
            ef = ui.font(12)
            expr_max = max(24, inner_w - badge_w)
            es = ui.fit(self.expr, expr_max, ef)
            ew = ui.width(es, ef)
            ui.text(surf, es, cr.right - 14 - ew, cr.y + (30 if self.sci and ew > inner_w - badge_w - 20 else 11),
                    pal["expr"], ef)

        vf, shown = self._pick_value_font(self.result, inner_w)
        vw = ui.width(shown, vf)
        vy = cr.bottom - vf.get_height() - max(10, (cr.h - 32 - vf.get_height()) // 2)
        fg = pal["err"] if self.result == "Error" else pal["val"]
        ui.text(surf, shown, cr.right - 14 - vw, max(cr.y + 28, vy), fg, vf)

        self.form.draw(surf)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            if self._mode_rect.collidepoint(pos):
                self.toggle_sci()
                return True
            if self._hist_rect.collidepoint(pos):
                self.show_history()
                return True
        if ev.type == pygame.KEYDOWN:
            if ui.ctrl(ev):
                if ev.key == pygame.K_c:
                    self._copy_result()
                    return True
                if ev.key == pygame.K_h:
                    self.show_history()
                    return True
                if ev.key == pygame.K_v:
                    return self._paste_number()
                return False

            btn = None
            if ev.key == pygame.K_RETURN or ev.key == getattr(pygame, "K_KP_ENTER", -1):
                btn = "="
            elif ev.key == pygame.K_BACKSPACE:
                btn = "⌫"
            elif ev.key in (pygame.K_ESCAPE, pygame.K_DELETE):
                btn = "C"
            elif ev.unicode:
                ch = ev.unicode
                if ch in "0123456789+-*/%=.,^!" or ch in ("c", "C"):
                    btn = _KEY_NORMALIZE.get(ch, ch)
            if btn is None:
                btn = _KP_MAP.get(ev.key)

            if btn is not None:
                self.press(btn)
                if btn in self._buttons:
                    self._flash_key = btn
                    self._flash_at = time.ticks_ms()
                return True
            return False

        return self.form.event(ev, pos)
