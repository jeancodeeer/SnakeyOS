"""
DirectDraw (ddraw.dll) implementation for PyWin.
Provides basic 2D graphics functionality mapped to pywin/gfx.
"""

from pywin import mem
from pywin.dlls import Dll

dll_ddraw = Dll("ddraw")

# DirectDraw constants
DD_OK = 0
DDERR_GENERIC = 0x80004005
DDERR_INVALIDOBJECT = 0x80004001
DDERR_INVALIDPARAMS = 0x80004002
DDERR_NODIRECTDRAWHW = 0x88760000
DDERR_NOEMULATION = 0x88760001
DDERR_UNSUPPORTED = 0x88760002
DDERR_NOEXCLUSIVEMODE = 0x88760003
DDERR_NOTFOUND = 0x88760004
DDERR_NOTLOCKED = 0x88760005
DDERR_OUTOFMEMORY = 0x8007000E
DDERR_SURFACELOST = 0x88760006
DDERR_WRONGMODE = 0x88760007

DDSD_CAPS = 0x00000001
DDSD_HEIGHT = 0x00000002
DDSD_WIDTH = 0x00000004
DDSD_PITCH = 0x00000008
DDSD_PIXELFORMAT = 0x00001000
DDSD_ALL = 0x0000100F

DDSCAPS_PRIMARYSURFACE = 0x00000001
DDSCAPS_OFFSCREENPLAIN = 0x00000002
DDSCAPS_COMPLEX = 0x00000008
DDSCAPS_TEXTURE = 0x00001000
DDSCAPS_VIDEOMEMORY = 0x00002000
DDSCAPS_SYSTEMMEMORY = 0x00004000
DDSCAPS_WRITEONLY = 0x00008000
DDSCAPS_FLIP = 0x00010000

DDPF_ALPHAPIXELS = 0x00000001
DDPF_FOURCC = 0x00000004
DDPF_RGB = 0x00000040
DDPF_PALETTEINDEXED8 = 0x00000020

DDLOCK_SURFACEMEMORYPTR = 0x00000000
DDLOCK_WAIT = 0x00000001
DDLOCK_WRITEONLY = 0x00000002
DDLOCK_READONLY = 0x00000004
DDLOCK_NOSYSLOCK = 0x00000008

DDSCL_NORMAL = 0x00000000
DDSCL_EXCLUSIVE = 0x00000001
DDSCL_FULLSCREEN = 0x00000002
DDSCL_ALLOWMODEX = 0x00000004
DDSCL_ALLOWREBOOT = 0x00000008
DDSCL_NOWINDOWCHANGES = 0x00000010

DDBLT_WAIT = 0x00000001
DDBLT_ROP = 0x00000002
DDBLT_KEYSRC = 0x00000004
DDBLT_KEYDEST = 0x00000008
DDBLT_COLORFILL = 0x00000010

# GUID for IID_IDirectDraw7
IID_IDirectDraw7 = (
    0x15E65EC0,
    0x3B9C,
    0x11D2,
    0xB9,
    0x2F,
    0x00,
    0x60,
    0x97,
    0x97,
    0xEA,
    0x5B,
)

# Handle management
_ddraw_handles = {}
_next_handle = 0x4000


def _new_handle(obj):
    global _next_handle
    h = _next_handle
    _next_handle += 4
    _ddraw_handles[h] = obj
    return h


def _get_handle(p, handle):
    if handle not in _ddraw_handles:
        p.last_error = DDERR_INVALIDOBJECT
        return None
    return _ddraw_handles[handle]


def _free_handle(handle):
    _ddraw_handles.pop(handle, None)


# IDirectDraw interface (VTable)
def _create_ddraw_vtable(p):
    """Create a VTable for IDirectDraw7"""
    vtable_addr = p.heap.alloc(8 * 20)  # 20 methods
    methods = [
        "QueryInterface",
        "AddRef",
        "Release",
        "Compact",
        "CreateClipper",
        "CreatePalette",
        "CreateSurface",
        "DuplicateSurface",
        "EnumDisplayModes",
        "EnumSurfaces",
        "FlipToGDISurface",
        "GetCaps",
        "GetDisplayMode",
        "GetFourCCCodes",
        "GetGDISurface",
        "GetMonitorFrequency",
        "GetScanLine",
        "GetVerticalBlankStatus",
        "Initialize",
        "RestoreDisplayMode",
        "SetCooperativeLevel",
        "SetDisplayMode",
        "WaitForVerticalBlank",
        "GetAvailableVidMem",
        "GetSurfaceFromDC",
        "RestoreAllSurfaces",
        "TestCooperativeLevel",
        "GetDeviceIdentifier",
        "StartModeTest",
        "EvaluateMode",
    ]
    for i, name in enumerate(methods):
        func_ptr = p.heap.alloc(8)
        # Point to a stub function
        mem.put64(func_ptr, _ddraw_stub_addr(p, name))
        mem.put64(vtable_addr + i * 8, func_ptr)
    return vtable_addr


