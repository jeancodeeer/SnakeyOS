"""
URL Moniker (urlmon.dll) implementation for PyWin.
Maps to pyfs/lib/http/client.py for URL operations.
"""

from pywin import mem
from pywin.dlls import Dll

dll_urlmon = Dll("urlmon")

# URL Moniker constants
BIND_MAYBOTHERUSER = 1
BIND_JUSTTESTEXISTENCE = 2

BINDINFOF_URLENCODESTGMEDDATA = 0x00000001
BINDINFOF_URLENCODEDEXTRAINFO = 0x00000002

URL_MK_UNIFORM = 1
URL_MK_LEGACY = 2

# Handle management
_urlmon_handles = {}
_next_handle = 0x3000


def _new_handle(obj):
    global _next_handle
    h = _next_handle
    _next_handle += 4
    _urlmon_handles[h] = obj
    return h


def _get_handle(p, handle):
    if handle not in _urlmon_handles:
        p.last_error = 0x80070006  # E_HANDLE
        return None
    return _urlmon_handles[handle]


def _free_handle(handle):
    _urlmon_handles.pop(handle, None)


# IBindStatusCallback interface methods (simplified)
# The callback is implemented by the caller, we just call it


@dll_urlmon(5)
def URLDownloadToFileW(p, pCaller, szURL, szFileName, dwReserved, lpfnCB):
    """Download a file from a URL"""
    url = mem.wstr(szURL)
    file_path = mem.wstr(szFileName)

    try:
        import sys

        sys.path.insert(0, "/lib")
        import http.client as http_client

        response = http_client.urlopen(url)

        # Write to file
        with open(file_path, "wb") as f:
            while True:
                chunk = response.read(8192)
                if not chunk:
                    break
                f.write(chunk)

        # Call progress callback if provided
        if lpfnCB:
            pass  # Would call the callback

        return 0  # S_OK
    except Exception as e:
        return 0x800C0005  # INET_E_DOWNLOAD_FAILURE


@dll_urlmon(5)
def URLOpenBlockingStreamW(p, pCaller, szURL, ppStream, dwReserved, lpfnCB):
    """Open a blocking stream from a URL"""
    url = mem.wstr(szURL)

    try:
        import sys

        sys.path.insert(0, "/lib")
        import http.client as http_client

        response = http_client.urlopen(url)

        # Create a stream object
        stream = {
            "response": response,
            "pos": 0,
        }

        h = _new_handle(stream)
        mem.put64(ppStream, h)
        return 0  # S_OK
    except Exception:
        return 0x800C0005  # INET_E_DOWNLOAD_FAILURE


@dll_urlmon(5)
def URLDownloadToCacheFileW(p, szURL, szFileName, cchFileName, dwReserved, lpfnCB):
    """Download to cache"""
    url = mem.wstr(szURL)

    try:
        import sys

        sys.path.insert(0, "/lib")
        import http.client as http_client
        import tempfile

        response = http_client.urlopen(url)

        # Create temp file
        with tempfile.NamedTemporaryFile(delete=False) as f:
            cache_path = f.name
            while True:
                chunk = response.read(8192)
                if not chunk:
                    break
                f.write(chunk)

        # Return cache path
        if szFileName and cchFileName:
            path_w = cache_path
            if len(path_w) * 2 < cchFileName:
                mem.put_wstr(szFileName, path_w)
            else:
                return 0x8007007A  # ERROR_INSUFFICIENT_BUFFER

        return 0  # S_OK
    except Exception:
        return 0x800C0005


@dll_urlmon(4)
def CreateURLMonikerEx(p, pMkCtx, szURL, ppmk, dwFlags):
    """Create a URL moniker"""
    # Simplified: just succeed
    if ppmk:
        mem.put64(ppmk, 0)
    return 0  # S_OK


@dll_urlmon(2)
def GetClassURL(p, szURL, pClsID):
    """Get CLSID for URL"""
    # Return a dummy CLSID
    if pClsID:
        mem.put32(pClsID + 0, 0x79EAC9E0)
        mem.put32(pClsID + 4, 0xBAF9)
        mem.put32(pClsID + 8, 0x11CE)
        mem.put32(pClsID + 12, 0x8C82)
    return 0  # S_OK


