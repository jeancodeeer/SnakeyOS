# Configuración: every setting of SnakeyOS, grouped like in other systems.
#
# A list of sections on the left; on the right, the section's settings.
# Each setting is a row: a title, a short explanation, and a control:
#   Dropdown a button that opens the list of options
#   Choice   a few buttons, one of them chosen (theme, resolution...)
#   Toggle   on / off
#   Slider   a number between two limits (volume, pointer speed...)
# Changing one saves it (pyos/settings.py) and applies it at once.
import time
import pygame
from desktop import theme as T, ui
from desktop.wm import App
from pyos import settings as S

ROW_H = 58
SIDE_W = 190
HEADER_H = 56
FOOTER_H = 28
SECTIONS = ["Pantalla", "Personalización", "Sonido", "Ratón y teclado", "Atajos de teclado", "Fecha y hora",
            "Red", "Usuarios", "Accesibilidad", "Notificaciones", "Privacidad", "Almacenamiento", "Energía",
            "Avanzado", "Acerca de"]
SIDE_TOP = 48        # the search field sits above the section list
ITEM_H = 32
RESULT_H = 48
REVERT_MS = 15000


def plain(s):
    """Lower case without accents, so searching "raton" finds "Ratón"."""
    s = s.lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        s = s.replace(a, b)
    return s


def _sfx(name, priority=False):
    try:
        from desktop import sounds
        sounds.play(name, priority=priority)
    except Exception:
        pass


# ---- the three kinds of control ----

class Choice(ui.Widget):
    def __init__(self, rect, key, options, labels=None, after=None):
        ui.Widget.__init__(self, rect)
        self.key, self.options = key, list(options)
        self.labels = labels or [str(o) for o in self.options]
        self.after = after
        self.hover = None

    def spots(self):
        f = ui.font(12)
        pad, gap = 18, 4
        widths = [ui.width(label, f) + pad for label in self.labels]
        total = sum(widths) + gap * max(0, len(widths) - 1)
        if total > self.rect.w and widths:
            pad, gap = 10, 3
            widths = [ui.width(label, f) + pad for label in self.labels]
        x = self.rect.x
        for opt, label, w in zip(self.options, self.labels, widths):
            yield opt, label, pygame.Rect(x, self.rect.y, w, self.rect.h)
            x += w + gap

    def draw(self, surf):
        current = S.get(self.key)
        f = ui.font(12)
        contrast = getattr(T, "mode", "claro") == "contraste"
        for i, (opt, label, r) in enumerate(self.spots()):
            on = opt == current
            if on:
                fill = T.ACCENT
                border = T.FIELD_BORDER if contrast else None
                fg = T.ACCENT_TEXT
            elif i == self.hover:
                fill = T.BUTTON_HI
                border = T.FIELD_BORDER
                fg = T.TEXT
            else:
                fill = T.BUTTON
                border = T.FIELD_BORDER
                fg = T.TEXT
            ui.box(surf, r, fill, border, 6)
            if on and not contrast and r.w > 10 and r.h > 8:
                hi = tuple(min(255, c + 36) for c in T.ACCENT[:3])
                pygame.draw.line(surf, hi, (r.x + 5, r.y + 1), (r.right - 6, r.y + 1))
            ui.text(surf, label, r.centerx, r.y + (r.h - f.get_height()) // 2, fg, f,
                    max_w=max(8, r.w - 6), center=True)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nh = None
            if pos is not None and self.rect.collidepoint(pos):
                for i, (_, _, r) in enumerate(self.spots()):
                    if r.collidepoint(pos):
                        nh = i
                        break
            if nh != self.hover:
                self.hover = nh
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            for opt, _, r in self.spots():
                if r.collidepoint(pos):
                    changed = (opt != S.get(self.key))
                    S.set(self.key, opt)
                    if changed:
                        _sfx("click")
                    if self.after:
                        self.after()
                    return True
        return False


