# Instantáneas: go back to how your settings and documents were (like Timeshift).
import _thread
import time
from desktop import theme as T, ui
from desktop.wm import App
from pyos import config, snapshots as S


class Snapshots(App):
    title = "Instantáneas"
    size = (640, 460)

    def __init__(self, win):
        App.__init__(self, win)
        self.form = ui.Form()
        self.list = self.form.add(ui.ListBox((0, 0, 10, 10), [], row_h=30))
        self.name = self.form.add(ui.Field((0, 0, 10, 30), "", placeholder="Nombre (opcional)"))
        self.make = self.form.add(ui.Button((0, 0, 150, 30), "Crear instantánea", self.create, primary=True))
        self.extra = self.form.add(ui.Button((0, 0, 260, 28), "", self.toggle_extra))
        self.back = self.form.add(ui.Button((0, 0, 110, 30), "Restaurar", self.ask_restore))
        self.drop = self.form.add(ui.Button((0, 0, 100, 30), "Borrar", self.ask_delete))
        self.message = ""
        self.job = None          # {"text", "done": None or the final message}
        self.items = []
        self.layout()
        self.label_extra()
        self.reload()

    def layout(self):
        w, h = self.win.w, self.win.h
        self.name.rect.x, self.name.rect.y, self.name.rect.w = 16, 66, w - 16 - 16 - 160
        self.make.rect.x, self.make.rect.y = w - 166, 66
        self.extra.rect.x, self.extra.rect.y, self.extra.rect.w = 16, 104, min(420, w - 32)
        self.list.rect.x, self.list.rect.y = 16, 142
        self.list.rect.w, self.list.rect.h = w - 32, max(60, h - 142 - 74)
        self.back.rect.x, self.back.rect.y = 16, h - 64
        self.drop.rect.x, self.drop.rect.y = 134, h - 64

    def resized(self, w, h):
        self.layout()

    def label_extra(self):
        on = config.get("instantaneas_todo", False)
        self.extra.label = "Incluir imágenes, música y descargas: " + ("Sí" if on else "No")

    def toggle_extra(self):
        config.set("instantaneas_todo", not config.get("instantaneas_todo", False))
        self.label_extra()

    def reload(self):
        self.items = S.listing()
        self.list.set_items([("%s   %s" % (m["when"], m["label"] or "Sin nombre"), m["id"],
                              "%d archivos, %d KB" % (len(m["files"]), (m["size"] + 1023) >> 10))
                             for m in self.items])

    def chosen(self):
        if 0 <= self.list.selected < len(self.items):
            return self.items[self.list.selected]
        self.message = "Todavía no hay ninguna instantánea"
        return None

    def run(self, text, work):
        """Copy in another thread; the window keeps answering."""
        if self.job:
            return
        job = self.job = {"text": text, "done": None}

        def progress(done, total):
            job["text"] = "%s %d de %d archivos" % (text, done, total)
            time.sleep_ms(0)

        def body():
            try:
                job["done"] = work(progress)
            except Exception as e:
                job["done"] = "No se ha podido: %s" % e
        _thread.start_new_thread(body, ())

    def create(self):
        label, extra = self.name.text.strip(), config.get("instantaneas_todo", False)

        def work(progress):
            S.create(label, extra, progress)
            return "Instantánea creada"
        self.name.set("")
        self.run("Copiando...", work)

    def ask_restore(self):
        m = self.chosen()
        if m is None or self.job:
            return

        def done(ok):
            if ok:
                def work(progress):
                    n = S.restore(m["id"], progress)
                    self.apply = True
                    return "%d archivos restaurados. Lo anterior quedó como «Antes de restaurar»" % n
                self.run("Restaurando...", work)
        ui.confirm("¿Restaurar esta instantánea?", "Se reemplazan los archivos; los nuevos se conservan.", done)

    def ask_delete(self):
        m = self.chosen()
        if m is None or self.job:
            return

        def done(ok):
            if ok:
                S.delete(m["id"])
                self.message = "Instantánea borrada"
                self.reload()
                self.redraw()
        ui.confirm("¿Borrar esta instantánea?", "La del %s no se podrá recuperar." % m["when"], done)

    apply = False

    def tick(self, now):
        if not self.job:
            return False
        if self.job["done"] is not None:
            self.message = self.job["done"]
            self.job = None
            self.reload()
            if self.apply:                    # on the desktop's thread
                self.apply = False
                from pyos import settings
                settings.apply_all()
        return True

    def close(self):
        if self.job:
            ui.toast("Espera a que termine la copia")
            return False
        return True

    def draw(self, surf):
        w, h = self.win.w, self.win.h
        surf.fill(T.WIN_BG)
        ui.text(surf, "Instantáneas", 16, 10, T.TEXT, ui.font(20, True))
        ui.text(surf, "Copias de tus ajustes, cuentas, Escritorio y Documentos, para volver atrás.",
                16, 40, T.MUTED, ui.font(12), w - 32)
        self.form.draw(surf)
        if not self.items:
            ui.text(surf, "Aún no hay instantáneas. Crea la primera con el botón de arriba.",
                    w // 2, self.list.rect.y + 30, T.MUTED, ui.font(13), w - 60, center=True)
        text = self.job["text"] if self.job else self.message
        ui.text(surf, text, 16, h - 24, T.ACCENT, ui.font(12), w - 32)

    def event(self, ev, pos):
        return self.form.event(ev, pos)
