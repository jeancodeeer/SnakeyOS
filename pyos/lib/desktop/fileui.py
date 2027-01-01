# Archivos' own drawings and windows: symbolic icons for places and drives,
# the progress / conflict window of a file operation, and Properties.
import os
import time
import _thread
import pygame
from pygame.constants import SRCALPHA
from desktop import theme as T, ui, icons, places, fileops
from desktop.wm import App
from desktop.deskicons import KIND_ICON

KINDS = {"folder": "Carpeta", "image": "Imagen", "sound": "Audio", "video": "Vídeo", "web": "Página web",
         "app": "Aplicación", "python": "Python", "sheet": "Hoja de cálculo", "document": "Documento",
         "slides": "Presentación", "pdf": "PDF", "exe": "Programa Windows", "archive": "Comprimido",
         "text": "Texto", "binary": "Binario"}
_SYM = {}


def _wm():
    from desktop import wm
    return wm.wm


def symbol(name, color, size=18):
    """A small line icon; drawn once per colour."""
    key = (name, color, size)
    s = _SYM.get(key)
    if s is not None:
        return s
    s = pygame.Surface((size, size), SRCALPHA)
    s.fill((0, 0, 0, 0))
    u = size / 18.0
    c, d = color, pygame.draw

    def P(x, y):
        return int(x * u + .5), int(y * u + .5)

    def R(x, y, w, h):
        return (int(x * u), int(y * u), max(1, int(w * u)), max(1, int(h * u)))

    def L(*pts, w=2):
        for i in range(len(pts) - 1):
            d.line(s, c, P(*pts[i]), P(*pts[i + 1]), w)
    if name == "desktop":
        d.rect(s, c, R(1, 2, 16, 11), 2, 2)
        L((9, 13), (9, 15)); L((5, 16), (13, 16))
    elif name == "documents":
        d.rect(s, c, R(3, 1, 12, 16), 2, 2)
        for y in (6, 9, 12):
            L((6, y), (12, y), w=1)
    elif name == "downloads":
        L((9, 2), (9, 11)); L((5, 7), (9, 11), (13, 7)); L((2, 12), (2, 16), (16, 16), (16, 12))
    elif name == "images":
        d.rect(s, c, R(1, 3, 16, 13), 2, 2)
        d.circle(s, c, P(6, 7), int(2 * u))
        d.polygon(s, c, [P(4, 14), P(11, 8), P(15, 14)])
    elif name == "music":
        d.circle(s, c, P(5, 14), int(3 * u)); d.circle(s, c, P(13, 12), int(3 * u))
        L((7, 14), (7, 3), (15, 1), (15, 12))
    elif name in ("trash", "trashfull"):
        d.rect(s, c, R(4, 5, 10, 12), 0 if name == "trashfull" else 2, 2)
        L((2, 4), (16, 4)); L((7, 2), (11, 2))
    elif name == "disk":
        d.rect(s, c, R(1, 4, 16, 11), 2, 3)
        L((2, 10), (16, 10), w=1)
        d.circle(s, c, P(13, 12), max(1, int(1.3 * u)))
    elif name == "usb":
        d.rect(s, c, R(5, 7, 8, 10), 0, 2)
        d.rect(s, c, R(6, 1, 6, 7), 2)
    elif name == "system":
        d.rect(s, c, R(4, 4, 10, 10), 2, 2)
        d.rect(s, c, R(7, 7, 4, 4))
        for k in (6, 9, 12):
            L((k, 1), (k, 4), w=1); L((k, 14), (k, 17), w=1); L((1, k), (4, k), w=1); L((14, k), (17, k), w=1)
    elif name == "bookmark":
        d.polygon(s, c, [P(4, 2), P(14, 2), P(14, 16), P(9, 12), P(4, 16)])
    elif name == "left":
        L((15, 9), (3, 9)); L((8, 4), (3, 9), (8, 14))
    elif name == "right":
        L((3, 9), (15, 9)); L((10, 4), (15, 9), (10, 14))
    elif name == "up":
        L((9, 15), (9, 3)); L((4, 8), (9, 3), (14, 8))
    elif name == "chevron":
        L((7, 5), (11, 9), (7, 13))
    elif name == "grid":
        for x in (2, 10):
            for y in (2, 10):
                d.rect(s, c, R(x, y, 6, 6), 0, 1)
    elif name == "list":
        for y in (3, 8, 13):
            d.rect(s, c, R(2, y, 3, 2)); d.rect(s, c, R(7, y, 9, 2))
    elif name == "menu":
        for y in (4, 8, 12):
            d.rect(s, c, R(3, y, 12, 2))
    elif name == "close":
        L((5, 5), (13, 13)); L((13, 5), (5, 13))
    elif name == "plus":
        L((9, 3), (9, 15)); L((3, 9), (15, 9))
    elif name == "sortup":
        d.polygon(s, c, [P(9, 6), P(13, 11), P(5, 11)])
    elif name == "sortdown":
        d.polygon(s, c, [P(5, 7), P(13, 7), P(9, 12)])
    _SYM[key] = s
    return s


