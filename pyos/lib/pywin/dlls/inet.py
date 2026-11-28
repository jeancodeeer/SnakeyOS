# wininet.dll and winhttp.dll: HTTP and HTTPS for Windows programs, on
# SnakeyOS's own client (urllib.request: TCP/IP, TLS and HTTP in Python).
#
# The handles and the order of the calls are Windows' (and Wine's
# dlls/wininet, dlls/winhttp, LGPL 2.1): a session, a connection to a server,
# a request on it; sending the request fetches the answer, which the program
# then reads (InternetReadFile / WinHttpReadData) and asks about
# (HttpQueryInfo / WinHttpQueryHeaders).
from pywin import mem
from pywin.dlls import Dll
from pywin.dlls import misc

dll_wininet = misc.dll_wininet
dll_winhttp = Dll("winhttp")

FLAG_SECURE = 0x00800000                 # INTERNET_FLAG_SECURE, WINHTTP_FLAG_SECURE
QUERY_FLAG_NUMBER = 0x20000000
Q_CONTENT_TYPE, Q_CONTENT_LENGTH, Q_STATUS_CODE, Q_STATUS_TEXT, Q_RAW_HEADERS, Q_RAW_HEADERS_CRLF = 1, 5, 19, 20, 21, 22
Q_CUSTOM, Q_LOCATION = 65535, 33
ERROR_INTERNET_NAME_NOT_RESOLVED, ERROR_INTERNET_CANNOT_CONNECT = 12007, 12029
ERROR_HTTP_HEADER_NOT_FOUND, ERROR_INSUFFICIENT_BUFFER, ERROR_INVALID_HANDLE = 12150, 122, 6


class Session:
    def __init__(self, agent):
        self.agent = agent or "SnakeyOS"


class Connection:
    def __init__(self, session, host, port):
        self.session, self.host, self.port = session, host, port


class Request:
    def __init__(self, conn, verb, path, secure):
        self.conn, self.verb, self.path, self.secure = conn, (verb or "GET").upper(), path or "/", secure
        self.headers = {}
        self.url = None
        self.status = 0
        self.reason = ""
        self.answer = []                  # [(name, value)]
        self.body = b""
        self.pos = 0

    def full_url(self):
        if self.url:
            return self.url
        c = self.conn
        scheme = "https" if self.secure else "http"
        default = 443 if self.secure else 80
        port = "" if c.port in (0, default) else ":%d" % c.port
        return "%s://%s%s%s" % (scheme, c.host, port, self.path)

    def send(self, extra_headers="", body=None):
        from urllib import request as R
        for line in extra_headers.replace("\r\n", "\n").split("\n"):
            if ":" in line:
                k, _, v = line.partition(":")
                self.headers[k.strip()] = v.strip()
        session = self.conn.session if self.conn else None
        h = dict(self.headers)
        if session and "User-Agent" not in h:
            h["User-Agent"] = session.agent
        req = R.Request(self.full_url(), body, h, self.verb)
        try:
            r = R.urlopen(req, timeout=30)
            self.status = getattr(r, "status", 200)
            self.reason = getattr(r, "reason", "OK")
            self.answer = _headers(getattr(r, "headers", None))
            self.body = r.read()
        except R.HTTPError as e:
            self.status, self.reason = e.code, str(getattr(e, "msg", ""))
            self.answer = _headers(getattr(e, "hdrs", None))
            try:
                self.body = e.read()
            except Exception:
                self.body = b""
        self.pos = 0

    def header(self, name):
        low = name.lower()
        for k, v in self.answer:
            if k.lower() == low:
                return v
        return None

    def raw_headers(self):
        lines = ["HTTP/1.1 %d %s" % (self.status, self.reason)] + ["%s: %s" % kv for kv in self.answer]
        return "\r\n".join(lines) + "\r\n\r\n"

    def read(self, n):
        chunk = self.body[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk


def _headers(h):
    if h is None:
        return []
    if isinstance(h, dict):
        return list(h.items())
    if hasattr(h, "items"):
        return list(h.items())
    return list(h)


def _get(p, h, cls):
    obj = p.handles.get(h)
    return obj if isinstance(obj, cls) else None


def _text(addr, wide, length=0xFFFFFFFF):
    if not addr:
        return ""
    if wide:
        return mem.wstr(addr) if length in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF, 0) else mem.wstr(addr, length)
    return mem.cstr(addr)


def _fail(p, err):
    p.last_error = err
    return 0


