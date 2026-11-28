# ws2_32.dll (and the old wsock32.dll): Windows sockets on SnakeyOS's own
# TCP/IP (the `socket` module, /lib/kernel/net.py).
#
# As Wine's dlls/ws2_32/socket.c does on a host's sockets (LGPL 2.1, see
# THIRD_PARTY.md): Windows' structures (WSADATA, sockaddr_in, addrinfo,
# hostent, fd_set, timeval) are read and written in the program's memory, and
# errors become WSA error numbers the program reads with WSAGetLastError().
import struct
import socket as _socket
from pywin import mem
from pywin.dlls import Dll

dll = Dll("ws2_32")

INVALID_SOCKET = 0xFFFFFFFFFFFFFFFF
SOCKET_ERROR = 0xFFFFFFFF
AF_UNSPEC, AF_INET, AF_INET6 = 0, 2, 23
SOCK_STREAM, SOCK_DGRAM = 1, 2
FIONBIO, FIONREAD = 0x8004667E, 0x4004667F
SOL_SOCKET, SO_ERROR, SO_TYPE, SO_RCVBUF, SO_SNDBUF = 0xFFFF, 0x1007, 0x1008, 0x1002, 0x1001
WSAEINTR, WSAEBADF, WSAEFAULT, WSAEINVAL = 10004, 10009, 10014, 10022
WSAEWOULDBLOCK, WSAEINPROGRESS, WSAENOTSOCK, WSAEAFNOSUPPORT = 10035, 10036, 10038, 10047
WSAEADDRINUSE, WSAENETDOWN, WSAECONNRESET, WSAEISCONN, WSAENOTCONN = 10048, 10050, 10054, 10056, 10057
WSAETIMEDOUT, WSAECONNREFUSED, WSANOTINITIALISED, WSAHOST_NOT_FOUND = 10060, 10061, 10093, 11001
EAI_NONAME = 11001
ERRNO_TO_WSA = {11: WSAEWOULDBLOCK, 98: WSAEADDRINUSE, 104: WSAECONNRESET, 107: WSAENOTCONN,
                110: WSAETIMEDOUT, 111: WSAECONNREFUSED, 113: WSAETIMEDOUT, 101: WSAENETDOWN}


class Sock:
    """A Windows SOCKET: the SnakeyOS socket and what Windows remembers about it."""

    def __init__(self, family, kind, proto):
        self.s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM if kind == SOCK_DGRAM else _socket.SOCK_STREAM)
        self.kind = kind
        self.blocking = True
        self.error = 0
        self.timeout = None

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def _state(p):
    return p.state.setdefault("ws2", {"started": 0, "error": 0})


def _fail(p, err):
    _state(p)["error"] = err
    p.last_error = err
    return SOCKET_ERROR


def _sock(p, h):
    s = p.handles.get(h)
    return s if isinstance(s, Sock) else None


def _os_error(p, e):
    code = e.args[0] if e.args and isinstance(e.args[0], int) else 0
    if isinstance(e, _socket.timeout):
        code = 110
    return _fail(p, ERRNO_TO_WSA.get(code, WSAECONNREFUSED if code == 0 else WSAENETDOWN))


# ---- starting ----

@dll(2)
def WSAStartup(p, version, data):
    st = _state(p)
    st["started"] += 1
    if data:
        mem.zero(data, 408)
        mem.put16(data, 0x0202)                      # wVersion 2.2
        mem.put16(data + 2, 0x0202)                  # wHighVersion
        mem.put16(data + 4, 0)                       # iMaxSockets (unused in 2.x)
        mem.put16(data + 6, 0)
        mem.put_cstr(data + 16, "WinSock 2.0 (SnakeyOS)")
        mem.put_cstr(data + 16 + 257, "Running")
    return 0


@dll(0)
def WSACleanup(p):
    st = _state(p)
    if not st["started"]:
        return _fail(p, WSANOTINITIALISED)
    st["started"] -= 1
    return 0


@dll(0)
def WSAGetLastError(p):
    return _state(p)["error"]


@dll(1)
def WSASetLastError(p, err):
    _state(p)["error"] = err


# ---- byte order and addresses ----

@dll(1)
def htons(p, v):
    v &= 0xFFFF
    return ((v & 0xFF) << 8) | (v >> 8)


dll.alias("ntohs", "htons")


@dll(1)
def htonl(p, v):
    v &= 0xFFFFFFFF
    return struct.unpack("<I", struct.pack(">I", v))[0]


dll.alias("ntohl", "htonl")


