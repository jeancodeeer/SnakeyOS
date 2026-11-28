"""
Direct3D 9 (d3d9.dll) implementation for PyWin.
Provides basic 3D graphics functionality mapped to pywin/gfx.
"""

from pywin import mem
from pywin.dlls import Dll

dll_d3d9 = Dll("d3d9")

# D3D9 constants
D3D_OK = 0
D3DERR_INVALIDCALL = 0x88760861
D3DERR_DEVICELOST = 0x8876086C
D3DERR_DEVICENOTRESET = 0x8876086D
D3DERR_NOTAVAILABLE = 0x8876086A
D3DERR_OUTOFVIDEOMEMORY = 0x8876086B

D3D_SDK_VERSION = 32

D3DADAPTER_DEFAULT = 0

D3DDEVTYPE_HAL = 1
D3DDEVTYPE_REF = 2
D3DDEVTYPE_SW = 3
D3DDEVTYPE_NULLREF = 4

D3DCREATE_SOFTWARE_VERTEXPROCESSING = 0x00000020
D3DCREATE_HARDWARE_VERTEXPROCESSING = 0x00000040
D3DCREATE_MIXED_VERTEXPROCESSING = 0x00000080
D3DCREATE_PUREDEVICE = 0x00000010
D3DCREATE_MULTITHREADED = 0x00000002
D3DCREATE_FPU_PRESERVE = 0x00000004

D3DSWAPEFFECT_DISCARD = 1
D3DSWAPEFFECT_FLIP = 2
D3DSWAPEFFECT_COPY = 3

D3DPRESENTFLAG_LOCKABLE_BACKBUFFER = 0x00000001
D3DPRESENTFLAG_DISCARD_DEPTHSTENCIL = 0x00000002

D3DFMT_UNKNOWN = 0
D3DFMT_R8G8B8 = 20
D3DFMT_A8R8G8B8 = 21
D3DFMT_X8R8G8B8 = 22
D3DFMT_R5G6B5 = 23
D3DFMT_X1R5G5B5 = 24
D3DFMT_A1R5G5B5 = 25
D3DFMT_A4R4G4B4 = 26
D3DFMT_R3G3B2 = 27
D3DFMT_A8 = 28
D3DFMT_A8R3G3B2 = 29
D3DFMT_X4R4G4B4 = 30
D3DFMT_A2B10G10R10 = 31
D3DFMT_A8B8G8R8 = 32
D3DFMT_X8B8G8R8 = 33
D3DFMT_G16R16 = 34
D3DFMT_A2R10G10B10 = 35
D3DFMT_A16B16G16R16 = 36

D3DMULTISAMPLE_NONE = 0

D3DCLEAR_TARGET = 0x00000001
D3DCLEAR_ZBUFFER = 0x00000002
D3DCLEAR_STENCIL = 0x00000004

D3DPT_TRIANGLELIST = 3
D3DPT_TRIANGLESTRIP = 4
D3DPT_TRIANGLEFAN = 5

D3DTS_VIEW = 2
D3DTS_PROJECTION = 3
D3DTS_WORLD = 4
D3DTS_WORLDMATRIX = 256

D3DRS_ZENABLE = 7
D3DRS_FILLMODE = 8
D3DRS_SHADEMODE = 9
D3DRS_ZWRITEENABLE = 14
D3DRS_ALPHATESTENABLE = 15
D3DRS_LASTPIXEL = 16
D3DRS_SRCBLEND = 19
D3DRS_DESTBLEND = 20
D3DRS_CULLMODE = 22
D3DRS_ZFUNC = 23
D3DRS_ALPHAFUNC = 24
D3DRS_DITHERENABLE = 25
D3DRS_ALPHABLENDENABLE = 26
D3DRS_FOGENABLE = 27
D3DRS_SPECULARENABLE = 28
D3DRS_STENCILENABLE = 29
D3DRS_CLIPPING = 30
D3DRS_LIGHTING = 31
D3DRS_AMBIENT = 32
D3DRS_FOGSTART = 33
D3DRS_FOGEND = 34
D3DRS_FOGDENSITY = 35
D3DRS_RANGEFOGENABLE = 36
D3DRS_STENCILFAIL = 37
D3DRS_STENCILZFAIL = 38
D3DRS_STENCILPASS = 39
D3DRS_STENCILFUNC = 40
D3DRS_STENCILREF = 41
D3DRS_STENCILMASK = 42
D3DRS_STENCILWRITEMASK = 43
D3DRS_TEXTUREFACTOR = 44
D3DRS_WRAP0 = 128
D3DRS_WRAP1 = 129
D3DRS_WRAP2 = 130
D3DRS_WRAP3 = 131
D3DRS_WRAP4 = 132
D3DRS_WRAP5 = 133
D3DRS_WRAP6 = 134
D3DRS_WRAP7 = 135
D3DRS_CLIPPLANEENABLE = 136

