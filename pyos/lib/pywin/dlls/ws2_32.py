"""
Windows Socket 2 (ws2_32.dll) implementation for PyWin.
Maps to pyfs/lib/socket.py which uses the kernel's TCP/IP stack.
"""

from pywin import mem
from pywin.dlls import Dll

dll_ws2_32 = Dll("ws2_32")

# Winsock error codes
WSAEINVAL = 10022
WSAENOTSOCK = 10038
WSAEINPROGRESS = 10036
WSAEWOULDBLOCK = 10035
WSAEALREADY = 10037
WSAENOTCONN = 10057
WSAECONNRESET = 10054
WSAETIMEDOUT = 10060
WSAECONNREFUSED = 10061
WSAEHOSTUNREACH = 10065
WSAEAFNOSUPPORT = 10047
WSAEPROTOTYPE = 10041
WSAHOST_NOT_FOUND = 11001

# Socket types
SOCK_STREAM = 1
SOCK_DGRAM = 2
SOCK_RAW = 3

# Address families
AF_INET = 2
AF_INET6 = 23
AF_UNSPEC = 0

# Protocols
IPPROTO_TCP = 6
IPPROTO_UDP = 17
IPPROTO_IP = 0

# Shutdown flags
SD_RECEIVE = 0
SD_SEND = 1
SD_BOTH = 2

# ioctlsocket commands
FIONBIO = 0x8004667E
FIONREAD = 0x4004667F
SIOCATMARK = 0x40046680

# Poll events
POLLIN = 0x0001
POLLOUT = 0x0004
POLLERR = 0x0008
POLLHUP = 0x0010
POLLNVAL = 0x0020

# WSAStartup version
MAKEWORD = lambda lo, hi: (hi << 8) | lo
WSA_VERSION = MAKEWORD(2, 2)


class WSAData:
    """WSAData structure for WSAStartup"""

    def __init__(self):
        self.wVersion = WSA_VERSION
        self.wHighVersion = WSA_VERSION
        self.szDescription = "PyWin Winsock 2.2"
        self.szSystemStatus = "Running"
        self.iMaxSockets = 0
        self.iMaxUdpDg = 65535
        self.lpVendorInfo = 0


@dll_ws2_32(2)
def WSAStartup(p, version, data_ptr):
    """Initialize Winsock"""
    # We only support version 2.2
    if version != WSA_VERSION:
        return WSAEINVAL

    # Fill in WSAData structure
    wsa = WSAData()
    # wVersion (2 bytes) + wHighVersion (2 bytes) + szDescription (257 bytes) +
    # szSystemStatus (129 bytes) + iMaxSockets (2) + iMaxUdpDg (2) + lpVendorInfo (8)
    # Total: ~400 bytes
    mem.put16(data_ptr + 0, wsa.wVersion)
    mem.put16(data_ptr + 2, wsa.wHighVersion)
    # szDescription at offset 4
    mem.put_wstr(data_ptr + 4, wsa.szDescription)
    # szSystemStatus at offset 4+257*2=518
    mem.put_wstr(data_ptr + 518, wsa.szSystemStatus)
    mem.put16(data_ptr + 518 + 129 * 2, wsa.iMaxSockets)
    mem.put16(data_ptr + 518 + 129 * 2 + 2, wsa.iMaxUdpDg)
    mem.put64(data_ptr + 518 + 129 * 2 + 4, wsa.lpVendorInfo)
    return 0


@dll_ws2_32(0)
def WSACleanup(p):
    """Cleanup Winsock"""
    return 0


# Handle management
_socket_handles = {}  # handle -> socket object
_next_socket_handle = 0x1000


def _new_socket_handle(sock):
    global _next_socket_handle
    h = _next_socket_handle
    _next_socket_handle += 4
    _socket_handles[h] = sock
    return h


def _get_socket(p, handle):
    if handle not in _socket_handles:
        p.last_error = WSAENOTSOCK
        return None
    return _socket_handles[handle]


def _free_socket_handle(handle):
    _socket_handles.pop(handle, None)