def _ddraw_stub_addr(p, name):
    """Get or create a stub function address"""
    # Return a dummy address
    return 0x100000


# IDirectDrawSurface7 VTable
def _create_surface_vtable(p):
    vtable_addr = p.heap.alloc(8 * 25)
    methods = [
        "QueryInterface",
        "AddRef",
        "Release",
        "AddAttachedSurface",
        "AddOverlayDirtyRect",
        "Blt",
        "BltBatch",
        "BltFast",
        "DeleteAttachedSurface",
        "EnumAttachedSurfaces",
        "EnumOverlayZOrders",
        "Flip",
        "GetAttachedSurface",
        "GetBltStatus",
        "GetCaps",
        "GetClipper",
        "GetColorKey",
        "GetDC",
        "GetFlipStatus",
        "GetOverlayPosition",
        "GetPalette",
        "GetPixelFormat",
        "GetSurfaceDesc",
        "Initialize",
        "IsLost",
        "Lock",
        "ReleaseDC",
        "Restore",
        "SetClipper",
        "SetColorKey",
        "SetOverlayPosition",
        "SetPalette",
        "SetSurfaceDesc",
        "Unlock",
        "UpdateOverlay",
        "UpdateOverlayDisplay",
        "UpdateOverlayZOrder",
        "GetDDInterface",
        "PageLock",
        "PageUnlock",
        "SetPrivateData",
        "GetPrivateData",
        "FreePrivateData",
        "GetUniquenessValue",
        "ChangeUniquenessValue",
    ]
    for i, name in enumerate(methods):
        func_ptr = p.heap.alloc(8)
        mem.put64(func_ptr, _ddraw_stub_addr(p, name))
        mem.put64(vtable_addr + i * 8, func_ptr)
    return vtable_addr


@dll_ddraw(4)
def DirectDrawCreateEx(p, lpGuid, lplpDD, dwVersion, lpDDCallbacks):
    """Create a DirectDraw object"""
    # Check if it's the IID_IDirectDraw7
    # For simplicity, we just create a basic DirectDraw object
    ddraw = {
        "vtable": _create_ddraw_vtable(p),
        "cooperative_level": DDSCL_NORMAL,
        "display_mode": None,
        "primary_surface": None,
        "surfaces": [],
    }
    h = _new_handle(ddraw)
    mem.put64(lplpDD, h)
    return DD_OK


@dll_ddraw(3)
def DirectDrawEnumerateExW(p, lpCallback, lpContext, dwFlags):
    """Enumerate DirectDraw devices"""
    # Not implemented
    return DD_OK


@dll_ddraw(3)
def DirectDrawEnumerateExA(p, lpCallback, lpContext, dwFlags):
    """Enumerate DirectDraw devices (ANSI)"""
    return DD_OK


# IDirectDraw7 methods
def _ddraw_QueryInterface(p, this, riid, ppvObj):
    return DD_OK


def _ddraw_AddRef(p, this):
    return 1


def _ddraw_Release(p, this):
    return 0


def _ddraw_SetCooperativeLevel(p, this, hWnd, dwFlags):
    ddraw = _get_handle(p, this)
    if ddraw is None:
        return DDERR_INVALIDOBJECT
    ddraw["cooperative_level"] = dwFlags
    return DD_OK


def _ddraw_SetDisplayMode(p, this, dwWidth, dwHeight, dwBPP, dwRefreshRate, dwFlags):
    ddraw = _get_handle(p, this)
    if ddraw is None:
        return DDERR_INVALIDOBJECT
    ddraw["display_mode"] = {
        "width": dwWidth,
        "height": dwHeight,
        "bpp": dwBPP,
        "refresh": dwRefreshRate,
    }
    return DD_OK


def _ddraw_CreateSurface(p, this, lpDDSurfaceDesc, lplpDDSurface, pUnkOuter):
    ddraw = _get_handle(p, this)
    if ddraw is None:
        return DDERR_INVALIDOBJECT

    # Parse DDSURFACEDESC2
    dwFlags = mem.u32(lpDDSurfaceDesc + 0)
    dwWidth = mem.u32(lpDDSurfaceDesc + 4)
    dwHeight = mem.u32(lpDDSurfaceDesc + 8)
    lPitch = mem.u32(lpDDSurfaceDesc + 12)
    dwCaps = mem.u32(lpDDSurfaceDesc + 16)

    surface = {
        "vtable": _create_surface_vtable(p),
        "width": dwWidth,
        "height": dwHeight,
        "pitch": lPitch,
        "caps": dwCaps,
        "locked": False,
        "memory": p.heap.alloc(dwHeight * max(lPitch, dwWidth * 4))
        if dwWidth and dwHeight
        else 0,
    }
    h = _new_handle(surface)
    ddraw["surfaces"].append(h)
    if dwCaps & DDSCAPS_PRIMARYSURFACE:
        ddraw["primary_surface"] = h
    mem.put64(lplpDDSurface, h)
    return DD_OK


