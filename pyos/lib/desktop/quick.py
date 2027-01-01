# The panels of the right end of the top bar: quick settings and the calendar.
import time
import pygame
from desktop import theme as T, ui
from desktop.popover import Popover
from pyos import settings as S


def _net_info():
    try:
        from kernel import net
        if net.nic is None:
            return "Sin tarjeta de red", ""
        if not net.ip:
            return "Sin conexión", "esperando dirección (DHCP)"
        gw = getattr(net, "gateway", 0)
        return "Conectado", "IP %s%s" % (net.ntoa(net.ip), ("  ·  puerta " + net.ntoa(gw)) if gw else "")
    except Exception:
        return "Red no disponible", ""


def _has_sound():
    try:
        from kernel import sound
        return sound.card is not None
    except Exception:
        return False


class QuickSettings(Popover):
    def __init__(self, wm):
        Popover.__init__(self, wm, (T.SCREEN[0] - 348, T.TOP_H + 8, 340, 392))
        self.net = _net_info()
        self.sound = _has_sound()
        self.live = {}

    def _slider(self, scr, y, title, key, enabled=True, note=""):
        r = self.rect
        v = self.live.get(key, S.get(key))
        ui.text(scr, title, r.x + 18, y, T.TEXT, ui.font(13, bold=True))
        right = note if not enabled else "%d %%" % v
        ui.text(scr, right, r.right - 18 - ui.width(right, ui.font(12)), y + 1, T.MUTED, ui.font(12))

        def move(share, done, key=key):
            self.live[key] = int(share * 100 + 0.5)
            if done:
                S.set(key, self.live.pop(key))
                self.wm.dirty = True
        self.slider(scr, (r.x + 16, y + 20, r.w - 32, 20), v / 100.0, move, enabled)

    def paint(self, scr):
        r = self.rect
        y = r.y + 14
        self._slider(scr, y, "Volumen", "volumen", self.sound, "sin tarjeta de sonido")
        y += 50
        self._slider(scr, y, "Luz nocturna", "luz_nocturna")
        y += 54
        ui.text(scr, "Tema", r.x + 18, y, T.TEXT, ui.font(13, bold=True))
        now = S.get("tema")
        w = (r.w - 32 - 16) // 3
        for i, (key, label) in enumerate((("claro", "Claro"), ("oscuro", "Oscuro"), ("contraste", "Contraste"))):
            self.button(scr, (r.x + 16 + i * (w + 8), y + 22, w, 30), label,
                        lambda key=key: self._set("tema", key), on=key == now)
        y += 66
        for key, label in (("sonidos_sistema", "Sonidos del sistema"), ("notificaciones", "Avisos en pantalla"),
                           ("animaciones", "Animaciones")):
            ui.text(scr, label, r.x + 18, y + 3, T.TEXT, ui.FONT())
            on = S.get(key) is not False
            self.switch(scr, r.right - 60, y, on, lambda key=key, on=on: self._set(key, not on))
            y += 30
        y += 4
        pygame.draw.line(scr, T.DIVIDER, (r.x + 1, y), (r.right - 2, y))
        ui.text(scr, "Red: " + self.net[0], r.x + 18, y + 9, T.TEXT, ui.font(13, bold=True), r.w - 36)
        ui.text(scr, self.net[1], r.x + 18, y + 28, T.MUTED, ui.font(12), r.w - 36)
        bw = (r.w - 32 - 24) // 4
        for i, (label, fn) in enumerate((("Ajustes", self.settings), ("Bloquear", self.lock),
                                         ("Reiniciar", self.reboot), ("Apagar", self.off))):
            self.button(scr, (r.x + 16 + i * (bw + 8), r.bottom - 44, bw, 30), label, fn)

    def _set(self, key, value):
        S.set(key, value)
        self.wm.dirty = True

    def settings(self):
        self.close()
        self.wm.launch("settings")

    def lock(self):
        self.close()
        from desktop import splash
        splash.lock_screen(self.wm)

    def reboot(self):
        self.close()
        power(self.wm, "Reiniciar", "reset")

    def off(self):
        self.close()
        power(self.wm, "Apagar", "poweroff")


def power(wm, title, what):
    def go(yes):
        if yes:
            from kernel import acpi
            getattr(acpi, what)()
    wm.confirm(title + " el equipo", "Se cerrarán las ventanas abiertas. ¿Continuar?", go)


MONTHS = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
          "Octubre", "Noviembre", "Diciembre")
DAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def weekday(y, m, d):
    """0 is Monday."""
    y -= m < 3
    return (y + y // 4 - y // 100 + y // 400 + (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)[m - 1] + d - 1) % 7


def month_days(y, m):
    if m == 2:
        return 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28
    return 30 if m in (4, 6, 9, 11) else 31


class Calendar(Popover):
    def __init__(self, wm):
        Popover.__init__(self, wm, (T.SCREEN[0] - 308, T.TOP_H + 8, 300, 356))
        t = time.localtime()
        self.year, self.month = t[0], t[1]

    def paint(self, scr):
        r = self.rect
        t = time.localtime()
        ui.text(scr, "%s, %d de %s de %d" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1].lower(), t[0]),
                r.x + 18, r.y + 14, T.TEXT, ui.font(13, bold=True), r.w - 36)
        y = r.y + 42
        self.button(scr, (r.x + 14, y, 30, 26), "<", lambda: self.turn(-1))
        self.button(scr, (r.right - 44, y, 30, 26), ">", lambda: self.turn(1))
        ui.text(scr, "%s %d" % (MONTHS[self.month - 1], self.year), r.centerx, y + 4, T.TEXT,
                ui.font(15, bold=True), center=True)
        y += 38
        cw = (r.w - 28) // 7
        for i, d in enumerate(("Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do")):
            ui.text(scr, d, r.x + 14 + i * cw + cw // 2, y, T.MUTED, ui.font(12), center=True)
        y += 22
        first = weekday(self.year, self.month, 1)
        for d in range(1, month_days(self.year, self.month) + 1):
            k = first + d - 1
            c = pygame.Rect(r.x + 14 + (k % 7) * cw, y + (k // 7) * 30, cw, 28)
            today = (self.year, self.month, d) == (t[0], t[1], t[2])
            if today:
                pygame.draw.rect(scr, T.ACCENT, c.inflate(-6, -2), 0, 8)
            ui.text(scr, str(d), c.centerx, c.y + 6, T.ACCENT_TEXT if today else T.TEXT, ui.FONT(), center=True)
        self.button(scr, (r.x + 14, r.bottom - 42, 130, 28), "Hoy", self.today)
        self.button(scr, (r.right - 144, r.bottom - 42, 130, 28), "Abrir calendario", self.open_app)

    def turn(self, step):
        m = self.year * 12 + self.month - 1 + step
        self.year, self.month = m // 12, m % 12 + 1

    def today(self):
        t = time.localtime()
        self.year, self.month = t[0], t[1]

    def open_app(self):
        self.close()
        self.wm.launch("calendario")

    def wheel(self, step, pos):
        self.turn(step)

    def key(self, ev):
        if ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
            self.turn(-1 if ev.key == pygame.K_LEFT else 1)
