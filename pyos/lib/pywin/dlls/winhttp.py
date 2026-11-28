"""
WinHTTP (winhttp.dll) implementation for PyWin.
Maps to pyfs/lib/http/client.py for HTTP operations.
"""

from pywin import mem
from pywin.dlls import Dll

dll_winhttp = Dll("winhttp")

# WinHTTP constants
WINHTTP_ACCESS_TYPE_DEFAULT_PROXY = 0
WINHTTP_ACCESS_TYPE_NO_PROXY = 1
WINHTTP_ACCESS_TYPE_NAMED_PROXY = 3
WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY = 4

WINHTTP_FLAG_SECURE = 0x00800000
WINHTTP_FLAG_ESCAPE_PERCENT = 0x00000004
WINHTTP_FLAG_ESCAPE_DISABLE = 0x00000008
WINHTTP_FLAG_ESCAPE_DISABLE_QUERY = 0x00000010

WINHTTP_NO_REFERER = 0
WINHTTP_DEFAULT_ACCEPT_TYPES = 0

WINHTTP_QUERY_CONTENT_LENGTH = 5
WINHTTP_QUERY_CONTENT_TYPE = 1
WINHTTP_QUERY_STATUS_CODE = 19
WINHTTP_QUERY_STATUS_TEXT = 20
WINHTTP_QUERY_RAW_HEADERS_CRLF = 22

WINHTTP_HEADER_NAME_BY_INDEX = 0
WINHTTP_NO_OUTPUT_BUFFER = 0

WINHTTP_CALLBACK_STATUS_RESOLVING_NAME = 0x00000001
WINHTTP_CALLBACK_STATUS_NAME_RESOLVED = 0x00000002
WINHTTP_CALLBACK_STATUS_CONNECTING_TO_SERVER = 0x00000004
WINHTTP_CALLBACK_STATUS_CONNECTED_TO_SERVER = 0x00000008
WINHTTP_CALLBACK_STATUS_SENDING_REQUEST = 0x00000010
WINHTTP_CALLBACK_STATUS_REQUEST_SENT = 0x00000020
WINHTTP_CALLBACK_STATUS_RECEIVING_RESPONSE = 0x00000040
WINHTTP_CALLBACK_STATUS_RESPONSE_RECEIVED = 0x00000080
WINHTTP_CALLBACK_STATUS_CLOSING_CONNECTION = 0x00000100
WINHTTP_CALLBACK_STATUS_CONNECTION_CLOSED = 0x00000200
WINHTTP_CALLBACK_STATUS_HANDLE_CREATED = 0x00000400
WINHTTP_CALLBACK_STATUS_HANDLE_CLOSING = 0x00000800
WINHTTP_CALLBACK_STATUS_DETECTING_PROXY = 0x00001000
WINHTTP_CALLBACK_STATUS_REDIRECT = 0x00004000
WINHTTP_CALLBACK_STATUS_INTERMEDIATE_RESPONSE = 0x00008000
WINHTTP_CALLBACK_STATUS_SECURE_FAILURE = 0x00010000
WINHTTP_CALLBACK_STATUS_SENDREQUEST_COMPLETE = 0x00020000
WINHTTP_CALLBACK_STATUS_HEADERS_AVAILABLE = 0x00040000
WINHTTP_CALLBACK_STATUS_DATA_AVAILABLE = 0x00080000
WINHTTP_CALLBACK_STATUS_READ_COMPLETE = 0x00100000
WINHTTP_CALLBACK_STATUS_WRITE_COMPLETE = 0x00200000
WINHTTP_CALLBACK_STATUS_REQUEST_ERROR = 0x00400000

WINHTTP_ERROR_BASE = 12000

# Handle management
_winhttp_handles = {}
_next_handle = 0x2000


def _new_handle(obj):
    global _next_handle
    h = _next_handle
    _next_handle += 4
    _winhttp_handles[h] = obj
    return h


def _get_handle(p, handle):
    if handle not in _winhttp_handles:
        p.last_error = 12006  # ERROR_INTERNET_INVALID_HANDLE
        return None
    return _winhttp_handles[handle]


def _free_handle(handle):
    _winhttp_handles.pop(handle, None)


@dll_winhttp(5)
def WinHttpOpen(
    p, pwszUserAgent, dwAccessType, pwszProxyName, pwszProxyBypass, dwFlags
):
    """Create a WinHTTP session"""
    # We ignore most parameters and just create a session handle
    session = {
        "user_agent": mem.wstr(pwszUserAgent) if pwszUserAgent else "PyWin/1.0",
        "access_type": dwAccessType,
    }
    return _new_handle(session)