D3DFILL_POINT = 1
D3DFILL_WIREFRAME = 2
D3DFILL_SOLID = 3

D3DSHADE_FLAT = 1
D3DSHADE_GOURAUD = 2

D3DBLEND_ZERO = 1
D3DBLEND_ONE = 2
D3DBLEND_SRCCOLOR = 3
D3DBLEND_INVSRCCOLOR = 4
D3DBLEND_SRCALPHA = 5
D3DBLEND_INVSRCALPHA = 6
D3DBLEND_DESTALPHA = 7
D3DBLEND_INVDESTALPHA = 8
D3DBLEND_DESTCOLOR = 9
D3DBLEND_INVDESTCOLOR = 10
D3DBLEND_SRCALPHASAT = 11
D3DBLEND_BOTHSRCALPHA = 12
D3DBLEND_BOTHINVSRCALPHA = 13

D3DCULL_NONE = 1
D3DCULL_CW = 2
D3DCULL_CCW = 3

D3DCMP_NEVER = 1
D3DCMP_LESS = 2
D3DCMP_EQUAL = 3
D3DCMP_LESSEQUAL = 4
D3DCMP_GREATER = 5
D3DCMP_NOTEQUAL = 6
D3DCMP_GREATEREQUAL = 7
D3DCMP_ALWAYS = 8

D3DPOOL_DEFAULT = 0
D3DPOOL_MANAGED = 1
D3DPOOL_SYSTEMMEM = 2
D3DPOOL_SCRATCH = 3

D3DUSAGE_RENDERTARGET = 0x00000001
D3DUSAGE_DEPTHSTENCIL = 0x00000002
D3DUSAGE_WRITEONLY = 0x00000008
D3DUSAGE_SOFTWAREPROCESSING = 0x00000010
D3DUSAGE_DONOTCLIP = 0x00000020
D3DUSAGE_POINTS = 0x00000040
D3DUSAGE_RTPATCHES = 0x00000080
D3DUSAGE_NPATCHES = 0x00000100
D3DUSAGE_DYNAMIC = 0x00000200

D3DRTYPE_SURFACE = 1
D3DRTYPE_VOLUME = 2
D3DRTYPE_TEXTURE = 3
D3DRTYPE_VOLUMETEXTURE = 4
D3DRTYPE_CUBETEXTURE = 5
D3DRTYPE_VERTEXBUFFER = 6
D3DRTYPE_INDEXBUFFER = 7

D3DLOCK_READONLY = 0x00000010
D3DLOCK_DISCARD = 0x00000200
D3DLOCK_NOOVERWRITE = 0x00000400
D3DLOCK_NOSYSLOCK = 0x00000800

# Handle management
_d3d9_handles = {}
_next_handle = 0x5000


def _new_handle(obj):
    global _next_handle
    h = _next_handle
    _next_handle += 4
    _d3d9_handles[h] = obj
    return h


def _get_handle(p, handle):
    if handle not in _d3d9_handles:
        p.last_error = D3DERR_INVALIDCALL
        return None
    return _d3d9_handles[handle]


def _free_handle(handle):
    _d3d9_handles.pop(handle, None)


# IDirect3D9 VTable
def _create_d3d9_vtable(p):
    vtable_addr = p.heap.alloc(8 * 20)
    methods = [
        "QueryInterface",
        "AddRef",
        "Release",
        "RegisterSoftwareDevice",
        "GetAdapterCount",
        "GetAdapterIdentifier",
        "GetAdapterModeCount",
        "EnumAdapterModes",
        "GetAdapterDisplayMode",
        "CheckDeviceType",
        "CheckDeviceFormat",
        "CheckDeviceMultiSampleType",
        "CheckDepthStencilMatch",
        "CheckDeviceFormatConversion",
        "GetDeviceCaps",
        "GetAdapterMonitor",
        "CreateDevice",
        "CreateDeviceEx",
    ]
    for i, name in enumerate(methods):
        func_ptr = p.heap.alloc(8)
        mem.put64(func_ptr, _d3d9_stub_addr(p, name))
        mem.put64(vtable_addr + i * 8, func_ptr)
    return vtable_addr