def file_icon(kind, size, name):
    return icons.icon(KIND_ICON.get(kind, "notes"), size, name)


def date_text(t):
    if not t:
        return "-"
    y = time.localtime(t)
    return "%02d/%02d/%04d %02d:%02d" % (y[2], y[1], y[0], y[3], y[4])


class JobWindow(App):
    """Progress of a file operation, its questions and its errors."""
    title = "Archivos"
    size = (510, 196)
    resizable = False

    def __init__(self, win, job):
        App.__init__(self, win)
        self.job = job
        self.state = None
        self.always = False
        self.form = ui.Form()
        self.last = 0
        win.set_title(job.title)
        self.rebuild()

    def rebuild(self):
        j = self.job
        self.form = ui.Form()
        y, w = self.win.h - 44, self.win.w
        if j.question:
            self.state = "ask"
            merge = j.question["dir"]
            bw = (w - 44) // 4
            for i, (label, what) in enumerate((("Cancelar", None), ("Omitir", "skip"), ("Conservar ambos", "keep"),
                                               ("Combinar" if merge else "Reemplazar", "merge" if merge else "replace"))):
                self.form.add(ui.Button((10 + i * (bw + 8), y, bw, 32), label, lambda v=what: self.reply(v), i == 2))
        elif j.finished:
            self.state = "done"
            self.form.add(ui.Button((w - 116, y, 100, 32), "Cerrar", lambda: _wm().close(self.win), True))
        else:
            self.state = "run"
            self.form.add(ui.Button((w - 116, y, 100, 32), "Cancelar", self.stop))

    def reply(self, what):
        if what is None:
            self.stop()
        else:
            self.job.answer = (what, self.always)
            self.job.question = None
        self.redraw()

    def stop(self):
        self.job.cancel = True

    def close(self):
        if not self.job.finished:
            self.job.cancel = True
        return True

    def tick(self, now):
        j = self.job
        want = "ask" if j.question else "done" if j.finished else "run"
        if want != self.state:
            if want == "done" and not j.errors:
                _wm().later(lambda: self.win in _wm().windows and _wm().close(self.win))
                self.state = "done"
                return False
            self.rebuild()
            if want == "ask":
                _wm().focus(self.win)
            return True
        if want == "run" and time.ticks_diff(now, self.last) > 250:
            self.last = now
            return True
        return False

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        j, w = self.job, self.win.w
        big = ui.font(14, True)
        small = ui.font(12)
        if self.state == "ask" and j.question:
            q = j.question
            ui.text(surf, "Ya existe «%s»" % places.basename(q["dst"]), 16, 14, T.TEXT, big, w - 32)
            ui.text(surf, "en " + places.parent(q["dst"]), 16, 36, T.MUTED, small, w - 32)
            for k, (lbl, p) in enumerate((("Nuevo", q["src"]), ("Existente", q["dst"]))):
                try:
                    info = "carpeta" if places.is_dir(p) else fileops.size_text(os.stat(p)[6])
                except OSError:
                    info = "-"
                if places.mtime(p):
                    info += ", " + date_text(places.mtime(p))
                ui.text(surf, "%s: %s" % (lbl, info), 16, 62 + 20 * k,
                        T.TEXT, small, w - 32)
            box = pygame.Rect(16, 112, 16, 16)
            pygame.draw.rect(surf, T.ACCENT if self.always else T.BUTTON, box, 0, 4)
            pygame.draw.rect(surf, T.MUTED, box, 1, 4)
            if self.always:
                pygame.draw.line(surf, T.ACCENT_TEXT, (19, 120), (23, 124), 2)
                pygame.draw.line(surf, T.ACCENT_TEXT, (23, 124), (29, 115), 2)
            ui.text(surf, "Hacer lo mismo con todos los conflictos", 40, 112, T.TEXT, small, w - 56)
        elif self.state == "done":
            head = "Cancelado" if j.cancel else "No se pudo completar todo" if j.errors else "Hecho"
            ui.text(surf, head, 16, 14, T.TEXT, big, w - 32)
            y = 42
            for p, why in j.errors[:3]:
                ui.text(surf, places.basename(p) or p, 16, y, T.TEXT, small, w - 32)
                for line in ui.wrap(why, w - 32, small)[:2]:
                    y += 16
                    ui.text(surf, line, 16, y, T.MUTED, small, w - 32)
                y += 22
            if len(j.errors) > 3:
                ui.text(surf, "y %d más" % (len(j.errors) - 3), 16, self.win.h - 36, T.MUTED, small)
        else:
            ui.text(surf, j.title, 16, 14, T.TEXT, big, w - 32)
            ui.text(surf, places.basename(j.current) if j.current else "Preparando", 16, 42, T.MUTED, small, w - 32)
            total, done = (j.total, j.done) if j.total else (j.count, j.count_done)
            frac = min(1.0, done / total) if total else 0
            pygame.draw.rect(surf, T.BUTTON, (16, 70, w - 32, 10), 0, 5)
            if frac:
                pygame.draw.rect(surf, T.ACCENT, (16, 70, max(10, int((w - 32) * frac)), 10), 0, 5)
            if j.total:
                info = "%s de %s" % (fileops.size_text(j.done), fileops.size_text(j.total))
            else:
                info = "%d de %d" % (j.count_done, j.count)
            ui.text(surf, info, 16, 90, T.MUTED, small, w - 32)
        self.form.draw(surf)

    def event(self, ev, pos):
        if (self.state == "ask" and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1
                and pos and 108 <= pos[1] < 132):
            self.always = not self.always
            return True
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.stop()
            return True
        return self.form.event(ev, pos) or ev.type == pygame.MOUSEBUTTONDOWN