@dll_urlmon(5)
def FindMediaType(p, pBC, pwzUrl, pwzBuffer, dwBufferLength, pdwBufferLength):
    """Find media type from URL"""
    # Default to text/html
    media_type = "text/html"
    if pwzUrl:
        url = mem.wstr(pwzUrl)
        if url.endswith((".jpg", ".jpeg")):
            media_type = "image/jpeg"
        elif url.endswith(".png"):
            media_type = "image/png"
        elif url.endswith(".gif"):
            media_type = "image/gif"
        elif url.endswith(".css"):
            media_type = "text/css"
        elif url.endswith(".js"):
            media_type = "application/javascript"
        elif url.endswith(".pdf"):
            media_type = "application/pdf"
        elif url.endswith(".xml"):
            media_type = "application/xml"

    if pwzBuffer and dwBufferLength:
        needed = (len(media_type) + 1) * 2
        if mem.u32(dwBufferLength) >= needed:
            mem.put_wstr(pwzBuffer, media_type)
            if pdwBufferLength:
                mem.put32(pdwBufferLength, len(media_type))
        else:
            if pdwBufferLength:
                mem.put32(pdwBufferLength, needed)
            return 0x8007007A  # ERROR_INSUFFICIENT_BUFFER
    elif pdwBufferLength:
        needed = (len(media_type) + 1) * 2
        mem.put32(pdwBufferLength, needed)
        return 0x8007007A

    return 0  # S_OK


@dll_urlmon(4)
def RegisterBindStatusCallback(p, pBC, pBSCb, ppBSCBPrev, dwReserved):
    """Register bind status callback"""
    # Not implemented, just succeed
    return 0  # S_OK


@dll_urlmon(2)
def RevokeBindStatusCallback(p, pBC, pBSCb):
    """Revoke bind status callback"""
    return 0  # S_OK


@dll_urlmon(2)
def GetSoftwareUpdateInfo(p, szDistUnit, pInfo):
    """Get software update info"""
    return 0x80040154  # CLASS_E_CLASSNOTAVAILABLE


@dll_urlmon(3)
def CoInternetGetSession(p, dwSession, ppiSession, dwReserved):
    """Get Internet session"""
    return 0  # S_OK


@dll_urlmon(3)
def CoInternetSetFeatureEnabled(p, FeatureEntry, dwFlags, fEnable):
    """Set feature enabled"""
    return 0  # S_OK


@dll_urlmon(3)
def CoInternetIsFeatureEnabled(p, FeatureEntry, dwFlags, pfEnabled):
    """Check if feature enabled"""
    return 0  # S_OK


@dll_urlmon(5)
def CoInternetGetSecurityUrl(p, pwszUrl, pwszSecUrl, cchSecUrl, pcchSecUrl, dwReserved):
    """Get security URL"""
    return 0  # S_OK


@dll_urlmon(6)
def CoInternetGetSecurityUrlEx(
    p, pwszUrl, pwszSecUrl, cchSecUrl, pcchSecUrl, dwReserved, lpReserved
):
    """Get security URL extended"""
    return 0  # S_OK


# Async operations - not fully implemented
@dll_urlmon(5)
def URLDownloadToFile(p, pCaller, szURL, szFileName, dwReserved, lpfnCB):
    """ANSI version"""
    return URLDownloadToFileW(p, pCaller, szURL, szFileName, dwReserved, lpfnCB)


@dll_urlmon(5)
def URLOpenBlockingStream(p, pCaller, szURL, ppStream, dwReserved, lpfnCB):
    """ANSI version"""
    return URLOpenBlockingStreamW(p, pCaller, szURL, ppStream, dwReserved, lpfnCB)


@dll_urlmon(5)
def URLDownloadToCacheFile(p, szURL, szFileName, cchFileName, dwReserved, lpfnCB):
    """ANSI version"""
    return URLDownloadToCacheFileW(
        p, szURL, szFileName, cchFileName, dwReserved, lpfnCB
    )


# Stream interface (IStream) - simplified implementation
# These would be methods on the stream object returned by URLOpenBlockingStream


@dll_urlmon(2)
def IsValidURL(p, szURL, dwReserved):
    """Check if URL is valid"""
    url = mem.wstr(szURL)
    return 1 if "://" in url else 0


@dll_urlmon(2)
def GetURLFromMoniker(p, pMk, ppwzURL):
    """Get URL from moniker"""
    return 0x800401E4  # MK_E_SYNTAX


@dll_urlmon(6)
def CoGetClassObjectFromURL(p, rCLASSID, szURL, dwFlags, pBindCtx, riid, ppv):
    """Get class object from URL"""
    return 0x80040154  # CLASS_E_CLASSNOTAVAILABLE
