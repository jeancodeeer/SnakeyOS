# urlmon.dll: downloading a URL to a file (what installers and updaters use),
# media types and URL checks. Downloads go through urllib.request (HTTP and
# HTTPS); the file is written through the program's own path rules
# (Process.host_path), so a program cannot write outside where it may.
from pywin import mem
from pywin.dlls import Dll

dll_urlmon = Dll("urlmon")

S_OK, E_NOTIMPL, E_INVALIDARG = 0, 0x80004001, 0x80070057
E_ACCESSDENIED = 0x80070005
INET_E_DOWNLOAD_FAILURE = 0x800C0008
ERROR_INSUFFICIENT_BUFFER = 0x8007007A
CLASS_E_CLASSNOTAVAILABLE = 0x80040111

MEDIA = ((".jpg", "image/jpeg"), (".jpeg", "image/jpeg"), (".png", "image/png"), (".gif", "image/gif"),
         (".css", "text/css"), (".js", "application/javascript"), (".pdf", "application/pdf"),
         (".xml", "text/xml"), (".zip", "application/x-zip-compressed"), (".exe", "application/x-msdownload"),
         (".txt", "text/plain"))


def _text(addr, wide):
    return (mem.wstr(addr) if wide else mem.cstr(addr)) if addr else ""


def _download(p, url, host_file):
    import urllib.request
    r = urllib.request.urlopen(url)
    try:
        with open(host_file, "wb") as f:
            while True:
                chunk = r.read(16384)
                if not chunk:
                    break
                f.write(chunk)
    finally:
        try:
            r.close()
        except Exception:
            pass


def _to_file(p, url_addr, file_addr, wide):
    url, path = _text(url_addr, wide), _text(file_addr, wide)
    if not url or not path:
        return E_INVALIDARG
    try:
        host = p.host_path(path, write=True)
    except OSError:
        return E_ACCESSDENIED
    try:
        _download(p, url, host)
    except Exception as e:
        p.warn("URLDownloadToFile %s: %s" % (url, e))
        return INET_E_DOWNLOAD_FAILURE
    return S_OK


@dll_urlmon(5)
def URLDownloadToFileW(p, caller, url, path, reserved, callback):
    return _to_file(p, url, path, True)


@dll_urlmon(5)
def URLDownloadToFileA(p, caller, url, path, reserved, callback):
    return _to_file(p, url, path, False)


def _to_cache(p, url_addr, out, size, wide):
    url = _text(url_addr, wide)
    if not url or not out:
        return E_INVALIDARG
    name = url.split("?")[0].rstrip("/").split("/")[-1] or "descarga"
    from pywin import winpaths
    folder = winpaths.expand("%TEMP%")
    win_path = folder.rstrip("\\") + "\\" + name
    if len(win_path) + 1 > size:
        return ERROR_INSUFFICIENT_BUFFER
    try:
        host = p.host_path(win_path, write=True)
        _download(p, url, host)
    except OSError:
        return E_ACCESSDENIED
    except Exception as e:
        p.warn("URLDownloadToCacheFile %s: %s" % (url, e))
        return INET_E_DOWNLOAD_FAILURE
    if wide:
        mem.put_wstr(out, win_path)
    else:
        mem.put_cstr(out, win_path)
    return S_OK


@dll_urlmon(6)
def URLDownloadToCacheFileW(p, caller, url, out, size, reserved, callback):
    return _to_cache(p, url, out, size, True)


@dll_urlmon(6)
def URLDownloadToCacheFileA(p, caller, url, out, size, reserved, callback):
    return _to_cache(p, url, out, size, False)


@dll_urlmon(5)
def URLOpenBlockingStreamW(p, caller, url, out, reserved, callback):
    if out:
        mem.put64(out, 0)
    return E_NOTIMPL                    # IStream objects: not yet


@dll_urlmon(5)
def URLOpenBlockingStreamA(p, caller, url, out, reserved, callback):
    return URLOpenBlockingStreamW(p, caller, url, out, reserved, callback)


@dll_urlmon(8)
def FindMimeFromData(p, ctx, url, data, size, proposed, flags, out, reserved):
    kind = "application/octet-stream"
    if data and size >= 4:
        head = mem.read(data, min(size, 8))
        for magic, k in ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"), (b"GIF8", "image/gif"),
                         (b"%PDF", "application/pdf"), (b"PK\x03\x04", "application/x-zip-compressed"),
                         (b"MZ", "application/x-msdownload")):
            if head.startswith(magic):
                kind = k
                break
    elif url:
        low = mem.wstr(url).lower().split("?")[0]
        for ext, k in MEDIA:
            if low.endswith(ext):
                kind = k
                break
    if not out:
        return E_INVALIDARG
    buf = p.heap.alloc(2 * (len(kind) + 1))
    mem.put_wstr(buf, kind)
    mem.put64(out, buf)
    return S_OK


@dll_urlmon(3)
def IsValidURL(p, ctx, url, reserved):
    text = mem.wstr(url) if url else ""
    return S_OK if "://" in text or text.startswith(("mailto:", "file:")) else 1     # S_FALSE


@dll_urlmon(3)
def CoInternetSetFeatureEnabled(p, feature, flags, enable):
    return S_OK


@dll_urlmon(2)
def CoInternetIsFeatureEnabled(p, feature, flags):
    return 1                           # S_FALSE: the feature is off


@dll_urlmon(3)
def CoInternetGetSession(p, mode, out, reserved):
    if out:
        mem.put64(out, 0)
    return E_NOTIMPL


@dll_urlmon(3)
def CreateURLMoniker(p, context, url, out):
    if out:
        mem.put64(out, 0)
    return E_NOTIMPL


@dll_urlmon(4)
def RegisterBindStatusCallback(p, ctx, callback, previous, reserved):
    if previous:
        mem.put64(previous, 0)
    return S_OK


@dll_urlmon(2)
def RevokeBindStatusCallback(p, ctx, callback):
    return S_OK


@dll_urlmon(3)
def ObtainUserAgentString(p, option, out, size):
    agent = b"Mozilla/5.0 (Windows NT 10.0; Win64; x64) PyWin SnakeyOS"
    if not out or not size:
        return E_INVALIDARG
    if mem.u32(size) < len(agent) + 1:
        mem.put32(size, len(agent) + 1)
        return 0x8007000E              # E_OUTOFMEMORY, as Windows answers
    mem.write(out, agent + b"\0")
    mem.put32(size, len(agent) + 1)
    return S_OK