class PropsWindow(App):
    """What a file or folder is, and which app opens files like it."""
    title = "Propiedades"
    size = (420, 392)
    resizable = False

    def __init__(self, win, paths):
        App.__init__(self, win)
        self.paths = paths
        self.total = self.files = None
        self.dead = False
        p = paths[0]
        self.kind = places.kind(p)
        one = len(paths) == 1
        self.name = places.label(p) if one else "%d elementos" % len(paths)
        self.rows = []
        if one:
            self.rows.append(("Tipo", KINDS.get(self.kind, "Archivo")))
        self.rows.append(("Ubicación", places.parent(p)))
        if one and places.mtime(p):
            self.rows.append(("Modificado", date_text(places.mtime(p))))
        sp = places.space(p)
        if sp:
            self.rows.append(("Libre", "%s de %s" % (fileops.size_text(sp[1]), fileops.size_text(sp[0]))))
        self.form = ui.Form()
        self.choices = []
        if one and self.kind != "folder" and places.ext(p):
            from desktop import apps
            self.choices = places.openers(p)[:6]
            y = 228
            current = places.default_app(p) or (self.choices[0] if self.choices else None)
            for i, n in enumerate(self.choices):
                self.form.add(ui.Button((16 + (i % 3) * 132, y + (i // 3) * 36, 124, 30), apps.label(n),
                                        lambda v=n: self.choose(v), n == current))
        self.form.add(ui.Button((self.win.w - 116, self.win.h - 44, 100, 30), "Cerrar",
                                lambda: _wm().close(self.win)))
        _thread.start_new_thread(self.measure, ())

    def measure(self):
        def check():
            if self.dead:
                raise fileops.Cancelled()
        try:
            self.total, self.files = fileops.measure(self.paths, 1, check)
        except (OSError, fileops.Cancelled):
            self.total, self.files = -1, 0
        _wm().later(self.redraw)

    def choose(self, name):
        places.set_default_app(self.paths[0], name)
        from desktop import apps
        for b in self.form.widgets:
            if b.label != "Cerrar":
                b.primary = b.label == apps.label(name)
        self.redraw()

    def close(self):
        self.dead = True
        return True

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        w = self.win.w
        surf.blit(file_icon(self.kind, 48, self.name), (16, 14))
        ui.text(surf, self.name, 76, 28, T.TEXT, ui.font(15, True), w - 92)
        if self.total is None:
            size = "Calculando..."
        elif self.total < 0:
            size = "No se pudo leer"
        else:
            size = "%s (%d bytes)" % (fileops.size_text(self.total), self.total)
            if self.kind == "folder" or len(self.paths) > 1:
                size += ", %d archivos" % self.files
        y = 78
        for k, v in [("Tamaño", size)] + self.rows:
            ui.text(surf, k, 16, y, T.MUTED)
            ui.text(surf, v, 112, y, T.TEXT, None, w - 124)
            y += 24
        if self.choices:
            ui.text(surf, "Abrir archivos %s con:" % places.ext(self.paths[0]), 16, 204, T.TEXT, ui.font(13, True))
        self.form.draw(surf)

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            _wm().close(self.win)
            return False
        return self.form.event(ev, pos)

    def redraw(self):
        if self.win.app is self:
            self.win.dirty = True
            _wm().dirty = True
