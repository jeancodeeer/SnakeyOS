# PyWin: run Windows programs (.exe). Lists installed Windows apps and .exe
# files it finds, checks which Windows DLL functions PyWin supports, and runs them.
# A double click on an .exe anywhere (desktop, Archivos) does the same.
import os
import time
import pygame
from desktop import theme as T, ui, icons, glass
from desktop.wm import App

PLACES = (
    "/share/pywin/ejemplos",
    "/share/pywin/doom",
    "/disk/Escritorio",
    "/disk/Descargas",
    "/disk/Documentos",
    "/disk",
    "/usb",
)
LIST_W = 300
HEADER_H = 62

_PE_CACHE = {}       # path -> (exe_sig, dll_sig, result_dict)
_ERR_CACHE = {}      # path -> (exe_sig, error_dict)
_OWN_CACHE = {}      # folder -> (dll_sig, own_exports_dict)
_PE_CACHE_MAX = 128
_OWN_CACHE_MAX = 32


def _sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def _exe_sig(path):
    st = os.stat(path)
    return (st[6], st[8] if len(st) > 8 else 0)


def _folder_own_dlls(folder):
    from pywin import pe
    try:
        names = sorted(e for e in os.listdir(folder) if e.lower().endswith(".dll"))
    except OSError:
        return (), {}
    sig = []
    for e in names:
        try:
            sig.append((e.lower(), _exe_sig(folder + "/" + e)))
        except OSError:
            pass
    sig_key = tuple(sig)
    cached = _OWN_CACHE.get(folder)
    if cached is not None and cached[0] == sig_key:
        return sig_key, cached[1]
    own = {}
    for e, _ in sig_key:
        try:
            own[e] = pe.Image(pe.read_file(folder + "/" + e)).file_exports()
        except Exception:
            own[e] = ()
    if len(_OWN_CACHE) >= _OWN_CACHE_MAX:
        _OWN_CACHE.clear()
    _OWN_CACHE[folder] = (sig_key, own)
    return sig_key, own


def clear_scan_cache():
    _PE_CACHE.clear()
    _ERR_CACHE.clear()
    _OWN_CACHE.clear()


def find_programs():
    out = []
    seen = set()
    for folder in PLACES:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if name.lower().endswith(".exe"):
                p = folder + "/" + name
                if p not in seen:
                    seen.add(p)
                    out.append(p)
    return out


def check(path):
    """What an .exe is and which of its Windows functions PyWin lacks (cached)."""
    from pywin import pe, dlls, install
    exe_sig = _exe_sig(path)
    folder = path.rsplit("/", 1)[0] if "/" in path else "."
    dll_sig, own = _folder_own_dlls(folder)
    cached = _PE_CACHE.get(path)
    if cached is not None and cached[0] == exe_sig and cached[1] == dll_sig:
        return cached[2]

    package = _package(path, exe_sig[0])
    if package is not None:
        if len(_PE_CACHE) >= _PE_CACHE_MAX:
            _PE_CACHE.clear()
        _PE_CACHE[path] = (exe_sig, dll_sig, package)
        return package

    data = pe.read_file(path)
    img = pe.Image(data)
    imports = img.file_imports()

    missing = []
    per_dll = {}
    for dll, name, _ in imports:
        low = dll.lower()
        base = dlls.base_name(dll)
        is_own = low in own
        ok = (dlls.find(dll, name) is not None) or (name in own.get(low, ()))
        rec = per_dll.get(base)
        if rec is None:
            rec = [0, 0, is_own]
            per_dll[base] = rec
        rec[1] += 1
        if ok:
            rec[0] += 1
        else:
            missing.append(dll + "!" + name)
        if is_own:
            rec[2] = True

    used = sorted(per_dll)
    dll_breakdown = [(b, per_dll[b][0], per_dll[b][1], per_dll[b][2]) for b in used]
    dll_breakdown.sort(key=lambda item: (item[1] == item[2], item[0]))

    total = len(imports)
    miss_n = len(missing)
    supported = total - miss_n

    fname = path.rsplit("/", 1)[-1].lower()
    if any(w in fname for w in install.INSTALLER_WORDS):
        is_inst = True
    else:
        head = data[:2 << 20]
        is_inst = any(m in head for m in install.INSTALLER_MARKS)

    if miss_n == 0:
        status = "ok"
    elif total > 0 and miss_n * 2 > total:
        status = "bad"
    else:
        status = "warn"

    res = {
        "console": img.console,
        "bits": img.bits,                  # 32-bit programs run in PyWin's 32-bit mode
        "size": len(img.data),
        "imports": total,
        "supported": supported,
        "missing": missing,
        "dlls": used,
        "own": sorted(own),
        "dll_breakdown": dll_breakdown,
        "installer": is_inst,
        "status": status,
    }
    if len(_PE_CACHE) >= _PE_CACHE_MAX:
        _PE_CACHE.clear()
    _PE_CACHE[path] = (exe_sig, dll_sig, res)
    return res


