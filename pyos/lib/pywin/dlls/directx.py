# DirectX for Windows programs, in Python: DirectDraw 7 (ddraw.dll),
# Direct3D 9 (d3d9.dll), DirectInput 8 (dinput8.dll), DirectSound 8
# (dsound.dll) and XInput (xinput1_3, xinput1_4, xinput9_1_0).
#
# As in Wine (dlls/ddraw, dlls/d3d9, dlls/dinput, dlls/dsound, LGPL 2.1, see
# THIRD_PARTY.md) these are COM objects; the order of their methods is
# Windows' (pywin/dx_interfaces.py, read from Wine's headers by
# tools/mkdxtables.py). What a program draws ends in its window; keys and
# the mouse come from the desktop; sound goes to the sound card.
#
# A proof of concept: DirectDraw surfaces (Lock, Blt, BltFast, Flip), Direct3D
# 9 Clear / Present and pre-transformed coloured triangles (DrawPrimitiveUP),
# the keyboard and the mouse, DirectSound buffers. Methods not written here
# answer E_NOTIMPL.
import struct
import pygame
from pywin import mem
from pywin.com import ComClass, S_OK, E_NOTIMPL
from pywin.dx_interfaces import TABLES
from pywin.dlls import Dll

dll_ddraw = Dll("ddraw")
dll_d3d9 = Dll("d3d9")
dll_dinput8 = Dll("dinput8")
dll_dsound = Dll("dsound")
dll_xinput = Dll("xinput1_3")

DDERR_GENERIC, D3DERR_INVALIDCALL, E_FAIL = 0x80004005, 0x8876086C, 0x80004005
ERROR_DEVICE_NOT_CONNECTED = 1167


def _window(p, hwnd):
    from pywin.dlls import user32
    return user32._wnd(p, hwnd) if hwnd else None


def _present(p, hwnd, surf):
    """Put a picture in a program's window (as SwapBuffers does for OpenGL)."""
    wnd = _window(p, hwnd)
    if wnd is None or getattr(wnd, "surface", None) is None:
        return
    target = wnd.surface
    if surf.get_size() != target.get_size():
        surf = pygame.transform.scale(surf, target.get_size())
    target.blit(surf, (0, 0))
    top = wnd
    while top.parent is not None and top.style & 0x40000000:
        top = top.parent
    top.changed = True


def _client_size(p, hwnd, w, h):
    wnd = _window(p, hwnd)
    if (not w or not h) and wnd is not None and getattr(wnd, "surface", None) is not None:
        return wnd.surface.get_size()
    return w or 640, h or 480


def _argb(c):
    return ((c >> 16) & 255, (c >> 8) & 255, c & 255)


def _f(bits):
    return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]


def _rect(addr):
    if not addr:
        return None
    l, t, r, b = struct.unpack("<iiii", mem.read(addr, 16))
    return pygame.Rect(l, t, r - l, b - t)


# ==== DirectDraw 7 ====

DDSCAPS_BACKBUFFER, DDSCAPS_PRIMARYSURFACE, DDSCAPS_FLIP = 0x4, 0x200, 0x10
DDSD_CAPS, DDSD_HEIGHT, DDSD_WIDTH, DDSD_PITCH, DDSD_BACKBUFFERCOUNT, DDSD_PIXELFORMAT = 1, 2, 4, 8, 0x20, 0x1000
DDBLT_COLORFILL, DDBLT_WAIT = 0x400, 0x01000000
SD2_SIZE = 136                                # DDSURFACEDESC2 on x64


