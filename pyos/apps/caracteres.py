# pyos-app
# name: Mapa de caracteres
# icon: caracteres
# mode: window
#
# Visor de caracteres estilo macOS Liquid Glass. Busca por caracter, nombre o
# codigo Unicode (U+XXXX), filtra por categoria y haz clic para copiar.
import time
import pygame
from desktop import theme as T, ui, glass, clipboard
from desktop.wm import App as Base

_TABS = (
    ("Todos", "Todos"),
    ("Acentos", "Acentos"),
    ("Simbolos", "Símbolos"),
    ("Matematicas", "Matemáticas"),
    ("Flechas", "Flechas"),
    ("Monedas", "Monedas"),
    ("Griego", "Griego"),
)

_MATH_CHARS = "+-*/=<>%±×÷−≡¬^~¹²³¼½¾µ°·"
_ARROW_CHARS = "←↑→↓↔↻▲▶▼◀"
_CURRENCY_CHARS = "$¢£¤¥€"
_GREEK_CHARS = "µαβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
_SYMBOL_CHARS = (
    "¡¿§¶©®™°•·–—‘’“”«»…"
    "★☆●♠♣♥♦♪♫☀☁✓✕✂✎⌨⌕⌂☰"
    "─│┌┐└┘█░▒▓¦¨¯´¸"
    "!\"#&'(),.:;?@[\\]_`{|}"
)

_CHAR_NAMES = {
    "!": "Signo de exclamacion de cierre",
    "\"": "Comillas dobles rectas",
    "#": "Almohadilla / Numeral",
    "$": "Signo de dolar (moneda)",
    "%": "Porcentaje (por ciento)",
    "&": "Ampersand (y comercial)",
    "'": "Apostrofe / Comilla simple recta",
    "(": "Parentesis izquierdo (abrir)",
    ")": "Parentesis derecho (cerrar)",
    "*": "Asterisco (multiplicacion)",
    "+": "Signo mas (suma)",
    ",": "Coma",
    "-": "Guion / Signo menos",
    ".": "Punto",
    "/": "Barra diagonal (division)",
    ":": "Dos puntos",
    ";": "Punto y coma",
    "<": "Menor que",
    "=": "Signo igual",
    ">": "Mayor que",
    "?": "Signo de interrogacion de cierre",
    "@": "Arroba",
    "[": "Corchete izquierdo (abrir)",
    "\\": "Barra invertida",
    "]": "Corchete derecho (cerrar)",
    "^": "Acento circunflejo / Potencia",
    "_": "Guion bajo",
    "`": "Acento grave",
    "{": "Llave izquierda (abrir)",
    "|": "Barra vertical (tuberia)",
    "}": "Llave derecha (cerrar)",
    "~": "Virgulilla / Tilde aproximado",
    "¡": "Signo de exclamacion abierto",
    "¢": "Centavo (moneda)",
    "£": "Libra esterlina (moneda)",
    "¤": "Simbolo de moneda generica",
    "¥": "Yen / Yuan (moneda)",
    "¦": "Barra vertical partida",
    "§": "Signo de seccion (parrafo)",
    "¨": "Dieresis",
    "©": "Derechos de autor (copyright)",
    "ª": "Indicador ordinal femenino",
    "«": "Comilla angular izquierda",
    "¬": "Negacion logica",
    "®": "Marca registrada",
    "¯": "Macron (barra superior)",
    "°": "Grado (temperatura / angulo)",
    "±": "Mas o menos",
    "²": "Superindice dos (al cuadrado)",
    "³": "Superindice tres (al cubo)",
    "´": "Acento agudo",
    "µ": "Micro / Mu griega",
    "¶": "Calderon (signo de parrafo)",
    "·": "Punto medio",
    "¸": "Cedilla",
    "¹": "Superindice uno",
    "º": "Indicador ordinal masculino",
    "»": "Comilla angular derecha",
    "¼": "Fraccion un cuarto",
    "½": "Fraccion un medio",
    "¾": "Fraccion tres cuartos",
    "¿": "Signo de interrogacion abierto",
    "×": "Signo de multiplicacion (por)",
    "÷": "Signo de division (entre)",
    "Ð": "Eth mayuscula (islandes)",
    "ð": "Eth minuscula (islandes)",
    "Þ": "Thorn mayuscula",
    "þ": "Thorn minuscula",
    "ß": "Eszett (doble s alemana)",
    "Æ": "Ligadura AE mayuscula",
    "æ": "Ligadura ae minuscula",
    "Ø": "O mayuscula tachada",
    "ø": "o minuscula tachada",
    "Ñ": "N mayuscula con virgulilla (enie)",
    "ñ": "n minuscula con virgulilla (enie)",
    "Ç": "C mayuscula con cedilla",
    "ç": "c minuscula con cedilla",
    "–": "Guion corto (en dash)",
    "—": "Raya larga (em dash)",
    "‘": "Comilla simple izquierda",
    "’": "Comilla simple derecha",
    "“": "Comilla doble izquierda",
    "”": "Comilla doble derecha",
    "•": "Vineta (punto grueso)",
    "…": "Puntos suspensivos",
    "€": "Euro (moneda)",
    "™": "Marca comercial (trademark)",
    "←": "Flecha a la izquierda",
    "↑": "Flecha hacia arriba",
    "→": "Flecha a la derecha",
    "↓": "Flecha hacia abajo",
    "↔": "Flecha doble horizontal",
    "↻": "Flecha circular (recargar)",
    "−": "Signo menos matematico",
    "≡": "Identico a / Congruente",
    "⌂": "Casa / Inicio",
    "⌕": "Lupa / Buscar",
    "⌨": "Teclado",
    "─": "Linea horizontal (caja)",
    "│": "Linea vertical (caja)",
    "┌": "Esquina superior izquierda",
    "┐": "Esquina superior derecha",
    "└": "Esquina inferior izquierda",
    "┘": "Esquina inferior derecha",
    "█": "Bloque solido lleno",
    "░": "Sombreado claro",
    "▒": "Sombreado medio",
    "▓": "Sombreado oscuro",
    "▲": "Triangulo hacia arriba",
    "▶": "Triangulo derecha (reproducir)",
    "▼": "Triangulo hacia abajo",
    "◀": "Triangulo izquierda",
    "●": "Circulo relleno",
    "☀": "Sol (clima)",
    "☁": "Nube (clima)",
    "★": "Estrella rellena",
    "☆": "Estrella vacia",
    "☰": "Menu (tres barras)",
    "♠": "Picas (naipe)",
    "♣": "Trebol (naipe)",
    "♥": "Corazon (naipe)",
    "♦": "Diamante (naipe)",
    "♪": "Nota musical (corchea)",
    "♫": "Notas musicales",
    "✂": "Tijeras (cortar)",
    "✎": "Lapiz (editar)",
    "✓": "Verificado (check / listo)",
    "✕": "Cruz de cierre (equis)",
}

