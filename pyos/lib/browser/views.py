# The browser's own screens, drawn with the desktop's widgets so they follow
# the theme: new tab page, bookmarks, history, downloads, error page, the
# address suggestions and the page information panel.
#
# Every function draws and registers what can be clicked in b.hits:
# (rect, fn, menu), menu being a list for wm.context_menu or None.
import os
import pygame
from desktop import theme as T, ui
from browser import store

NATIVE = ("about:home", "about:newtab", "about:bookmarks", "about:history", "about:downloads")

_COLOURS = ((52, 120, 246), (226, 62, 62), (42, 168, 92), (238, 130, 32), (134, 84, 232), (22, 156, 168),
            (228, 72, 142), (92, 98, 114))


def hit(b, surf, rect, fn, menu=None, radius=9):
    """A clickable area: registered, and tinted under the mouse."""
    r = pygame.Rect(rect)
    hot = r.collidepoint(b.mouse) and not b.overlay_open()
    if hot:
        ui.box(surf, r, T.SELECT, None, radius)
    b.hits.append((r, fn, menu))
    return hot


def link_menu(b, url, extra=()):
    from desktop import clipboard
    items = [("Abrir", lambda: b.open_url(url)),
             ("Abrir en pestaña nueva", lambda: b.new_tab(url)),
             ("Copiar dirección", lambda: clipboard.set(url))]
    if extra:
        items += [None] + list(extra)
    return items