def _d3d9_stub_addr(p, name):
    return 0x200000


# IDirect3DDevice9 VTable
def _create_device_vtable(p):
    vtable_addr = p.heap.alloc(8 * 100)
    methods = [
        "QueryInterface",
        "AddRef",
        "Release",
        "TestCooperativeLevel",
        "GetAvailableTextureMem",
        "EvictManagedResources",
        "GetDirect3D",
        "GetDeviceCaps",
        "GetDisplayMode",
        "GetCreationParameters",
        "SetCursorProperties",
        "SetCursorPosition",
        "ShowCursor",
        "CreateAdditionalSwapChain",
        "GetSwapChain",
        "GetNumberOfSwapChains",
        "Reset",
        "Present",
        "GetBackBuffer",
        "GetRasterStatus",
        "SetDialogBoxMode",
        "SetGammaRamp",
        "GetGammaRamp",
        "CreateTexture",
        "CreateVolumeTexture",
        "CreateCubeTexture",
        "CreateVertexBuffer",
        "CreateIndexBuffer",
        "CreateRenderTarget",
        "CreateDepthStencilSurface",
        "UpdateSurface",
        "UpdateTexture",
        "GetRenderTargetData",
        "GetFrontBufferData",
        "StretchRect",
        "ColorFill",
        "CreateOffscreenPlainSurface",
        "SetRenderTarget",
        "GetRenderTarget",
        "SetDepthStencilSurface",
        "GetDepthStencilSurface",
        "BeginScene",
        "EndScene",
        "Clear",
        "SetTransform",
        "GetTransform",
        "MultiplyTransform",
        "SetViewport",
        "GetViewport",
        "SetMaterial",
        "GetMaterial",
        "SetLight",
        "GetLight",
        "LightEnable",
        "GetLightEnable",
        "SetClipPlane",
        "GetClipPlane",
        "SetRenderState",
        "GetRenderState",
        "CreateStateBlock",
        "BeginStateBlock",
        "EndStateBlock",
        "SetClipStatus",
        "GetClipStatus",
        "GetTexture",
        "SetTexture",
        "GetTextureStageState",
        "SetTextureStageState",
        "GetSamplerState",
        "SetSamplerState",
        "ValidateDevice",
        "SetPaletteEntries",
        "GetPaletteEntries",
        "SetCurrentTexturePalette",
        "GetCurrentTexturePalette",
        "SetScissorRect",
        "GetScissorRect",
        "SetSoftwareVertexProcessing",
        "GetSoftwareVertexProcessing",
        "SetNPatchMode",
        "GetNPatchMode",
        "DrawPrimitive",
        "DrawIndexedPrimitive",
        "DrawPrimitiveUP",
        "DrawIndexedPrimitiveUP",
        "ProcessVertices",
        "CreateVertexDeclaration",
        "SetVertexDeclaration",
        "GetVertexDeclaration",
        "SetFVF",
        "GetFVF",
        "CreateVertexShader",
        "SetVertexShader",
        "GetVertexShader",
        "SetVertexShaderConstantF",
        "GetVertexShaderConstantF",
        "SetVertexShaderConstantI",
        "GetVertexShaderConstantI",
        "SetVertexShaderConstantB",
        "GetVertexShaderConstantB",
        "SetStreamSource",
        "GetStreamSource",
        "SetIndices",
        "GetIndices",
        "CreatePixelShader",
        "SetPixelShader",
        "GetPixelShader",
        "SetPixelShaderConstantF",
        "GetPixelShaderConstantF",
        "SetPixelShaderConstantI",
        "GetPixelShaderConstantI",
        "SetPixelShaderConstantB",
        "GetPixelShaderConstantB",
        "DrawRectPatch",
        "DrawTriPatch",
        "DeletePatch",
        "CreateQuery",
    ]
    for i, name in enumerate(methods):
        func_ptr = p.heap.alloc(8)
        mem.put64(func_ptr, _d3d9_stub_addr(p, name))
        mem.put64(vtable_addr + i * 8, func_ptr)
    return vtable_addr


