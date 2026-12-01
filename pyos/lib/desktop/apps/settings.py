# Configuracion: every setting of SnakeyOS, grouped like in other systems.
#
# A list of sections on the left; on the right, the section's settings.
# Each setting is a row: a title, a short explanation, and a control:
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
SIDE_W = 170
HEADER_H = 56
FOOTER_H = 28
SECTIONS = ["Pantalla", "Personalizacion", "Sonido", "Raton y teclado", "Fecha y hora", "Red",
            "Usuarios", "Accesibilidad", "Notificaciones", "Privacidad", "Almacenamiento", "Energia",
            "Avanzado", "Acerca de"]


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
        ui.text(surf, "Si" if on else "No", r.right + 10, r.y + (r.h - f.get_height()) // 2,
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


# ---- the app ----

class Settings(App):
    title = "Configuracion"
    size = (860, 600)

    def __init__(self, win, section=None):
        App.__init__(self, win)
        self.section = SECTIONS.index(section) if section in SECTIONS else 0
        self.msg = ""
        self.rows = []          # (title, wrapped_notes, y) of the settings shown
        self.lines = []         # extra text lines (information pages): (text, y, extra)
        self.cards = []         # [[y_top, y_bottom, [divider_y, ...]], ...]
        self._card_open = False
        self.scroll = 0
        self.max_scroll = 0
        self.side_scroll = 0
        self._side_max_scroll = 0
        self.side_hover = -1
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

    def row(self, title, note, control=None, h=ROW_H):
        y = self.y
        self._ensure_card(y)
        if self.cards[-1][1] > self.cards[-1][0] and (title or note):
            # Add a subtle divider between distinct settings in the same card
            self.cards[-1][2].append(y)
        x0 = SIDE_W + 36
        max_nw = max(80, self.cx() - x0 - 16)
        wrapped = ui.wrap(note, max_nw, ui.font(12))[:2] if note else []
        self.rows.append((title, wrapped, y))
        if control is not None:
            self.form.add(control)
        self.y += h
        self.cards[-1][1] = self.y
        return control

    def cx(self):
        avail = max(240, self.win.w - SIDE_W - 48)
        label_w = max(140, min(280, int(avail * 0.42)))
        return SIDE_W + 24 + label_w

    def build(self):
        self.form = ui.Form()
        self.rows, self.lines, self.cards = [], [], []
        self._card_open = False
        self.y = HEADER_H + 14
        x = self.cx()
        card_right = self.win.w - 20
        cw = max(140, card_right - 16 - x)
        getattr(self, "page_" + str(self.section))(x, cw)
        self.card()
        content_end = self.y + 8
        view_h = max(60, self.win.h - FOOTER_H)
        self.max_scroll = max(0, content_end - view_h)
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        if self.scroll:
            for w in self.form.widgets:
                w.rect.y -= self.scroll
        side_total = 12 + 34 * len(SECTIONS) + 12
        self._side_max_scroll = max(0, side_total - self.win.h)
        self.side_scroll = max(0, min(self.side_scroll, self._side_max_scroll))

    def _set_scroll(self, new_scroll):
        new_scroll = max(0, min(self.max_scroll, int(new_scroll)))
        delta = new_scroll - self.scroll
        if delta == 0:
            return False
        self.scroll = new_scroll
        for w in self.form.widgets:
            w.rect.y -= delta
        return True

    def go(self, i):
        self.section = i
        self.msg = ""
        self.scroll = 0
        self.build()

    def info(self, text, color=None, in_card=False):
        if in_card:
            self._ensure_card(self.y - 4)
        self.lines.append((text, self.y, color))
        self.y += 22
        if in_card:
            self.cards[-1][1] = self.y + 6

    # 0 Pantalla
    def page_0(self, x, cw):
        modes = S.resolutions() or ["1024x768"]
        self.row("Resolucion", "Las que esta pantalla puede mostrar",
                 Choice((x, self.y + 12, cw, 26), "resolucion", modes[:5],
                        [r.replace("x", "×") for r in modes[:5]]))
        if len(modes) > 5:
            self.row("", "", Choice((x, self.y - 12, cw, 26), "resolucion", modes[5:],
                                    [r.replace("x", "×") for r in modes[5:]]), h=32)
        self.row("Tamano del texto", "Letras mas grandes en menus y ventanas",
                 Choice((x, self.y + 16, cw, 26), "escala_texto", (100, 110, 125, 150),
                        ["100%", "110%", "125%", "150%"], after=self.build))
        self.row("Luz nocturna", "Colores mas calidos, que cansan menos la vista de noche",
                 Slider((x, self.y + 16, min(200, max(100, cw - 60)), 26), "luz_nocturna", 0, 100, 5, "%"))
        self.card()
        self.row("Apagar la pantalla", "Tras estos minutos sin usar el teclado ni el raton (0 = nunca)",
                 Choice((x, self.y + 16, cw, 26), "apagar_pantalla_min", (0, 1, 5, 10, 30),
                        ["Nunca", "1 min", "5 min", "10 min", "30 min"]))
        self.row("Pedir la clave al volver", "Bloquear la sesion cuando la pantalla se enciende otra vez",
                 Toggle((x, self.y + 17, 46, 24), "bloquear_al_volver"))
        self.row("Bloquear ahora", "La pantalla de inicio de sesion, hasta escribir la clave",
                 ui.Button((x, self.y + 15, 140, 28), "Bloquear", self.lock))

    # 1 Personalizacion
    def page_1(self, x, cw):
        self.row("Tema", "Ventanas claras, oscuras o de alto contraste",
                 Choice((x, self.y + 16, cw, 26), "tema", ("claro", "oscuro", "contraste"),
                        ["Claro", "Oscuro", "Alto contraste"]))
        names = list(T.ACCENTS)
        self.row("Color de acento", "El color de botones, selecciones y enlaces",
                 Choice((x, self.y + 12, cw, 26), "acento", names[:4], [n[0].upper() + n[1:] for n in names[:4]]))
        self.row("", "", Choice((x, self.y - 12, cw, 26), "acento", names[4:], [n[0].upper() + n[1:] for n in names[4:]]),
                 h=32)
        self.card()
        from desktop import wm
        count = wm.wallpaper_count()
        self.row("Fondo de escritorio", "Los de SnakeyOS y las imagenes de Documentos > Imagenes (%d en total)" % count,
                 Choice((x, self.y + 16, cw, 26), "wallpaper", list(range(min(count, 10))),
                        [str(i + 1) for i in range(min(count, 10))], after=self.set_wallpaper))
        self.row("Iconos en el escritorio", "Mostrar la papelera, archivos y carpetas del escritorio",
                 Toggle((x, self.y + 17, 46, 24), "iconos_escritorio"))
        self.row("Tamano del dock", "La barra de aplicaciones de abajo",
                 Choice((x, self.y + 16, cw, 26), "dock", ("pequeno", "normal", "grande"),
                        ["Pequeno", "Normal", "Grande"]))
        self.row("Animaciones", "Transiciones suaves al abrir, minimizar y mover ventanas",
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
        self.row("Sonidos del sistema", "Avisos, inicio de sesion y papelera",
                 Toggle((x, self.y + 17, 46, 24), "sonidos_sistema"))
        self.card()
        self.row("Probar", "Un tono de 440 Hz durante medio segundo",
                 ui.Button((x, self.y + 15, 140, 28), "Reproducir", self.beep))
        self.row("Sonido de aviso", "Reproduce el sonido de notificacion del escritorio",
                 ui.Button((x, self.y + 15, 140, 28), "Probar sonido", self.test_sound))
        self.card()
        try:
            from kernel import sound
            card = sound.card.name if sound.card else "ninguna (prueba -device intel-hda o AC97 en QEMU)"
        except Exception:
            card = "?"
        self.info("Tarjeta de sonido: %s" % card, T.MUTED)

    def beep(self):
        try:
            from kernel import sound
            sound.beep(440, 500)
            self.msg = "sonando" if sound.card else "no hay tarjeta de sonido"
        except Exception as e:
            self.msg = repr(e)

    def test_sound(self):
        try:
            from desktop import sounds
            played = sounds.play("notify", priority=True)
            self.msg = "sonido de aviso reproducido" if played else "sonidos del sistema desactivados"
        except Exception as e:
            self.msg = repr(e)

    # 3 Raton y teclado
    def page_3(self, x, cw):
        sw = min(220, max(100, cw - 64))
        self.row("Velocidad del puntero", "Cuanto se mueve el puntero al mover el raton",
                 Slider((x, self.y + 16, sw, 26), "velocidad_raton", 25, 300, 5, "%"))
        self.row("Raton para zurdos", "Cambia el boton izquierdo por el derecho",
                 Toggle((x, self.y + 17, 46, 24), "zurdo"))
        self.row("Doble clic", "Tiempo maximo entre los dos clics",
                 Slider((x, self.y + 16, sw, 26), "doble_clic_ms", 200, 900, 50, " ms"))
        self.card()
        self.row("Distribucion del teclado", "Donde esta cada letra y simbolo",
                 Choice((x, self.y + 16, cw, 26), "teclado", ("es", "latam", "us"),
                        ["Espana", "Latinoamerica", "EE. UU."]))
        self.row("Probar el teclado", "Escribe aqui para comprobarlo",
                 ui.Field((x, self.y + 16, cw, 26), "", placeholder="ñ ç ¿? @ # ~ € ..."))

    # 4 Fecha y hora
    def page_4(self, x, cw):
        names = [n for n, _ in S.ZONES]
        minutes = [m for _, m in S.ZONES]
        self.row("Zona horaria", "La hora del reloj se ajusta a tu pais",
                 Choice((x, self.y + 12, cw, 26), "zona_minutos", minutes[:4], [n.split(" ", 1)[0] for n in names[:4]]))
        self.row("", "", Choice((x, self.y - 12, cw, 26), "zona_minutos", minutes[4:8],
                                [n.split(" ", 1)[0] for n in names[4:8]]), h=32)
        self.row("", "", Choice((x, self.y - 12, cw, 26), "zona_minutos", minutes[8:],
                                [n.split(" ", 1)[0] for n in names[8:]]), h=32)
        self.card()
        zone = dict((m, n) for n, m in S.ZONES).get(S.get("zona_minutos"), "")
        self.info("Zona elegida: " + zone, T.MUTED)
        self.y += 4
        self.row("Hora automatica", "Pedir la hora exacta a un servidor de Internet (NTP)",
                 Toggle((x, self.y + 17, 46, 24), "hora_automatica"))
        self.row("Formato de 24 horas", "14:30 en vez de 2:30 p. m.", Toggle((x, self.y + 17, 46, 24), "reloj_24h"))
        t = time.localtime()
        fw = min(160, max(110, cw - 118))
        self.date = self.row("Poner la hora a mano", "AAAA-MM-DD HH:MM, hora local",
                             ui.Field((x, self.y + 16, fw, 26), "%04d-%02d-%02d %02d:%02d" % t[:5]))
        self.form.add(ui.Button((x + fw + 8, self.y - ROW_H + 15, min(110, max(76, cw - fw - 8)), 28),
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
            self.msg = "hora guardada"
        except Exception as e:
            self.msg = "formato: AAAA-MM-DD HH:MM (%s)" % e

    # 5 Red
    def page_5(self, x, cw):
        try:
            from kernel import net
            summary_lines = net.summary().split("\n")[:5]
        except Exception:
            summary_lines = ["(estado de red no disponible)"]
        for line in summary_lines:
            if line.strip():
                self.info(line, in_card=True)
        self.card()
        fw_host = min(200, max(120, cw))
        self.host = self.row("Nombre del equipo", "Como se llama este PC en la red",
                             ui.Field((x, self.y + 16, fw_host, 26), S.get("nombre_equipo"),
                                      on_enter=lambda: S.set("nombre_equipo", self.host.text.strip())))
        self.row("Cortafuegos", "Rechazar las conexiones que llegan de otros equipos",
                 Toggle((x, self.y + 17, 46, 24), "cortafuegos"))
        self.proxy = self.row("Proxy", "Para redes de empresa: host:puerto (vacio = sin proxy). Enter para guardar",
                              ui.Field((x, self.y + 16, min(240, cw), 26), S.get("proxy") or "",
                                       on_enter=lambda: S.set("proxy", self.proxy.text.strip())))
        self.card()
        self.row("Direccion automatica", "Pedir IP al router (DHCP)",
                 ui.Button((x, self.y + 15, 160, 28), "Pedir IP", self.dhcp))
        btn_w = 64
        gap = 6
        fw = max(56, (cw - btn_w - gap * 3) // 3)
        self.ip = self.row("IP fija", "Direccion, puerta de enlace y DNS",
                           ui.Field((x, self.y + 16, fw, 26), "192.168.1.50"))
        self.gw = self.form.add(ui.Field((x + fw + gap, self.y - ROW_H + 16, fw, 26), "192.168.1.1"))
        self.dns = self.form.add(ui.Field((x + (fw + gap) * 2, self.y - ROW_H + 16, fw, 26), "1.1.1.1"))
        self.form.add(ui.Button((x + (fw + gap) * 3, self.y - ROW_H + 15, btn_w, 28), "Usar", self.static))
        fw_p = min(160, max(100, cw - 90))
        self.ping_host = self.row("Probar la conexion", "Ping a una direccion o nombre",
                                  ui.Field((x, self.y + 16, fw_p, 26), "10.0.2.2"))
        self.form.add(ui.Button((x + fw_p + 8, self.y - ROW_H + 15, 80, 28), "Ping", self.ping))

    def dhcp(self):
        from kernel import net
        try:
            net.ip = 0
            self.msg = "direccion: " + str(net.up())
        except OSError as e:
            self.msg = "DHCP fallo: %s" % e
        self.build()

    def static(self):
        from kernel import net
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
        try:
            rtt = net.ping(self.ping_host.text)
            self.msg = "respuesta en %d ms" % rtt if rtt is not None else "sin respuesta"
        except OSError as e:
            self.msg = str(e)

    # 6 Usuarios
    def page_6(self, x, cw):
        from kernel import users
        self.info("Sesion actual: %s%s" % (users.whoami(), " (administrador)" if users.is_admin() else ""))
        self.y += 4
        self.users = self.row("Cuentas", "Elige una para cambiar su clave o borrarla",
                              ui.ListBox((x, self.y + 8, min(240, cw), 110), sorted(users.accounts())), h=126)
        fw = min(180, max(110, cw))
        self.uname = self.row("Nombre", "Para crear una cuenta o iniciar sesion", ui.Field((x, self.y + 16, fw, 26), ""))
        self.upass = self.row("Clave", "Dejala vacia para una cuenta sin clave",
                              ui.Field((x, self.y + 16, fw, 26), "", password=True))
        y = self.y + 8
        bw = min(140, max(100, (cw - 10) // 2))
        for i, (label, fn) in enumerate((("Crear cuenta", self.add_user), ("Cambiar clave", self.set_pass),
                                         ("Borrar cuenta", self.del_user), ("Iniciar sesion", self.login))):
            self.form.add(ui.Button((x + (i % 2) * (bw + 10), y + (i // 2) * 34, bw, 28), label, fn))
        self.y += 78
        self._extend_card()

    def chosen_user(self):
        name = self.uname.text.strip()
        if not name and self.users.selected is not None and 0 <= self.users.selected < len(self.users.items):
            name = self.users.items[self.users.selected]
        return name

    def add_user(self):
        from kernel import users
        try:
            users.require_admin()
            users.useradd(self.uname.text.strip(), self.upass.text)
            self.msg = "cuenta creada"
            self.build()
        except Exception as e:
            self.msg = str(e)

    def set_pass(self):
        from kernel import users
        name = self.chosen_user() or users.whoami()
        try:
            if name != users.whoami():
                users.require_admin()
            users.passwd(name, self.upass.text)
            self.msg = "clave cambiada para " + name
        except Exception as e:
            self.msg = str(e)

    def del_user(self):
        from kernel import users
        name = self.chosen_user()
        try:
            users.require_admin()
            if name in ("root", users.whoami()):
                raise ValueError("no se puede borrar " + name)
            users.userdel(name)
            self.msg = "cuenta borrada: " + name
            self.build()
        except Exception as e:
            self.msg = str(e)

    def login(self):
        from kernel import users
        try:
            users.login(self.chosen_user(), self.upass.text)
            self.msg = "sesion: " + users.whoami()
            self.build()
        except Exception as e:
            self.msg = str(e)

    # 7 Accesibilidad
    def page_7(self, x, cw):
        self.row("Texto grande", "Letras al 125% en todo el escritorio",
                 Choice((x, self.y + 16, cw, 26), "escala_texto", (100, 125, 150), ["Normal", "Grande", "Muy grande"],
                        after=self.build))
        self.row("Alto contraste", "Negro, blanco y amarillo: lo mas facil de leer",
                 Choice((x, self.y + 16, cw, 26), "tema", ("claro", "contraste"), ["Normal", "Alto contraste"]))
        self.card()
        self.row("Teclado en pantalla", "Escribir con el raton", ui.Button((x, self.y + 15, 140, 28), "Abrir",
                                                                         lambda: self.launch("teclado")))
        self.row("Lupa", "Ampliar la zona del puntero", ui.Button((x, self.y + 15, 140, 28), "Abrir",
                                                                lambda: self.launch("lupa")))
        sw = min(220, max(100, cw - 60))
        self.row("Puntero mas lento", "Mas facil de colocar con precision",
                 Slider((x, self.y + 16, sw, 26), "velocidad_raton", 25, 300, 5, "%"))

    def launch(self, name):
        from desktop import wm
        try:
            wm.wm.launch(name)
        except Exception as e:
            self.msg = repr(e)

    # 8 Notificaciones
    def page_8(self, x, cw):
        self.row("Avisos", "Los mensajes que aparecen abajo (guardado, errores, descargas)",
                 Toggle((x, self.y + 17, 46, 24), "notificaciones"))
        self.row("Sonido en los avisos", "Un sonido cuando aparece un mensaje",
                 Toggle((x, self.y + 17, 46, 24), "sonidos_sistema"))
        self.row("Probar", "Mostrar un aviso de ejemplo", ui.Button((x, self.y + 15, 140, 28), "Mostrar",
                                                                    lambda: __import__("desktop.wm").wm.wm.toast("Esto es un aviso")))

    # 9 Privacidad
    def page_9(self, x, cw):
        self.row("Guardar el historial", "El navegador recuerda las paginas visitadas",
                 Toggle((x, self.y + 17, 46, 24), "historial_navegador"))
        self.row("JavaScript", "Los scripts de las paginas (menus, buscadores...); sin rastreadores",
                 Toggle((x, self.y + 17, 46, 24), "javascript"))
        self.card()
        self.row("Borrar el historial", "Las paginas visitadas", ui.Button((x, self.y + 15, 160, 28), "Borrar historial",
                                                                         self.clear_history))
        self.row("Borrar las cookies", "Cierra la sesion en los sitios web",
                 ui.Button((x, self.y + 15, 160, 28), "Borrar cookies", self.clear_cookies))
        self.card()
        self.row("Programas de Windows (PyWin)", "Solo pueden escribir en C: (el disco) y nunca en el sistema", None)
        self.info("Siempre activo: no leen contrasenas ni escriben en /disk/apps o /disk/etc.", T.MUTED, in_card=True)

    def clear_history(self):
        try:
            from browser import store
            store.clear_history()
            self.msg = "historial borrado"
        except Exception as e:
            self.msg = repr(e)

    def clear_cookies(self):
        try:
            from browser import store
            store.clear_cookies()
            self.msg = "cookies borradas"
        except Exception as e:
            self.msg = repr(e)

    # 10 Almacenamiento
    def page_10(self, x, cw):
        import os
        self.y += 8
        for name, path in (("Disco (C:)", "/disk"), ("USB", "/usb"), ("Sistema (memoria)", "/")):
            try:
                st = os.statvfs(path)
                total, free = st[0] * st[2], st[0] * st[3]
                self.storage_bar(name, total, free)
            except OSError:
                pass
        self.card()
        self.row("Papelera", "Borrar para siempre lo que hay en la papelera",
                 ui.Button((x, self.y + 15, 160, 28), "Vaciar papelera", self.empty_trash))
        self.row("Archivos temporales", "Lo que queda en /tmp", ui.Button((x, self.y + 15, 160, 28), "Borrar", self.clear_tmp))

    def storage_bar(self, name, total, free):
        self._ensure_card(self.y - 8)
        self.lines.append(("bar", self.y, (name, total, free)))
        self.y += 48
        self.cards[-1][1] = self.y

    def empty_trash(self):
        from desktop import places
        try:
            n = places.empty_trash() if hasattr(places, "empty_trash") else _remove_all("/disk/.Papelera")
            self.msg = "papelera vaciada"
        except OSError as e:
            self.msg = str(e)
        self.build()

    def clear_tmp(self):
        try:
            _remove_all("/tmp")
            self.msg = "/tmp vaciado"
        except OSError as e:
            self.msg = str(e)
        self.build()

    # 11 Energia
    def page_11(self, x, cw):
        self.row("Apagar la pantalla", "Tras estos minutos sin usar el equipo",
                 Choice((x, self.y + 16, cw, 26), "apagar_pantalla_min", (0, 1, 5, 10, 30),
                        ["Nunca", "1 min", "5 min", "10 min", "30 min"]))
        self.card()
        self.row("Apagar el equipo", "Cierra todo y apaga (ACPI)", ui.Button((x, self.y + 15, 140, 28), "Apagar", self.poweroff))
        self.row("Reiniciar", "Vuelve a arrancar SnakeyOS", ui.Button((x, self.y + 15, 140, 28), "Reiniciar", self.reboot))

    def poweroff(self):
        from desktop import wm
        wm.wm.confirm("Apagar", "Se cerraran todas las ventanas.", lambda ok: ok and __import__("kernel.acpi").acpi.poweroff())

    def reboot(self):
        from desktop import wm
        wm.wm.confirm("Reiniciar", "Se cerraran todas las ventanas.", lambda ok: ok and __import__("kernel.acpi").acpi.reset())

    # 12 Avanzado
    def page_12(self, x, cw):
        import gc
        try:
            from kernel import mm
            st = mm.stats()
            self.info("Memoria del heap de Python: %d MiB usados, %d MiB libres; reserva %d/%d MiB libre" % (
                gc.mem_alloc() >> 20, gc.mem_free() >> 20, st["reserve_free"] >> 20, st["reserve"] >> 20), in_card=True)
        except Exception:
            self.info("Memoria del heap de Python: %d MiB usados, %d MiB libres" % (
                gc.mem_alloc() >> 20, gc.mem_free() >> 20), in_card=True)
        self.card()
        self.row("Limpiar la memoria", "Recolectar la basura de Python ahora",
                 ui.Button((x, self.y + 15, 140, 28), "Recolectar", self.collect))
        self.row("Depuracion de PyWin", "Avisos de los programas de Windows por el puerto serie",
                 Toggle((x, self.y + 17, 46, 24), "pywin_depuracion"))
        self.card()
        self.row("Servicios", "Los programas que arrancan con el sistema (/etc/init.d)", None)
        try:
            from kernel import services
            for line in str(services.status() or "").split("\n")[:5]:
                if line.strip():
                    self.info("   " + line[:90], T.MUTED, in_card=True)
        except Exception:
            self.info("   (no disponible)", T.MUTED, in_card=True)
        self.card()
        self.row("Registro del sistema", "Los ultimos mensajes del kernel", None)
        try:
            from kernel import log
            for line in log.lines()[-6:]:
                self.info("   " + line[:100], T.MUTED, in_card=True)
        except Exception:
            pass

    def collect(self):
        import gc
        before = gc.mem_free()
        gc.collect()
        self.msg = "liberados %d KiB" % ((gc.mem_free() - before) >> 10)
        self.build()

    # 13 Acerca de
    def page_13(self, x, cw):
        import sys
        from kernel import shell, mm, VERSION, timer
        import pyos
        st = mm.stats()
        s = timer.ms() // 1000
        rows = [("Sistema", "%s %s" % (pyos.NAME, pyos.version())), ("Kernel", "PyKernel %s" % VERSION),
                ("Python", "MicroPython " + sys.version), ("Procesador", shell.cpu_name()),
                ("Memoria RAM", "%.1f GB (%.1f GB libres)" % (st["total"] / 2 ** 30, st["free"] / 2 ** 30)),
                ("Pantalla", "%d x %d" % T.SCREEN), ("Encendido desde hace", "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60))]
        try:
            from kernel import acpi
            if not acpi.tables:
                acpi.init()
            rows.append(("Nucleos", str(max(1, len(acpi.cpus)))))
        except Exception:
            pass
        self._ensure_card(self.y - 6)
        self.y += 4
        for k, v in rows:
            self.lines.append(("kv", self.y, (k, v)))
            self.y += 26
        # SnakeyOS Update (GitHub), as Settings > Windows Update
        from desktop import wm
        self.form.add(ui.Button((x, self.y + 4, min(220, cw), 30), "Buscar actualizaciones",
                                lambda: wm.wm.launch("updates", True), primary=True))
        self.y += 44
        self._extend_card()
        self.card()
        self.info("Dispositivos:", T.MUTED, in_card=True)
        try:
            from kernel import drivers
            for where, ids, cls, drv in drivers.table():
                if drv:
                    self.info("   %s  %s  %s" % (where, cls, drivers.WHAT.get(drv, drv)), T.MUTED, in_card=True)
            for where, what, drv in drivers.legacy():
                self.info("   %s  %s" % (where, what), T.MUTED, in_card=True)
        except Exception:
            pass

    def lock(self):
        from desktop import splash, wm
        splash.lock_screen(wm.wm)

    def resized(self, w, h):
        # Preserve unsaved text inputs and list selection across responsive rebuild
        saved_fields = [(wgt.text, wgt.cursor, wgt.focus) for wgt in self.form.widgets if isinstance(wgt, ui.Field)]
        saved_lists = [(wgt.selected, wgt.top, wgt.focus) for wgt in self.form.widgets if isinstance(wgt, ui.ListBox)]
        self.build()
        new_fields = [wgt for wgt in self.form.widgets if isinstance(wgt, ui.Field)]
        if len(new_fields) == len(saved_fields):
            for wgt, (txt, cur, foc) in zip(new_fields, saved_fields):
                wgt.text = txt
                wgt.cursor = min(cur, len(txt))
                wgt.focus = foc
        new_lists = [wgt for wgt in self.form.widgets if isinstance(wgt, ui.ListBox)]
        if len(new_lists) == len(saved_lists):
            for wgt, (sel, top, foc) in zip(new_lists, saved_lists):
                if sel < len(wgt.items):
                    wgt.selected = sel
                    wgt.top = top
                wgt.focus = foc

    # ---- drawing and events ----
    def draw(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)

        card_x = SIDE_W + 20
        card_w = max(120, w - card_x - 20)
        x0 = card_x + 16
        label_w = max(80, self.cx() - x0 - 12)
        f12 = ui.font(12)
        f13 = ui.font(13)
        f14b = ui.font(14, True)
        f22b = ui.font(22, True)
        contrast = getattr(T, "mode", "claro") == "contraste"
        vis_top = HEADER_H - 10
        vis_bot = h - FOOTER_H + 10
        sc = self.scroll

        # 1. Grouped rounded setting cards
        for y_top, y_bot, dividers in self.cards:
            cy0 = y_top - sc
            cy1 = y_bot - sc
            if cy1 < vis_top or cy0 > vis_bot or cy1 <= cy0:
                continue
            ui.box(surf, (card_x, cy0, card_w, cy1 - cy0), T.FIELD, T.DIVIDER, 10)
            for dy in dividers:
                sy = dy - sc
                if vis_top <= sy <= vis_bot:
                    pygame.draw.line(surf, T.DIVIDER, (card_x + 14, sy), (card_x + card_w - 14, sy))

        # 2. Setting titles & wrapped notes
        for title, wrapped, ry in self.rows:
            y = ry - sc
            if y + ROW_H < vis_top or y > vis_bot:
                continue
            if title:
                ui.text(surf, title, x0, y + 10, T.TEXT, f14b, label_w)
            for k, line in enumerate(wrapped):
                ui.text(surf, line, x0, y + 30 + 14 * k, T.MUTED, f12, label_w)

        # 3. Info lines, storage bars, key-values
        for text, ly, extra in self.lines:
            y = ly - sc
            if y + 48 < vis_top or y > vis_bot:
                continue
            if text == "bar":
                name, total, free = extra
                used = total - free
                pct = used / max(1, total)
                ui.text(surf, "%s: %s usados de %s" % (name, _size(used), _size(total)), x0, y, T.TEXT, f13, card_w - 32)
                bar = pygame.Rect(x0, y + 22, max(40, card_w - 32), 12)
                ui.box(surf, bar, T.BUTTON_HI, T.DIVIDER if contrast else None, 6)
                fill_w = int(bar.w * pct)
                if fill_w >= 4:
                    bar_col = T.RED if pct > 0.90 else (T.YELLOW if pct > 0.75 else T.ACCENT)
                    pygame.draw.rect(surf, bar_col, (bar.x, bar.y, fill_w, bar.h), 0, 6)
            elif text == "kv":
                k, v = extra
                kw = min(180, max(90, card_w // 3))
                ui.text(surf, k, x0, y, T.MUTED, f13, kw)
                ui.text(surf, v, x0 + kw + 10, y, T.TEXT, f13, max(40, card_w - kw - 42))
            else:
                ui.text(surf, text, x0, y, extra or T.TEXT, f13, max(40, card_w - 32))

        # 4. Interactive controls inside visible region
        for wgt in self.form.widgets:
            if wgt.visible and wgt.rect.bottom >= vis_top and wgt.rect.y <= vis_bot:
                wgt.draw(surf)

        # 5. Content scrollbar pill (macOS style)
        if self.max_scroll > 0:
            track_top = HEADER_H + 6
            track_h = max(24, h - FOOTER_H - track_top - 6)
            total_h = track_h + self.max_scroll
            thumb_h = max(24, track_h * track_h // total_h)
            thumb_y = track_top + (track_h - thumb_h) * self.scroll // max(1, self.max_scroll)
            pygame.draw.rect(surf, T.MUTED, (w - 8, thumb_y, 4, thumb_h), 0, 2)

        # 6. Sticky section header (also masks scrolled content above HEADER_H)
        pygame.draw.rect(surf, T.WIN_BG, (SIDE_W, 0, w - SIDE_W, HEADER_H))
        ui.text(surf, SECTIONS[self.section], card_x, 14, T.TEXT, f22b, max(80, w - card_x - 24))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W, HEADER_H - 1), (w, HEADER_H - 1))

        # 7. Sticky footer (also masks scrolled content below h - FOOTER_H)
        pygame.draw.rect(surf, T.WIN_BG, (SIDE_W, h - FOOTER_H, w - SIDE_W, FOOTER_H))
        if self.msg:
            ui.text(surf, self.msg, card_x, h - FOOTER_H + 5, T.ACCENT, f12, max(60, w - card_x - 16))

        # 8. Left sidebar (drawn last so nothing bleeds across SIDE_W)
        pygame.draw.rect(surf, T.TITLE_BG, (0, 0, SIDE_W, h))
        pygame.draw.line(surf, T.DIVIDER, (SIDE_W - 1, 0), (SIDE_W - 1, h))
        for i, name in enumerate(SECTIONS):
            r = pygame.Rect(10, 12 + 34 * i - self.side_scroll, SIDE_W - 20, 30)
            if r.bottom < 0 or r.y > h:
                continue
            active = (i == self.section)
            if active:
                ui.box(surf, r, T.ACCENT, T.FIELD_BORDER if contrast else None, 8)
                if not contrast and r.w > 12:
                    hi = tuple(min(255, c + 38) for c in T.ACCENT[:3])
                    pygame.draw.line(surf, hi, (r.x + 6, r.y + 1), (r.right - 7, r.y + 1))
                fg = T.ACCENT_TEXT
            elif i == self.side_hover:
                ui.box(surf, r, T.BUTTON_HI, T.FIELD_BORDER if contrast else None, 8)
                fg = T.TEXT
            else:
                fg = T.TEXT
            ui.text(surf, name, r.x + 12, r.y + (r.h - f13.get_height()) // 2, fg, f13, r.w - 20)
        if self._side_max_scroll > 0:
            track_h = max(24, h - 12)
            thumb_h = max(22, track_h * h // (h + self._side_max_scroll))
            thumb_y = 6 + (track_h - thumb_h) * self.side_scroll // max(1, self._side_max_scroll)
            pygame.draw.rect(surf, T.MUTED, (SIDE_W - 6, thumb_y, 3, thumb_h), 0, 2)

    def _side_index_at(self, pos):
        if pos is None or pos[0] >= SIDE_W:
            return -1
        y = pos[1] + self.side_scroll - 12
        if y < 0:
            return -1
        i = y // 34
        if 0 <= i < len(SECTIONS) and (y % 34) < 30:
            return i
        return -1

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            nh = self._side_index_at(pos)
            changed = (nh != self.side_hover)
            self.side_hover = nh
            used = self.form.event(ev, pos)
            return changed or used

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            step = -36 if ev.button == 4 else 36
            if pos is not None and pos[0] < SIDE_W:
                if self._side_max_scroll > 0:
                    ns = max(0, min(self._side_max_scroll, self.side_scroll + step))
                    if ns != self.side_scroll:
                        self.side_scroll = ns
                        return True
                return False
            if self.form.event(ev, pos):
                return True
            return self._set_scroll(self.scroll + step)

        if hasattr(pygame, "MOUSEWHEEL") and ev.type == pygame.MOUSEWHEEL:
            step = -36 * ev.y
            if pos is not None and pos[0] < SIDE_W:
                if self._side_max_scroll > 0:
                    ns = max(0, min(self._side_max_scroll, self.side_scroll + step))
                    if ns != self.side_scroll:
                        self.side_scroll = ns
                        return True
                return False
            return self._set_scroll(self.scroll + step)

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            if pos is not None and pos[0] < SIDE_W:
                i = self._side_index_at(pos)
                if 0 <= i < len(SECTIONS):
                    if i != self.section:
                        _sfx("click")
                        self.go(i)
                    return True
                return False
            if pos is not None and (pos[1] < HEADER_H or pos[1] >= self.win.h - FOOTER_H):
                return False

        used = self.form.event(ev, pos)
        if used and ev.type == pygame.MOUSEBUTTONUP:
            self.msg = self.msg or "guardado"
        elif used and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos is not None:
            for wgt in self.form.widgets:
                if isinstance(wgt, (Choice, Toggle)) and wgt.rect.collidepoint(pos):
                    self.msg = self.msg or "guardado"
                    break
        elif not used and ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_UP:
                _sfx("click")
                self.go((self.section - 1) % len(SECTIONS))
                return True
            if k == pygame.K_DOWN:
                _sfx("click")
                self.go((self.section + 1) % len(SECTIONS))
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