def _ip_text(raw4):
    return ".".join(str(b) for b in raw4)


def _ip_bytes(text):
    parts = text.split(".")
    if len(parts) != 4:
        raise ValueError(text)
    return bytes(int(x) & 255 for x in parts)


@dll(1)
def inet_addr(p, text):
    try:
        return struct.unpack("<I", _ip_bytes(mem.cstr(text)))[0]
    except (ValueError, TypeError):
        return 0xFFFFFFFF                            # INADDR_NONE


@dll(1)
def inet_ntoa(p, addr):
    st = _state(p)
    buf = st.get("ntoa")
    if buf is None:
        buf = st["ntoa"] = p.heap.alloc(16)
    mem.put_cstr(buf, _ip_text(struct.pack("<I", addr & 0xFFFFFFFF)))
    return buf


@dll(3)
def inet_pton(p, family, text, out):
    try:
        mem.write(out, _ip_bytes(mem.cstr(text)))
        return 1
    except (ValueError, TypeError):
        return 0


@dll(4)
def inet_ntop(p, family, addr, buf, size):
    text = _ip_text(mem.read(addr, 4))
    if size <= len(text):
        _fail(p, WSAEINVAL)
        return 0
    mem.put_cstr(buf, text)
    return buf


def _read_sockaddr(addr, size):
    family = mem.u16(addr)
    if family != AF_INET:
        raise ValueError("only IPv4 addresses")
    port = struct.unpack(">H", mem.read(addr + 2, 2))[0]
    return _ip_text(mem.read(addr + 4, 4)), port


def _write_sockaddr(addr, size_ptr, host, port):
    if not addr:
        return
    data = struct.pack("<H", AF_INET) + struct.pack(">H", port) + _ip_bytes(host) + bytes(8)
    room = mem.i32(size_ptr) if size_ptr else 16
    mem.write(addr, data[:max(0, room)])
    if size_ptr:
        mem.put32(size_ptr, 16)


# ---- sockets ----

@dll(3)
def socket(p, family, kind, proto):
    if not _state(p)["started"]:
        _fail(p, WSANOTINITIALISED)
        return INVALID_SOCKET
    if family not in (AF_INET, AF_UNSPEC) or kind not in (SOCK_STREAM, SOCK_DGRAM):
        _fail(p, WSAEAFNOSUPPORT)
        return INVALID_SOCKET
    return p.new_handle(Sock(family, kind, proto))


@dll(6)
def WSASocketW(p, family, kind, proto, info, group, flags):
    return socket(p, family, kind, proto)


dll.alias("WSASocketA", "WSASocketW")


@dll(1)
def closesocket(p, h):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    s.close()
    p.handles.pop(h, None)
    return 0