@dll_winhttp(1)
def WinHttpCloseHandle(p, hInternet):
    """Close a WinHTTP handle"""
    handle = _get_handle(p, hInternet)
    if handle is None:
        return 0
    _free_handle(hInternet)
    return 1


@dll_winhttp(4)
def WinHttpConnect(p, hSession, pswzServerName, nServerPort, dwReserved):
    """Connect to a server"""
    session = _get_handle(p, hSession)
    if session is None:
        return 0

    host = mem.wstr(pswzServerName)
    connection = {
        "session": hSession,
        "host": host,
        "port": nServerPort,
    }
    return _new_handle(connection)


@dll_winhttp(6)
def WinHttpOpenRequest(
    p, hConnect, pwszVerb, pwszObjectName, pwszVersion, pwszReferer, dwFlags
):
    """Open an HTTP request"""
    conn = _get_handle(p, hConnect)
    if conn is None:
        return 0

    request = {
        "connection": hConnect,
        "method": mem.wstr(pwszVerb) if pwszVerb else "GET",
        "path": mem.wstr(pwszObjectName) if pwszObjectName else "/",
        "version": mem.wstr(pwszVersion) if pwszVersion else "HTTP/1.1",
        "flags": dwFlags,
        "headers": {},
        "secure": bool(dwFlags & WINHTTP_FLAG_SECURE),
    }
    return _new_handle(request)