class DDSurface(ComClass):
    INTERFACES = [(("06675a80-3b9b-11d2-b92f-00609797ea5b",), TABLES["IDirectDrawSurface7"])]

    def __init__(self, p, dd, w, h, primary=False):
        ComClass.__init__(self, p)
        self.dd, self.w, self.h, self.primary = dd, w, h, primary
        self.pitch = w * 4
        self.mem = p.heap.alloc(self.pitch * h)
        mem.zero(self.mem, self.pitch * h)
        self.back = None

    def picture(self):
        """The pixels as a pygame Surface (X8R8G8B8 is B G R x in memory, as pygame keeps them)."""
        s = pygame.Surface((self.w, self.h))
        s._buf[:] = mem.read(self.mem, self.pitch * self.h)
        return s

    def put_picture(self, s, at=(0, 0)):
        x0, y0 = at
        w, h = s.get_size()
        for row in range(h):
            y = y0 + row
            if 0 <= y < self.h:
                x = max(0, x0)
                n = min(w - (x - x0), self.w - x)
                if n > 0:
                    src = (row * w + (x - x0)) * 4
                    mem.write(self.mem + y * self.pitch + x * 4, bytes(s._buf[src:src + n * 4]))

    def show(self):
        if self.primary:
            _present(self.p, self.dd.hwnd, self.picture())

    def describe(self, desc):
        mem.zero(desc, SD2_SIZE)
        mem.put32(desc, SD2_SIZE)
        mem.put32(desc + 4, DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PITCH | DDSD_PIXELFORMAT)
        mem.put32(desc + 8, self.h)
        mem.put32(desc + 12, self.w)
        mem.put32(desc + 16, self.pitch)
        pf = desc + 80
        mem.put32(pf, 32)
        mem.put32(pf + 4, 0x40)                     # DDPF_RGB
        mem.put32(pf + 12, 32)
        mem.put32(pf + 16, 0xFF0000)
        mem.put32(pf + 20, 0xFF00)
        mem.put32(pf + 24, 0xFF)
        mem.put32(desc + 112, DDSCAPS_PRIMARYSURFACE if self.primary else 0x40)   # DDSCAPS_OFFSCREENPLAIN

    def GetSurfaceDesc(self, iface, desc):
        self.describe(desc)
        return S_OK

    def Lock(self, iface, rect, desc, flags, event):
        self.describe(desc)
        r = _rect(rect)
        addr = self.mem + ((r.y * self.pitch + r.x * 4) if r else 0)
        mem.put64(desc + 40, addr)                  # lpSurface
        return S_OK

    def Unlock(self, iface, rect):
        self.show()
        return S_OK

    def GetAttachedSurface(self, iface, caps, out):
        if self.back is None:
            return 0x887600FF                       # DDERR_NOTFOUND
        mem.put64(out, self.back.addr)
        self.back.refs += 1
        return S_OK

    def Flip(self, iface, target, flags):
        if self.back is not None:
            mem.write(self.mem, mem.read(self.back.mem, self.pitch * self.h))
        self.show()
        return S_OK

    def Blt(self, iface, dest_rect, src, src_rect, flags, fx):
        dr = _rect(dest_rect) or pygame.Rect(0, 0, self.w, self.h)
        if flags & DDBLT_COLORFILL and fx:
            color = mem.u32(fx + 104)               # DDBLTFX.dwFillColor
            pic = self.picture()
            pic.fill(_argb(color), dr)
            self.put_picture(pic)
        elif src:
            other = self.p.state.get("com", {}).get(src)
            if other is None:
                return DDERR_GENERIC
            o = other[0]
            sr = _rect(src_rect) or pygame.Rect(0, 0, o.w, o.h)
            part = o.picture().subsurface(sr) if hasattr(pygame.Surface, "subsurface") else o.picture()
            if part.get_size() != dr.size:
                part = pygame.transform.scale(part, dr.size)
            self.put_picture(part, dr.topleft)
        self.show()
        return S_OK

    def BltFast(self, iface, x, y, src, src_rect, trans):
        other = self.p.state.get("com", {}).get(src)
        if other is None:
            return DDERR_GENERIC
        o = other[0]
        sr = _rect(src_rect) or pygame.Rect(0, 0, o.w, o.h)
        pic = o.picture()
        part = pygame.Surface(sr.size)
        part.blit(pic, (0, 0), sr)
        self.put_picture(part, (x if x < 0x80000000 else x - (1 << 32), y if y < 0x80000000 else y - (1 << 32)))
        self.show()
        return S_OK

    def IsLost(self, iface):
        return S_OK

    def Restore(self, iface):
        return S_OK

    def SetClipper(self, iface, clipper):
        return S_OK

    def SetColorKey(self, iface, flags, key):
        return S_OK

    def GetPixelFormat(self, iface, pf):
        mem.zero(pf, 32)
        mem.put32(pf, 32)
        mem.put32(pf + 4, 0x40)
        mem.put32(pf + 12, 32)
        mem.put32(pf + 16, 0xFF0000)
        mem.put32(pf + 20, 0xFF00)
        mem.put32(pf + 24, 0xFF)
        return S_OK