def _ddraw_GetDisplayMode(p, this, lpDDSurfaceDesc):
    ddraw = _get_handle(p, this)
    if ddraw is None or ddraw["display_mode"] is None:
        return DDERR_WRONGMODE

    mode = ddraw["display_mode"]
    mem.put32(lpDDSurfaceDesc + 0, DDSD_WIDTH | DDSD_HEIGHT | DDSD_PIXELFORMAT)
    mem.put32(lpDDSurfaceDesc + 4, mode["width"])
    mem.put32(lpDDSurfaceDesc + 8, mode["height"])
    mem.put32(lpDDSurfaceDesc + 12, 0)  # pitch
    mem.put32(lpDDSurfaceDesc + 16, 0)  # caps
    # Pixel format at offset 20
    mem.put32(lpDDSurfaceDesc + 20, 32)  # dwSize
    mem.put32(lpDDSurfaceDesc + 24, DDPF_RGB)  # dwFlags
    mem.put32(lpDDSurfaceDesc + 28, 0)  # fourcc
    mem.put32(lpDDSurfaceDesc + 32, mode["bpp"])  # bit count
    mem.put32(lpDDSurfaceDesc + 36, 0x00FF0000)  # R mask
    mem.put32(lpDDSurfaceDesc + 40, 0x0000FF00)  # G mask
    mem.put32(lpDDSurfaceDesc + 44, 0x000000FF)  # B mask
    mem.put32(lpDDSurfaceDesc + 48, 0)  # A mask
    return DD_OK


def _ddraw_RestoreDisplayMode(p, this):
    ddraw = _get_handle(p, this)
    if ddraw is None:
        return DDERR_INVALIDOBJECT
    ddraw["display_mode"] = None
    return DD_OK


# IDirectDrawSurface7 methods
def _surface_QueryInterface(p, this, riid, ppvObj):
    return DD_OK


def _surface_AddRef(p, this):
    return 1


def _surface_Release(p, this):
    return 0


def _surface_Blt(p, this, lpDestRect, lpDDSSrc, lpSrcRect, dwFlags, lpDDBltFx):
    """Bit block transfer"""
    dst = _get_handle(p, this)
    if dst is None:
        return DDERR_INVALIDOBJECT

    if lpDDSSrc:
        src = _get_handle(p, lpDDSSrc)
        if src is None:
            return DDERR_INVALIDOBJECT

    # For now, just succeed
    return DD_OK


def _surface_BltFast(p, this, dwX, dwY, lpDDSSrc, lpSrcRect, dwFlags):
    """Fast bit block transfer"""
    return DD_OK


def _surface_Flip(p, this, lpDDSurfaceTarget, dwFlags):
    """Flip surfaces"""
    return DD_OK


def _surface_Lock(p, this, lpDestRect, lpDDSurfaceDesc, dwFlags, hEvent):
    """Lock surface memory"""
    surface = _get_handle(p, this)
    if surface is None:
        return DDERR_INVALIDOBJECT

    if surface["locked"]:
        return DDERR_SURFACELOST

    surface["locked"] = True

    # Fill DDSURFACEDESC2
    mem.put32(
        lpDDSurfaceDesc + 0,
        DDSD_WIDTH | DDSD_HEIGHT | DDSD_PITCH | DDSD_PIXELFORMAT | DDSD_CAPS,
    )
    mem.put32(lpDDSurfaceDesc + 4, surface["width"])
    mem.put32(lpDDSurfaceDesc + 8, surface["height"])
    mem.put32(lpDDSurfaceDesc + 12, surface["pitch"] or surface["width"] * 4)
    mem.put32(lpDDSurfaceDesc + 16, surface["caps"])
    # Pixel format
    mem.put32(lpDDSurfaceDesc + 20, 32)
    mem.put32(lpDDSurfaceDesc + 24, DDPF_RGB)
    mem.put32(lpDDSurfaceDesc + 28, 0)
    mem.put32(lpDDSurfaceDesc + 32, 32)
    mem.put32(lpDDSurfaceDesc + 36, 0x00FF0000)
    mem.put32(lpDDSurfaceDesc + 40, 0x0000FF00)
    mem.put32(lpDDSurfaceDesc + 44, 0x000000FF)
    mem.put32(lpDDSurfaceDesc + 48, 0xFF000000)
    # lpSurface at offset 52 (pointer to locked memory)
    mem.put64(lpDDSurfaceDesc + 52, surface["memory"])

    return DD_OK


