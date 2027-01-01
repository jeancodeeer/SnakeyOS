# Bienvenida: the first steps after installing, each one a real shortcut.
import pygame
from desktop import theme as T, ui, icons
from desktop.wm import App
from pyos import config

# (title, what it does, app, its section, icon)
STEPS = (
    ("Elige tu aspecto", "Tema claro u oscuro, color y fondo de escritorio", "settings", "Personalización",
     "settings"),
    ("Protege tu cuenta", "Cuentas de usuario y claves", "settings", "Usuarios", "settings"),
    ("Actualiza el sistema", "Comprueba si hay una versión nueva", "updates", None, "updates"),
    ("Instala aplicaciones", "Añade programas desde la Tienda", "store", None, "store"),
    ("Crea una copia", "Para volver atrás si algo sale mal", "snapshots", None, "clock"),
    ("Aprende los atajos", "El teclado que hace todo más rápido", "settings", "Atajos de teclado", "terminal"),
)
INSTALL = ("Instala SnakeyOS", "Ponlo en el disco para arrancar sin el CD o el USB", "installer", None, "disks")


def steps():
    """Running from the CD or a USB stick, the first step is to install (and there is
    no point yet in keeping copies)."""
    import os
    from kernel import installer
    try:
        os.stat("/disk/boot/kernel.bin")
        return STEPS
    except OSError:
        if not installer.available():
            return STEPS
        return (INSTALL,) + STEPS[:4] + STEPS[5:]


class Welcome(App):
    title = "Bienvenida"
    size = (660, 440)

    def __init__(self, win):
        App.__init__(self, win)
        self.steps = steps()
        self.form = ui.Form()
        self.buttons = [self.form.add(ui.Button((0, 0, 72, 28), "Abrir", lambda i=i: self.open(i)))
                        for i in range(len(self.steps))]
        self.again = self.form.add(ui.Button((0, 0, 230, 28), "", self.toggle))
        self.layout()
        self.label()

    def card(self, i):
        w = (self.win.w - 16 * 2 - 10) // 2
        h = max(62, min(88, (self.win.h - 86 - 52) // 3 - 10))
        return pygame.Rect(16 + (i % 2) * (w + 10), 86 + (i // 2) * (h + 10), w, h)

    def layout(self):
        for i, b in enumerate(self.buttons):
            r = self.card(i)
            b.rect.x, b.rect.y = r.right - 82, r.centery - 14
        self.again.rect.x, self.again.rect.y = 16, self.win.h - 40

    def resized(self, w, h):
        self.layout()

    def label(self):
        self.again.label = "Mostrar al iniciar: " + ("Sí" if config.get("bienvenida", True) else "No")

    def toggle(self):
        config.set("bienvenida", not config.get("bienvenida", True))
        self.label()

    def open(self, i):
        from desktop import wm
        _, _, app, section, _ = self.steps[i]
        if section:
            for w in wm.wm.windows:                 # one Settings window is enough
                if w.name == app:
                    w.app.go(_section(section))
                    wm.wm.focus(w)
                    return
            wm.wm.launch(app, section)
        else:
            wm.wm.launch(app)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        ui.text(surf, "Te damos la bienvenida a SnakeyOS", 16, 16, T.TEXT, ui.font(22, True), self.win.w - 32)
        ui.text(surf, "Unos primeros pasos. Puedes volver aquí desde el menú de aplicaciones.", 16, 52, T.MUTED,
                ui.font(13), self.win.w - 32)
        for i, (title, note, _, _, icon) in enumerate(self.steps):
            r = self.card(i)
            ui.box(surf, r, T.FIELD, T.DIVIDER, 12)
            surf.blit(icons.icon(icon, 32), (r.x + 12, r.centery - 16))
            tw = r.w - 54 - 90
            lines = ui.wrap(note, tw, ui.font(12))[:2]
            y = r.centery - (18 + 15 * len(lines)) // 2
            ui.text(surf, title, r.x + 54, y, T.TEXT, ui.font(13, True), tw)
            for k, line in enumerate(lines):
                ui.text(surf, line, r.x + 54, y + 19 + 15 * k, T.MUTED, ui.font(12), tw)
        self.form.draw(surf)

    def event(self, ev, pos):
        return self.form.event(ev, pos)


def _section(name):
    from desktop.apps import settings
    return settings.SECTIONS.index(name)