_LATIN_ACCENTS = (
    ("ÀÁÂÃÄÅ", "A", "mayuscula"), ("ÈÉÊË", "E", "mayuscula"), ("ÌÍÎÏ", "I", "mayuscula"),
    ("ÒÓÔÕÖ", "O", "mayuscula"), ("ÙÚÛÜ", "U", "mayuscula"), ("Ý", "Y", "mayuscula"),
    ("àáâãäå", "a", "minuscula"), ("èéêë", "e", "minuscula"), ("ìíîï", "i", "minuscula"),
    ("òóôõö", "o", "minuscula"), ("ùúûü", "u", "minuscula"), ("ýÿ", "y", "minuscula"),
)
_DIACRITIC_NAMES = {
    0xC0: "con acento grave", 0xC1: "con tilde aguda", 0xC2: "con circunflejo",
    0xC3: "con virgulilla", 0xC4: "con dieresis", 0xC5: "con anillo",
    0xC8: "con acento grave", 0xC9: "con tilde aguda", 0xCA: "con circunflejo",
    0xCB: "con dieresis", 0xCC: "con acento grave", 0xCD: "con tilde aguda",
    0xCE: "con circunflejo", 0xCF: "con dieresis", 0xD2: "con acento grave",
    0xD3: "con tilde aguda", 0xD4: "con circunflejo", 0xD5: "con virgulilla",
    0xD6: "con dieresis", 0xD9: "con acento grave", 0xDA: "con tilde aguda",
    0xDB: "con circunflejo", 0xDC: "con dieresis", 0xDD: "con tilde aguda",
}
for _grp, _base, _case in _LATIN_ACCENTS:
    for _ch in _grp:
        _cp = ord(_ch)
        _key = _cp - 32 if _cp >= 224 and _cp != 255 else _cp
        _dname = "con dieresis" if _cp == 255 else _DIACRITIC_NAMES.get(_key, "acentuada")
        _CHAR_NAMES[_ch] = "Letra %s %s %s" % (_base, _case, _dname)

_NORM_MAP = {
    "á": "a", "à": "a", "â": "a", "ã": "a", "ä": "a", "å": "a",
    "é": "e", "è": "e", "ê": "e", "ë": "e",
    "í": "i", "ì": "i", "î": "i", "ï": "i",
    "ó": "o", "ò": "o", "ô": "o", "õ": "o", "ö": "o", "ø": "o",
    "ú": "u", "ù": "u", "û": "u", "ü": "u",
    "ñ": "n", "ç": "c", "ý": "y", "ÿ": "y",
}