def _put_answer(p, value, buf, size_ptr, wide, number):
    """A header's value into the program's buffer (as text or as a DWORD)."""
    if number:
        try:
            n = int(value)
        except (TypeError, ValueError):
            return _fail(p, ERROR_HTTP_HEADER_NOT_FOUND)
        if not buf or mem.u32(size_ptr) < 4:
            mem.put32(size_ptr, 4)
            return _fail(p, ERROR_INSUFFICIENT_BUFFER)
        mem.put32(buf, n & 0xFFFFFFFF)
        mem.put32(size_ptr, 4)
        return 1
    unit = 2 if wide else 1
    need = (len(value) + 1) * unit
    if not buf or mem.u32(size_ptr) < need:
        mem.put32(size_ptr, need)
        return _fail(p, ERROR_INSUFFICIENT_BUFFER)
    if wide:
        mem.put_wstr(buf, value)
    else:
        mem.put_cstr(buf, value)
    mem.put32(size_ptr, need - unit)
    return 1


def _query(p, req, level, buf, size_ptr, wide, custom=None):
    number = bool(level & QUERY_FLAG_NUMBER)
    what = level & 0xFFFF
    if what == Q_STATUS_CODE:
        value = str(req.status)
    elif what == Q_STATUS_TEXT:
        value = req.reason
    elif what in (Q_RAW_HEADERS_CRLF, Q_RAW_HEADERS):
        value = req.raw_headers()
        if what == Q_RAW_HEADERS:
            value = value.replace("\r\n", "\0")
    elif what == Q_CONTENT_LENGTH:
        value = req.header("Content-Length") or str(len(req.body))
    elif what == Q_CONTENT_TYPE:
        value = req.header("Content-Type")
    elif what == Q_LOCATION:
        value = req.header("Location")
    elif what == Q_CUSTOM and custom:
        value = req.header(custom)
    else:
        value = None
    if value is None:
        return _fail(p, ERROR_HTTP_HEADER_NOT_FOUND)
    return _put_answer(p, value, buf, size_ptr, wide, number)


# ---- wininet ----

def _open(p, agent):
    return p.new_handle(Session(agent))


@dll_wininet(5)
def InternetOpenW(p, agent, access, proxy, bypass, flags):
    return _open(p, _text(agent, True))


@dll_wininet(5)
def InternetOpenA(p, agent, access, proxy, bypass, flags):
    return _open(p, _text(agent, False))


def _connect(p, session, server, port, wide):
    s = _get(p, session, Session)
    if s is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    return p.new_handle(Connection(s, _text(server, wide), port))


@dll_wininet(8)
def InternetConnectW(p, session, server, port, user, password, service, flags, ctx):
    return _connect(p, session, server, port, True)


@dll_wininet(8)
def InternetConnectA(p, session, server, port, user, password, service, flags, ctx):
    return _connect(p, session, server, port, False)


def _open_request(p, conn, verb, obj, flags, wide):
    c = _get(p, conn, Connection)
    if c is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    secure = bool(flags & FLAG_SECURE) or c.port == 443
    return p.new_handle(Request(c, _text(verb, wide) or "GET", _text(obj, wide) or "/", secure))


@dll_wininet(8)
def HttpOpenRequestW(p, conn, verb, obj, version, referrer, accept, flags, ctx):
    return _open_request(p, conn, verb, obj, flags, True)


@dll_wininet(8)
def HttpOpenRequestA(p, conn, verb, obj, version, referrer, accept, flags, ctx):
    return _open_request(p, conn, verb, obj, flags, False)