def size_text(n):
    if n < 1024:
        return "%d B" % n
    if n < 1024 * 1024:
        return "%d KB" % ((n + 512) // 1024)
    return "%.1f MB" % (n / 1048576)


def icon(surf, x, y, title, url, size=40):
    """A letter on a colour that depends on the site: there are no site icons."""
    host = url.split("://", 1)[-1].split("/")[0]
    col = _COLOURS[sum(ord(c) for c in (host or title)) % len(_COLOURS)]
    pygame.draw.rect(surf, col, (x, y, size, size), 0, size // 4)
    f = ui.font(size // 2, bold=True)
    letter = (title.strip() or host or "?")[0].upper()
    ui.text(surf, letter, x + size // 2, y + (size - f.get_height()) // 2, (255, 255, 255), f, center=True)


def _magnifier(surf, x, y, col):
    pygame.draw.circle(surf, col, (x, y), 6, 2)
    pygame.draw.line(surf, col, (x + 4, y + 4), (x + 8, y + 8), 2)


def search_box(b, surf, rect, field, placeholder):
    r = pygame.Rect(rect)
    ui.box(surf, r, T.FIELD, T.ACCENT if field.focus else T.FIELD_BORDER, r.h // 2)
    _magnifier(surf, r.x + 20, r.centery - 1, T.MUTED)
    f = ui.font(15 if r.h >= 44 else 13)
    y = r.y + (r.h - f.get_height()) // 2
    x, inner = r.x + 40, r.w - 56
    if field.text:
        before = ui.width(field.text[:field.cursor], f)
        shift = max(0, before - inner)
        img = ui.render(field.text, T.TEXT, f)
        surf.blit(img, (x, y), (shift, 0, inner, img.get_height()))
        cx = x + before - shift
    else:
        ui.text(surf, placeholder, x + 3, y, T.MUTED, f, inner)
        cx = x
    if field.focus:
        pygame.draw.line(surf, T.ACCENT, (cx, y + 1), (cx, y + f.get_height() - 2), 2)


def _heading(surf, s, x, y, size=13):
    ui.text(surf, s, x, y, T.MUTED, ui.font(size, bold=True))


def new_tab(b, surf, area, scroll):
    ax, ay, aw, ah = area
    w = min(720, aw - 48)
    x = ax + (aw - w) // 2
    y = ay - scroll + max(24, min(72, ah // 10))
    title = ui.font(30, bold=True)
    ui.text(surf, "SnakeyOS", ax + aw // 2, y, T.ACCENT, title, center=True)
    y += title.get_height() + 18
    box = pygame.Rect(x + 30, y, w - 60, 48)
    search_box(b, surf, box, b.hero, "Buscar en la web o escribir una dirección")
    b.hits.append((box, b.focus_hero, None))
    b.hero_rect = box
    y += 72
    if b.old_session:
        r = pygame.Rect(x + (w - 340) // 2, y, 340, 34)
        ui.box(surf, r, T.BUTTON, T.FIELD_BORDER, 17)
        hit(b, surf, r, b.restore_session, None, 17)
        n = len(b.old_session)
        ui.text(surf, "Restaurar la sesión anterior (%d %s)" % (n, "pestaña" if n == 1 else "pestañas"),
                r.centerx, r.y + 9, T.TEXT, None, r.w - 20, center=True)
        y += 52
    _heading(surf, "Marcadores", x, y)
    y += 28
    marks = [m for m in store.bookmarks() if not m[1].startswith("about:")]
    cols = max(2, w // 120)
    tw = w // cols
    for i, (name, url) in enumerate(marks[:cols * 3]):
        r = pygame.Rect(x + (i % cols) * tw + 4, y + (i // cols) * 96, tw - 8, 90)
        hit(b, surf, r, lambda u=url: b.open_url(u),
            link_menu(b, url, (("Quitar de marcadores", lambda u=url: b.unbookmark(u)),)), 12)
        icon(surf, r.centerx - 22, r.y + 10, name, url, 44)
        ui.text(surf, name, r.centerx, r.y + 63, T.TEXT, None, r.w - 8, center=True)
    if marks:
        y += ((min(len(marks), cols * 3) - 1) // cols + 1) * 96 + 16
    else:
        ui.text(surf, "Todavía no hay marcadores. Pulsa la estrella en cualquier página.", x, y, T.MUTED)
        y += 36
    recent = store.recent(6)
    if recent:
        _heading(surf, "Visitado recientemente", x, y)
        y += 26
        for name, url in recent:
            r = pygame.Rect(x, y, w, 38)
            hit(b, surf, r, lambda u=url: b.open_url(u), link_menu(b, url))
            icon(surf, x + 8, y + 6, name, url, 26)
            half = (w - 60) // 2
            ui.text(surf, name, x + 46, y + 11, T.TEXT, None, half)
            ui.text(surf, url, x + 56 + half, y + 11, T.MUTED, ui.font(12), half - 8)
            y += 40
    return y + scroll - ay + 24


def _button(b, surf, x, y, label, fn, w=None):
    w = w or ui.width(label) + 26
    r = pygame.Rect(x, y, w, 30)
    ui.box(surf, r, T.BUTTON, T.FIELD_BORDER, 8)
    hit(b, surf, r, fn, None, 8)
    ui.text(surf, label, r.centerx, r.y + (30 - ui.FONT().get_height()) // 2, T.TEXT, None, w - 8, center=True)
    return w


def _rows(b, surf, area, scroll, y, rows, empty):
    """rows: (title, detail, address, open_fn, menu, [(button label, fn)])."""
    ax, ay, aw, ah = area
    w = min(860, aw - 40)
    x = ax + (aw - w) // 2
    if not rows:
        ui.text(surf, empty, ax + aw // 2, y + 30, T.MUTED, ui.font(14), w, center=True)
        return y + 80
    for title, detail, url, fn, menu, buttons in rows:
        if y + 52 > ay and y < ay + ah:
            r = pygame.Rect(x, y, w, 50)
            hit(b, surf, r, fn, menu)
            icon(surf, x + 8, y + 9, title, url, 32)
            right = x + w - 8
            for label, act in reversed(buttons):
                bw = ui.width(label) + 22
                right -= bw
                _button(b, surf, right, y + 10, label, act, bw)
                right -= 8
            ui.text(surf, title, x + 52, y + 7, T.TEXT, ui.font(13, bold=True), right - x - 60)
            ui.text(surf, detail, x + 52, y + 27, T.MUTED, ui.font(12), right - x - 60)
            pygame.draw.line(surf, T.DIVIDER, (x + 52, y + 51), (x + w, y + 51))
        y += 54
    return y


def listing(b, surf, area, scroll, url):
    ax, ay, aw, ah = area
    w = min(860, aw - 40)
    x = ax + (aw - w) // 2
    y = ay - scroll + 22
    name = store.TITLES[url]
    f = ui.font(24, bold=True)
    ui.text(surf, name, x, y, T.TEXT, f)
    q = b.filter.text.lower()
    if url == "about:history" and store.history():
        label = "Borrar historial"
        bw = ui.width(label) + 26
        _button(b, surf, x + w - bw, y + 2, label, b.ask_clear_history, bw)
    elif url == "about:downloads":
        label = "Abrir la carpeta"
        bw = ui.width(label) + 26
        _button(b, surf, x + w - bw, y + 2, label, b.open_downloads_folder, bw)
    y += f.get_height() + 14
    if url != "about:downloads":
        box = pygame.Rect(x, y, w, 36)
        search_box(b, surf, box, b.filter, "Buscar en " + name.lower())
        b.hits.append((box, b.focus_filter, None))
        y += 50
    rows = []
    if url == "about:bookmarks":
        for t, u in store.bookmarks():
            if q in t.lower() or q in u.lower():
                rows.append((t, u, u, lambda u=u: b.open_url(u), link_menu(b, u),
                             [("Renombrar", lambda t=t, u=u: b.rename_bookmark(t, u)),
                              ("Quitar", lambda u=u: b.unbookmark(u))]))
        empty = "No hay marcadores que coincidan." if q else "Todavía no hay marcadores."
    elif url == "about:history":
        for t, u in store.recent(100, q):
            rows.append((t, u, u, lambda u=u: b.open_url(u), link_menu(b, u),
                         [("Quitar", lambda u=u: b.forget(u))]))
        empty = "Nada coincide." if q else "El historial está vacío."
    else:
        for d in reversed(store.downloads()):
            fname, path, size, src = d
            try:
                os.stat(path)
                detail = "%s  ·  %s" % (size_text(size), path)
                there = True
            except OSError:
                detail = "El archivo ya no existe  ·  " + path
                there = False
            buttons = [("Abrir", lambda p=path: b.open_file(p))] if there else []
            buttons.append(("Quitar de la lista", lambda p=path: b.forget_download(p)))
            rows.append((fname, detail, src, lambda p=path, t=there: t and b.open_file(p), None, buttons))
        empty = "Todavía no has descargado nada. Los archivos se guardan en /disk/Descargas."
    y = _rows(b, surf, area, scroll, y, rows, empty)
    return y + scroll - ay + 20


def explain(error):
    """(title, what happened, what to try) for a network error."""
    e = (error or "").lower()
    if "certificate" in e:
        return ("La conexión no es segura",
                "El certificado del sitio no se pudo verificar, así que SnakeyOS no envió ni recibió nada.",
                "Comprueba la dirección y que la fecha del sistema sea correcta.")
    if "getaddrinfo" in e or "-2" in e and "name" in e or "gaierror" in e or "no address" in e or "-202" in e:
        return ("No se encontró el sitio", "No existe ningún servidor con ese nombre, o no hay conexión a Internet.",
                "Revisa la dirección y la red en Configuración.")
    if "timed out" in e or "timeout" in e or "110" in e:
        return ("El sitio tarda demasiado", "El servidor no respondió a tiempo.", "Vuelve a intentarlo en unos segundos.")
    if "refused" in e or "111" in e or "104" in e or "reset" in e:
        return ("No se pudo conectar", "El servidor rechazó o cortó la conexión.",
                "Puede que el sitio esté caído o que la dirección o el puerto no sean correctos.")
    return ("No se pudo cargar la página", "Hubo un problema de red.",
            "Revisa la conexión en Configuración y vuelve a intentarlo.")


def error_page(b, surf, area, url, error):
    ax, ay, aw, ah = area
    w = min(560, aw - 48)
    x = ax + (aw - w) // 2
    y = ay + max(30, ah // 7)
    title, what, hint = explain(error)
    cx, cy = x + 26, y + 26
    pygame.draw.circle(surf, T.RED, (cx, cy), 24, 3)
    pygame.draw.line(surf, T.RED, (cx, cy - 12), (cx, cy + 4), 4)
    pygame.draw.circle(surf, T.RED, (cx, cy + 13), 3)
    y += 68
    f = ui.font(22, bold=True)
    ui.text(surf, title, x, y, T.TEXT, f, w)
    y += f.get_height() + 12
    for para, col in ((what, T.TEXT), (hint, T.MUTED), (url, T.MUTED)):
        for line in ui.wrap(para, w, ui.font(14))[:3]:
            ui.text(surf, line, x, y, col, ui.font(14), w)
            y += 22
        y += 8
    y += 6
    bw = _button(b, surf, x, y, "Reintentar", b.reload)
    _button(b, surf, x + bw + 10, y, "Ir al inicio", b.home)
    y += 48
    for line in ui.wrap("Detalle: " + (error or ""), w, ui.font(11))[:3]:
        ui.text(surf, line, x, y, T.MUTED, ui.font(11), w)
        y += 16


def page_info(b, surf, x, y, page):
    """The panel under the lock: what kind of connection this page came over."""
    url = page.url if page else ""
    tls = page.tls if page else None
    rows = []
    if url.startswith("https://") and tls and tls.get("verified") and not page.net_error:
        head, col = "Conexión segura", T.GREEN
        cert = tls.get("cert") or {}
        def cn(key):
            try:
                return cert[key][0][0][1]
            except (KeyError, IndexError, TypeError):
                return ""
        rows = [("Certificado", "Verificado"), ("Emitido para", cn("subject")), ("Emitido por", cn("issuer")),
                ("Válido hasta", str(cert.get("notAfter", ""))), ("Protocolo", tls.get("version", "")),
                ("Cifrado", tls.get("cipher", ""))]
    elif url.startswith("https://"):
        head, col = "Sin conexión verificada", T.RED
        rows = [("Certificado", "No se pudo verificar" if page and page.net_error else "Sin datos todavía")]
    elif url.startswith("http://"):
        head, col = "Conexión no segura", T.RED
        rows = [("", "Lo que envíes puede leerse por el camino."), ("", "No escribas contraseñas aquí.")]
    else:
        head, col = "Página de este equipo", T.ACCENT
        rows = [("", "No viene de Internet.")]
    w = 380
    r = pygame.Rect(x, y, w, 48 + 24 * len(rows) + 8)
    ui.box(surf, r, T.WIN_BG, T.FIELD_BORDER, 12)
    pygame.draw.circle(surf, col, (r.x + 22, r.y + 24), 6)
    ui.text(surf, head, r.x + 36, r.y + 15, T.TEXT, ui.font(14, bold=True), w - 48)
    yy = r.y + 48
    for k, v in rows:
        if k:
            ui.text(surf, k, r.x + 16, yy, T.MUTED, ui.font(12))
        ui.text(surf, v, r.x + (112 if k else 16), yy, T.TEXT, ui.font(12), w - (128 if k else 32))
        yy += 24
    return r


def suggestions(b, surf, anchor, items, selected):
    """Under the address bar or the new tab's box: items are (title, url, kind)."""
    rects = []
    r = pygame.Rect(anchor.x, anchor.bottom + 4, anchor.w, len(items) * 34 + 10)
    ui.box(surf, r, T.WIN_BG, T.FIELD_BORDER, 12)
    y = r.y + 5
    for i, (title, url, kind) in enumerate(items):
        row = pygame.Rect(r.x + 5, y, r.w - 10, 34)
        if i == selected or (selected < 0 and row.collidepoint(b.mouse)):
            ui.box(surf, row, T.SELECT, None, 8)
        if kind == "search":
            _magnifier(surf, row.x + 15, row.y + 16, T.MUTED)
        elif kind == "mark":
            ui.text(surf, "\u2605", row.x + 10, row.y + 9, T.ACCENT)
        else:
            pygame.draw.circle(surf, T.MUTED, (row.x + 16, row.y + 17), 6, 1)
            pygame.draw.line(surf, T.MUTED, (row.x + 16, row.y + 17), (row.x + 16, row.y + 13))
        half = (row.w - 40) * 55 // 100
        ui.text(surf, title, row.x + 34, row.y + 9, T.TEXT, None, half)
        ui.text(surf, url, row.x + 44 + half, row.y + 9, T.MUTED, ui.font(12), row.w - half - 52)
        rects.append(row)
        y += 34
    return r, rects