@dll_d3d9(1)
def Direct3DCreate9(p, SDKVersion):
    """Create IDirect3D9 interface"""
    if SDKVersion != D3D_SDK_VERSION:
        return 0

    d3d9 = {
        "vtable": _create_d3d9_vtable(p),
        "adapters": [{}],
    }
    return _new_handle(d3d9)


@dll_d3d9(2)
def Direct3DCreate9Ex(p, SDKVersion, ppD3D):
    """Create IDirect3D9Ex interface"""
    return Direct3DCreate9(p, SDKVersion)


# IDirect3D9 methods
def _d3d9_QueryInterface(p, this, riid, ppvObj):
    return D3D_OK


def _d3d9_AddRef(p, this):
    return 1


def _d3d9_Release(p, this):
    return 0


def _d3d9_GetAdapterCount(p, this):
    return 1


def _d3d9_GetAdapterIdentifier(p, this, Adapter, Flags, pIdentifier):
    # D3DADAPTER_IDENTIFIER9 structure
    if pIdentifier:
        mem.put_cstr(pIdentifier + 0, "PyWin D3D9")
        mem.put_cstr(pIdentifier + 512, "PyWin D3D9 Device")
        mem.put32(pIdentifier + 1024, 0)  # Version
        mem.put32(pIdentifier + 1028, 0)  # WHQLLevel
    return D3D_OK


def _d3d9_GetAdapterModeCount(p, this, Adapter, Format):
    return 1


def _d3d9_EnumAdapterModes(p, this, Adapter, Format, Mode, pMode):
    return D3DERR_NOTAVAILABLE


def _d3d9_GetAdapterDisplayMode(p, this, Adapter, pMode):
    # D3DDISPLAYMODE
    if pMode:
        mem.put32(pMode + 0, 1024)  # Width
        mem.put32(pMode + 4, 768)  # Height
        mem.put32(pMode + 8, 60)  # RefreshRate
        mem.put32(pMode + 12, D3DFMT_X8R8G8B8)  # Format
    return D3D_OK


def _d3d9_CheckDeviceType(
    p, this, Adapter, DevType, DisplayFormat, BackBufferFormat, bWindowed
):
    return D3D_OK


def _d3d9_CheckDeviceFormat(p, this, Adapter, DeviceType, Usage, RType, Format, Pool):
    return D3D_OK


def _d3d9_CheckDeviceMultiSampleType(
    p,
    this,
    Adapter,
    DeviceType,
    SurfaceFormat,
    Windowed,
    MultiSampleType,
    pQualityLevels,
):
    return D3D_OK


def _d3d9_CheckDepthStencilMatch(
    p, this, Adapter, DeviceType, AdapterFormat, RenderTargetFormat, DepthStencilFormat
):
    return D3D_OK


def _d3d9_CheckDeviceFormatConversion(
    p, this, Adapter, DeviceType, SourceFormat, TargetFormat
):
    return D3D_OK


def _d3d9_GetDeviceCaps(p, this, Adapter, DeviceType, pCaps):
    # D3DCAPS9 - minimal implementation
    if pCaps:
        mem.put32(pCaps + 0, 0x00000001)  # Caps
        mem.put32(pCaps + 4, 0x00000002)  # Caps2
        mem.put32(pCaps + 8, 0x00000004)  # Caps3
        mem.put32(pCaps + 12, 0)  # PresentationIntervals
    return D3D_OK


def _d3d9_GetAdapterMonitor(p, this, Adapter):
    return 0