class Toggle(ui.Widget):
    def __init__(self, rect, key, after=None):
        ui.Widget.__init__(self, rect)
        self.key, self.after = key, after
        self.hover = False

    def draw(self, surf):
        on = bool(S.get(self.key))
        r = self.rect
        contrast = getattr(T, "mode", "claro") == "contraste"
        if on:
            fill = T.ACCENT
            border = T.FIELD_BORDER if contrast else None
        else:
            fill = T.SELECT if self.hover else T.BUTTON_HI
            border = T.FIELD_BORDER
        ui.box(surf, r, fill, border, r.h // 2)
        knob = r.h - 6
        x = r.right - knob - 3 if on else r.x + 3
        pygame.draw.circle(surf, T.ACCENT_TEXT, (x + knob // 2, r.centery), knob // 2)
        f = ui.font(12)
        ui.text(surf, "Sí" if on else "No", r.right + 10, r.y + (r.h - f.get_height()) // 2,
                T.TEXT if on else T.MUTED, f)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = pos is not None and self.rect.collidepoint(pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None and self.rect.collidepoint(pos):
            S.set(self.key, not S.get(self.key))
            _sfx("click")
            if self.after:
                self.after()
            return True
        return False


class Slider(ui.Widget):
    def __init__(self, rect, key, lo, hi, step=1, unit=""):
        ui.Widget.__init__(self, rect)
        self.key, self.lo, self.hi, self.step, self.unit = key, lo, hi, step, unit
        self.dragging = False
        self.hover = False

    def value_at(self, x):
        if self.rect.w <= 0:
            return self.lo
        t = max(0.0, min(1.0, (x - self.rect.x) / float(self.rect.w)))
        v = self.lo + t * (self.hi - self.lo)
        return int(round(v / self.step) * self.step)

    def draw(self, surf):
        v = S.get(self.key)
        if v is None:
            v = self.lo
        r = self.rect
        t = max(0.0, min(1.0, (v - self.lo) / float(self.hi - self.lo))) if self.hi > self.lo else 0.0
        cy = r.centery
        contrast = getattr(T, "mode", "claro") == "contraste"
        ui.box(surf, (r.x, cy - 3, r.w, 6), T.BUTTON_HI, T.FIELD_BORDER if contrast else None, 3)
        fw = int(r.w * t)
        if fw >= 4:
            pygame.draw.rect(surf, T.ACCENT, (r.x, cy - 3, fw, 6), 0, 3)
        rad = 10 if (self.dragging or self.hover) else 9
        pygame.draw.circle(surf, T.ACCENT, (r.x + fw, cy), rad)
        pygame.draw.circle(surf, T.ACCENT_TEXT, (r.x + fw, cy), 5)
        f = ui.font(13)
        ui.text(surf, "%d%s" % (v, self.unit), r.right + 12, cy - f.get_height() // 2, T.TEXT, f)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION and not self.dragging:
            h = pos is not None and self.rect.inflate(0, 16).collidepoint(pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None and self.rect.inflate(0, 16).collidepoint(pos):
            self.dragging = True
        elif ev.type == pygame.MOUSEBUTTONUP and self.dragging:
            self.dragging = False
            if pos is not None:
                S.set(self.key, self.value_at(pos[0]))       # applied once, when let go
            _sfx("click")
            return True
        if self.dragging and ev.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN) and pos is not None:
            from pyos import config
            config.set(self.key, self.value_at(pos[0]))   # moves while dragging
            return True
        return False


# ---- drop-down, theme cards, accent swatches, wallpaper gallery ----

class Dropdown(ui.Widget):
    def __init__(self, rect, app, key, options, labels=None):
        ui.Widget.__init__(self, rect)
        self.app, self.key, self.options = app, key, list(options)
        self.labels = labels or [str(o) for o in self.options]
        self.hover = False

    def draw(self, surf):
        r = self.rect
        current = S.get(self.key)
        label = self.labels[self.options.index(current)] if current in self.options else str(current)
        ui.box(surf, r, T.BUTTON_HI if self.hover else T.BUTTON, T.FIELD_BORDER, 8)
        f = ui.font(13)
        ui.text(surf, label, r.x + 12, r.y + (r.h - f.get_height()) // 2, T.TEXT, f, r.w - 40)
        x, y = r.right - 18, r.centery - 2
        pygame.draw.line(surf, T.MUTED, (x - 4, y), (x, y + 4), 2)
        pygame.draw.line(surf, T.MUTED, (x, y + 4), (x + 4, y), 2)

    def open(self):
        from desktop import wm
        current = S.get(self.key)
        items = [(("• " if o == current else "   ") + label, lambda o=o: self.app.choose(self.key, o))
                 for o, label in zip(self.options, self.labels)]
        ox, oy = self.app.win.client_origin()
        wm.wm.context_menu((ox + self.rect.x, oy + self.rect.bottom + 2), items)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = pos is not None and self.rect.collidepoint(pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None and self.rect.collidepoint(pos):
            _sfx("click")
            self.open()
            return True
        return False


class Picker(ui.Widget):
    """A grid of clickable cells, one per option; subclasses draw a cell."""
    cell = (40, 40)
    gap = 10

    def __init__(self, x, y, w, app, key, options):
        self.app, self.key, self.options = app, key, list(options)
        cw, ch = self.cell
        self.cols = max(1, (w + self.gap) // (cw + self.gap))
        rows = (len(self.options) + self.cols - 1) // self.cols
        ui.Widget.__init__(self, (x, y, w, rows * (ch + self.gap) - self.gap))
        self.hover = -1

    def spot(self, i):
        cw, ch = self.cell
        return pygame.Rect(self.rect.x + (i % self.cols) * (cw + self.gap),
                           self.rect.y + (i // self.cols) * (ch + self.gap), cw, ch)

    def index_at(self, pos):
        if pos is not None:
            for i in range(len(self.options)):
                if self.spot(i).collidepoint(pos):
                    return i
        return -1

    def draw(self, surf):
        current = S.get(self.key)
        for i, opt in enumerate(self.options):
            r = self.spot(i)
            self.draw_cell(surf, r, i, opt, i == self.hover)
            if opt == current:
                pygame.draw.rect(surf, T.ACCENT, r.inflate(6, 6), 3, 9)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = self.index_at(pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            i = self.index_at(pos)
            if i >= 0:
                _sfx("click")
                self.app.choose(self.key, self.options[i])
                return True
        return False


class ThemeCards(Picker):
    cell = (100, 84)
    NAMES = {"claro": "Claro", "oscuro": "Oscuro", "contraste": "Contraste"}

    def draw_cell(self, surf, r, i, opt, hot):
        p = T.MODES[opt]
        ui.box(surf, r, p["WIN_BG"], T.ACCENT if hot else T.FIELD_BORDER, 8)
        pygame.draw.rect(surf, p["TITLE_BG"], (r.x + 8, r.y + 8, r.w - 16, 12))
        for k, c in enumerate((T.RED, T.YELLOW, T.GREEN)):
            pygame.draw.circle(surf, c, (r.x + 14 + 8 * k, r.y + 14), 3)
        pygame.draw.rect(surf, p["FIELD"], (r.x + 8, r.y + 20, r.w - 16, 38))
        pygame.draw.rect(surf, p["FIELD_BORDER"], (r.x + 8, r.y + 8, r.w - 16, 50), 1)
        pygame.draw.rect(surf, p["TEXT"], (r.x + 16, r.y + 28, 52, 4))
        pygame.draw.rect(surf, p["MUTED"], (r.x + 16, r.y + 37, 66, 4))
        pygame.draw.rect(surf, T.ACCENT, (r.x + 16, r.y + 46, 30, 8), 0, 4)
        ui.text(surf, self.NAMES[opt], r.centerx, r.y + 63, p["TEXT"], ui.font(12), r.w - 8, center=True)


class Swatches(Picker):
    cell = (30, 30)

    def draw_cell(self, surf, r, i, opt, hot):
        pygame.draw.circle(surf, T.ACCENTS[opt], r.center, 15 if hot else 13)


_thumbs = {}         # (wallpaper index, screen size) -> small picture, made once
THUMB = (112, 70)


class Gallery(Picker):
    cell = THUMB

    def draw_cell(self, surf, r, i, opt, hot):
        img = _thumbs.get((opt, T.SCREEN))
        if img is None:
            ui.box(surf, r, T.BUTTON_HI, None, 6)
            ui.text(surf, "...", r.centerx, r.centery - 8, T.MUTED, ui.font(13), center=True)
        else:
            surf.blit(img, r.topleft)
        if hot:
            pygame.draw.rect(surf, T.ACCENT, r, 1)

    def load_one(self):
        """Make the next missing thumbnail (one per frame keeps the desktop alive)."""
        from desktop import wm
        for opt in self.options:
            if (opt, T.SCREEN) not in _thumbs:
                try:
                    img = pygame.transform.smoothscale(wm.wallpaper(opt), THUMB)
                except Exception:
                    img = pygame.Surface(THUMB)
                    img.fill((90, 90, 90))
                _thumbs[(opt, T.SCREEN)] = img
                return True
        return False


# ---- icons of the side list, drawn so no font glyph is needed ----

def _icon(surf, i, x, y, c, bg):
    """A 16x16 glyph for section i with its top left corner at (x, y)."""
    L = lambda a, b, d, e, w=2: pygame.draw.line(surf, c, (x + a, y + b), (x + d, y + e), w)
    R = lambda a, b, w, h, t=2, rad=2: pygame.draw.rect(surf, c, (x + a, y + b, w, h), t, rad)
    C = lambda a, b, rad, t=2: pygame.draw.circle(surf, c, (x + a, y + b), rad, t)
    if i == 0:                      # screen
        R(1, 2, 14, 10); L(5, 14, 11, 14)
    elif i == 1:                    # palette
        C(8, 8, 7); C(5, 6, 2, 0); C(11, 6, 2, 0); C(8, 11, 2, 0)
    elif i == 2:                    # speaker
        R(1, 5, 4, 6, 0, 0); pygame.draw.polygon(surf, c, [(x + 4, y + 8), (x + 9, y + 2), (x + 9, y + 14)])
        L(12, 5, 12, 11)
    elif i == 3:                    # mouse
        R(3, 1, 10, 14, 2, 5); L(8, 2, 8, 6)
    elif i == 4:                    # keyboard
        R(0, 3, 16, 11); L(3, 7, 5, 7); L(7, 7, 9, 7); L(11, 7, 13, 7); L(4, 10, 12, 10)
    elif i == 5:                    # clock
        C(8, 8, 7); L(8, 4, 8, 8); L(8, 8, 11, 10)
    elif i == 6:                    # network
        C(8, 3, 2, 0); C(2, 13, 2, 0); C(14, 13, 2, 0); L(8, 3, 2, 13, 1); L(8, 3, 14, 13, 1)
    elif i == 7:                    # person
        C(8, 4, 3); R(3, 9, 10, 7, 2, 5)
    elif i == 8:                    # accessibility
        C(8, 2, 2, 0); L(2, 6, 14, 6); L(8, 6, 8, 10); L(8, 10, 4, 15); L(8, 10, 12, 15)
    elif i == 9:                    # bell
        R(4, 3, 8, 9, 2, 4); L(2, 12, 14, 12); C(8, 15, 1, 0)
    elif i == 10:                   # lock
        R(5, 1, 6, 9, 2, 3); R(3, 7, 10, 8, 0)
    elif i == 11:                   # drive
        R(1, 3, 14, 10); L(2, 9, 14, 9, 1); C(12, 11, 1, 0)
    elif i == 12:                   # power
        C(8, 9, 6); pygame.draw.rect(surf, bg, (x + 5, y + 1, 7, 6)); L(8, 1, 8, 8)
    elif i == 13:                   # sliders
        L(1, 4, 15, 4); L(1, 11, 15, 11); C(5, 4, 3, 0); C(11, 11, 3, 0)
    else:                           # information
        C(8, 8, 7); L(8, 7, 8, 12); C(8, 4, 1, 0)


SHORTCUTS = [
    ("Ventanas y aplicaciones", [
        ("Tecla Windows o Ctrl+Espacio", "Abrir el menú de aplicaciones"),
        ("Alt+Tab o F6", "Pasar a la siguiente ventana"),
        ("Alt+F4", "Cerrar la ventana activa"),
        ("Esc", "Cerrar un menú o un cuadro de diálogo"),
    ]),
    ("Escribir texto", [
        ("Ctrl+C", "Copiar el texto del campo"), ("Ctrl+X", "Cortar"), ("Ctrl+V", "Pegar"),
        ("Tab", "Pasar al siguiente campo"), ("Intro", "Aceptar"),
    ]),
    ("Iconos del escritorio", [
        ("Intro", "Abrir el icono elegido"), ("F2", "Cambiar el nombre"), ("Supr", "Enviar a la papelera"),
    ]),
]


# ---- the app ----

class Settings(App):
    title = "Configuración"
    size = (880, 620)

    def __init__(self, win, section=None):
        App.__init__(self, win)
        names = [plain(n) for n in SECTIONS]
        self.section = names.index(plain(section)) if section and plain(section) in names else 0
        self.msg = ""
        self.rows = []          # (title, wrapped_notes, y, height) of the settings shown
        self.lines = []         # extra text lines (information pages): (text, y, extra)
        self.cards = []         # [[y_top, y_bottom, [divider_y, ...]], ...]
        self._card_open = False
        self.scroll = 0
        self.max_scroll = 0
        self.side_hover = -1
        self.search = ui.Field((10, 10, SIDE_W - 20, 28), "", placeholder="Buscar ajustes")
        self._index = None      # [(section, title, note)], made on the first search
        self.flash = None       # the row found by the search, highlighted
        self.revert = None      # [old resolution, when to go back to it, last second shown]
        self.gallery = None
        self._usage = None      # storage by category, counted in another thread
        self.build()

    # ---- building a section ----
    def card(self):
        """Close the current setting card so the next row starts a fresh card."""
        if self._card_open:
            self._card_open = False
            self.y += 12

    def _ensure_card(self, y=None):
        if not self._card_open:
            top = self.y if y is None else y
            self.cards.append([top, top, []])
            self._card_open = True

    def _extend_card(self):
        if self._card_open and self.cards:
            self.cards[-1][1] = max(self.cards[-1][1], self.y)

    def label_width(self):
        return max(80, self.cx() - (SIDE_W + 36) - 12)

    def row(self, title, note, control=None, h=ROW_H):
        y = self.y
        self._ensure_card(y)
        if self.cards[-1][1] > self.cards[-1][0] and (title or note):
            self.cards[-1][2].append(y)
        wide = isinstance(control, Gallery)
        wrapped = ui.wrap(note, self.win.w - SIDE_W - 72 if wide else self.label_width(),
                          ui.font(12))[:4] if note else []
        h = max(h, 36 + 15 * len(wrapped) + 6)
        if control is not None:
            self.form.add(control)
            h = max(h, control.rect.bottom - y + 12)
        self.rows.append((title, wrapped, y, h))
        self.y += h
        self.cards[-1][1] = self.y
        return control

    def cx(self):
        avail = max(240, self.win.w - SIDE_W - 48)
        label_w = max(150, min(280, int(avail * 0.44)))
        return SIDE_W + 24 + label_w

    def drop(self, x, cw, key, options, labels=None):
        return Dropdown((x, self.y + 14, min(280, cw), 30), self, key, options, labels)

    def build(self):
        self.form = ui.Form()
        self.rows, self.lines, self.cards = [], [], []
        self._card_open = False
        self.gallery = None
        self.y = HEADER_H + 14
        x = self.cx()
        cw = max(140, self.win.w - 36 - x)
        if self.search.text.strip():
            self.page_results(x, cw)
        else:
            getattr(self, "page_" + str(self.section))(x, cw)
        self.card()
        view_h = max(60, self.win.h - FOOTER_H)
        self.max_scroll = max(0, self.y + 8 - view_h)
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        if self.scroll:
            for w in self.form.widgets:
                w.rect.y -= self.scroll

    def _set_scroll(self, new_scroll):
        new_scroll = max(0, min(self.max_scroll, int(new_scroll)))
        delta = new_scroll - self.scroll
        if delta == 0:
            return False
        self.scroll = new_scroll
        for w in self.form.widgets:
            w.rect.y -= delta
        return True

    def go(self, i, flash=None):
        self.section = i
        self.msg = ""
        self.scroll = 0
        self.flash = flash
        self.redraw()
        self.search.set("")
        self.search.focus = False
        self.build()
        if flash:
            for title, _, y, _h in self.rows:
                if title == flash:
                    self._set_scroll(y - HEADER_H - 20)

    def info(self, text, color=None, in_card=False):
        if in_card:
            self._ensure_card(self.y - 4)
        for line in ui.wrap(text, max(60, self.win.w - SIDE_W - 72), ui.font(13))[:4]:
            self.lines.append((line, self.y, color))
            self.y += 20
        self.y += 2
        if in_card:
            self.cards[-1][1] = self.y + 6

    # ---- changing a value ----
    def choose(self, key, value):
        old = S.get(key)
        if value == old:
            return
        if key == "resolucion":
            return self.try_resolution(old, value)
        try:
            S.set(key, value)
            self.msg = "Guardado"
        except Exception as e:
            self.msg = str(e)
        if key in ("tema", "acento", "escala_texto"):
            self.build()
        self.redraw()

    def try_resolution(self, old, new):
        from desktop import wm
        from pyos import config
        config.set("resolucion_prueba", old)      # a power cut now still comes back to the old one
        try:
            S.set("resolucion", new)
        except Exception as e:
            config.set("resolucion_prueba", None)
            self.msg = str(e)
            return
        self.revert = [old, time.ticks_add(time.ticks_ms(), REVERT_MS), 0]
        wm.wm.confirm("¿Conservar esta resolución?", self.revert_text(REVERT_MS // 1000), self.end_trial)
        self.redraw()

    def revert_text(self, seconds):
        return "Aceptar la conserva. En %d s vuelve a %s." % (seconds, self.revert[0].replace("x", "×"))

    def end_trial(self, keep):
        from pyos import config
        if self.revert is None:
            return
        old = self.revert[0]
        self.revert = None
        if keep:
            self.msg = "Resolución guardada"
        else:
            try:
                S.set("resolucion", old)
                self.msg = "Se ha restaurado la resolución anterior"
            except Exception as e:
                self.msg = str(e)
        config.set("resolucion_prueba", None)
        self.build()
        self.redraw()

    def tick(self, now):
        if self.revert is not None:
            from desktop import wm
            left = (time.ticks_diff(self.revert[1], now) + 999) // 1000
            if left <= 0 or wm.wm.dialog is None:
                wm.wm.dialog = None
                self.end_trial(False)
                wm.wm.dirty = True
                return True
            if left != self.revert[2]:
                self.revert[2] = left
                wm.wm.dialog.message = self.revert_text(left)
                wm.wm.dirty = True
        if self.gallery is not None and self.gallery.load_one():
            return True
        if self._usage is not None and self._usage.get("fresh"):
            self._usage["fresh"] = False
            if self.section == 11:
                self.build()
                return True
        return False

    def close(self):
        self.end_trial(False)
        return True

    # ---- search ----
    def make_index(self):
        keep = (self.section, self.search.text, self.scroll)
        self.search.text = ""
        index = []
        for i, name in enumerate(SECTIONS):
            index.append((i, name, "", ""))
            self.section, self.scroll = i, 0
            try:
                self.build()
            except Exception:
                continue
            for title, wrapped, _, _h in self.rows:
                if title:
                    index.append((i, title, title, " ".join(wrapped)))
        for _group, keys in SHORTCUTS:
            for combo, what in keys:
                index.append((4, what, "", combo))
        self.section, self.search.text, self.scroll = keep
        self._index = index

    def page_results(self, x, cw):
        if self._index is None:
            self.make_index()
            self.form = ui.Form()
            self.rows, self.lines, self.cards = [], [], []
            self._card_open = False
            self.gallery = None
            self.y = HEADER_H + 14
        words = plain(self.search.text).split()
        found = 0
        for i, title, row_title, note in self._index:
            text = plain(title + " " + note + " " + SECTIONS[i])
            if all(w in text for w in words):
                self.row(title, "En " + SECTIONS[i], ui.Button((self.win.w - 140, self.y + 12, 96, 28), "Abrir",
                                                               lambda i=i, t=row_title: self.go(i, t)))
                found += 1
                if found == 30:
                    break
        if not found:
            self.info("No hay ajustes que coincidan con «%s»." % self.search.text.strip(), T.MUTED)

    # 0 Pantalla
    def page_0(self, x, cw):
        modes = S.resolutions() or ["1024x768"]
        self.row("Resolución", "Si no se ve bien, vuelve sola a la anterior en 15 segundos",
                 self.drop(x, cw, "resolucion", modes, [r.replace("x", " × ") for r in modes]))
        self.row("Tamaño del texto", "Letras más grandes en menús y ventanas",
                 self.drop(x, cw, "escala_texto", (100, 110, 125, 150), ["100 %", "110 %", "125 %", "150 %"]))
        self.row("Luz nocturna", "Colores más cálidos, que cansan menos la vista de noche",
                 Slider((x, self.y + 16, min(200, max(100, cw - 60)), 26), "luz_nocturna", 0, 100, 5, "%"))
        self.card()
        self.screen_off_row(x, cw)
        self.row("Pedir la clave al volver", "Bloquear la sesión cuando la pantalla se enciende otra vez",
                 Toggle((x, self.y + 17, 46, 24), "bloquear_al_volver"))
        self.row("Bloquear ahora", "Muestra la pantalla de inicio de sesión",
                 ui.Button((x, self.y + 15, 140, 28), "Bloquear", self.lock))

    def screen_off_row(self, x, cw):
        self.row("Apagar la pantalla", "Tras un rato sin usar el teclado ni el ratón",
                 self.drop(x, cw, "apagar_pantalla_min", (0, 1, 5, 10, 30),
                           ["Nunca", "1 minuto", "5 minutos", "10 minutos", "30 minutos"]))

    # 1 Personalización
    def page_1(self, x, cw):
        self.row("Tema", "Ventanas claras, oscuras o de alto contraste",
                 ThemeCards(x, self.y + 14, cw, self, "tema", ("claro", "oscuro", "contraste")))
        self.row("Color de acento", "El color de los botones, las selecciones y los enlaces",
                 Swatches(x + 3, self.y + 16, cw, self, "acento", list(T.ACCENTS)))
        self.card()
        from desktop import wm
        count = min(wm.wallpaper_count(), 18)
        note = "Los de SnakeyOS y las imágenes de la carpeta Imágenes"
        gx = SIDE_W + 39                                   # the whole card, under its title
        self.gallery = Gallery(gx, self.y + 58, self.win.w - gx - 36, self, "wallpaper", list(range(count)))
        self.row("Fondo de escritorio", note, self.gallery)
        self.card()
        self.row("Iconos en el escritorio", "Mostrar la papelera, archivos y carpetas del escritorio",
                 Toggle((x, self.y + 17, 46, 24), "iconos_escritorio"))
        self.row("Tamaño del dock", "La barra de aplicaciones de abajo",
                 Choice((x, self.y + 16, cw, 26), "dock", ("pequeno", "normal", "grande"),
                        ["Pequeño", "Normal", "Grande"]))
        self.row("Animaciones", "Transiciones al abrir, minimizar y mover ventanas",
                 Toggle((x, self.y + 17, 46, 24), "animaciones"))

    def set_wallpaper(self):
        from desktop import wm
        w = wm.wm
        w.wall_index = S.get("wallpaper")
        w.wallpaper = wm.wallpaper(w.wall_index)
        w.dirty = True

    # 2 Sonido
    def page_2(self, x, cw):
        sw = min(220, max(100, cw - 60))
        self.row("Volumen", "El volumen general de la tarjeta de sonido",
                 Slider((x, self.y + 16, sw, 26), "volumen", 0, 100, 5, "%"))
        self.row("Sonidos del sistema", "Avisos, inicio de sesión y papelera",
                 Toggle((x, self.y + 17, 46, 24), "sonidos_sistema"))
        self.card()
        self.row("Probar los altavoces", "Un tono de 440 Hz durante medio segundo",
                 ui.Button((x, self.y + 15, 140, 28), "Reproducir", self.beep))
        self.row("Sonido de aviso", "El sonido de las notificaciones",
                 ui.Button((x, self.y + 15, 140, 28), "Probar sonido", self.test_sound))
        self.card()
        try:
            from kernel import sound
            card = sound.card.name if sound.card else "ninguna detectada"
        except Exception:
            card = "no disponible"
        self.info("Tarjeta de sonido: %s" % card, T.MUTED)

    def beep(self):
        try:
            from kernel import sound
            sound.beep(440, 500)
            self.msg = "Sonando" if sound.card else "No hay tarjeta de sonido"
        except Exception as e:
            self.msg = str(e)

    def test_sound(self):
        try:
            from desktop import sounds
            played = sounds.play("notify", priority=True)
            self.msg = "Sonido de aviso reproducido" if played else "Los sonidos del sistema están desactivados"
        except Exception as e:
            self.msg = str(e)

    # 3 Ratón y teclado
    def page_3(self, x, cw):
        sw = min(220, max(100, cw - 64))
        self.row("Velocidad del puntero", "Cuánto se mueve el puntero al mover el ratón",
                 Slider((x, self.y + 16, sw, 26), "velocidad_raton", 25, 300, 5, "%"))
        self.row("Ratón para zurdos", "Cambia el botón izquierdo por el derecho",
                 Toggle((x, self.y + 17, 46, 24), "zurdo"))
        self.row("Doble clic", "Tiempo máximo entre los dos clics",
                 Slider((x, self.y + 16, sw, 26), "doble_clic_ms", 200, 900, 50, " ms"))
        self.card()
        self.row("Distribución del teclado", "Dónde está cada letra y símbolo",
                 self.drop(x, cw, "teclado", ("es", "latam", "us"), ["España", "Latinoamérica", "EE. UU."]))
        self.row("Probar el teclado", "Escribe aquí para comprobarlo",
                 ui.Field((x, self.y + 16, cw, 30), "", placeholder="ñ ç ¿? @ # ~ € ..."))

    # 4 Atajos de teclado
    def page_4(self, x, cw):
        for group, keys in SHORTCUTS:
            self.info(group, T.MUTED)
            self._ensure_card(self.y)
            for combo, what in keys:
                self.lines.append(("key", self.y + 6, (combo, what)))
                self.y += 30
            self.y += 8
            self.cards[-1][1] = self.y
            self.card()

    # 5 Fecha y hora
    def page_5(self, x, cw):
        self.row("Zona horaria", "La hora del reloj se ajusta a tu zona. El horario de verano se elige a mano",
                 self.drop(x, cw, "zona_minutos", [m for _, m in S.ZONES], [n for n, _ in S.ZONES]))
        self.row("Hora automática", "Pedir la hora exacta a un servidor de Internet (NTP)",
                 Toggle((x, self.y + 17, 46, 24), "hora_automatica"))
        self.row("Formato de 24 horas", "14:30 en vez de 2:30 p. m.", Toggle((x, self.y + 17, 46, 24), "reloj_24h"))
        self.card()
        t = time.localtime()
        fw = min(170, max(120, cw - 118))
        self.date = ui.Field((x, self.y + 16, fw, 30), "%04d-%02d-%02d %02d:%02d" % t[:5])
        self.row("Poner la hora a mano", "Año-mes-día hora:minutos, hora local", self.date)
        self.form.add(ui.Button((x + fw + 8, self.date.rect.y + 1, min(100, max(76, cw - fw - 8)), 28),
                                "Guardar", self.set_date))

    def set_date(self):
        try:
            d, t = self.date.text.split()
            y, m, dd = (int(v) for v in d.split("-"))
            hh, mm = (int(v) for v in t.split(":"))
            from kernel import rtc
            secs = time.mktime((y, m, dd, hh, mm, 0, 0, 0)) - time.TZ_MINUTES * 60   # the chip keeps UTC
            rtc.set(time.gmtime(secs)[:6])
            time._boot_epoch = None
            self.msg = "Hora guardada"
        except Exception:
            self.msg = "Escribe la fecha así: 2026-12-31 14:30"

    # 6 Red
    def page_6(self, x, cw):
        try:
            from kernel import net
            summary_lines = net.summary().split("\n")[:5]
        except Exception:
            summary_lines = ["Estado de la red no disponible"]
        for line in summary_lines:
            if line.strip():
                self.info(line, in_card=True)
        self.card()
        self.host = ui.Field((x, self.y + 16, min(200, max(120, cw)), 30), S.get("nombre_equipo"),
                             on_enter=lambda s: self.save_text("nombre_equipo", s))
        self.row("Nombre del equipo", "Como se llama este PC en la red. Pulsa Intro para guardar", self.host)
        self.row("Cortafuegos", "Rechazar las conexiones que llegan de otros equipos",
                 Toggle((x, self.y + 17, 46, 24), "cortafuegos"))
        self.proxy = ui.Field((x, self.y + 16, min(240, cw), 30), S.get("proxy") or "",
                              on_enter=lambda s: self.save_text("proxy", s), placeholder="servidor:puerto")
        self.row("Proxy", "Para redes de empresa (vacío = sin proxy). Pulsa Intro para guardar", self.proxy)
        self.card()
        self.row("Dirección automática", "Pedir la dirección IP al router (DHCP)",
                 ui.Button((x, self.y + 15, 160, 28), "Pedir IP", self.dhcp))
        gap = 6
        fw = min(180, max(100, cw - 80))
        self.ip = ui.Field((x, self.y + 14, fw, 28), "", placeholder="Dirección IP")
        self.gw = ui.Field((x, self.y + 46, fw, 28), "", placeholder="Puerta de enlace")
        self.dns = ui.Field((x, self.y + 78, fw, 28), "", placeholder="Servidor DNS")
        self.form.add(self.ip)
        self.form.add(self.gw)
        self.form.add(ui.Button((x + fw + gap, self.ip.rect.y, 64, 28), "Usar", self.static))
        self.row("IP fija", "Dirección, puerta de enlace y DNS (máscara 255.255.255.0)", self.dns)
        self.card()
        fw_p = min(180, max(100, cw - 90))
        self.ping_host = ui.Field((x, self.y + 16, fw_p, 30), "", placeholder="equipo o IP")
        self.row("Probar la conexión", "Ping a una dirección o un nombre", self.ping_host)
        self.form.add(ui.Button((x + fw_p + 8, self.ping_host.rect.y + 1, 80, 28), "Ping", self.ping))

    def save_text(self, key, value):
        S.set(key, value.strip())
        self.msg = "Guardado"

    def dhcp(self):
        from kernel import net
        try:
            net.ip = 0
            self.msg = "Dirección: " + str(net.up())
        except OSError as e:
            self.msg = "DHCP ha fallado: %s" % e
        self.build()

    def static(self):
        from kernel import net
        if not (self.ip.text and self.gw.text and self.dns.text):
            self.msg = "Rellena la dirección, la puerta de enlace y el DNS"
            return
        try:
            if net.nic is None:
                net.up(use_dhcp=False)
            net.configure(self.ip.text, "255.255.255.0", self.gw.text, self.dns.text)
            self.msg = "IP fija " + self.ip.text
            self.build()
        except Exception as e:
            self.msg = str(e)

    def ping(self):
        from kernel import net
        if not self.ping_host.text.strip():
            self.msg = "Escribe a qué equipo hacer ping"
            return
        try:
            rtt = net.ping(self.ping_host.text.strip())
            self.msg = "Respuesta en %d ms" % rtt if rtt is not None else "Sin respuesta"
        except OSError as e:
            self.msg = str(e)

    # 7 Usuarios
    def page_7(self, x, cw):
        from kernel import users
        self.info("Sesión actual: %s%s" % (users.whoami(), " (administrador)" if users.is_admin() else ""))
        self.y += 4
        items = []
        for name, a in sorted(users.accounts().items()):
            kind = "Administrador" if users.is_admin(name) else "Estándar"
            items.append((name, name, kind + ("" if a["hash"] else ", sin clave")))
        self.users = ui.ListBox((x, self.y + 8, min(320, cw), 110), items)
        self.row("Cuentas", "Elige una para cambiar su clave o borrarla", self.users)
        fw = min(200, max(110, cw))
        self.uname = ui.Field((x, self.y + 16, fw, 30), "")
        self.row("Nombre", "Letras, números, guion y punto", self.uname)
        self.upass = ui.Field((x, self.y + 16, fw, 30), "", password=True)
        self.row("Clave", "Vacía para una cuenta sin clave", self.upass)
        self.upass2 = ui.Field((x, self.y + 16, fw, 30), "", password=True)
        self.row("Repetir la clave", "", self.upass2)
        y = self.y + 8
        bw = min(140, max(100, (cw - 10) // 2))
        for i, (label, fn) in enumerate((("Crear cuenta", self.add_user), ("Cambiar clave", self.set_pass),
                                         ("Borrar cuenta", self.del_user), ("Iniciar sesión", self.login))):
            self.form.add(ui.Button((x + (i % 2) * (bw + 10), y + (i // 2) * 34, bw, 28), label, fn))
        self.y += 82
        self._extend_card()

    def chosen_user(self):
        name = self.uname.text.strip()
        if not name and 0 <= self.users.selected < len(self.users.items):
            name = self.users.items[self.users.selected][0]
        return name

    def passwords_match(self):
        if self.upass.text != self.upass2.text:
            self.msg = "Las dos claves no coinciden"
            return False
        return True

    def add_user(self):
        from kernel import users
        if not self.passwords_match():
            return
        try:
            users.require_admin()
            users.useradd(self.uname.text.strip(), self.upass.text)
            self.build()
            self.msg = "Cuenta creada"
        except Exception as e:
            self.msg = str(e)

    def set_pass(self):
        from kernel import users
        name = self.chosen_user() or users.whoami()
        if not self.passwords_match():
            return
        try:
            if name != users.whoami():
                users.require_admin()
            users.passwd(name, self.upass.text)
            self.build()
            self.msg = "Clave cambiada para " + name
        except KeyError:
            self.msg = "No existe la cuenta " + name
        except Exception as e:
            self.msg = str(e)

    def del_user(self):
        from kernel import users
        name = self.chosen_user()
        try:
            users.require_admin()
            if name in ("root", users.whoami()):
                raise ValueError("No se puede borrar la cuenta " + name)
            if name not in users.accounts():
                raise ValueError("No existe la cuenta " + name)
        except Exception as e:
            self.msg = str(e)
            return

        def done(ok):
            if ok:
                users.userdel(name)
                self.build()
                self.msg = "Cuenta borrada: " + name
                self.redraw()
        ui.confirm("Borrar la cuenta " + name, "Su carpeta en /disk/home se conserva.", done)

    def login(self):
        from kernel import users
        try:
            users.login(self.chosen_user(), self.upass.text)
            self.build()
            self.msg = "Sesión de " + users.whoami()
        except Exception:
            self.msg = "Nombre o clave incorrectos"

    # 8 Accesibilidad
    def page_8(self, x, cw):
        self.row("Texto grande", "Agranda las letras de todo el escritorio",
                 self.drop(x, cw, "escala_texto", (100, 125, 150), ["Normal", "Grande", "Muy grande"]))
        self.row("Alto contraste", "Negro, blanco y amarillo: lo más fácil de leer",
                 Choice((x, self.y + 16, cw, 26), "tema", ("claro", "contraste"), ["Normal", "Alto contraste"],
                        after=self.build))
        self.card()
        self.row("Teclado en pantalla", "Escribir con el ratón",
                 ui.Button((x, self.y + 15, 140, 28), "Abrir", lambda: self.launch("teclado")))
        self.row("Lupa", "Ampliar la zona del puntero",
                 ui.Button((x, self.y + 15, 140, 28), "Abrir", lambda: self.launch("lupa")))
        sw = min(220, max(100, cw - 60))
        self.row("Velocidad del puntero", "Más lento es más fácil de colocar con precisión",
                 Slider((x, self.y + 16, sw, 26), "velocidad_raton", 25, 300, 5, "%"))

    def launch(self, name):
        from desktop import wm
        try:
            wm.wm.launch(name)
        except Exception as e:
            self.msg = str(e)

    # 9 Notificaciones
    def page_9(self, x, cw):
        self.row("Avisos", "Los mensajes emergentes. Los de error se muestran siempre",
                 Toggle((x, self.y + 17, 46, 24), "notificaciones"))
        self.row("Sonido en los avisos", "Comparte el ajuste «Sonidos del sistema»",
                 Toggle((x, self.y + 17, 46, 24), "sonidos_sistema"))
        self.row("Probar", "Mostrar un aviso de ejemplo",
                 ui.Button((x, self.y + 15, 140, 28), "Mostrar", lambda: ui.toast("Esto es un aviso")))

    # 10 Privacidad
    def page_10(self, x, cw):
        self.row("Guardar el historial", "El navegador recuerda las páginas visitadas",
                 Toggle((x, self.y + 17, 46, 24), "historial_navegador"))
        self.row("JavaScript", "Ejecutar los programas de las páginas web",
                 Toggle((x, self.y + 17, 46, 24), "javascript"))
        self.card()
        self.row("Borrar el historial", "Las páginas visitadas",
                 ui.Button((x, self.y + 15, 160, 28), "Borrar historial", self.clear_history))
        self.row("Borrar las cookies", "Cierra la sesión en los sitios web",
                 ui.Button((x, self.y + 15, 160, 28), "Borrar cookies", self.clear_cookies))
        self.card()
        self.info("Los programas de Windows (PyWin) no pueden leer /disk/etc (claves y ajustes) ni escribir en "
                  "/disk/apps. Las aplicaciones .py que instales sí tienen acceso completo.", T.MUTED, in_card=True)

    def clear_history(self):
        try:
            from browser import store
            store.clear_history()
            self.msg = "Historial borrado"
        except Exception as e:
            self.msg = str(e)

    def clear_cookies(self):
        try:
            from browser import store
            store.clear_cookies()
            self.msg = "Cookies borradas"
        except Exception as e:
            self.msg = str(e)

    # 11 Almacenamiento
    def page_11(self, x, cw):
        import os
        self.y += 8
        for name, path in (("Disco (C:)", "/disk"), ("USB", "/usb")):
            try:
                st = os.statvfs(path)
                self.storage_bar(name, st[0] * st[2], st[0] * st[3])
            except OSError:
                pass
        self.card()
        if self._usage is None:
            self._usage = {"done": False, "fresh": False, "sizes": []}
            import _thread
            _thread.start_new_thread(_measure, (self._usage,))
        if not self._usage["done"]:
            self.info("Calculando qué ocupa cada cosa...", T.MUTED, in_card=True)
        else:
            total = max(1, sum(n for _, n in self._usage["sizes"]))
            self._ensure_card(self.y)
            for name, n in self._usage["sizes"]:
                self.lines.append(("cat", self.y + 8, (name, n, n / total)))
                self.y += 28
            self.y += 12
            self.cards[-1][1] = self.y
        self.card()
        self.row("Papelera", "Borrar para siempre lo que hay en la papelera",
                 ui.Button((x, self.y + 15, 160, 28), "Vaciar papelera", self.empty_trash))
        self.row("Archivos temporales", "Lo que queda en /tmp",
                 ui.Button((x, self.y + 15, 160, 28), "Borrar", self.clear_tmp))

    def storage_bar(self, name, total, free):
        self._ensure_card(self.y - 8)
        self.lines.append(("bar", self.y, (name, total, free)))
        self.y += 48
        self.cards[-1][1] = self.y

    def empty_trash(self):
        def done(ok):
            if not ok:
                return
            from desktop import places
            try:
                places.empty_trash() if hasattr(places, "empty_trash") else _remove_all("/disk/.Papelera")
                self.msg = "Papelera vaciada"
            except OSError as e:
                self.msg = str(e)
            self._usage = None
            self.build()
            self.redraw()
        ui.confirm("Vaciar la papelera", "Lo que contiene se borrará para siempre.", done)

    def clear_tmp(self):
        try:
            _remove_all("/tmp")
            self.msg = "Temporales borrados"
        except OSError as e:
            self.msg = str(e)
        self._usage = None
        self.build()

    # 12 Energía
    def page_12(self, x, cw):
        self.screen_off_row(x, cw)
        self.card()
        self.row("Apagar el equipo", "Cierra todo y apaga",
                 ui.Button((x, self.y + 15, 140, 28), "Apagar", self.poweroff))
        self.row("Reiniciar", "Vuelve a arrancar SnakeyOS",
                 ui.Button((x, self.y + 15, 140, 28), "Reiniciar", self.reboot))

    def poweroff(self):
        def done(ok):
            if ok:
                from kernel import acpi
                acpi.poweroff()
        ui.confirm("Apagar", "Se cerrarán todas las ventanas.", done)

    def reboot(self):
        def done(ok):
            if ok:
                from kernel import acpi
                acpi.reset()
        ui.confirm("Reiniciar", "Se cerrarán todas las ventanas.", done)

    # 13 Avanzado
    def page_13(self, x, cw):
        import gc
        self.info("Memoria de Python: %d MiB usados, %d MiB libres" % (gc.mem_alloc() >> 20, gc.mem_free() >> 20),
                  in_card=True)
        self.card()
        self.row("Liberar memoria", "Recoger la basura de Python ahora",
                 ui.Button((x, self.y + 15, 140, 28), "Liberar", self.collect))
        self.row("Depuración de PyWin", "Envía los avisos de los programas de Windows al puerto serie",
                 Toggle((x, self.y + 17, 46, 24), "pywin_depuracion"))
        self.card()
        self.info("Servicios que arrancan con el sistema", in_card=True)
        try:
            from kernel import services
            for line in str(services.status() or "").split("\n")[:6]:
                if line.strip():
                    self.info(line.strip()[:90], T.MUTED, in_card=True)
        except Exception:
            self.info("No disponible", T.MUTED, in_card=True)
        self.card()
        self.info("Últimos mensajes del sistema (el registro completo está en Monitor)", in_card=True)
        try:
            from kernel import log
            for line in log.lines()[-6:]:
                self.info(line[:100], T.MUTED, in_card=True)
        except Exception:
            self.info("No disponible", T.MUTED, in_card=True)

    def collect(self):
        import gc
        before = gc.mem_free()
        gc.collect()
        self.build()
        self.msg = "Liberados %d KiB" % max(0, (gc.mem_free() - before) >> 10)

    # 14 Acerca de
    def page_14(self, x, cw):
        import sys
        from kernel import shell, mm, VERSION, timer
        import pyos
        st = mm.stats()
        s = timer.ms() // 1000
        rows = [("Sistema", "%s %s" % (pyos.NAME, pyos.version())), ("Kernel", "PyKernel %s (Rust)" % VERSION),
                ("Python", "MicroPython " + sys.version), ("Procesador", shell.cpu_name()),
                ("Memoria RAM", "%.1f GB (%.1f GB libres)" % (st["total"] / 2 ** 30, st["free"] / 2 ** 30)),
                ("Pantalla", "%d × %d" % T.SCREEN),
                ("Encendido desde hace", "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60))]
        try:
            from kernel import acpi
            if not acpi.tables:
                acpi.init()
            rows.append(("Núcleos detectados", str(max(1, len(acpi.cpus)))))
        except Exception:
            pass
        self._ensure_card(self.y - 6)
        self.y += 4
        for k, v in rows:
            self.lines.append(("kv", self.y, (k, v)))
            self.y += 26
        self.form.add(ui.Button((x, self.y + 4, min(220, cw), 30), "Buscar actualizaciones",
                                lambda: self.launch_updates(), primary=True))
        self.y += 44
        self._extend_card()
        self.card()
        self.info("Dispositivos", in_card=True)
        try:
            from kernel import drivers
            for where, ids, cls, drv in drivers.table():
                if drv:
                    self.info("%s  %s" % (cls, drivers.WHAT.get(drv, drv)), T.MUTED, in_card=True)
            for where, what, drv in drivers.legacy():
                self.info(what, T.MUTED, in_card=True)
        except Exception:
            self.info("No disponible", T.MUTED, in_card=True)

    def launch_updates(self):
        from desktop import wm
        wm.wm.launch("updates", True)

    def lock(self):
        from desktop import splash, wm
        splash.lock_screen(wm.wm)

    def resized(self, w, h):
        # keep what was typed and selected across the rebuild
        fields = [(f.text, f.cursor, f.focus) for f in self.form.widgets if isinstance(f, ui.Field)]
        self.build()
        new = [f for f in self.form.widgets if isinstance(f, ui.Field)]
        if len(new) == len(fields):
            for f, (text, cursor, focus) in zip(new, fields):
                f.text, f.cursor, f.focus = text, min(cursor, len(text)), focus

    # ---- drawing and events ----
    def draw(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)
        card_x = SIDE_W + 20
        card_w = max(120, w - card_x - 20)
        x0 = card_x + 16
        label_w = self.label_width()
        f12, f13, f14b = ui.font(12), ui.font(13), ui.font(14, True)
        contrast = T.mode == "contraste"
        vis_top, vis_bot, sc = HEADER_H - 10, h - FOOTER_H + 10, self.scroll

        for y_top, y_bot, dividers in self.cards:
            cy0, cy1 = y_top - sc, y_bot - sc
            if cy1 < vis_top or cy0 > vis_bot or cy1 <= cy0:
                continue
            ui.box(surf, (card_x, cy0, card_w, cy1 - cy0), T.FIELD, T.DIVIDER, 10)
            for dy in dividers:
                if vis_top <= dy - sc <= vis_bot:
                    pygame.draw.line(surf, T.DIVIDER, (card_x + 14, dy - sc), (card_x + card_w - 14, dy - sc))

        for title, wrapped, ry, rh in self.rows:
            y = ry - sc
            if y + rh < vis_top or y > vis_bot:
                continue
            if self.flash and title == self.flash:
                ui.box(surf, (card_x + 4, y + 4, card_w - 8, rh - 8), T.SELECT, None, 8)
            wide = card_w - 32 if title == "Fondo de escritorio" else label_w
            ui.text(surf, title, x0, y + 12, T.TEXT, f14b, wide)
            for k, line in enumerate(wrapped):
                ui.text(surf, line, x0, y + 34 + 15 * k, T.MUTED, f12, wide)

        for text, ly, extra in self.lines:
            y = ly - sc
            if y + 48 < vis_top or y > vis_bot:
                continue
            if text == "bar":
                name, total, free = extra
                used = total - free
                pct = used / max(1, total)
                ui.text(surf, "%s: %s usados de %s" % (name, _size(used), _size(total)), x0, y, T.TEXT, f13,
                        card_w - 32)
                bar = pygame.Rect(x0, y + 22, max(40, card_w - 32), 12)
                ui.box(surf, bar, T.BUTTON_HI, T.DIVIDER if contrast else None, 6)
                fill_w = int(bar.w * pct)
                if fill_w >= 4:
                    col = T.RED if pct > 0.90 else (T.YELLOW if pct > 0.75 else T.ACCENT)
                    pygame.draw.rect(surf, col, (bar.x, bar.y, fill_w, bar.h), 0, 6)
            elif text == "cat":
                name, n, share = extra
                ui.text(surf, name, x0, y, T.TEXT, f13, 130)
                bw = max(40, card_w - 260)
                ui.box(surf, (x0 + 140, y + 4, bw, 9), T.BUTTON_HI, None, 4)
                if n:
                    pygame.draw.rect(surf, T.ACCENT, (x0 + 140, y + 4, max(4, int(bw * share)), 9), 0, 4)
                ui.text(surf, _size(n), x0 + 150 + bw, y, T.MUTED, f12, 80)
            elif text == "key":
                combo, what = extra
                cw_ = ui.width(combo, f13) + 18
                ui.box(surf, (x0, y - 3, cw_, 23), T.BUTTON, T.FIELD_BORDER, 6)
                ui.text(surf, combo, x0 + 9, y, T.TEXT, f13)
                ui.text(surf, what, x0 + 240, y, T.TEXT, f13, max(40, card_w - 270))
            elif text == "kv":
                k, v = extra
                kw = min(180, max(90, card_w // 3))
                ui.text(surf, k, x0, y, T.MUTED, f13, kw)
                ui.text(surf, v, x0 + kw + 10, y, T.TEXT, f13, max(40, card_w - kw - 42))
            else:
                ui.text(surf, text, x0, y, extra or T.TEXT, f13, max(40, card_w - 32))

        for wgt in self.form.widgets:
            if wgt.visible and wgt.rect.bottom >= vis_top and wgt.rect.y <= vis_bot:
                wgt.draw(surf)

        if self.max_scroll > 0:
            track_top = HEADER_H + 6
            track_h = max(24, h - FOOTER_H - track_top - 6)
            thumb_h = max(24, track_h * track_h // (track_h + self.max_scroll))
            thumb_y = track_top + (track_h - thumb_h) * self.scroll // max(1, self.max_scroll)
            pygame.draw.rect(surf, T.MUTED, (w - 8, thumb_y, 4, thumb_h), 0, 2)

        pygame.draw.rect(surf, T.WIN_BG, (SIDE_W, 0, w - SIDE_W, HEADER_H))
        head = "Resultados de la búsqueda" if self.search.text.strip() else SECTIONS[self.section]
        ui.text(surf, head, card_x, 14, T.TEXT, ui.font(22, True), max(80, w - card_x - 24))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, HEADER_H - 1), (w, HEADER_H - 1))
        pygame.draw.rect(surf, T.WIN_BG, (SIDE_W, h - FOOTER_H, w - SIDE_W, FOOTER_H))
        if self.msg:
            ui.text(surf, self.msg, card_x, h - FOOTER_H + 5, T.ACCENT, f12, max(60, w - card_x - 16))

        pygame.draw.rect(surf, T.TITLE_BG, (0, 0, SIDE_W, h))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W - 1, 0), (SIDE_W - 1, h))
        self.search.draw(surf)
        step = self.item_h()
        for i, name in enumerate(SECTIONS):
            r = pygame.Rect(10, SIDE_TOP + step * i, SIDE_W - 20, step - 2)
            active = i == self.section and not self.search.text.strip()
            bg = T.TITLE_BG
            if active:
                bg = T.ACCENT
                ui.box(surf, r, bg, T.FIELD_BORDER if contrast else None, 8)
            elif i == self.side_hover:
                bg = T.BUTTON_HI
                ui.box(surf, r, bg, T.FIELD_BORDER if contrast else None, 8)
            fg = T.ACCENT_TEXT if active else T.TEXT
            _icon(surf, i, r.x + 8, r.centery - 8, fg, bg)
            ui.text(surf, name, r.x + 32, r.y + (r.h - f13.get_height()) // 2, fg, f13, r.w - 36)

    def item_h(self):
        return max(22, min(ITEM_H, (self.win.h - SIDE_TOP - 4) // len(SECTIONS)))

    def _side_index_at(self, pos):
        if pos is None or pos[0] >= SIDE_W or pos[1] < SIDE_TOP:
            return -1
        i = (pos[1] - SIDE_TOP) // self.item_h()
        return i if i < len(SECTIONS) else -1

    def search_event(self, ev, pos):
        before = self.search.text
        used = self.search.event(ev, pos)
        if self.search.text != before:
            self.scroll = 0
            self.flash = None
            self.build()
        return used

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nh = self._side_index_at(pos)
            changed = nh != self.side_hover
            self.side_hover = nh
            return self.form.event(ev, pos) or changed

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            if self.form.event(ev, pos):
                return True
            return self._set_scroll(self.scroll + (-36 if ev.button == 4 else 36))

        if hasattr(pygame, "MOUSEWHEEL") and ev.type == pygame.MOUSEWHEEL:
            return self._set_scroll(self.scroll - 36 * ev.y)

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            was = self.search.focus
            self.search_event(ev, pos)
            if pos[0] < SIDE_W:
                for wgt in self.form.widgets:
                    if isinstance(wgt, ui.Field):
                        wgt.focus = False
                i = self._side_index_at(pos)
                if i >= 0:
                    _sfx("click")
                    self.go(i)
                return True
            if pos[1] < HEADER_H or pos[1] >= self.win.h - FOOTER_H:
                return was

        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_f and ui.ctrl(ev):
                self.search.focus = True
                return True
            if self.search.focus:
                if ev.key == pygame.K_ESCAPE:
                    self.go(self.section)
                    return True
                return self.search_event(ev, pos)

        used = self.form.event(ev, pos)
        if used and ev.type == pygame.MOUSEBUTTONUP:
            self.msg = self.msg or "Guardado"
        elif used and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for wgt in self.form.widgets:
                if isinstance(wgt, (Choice, Toggle)) and wgt.rect.collidepoint(pos):
                    self.msg = "Guardado"
                    break
        elif not used and ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_UP, pygame.K_DOWN):
                _sfx("click")
                self.go((self.section + (-1 if k == pygame.K_UP else 1)) % len(SECTIONS))
                return True
            page_step = max(80, self.win.h - HEADER_H - FOOTER_H - 40)
            if k == pygame.K_PAGEUP:
                return self._set_scroll(self.scroll - page_step)
            if k == pygame.K_PAGEDOWN:
                return self._set_scroll(self.scroll + page_step)
            if k == pygame.K_HOME:
                return self._set_scroll(0)
            if k == pygame.K_END:
                return self._set_scroll(self.max_scroll)
        return used


def _size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%.1f %s" % (n, unit)) if unit != "B" else "%d B" % n
        n /= 1024.0


def _tree(path, depth=0):
    """Bytes used by a file or folder."""
    import os
    try:
        st = os.stat(path)
        if not st[0] & 0x4000:
            return st[6]
        if depth > 8:
            return 0
        return sum(_tree(path + "/" + n, depth + 1) for n in os.listdir(path))
    except OSError:
        return 0


CATEGORY = {"documentos": "Documentos", "imagenes": "Imágenes", "musica": "Música", "videos": "Vídeos",
            "descargas": "Descargas", "apps": "Aplicaciones", "system": "Sistema y actualizaciones",
            ".papelera": "Papelera", ".instantaneas": "Instantáneas"}


def _measure(out):
    import os
    sizes = {}
    try:
        for name in os.listdir("/disk"):
            cat = CATEGORY.get(name.lower(), "Otros")
            sizes[cat] = sizes.get(cat, 0) + _tree("/disk/" + name)
    except OSError:
        pass
    out["sizes"] = sorted(sizes.items(), key=lambda kv: -kv[1])
    out["done"] = out["fresh"] = True


def _remove_all(folder):
    import os
    for name in os.listdir(folder):
        path = folder.rstrip("/") + "/" + name
        try:
            if os.stat(path)[0] & 0x4000:
                _remove_all(path)
                os.rmdir(path)
            else:
                os.remove(path)
        except OSError:
            pass