# Socket address structures
def _write_sockaddr_in(ptr, family, port, addr):
    """Write sockaddr_in structure"""
    # struct sockaddr_in {
    #     short sin_family;
    #     u_short sin_port;
    #     struct in_addr sin_addr;
    #     char sin_zero[8];
    # }
    mem.put16(ptr + 0, family)
    mem.put16(ptr + 2, port)  # network byte order
    mem.put32(ptr + 4, addr)  # network byte order
    # sin_zero at offset 8, 8 bytes


def _read_sockaddr_in(ptr):
    """Read sockaddr_in structure, return (family, port, addr)"""
    family = mem.u16(ptr + 0)
    port = mem.u16(ptr + 2)
    addr = mem.u32(ptr + 4)
    return family, port, addr


@dll_ws2_32(3)
def socket(p, af, type, protocol):
    """Create a socket"""
    import socket as py_socket

    # Map address family
    if af == AF_INET:
        fam = py_socket.AF_INET
    else:
        p.last_error = WSAEAFNOSUPPORT
        return 0xFFFFFFFF  # INVALID_SOCKET

    # Map socket type
    if type == SOCK_STREAM:
        typ = py_socket.SOCK_STREAM
    elif type == SOCK_DGRAM:
        typ = py_socket.SOCK_DGRAM
    else:
        p.last_error = WSAEPROTOTYPE
        return 0xFFFFFFFF

    try:
        s = py_socket.socket(fam, typ, protocol)
        h = _new_socket_handle(s)
        return h
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAEINVAL
        return 0xFFFFFFFF


@dll_ws2_32(1)
def closesocket(p, s):
    """Close a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1  # SOCKET_ERROR
    try:
        sock.close()
    except OSError:
        pass
    _free_socket_handle(s)
    return 0


@dll_ws2_32(3)
def connect(p, s, name, namelen):
    """Connect to a remote address"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    family, port, addr = _read_sockaddr_in(name)
    try:
        # Convert addr from network byte order
        import socket as py_socket

        host = py_socket.inet_ntoa(addr.to_bytes(4, "big"))
        sock.connect((host, port))
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNREFUSED
        return -1


@dll_ws2_32(3)
def bind(p, s, name, namelen):
    """Bind a socket to a local address"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    family, port, addr = _read_sockaddr_in(name)
    try:
        import socket as py_socket

        host = py_socket.inet_ntoa(addr.to_bytes(4, "big")) if addr != 0 else "0.0.0.0"
        sock.bind((host, port))
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAEINVAL
        return -1


@dll_ws2_32(2)
def listen(p, s, backlog):
    """Listen for connections"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1
    try:
        sock.listen(backlog)
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAEINVAL
        return -1


@dll_ws2_32(3)
def accept(p, s, addr, addrlen):
    """Accept a connection"""
    sock = _get_socket(p, s)
    if sock is None:
        return 0xFFFFFFFF

    try:
        conn, peer = sock.accept()
        h = _new_socket_handle(conn)
        if addr:
            family, port, addr_val = _read_sockaddr_in(addr)
            import socket as py_socket

            peer_addr = py_socket.inet_aton(peer[0])
            _write_sockaddr_in(addr, family, peer[1], int.from_bytes(peer_addr, "big"))
            if addrlen:
                mem.put32(addrlen, 16)  # sizeof(sockaddr_in)
        return h
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNRESET
        return 0xFFFFFFFF


@dll_ws2_32(4)
def send(p, s, buf, length, flags):
    """Send data on a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    data = mem.read(buf, length)
    try:
        sent = sock.send(data)
        return sent
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNRESET
        return -1


@dll_ws2_32(4)
def recv(p, s, buf, length, flags):
    """Receive data from a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    try:
        data = sock.recv(length)
        if data:
            mem.write(buf, data)
        return len(data)
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNRESET
        return -1