BIG_EXE = 64 << 20          # bigger .exe files are not read whole just to look at them


def _package(path, size):
    """An installer PyWin unpacks by itself, a Chromium/Electron app or a huge
    .exe: a result without reading the whole file (it can be hundreds of MB).
    None for an ordinary program (check() then looks at its imports)."""
    from pywin import install, installers
    from pywin.installers import electron
    what = electron.kind_of_exe(path)
    if what == "Electron":                  # runs on SnakeyOS's own web engine (pyos/lib/electron)
        return {"console": False, "size": size, "imports": 0, "supported": 0, "missing": [], "dlls": [],
                "own": [], "dll_breakdown": [], "installer": False,
                "package": "Electron (motor web de SnakeyOS, compatibilidad parcial)", "status": "warn"}
    if what:
        raise ValueError("es una aplicacion %s: PyWin aun no puede ejecutar aplicaciones Chromium" % what)
    if size <= BIG_EXE and not install.is_installer(path):
        return None
    try:
        info = installers.detect(path)
    except Exception:
        info = {"can_unpack": False, "kind": "exe", "bits": None, "label": ""}
    if info["can_unpack"] or size > BIG_EXE:
        return {"console": False, "size": size, "imports": 0, "supported": 0, "missing": [], "dlls": [],
                "own": [], "dll_breakdown": [], "installer": info["kind"] != "exe", "package": info["label"],
                "status": "ok" if info["can_unpack"] else "warn"}
    return None


def scan_exe(path):
    """Cached PE check that captures errors without re-parsing inside draw()."""
    try:
        exe_sig = _exe_sig(path)
    except OSError as ex:
        return {"error": str(ex), "status": "bad"}
    err = _ERR_CACHE.get(path)
    if err is not None and err[0] == exe_sig:
        return err[1]
    try:
        res = check(path)
        _ERR_CACHE.pop(path, None)
        return res
    except Exception as ex:
        res = {"error": str(ex), "status": "bad", "size": exe_sig[0]}
        if len(_ERR_CACHE) >= _PE_CACHE_MAX:
            _ERR_CACHE.clear()
        _ERR_CACHE[path] = (exe_sig, res)
        return res


def _pill_colors(status):
    """Theme-aware (fill, border, text) colors for green/amber/red/info pills."""
    mode = getattr(T, "mode", "claro")
    if mode == "contraste":
        if status == "ok":
            return (0, 110, 40), (80, 255, 130), (255, 255, 255)
        if status == "warn":
            return (140, 90, 0), (255, 220, 60), (255, 255, 255)
        if status == "bad":
            return (150, 0, 0), (255, 100, 100), (255, 255, 255)
        return (0, 70, 160), (120, 200, 255), (255, 255, 255)
    if mode == "oscuro":
        if status == "ok":
            return (26, 74, 44), (52, 168, 92), (130, 238, 164)
        if status == "warn":
            return (82, 58, 18), (210, 150, 40), (252, 206, 104)
        if status == "bad":
            return (88, 30, 34), (210, 74, 74), (255, 146, 142)
        return (32, 58, 96), (82, 140, 220), (158, 204, 255)
    if status == "ok":
        return (220, 246, 228), (130, 206, 152), (24, 116, 54)
    if status == "warn":
        return (254, 241, 210), (232, 178, 68), (156, 94, 10)
    if status == "bad":
        return (254, 226, 226), (232, 132, 132), (176, 38, 38)
    return (226, 238, 254), (148, 182, 236), (28, 78, 156)