class DDClipper(ComClass):
    INTERFACES = [(("6c14db85-a733-11ce-a521-0020af0be560",), TABLES["IDirectDrawClipper"])]

    def SetHWnd(self, iface, flags, hwnd):
        return S_OK


class DirectDraw(ComClass):
    INTERFACES = [(("15e65ec0-3b9c-11d2-b92f-00609797ea5b", "6c14db80-a733-11ce-a521-0020af0be560",
                    "b3a6f3e0-2b43-11cf-a2de-00aa00b93356", "9c59509a-39bd-11d1-8c4a-00c04fd930c5"),
                   TABLES["IDirectDraw7"])]

    def __init__(self, p):
        ComClass.__init__(self, p)
        self.hwnd = 0
        self.mode = (640, 480)

    def SetCooperativeLevel(self, iface, hwnd, flags):
        self.hwnd = hwnd
        return S_OK

    def SetDisplayMode(self, iface, w, h, bpp, *rest):
        self.mode = (w, h)
        return S_OK

    def RestoreDisplayMode(self, iface):
        return S_OK

    def GetDisplayMode(self, iface, desc):
        s = DDSurface.__new__(DDSurface)
        s.w, s.h, s.pitch, s.primary = self.mode[0], self.mode[1], self.mode[0] * 4, True
        DDSurface.describe(s, desc)
        return S_OK

    def CreateSurface(self, iface, desc, out, outer):
        flags = mem.u32(desc + 4)
        caps = mem.u32(desc + 112) if mem.u32(desc) >= SD2_SIZE else mem.u32(desc + 104)
        primary = bool(caps & DDSCAPS_PRIMARYSURFACE)
        if primary:
            w, h = _client_size(self.p, self.hwnd, *self.mode) if self.hwnd else self.mode
        else:
            w = mem.u32(desc + 12) if flags & DDSD_WIDTH else self.mode[0]
            h = mem.u32(desc + 8) if flags & DDSD_HEIGHT else self.mode[1]
        surf = DDSurface(self.p, self, w, h, primary)
        if primary and flags & DDSD_BACKBUFFERCOUNT and mem.u32(desc + 20):
            surf.back = DDSurface(self.p, self, w, h)
        mem.put64(out, surf.addr)
        return S_OK

    def CreateClipper(self, iface, flags, out, outer):
        mem.put64(out, DDClipper(self.p).addr)
        return S_OK

    def WaitForVerticalBlank(self, iface, flags, event):
        import time
        time.sleep_ms(16)
        return S_OK

    def GetCaps(self, iface, hal, hel):
        for caps in (hal, hel):
            if caps:
                size = mem.u32(caps) or 380
                mem.zero(caps + 4, size - 4)
        return S_OK

    def TestCooperativeLevel(self, iface):
        return S_OK

    def GetAvailableVidMem(self, iface, caps, total, free):
        for a in (total, free):
            if a:
                mem.put32(a, 64 << 20)
        return S_OK


@dll_ddraw(4)
def DirectDrawCreateEx(p, guid, out, iid, outer):
    dd = DirectDraw(p)
    return dd.QueryInterface(0, iid, out) if iid else (mem.put64(out, dd.addr), S_OK)[1]


@dll_ddraw(3)
def DirectDrawCreate(p, guid, out, outer):
    mem.put64(out, DirectDraw(p).addr)
    return S_OK


@dll_ddraw(3)
def DirectDrawCreateClipper(p, flags, out, outer):
    mem.put64(out, DDClipper(p).addr)
    return S_OK


# ==== Direct3D 9 ====

D3DCLEAR_TARGET = 1
D3DPT_POINTLIST, D3DPT_LINELIST, D3DPT_LINESTRIP, D3DPT_TRIANGLELIST, D3DPT_TRIANGLESTRIP, D3DPT_TRIANGLEFAN = \
    1, 2, 3, 4, 5, 6
D3DFVF_XYZRHW, D3DFVF_DIFFUSE = 0x004, 0x040