def _d3d9_CreateDevice(
    p,
    this,
    Adapter,
    DeviceType,
    hFocusWindow,
    BehaviorFlags,
    pPresentationParameters,
    ppReturnedDeviceInterface,
):
    """Create a D3D9 device"""
    d3d9 = _get_handle(p, this)
    if d3d9 is None:
        return D3DERR_INVALIDCALL

    # Parse presentation parameters
    # D3DPRESENT_PARAMETERS
    BackBufferWidth = mem.u32(pPresentationParameters + 0)
    BackBufferHeight = mem.u32(pPresentationParameters + 4)
    BackBufferFormat = mem.u32(pPresentationParameters + 8)
    BackBufferCount = mem.u32(pPresentationParameters + 12)
    MultiSampleType = mem.u32(pPresentationParameters + 16)
    MultiSampleQuality = mem.u32(pPresentationParameters + 20)
    SwapEffect = mem.u32(pPresentationParameters + 24)
    hDeviceWindow = mem.u64(pPresentationParameters + 28)
    Windowed = mem.u32(pPresentationParameters + 36)
    EnableAutoDepthStencil = mem.u32(pPresentationParameters + 40)
    AutoDepthStencilFormat = mem.u32(pPresentationParameters + 44)
    Flags = mem.u32(pPresentationParameters + 48)
    FullScreen_RefreshRateInHz = mem.u32(pPresentationParameters + 52)
    PresentationInterval = mem.u32(pPresentationParameters + 56)

    device = {
        "vtable": _create_device_vtable(p),
        "d3d9": this,
        "adapter": Adapter,
        "dev_type": DeviceType,
        "window": hFocusWindow,
        "behavior": BehaviorFlags,
        "presentation": {
            "width": BackBufferWidth,
            "height": BackBufferHeight,
            "format": BackBufferFormat,
            "windowed": bool(Windowed),
            "swap_effect": SwapEffect,
            "flags": Flags,
            "auto_depth_stencil": bool(EnableAutoDepthStencil),
            "depth_stencil_format": AutoDepthStencilFormat,
            "presentation_interval": PresentationInterval,
        },
        "render_states": {},
        "textures": [],
        "vertex_buffers": [],
        "index_buffers": [],
        "render_targets": [],
        "depth_stencil": None,
    }
    h = _new_handle(device)
    mem.put64(ppReturnedDeviceInterface, h)
    return D3D_OK


def _d3d9_CreateDeviceEx(
    p,
    this,
    Adapter,
    DeviceType,
    hFocusWindow,
    BehaviorFlags,
    pPresentationParameters,
    pFullscreenDisplayMode,
    ppReturnedDeviceInterface,
):
    return _d3d9_CreateDevice(
        p,
        this,
        Adapter,
        DeviceType,
        hFocusWindow,
        BehaviorFlags,
        pPresentationParameters,
        ppReturnedDeviceInterface,
    )


# IDirect3DDevice9 methods
def _device_QueryInterface(p, this, riid, ppvObj):
    return D3D_OK


def _device_AddRef(p, this):
    return 1


def _device_Release(p, this):
    return 0


def _device_TestCooperativeLevel(p, this):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    return D3D_OK


def _device_GetAvailableTextureMem(p, this):
    return 64 * 1024 * 1024  # 64 MB


def _device_EvictManagedResources(p, this):
    return D3D_OK


def _device_GetDirect3D(p, this, ppD3D9):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    mem.put64(ppD3D9, device["d3d9"])
    return D3D_OK


def _device_GetDeviceCaps(p, this, pCaps):
    return _d3d9_GetDeviceCaps(p, device["d3d9"], 0, 0, pCaps)


def _device_GetDisplayMode(p, this, iSwapChain, pMode):
    return D3D_OK


def _device_GetCreationParameters(p, this, pParameters):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    if pParameters:
        mem.put32(pParameters + 0, device["adapter"])
        mem.put32(pParameters + 4, device["dev_type"])
        mem.put64(pParameters + 8, device["window"])
        mem.put32(pParameters + 16, device["behavior"])
    return D3D_OK


def _device_Reset(p, this, pPresentationParameters):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    # Just update presentation parameters
    return D3D_OK


def _device_Present(p, this, pSourceRect, pDestRect, hDestWindowOverride, pDirtyRegion):
    return D3D_OK


def _device_GetBackBuffer(p, this, iSwapChain, iBackBuffer, Type, ppBackBuffer):
    return D3D_OK


def _device_GetRasterStatus(p, this, iSwapChain, pRasterStatus):
    return D3D_OK


def _device_SetDialogBoxMode(p, this, bEnable):
    return D3D_OK


def _device_SetGammaRamp(p, this, iSwapChain, Flags, pGammaRamp):
    return D3D_OK


def _device_GetGammaRamp(p, this, iSwapChain, pGammaRamp):
    return D3D_OK


