# What the browser remembers: bookmarks, history and cookies, in /disk/browser.
import json
import os
from urllib.parse import urlsplit

DIR = "/disk/browser"
_bookmarks = None
_history = None
_downloads = None
_cookies = {}        # host -> {name: value}


DEFAULT_BOOKMARKS = (("Wikipedia", "https://es.wikipedia.org/"), ("YouTube", "https://www.youtube.com/"),
                     ("Google", "https://www.google.com/"), ("DuckDuckGo", "https://lite.duckduckgo.com/lite/"),
                     ("NPR texto", "https://text.npr.org/"), ("CNN Lite", "https://lite.cnn.com/"),
                     ("Ayuda", "file:///lib/browser/README.html"))


def _path(name):
    return DIR + "/" + name


def _load(name, default):
    try:
        with open(_path(name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(name, value):
    try:
        os.mkdir(DIR)
    except OSError:
        pass
    try:
        with open(_path(name), "w") as f:
            json.dump(value, f)
    except OSError:
        pass


def bookmarks():
    global _bookmarks
    if _bookmarks is None:
        _bookmarks = _load("bookmarks.json", [list(b) for b in DEFAULT_BOOKMARKS])
    return _bookmarks


def is_bookmarked(url):
    return any(u == url for _, u in bookmarks())


def remove_bookmark(url):
    b = bookmarks()
    b[:] = [x for x in b if x[1] != url]
    _save("bookmarks.json", b)


def rename_bookmark(url, title):
    for b in bookmarks():
        if b[1] == url:
            b[0] = title.strip() or b[0]
    _save("bookmarks.json", bookmarks())


def add_bookmark(title, url):
    b = bookmarks()
    if not any(u == url for _, u in b):
        b.append([title, url])
        _save("bookmarks.json", b)


def history():
    global _history
    if _history is None:
        _history = _load("history.json", [])
    return _history


def visit(title, url):
    if url.startswith("about:"):
        return
    try:
        from pyos import settings
        if not settings.get("historial_navegador"):
            return                       # Settings > Privacidad: no history
    except ImportError:
        pass
    h = history()
    h.append([title, url])
    del h[:-300]
    _save("history.json", h)


def remove_history(url):
    h = history()
    h[:] = [x for x in h if x[1] != url]
    _save("history.json", h)


def recent(n=8, query=""):
    """The last pages visited, newest first, one per address."""
    out, seen = [], set()
    q = query.lower()
    for t, u in reversed(history()):
        if u not in seen and (not q or q in u.lower() or q in t.lower()):
            seen.add(u)
            out.append((t, u))
            if len(out) >= n:
                break
    return out


def suggestions(text, n=6):
    """Bookmarks and history that match what is being typed."""
    q = text.strip().lower()
    if not q:
        return []
    out = [(t, u, True) for t, u in bookmarks() if (q in u.lower() or q in t.lower()) and not u.startswith("about:")][:n]
    seen = {u for _, u, _m in out}
    for t, u in recent(n + len(seen), q):
        if len(out) >= n:
            break
        if u not in seen:
            out.append((t, u, False))
    return out


def downloads():
    """[name, path, size, url], oldest first."""
    global _downloads
    if _downloads is None:
        _downloads = _load("downloads.json", [])
    return _downloads


def add_download(name, path, size, url):
    d = downloads()
    d[:] = [x for x in d if x[1] != path]
    d.append([name, path, size, url])
    del d[:-100]
    _save("downloads.json", d)


def remove_download(path):
    d = downloads()
    d[:] = [x for x in d if x[1] != path]
    _save("downloads.json", d)


def session():
    """The tabs open the last time: {"tabs": [url...], "active": i}."""
    return _load("session.json", {"tabs": [], "active": 0})


def save_session(urls, active):
    _save("session.json", {"tabs": urls, "active": active})


def set_cookie(url, header):
    host = urlsplit(url).hostname or ""
    pair = header.split(";")[0]
    if "=" in pair:
        k, v = pair.split("=", 1)
        _cookies.setdefault(host, {})[k.strip()] = v.strip()


def cookies_for(url):
    host = urlsplit(url).hostname or ""
    jar = {}
    for h, values in _cookies.items():
        if host == h or host.endswith("." + h.lstrip(".")):
            jar.update(values)
    return "; ".join("%s=%s" % kv for kv in jar.items())


TITLES = {"about:home": "Inicio", "about:newtab": "Nueva pesta\u00f1a", "about:bookmarks": "Marcadores",
          "about:history": "Historial", "about:downloads": "Descargas"}


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def about_page(url):
    """The same lists as a page (for the engine; the browser draws its own views)."""
    if url == "about:bookmarks":
        items = [(t, u) for t, u in bookmarks()]
    elif url == "about:history":
        items = recent(100)
    elif url == "about:downloads":
        items = [(d[0], "file://" + d[1]) for d in reversed(downloads())]
    elif url in TITLES:
        items = []
    else:
        return None
    rows = "".join('<li><a href="%s">%s</a></li>' % (_esc(u), _esc(t)) for t, u in items)
    return "<title>%s</title><h1>%s</h1><ul>%s</ul>" % (TITLES[url], TITLES[url], rows)


def clear_history():
    global _history
    _history = []
    _save("history.json", [])


def clear_cookies():
    _cookies.clear()