def _norm(s):
    out = []
    for ch in s.lower():
        out.append(_NORM_MAP.get(ch, ch))
    return "".join(out)


def _char_name(ch):
    n = _CHAR_NAMES.get(ch)
    if n:
        return n
    cp = ord(ch)
    if 65 <= cp <= 90:
        return "Letra mayuscula %s" % ch
    if 97 <= cp <= 122:
        return "Letra minuscula %s" % ch
    if 48 <= cp <= 57:
        return "Digito %s" % ch
    return "Caracter Unicode U+%04X" % cp


def _sfx_click():
    try:
        from desktop import sounds
        sounds.play("click")
    except Exception:
        pass


def _load_font_chars():
    f = ui.font(15)
    get_atlas = getattr(f, "_a", None)
    atlas = get_atlas() if callable(get_atlas) else None
    if atlas and getattr(atlas, "glyphs", None):
        out = []
        for c in sorted(atlas.glyphs):
            if c <= 32 or c in (160, 173):
                continue
            g = atlas.glyphs[c]
            if len(g) >= 4 and (g[2] <= 0 or g[3] <= 0):
                continue
            out.append(chr(c))
        return out
    fallback = [chr(c) for c in range(33, 127)] + [
        chr(c) for c in range(161, 256) if c != 173
    ]
    extra = "•–—‘’“”…€←↑→↓✓✕★●▶◀▲▼™−·─│┌┐└┘█░▒▓↻⌂☆☰♠♥♦♣♪♫☀☁✎✂⌨⌕↔≡"
    seen = set(fallback)
    for ch in extra:
        if ch not in seen:
            fallback.append(ch)
            seen.add(ch)
    return fallback