@dll_ws2_32(6)
def sendto(p, s, buf, length, flags, to, tolen):
    """Send data to a specific address (UDP)"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    data = mem.read(buf, length)
    family, port, addr = _read_sockaddr_in(to)
    import socket as py_socket

    host = py_socket.inet_ntoa(addr.to_bytes(4, "big"))
    try:
        sent = sock.sendto(data, (host, port))
        return sent
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNRESET
        return -1


@dll_ws2_32(6)
def recvfrom(p, s, buf, length, flags, from_, fromlen):
    """Receive data from a specific address (UDP)"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    try:
        data, peer = sock.recvfrom(length)
        if data:
            mem.write(buf, data)
        if from_:
            family, port, addr_val = _read_sockaddr_in(from_)
            import socket as py_socket

            peer_addr = py_socket.inet_aton(peer[0])
            _write_sockaddr_in(from_, family, peer[1], int.from_bytes(peer_addr, "big"))
            if fromlen:
                mem.put32(fromlen, 16)
        return len(data)
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAECONNRESET
        return -1


@dll_ws2_32(2)
def shutdown(p, s, how):
    """Shutdown a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    try:
        # Map how: 0=SD_RECEIVE, 1=SD_SEND, 2=SD_BOTH
        sock.shutdown(how)
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAEINVAL
        return -1


@dll_ws2_32(3)
def getsockname(p, s, name, namelen):
    """Get local address of a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    try:
        host, port = sock.getsockname()
        import socket as py_socket

        addr = int.from_bytes(py_socket.inet_aton(host), "big")
        _write_sockaddr_in(name, AF_INET, port, addr)
        if namelen:
            mem.put32(namelen, 16)
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAEINVAL
        return -1


@dll_ws2_32(3)
def getpeername(p, s, name, namelen):
    """Get remote address of a socket"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    try:
        host, port = sock.getpeername()
        import socket as py_socket

        addr = int.from_bytes(py_socket.inet_aton(host), "big")
        _write_sockaddr_in(name, AF_INET, port, addr)
        if namelen:
            mem.put32(namelen, 16)
        return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAENOTCONN
        return -1


@dll_ws2_32(3)
def ioctlsocket(p, s, cmd, argp):
    """Control socket I/O mode"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    if cmd == FIONBIO:
        # Non-blocking mode
        val = mem.u32(argp)
        sock.setblocking(val == 0)
        return 0
    elif cmd == FIONREAD:
        # Bytes available to read
        # We can't easily implement this without polling
        mem.put32(argp, 0)
        return 0

    p.last_error = WSAEINVAL
    return -1