def _device_CreateTexture(
    p, this, Width, Height, Levels, Usage, Format, Pool, ppTexture, pSharedHandle
):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL

    texture = {
        "device": this,
        "width": Width,
        "height": Height,
        "levels": Levels,
        "usage": Usage,
        "format": Format,
        "pool": Pool,
    }
    h = _new_handle(texture)
    device["textures"].append(h)
    mem.put64(ppTexture, h)
    return D3D_OK


def _device_CreateVolumeTexture(
    p, this, Width, Height, Depth, Levels, Usage, Format, Pool, ppTexture, pSharedHandle
):
    return D3D_OK


def _device_CreateCubeTexture(
    p, this, EdgeLength, Levels, Usage, Format, Pool, ppTexture, pSharedHandle
):
    return D3D_OK


def _device_CreateVertexBuffer(
    p, this, Length, Usage, FVF, Pool, ppVertexBuffer, pSharedHandle
):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL

    vb = {
        "device": this,
        "length": Length,
        "usage": Usage,
        "fvf": FVF,
        "pool": Pool,
        "memory": p.heap.alloc(Length),
    }
    h = _new_handle(vb)
    device["vertex_buffers"].append(h)
    mem.put64(ppVertexBuffer, h)
    return D3D_OK


def _device_CreateIndexBuffer(
    p, this, Length, Usage, Format, Pool, ppIndexBuffer, pSharedHandle
):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL

    ib = {
        "device": this,
        "length": Length,
        "usage": Usage,
        "format": Format,
        "pool": Pool,
        "memory": p.heap.alloc(Length),
    }
    h = _new_handle(ib)
    device["index_buffers"].append(h)
    mem.put64(ppIndexBuffer, h)
    return D3D_OK


def _device_CreateRenderTarget(
    p,
    this,
    Width,
    Height,
    Format,
    MultiSample,
    MultisampleQuality,
    Lockable,
    ppSurface,
    pSharedHandle,
):
    return D3D_OK


def _device_CreateDepthStencilSurface(
    p,
    this,
    Width,
    Height,
    Format,
    MultiSample,
    MultisampleQuality,
    Discard,
    ppSurface,
    pSharedHandle,
):
    return D3D_OK


def _device_UpdateSurface(
    p, this, pSourceSurface, pSourceRect, pDestinationSurface, pDestPoint
):
    return D3D_OK


def _device_UpdateTexture(p, this, pSourceTexture, pDestinationTexture):
    return D3D_OK


def _device_GetRenderTargetData(p, this, pRenderTarget, pDestSurface):
    return D3D_OK


def _device_GetFrontBufferData(p, this, iSwapChain, pDestSurface):
    return D3D_OK


def _device_StretchRect(
    p, this, pSourceSurface, pSourceRect, pDestSurface, pDestRect, Filter
):
    return D3D_OK


def _device_ColorFill(p, this, pSurface, pRect, color):
    return D3D_OK


def _device_CreateOffscreenPlainSurface(
    p, this, Width, Height, Format, Pool, ppSurface, pSharedHandle
):
    return D3D_OK


def _device_SetRenderTarget(p, this, RenderTargetIndex, pRenderTarget):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    # Store render target
    if "render_targets" not in device:
        device["render_targets"] = []
    while len(device["render_targets"]) <= RenderTargetIndex:
        device["render_targets"].append(None)
    device["render_targets"][RenderTargetIndex] = pRenderTarget
    return D3D_OK


def _device_GetRenderTarget(p, this, RenderTargetIndex, ppRenderTarget):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    targets = device.get("render_targets", [])
    if RenderTargetIndex < len(targets):
        mem.put64(ppRenderTarget, targets[RenderTargetIndex])
    return D3D_OK


def _device_SetDepthStencilSurface(p, this, pNewZStencil):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    device["depth_stencil"] = pNewZStencil
    return D3D_OK


def _device_GetDepthStencilSurface(p, this, ppZStencilSurface):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    mem.put64(ppZStencilSurface, device.get("depth_stencil", 0))
    return D3D_OK


def _device_BeginScene(p, this):
    return D3D_OK


def _device_EndScene(p, this):
    return D3D_OK


def _device_Clear(p, this, Count, pRects, Flags, Color, Z, Stencil):
    return D3D_OK


