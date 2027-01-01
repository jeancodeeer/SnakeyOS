# Instalar SnakeyOS: puts the system on the PC's own disk. kernel/installer.py does the
# work; this asks. The partition buttons only change a plan: the disk is not touched
# until the last page, after showing everything that is going to happen.
import _thread
import time
import pygame
from desktop import theme as T, ui, icons
from desktop.wm import App

WORD = "BORRAR"
ROW, VIEW = 34, 7
STEPS = ("Preparando el disco", "Dando formato", "Copiando el sistema", "Comprobando lo copiado",
         "Escribiendo el arranque")
KEYS = (("es", "España"), ("latam", "Latinoamérica"), ("us", "EE. UU."))


def _wm():
    from desktop import wm
    return wm.wm


class Installer(App):
    title = "Instalar SnakeyOS"
    size = (760, 540)
    resizable = False

    def __init__(self, win):
        App.__init__(self, win)
        from kernel import installer
        self.core = installer
        self.alone = getattr(_wm(), "setup", False)          # started from the boot menu
        self.plans, self.sel, self.top = [], None, 0          # sel: (plan, row or None)
        self.share, self.text, self.error, self.part = 0, "", "", None
        self.restart_at = None
        self.changed = True
        self.page = "no" if not installer.available() else "hello" if self.alone else "looking"
        self.make_form()
        if self.page == "looking":
            self.look()

    # ---- work, away from the desktop's thread ----
    def look(self):
        self.set_page("looking")

        def work():
            try:
                self.plans = self.core.plans()
                self.sel = None
                self.go("disks")
            except Exception as e:
                self.error = str(e) or repr(e)
                self.go("failed")
        _thread.start_new_thread(work, ())

    def work(self):
        try:
            from pyos import config
            keep = {}
            for key in ("teclado", "zona_minutos", "tema", "acento", "resolucion"):
                v = config.get(key)
                if v is not None:
                    keep[key] = v
            self.core.install(self.sel[0], self.part, keep, self.step)
            self.restart_at = time.ticks_ms() + 20000
            self.go("done")
        except Exception as e:
            self.error = str(e) or repr(e)
            self.go("failed")

    def step(self, share, text):
        self.share, self.text = share, text
        self.changed = True

    def go(self, page):
        _wm().later(lambda: self.set_page(page))

    def set_page(self, page):
        self.page = page
        self.make_form()
        self.changed = True

    # ---- the partition buttons ----
    def rows(self):
        """[(plan, row or None for the disk itself)]"""
        out = []
        for p in self.plans:
            out.append((p, None))
            out += [(p, r) for r in p.rows()]
        return out

    def act(self, fn):
        self.error = ""
        try:
            fn()
        except ValueError as e:
            self.error = str(e)
        self.set_page("disks")

    def delete(self):
        plan, row = self.sel

        def fn():
            plan.delete(row)
            self.sel = None
        self.act(fn)

    def create(self):
        plan, gap = self.sel
        top = gap.count >> 11

        def done(s):
            def fn():
                if not s.strip().isdigit() or not 1 <= int(s) <= top:
                    raise ValueError("Escribe un tamaño entre 1 y %d MB" % top)
                self.sel = (plan, plan.create(gap, int(s)))
            self.act(fn)
        _wm().ask("Nueva partición", "Tamaño en MB (máximo %d):" % top, str(top), done)

    def format(self):
        self.act(lambda: self.sel[0].format(self.sel[1]))

    def whole(self):
        plan = self.sel[0]

        def fn():
            self.sel = (plan, plan.whole())
        self.act(fn)

    def next(self):
        plan, row = self.sel

        def fn():
            self.part = row if row.n else plan.create(row)
            self.sel = (plan, self.part)
        self.act(fn)
        if not self.error:
            self.set_page("confirm")

    # ---- the window ----
    def make_form(self):
        w, h = self.win.w, self.win.h
        self.form = ui.Form()
        self.field = None

        def button(x, y, width, label, fn, primary=False):
            return self.form.add(ui.Button((x, y, width, 34), label, fn, primary=primary))
        low = h - 52
        if self.page == "hello":
            button(w // 2 - 110, 300, 220, "Instalar ahora", self.look, True)
            now = self.keyboard()
            for i, (code, label) in enumerate(KEYS):
                button(w // 2 - 207 + i * 140, 396, 134, label, lambda c=code: self.set_keyboard(c), code == now)
            button(24, low, 110, "Apagar", lambda: self.power("poweroff"))
            button(142, low, 110, "Reiniciar", lambda: self.power("reset"))
        elif self.page == "disks":
            button(24, 388, 112, "Actualizar", self.look)
            plan, row = self.sel or (None, None)
            if plan is not None:
                x = 144
                if row is not None and plan.editable():
                    if row.n:
                        button(x, 388, 100, "Eliminar", self.delete)
                        x += 108
                        if not row.erase and row.kind not in self.core.EXTENDED:
                            button(x, 388, 104, "Formatear", self.format)
                    else:
                        button(x, 388, 100, "Nueva…", self.create)
                button(w - 204, 388, 180, "Usar el disco entero", self.whole)
                if row is not None and not plan.problem(row):
                    button(w - 154, low, 130, "Siguiente", self.next, True)
        elif self.page == "confirm":
            if self.sel[0].loses():
                self.field = self.form.add(ui.Field((24, 408, 200, 34), "", lambda s: self.start()))
                self.field.focus = True
            button(24, low, 110, "Atrás", lambda: self.set_page("disks"))
            button(w - 184, low, 160, "Instalar", self.start, True)
        elif self.page == "done":
            button(w - 184, low, 160, "Reiniciar ahora", lambda: self.power("reset"), True)
        elif self.page in ("failed", "no") and self.alone:
            button(w - 184, low, 160, "Reiniciar", lambda: self.power("reset"), True)

    def keyboard(self):
        from pyos import settings
        return settings.get("teclado")

    def set_keyboard(self, code):
        from pyos import settings
        settings.set("teclado", code)
        self.set_page("hello")

    def power(self, what):
        from kernel import acpi
        getattr(acpi, what)()

    def start(self):
        if self.page != "confirm":
            return
        if self.field is not None and self.field.text.strip() != WORD:
            self.error = "Escribe %s en mayúsculas para continuar" % WORD
            for w in self.form.widgets:                      # back to the field, ready to type over it
                w.focus = w is self.field
            self.field.select(0, len(self.field.text))
            self.changed = True
            return
        self.error = ""
        self.step(0, STEPS[0])
        self.set_page("working")
        _thread.start_new_thread(self.work, ())

    def close(self):
        if self.page == "working":
            try:
                _wm().toast("La instalación está en marcha: espera a que termine")
            except Exception:
                pass
            return False
        return True

    def tick(self, now_ms):
        if self.restart_at is not None and self.alone:
            if time.ticks_diff(self.restart_at, now_ms) <= 0:
                self.restart_at = None
                self.power("reset")
            self.changed = True
        changed, self.changed = self.changed, False
        return changed

    # ---- drawing ----
    def draw(self, surf):
        surf.fill(T.WIN_BG)
        w = self.win.w
        head = {"hello": "", "looking": "Buscando discos…", "disks": "¿Dónde quieres instalar SnakeyOS?",
                "confirm": "Esto es lo que va a pasar", "working": "Instalando SnakeyOS",
                "done": "SnakeyOS está instalado", "failed": "No se pudo instalar",
                "no": "Esta copia no puede instalarse"}[self.page]
        ui.text(surf, head, 24, 20, T.RED if self.page == "failed" else T.TEXT, ui.font(22, True), w - 48)
        getattr(self, "draw_" + self.page)(surf, w)
        self.form.draw(surf)

    def para(self, surf, text, y, color=None, size=13):
        f = ui.font(size)
        for line in ui.wrap(text, self.win.w - 48, f):
            ui.text(surf, line, 24, y, color or T.MUTED, f)
            y += size + 7
        return y

    def draw_hello(self, surf, w):
        from pyos import logo
        surf.blit(logo.surface(96), (w // 2 - 48, 70))
        ui.text(surf, "Instalar SnakeyOS", w // 2, 184, T.TEXT, ui.font(28, True), center=True)
        ui.text(surf, "No se cambia nada en tus discos hasta que lo confirmes al final.", w // 2, 232, T.MUTED,
                ui.font(14), center=True)
        ui.text(surf, "Teclado", w // 2, 366, T.MUTED, ui.font(13, True), center=True)

    def draw_looking(self, surf, w):
        self.para(surf, "Un momento.", 58)

    def draw_no(self, surf, w):
        self.para(surf, "Le faltan los archivos de arranque. Descarga la ISO oficial de SnakeyOS y arranca con ella.", 58)

    def draw_disks(self, surf, w):
        box = pygame.Rect(24, 62, w - 48, ROW * (VIEW + 2) + 8)
        ui.box(surf, box, T.FIELD, T.FIELD_BORDER, 10)
        rows = self.rows()
        if not rows:
            self.error = "No hay ningún disco IDE, SATA, NVMe o virtual. Los discos USB no se admiten."
        for k, (plan, row) in enumerate(rows[self.top:self.top + VIEW + 2]):
            r = self.row_rect(k)
            on = self.sel is not None and self.sel[0] is plan and self.same(self.sel[1], row)
            if on:
                pygame.draw.rect(surf, T.ACCENT, r, 0, 7)
            ink = T.ACCENT_TEXT if on else T.TEXT
            y = r.y + 8
            if row is None:
                surf.blit(icons.icon("disks", 20), (r.x + 8, r.y + 6))
                ui.text(surf, plan.title(), r.x + 36, y, ink, ui.font(13, True), r.w - 44)
                continue
            ui.text(surf, row.name(), r.x + 36, y, ink if row.n or on else T.MUTED, ui.font(13), r.w - 150)
            size = self.core.size_text(row.count)
            ui.text(surf, size, r.right - 12 - ui.width(size, ui.font(13)), y, ink if on else T.MUTED, ui.font(13))
        if len(rows) > VIEW + 2:
            ui.text(surf, "Usa la rueda o las flechas para ver más", w // 2, 376, T.MUTED, ui.font(11), center=True)
        note = self.error
        if not note and self.sel is not None:
            plan, row = self.sel
            note = "Elige una partición o un espacio sin asignar" if row is None and plan.editable() else \
                plan.problem(row) if row is not None else plan.problem(self.core.Part(0, 0, 0, 0))
        self.para(surf, note or ("Elige dónde instalarlo." if self.sel is None else
                                 "Los cambios no se hacen hasta el último paso."), 436,
                  T.RED if note else T.MUTED)

    def same(self, a, b):
        return a is b or (a is not None and b is not None and not a.n and not b.n and a.start == b.start)

    def row_rect(self, k):
        return pygame.Rect(28, 66 + k * ROW, self.win.w - 56, ROW)

    def draw_confirm(self, surf, w):
        plan = self.sel[0]
        ui.text(surf, plan.title(), 24, 58, T.MUTED, ui.font(13), w - 48)
        y = 92
        for line in plan.summary(self.part)[:8]:
            bad = line.startswith(("Se borrará", "Se eliminará", "Se formateará")) or line.endswith("formateará")
            pygame.draw.circle(surf, T.RED if bad else T.GREEN, (32, y + 9), 4)
            ui.text(surf, line, 46, y, T.TEXT, ui.font(14), w - 70)
            y += 28
        if plan.loses():
            self.para(surf, "Lo que haya en lo borrado, también Windows si está ahí, se pierde y no se puede recuperar. "
                      "Guarda antes una copia de lo que quieras conservar.", 330, T.TEXT)
            ui.text(surf, "Para confirmar, escribe " + WORD + ":", 24, 384, T.TEXT, ui.font(13, True))
        if self.error:
            ui.text(surf, self.error, 236, 417, T.RED, ui.font(12), w - 260)

    def draw_working(self, surf, w):
        self.para(surf, "No apagues el equipo ni quites el CD o el USB.", 58)
        now = STEPS.index(self.text) if self.text in STEPS else len(STEPS)
        for i, s in enumerate(STEPS):
            y = 120 + i * 38
            if i < now:
                pygame.draw.circle(surf, T.GREEN, (40, y + 9), 8)
                pygame.draw.lines(surf, (255, 255, 255), False, [(36, y + 9), (39, y + 12), (44, y + 6)], 2)
            else:
                pygame.draw.circle(surf, T.ACCENT if i == now else T.DIVIDER, (40, y + 9), 8, 0 if i == now else 2)
            ui.text(surf, s, 62, y, T.TEXT if i <= now else T.MUTED, ui.font(14, i == now))
        bar = pygame.Rect(24, 350, w - 48, 12)
        pygame.draw.rect(surf, T.DIVIDER, bar, 0, 6)
        bar.w = max(12, int(bar.w * self.share))
        pygame.draw.rect(surf, T.ACCENT, bar, 0, 6)
        ui.text(surf, "%d %%" % int(self.share * 100), 24, 374, T.MUTED, ui.font(13))

    def draw_done(self, surf, w):
        self.para(surf, "Quita el CD o el USB y reinicia: el equipo arrancará SnakeyOS desde su disco y te pedirá "
                  "crear tu cuenta.", 58)
        from pyos import logo
        surf.blit(logo.surface(128), (w // 2 - 64, 170))
        if self.restart_at is not None and self.alone:
            left = max(0, time.ticks_diff(self.restart_at, time.ticks_ms()) // 1000)
            ui.text(surf, "Se reiniciará solo en %d segundos" % left, w // 2, 340, T.MUTED, ui.font(13), center=True)

    def draw_failed(self, surf, w):
        y = self.para(surf, self.error, 58, T.TEXT)
        self.para(surf, "Las particiones que no se iban a borrar siguen como estaban. Lo que ya se había empezado a "
                  "borrar o formatear se ha perdido.", y + 8)

    # ---- mouse and keyboard ----
    def event(self, ev, pos):
        if self.page == "disks":
            rows = self.rows()
            most = max(0, len(rows) - VIEW - 2)
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
                self.top = max(0, min(most, self.top + (1 if ev.button == 5 else -1)))
                return True
            if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_UP, pygame.K_DOWN) and rows:
                at = next((i for i, (p, r) in enumerate(rows) if self.sel and p is self.sel[0] and
                           self.same(self.sel[1], r)), -1)
                at = max(0, min(len(rows) - 1, at + (1 if ev.key == pygame.K_DOWN else -1)))
                self.top = max(0, min(most, at if at < self.top else max(self.top, at - VIEW - 1)))
                self.sel, self.error = rows[at], ""
                self.set_page("disks")
                return True
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for k, item in enumerate(rows[self.top:self.top + VIEW + 2]):
                    if self.row_rect(k).collidepoint(pos):
                        self.sel, self.error = item, ""
                        self.set_page("disks")
                        return True
        return self.form.event(ev, pos)