@dll(3)
def connect(p, h, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        host, port = _read_sockaddr(addr, size)
        s.s.connect((host, port))
        return 0
    except ValueError:
        return _fail(p, WSAEAFNOSUPPORT)
    except OSError as e:
        return _os_error(p, e)


@dll(3)
def bind(p, h, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        s.s.bind(_read_sockaddr(addr, size))
        return 0
    except ValueError:
        return _fail(p, WSAEAFNOSUPPORT)
    except OSError as e:
        return _os_error(p, e)


@dll(2)
def listen(p, h, backlog):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        s.s.listen(max(1, backlog))
        return 0
    except OSError as e:
        return _os_error(p, e)


@dll(3)
def accept(p, h, addr, size):
    s = _sock(p, h)
    if s is None:
        _fail(p, WSAENOTSOCK)
        return INVALID_SOCKET
    if not s.blocking and not _readable(s):
        _fail(p, WSAEWOULDBLOCK)
        return INVALID_SOCKET
    try:
        conn, peer = s.s.accept()
    except OSError as e:
        _os_error(p, e)
        return INVALID_SOCKET
    new = Sock(AF_INET, SOCK_STREAM, 0)
    new.s = conn
    _write_sockaddr(addr, size, peer[0], peer[1])
    return p.new_handle(new)


@dll(4)
def send(p, h, buf, n, flags):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        return s.s.send(bytes(mem.read(buf, n))) if n else 0
    except OSError as e:
        return _os_error(p, e)


@dll(4)
def recv(p, h, buf, n, flags):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    if not s.blocking and not _readable(s):
        return _fail(p, WSAEWOULDBLOCK)
    try:
        data = s.s.recv(n)
    except OSError as e:
        return _os_error(p, e)
    mem.write(buf, data)
    return len(data)


@dll(6)
def sendto(p, h, buf, n, flags, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        if addr:
            return s.s.sendto(bytes(mem.read(buf, n)), _read_sockaddr(addr, size))
        return s.s.send(bytes(mem.read(buf, n)))
    except ValueError:
        return _fail(p, WSAEAFNOSUPPORT)
    except OSError as e:
        return _os_error(p, e)


@dll(6)
def recvfrom(p, h, buf, n, flags, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    if not s.blocking and not _readable(s):
        return _fail(p, WSAEWOULDBLOCK)
    try:
        data, peer = s.s.recvfrom(n)
    except OSError as e:
        return _os_error(p, e)
    mem.write(buf, data)
    if peer:
        host = peer[0] if isinstance(peer[0], str) else _ip_text(struct.pack(">I", peer[0]))
        _write_sockaddr(addr, size, host, peer[1])
    return len(data)


@dll(2)
def shutdown(p, h, how):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        s.s.shutdown(how)
    except OSError:
        pass
    return 0


@dll(3)
def ioctlsocket(p, h, cmd, arg):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    cmd &= 0xFFFFFFFF
    if cmd == FIONBIO:
        s.blocking = mem.u32(arg) == 0
        s.s.setblocking(s.blocking)
        return 0
    if cmd == FIONREAD:
        mem.put32(arg, _pending(s))
        return 0
    return _fail(p, WSAEINVAL)


@dll(5)
def setsockopt(p, h, level, name, value, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    if level == SOL_SOCKET and name == 0x1006 and value and size >= 4:      # SO_RCVTIMEO (ms)
        ms = mem.u32(value)
        s.s.settimeout(ms / 1000.0 if ms else None)
    return 0


@dll(5)
def getsockopt(p, h, level, name, value, size_ptr):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    v = 0
    if level == SOL_SOCKET:
        v = {SO_ERROR: s.error, SO_TYPE: s.kind, SO_RCVBUF: 65536, SO_SNDBUF: 65536}.get(name, 0)
    if value:
        mem.put32(value, v)
    if size_ptr:
        mem.put32(size_ptr, 4)
    return 0


@dll(3)
def getsockname(p, h, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    try:
        host, port = s.s.getsockname()
    except (OSError, AttributeError):
        host, port = "0.0.0.0", 0
    _write_sockaddr(addr, size, host, port)
    return 0


@dll(3)
def getpeername(p, h, addr, size):
    s = _sock(p, h)
    if s is None:
        return _fail(p, WSAENOTSOCK)
    peer = s.s.getpeername()
    if not peer:
        return _fail(p, WSAENOTCONN)
    _write_sockaddr(addr, size, peer[0], peer[1])
    return 0


# ---- waiting: select ----

def _pending(s):
    sk = s.s
    c = getattr(sk, "_conn", None)
    if c is not None:
        return len(c.rx)
    u = getattr(sk, "_udp", None)
    if u is not None and u.queue:
        return len(u.queue[0][0])
    return 0


def _readable(s):
    from kernel import net
    net.poll()
    sk = s.s
    c = getattr(sk, "_conn", None)
    if c is not None:
        return bool(c.rx) or bool(getattr(c, "fin_received", False)) or bool(getattr(c, "error", 0))
    lst = getattr(sk, "_listener", None)
    if lst is not None:
        return bool(lst.ready)
    u = getattr(sk, "_udp", None)
    return bool(u is not None and u.queue)


def _writable(s):
    sk = s.s
    return getattr(sk, "_conn", None) is not None or getattr(sk, "_udp", None) is not None


def _fd_list(addr):
    if not addr:
        return []
    n = mem.u32(addr)
    return [mem.u64(addr + 8 + 8 * i) for i in range(min(n, 64))]


def _fd_write(addr, handles):
    if not addr:
        return
    mem.put32(addr, len(handles))
    for i, h in enumerate(handles):
        mem.put64(addr + 8 + 8 * i, h)


@dll(5)
def select(p, nfds, rd, wr, ex, tv):
    import time
    reads, writes, errs = _fd_list(rd), _fd_list(wr), _fd_list(ex)
    for h in reads + writes + errs:
        if _sock(p, h) is None:
            return _fail(p, WSAENOTSOCK)
    wait_ms = None
    if tv:
        wait_ms = mem.i32(tv) * 1000 + mem.i32(tv + 4) // 1000
    start = time.ticks_ms()
    while True:
        r = [h for h in reads if _readable(_sock(p, h))]
        w = [h for h in writes if _writable(_sock(p, h))]
        if r or w or (wait_ms is not None and time.ticks_diff(time.ticks_ms(), start) >= wait_ms):
            break
        time.sleep_ms(5)
    _fd_write(rd, r)
    _fd_write(wr, w)
    _fd_write(ex, [])
    return len(r) + len(w)


@dll(2)
def __WSAFDIsSet(p, h, fds):
    return 1 if h in _fd_list(fds) else 0


@dll(3)
def WSAPoll(p, fds, n, timeout):
    import time
    start = time.ticks_ms()
    while True:
        ready = 0
        for i in range(n):
            at = fds + 16 * i                         # WSAPOLLFD: SOCKET, short events, short revents
            s = _sock(p, mem.u64(at))
            events = mem.u16(at + 8)
            rev = 0
            if s is None:
                rev = 0x0004                          # POLLNVAL
            else:
                if events & 0x0100 and _readable(s):  # POLLRDNORM
                    rev |= 0x0100
                if events & 0x0010 and _writable(s):  # POLLWRNORM
                    rev |= 0x0010
            mem.put16(at + 10, rev)
            if rev:
                ready += 1
        if ready or timeout == 0 or (timeout < 0x80000000 and time.ticks_diff(time.ticks_ms(), start) >= timeout):
            return ready
        time.sleep_ms(5)


# ---- names ----

def _resolve(name):
    try:
        _ip_bytes(name)
        return name
    except ValueError:
        return _socket.gethostbyname(name)


@dll(1)
def gethostbyname(p, name):
    try:
        ip = _resolve(mem.cstr(name))
    except OSError:
        _fail(p, WSAHOST_NOT_FOUND)
        return 0
    st = _state(p)
    block = st.get("hostent")
    if block is None:
        block = st["hostent"] = p.heap.alloc(32 + 8 + 16 + 4 + 256)
    name_at, list_at, addr_at, text_at = block + 32, block + 40, block + 56, block + 60
    mem.put_cstr(text_at, mem.cstr(name)[:250])
    mem.write(addr_at, _ip_bytes(ip))
    mem.put64(list_at, addr_at)
    mem.put64(list_at + 8, 0)
    mem.put64(name_at, 0)
    mem.put64(block, text_at)                         # h_name
    mem.put64(block + 8, name_at)                     # h_aliases: an empty list
    mem.put16(block + 16, AF_INET)
    mem.put16(block + 18, 4)
    mem.put64(block + 24, list_at)                    # h_addr_list
    return block


@dll(2)
def gethostname(p, buf, size):
    name = _socket.gethostname()
    if size <= len(name):
        return _fail(p, WSAEFAULT)
    mem.put_cstr(buf, name)
    return 0


def _addrinfo(p, node, service, hints, out, wide):
    read = mem.wstr if wide else mem.cstr
    host = read(node) if node else "127.0.0.1"
    port = 0
    if service:
        sv = read(service)
        port = {"http": 80, "https": 443, "ftp": 21}.get(sv.lower(), 0) or (int(sv) if sv.isdigit() else 0)
    kind = SOCK_STREAM
    if hints:
        if mem.i32(hints + 4) not in (AF_UNSPEC, AF_INET):
            return 10047                              # WSAEAFNOSUPPORT
        kind = mem.i32(hints + 8) or SOCK_STREAM
    try:
        ip = _resolve(host)
    except OSError:
        return EAI_NONAME
    block = p.heap.alloc(48 + 16)
    mem.zero(block, 64)
    mem.put32(block + 4, AF_INET)
    mem.put32(block + 8, kind)
    mem.put32(block + 12, 6 if kind == SOCK_STREAM else 17)
    mem.put64(block + 16, 16)
    mem.put64(block + 32, block + 48)                 # ai_addr
    mem.write(block + 48, struct.pack("<H", AF_INET) + struct.pack(">H", port) + _ip_bytes(ip) + bytes(8))
    mem.put64(out, block)
    return 0


@dll(4)
def getaddrinfo(p, node, service, hints, out):
    return _addrinfo(p, node, service, hints, out, False)


@dll(4)
def GetAddrInfoW(p, node, service, hints, out):
    return _addrinfo(p, node, service, hints, out, True)


@dll(1)
def freeaddrinfo(p, info):
    while info:
        nxt = mem.u64(info + 40)
        p.heap.free(info)
        info = nxt


dll.alias("FreeAddrInfoW", "freeaddrinfo")


@dll(8)
def WSAIoctl(p, h, code, inbuf, inlen, outbuf, outlen, returned, overlapped):
    return _fail(p, WSAEINVAL)