def _add_headers(p, req, headers, length, wide):
    r = _get(p, req, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    for line in _text(headers, wide, length).replace("\r\n", "\n").split("\n"):
        if ":" in line:
            k, _, v = line.partition(":")
            r.headers[k.strip()] = v.strip()
    return 1


@dll_wininet(4)
def HttpAddRequestHeadersW(p, req, headers, length, modifiers):
    return _add_headers(p, req, headers, length, True)


@dll_wininet(4)
def HttpAddRequestHeadersA(p, req, headers, length, modifiers):
    return _add_headers(p, req, headers, length, False)


def _send(p, req, headers, hlen, optional, olen, wide):
    r = _get(p, req, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    body = bytes(mem.read(optional, olen)) if optional and olen else None
    try:
        r.send(_text(headers, wide, hlen) if headers else "", body)
    except OSError as e:
        text = str(e).lower()
        return _fail(p, ERROR_INTERNET_NAME_NOT_RESOLVED if "resolve" in text or "name" in text
                     else ERROR_INTERNET_CANNOT_CONNECT)
    return 1


@dll_wininet(5)
def HttpSendRequestW(p, req, headers, hlen, optional, olen):
    return _send(p, req, headers, hlen, optional, olen, True)


@dll_wininet(5)
def HttpSendRequestA(p, req, headers, hlen, optional, olen):
    return _send(p, req, headers, hlen, optional, olen, False)


def _open_url(p, session, url, headers, hlen, wide):
    s = _get(p, session, Session)
    if s is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    r = Request(Connection(s, "", 0), "GET", "/", False)
    r.url = _text(url, wide)
    try:
        r.send(_text(headers, wide, hlen) if headers else "")
    except OSError:
        return _fail(p, ERROR_INTERNET_CANNOT_CONNECT)
    return p.new_handle(r)


@dll_wininet(6)
def InternetOpenUrlW(p, session, url, headers, hlen, flags, ctx):
    return _open_url(p, session, url, headers, hlen, True)


@dll_wininet(6)
def InternetOpenUrlA(p, session, url, headers, hlen, flags, ctx):
    return _open_url(p, session, url, headers, hlen, False)


@dll_wininet(4)
def InternetReadFile(p, h, buf, n, read_ptr):
    r = _get(p, h, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    chunk = r.read(n)
    mem.write(buf, chunk)
    mem.put32(read_ptr, len(chunk))
    return 1


@dll_wininet(4)
def InternetQueryDataAvailable(p, h, avail, flags, ctx):
    r = _get(p, h, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    if avail:
        mem.put32(avail, len(r.body) - r.pos)
    return 1


@dll_wininet(5)
def HttpQueryInfoW(p, req, level, buf, size_ptr, index):
    r = _get(p, req, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    custom = mem.wstr(buf) if (level & 0xFFFF) == Q_CUSTOM and buf else None
    return _query(p, r, level, buf, size_ptr, True, custom)


@dll_wininet(5)
def HttpQueryInfoA(p, req, level, buf, size_ptr, index):
    r = _get(p, req, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    custom = mem.cstr(buf) if (level & 0xFFFF) == Q_CUSTOM and buf else None
    return _query(p, r, level, buf, size_ptr, False, custom)


@dll_wininet(1)
def InternetCloseHandle(p, h):
    return 1 if p.handles.pop(h, None) is not None else _fail(p, ERROR_INVALID_HANDLE)


@dll_wininet(4)
def InternetSetOptionW(p, h, option, buf, length):
    return 1


dll_wininet.alias("InternetSetOptionA", "InternetSetOptionW")


@dll_wininet(4)
def InternetQueryOptionW(p, h, option, buf, length_ptr):
    return _fail(p, 12018)                            # ERROR_INTERNET_INCORRECT_HANDLE_TYPE


dll_wininet.alias("InternetQueryOptionA", "InternetQueryOptionW")


@dll_wininet(2)
def InternetGetConnectedState(p, flags, reserved):
    try:
        from kernel import net
        up = net.nic is not None and bool(net.ip)
    except Exception:
        up = False
    if flags:
        mem.put32(flags, 0x02 if up else 0x20)       # INTERNET_CONNECTION_LAN / OFFLINE
    return 1 if up else 0


@dll_wininet(3)
def InternetCheckConnectionW(p, url, flags, reserved):
    return InternetGetConnectedState(p, 0, 0)


dll_wininet.alias("InternetCheckConnectionA", "InternetCheckConnectionW")


@dll_wininet(1)
def InternetAttemptConnect(p, reserved):
    return 0


# ---- winhttp ----

@dll_winhttp(5)
def WinHttpOpen(p, agent, access, proxy, bypass, flags):
    return _open(p, _text(agent, True))


@dll_winhttp(4)
def WinHttpConnect(p, session, server, port, reserved):
    return _connect(p, session, server, port, True)


@dll_winhttp(7)
def WinHttpOpenRequest(p, conn, verb, obj, version, referrer, accept, flags):
    return _open_request(p, conn, verb, obj, flags, True)


@dll_winhttp(4)
def WinHttpAddRequestHeaders(p, req, headers, length, modifiers):
    return _add_headers(p, req, headers, length, True)


@dll_winhttp(7)
def WinHttpSendRequest(p, req, headers, hlen, optional, olen, total, ctx):
    return _send(p, req, headers, hlen, optional, olen, True)


@dll_winhttp(2)
def WinHttpReceiveResponse(p, req, reserved):
    return 1 if _get(p, req, Request) is not None else _fail(p, ERROR_INVALID_HANDLE)


@dll_winhttp(6)
def WinHttpQueryHeaders(p, req, level, name, buf, size_ptr, index):
    r = _get(p, req, Request)
    if r is None:
        return _fail(p, ERROR_INVALID_HANDLE)
    return _query(p, r, level, buf, size_ptr, True, mem.wstr(name) if name else None)


@dll_winhttp(2)
def WinHttpQueryDataAvailable(p, req, avail):
    return InternetQueryDataAvailable(p, req, avail, 0, 0)


@dll_winhttp(4)
def WinHttpReadData(p, req, buf, n, read_ptr):
    return InternetReadFile(p, req, buf, n, read_ptr)


@dll_winhttp(1)
def WinHttpCloseHandle(p, h):
    return InternetCloseHandle(p, h)


@dll_winhttp(4)
def WinHttpSetOption(p, h, option, buf, length):
    return 1


@dll_winhttp(5)
def WinHttpSetTimeouts(p, h, resolve, connect, send, receive):
    return 1


@dll_winhttp(0)
def WinHttpCheckPlatform(p):
    return 1


@dll_winhttp(4)
def WinHttpCrackUrl(p, url, length, flags, parts):
    return misc.InternetCrackUrlW(p, url, length, flags, parts)