def _surface_Unlock(p, this, lpRect):
    """Unlock surface memory"""
    surface = _get_handle(p, this)
    if surface is None:
        return DDERR_INVALIDOBJECT

    if not surface["locked"]:
        return DDERR_NOTLOCKED

    surface["locked"] = False
    return DD_OK


def _surface_GetSurfaceDesc(p, this, lpDDSurfaceDesc):
    """Get surface description"""
    surface = _get_handle(p, this)
    if surface is None:
        return DDERR_INVALIDOBJECT

    mem.put32(
        lpDDSurfaceDesc + 0,
        DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PITCH | DDSD_PIXELFORMAT,
    )
    mem.put32(lpDDSurfaceDesc + 4, surface["width"])
    mem.put32(lpDDSurfaceDesc + 8, surface["height"])
    mem.put32(lpDDSurfaceDesc + 12, surface["pitch"] or surface["width"] * 4)
    mem.put32(lpDDSurfaceDesc + 16, surface["caps"])
    # Pixel format
    mem.put32(lpDDSurfaceDesc + 20, 32)
    mem.put32(lpDDSurfaceDesc + 24, DDPF_RGB)
    mem.put32(lpDDSurfaceDesc + 28, 0)
    mem.put32(lpDDSurfaceDesc + 32, 32)
    mem.put32(lpDDSurfaceDesc + 36, 0x00FF0000)
    mem.put32(lpDDSurfaceDesc + 40, 0x0000FF00)
    mem.put32(lpDDSurfaceDesc + 44, 0x000000FF)
    mem.put32(lpDDSurfaceDesc + 48, 0xFF000000)
    return DD_OK


def _surface_IsLost(p, this):
    """Check if surface is lost"""
    return DD_OK


def _surface_Restore(p, this):
    """Restore lost surface"""
    return DD_OK


def _surface_GetDC(p, this, lphDC):
    """Get device context"""
    return DDERR_UNSUPPORTED


def _surface_ReleaseDC(p, this, hDC):
    """Release device context"""
    return DD_OK


def _surface_AddAttachedSurface(p, this, lpDDSurface):
    return DD_OK


def _surface_DeleteAttachedSurface(p, this, lpDDSurface):
    return DD_OK


def _surface_SetColorKey(p, this, dwFlags, lpDDColorKey):
    return DD_OK


def _surface_GetColorKey(p, this, dwFlags, lpDDColorKey):
    return DD_OK


def _surface_SetPalette(p, this, lpDDPalette):
    return DD_OK


def _surface_GetPalette(p, this, lplpDDPalette):
    return DD_OK


def _surface_SetClipper(p, this, lpDDClipper):
    return DD_OK


def _surface_GetClipper(p, this, lplpDDClipper):
    return DD_OK


def _surface_GetDDInterface(p, this, lplpDD):
    return DD_OK


def _surface_PageLock(p, this):
    return DD_OK


def _surface_PageUnlock(p, this):
    return DD_OK


def _surface_EnumAttachedSurfaces(p, this, lpContext, lpEnumCallback):
    return DD_OK


def _surface_EnumOverlayZOrders(p, this, dwFlags, lpContext, lpEnumCallback):
    return DD_OK


def _surface_GetAttachedSurface(p, this, lpDDSCaps, lplpDDAttachedSurface):
    return DD_OK


def _surface_GetBltStatus(p, this, dwFlags):
    return DD_OK


def _surface_GetFlipStatus(p, this, dwFlags):
    return DD_OK


def _surface_GetOverlayPosition(p, this, lplX, lplY):
    return DD_OK


def _surface_SetOverlayPosition(p, this, lX, lY):
    return DD_OK


def _surface_UpdateOverlay(
    p, this, lpSrcRect, lpDDDestSurface, lpDestRect, dwFlags, lpDDOverlayFx
):
    return DD_OK


def _surface_UpdateOverlayDisplay(p, this, dwFlags):
    return DD_OK


def _surface_UpdateOverlayZOrder(p, this, dwFlags, lpDDSurface):
    return DD_OK


# Export the methods with correct calling convention (stdcall)
# The VTable functions will be called via the function pointers
# We need to register them with the DLL system


@dll_ddraw(4, name="DirectDrawCreateEx")
def DirectDrawCreateEx_dll(p, lpGuid, lplpDD, dwVersion, lpDDCallbacks):
    return DirectDrawCreateEx(p, lpGuid, lplpDD, dwVersion, lpDDCallbacks)


# The rest of the methods are accessed via VTable, not direct DLL exports
# So we don't need to register them as @dll_ddraw functions