def _device_SetTransform(p, this, State, pMatrix):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    # Store transform matrix (4x4 floats = 64 bytes)
    if "transforms" not in device:
        device["transforms"] = {}
    if pMatrix:
        data = mem.read(pMatrix, 64)
        device["transforms"][State] = data
    return D3D_OK


def _device_GetTransform(p, this, State, pMatrix):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    if pMatrix and "transforms" in device and State in device["transforms"]:
        mem.write(pMatrix, device["transforms"][State])
    return D3D_OK


def _device_MultiplyTransform(p, this, State, pMatrix):
    return D3D_OK


def _device_SetViewport(p, this, pViewport):
    return D3D_OK


def _device_GetViewport(p, this, pViewport):
    return D3D_OK


def _device_SetMaterial(p, this, pMaterial):
    return D3D_OK


def _device_GetMaterial(p, this, pMaterial):
    return D3D_OK


def _device_SetLight(p, this, Index, pLight):
    return D3D_OK


def _device_GetLight(p, this, Index, pLight):
    return D3D_OK


def _device_LightEnable(p, this, Index, Enable):
    return D3D_OK


def _device_GetLightEnable(p, this, Index, pEnable):
    return D3D_OK


def _device_SetClipPlane(p, this, Index, pPlane):
    return D3D_OK


def _device_GetClipPlane(p, this, Index, pPlane):
    return D3D_OK


def _device_SetRenderState(p, this, State, Value):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    device["render_states"][State] = Value
    return D3D_OK


def _device_GetRenderState(p, this, State, pValue):
    device = _get_handle(p, this)
    if device is None:
        return D3DERR_INVALIDCALL
    if pValue:
        mem.put32(pValue, device["render_states"].get(State, 0))
    return D3D_OK


def _device_CreateStateBlock(p, this, Type, ppSB):
    return D3D_OK


def _device_BeginStateBlock(p, this):
    return D3D_OK


def _device_EndStateBlock(p, this, ppSB):
    return D3D_OK


def _device_SetClipStatus(p, this, pClipStatus):
    return D3D_OK


def _device_GetClipStatus(p, this, pClipStatus):
    return D3D_OK


def _device_GetTexture(p, this, Stage, ppTexture):
    return D3D_OK


def _device_SetTexture(p, this, Stage, pTexture):
    return D3D_OK


def _device_GetTextureStageState(p, this, Stage, Type, pValue):
    return D3D_OK


def _device_SetTextureStageState(p, this, Stage, Type, Value):
    return D3D_OK


def _device_GetSamplerState(p, this, Sampler, Type, pValue):
    return D3D_OK


def _device_SetSamplerState(p, this, Sampler, Type, Value):
    return D3D_OK


def _device_ValidateDevice(p, this, pNumPasses):
    return D3D_OK


def _device_SetPaletteEntries(p, this, PaletteNumber, pEntries):
    return D3D_OK


def _device_GetPaletteEntries(p, this, PaletteNumber, pEntries):
    return D3D_OK


def _device_SetCurrentTexturePalette(p, this, PaletteNumber):
    return D3D_OK


def _device_GetCurrentTexturePalette(p, this, pPaletteNumber):
    return D3D_OK


def _device_SetScissorRect(p, this, pRect):
    return D3D_OK


def _device_GetScissorRect(p, this, pRect):
    return D3D_OK


def _device_SetSoftwareVertexProcessing(p, this, bSoftware):
    return D3D_OK


def _device_GetSoftwareVertexProcessing(p, this, pbSoftware):
    return D3D_OK


def _device_SetNPatchMode(p, this, nSegments):
    return D3D_OK


def _device_GetNPatchMode(p, this, pnSegments):
    return D3D_OK


def _device_DrawPrimitive(p, this, PrimitiveType, StartVertex, PrimitiveCount):
    return D3D_OK


def _device_DrawIndexedPrimitive(
    p,
    this,
    PrimitiveType,
    BaseVertexIndex,
    MinVertexIndex,
    NumVertices,
    StartIndex,
    PrimitiveCount,
):
    return D3D_OK


def _device_DrawPrimitiveUP(
    p,
    this,
    PrimitiveType,
    PrimitiveCount,
    pVertexStreamZeroData,
    VertexStreamZeroStride,
):
    return D3D_OK