@dll_winhttp(5)
def WinHttpAddRequestHeaders(
    p, hRequest, pwszHeaders, dwHeadersLength, dwModifiers, dwFlags
):
    """Add headers to a request"""
    request = _get_handle(p, hRequest)
    if request is None:
        return 0

    headers_text = mem.wstr(pwszHeaders) if dwHeadersLength else mem.wstr(pwszHeaders)
    # Parse headers (format: "Header: value\r\nHeader2: value2\r\n")
    for line in headers_text.split("\r\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            request["headers"][k.strip()] = v.strip()
    return 1


@dll_winhttp(7)
def WinHttpSendRequest(
    p,
    hRequest,
    pwszHeaders,
    dwHeadersLength,
    lpOptional,
    dwOptionalLength,
    dwTotalLength,
    dwContext,
):
    """Send an HTTP request"""
    request = _get_handle(p, hRequest)
    if request is None:
        return 0

    conn = _get_handle(p, request["connection"])
    if conn is None:
        return 0

    # Build the full URL
    scheme = "https" if request["secure"] else "http"
    url = f"{scheme}://{conn['host']}:{conn['port']}{request['path']}"

    # For now, we just store the request info and succeed
    # Actual HTTP is done in WinHttpReceiveResponse
    request["url"] = url
    request["body"] = None
    return 1


@dll_winhttp(2)
def WinHttpReceiveResponse(p, hRequest, lpReserved):
    """Receive the HTTP response"""
    request = _get_handle(p, hRequest)
    if request is None:
        return 0

    # Make the actual HTTP request using pyfs/lib/http/client.py
    import sys

    sys.path.insert(0, "/lib")
    try:
        import http.client as http_client

        response = http_client.urlopen(
            request["url"], method=request["method"], headers=request["headers"]
        )
        request["response"] = response
        request["status_code"] = response.status
        request["response_headers"] = dict(response.getheaders())
        return 1
    except Exception as e:
        p.last_error = 12002  # ERROR_INTERNET_TIMEOUT
        return 0


@dll_winhttp(6)
def WinHttpQueryHeaders(
    p, hRequest, dwInfoLevel, pwszName, lpBuffer, lpdwBufferLength, lpdwIndex
):
    """Query response headers"""
    request = _get_handle(p, hRequest)
    if request is None or "response_headers" not in request:
        return 0

    headers = request["response_headers"]

    if dwInfoLevel == WINHTTP_QUERY_CONTENT_LENGTH:
        val = headers.get("Content-Length", "0")
    elif dwInfoLevel == WINHTTP_QUERY_CONTENT_TYPE:
        val = headers.get("Content-Type", "")
    elif dwInfoLevel == WINHTTP_QUERY_STATUS_CODE:
        val = str(request.get("status_code", 200))
    elif dwInfoLevel == WINHTTP_QUERY_STATUS_TEXT:
        val = "OK"
    elif dwInfoLevel == WINHTTP_QUERY_RAW_HEADERS_CRLF:
        val = "\r\n".join(f"{k}: {v}" for k, v in headers.items())
    else:
        return 0

    # Copy to buffer if provided
    if lpBuffer and lpdwBufferLength:
        needed = (len(val) + 1) * 2  # wide chars
        if mem.u32(lpdwBufferLength) >= needed:
            mem.put_wstr(lpBuffer, val)
            mem.put32(lpdwBufferLength, len(val))
        else:
            mem.put32(lpdwBufferLength, needed)
            p.last_error = 122  # ERROR_INSUFFICIENT_BUFFER
            return 0
    elif lpdwBufferLength:
        needed = (len(val) + 1) * 2
        mem.put32(lpdwBufferLength, needed)
        p.last_error = 122
        return 0

    return 1


@dll_winhttp(4)
def WinHttpReadData(
    p, hRequest, lpBuffer, dwNumberOfBytesToRead, lpdwNumberOfBytesRead
):
    """Read response data"""
    request = _get_handle(p, hRequest)
    if request is None or "response" not in request:
        return 0

    response = request["response"]
    try:
        data = response.read(dwNumberOfBytesToRead)
        if data:
            mem.write(lpBuffer, data)
        if lpdwNumberOfBytesRead:
            mem.put32(lpdwNumberOfBytesRead, len(data))
        return 1
    except Exception:
        return 0


@dll_winhttp(3)
def WinHttpQueryDataAvailable(p, hRequest, lpdwNumberOfBytesAvailable, dwReserved):
    """Query how much data is available"""
    request = _get_handle(p, hRequest)
    if request is None or "response" not in request:
        return 0
    # We can't easily know, return 0
    if lpdwNumberOfBytesAvailable:
        mem.put32(lpdwNumberOfBytesAvailable, 0)
    return 1


@dll_winhttp(4)
def WinHttpSetStatusCallback(
    p, hInternet, lpfnInternetCallback, dwNotificationFlags, dwReserved
):
    """Set status callback - not implemented"""
    return 0


# AutoProxy
@dll_winhttp(4)
def WinHttpGetProxyForUrl(p, hSession, pwszUrl, pAutoProxyOptions, pProxyInfo):
    """Get proxy for URL - not implemented"""
    return 0


# Timeouts
@dll_winhttp(5)
def WinHttpSetTimeouts(
    p, hRequest, nResolveTimeout, nConnectTimeout, nSendTimeout, nReceiveTimeout
):
    """Set timeouts"""
    return 1


# Option handling
@dll_winhttp(4)
def WinHttpSetOption(p, hInternet, dwOption, lpBuffer, dwBufferLength):
    """Set WinHTTP option"""
    return 1


@dll_winhttp(4)
def WinHttpQueryOption(p, hInternet, dwOption, lpBuffer, lpdwBufferLength):
    """Query WinHTTP option"""
    return 1


# CrackUrl (complement to wininet)
@dll_winhttp(4)
def WinHttpCrackUrl(p, pwszUrl, dwUrlLength, dwFlags, lpUrlComponents):
    """Crack a URL into components"""
    text = mem.wstr(pwszUrl) if not dwUrlLength else mem.wstr(pwszUrl, dwUrlLength)

    # Parse URL
    scheme, _, rest = text.partition("://")
    if not rest:
        rest = text  # no scheme
        scheme = "http"

    host, slash, path = rest.partition("/")
    path = slash + path
    extra = ""
    for mark in ("?", "#"):
        if mark in path:
            path, _, tail = path.partition(mark)
            extra = mark + tail + extra
            break
    port = 443 if scheme.lower() == "https" else 80
    if ":" in host:
        host, _, port_text = host.partition(":")
        port = int(port_text or port)

    # URL_COMPONENTS structure
    # struct _URL_COMPONENTS {
    #     DWORD dwStructSize;
    #     LPWSTR lpszScheme;
    #     DWORD dwSchemeLength;
    #     ...
    # }
    sz = mem.u32(lpUrlComponents)
    if sz < 60:  # minimum size
        return 0

    mem.put32(lpUrlComponents + 0, sz)
    # lpszScheme at offset 4
    if mem.u64(lpUrlComponents + 4):
        mem.put_wstr(mem.u64(lpUrlComponents + 4), scheme)
    mem.put32(lpUrlComponents + 12, len(scheme))
    # lpszHostName
    if mem.u64(lpUrlComponents + 16):
        mem.put_wstr(mem.u64(lpUrlComponents + 16), host)
    mem.put32(lpUrlComponents + 24, len(host))
    mem.put16(lpUrlComponents + 28, port)
    # lpszUrlPath
    if mem.u64(lpUrlComponents + 32):
        mem.put_wstr(mem.u64(lpUrlComponents + 32), path)
    mem.put32(lpUrlComponents + 40, len(path))
    # lpszExtraInfo
    if mem.u64(lpUrlComponents + 44):
        mem.put_wstr(mem.u64(lpUrlComponents + 44), extra)
    mem.put32(lpUrlComponents + 52, len(extra))

    return 1