def _fmt_size(n):
    if n < 1024:
        return "%d B" % n
    if n < 1 << 20:
        return "%d KB" % (n // 1024)
    return "%.1f MB" % (n / 1048576)


class ProgramList(ui.ListBox):
    """Rounded Liquid Glass list with icons, subtitles, and status pills."""

    def __init__(self, rect, items=(), on_pick=None, on_open=None, row_h=44):
        ui.ListBox.__init__(self, rect, items, on_pick, on_open, row_h=row_h)

    def set_items(self, items, keep_index=0):
        self.items = list(items)
        if not self.items:
            self.selected = -1
        else:
            self.selected = max(0, min(len(self.items) - 1, keep_index))
        self.top = 0
        self.hover = -1
        self.ensure_visible()

    def ensure_visible(self):
        n = self.rows()
        if self.selected >= 0:
            if self.selected < self.top:
                self.top = self.selected
            elif self.selected >= self.top + n:
                self.top = self.selected - n + 1
        max_top = max(0, len(self.items) - n)
        if self.top > max_top:
            self.top = max_top

    def move_selection(self, delta):
        if not self.items:
            return False
        self.selected = max(0, min(len(self.items) - 1, self.selected + delta))
        self.ensure_visible()
        if self.on_pick:
            self.on_pick(self.items[self.selected])
        return True

    def draw(self, surf):
        ui.box(surf, self.rect, T.FIELD, T.FIELD_BORDER, 10)
        n = self.rows()
        max_top = max(0, len(self.items) - n)
        if self.top > max_top:
            self.top = max_top

        if not self.items:
            f_empty = ui.font(12)
            ui.text(surf, "Sin coincidencias", self.rect.centerx, self.rect.centery - 8,
                    T.MUTED, f_empty, self.rect.w - 24, center=True)
            return

        f_title = ui.font(13, bold=True)
        f_sub = ui.font(11)
        f_pill = ui.font(10, bold=True)
        scroll_pad = 10 if len(self.items) > n else 0

        for i in range(n):
            j = self.top + i
            if j >= len(self.items):
                break
            item = self.items[j]
            y = self.rect.y + 3 + i * self.row_h
            row_r = pygame.Rect(self.rect.x + 5, y + 2, self.rect.w - 10 - scroll_pad, self.row_h - 4)
            chosen = j == self.selected
            if chosen:
                ui.box(surf, row_r, T.ACCENT if self.focus else T.SELECT, None, 8)
            elif j == self.hover:
                ui.box(surf, row_r, T.BUTTON, None, 8)

            label = item[0]
            pill_txt = item[2] if len(item) > 2 else ""
            status = item[3] if len(item) > 3 else "ok"
            subtitle = item[4] if len(item) > 4 else ""
            kind = item[5] if len(item) > 5 else "exe"

            ico = icons.icon("pywin" if kind in ("app", "prog") else "exe", 22)
            surf.blit(ico, (row_r.x + 8, row_r.y + (row_r.h - 22) // 2))

            pill_w = max(46, ui.width(pill_txt, f_pill) + 14) if pill_txt else 0
            if pill_w:
                pill_h = 20
                pill_r = pygame.Rect(row_r.right - pill_w - 8, row_r.y + (row_r.h - pill_h) // 2,
                                     pill_w, pill_h)
                pf, pb, pfg = _pill_colors(status)
                ui.box(surf, pill_r, pf, pb, 10)
                ui.text(surf, pill_txt, pill_r.centerx,
                        pill_r.y + (pill_h - f_pill.get_height()) // 2, pfg, f_pill,
                        pill_w - 6, center=True)

            tx = row_r.x + 36
            tw = max(24, row_r.right - tx - (pill_w + 16 if pill_w else 8))
            fg = T.ACCENT_TEXT if chosen and self.focus else T.TEXT
            sub_fg = T.ACCENT_TEXT if chosen and self.focus else T.MUTED
            ui.text(surf, label, tx, row_r.y + 4, fg, f_title, tw)
            if subtitle:
                ui.text(surf, subtitle, tx, row_r.y + 22, sub_fg, f_sub, tw)

        if len(self.items) > n:
            track_h = max(8, self.rect.h - 10)
            h = max(18, track_h * n // len(self.items))
            y = self.rect.y + 5 + (track_h - h) * self.top // max(1, len(self.items) - n)
            pygame.draw.rect(surf, T.MUTED, (self.rect.right - 7, y, 4, h), 0, 2)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            if ui.inside(self.rect, pos):
                j = self.top + (pos[1] - self.rect.y - 3) // self.row_h
                nh = j if 0 <= j < len(self.items) else -1
            else:
                nh = -1
            if nh != self.hover:
                self.hover = nh
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ui.inside(self.rect, pos):
            self.focus = True
            if ev.button in (4, 5):
                step = -3 if ev.button == 4 else 3
                self.top = max(0, min(max(0, len(self.items) - self.rows()), self.top + step))
                return True
            j = self.top + (pos[1] - self.rect.y - 3) // self.row_h
            if 0 <= j < len(self.items):
                now = time.ticks_ms()
                double = self._last[1] == j and time.ticks_diff(now, self._last[0]) < 450
                self._last = (now, j)
                self.selected = j
                self.ensure_visible()
                _sfx("click")
                if self.on_pick:
                    self.on_pick(self.items[j])
                if double and self.on_open:
                    self.on_open(self.items[j])
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            self.focus = False
            return False
        if self.focus and ev.type == pygame.KEYDOWN and self.items:
            moves = {
                pygame.K_UP: -1,
                pygame.K_DOWN: 1,
                pygame.K_PAGEUP: -self.rows(),
                pygame.K_PAGEDOWN: self.rows(),
            }
            if ev.key in moves:
                return self.move_selection(moves[ev.key])
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.on_open:
                self.on_open(self.items[self.selected])
                return True
        return False


class PyWin(App):
    title = "PyWin"
    size = (800, 500)

    def __init__(self, win, path=None):
        App.__init__(self, win)
        self._closed = False
        self._all_entries = []
        self._all_items = []
        self._scans = {}
        self.entries = []
        self.details = None
        self.message = ""
        self._last_query = ""
        self.detail_scroll = 0
        self._miss_rect = pygame.Rect(0, 0, 0, 0)
        self._miss_rows = 0

        self.form = ui.Form()
        self.search = self.form.add(
            ui.Field((0, 16, 180, 30), "", self._on_search_enter, placeholder="Filtrar programas o .exe...")
        )
        self.btn_refresh = self.form.add(ui.Button((0, 16, 34, 30), "↻", self.rescan))
        self.btn_browse = self.form.add(ui.Button((0, 16, 94, 30), "Explorar...", self.ask_browse))

        self.list = self.form.add(ProgramList((12, HEADER_H + 12, LIST_W, 360), [], self.pick, self.run_selected, row_h=44))

        self.btn_run = self.form.add(ui.Button((0, 0, 102, 32), "Ejecutar", self.run_selected, primary=True))
        self.btn_install = self.form.add(ui.Button((0, 0, 102, 32), "Instalar", self.install_selected))
        self.btn_uninstall = self.form.add(ui.Button((0, 0, 108, 32), "Desinstalar", self.uninstall_selected))

        self.layout()

        from pywin import install
        install.on_change(self._on_install_change)
        self.refresh()

        if path:
            if install.is_installer(path):
                self.install(path)
            else:
                self.run(path)

    def _on_install_change(self):
        if not self._closed and self.win:
            self.refresh()

    def close(self):
        self._closed = True
        return True

    def layout(self):
        w, h = self.win.w, self.win.h
        pad = 12
        gap = 12
        body_y = HEADER_H + pad
        body_h = max(120, h - body_y - pad)

        list_w = max(200, min(330, int(w * 0.37)))
        self.list.rect = pygame.Rect(pad, body_y, list_w, body_h)

        dx = pad + list_w + gap
        dw = max(200, w - dx - pad)
        self.detail_rect = pygame.Rect(dx, body_y, dw, body_h)

        # Header widgets
        bw_browse = min(98, max(74, dw // 4))
        self.btn_browse.rect = pygame.Rect(w - pad - bw_browse, 16, bw_browse, 30)
        self.btn_refresh.rect = pygame.Rect(self.btn_browse.rect.x - 6 - 34, 16, 34, 30)
        sx = max(190, min(255, w // 3))
        sw = self.btn_refresh.rect.x - 8 - sx
        if sw < 90:
            sx = max(140, self.btn_refresh.rect.x - 8 - 110)
            sw = self.btn_refresh.rect.x - 8 - sx
        self.search.visible = sw >= 60
        self.search.rect = pygame.Rect(sx, 16, max(60, sw), 30)

        # Footer action buttons inside detail card
        fy = self.detail_rect.bottom - 44
        bx = self.detail_rect.x + 14
        bw = max(78, min(104, (dw - 48) // 3))
        self.btn_run.rect = pygame.Rect(bx, fy, bw, 32)
        self._btn_install_x = bx + bw + 8
        self.btn_install.rect = pygame.Rect(self._btn_install_x if self.btn_run.visible else bx, fy, bw, 32)
        self.btn_uninstall.rect = pygame.Rect(bx + (bw + 8) * 2, fy, max(bw, 96), 32)
        self.list.ensure_visible()

    def resized(self, w, h):
        self.layout()
        self._clamp_detail_scroll()

    def _on_search_enter(self, text):
        if self.entry():
            self.run_selected()

    def rescan(self, *args):
        _sfx("click")
        clear_scan_cache()
        self.message = ""
        self.refresh()

    def refresh(self):
        from pywin import install
        prev = self.entry()
        prev_key = (prev[0], prev[1].get("target") if prev[0] == "app" else (prev[2]["key"] if prev[0] == "prog" else prev[1])) if prev else None

        try:
            links = install.shortcuts()
            progs = install.programs()
        except Exception as e:
            links, progs = [], []
            self.message = "No se pudo leer lo instalado: %s" % e

        self._all_entries = []
        for s in links:
            prog = None
            for pr in progs:
                if pr["location"] and s["target"].lower().startswith(_host(pr["location"]).lower()):
                    prog = pr
            self._all_entries.append(("app", s, prog))
        covered = set(id(e[2]) for e in self._all_entries if e[2])
        for pr in progs:
            if id(pr) not in covered:
                self._all_entries.append(("prog", None, pr))
        for p in find_programs():
            self._all_entries.append(("exe", p, None))

        self._scans = {}
        self._all_items = []
        for kind, a, b in self._all_entries:
            if kind == "app":
                target = a.get("target") or ""
                d = scan_exe(target) if target else {"status": "ok"}
                if target:
                    self._scans[target] = d
                st = d.get("status", "ok")
                pill = "Instalado" if st == "ok" else ("Parcial" if st == "warn" else "Error")
                sub = _win(target) if target else "Acceso directo"
                self._all_items.append((a["name"], target, pill, st, sub, "app"))
            elif kind == "prog":
                self._all_items.append((b["name"], b["location"], "Instalado", "ok", b["location"] or "Programa", "prog"))
            else:
                d = scan_exe(a)
                self._scans[a] = d
                st = d.get("status", "bad")
                if "error" in d:
                    pill = "Otra CPU" if "x86 de 32 y 64" in d["error"] else "Error"
                elif st == "ok":
                    pill = "Compatible"
                elif st == "warn":
                    pill = "Faltan %d" % len(d.get("missing", ()))
                else:
                    pill = "Incomp."
                folder_tag = a.rsplit("/", 2)[-2] if "/" in a else ""
                kind_tag = "Instalador" if d.get("installer") else ("Consola" if d.get("console") else "Ventana")
                sub = ("%s · %s" % (folder_tag, kind_tag)) if "error" not in d else folder_tag
                self._all_items.append((a.rsplit("/", 1)[-1], a, pill, st, sub, "exe"))

        self._apply_filter(prefer_key=prev_key)
        self.redraw()

    def _entry_key(self, e):
        if e[0] == "app":
            return ("app", e[1].get("target"))
        if e[0] == "prog":
            return ("prog", e[2]["key"])
        return ("exe", e[1])

    def _apply_filter(self, prefer_key=None):
        q = self.search.text.strip().lower()
        if prefer_key is None:
            cur = self.entry()
            prefer_key = self._entry_key(cur) if cur else None

        if not q:
            self.entries = list(self._all_entries)
            items = list(self._all_items)
        else:
            self.entries = []
            items = []
            for ent, item in zip(self._all_entries, self._all_items):
                hay = (item[0] + " " + str(item[1]) + " " + item[4]).lower()
                if q in hay:
                    self.entries.append(ent)
                    items.append(item)

        keep = 0
        if prefer_key is not None:
            for idx, ent in enumerate(self.entries):
                if self._entry_key(ent) == prefer_key:
                    keep = idx
                    break
        self.list.set_items(items, keep_index=keep)
        self.pick()

    def pick(self, item=None):
        e = self.entry()
        self.details = None
        self.detail_scroll = 0
        if e and e[0] == "exe":
            d = self._scans.get(e[1])
            if d is None:
                d = scan_exe(e[1])
                self._scans[e[1]] = d
            self.details = (e[1], d)
        elif e and e[0] == "app":
            target = e[1].get("target") or ""
            d = self._scans.get(target)
            if d is None and target:
                d = scan_exe(target)
                self._scans[target] = d
            if d is not None:
                self.details = (target, d)

        if e:
            self.btn_run.visible = True
            self.btn_run.label = "Abrir" if e[0] in ("app", "prog") else "Ejecutar"
            self.btn_install.visible = True
            self.btn_install.rect.x = self._btn_install_x
            self.btn_install.label = "Instalar" if e[0] == "exe" else "Instalar..."
            self.btn_uninstall.visible = e[2] is not None
        else:
            self.btn_run.visible = False
            self.btn_install.visible = True
            self.btn_install.rect.x = self.detail_rect.x + 14
            self.btn_install.label = "Instalar..."
            self.btn_uninstall.visible = False
        self.redraw()

    def entry(self):
        i = self.list.selected
        return self.entries[i] if 0 <= i < len(self.entries) else None

    def run_selected(self, *args):
        e = self.entry()
        if not e:
            return
        from pywin import install
        if e[0] == "app":
            _sfx("open")
            install.launch(e[1])
        elif e[0] == "prog":
            self.message = "Este programa no tiene acceso directo ejecutando .exe"
            ui.toast(self.message)
        elif e[0] == "exe":
            d = self._scans.get(e[1])
            is_inst = d.get("installer") if d and "error" not in d else install.is_installer(e[1])
            if is_inst:
                self.install(e[1])
            else:
                self.run(e[1])

    def run(self, path):
        from pywin import host
        _sfx("open")
        host.start(path)

    def ask_browse(self, *args):
        _sfx("click")
        ui.ask("Abrir programa de Windows", "Ruta del archivo .exe o paquete .zip / .7z:",
               "/disk/Descargas/", self._open_custom_path)

    def _open_custom_path(self, path):
        path = (path or "").strip()
        if not path:
            return
        from pywin import install
        if install.is_installer(path):
            self.install(path)
        else:
            self.run(path)

    def ask_install(self):
        _sfx("click")
        ui.ask("Instalar un programa de Windows", "Instalador (.exe: NSIS, Inno Setup, 7-Zip...; .msi, .msix), programa portable (.zip, .7z) o .exe:",
               "/disk/Descargas/", self.install)

    def install_selected(self, *args):
        e = self.entry()
        if e and e[0] == "exe":
            self.install(e[1])
        else:
            self.ask_install()

    def install(self, path):
        from pywin import install
        _sfx("open")
        self.message = "Instalando %s..." % path.rsplit("/", 1)[-1]
        self.redraw()

        def done(ok, msg):
            self.message = msg
            ui.toast(msg)
            clear_scan_cache()
            self.refresh()
        install.install(path, done)

    def uninstall_selected(self):
        e = self.entry()
        prog = e[2] if e else None
        if prog is None:
            ui.toast("Elige un programa instalado")
            return
        from pywin import install

        def go():
            def done(ok, msg):
                self.message = msg
                ui.toast(msg)
                self.refresh()
            install.uninstall(prog, done)
        ui.confirm("Desinstalar", "Desinstalar %s?" % prog["name"], go)

    def _clamp_detail_scroll(self):
        if not self.details or "error" in self.details[1]:
            self.detail_scroll = 0
            return
        total = len(self.details[1].get("missing", ()))
        max_sc = max(0, total - max(1, self._miss_rows))
        if self.detail_scroll > max_sc:
            self.detail_scroll = max_sc
        if self.detail_scroll < 0:
            self.detail_scroll = 0

    def _draw_header(self, surf):
        w = self.win.w
        surf.blit(glass.panel(w, HEADER_H, radius=0, alpha=210, border=False), (0, 0))
        pygame.draw.line(surf, T.DIVIDER, (0, HEADER_H - 1), (w, HEADER_H - 1))

        surf.blit(icons.icon("pywin", 38), (12, 12))
        title_max = max(70, self.search.rect.x - 66)
        ui.text(surf, "PyWin", 58, 12, T.TEXT, ui.font(17, bold=True), title_max)

        n_all = len(self._all_entries)
        n_shown = len(self.entries)
        if self.search.text.strip():
            sub = "%d de %d programas" % (n_shown, n_all)
        else:
            sub = "%d programas" % n_all
        ui.text(surf, sub, 58, 35, T.MUTED, ui.font(11), title_max)

    def _draw_pill(self, surf, x, y, text, status, f=None, pad_x=10, h=22):
        f = f or ui.font(11, bold=True)
        pw = ui.width(text, f) + pad_x * 2
        pf, pb, pfg = _pill_colors(status)
        r = pygame.Rect(x, y, pw, h)
        ui.box(surf, r, pf, pb, h // 2)
        ui.text(surf, text, r.centerx, r.y + (h - f.get_height()) // 2, pfg, f, pw - 6, center=True)
        return pw

    def _draw_detail(self, surf):
        dr = self.detail_rect
        ui.box(surf, dr, T.FIELD, T.FIELD_BORDER, 12)
        px = dr.x + 16
        pw = dr.w - 32
        footer_top = dr.bottom - 54
        self._miss_rect = pygame.Rect(0, 0, 0, 0)
        self._miss_rows = 0

        e = self.entry()
        if not e:
            msg = ("No se encontraron coincidencias para \"%s\"." % self.search.text.strip()
                   if self.search.text.strip()
                   else "No hay programas instalados ni archivos .exe en Escritorio, Descargas o Documentos.")
            ui.text(surf, msg, dr.centerx, dr.y + (dr.h - 60) // 2, T.MUTED, ui.font(13), pw, center=True)
            if self.message:
                ui.text(surf, self.message, px, footer_top - 22, T.MUTED, ui.font(11), pw)
            return

        kind, a, prog = e
        y = dr.y + 14
        f_title = ui.font(15, bold=True)
        f_sub = ui.font(11)
        f_lbl = ui.font(11, bold=True)
        f_val = ui.font(12)
        f_pill = ui.font(11, bold=True)

        if kind in ("app", "prog"):
            name = a["name"] if kind == "app" else prog["name"]
            target = a["target"] if kind == "app" else (prog["location"] or "")
            d = self.details[1] if self.details else None
            st = d.get("status", "ok") if d else "ok"
            st_txt = "Instalado" if st == "ok" else ("Parcial" if st == "warn" else "Error")

            pill_w = ui.width(st_txt, f_pill) + 20
            self._draw_pill(surf, dr.right - 16 - pill_w, y + 4, st_txt, st, f_pill, pad_x=10, h=22)

            surf.blit(icons.icon("pywin", 44), (px, y + 2))
            ui.text(surf, name, px + 54, y + 4, T.TEXT, f_title, max(40, pw - 54 - pill_w - 10))
            ui.text(surf, _win(target) if target else "Programa de Windows", px + 54, y + 27, T.MUTED, f_sub, pw - 54)
            y += 56
            pygame.draw.line(surf, T.DIVIDER, (px, y), (px + pw, y))
            y += 12

            rows = []
            if kind == "app":
                rows.append(("Ejecutable", _win(a["target"])))
            if prog:
                for label, key in (("Editor", "publisher"), ("Version", "version"), ("Carpeta", "location")):
                    if prog.get(key):
                        rows.append((label, prog[key]))
            for label, value in rows:
                if y + 22 > footer_top - 10:
                    break
                ui.text(surf, label, px, y, T.MUTED, f_val)
                ui.text(surf, value, px + 92, y, T.TEXT, f_val, max(40, pw - 92))
                y += 22

            if d and "error" not in d and y + 60 < footer_top:
                y += 6
                pygame.draw.line(surf, T.DIVIDER, (px, y), (px + pw, y))
                y += 10
                self._draw_dll_section(surf, d, px, y, pw, footer_top)
        else:
            if not self.details:
                return
            path, d = self.details
            st = d.get("status", "bad")
            if "error" in d:
                st_txt = "No compatible"
            elif st == "ok":
                st_txt = "Compatible"
            elif st == "warn":
                st_txt = "Parcial"
            else:
                st_txt = "Limitado"

            pill_w = ui.width(st_txt, f_pill) + 20
            self._draw_pill(surf, dr.right - 16 - pill_w, y + 4, st_txt, st, f_pill, pad_x=10, h=22)

            surf.blit(icons.icon("exe", 44), (px, y + 2))
            ui.text(surf, path.rsplit("/", 1)[-1], px + 54, y + 4, T.TEXT, f_title, max(40, pw - 54 - pill_w - 10))
            ui.text(surf, path, px + 54, y + 27, T.MUTED, f_sub, pw - 54)
            y += 56
            pygame.draw.line(surf, T.DIVIDER, (px, y), (px + pw, y))
            y += 10

            if "error" in d:
                pf, pb, pfg = _pill_colors("bad")
                err_box = pygame.Rect(px, y, pw, min(68, max(36, footer_top - y - 16)))
                ui.box(surf, err_box, pf, pb, 8)
                lines = ui.wrap("No es un programa que PyWin pueda abrir: " + d["error"], max(60, pw - 20), f_val)
                for idx, line in enumerate(lines[:3]):
                    ui.text(surf, line, err_box.x + 10, err_box.y + 8 + idx * 18, pfg, f_val, pw - 20)
            else:
                kind_str = "Instalador" if d.get("installer") else ("Consola" if d["console"] else "Ventana GUI")
                supp = d.get("supported", d["imports"] - len(d["missing"]))
                func_str = "%d / %d OK" % (supp, d["imports"])
                own_str = ", ".join(d["own"]) if d.get("own") else "Ninguna"
                col_w = pw // 2

                ui.text(surf, "TIPO", px, y, T.MUTED, f_lbl)
                ui.text(surf, kind_str, px, y + 14, T.TEXT, f_val, col_w - 8)
                ui.text(surf, "TAMANO", px + col_w, y, T.MUTED, f_lbl)
                ui.text(surf, _fmt_size(d["size"]), px + col_w, y + 14, T.TEXT, f_val, col_w - 8)
                y += 38

                ui.text(surf, "FUNCIONES", px, y, T.MUTED, f_lbl)
                ui.text(surf, func_str, px, y + 14, T.TEXT, f_val, col_w - 8)
                ui.text(surf, "DLL LOCALES", px + col_w, y, T.MUTED, f_lbl)
                ui.text(surf, own_str, px + col_w, y + 14, T.TEXT, f_val, col_w - 8)
                y += 38

                pygame.draw.line(surf, T.DIVIDER, (px, y), (px + pw, y))
                y += 10
                self._draw_dll_section(surf, d, px, y, pw, footer_top)

        # Footer divider & optional status message
        pygame.draw.line(surf, T.DIVIDER, (px, footer_top), (px + pw, footer_top))
        if self.message:
            msg_x = (self.btn_uninstall.rect.right if self.btn_uninstall.visible else self.btn_install.rect.right) + 10
            msg_w = dr.right - 12 - msg_x
            if msg_w > 60:
                ui.text(surf, self.message, msg_x, self.btn_run.rect.y + 8, T.MUTED, ui.font(11), msg_w)

    def _draw_dll_section(self, surf, d, px, y, pw, footer_top):
        f_hdr = ui.font(12, bold=True)
        f_chip = ui.font(10, bold=True)
        f_mono = ui.font(11, mono=True)
        f_sub = ui.font(11)

        breakdown = d.get("dll_breakdown", ())
        ui.text(surf, "Importaciones DLL (%d)" % len(breakdown), px, y, T.TEXT, f_hdr, pw)
        y += 20

        # Flow pills for each DLL showing supported / total
        cx, cy = px, y
        chip_h = 20
        max_chip_y = footer_top - 52
        for base, ok_n, tot_n, is_own in breakdown:
            if ok_n == tot_n:
                cst = "ok"
            elif ok_n > 0:
                cst = "warn"
            else:
                cst = "bad"
            tag = "%s %d/%d" % (base, ok_n, tot_n)
            if is_own:
                tag += "*"
            cw = ui.width(tag, f_chip) + 14
            if cx > px and cx + cw > px + pw:
                cx = px
                cy += chip_h + 5
            if cy + chip_h > max_chip_y:
                break
            self._draw_pill(surf, cx, cy, tag, cst, f_chip, pad_x=7, h=chip_h)
            cx += cw + 6

        if breakdown:
            y = cy + chip_h + 10

        avail_h = footer_top - 10 - y
        if avail_h < 28:
            return

        missing = d.get("missing", ())
        if not missing:
            pf, pb, pfg = _pill_colors("ok")
            banner = pygame.Rect(px, y, pw, min(32, avail_h))
            ui.box(surf, banner, pf, pb, 8)
            ui.text(surf, "PyWin tiene todas las funciones que usa", banner.x + 12,
                    banner.y + (banner.h - f_sub.get_height()) // 2, pfg, f_sub, pw - 24)
            return

        ui.text(surf, "Funciones faltantes (%d, devolveran 0):" % len(missing), px, y, T.MUTED, f_sub, pw)
        y += 18
        box_h = footer_top - 10 - y
        if box_h < 22:
            return

        mr = pygame.Rect(px, y, pw, box_h)
        self._miss_rect = mr
        ui.box(surf, mr, T.WIN_BG, T.DIVIDER, 8)

        lh = f_mono.get_height() + 3
        rows = max(1, (mr.h - 8) // lh)
        self._miss_rows = rows
        self._clamp_detail_scroll()

        scroll_pad = 8 if len(missing) > rows else 0
        for i in range(rows):
            j = self.detail_scroll + i
            if j >= len(missing):
                break
            ui.text(surf, missing[j], mr.x + 10, mr.y + 4 + i * lh, T.TEXT, f_mono, mr.w - 20 - scroll_pad)

        if len(missing) > rows:
            track_h = max(8, mr.h - 8)
            sh = max(16, track_h * rows // len(missing))
            sy = mr.y + 4 + (track_h - sh) * self.detail_scroll // max(1, len(missing) - rows)
            pygame.draw.rect(surf, T.MUTED, (mr.right - 7, sy, 4, sh), 0, 2)

    def tick(self, now_ms):
        return False

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        self._draw_header(surf)
        self._draw_detail(surf)
        self.form.draw(surf)

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_F5:
                self.rescan()
                return True
            if ev.key == pygame.K_f and ui.ctrl(ev):
                self.search.focus = True
                self.list.focus = False
                return True
            if self.search.focus and ev.key in (pygame.K_UP, pygame.K_DOWN):
                return self.list.move_selection(-1 if ev.key == pygame.K_UP else 1)

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            if ui.inside(self._miss_rect, pos) and self.details and "error" not in self.details[1]:
                total = len(self.details[1].get("missing", ()))
                if total > self._miss_rows:
                    step = -2 if ev.button == 4 else 2
                    self.detail_scroll = max(0, min(total - self._miss_rows, self.detail_scroll + step))
                    return True

        used = self.form.event(ev, pos)

        if self.search.text != self._last_query:
            self._last_query = self.search.text
            self._apply_filter()
            used = True

        if not used and ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.entry():
                self.run_selected()
                return True

        return used


def _host(win_path):
    from pywin.process import to_host
    return to_host(win_path)


def _win(path):
    from pywin.process import to_windows
    return to_windows(path)