class App(Base):
    title = "Mapa de caracteres"
    size = (760, 500)
    resizable = True

    def __init__(self, win):
        Base.__init__(self, win)
        all_chars = _load_font_chars()
        avail = set(all_chars)

        self._cat_chars = {}
        self._cat_chars["Todos"] = list(all_chars)
        self._cat_chars["Acentos"] = [
            ch for ch in all_chars
            if (192 <= ord(ch) <= 255 and ord(ch) not in (215, 247)) or ord(ch) in (170, 186)
        ]
        self._cat_chars["Simbolos"] = self._ordered_filter(_SYMBOL_CHARS, avail)
        self._cat_chars["Matematicas"] = self._ordered_filter(_MATH_CHARS, avail)
        self._cat_chars["Flechas"] = self._ordered_filter(_ARROW_CHARS, avail)
        self._cat_chars["Monedas"] = self._ordered_filter(_CURRENCY_CHARS, avail)
        greek = [ch for ch in _GREEK_CHARS if ch in avail]
        for ch in all_chars:
            if 0x0370 <= ord(ch) <= 0x03FF and ch not in greek:
                greek.append(ch)
        self._cat_chars["Griego"] = greek

        # Precompute character metadata once (zero per-frame string formatting)
        self._meta = {}
        for ch in all_chars:
            cp = ord(ch)
            name = _char_name(ch)
            hx = "U+%04X" % cp
            dc = "Dec %d" % cp
            cat = self._detect_cat(ch)
            search_key = "%s %s %s %04x %d %s" % (ch.lower(), _norm(name), hx.lower(), cp, cp, _norm(cat))
            self._meta[ch] = (ch, name, hx, dc, cat, search_key)

        self.category = "Todos"
        self.chars = list(all_chars)
        self.top = 0
        self.selected = 0 if self.chars else -1
        self.hover_idx = -1
        self.hover_tab = None
        self.hover_recent = -1
        self.recent = []
        self._last_query = ""
        self._copied_msg = ""
        self._copied_at = 0

        self.form = ui.Form()
        self.field = self.form.add(ui.Field((14, 9, 260, 30), "", self._on_search_enter,
                                            placeholder="Buscar nombre, caracter o U+XXXX..."))
        self.clear_btn = self.form.add(ui.Button((280, 9, 28, 30), "✕", self._clear_search))
        self.copy_btn = self.form.add(ui.Button((0, 0, 120, 32), "Copiar", self.copy, primary=True))

        # Cached layout geometry
        self._cols = 10
        self._rows = 8
        self._cell = 38
        self._header_h = 46
        self._footer_h = 26
        self._wide_mode = True
        self._tab_rects = []
        self._cell_rects = []
        self._recent_rects = []
        self._grid_rect = pygame.Rect(0, 0, 100, 100)
        self._insp_rect = pygame.Rect(0, 0, 100, 100)
        self._preview_rect = pygame.Rect(0, 0, 80, 80)
        self._count_rect = pygame.Rect(0, 0, 80, 24)
        self._scroll_track = pygame.Rect(0, 0, 6, 40)
        self._scroll_hit = pygame.Rect(0, 0, 14, 40)
        self._thumb_rect = pygame.Rect(0, 0, 4, 20)
        self._dragging_scroll = False
        self._recompute_layout()

    @staticmethod
    def _ordered_filter(seq, avail):
        out = []
        seen = set()
        for ch in seq:
            if ch in avail and ch not in seen:
                out.append(ch)
                seen.add(ch)
        return out

    @staticmethod
    def _detect_cat(ch):
        cp = ord(ch)
        if ch in _CURRENCY_CHARS:
            return "Monedas"
        if ch in _ARROW_CHARS:
            return "Flechas"
        if ch in _GREEK_CHARS or (0x0370 <= cp <= 0x03FF):
            return "Griego"
        if (192 <= cp <= 255 and cp not in (215, 247)) or cp in (170, 186):
            return "Acentos"
        if ch in _MATH_CHARS:
            return "Matematicas"
        if ch in _SYMBOL_CHARS:
            return "Simbolos"
        if 65 <= cp <= 90 or 97 <= cp <= 122:
            return "Letras"
        if 48 <= cp <= 57:
            return "Numeros"
        return "Simbolos"

    def _recompute_layout(self):
        w, h = max(220, self.win.w), max(160, self.win.h)
        self._header_h = 46
        self._footer_h = 26

        # Header controls
        count_w = 104
        clear_w = 28
        search_w = max(80, w - 28 - count_w - clear_w - 18)
        self.field.rect = pygame.Rect(14, 8, search_w, 30)
        self.clear_btn.rect = pygame.Rect(14 + search_w + 6, 8, clear_w, 30)
        self.clear_btn.visible = bool(self.field.text)
        self._count_rect = pygame.Rect(w - 14 - count_w, 11, count_w, 24)

        # Category pill tabs (auto-wrap onto 2 rows if window is narrow)
        tab_f = ui.font(12, bold=True)
        tx, ty, tab_h, gap = 14, self._header_h + 7, 26, 6
        self._tab_rects = []
        for cid, label in _TABS:
            tw = max(48, ui.width(label, tab_f) + 18)
            if tx + tw > w - 14 and tx > 14:
                tx = 14
                ty += tab_h + 5
            self._tab_rects.append((cid, label, pygame.Rect(tx, ty, tw, tab_h)))
            tx += tw + gap
        tabs_bottom = ty + tab_h + 8

        # Main split: right inspector on normal/wide windows, bottom inspector on narrow
        body_y = tabs_bottom
        body_h = max(80, h - body_y - self._footer_h - 6)
        self._wide_mode = w >= 520

        if self._wide_mode:
            insp_w = max(206, min(252, int(w * 0.30)))
            grid_w = max(120, w - insp_w - 38)
            self._grid_rect = pygame.Rect(14, body_y, grid_w, body_h)
            self._insp_rect = pygame.Rect(14 + grid_w + 10, body_y, insp_w, body_h)
        else:
            insp_h = max(116, min(144, body_h // 2))
            grid_h = max(72, body_h - insp_h - 8)
            self._grid_rect = pygame.Rect(14, body_y, w - 28, grid_h)
            self._insp_rect = pygame.Rect(14, body_y + grid_h + 8, w - 28, insp_h)

        # Grid cell geometry (cached rects)
        gx, gy, gw, gh = self._grid_rect
        pad = 10
        scroll_space = 12
        cell = 38 if gw >= 300 and gh >= 220 else 34
        gap_c = 4
        step = cell + gap_c
        cols = max(1, (gw - pad * 2 - scroll_space + gap_c) // step)
        rows = max(1, (gh - pad * 2 + gap_c) // step)
        used_w = cols * cell + (cols - 1) * gap_c
        start_x = gx + max(pad, (gw - scroll_space - used_w) // 2)
        start_y = gy + pad
        self._cell = cell
        self._cols = cols
        self._rows = rows
        self._cell_rects = [
            pygame.Rect(start_x + (k % cols) * step, start_y + (k // cols) * step, cell, cell)
            for k in range(rows * cols)
        ]
        self._scroll_track = pygame.Rect(gx + gw - 9, gy + 8, 5, max(12, gh - 16))
        self._scroll_hit = pygame.Rect(gx + gw - 13, gy + 8, 13, max(12, gh - 16))

        # Inspector layout
        ix, iy, iw, ih = self._insp_rect
        if self._wide_mode:
            box_sz = max(76, min(116, iw - 44, ih - 178))
            self._preview_rect = pygame.Rect(ix + (iw - box_sz) // 2, iy + 14, box_sz, box_sz)
            btn_y = iy + ih - 44
            self.copy_btn.rect = pygame.Rect(ix + 14, btn_y, iw - 28, 32)
            # Optional recent pills row above button if enough vertical space
            rec_y = iy + 14 + box_sz + 82
            self._recent_rects = []
            if btn_y - rec_y >= 46:
                rx = ix + 14
                pill = 26
                while rx + pill <= ix + iw - 14 and len(self._recent_rects) < 6:
                    self._recent_rects.append(pygame.Rect(rx, rec_y + 18, pill, pill))
                    rx += pill + 5
        else:
            box_sz = max(64, min(96, ih - 24))
            self._preview_rect = pygame.Rect(ix + 12, iy + (ih - box_sz) // 2, box_sz, box_sz)
            btn_w = min(116, max(76, iw // 4))
            self.copy_btn.rect = pygame.Rect(ix + iw - btn_w - 12, iy + ih - 42, btn_w, 30)
            self._recent_rects = []

        self._clamp_scroll()
        self._ensure_selected_visible()

    def resized(self, w, h):
        self._recompute_layout()

    def rows(self):
        return self._rows

    def _max_top(self):
        total_rows = (len(self.chars) + self._cols - 1) // self._cols
        return max(0, total_rows - self._rows)

    def _clamp_scroll(self):
        self.top = max(0, min(self._max_top(), self.top))

    def _ensure_selected_visible(self):
        if not (0 <= self.selected < len(self.chars)):
            return
        r = self.selected // self._cols
        if r < self.top:
            self.top = r
        elif r >= self.top + self._rows:
            self.top = r - self._rows + 1
        self._clamp_scroll()

    def _apply_filter(self, preserve_char=None):
        base = self._cat_chars.get(self.category, self._cat_chars["Todos"])
        q = _norm(self.field.text.strip())
        if not q:
            self.chars = list(base)
        else:
            raw_q = self.field.text.strip().lower()
            tokens = q.split()
            out = []
            for ch in base:
                sk = self._meta[ch][5]
                if raw_q == ch.lower():
                    out.append(ch)
                elif all(t in sk for t in tokens):
                    out.append(ch)
            self.chars = out

        self.clear_btn.visible = bool(self.field.text)
        if not self.chars:
            self.selected = -1
            self.top = 0
        elif preserve_char and preserve_char in self.chars:
            self.selected = self.chars.index(preserve_char)
            self._ensure_selected_visible()
        else:
            self.selected = 0
            self.top = 0
        self.hover_idx = -1

    def _set_category(self, cid):
        if cid == self.category:
            return
        cur = self.chars[self.selected] if 0 <= self.selected < len(self.chars) else None
        self.category = cid
        self._apply_filter(preserve_char=cur)
        _sfx_click()

    def _clear_search(self):
        if self.field.text:
            cur = self.chars[self.selected] if 0 <= self.selected < len(self.chars) else None
            self.field.set("")
            self._last_query = ""
            self._apply_filter(preserve_char=cur)

    def _on_search_enter(self, _text):
        if 0 <= self.selected < len(self.chars):
            _sfx_click()
            self.copy()

    def _push_recent(self, ch):
        if ch in self.recent:
            self.recent.remove(ch)
        self.recent.insert(0, ch)
        if len(self.recent) > 8:
            del self.recent[8:]

    def _copy_char(self, ch):
        clipboard.set(ch)
        self._push_recent(ch)
        hx = self._meta[ch][2]
        self._copied_msg = "Copiado: '%s' (%s)" % (ch, hx)
        self._copied_at = time.ticks_ms()
        ui.toast("Copiado: " + ch)

    def copy(self):
        if not (0 <= self.selected < len(self.chars)):
            return
        self._copy_char(self.chars[self.selected])

    def _select_and_copy(self, idx):
        if 0 <= idx < len(self.chars):
            self.selected = idx
            self._ensure_selected_visible()
            _sfx_click()
            self.copy()

    def tick(self, now_ms):
        if self._copied_msg and time.ticks_diff(now_ms, self._copied_at) >= 2500:
            self._copied_msg = ""
            return True
        return False

    def _cell_colors(self):
        if glass.is_contrast():
            return (16, 16, 16), T.FIELD_BORDER, (56, 56, 56), T.MUTED
        if glass.is_dark():
            return (46, 50, 62), None, T.SELECT, T.ACCENT
        return (242, 246, 252), None, T.SELECT, T.ACCENT

    def draw(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)

        # Liquid Glass top toolbar
        hdr_panel = glass.panel(w, self._header_h, radius=0, alpha=170, border=False)
        surf.blit(hdr_panel, (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, self._header_h - 1), (w, self._header_h - 1))

        # Result count pill
        n = len(self.chars)
        cnt_lbl = "%d %s" % (n, "caracter" if n == 1 else "caracteres")
        ui.box(surf, self._count_rect, T.BUTTON, T.FIELD_BORDER if glass.is_contrast() else None, 12)
        cf = ui.font(11, bold=True)
        ui.text(surf, cnt_lbl, self._count_rect.centerx,
                self._count_rect.y + (self._count_rect.h - cf.get_height()) // 2,
                T.MUTED, cf, self._count_rect.w - 10, center=True)

        # Category Liquid Glass filter pills
        tab_f = ui.font(12, bold=True)
        for cid, label, r in self._tab_rects:
            active = cid == self.category
            hov = cid == self.hover_tab
            if active:
                fill = T.ACCENT
                border = T.ACCENT_TEXT if glass.is_contrast() else None
                fg = T.ACCENT_TEXT
            elif hov:
                fill = T.BUTTON_HI
                border = T.FIELD_BORDER
                fg = T.TEXT
            else:
                fill = T.BUTTON
                border = T.FIELD_BORDER if glass.is_contrast() else T.DIVIDER
                fg = T.MUTED if not glass.is_contrast() else T.TEXT
            ui.box(surf, r, fill, border, 12)
            ui.text(surf, label, r.centerx, r.y + (r.h - tab_f.get_height()) // 2,
                    fg, tab_f, r.w - 10, center=True)

        # Grid Liquid Glass Card
        card_bg = T.FIELD
        ui.box(surf, self._grid_rect, card_bg, T.FIELD_BORDER if glass.is_contrast() else T.DIVIDER, 12)

        # Glyph cells (zero per-frame Rect allocations)
        glyph_f = ui.font(18)
        gy_off = (self._cell - glyph_f.get_height()) // 2
        norm_fill, norm_border, hov_fill, hov_border = self._cell_colors()
        base_i = self.top * self._cols

        if not self.chars:
            ef = ui.font(15, bold=True)
            sf = ui.font(12)
            cy = self._grid_rect.centery - 18
            ui.text(surf, "Sin resultados", self._grid_rect.centerx, cy, T.TEXT, ef,
                    self._grid_rect.w - 24, center=True)
            ui.text(surf, "Prueba otro nombre, caracter o U+XXXX", self._grid_rect.centerx, cy + 24,
                    T.MUTED, sf, self._grid_rect.w - 24, center=True)
        else:
            for k, r in enumerate(self._cell_rects):
                i = base_i + k
                if i >= n:
                    break
                ch = self.chars[i]
                sel = i == self.selected
                hov = i == self.hover_idx
                if sel:
                    ui.box(surf, r, T.ACCENT, T.ACCENT_TEXT if glass.is_contrast() else None, 8)
                    fg = T.ACCENT_TEXT
                elif hov:
                    ui.box(surf, r, hov_fill, hov_border, 8)
                    fg = T.TEXT
                else:
                    if norm_border:
                        ui.box(surf, r, norm_fill, norm_border, 8)
                    else:
                        pygame.draw.rect(surf, norm_fill, r, 0, 8)
                    fg = T.TEXT
                ui.text(surf, ch, r.centerx, r.y + gy_off, fg, glyph_f, center=True)

            if self.category == "Griego" and n <= 2:
                nf = ui.font(11)
                ui.text(surf, "La fuente del sistema incluye µ (U+00B5)",
                        self._grid_rect.centerx, self._grid_rect.bottom - 24,
                        T.MUTED, nf, self._grid_rect.w - 24, center=True)

        # macOS pill scrollbar
        total_rows = (n + self._cols - 1) // self._cols
        if total_rows > self._rows:
            tr = self._scroll_track
            th = max(20, tr.h * self._rows // total_rows)
            max_top = max(1, total_rows - self._rows)
            ty = tr.y + (tr.h - th) * self.top // max_top
            self._thumb_rect.x = tr.x
            self._thumb_rect.y = ty
            self._thumb_rect.w = tr.w
            self._thumb_rect.h = th
            pygame.draw.rect(surf, T.MUTED, self._thumb_rect, 0, 2)

        # Magnified Character Inspector Card (Liquid Glass)
        ir = self._insp_rect
        ipanel = glass.panel(ir.w, ir.h, radius=12, alpha=190, border=False)
        surf.blit(ipanel, ir.topleft)
        ui.box(surf, ir, None, T.FIELD_BORDER if glass.is_contrast() else T.DIVIDER, 12)

        self._draw_inspector(surf)

        # Form widgets (search field, clear button, copy button)
        self.form.draw(surf)

        # Bottom status bar
        fy = h - self._footer_h
        pygame.draw.line(surf, T.DIVIDER, (0, fy), (w, fy))
        ff = ui.font(11)
        if self._copied_msg:
            ok_col = T.GREEN if (glass.is_dark() or glass.is_contrast()) else (20, 134, 52)
            ui.text(surf, "✓ " + self._copied_msg, 14, fy + 6, ok_col, ui.font(11, bold=True), w - 110)
        else:
            ui.text(surf, "Clic en un caracter para copiar  ·  Ctrl+F buscar",
                    14, fy + 6, T.MUTED, ff, w - 110)
        ui.text(surf, "Ctrl+C copiar", w - 14 - ui.width("Ctrl+C copiar", ff), fy + 6, T.MUTED, ff)

    def _draw_inspector(self, surf):
        ir = self._insp_rect
        pr = self._preview_rect
        ui.box(surf, pr, T.FIELD, T.FIELD_BORDER, 12)

        # Subtle baseline / center crosshair inside preview box
        if not glass.is_contrast():
            pygame.draw.line(surf, T.DIVIDER, (pr.x + 10, pr.centery), (pr.right - 10, pr.centery))
            pygame.draw.line(surf, T.DIVIDER, (pr.centerx, pr.y + 10), (pr.centerx, pr.bottom - 10))

        if not (0 <= self.selected < len(self.chars)):
            f_big = ui.font(32, bold=True)
            ui.text(surf, "—", pr.centerx, pr.y + (pr.h - f_big.get_height()) // 2, T.MUTED, f_big, center=True)
            tx = pr.x if self._wide_mode else pr.right + 14
            ty = pr.bottom + 12 if self._wide_mode else ir.y + 16
            ui.text(surf, "Sin seleccion", tx, ty, T.MUTED, ui.font(13, bold=True))
            return

        ch = self.chars[self.selected]
        _, name, hx, dc, cat, _ = self._meta[ch]

        # Huge glyph
        f_big = ui.font(44, bold=True)
        ui.text(surf, ch, pr.centerx, pr.y + (pr.h - f_big.get_height()) // 2, T.TEXT, f_big, center=True)

        if self._wide_mode:
            tx = ir.x + 14
            tw = ir.w - 28
            ty = pr.bottom + 10
            nf = ui.font(13, bold=True)
            lines = ui.wrap(name, tw, nf)[:2]
            for j, line in enumerate(lines):
                ui.text(surf, line, ir.centerx, ty + j * 17, T.TEXT, nf, tw, center=True)

            # Codepoint & decimal badge
            badge_y = ty + 38
            mf = ui.font(13, bold=True, mono=True)
            code_str = "%s  ·  %s" % (hx, dc)
            badge_r = (tx, badge_y, tw, 24)
            ui.box(surf, badge_r, T.BUTTON, T.FIELD_BORDER if glass.is_contrast() else None, 8)
            ui.text(surf, code_str, ir.centerx, badge_y + (24 - mf.get_height()) // 2,
                    T.ACCENT if not glass.is_contrast() else T.MUTED, mf, tw - 8, center=True)

            # Recent pills
            if self._recent_rects:
                rf = ui.font(11)
                ui.text(surf, "Recientes:", tx, self._recent_rects[0].y - 16, T.MUTED, rf, tw)
                gf = ui.font(13)
                for idx, rr in enumerate(self._recent_rects):
                    if idx >= len(self.recent):
                        break
                    rch = self.recent[idx]
                    hov = idx == self.hover_recent
                    ui.box(surf, rr, T.SELECT if hov else T.BUTTON,
                           T.ACCENT if hov else (T.FIELD_BORDER if glass.is_contrast() else T.DIVIDER), 6)
                    ui.text(surf, rch, rr.centerx, rr.y + (rr.h - gf.get_height()) // 2, T.TEXT, gf, center=True)
        else:
            tx = pr.right + 12
            tw = max(40, ir.right - tx - 12)
            nf = ui.font(13, bold=True)
            ui.text(surf, name, tx, ir.y + 14, T.TEXT, nf, tw)
            mf = ui.font(13, bold=True, mono=True)
            ui.text(surf, "%s · %s" % (hx, dc), tx, ir.y + 36,
                    T.ACCENT if not glass.is_contrast() else T.MUTED, mf, tw)
            ui.text(surf, cat, tx, ir.y + 56, T.MUTED, ui.font(11), tw)

    def _hit_cell(self, pos):
        if not pos or not self._grid_rect.collidepoint(pos):
            return -1
        base_i = self.top * self._cols
        n = len(self.chars)
        for k, r in enumerate(self._cell_rects):
            i = base_i + k
            if i >= n:
                break
            if r.collidepoint(pos):
                return i
        return -1

    def _hit_tab(self, pos):
        if not pos:
            return None
        for cid, _, r in self._tab_rects:
            if r.collidepoint(pos):
                return cid
        return None

    def _hit_recent(self, pos):
        if not pos or not self._recent_rects:
            return -1
        for idx, r in enumerate(self._recent_rects):
            if idx < len(self.recent) and r.collidepoint(pos):
                return idx
        return -1

    def _scroll_to_y(self, y):
        max_top = self._max_top()
        if max_top <= 0:
            return
        tr = self._scroll_track
        span = max(1, tr.h - 20)
        frac = max(0.0, min(1.0, (y - tr.y - 10) / span))
        self.top = int(round(frac * max_top))
        self._clamp_scroll()

    def event(self, ev, pos):
        # Scrollbar drag
        if self._dragging_scroll:
            if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._dragging_scroll = False
                return True
            if ev.type == pygame.MOUSEMOTION and pos:
                self._scroll_to_y(pos[1])
                return True

        # Global shortcuts
        if ev.type == pygame.KEYDOWN:
            ctrl_down = ui.ctrl(ev)
            if ctrl_down and ev.key == pygame.K_f:
                self.field.focus = True
                self.field.cursor = len(self.field.text)
                return True
            if ev.key == pygame.K_ESCAPE:
                if self.field.text:
                    self._clear_search()
                    return True
                if self.field.focus:
                    self.field.focus = False
                    return True
            if ctrl_down and ev.key == pygame.K_c:
                if not self.field.focus or not self.field.text:
                    _sfx_click()
                    self.copy()
                    return True

        # Let Form widgets handle events first, then check live search change
        prev_text = self.field.text
        used = self.form.event(ev, pos)
        if self.field.text != prev_text:
            self._last_query = self.field.text
            cur = self.chars[self.selected] if 0 <= self.selected < len(self.chars) else None
            self._apply_filter(preserve_char=cur)
            return True
        if used:
            return True

        # Hover tracking
        if ev.type == pygame.MOUSEMOTION:
            changed = False
            ht = self._hit_tab(pos)
            if ht != self.hover_tab:
                self.hover_tab = ht
                changed = True
            hc = self._hit_cell(pos)
            if hc != self.hover_idx:
                self.hover_idx = hc
                changed = True
            hr = self._hit_recent(pos)
            if hr != self.hover_recent:
                self.hover_recent = hr
                changed = True
            return changed

        # Mouse wheel & clicks
        if ev.type == pygame.MOUSEBUTTONDOWN and pos:
            if ev.button in (4, 5) and self._grid_rect.collidepoint(pos):
                step = -2 if ev.button == 4 else 2
                old = self.top
                self.top = max(0, min(self._max_top(), self.top + step))
                return self.top != old

            if ev.button == 1:
                # Category tab click
                cid = self._hit_tab(pos)
                if cid is not None:
                    self.field.focus = False
                    self._set_category(cid)
                    return True

                # Scrollbar click/drag
                total_rows = (len(self.chars) + self._cols - 1) // self._cols
                if total_rows > self._rows and self._scroll_hit.collidepoint(pos):
                    self._dragging_scroll = True
                    self._scroll_to_y(pos[1])
                    return True

                # Glyph cell click -> select + copy + sfx
                idx = self._hit_cell(pos)
                if idx >= 0:
                    self.field.focus = False
                    self._select_and_copy(idx)
                    return True

                # Recent pill click -> copy + sfx
                ridx = self._hit_recent(pos)
                if ridx >= 0:
                    self.field.focus = False
                    rch = self.recent[ridx]
                    if rch in self.chars:
                        self._select_and_copy(self.chars.index(rch))
                    else:
                        _sfx_click()
                        self._copy_char(rch)
                    return True

                # Inspector preview box click -> copy current glyph
                if self._preview_rect.collidepoint(pos) and 0 <= self.selected < len(self.chars):
                    _sfx_click()
                    self.copy()
                    return True

                if self._grid_rect.collidepoint(pos):
                    self.field.focus = False
                    return True

        # Keyboard navigation inside grid (when search field not focused)
        if ev.type == pygame.KEYDOWN and not self.field.focus and self.chars:
            k = ev.key
            n = len(self.chars)
            cur = max(0, min(n - 1, self.selected))
            if k == pygame.K_LEFT:
                self.selected = max(0, cur - 1)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_RIGHT:
                self.selected = min(n - 1, cur + 1)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_UP:
                self.selected = max(0, cur - self._cols)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_DOWN:
                self.selected = min(n - 1, cur + self._cols)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_PAGEUP:
                self.selected = max(0, cur - self._cols * self._rows)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_PAGEDOWN:
                self.selected = min(n - 1, cur + self._cols * self._rows)
                self._ensure_selected_visible()
                return True
            if k == pygame.K_HOME:
                self.selected = 0
                self._ensure_selected_visible()
                return True
            if k == pygame.K_END:
                self.selected = n - 1
                self._ensure_selected_visible()
                return True
            if k in (pygame.K_RETURN, pygame.K_SPACE):
                _sfx_click()
                self.copy()
                return True

        return False