@dll_ws2_32(5)
def setsockopt(p, s, level, optname, optval, optlen):
    """Set socket options"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1

    # Common options: SO_REUSEADDR, SO_KEEPALIVE, TCP_NODELAY
    # For now, just succeed silently
    return 0


@dll_ws2_32(5)
def getsockopt(p, s, level, optname, optval, optlen):
    """Get socket options"""
    sock = _get_socket(p, s)
    if sock is None:
        return -1
    return 0


# Name resolution
@dll_ws2_32(1)
def gethostbyname(p, name):
    """Get host by name"""
    try:
        host = mem.cstr(name)
        import socket as py_socket

        addr = py_socket.gethostbyname(host)
        import socket

        return int.from_bytes(socket.inet_aton(addr), "big")
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAHOST_NOT_FOUND
        return 0


@dll_ws2_32(2)
def gethostname(p, name, namelen):
    """Get local host name"""
    import socket as py_socket

    hn = py_socket.gethostname()
    mem.put_cstr(name, hn)
    if namelen:
        mem.put32(namelen, len(hn) + 1)
    return 0


# Select
class FD_SET:
    def __init__(self, ptr):
        self.ptr = ptr
        self.count = mem.u32(ptr)
        self.fds = [mem.u64(ptr + 4 + i * 8) for i in range(self.count)]

    def write_back(self):
        pass  # Not needed for our implementation


@dll_ws2_32(5)
def select(p, nfds, readfds, writefds, exceptfds, timeout):
    """Wait for socket events"""
    # Simplified: just check if any socket has data
    # In a real implementation, this would use poll/epoll
    import time

    if timeout:
        # timeout is a timeval struct
        tv_sec = mem.u32(timeout + 0)
        tv_usec = mem.u32(timeout + 4)
        deadline = time.ticks_ms() + tv_sec * 1000 + tv_usec // 1000
    else:
        deadline = None

    # For now, just sleep a bit and return 0 (no events)
    # A real implementation would check actual socket state
    if deadline:
        while time.ticks_ms() < deadline:
            time.sleep_ms(10)
    else:
        time.sleep_ms(100)

    return 0


# WSAAsyncSelect, WSAEventSelect - not implemented
@dll_ws2_32(4)
def WSAAsyncSelect(p, s, hWnd, wMsg, lEvent):
    return 0


@dll_ws2_32(3)
def WSAEventSelect(p, s, hEvent, lNetworkEvents):
    return 0


# getaddrinfo / freeaddrinfo
@dll_ws2_32(4)
def getaddrinfo(p, nodename, servname, hints, res):
    """Get address info"""
    # Simplified: just return one IPv4 address
    host = mem.cstr(nodename) if nodename else "localhost"
    port = mem.cstr(servname) if servname else "0"

    try:
        import socket as py_socket

        addrs = py_socket.getaddrinfo(
            host, int(port), py_socket.AF_INET, py_socket.SOCK_STREAM
        )
        if addrs:
            # Allocate addrinfo structure
            # struct addrinfo {
            #     int ai_flags;
            #     int ai_family;
            #     int ai_socktype;
            #     int ai_protocol;
            #     size_t ai_addrlen;
            #     char *ai_canonname;
            #     struct sockaddr *ai_addr;
            #     struct addrinfo *ai_next;
            # }
            ai = addrs[0]
            ai_ptr = p.heap.alloc(48)  # sizeof(addrinfo)
            mem.put32(ai_ptr + 0, 0)  # ai_flags
            mem.put32(ai_ptr + 4, AF_INET)  # ai_family
            mem.put32(ai_ptr + 8, SOCK_STREAM)  # ai_socktype
            mem.put32(ai_ptr + 12, IPPROTO_TCP)  # ai_protocol
            mem.put32(ai_ptr + 16, 16)  # ai_addrlen
            mem.put64(ai_ptr + 24, 0)  # ai_canonname
            # Allocate sockaddr_in
            sa_ptr = p.heap.alloc(16)
            _write_sockaddr_in(
                sa_ptr,
                AF_INET,
                ai[4][1],
                int.from_bytes(py_socket.inet_aton(ai[4][0]), "big"),
            )
            mem.put64(ai_ptr + 32, sa_ptr)  # ai_addr
            mem.put64(ai_ptr + 40, 0)  # ai_next
            mem.put64(res, ai_ptr)
            return 0
    except OSError as e:
        p.last_error = e.winerror if hasattr(e, "winerror") else WSAHOST_NOT_FOUND

    return -1


@dll_ws2_32(1)
def freeaddrinfo(p, ai):
    """Free addrinfo"""
    return 0


# Error handling
@dll_ws2_32(0)
def WSAGetLastError(p):
    """Get last Winsock error"""
    return p.last_error


@dll_ws2_32(1)
def WSASetLastError(p, error):
    """Set last Winsock error"""
    p.last_error = error
    return 0


# inet_ntoa / inet_addr
@dll_ws2_32(1)
def inet_ntoa(p, addr):
    """Convert network address to string"""
    import socket as py_socket

    return p.heap.alloc(py_socket.inet_ntoa(addr.to_bytes(4, "big")).encode() + b"\0")


@dll_ws2_32(1)
def inet_addr(p, cp):
    """Convert string to network address"""
    import socket as py_socket

    s = mem.cstr(cp)
    try:
        return int.from_bytes(py_socket.inet_aton(s), "big")
    except OSError:
        return 0xFFFFFFFF  # INADDR_NONE


# htons / htonl / ntohs / ntohl
@dll_ws2_32(1)
def htons(p, hostshort):
    return ((hostshort & 0xFF) << 8) | ((hostshort >> 8) & 0xFF)


@dll_ws2_32(1)
def htonl(p, hostlong):
    return (
        ((hostlong & 0xFF) << 24)
        | ((hostlong & 0xFF00) << 8)
        | ((hostlong >> 8) & 0xFF00)
        | ((hostlong >> 24) & 0xFF)
    )


@dll_ws2_32(1)
def ntohs(p, netshort):
    return htons(p, netshort)


@dll_ws2_32(1)
def ntohl(p, netlong):
    return htonl(p, netlong)