def _device_DrawIndexedPrimitiveUP(
    p,
    this,
    PrimitiveType,
    MinVertexIndex,
    NumVertices,
    PrimitiveCount,
    pIndexData,
    IndexDataFormat,
    pVertexStreamZeroData,
    VertexStreamZeroStride,
):
    return D3D_OK


def _device_ProcessVertices(
    p, this, SrcStartIndex, DestIndex, VertexCount, pDestBuffer, pVertexDecl, Flags
):
    return D3D_OK


def _device_CreateVertexDeclaration(p, this, pVertexElements, ppDecl):
    return D3D_OK


def _device_SetVertexDeclaration(p, this, pDecl):
    return D3D_OK


def _device_GetVertexDeclaration(p, this, ppDecl):
    return D3D_OK


def _device_SetFVF(p, this, FVF):
    return D3D_OK


def _device_GetFVF(p, this, pFVF):
    return D3D_OK


def _device_CreateVertexShader(p, this, pFunction, ppShader):
    return D3D_OK


def _device_SetVertexShader(p, this, pShader):
    return D3D_OK


def _device_GetVertexShader(p, this, ppShader):
    return D3D_OK


def _device_SetVertexShaderConstantF(
    p, this, StartRegister, pConstantData, Vector4fCount
):
    return D3D_OK


def _device_GetVertexShaderConstantF(
    p, this, StartRegister, pConstantData, Vector4fCount
):
    return D3D_OK


def _device_SetVertexShaderConstantI(
    p, this, StartRegister, pConstantData, Vector4iCount
):
    return D3D_OK


def _device_GetVertexShaderConstantI(
    p, this, StartRegister, pConstantData, Vector4iCount
):
    return D3D_OK


def _device_SetVertexShaderConstantB(p, this, StartRegister, pConstantData, BoolCount):
    return D3D_OK


def _device_GetVertexShaderConstantB(p, this, StartRegister, pConstantData, BoolCount):
    return D3D_OK


def _device_SetStreamSource(p, this, StreamNumber, pStreamData, OffsetInBytes, Stride):
    return D3D_OK


def _device_GetStreamSource(
    p, this, StreamNumber, ppStreamData, pOffsetInBytes, pStride
):
    return D3D_OK


def _device_SetIndices(p, this, pIndexData):
    return D3D_OK


def _device_GetIndices(p, this, ppIndexData):
    return D3D_OK


def _device_CreatePixelShader(p, this, pFunction, ppShader):
    return D3D_OK


def _device_SetPixelShader(p, this, pShader):
    return D3D_OK


def _device_GetPixelShader(p, this, ppShader):
    return D3D_OK


def _device_SetPixelShaderConstantF(
    p, this, StartRegister, pConstantData, Vector4fCount
):
    return D3D_OK


def _device_GetPixelShaderConstantF(
    p, this, StartRegister, pConstantData, Vector4fCount
):
    return D3D_OK


def _device_SetPixelShaderConstantI(
    p, this, StartRegister, pConstantData, Vector4iCount
):
    return D3D_OK


def _device_GetPixelShaderConstantI(
    p, this, StartRegister, pConstantData, Vector4iCount
):
    return D3D_OK


def _device_SetPixelShaderConstantB(p, this, StartRegister, pConstantData, BoolCount):
    return D3D_OK


def _device_GetPixelShaderConstantB(p, this, StartRegister, pConstantData, BoolCount):
    return D3D_OK


def _device_DrawRectPatch(p, this, Handle, pNumSegs, pRectPatchInfo):
    return D3D_OK


def _device_DrawTriPatch(p, this, Handle, pNumSegs, pTriPatchInfo):
    return D3D_OK


def _device_DeletePatch(p, this, Handle):
    return D3D_OK


def _device_CreateQuery(p, this, Type, ppQuery):
    return D3D_OK


# Register the main exports
@dll_d3d9(1, name="Direct3DCreate9")
def Direct3DCreate9_dll(p, SDKVersion):
    return Direct3DCreate9(p, SDKVersion)


@dll_d3d9(2, name="Direct3DCreate9Ex")
def Direct3DCreate9Ex_dll(p, SDKVersion, ppD3D):
    return Direct3DCreate9Ex(p, SDKVersion, ppD3D)