class D3DDevice(ComClass):
    INTERFACES = [(("d0223b96-bf7a-43fd-92bd-a43b0d82b9eb",), TABLES["IDirect3DDevice9"])]

    def __init__(self, p, hwnd, w, h):
        ComClass.__init__(self, p)
        self.hwnd = hwnd
        self.w, self.h = _client_size(p, hwnd, w, h)
        self.back = pygame.Surface((self.w, self.h))
        self.fvf = 0

    def TestCooperativeLevel(self, iface):
        return S_OK

    def Reset(self, iface, params):
        w, h = mem.u32(params), mem.u32(params + 4)
        self.w, self.h = _client_size(self.p, self.hwnd, w, h)
        self.back = pygame.Surface((self.w, self.h))
        return S_OK

    def Clear(self, iface, count, rects, flags, color, z, stencil):
        if flags & D3DCLEAR_TARGET:
            if count and rects:
                for i in range(count):
                    r = _rect(rects + 16 * i)
                    self.back.fill(_argb(color), r)
            else:
                self.back.fill(_argb(color))
        return S_OK

    def BeginScene(self, iface):
        return S_OK

    def EndScene(self, iface):
        return S_OK

    def Present(self, iface, src, dst, hwnd, dirty):
        _present(self.p, hwnd or self.hwnd, self.back)
        return S_OK

    def SetFVF(self, iface, fvf):
        self.fvf = fvf
        return S_OK

    def GetFVF(self, iface, out):
        mem.put32(out, self.fvf)
        return S_OK

    def DrawPrimitiveUP(self, iface, kind, count, data, stride):
        """Pre-transformed, coloured vertices (D3DFVF_XYZRHW | D3DFVF_DIFFUSE): drawn as they are."""
        if not (self.fvf & D3DFVF_XYZRHW):
            return S_OK                                 # 3D vertices need the transforms: not yet
        color_at = 16 if self.fvf & D3DFVF_DIFFUSE else -1
        if kind in (D3DPT_TRIANGLELIST, D3DPT_TRIANGLESTRIP, D3DPT_TRIANGLEFAN):
            n = count + 2 if kind != D3DPT_TRIANGLELIST else count * 3
        elif kind in (D3DPT_LINELIST,):
            n = count * 2
        elif kind == D3DPT_LINESTRIP:
            n = count + 1
        else:
            n = count
        verts = []
        for i in range(n):
            at = data + i * stride
            x, y = struct.unpack("<ff", mem.read(at, 8))
            c = mem.u32(at + color_at) if color_at >= 0 else 0xFFFFFFFF
            verts.append(((int(x), int(y)), _argb(c)))
        tris = []
        if kind == D3DPT_TRIANGLELIST:
            tris = [verts[i:i + 3] for i in range(0, len(verts) - 2, 3)]
        elif kind == D3DPT_TRIANGLESTRIP:
            tris = [verts[i:i + 3] for i in range(len(verts) - 2)]
        elif kind == D3DPT_TRIANGLEFAN:
            tris = [[verts[0], verts[i], verts[i + 1]] for i in range(1, len(verts) - 1)]
        for t in tris:
            color = tuple(sum(v[1][k] for v in t) // 3 for k in range(3))
            pygame.draw.polygon(self.back, color, [v[0] for v in t])
        if kind == D3DPT_LINELIST:
            for i in range(0, len(verts) - 1, 2):
                pygame.draw.line(self.back, verts[i][1], verts[i][0], verts[i + 1][0])
        elif kind == D3DPT_LINESTRIP:
            for i in range(len(verts) - 1):
                pygame.draw.line(self.back, verts[i][1], verts[i][0], verts[i + 1][0])
        elif kind == D3DPT_POINTLIST:
            for pos, c in verts:
                self.back.set_at(pos, c)
        return S_OK

    def GetDeviceCaps(self, iface, caps):
        mem.zero(caps, 304)
        return S_OK

    def GetViewport(self, iface, vp):
        mem.write(vp, struct.pack("<IIIIff", 0, 0, self.w, self.h, 0.0, 1.0))
        return S_OK


def _no_op(self, iface, *args):
    return S_OK


for _name in ("SetRenderState", "SetTransform", "SetTexture", "SetTextureStageState", "SetSamplerState",
              "SetViewport", "SetMaterial", "SetLight", "LightEnable", "SetVertexShader", "SetPixelShader",
              "SetStreamSource", "SetIndices", "SetVertexDeclaration", "SetScissorRect", "SetDialogBoxMode",
              "SetCursorProperties", "ShowCursor", "SetGammaRamp"):
    setattr(D3DDevice, _name, _no_op)


class Direct3D9(ComClass):
    INTERFACES = [(("81bdcbca-64d4-426d-ae8d-ad0147f4275c",), TABLES["IDirect3D9"])]

    def GetAdapterCount(self, iface):
        return 1

    def GetAdapterIdentifier(self, iface, adapter, flags, ident):
        mem.zero(ident, 1100)
        mem.put_cstr(ident, "pywin.d3d9")
        mem.put_cstr(ident + 512, "SnakeyOS software renderer (PyWin)")
        return S_OK

    def GetAdapterModeCount(self, iface, adapter, fmt):
        return 1

    def _mode(self, out):
        from desktop import theme
        w, h = theme.SCREEN
        mem.write(out, struct.pack("<IIII", w, h, 60, 22))       # D3DFMT_X8R8G8B8

    def EnumAdapterModes(self, iface, adapter, fmt, mode, out):
        self._mode(out)
        return S_OK

    def GetAdapterDisplayMode(self, iface, adapter, out):
        self._mode(out)
        return S_OK

    def CheckDeviceType(self, iface, *args):
        return S_OK

    def CheckDeviceFormat(self, iface, *args):
        return S_OK

    def CheckDeviceMultiSampleType(self, iface, *args):
        return S_OK

    def CheckDepthStencilMatch(self, iface, *args):
        return S_OK

    def GetDeviceCaps(self, iface, adapter, kind, caps):
        mem.zero(caps, 304)
        return S_OK

    def GetAdapterMonitor(self, iface, adapter):
        return 1

    def CreateDevice(self, iface, adapter, kind, focus, flags, params, out):
        w, h = mem.u32(params), mem.u32(params + 4)
        hwnd = mem.u64(params + 32) or focus
        dev = D3DDevice(self.p, hwnd, w, h)
        mem.put32(params, dev.w)
        mem.put32(params + 4, dev.h)
        mem.put64(out, dev.addr)
        return S_OK


@dll_d3d9(1)
def Direct3DCreate9(p, sdk):
    return Direct3D9(p).addr


@dll_d3d9(2)
def Direct3DCreate9Ex(p, sdk, out):
    mem.put64(out, Direct3D9(p).addr)
    return S_OK


# ==== DirectInput 8 ====

GUID_SYSKEYBOARD = "6f1d2b61-d5a0-11cf-bfc7-444553540000"
GUID_SYSMOUSE = "6f1d2b60-d5a0-11cf-bfc7-444553540000"
# Windows virtual keys -> DirectInput key codes (DIK_*), the common ones
VK_TO_DIK = {0x1B: 0x01, 0x0D: 0x1C, 0x20: 0x39, 0x08: 0x0E, 0x09: 0x0F, 0x10: 0x2A, 0x11: 0x1D, 0x12: 0x38,
             0x25: 0xCB, 0x26: 0xC8, 0x27: 0xCD, 0x28: 0xD0, 0x2D: 0xD2, 0x2E: 0xD3, 0x24: 0xC7, 0x23: 0xCF,
             0x21: 0xC9, 0x22: 0xD1}
for _i, _d in enumerate((0x0B, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A)):
    VK_TO_DIK[0x30 + _i] = _d
for _c, _d in zip("QWERTYUIOP", range(0x10, 0x1A)):
    VK_TO_DIK[ord(_c)] = _d
for _c, _d in zip("ASDFGHJKL", range(0x1E, 0x27)):
    VK_TO_DIK[ord(_c)] = _d
for _c, _d in zip("ZXCVBNM", range(0x2C, 0x33)):
    VK_TO_DIK[ord(_c)] = _d
for _i in range(10):
    VK_TO_DIK[0x70 + _i] = 0x3B + _i                     # F1..F10


class InputDevice(ComClass):
    INTERFACES = [(("54d41081-dc15-4833-a41b-748f73a38179", "54d41080-dc15-4833-a41b-748f73a38179"),
                   TABLES["IDirectInputDevice8W"])]

    def __init__(self, p, kind):
        ComClass.__init__(self, p)
        self.kind = kind
        self.last_mouse = None

    def SetDataFormat(self, iface, fmt):
        return S_OK

    def SetCooperativeLevel(self, iface, hwnd, flags):
        return S_OK

    def SetProperty(self, iface, prop, header):
        return S_OK

    def Acquire(self, iface):
        return S_OK

    def Unacquire(self, iface):
        return S_OK

    def Poll(self, iface):
        return S_OK

    def GetDeviceState(self, iface, size, data):
        ui = self.p.ui
        mem.zero(data, size)
        if self.kind == "keyboard":
            for vk in getattr(ui, "keys_down", ()):
                dik = VK_TO_DIK.get(vk)
                if dik is not None and dik < size:
                    mem.put8(data + dik, 0x80)
            return S_OK
        x, y = ui.mouse() if hasattr(ui, "mouse") else (0, 0)
        if self.last_mouse is None:
            self.last_mouse = (x, y)
        dx, dy = x - self.last_mouse[0], y - self.last_mouse[1]
        self.last_mouse = (x, y)
        mem.put32(data, dx & 0xFFFFFFFF)
        mem.put32(data + 4, dy & 0xFFFFFFFF)
        try:
            buttons = pygame.mouse.get_pressed()
        except Exception:
            buttons = (0, 0, 0)
        for i, b in enumerate(buttons[:3]):
            if b and 12 + i < size:
                mem.put8(data + 12 + i, 0x80)
        return S_OK

    def GetDeviceData(self, iface, size, data, count, flags):
        if count:
            mem.put32(count, 0)
        return S_OK


class DirectInput8(ComClass):
    INTERFACES = [(("bf798031-483a-4da2-aa99-5d64ed369700", "bf798030-483a-4da2-aa99-5d64ed369700"),
                   TABLES["IDirectInput8W"])]

    def CreateDevice(self, iface, guid, out, outer):
        from pywin import winpaths
        which = winpaths.guid_text(guid)
        if which == GUID_SYSKEYBOARD:
            dev = InputDevice(self.p, "keyboard")
        elif which == GUID_SYSMOUSE:
            dev = InputDevice(self.p, "mouse")
        else:
            mem.put64(out, 0)
            return 0x80040154                           # REGDB_E_CLASSNOTREG: no such device
        mem.put64(out, dev.addr)
        return S_OK

    def EnumDevices(self, iface, kind, callback, ref, flags):
        return S_OK

    def GetDeviceStatus(self, iface, guid):
        return S_OK


@dll_dinput8(5)
def DirectInput8Create(p, inst, version, iid, out, outer):
    di = DirectInput8(p)
    return di.QueryInterface(0, iid, out)


# ==== XInput: no game pads in SnakeyOS yet ====

@dll_xinput(2)
def XInputGetState(p, index, state):
    return ERROR_DEVICE_NOT_CONNECTED


@dll_xinput(2)
def XInputSetState(p, index, vibration):
    return ERROR_DEVICE_NOT_CONNECTED


@dll_xinput(3)
def XInputGetCapabilities(p, index, flags, caps):
    return ERROR_DEVICE_NOT_CONNECTED


@dll_xinput(1)
def XInputEnable(p, enable):
    return 0


# ==== DirectSound 8 ====

DSBCAPS_PRIMARYBUFFER, DSBPLAY_LOOPING = 0x1, 0x1


class SoundBuffer(ComClass):
    INTERFACES = [(("279afa85-4981-11ce-a521-0020af0be560", "6825a449-7524-4d82-920f-50e36ab3ab1e"),
                   TABLES["IDirectSoundBuffer"])]

    def __init__(self, p, size, rate, channels, bits, primary):
        ComClass.__init__(self, p)
        self.size = size
        self.mem = p.heap.alloc(max(16, size))
        mem.zero(self.mem, max(16, size))
        self.rate, self.channels, self.bits = rate, channels, bits
        self.primary = primary
        self.playing = False
        self.looping = False
        self.read = 0                                     # where the next piece for the card comes from

    def Lock(self, iface, offset, nbytes, p1, n1, p2, n2, flags):
        if flags & 0x2:                                   # DSBLOCK_ENTIREBUFFER
            offset, nbytes = 0, self.size
        offset %= max(1, self.size)
        first = min(nbytes, self.size - offset)
        mem.put64(p1, self.mem + offset)
        mem.put32(n1, first)
        if p2:
            mem.put64(p2, self.mem if nbytes > first else 0)
        if n2:
            mem.put32(n2, nbytes - first)
        return S_OK

    def Unlock(self, iface, *args):
        return S_OK

    def _feed(self, nbytes):
        try:
            from kernel import sound
        except ImportError:
            return
        if sound.card is None:
            return
        out = bytearray()
        while nbytes > 0:
            take = min(nbytes, self.size - self.read)
            out += mem.read(self.mem + self.read, take)
            self.read = (self.read + take) % self.size
            nbytes -= take
            if self.read == 0 and not self.looping:
                self.playing = False
                break
        if out:
            sound.feed(bytes(out), self.rate, self.channels, self.bits)

    def Play(self, iface, reserved, priority, flags):
        if self.primary:
            return S_OK
        self.playing = True
        self.looping = bool(flags & DSBPLAY_LOOPING)
        self._feed(self.size if not self.looping else min(self.size, self.rate * self.channels * self.bits // 8 // 5))
        return S_OK

    def Stop(self, iface):
        self.playing = False
        return S_OK

    def GetCurrentPosition(self, iface, play, write):
        # a looping buffer is fed from here: programs ask often while it plays
        if self.playing and self.looping:
            try:
                from kernel import sound
                if sound.card is not None and sound.queued_seconds() < 0.15:
                    self._feed(self.rate * self.channels * self.bits // 8 // 10)
            except ImportError:
                pass
        if play:
            mem.put32(play, self.read)
        if write:
            mem.put32(write, self.read)
        return S_OK

    def GetStatus(self, iface, status):
        mem.put32(status, (1 if self.playing else 0) | (4 if self.looping else 0))
        return S_OK

    def SetCurrentPosition(self, iface, pos):
        self.read = pos % max(1, self.size)
        return S_OK

    def GetFormat(self, iface, fmt, size, written):
        block = self.channels * self.bits // 8
        if fmt and size >= 16:
            mem.write(fmt, struct.pack("<HHIIHH", 1, self.channels, self.rate, self.rate * block, block, self.bits))
        if written:
            mem.put32(written, 18)
        return S_OK

    def SetFormat(self, iface, fmt):
        self.channels, self.rate = mem.u16(fmt + 2), mem.u32(fmt + 4)
        self.bits = mem.u16(fmt + 14)
        return S_OK


for _name in ("SetVolume", "SetPan", "SetFrequency", "Restore"):
    setattr(SoundBuffer, _name, _no_op)


class DirectSound(ComClass):
    INTERFACES = [(("c50a7e93-f395-4834-9ef6-7fa99de50966", "279afa83-4981-11ce-a521-0020af0be560"),
                   TABLES["IDirectSound8"])]

    def SetCooperativeLevel(self, iface, hwnd, level):
        return S_OK

    def CreateSoundBuffer(self, iface, desc, out, outer):
        flags, nbytes = mem.u32(desc + 4), mem.u32(desc + 8)
        fmt = mem.u64(desc + 16)
        rate, channels, bits = 22050, 2, 16
        if fmt:
            channels, rate, bits = mem.u16(fmt + 2), mem.u32(fmt + 4), mem.u16(fmt + 14)
        try:
            from kernel import sound
            if sound.card is None:
                sound.init()
        except Exception:
            pass
        buf = SoundBuffer(self.p, nbytes, rate, channels, bits, bool(flags & DSBCAPS_PRIMARYBUFFER))
        mem.put64(out, buf.addr)
        return S_OK

    def GetCaps(self, iface, caps):
        size = mem.u32(caps) or 96
        mem.zero(caps + 4, size - 4)
        return S_OK

    def Initialize(self, iface, guid):
        return S_OK

    def SetSpeakerConfig(self, iface, config):
        return S_OK


@dll_dsound(3)
def DirectSoundCreate8(p, guid, out, outer):
    mem.put64(out, DirectSound(p).addr)
    return S_OK


@dll_dsound(3)
def DirectSoundCreate(p, guid, out, outer):
    return DirectSoundCreate8(p, guid, out, outer)


dll = dll_ddraw
