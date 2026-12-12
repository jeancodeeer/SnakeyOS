"""PyWin and OpenGL checks: boot PyKernel + SnakeyOS in QEMU, run the example
Windows programs and draw with OpenGL into a Surface.

    python tools/test_pywin.py
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402
from run import make_disk  # noqa: E402

check = T.check

GL_SCRIPT = r"""
import pygame
from OpenGL import context
from OpenGL.GL import *
from OpenGL.GLU import *
surf = pygame.Surface((64, 64))
context.attach(surf)
glClearColor(0, 0, 1, 1)
glEnable(GL_DEPTH_TEST)
glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
glMatrixMode(GL_PROJECTION); gluPerspective(60, 1, 0.1, 10); glMatrixMode(GL_MODELVIEW)
glTranslatef(0, 0, -3)
glBegin(GL_QUADS); glColor3f(1, 0, 0)
for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)): glVertex3f(x, y, 0)
glEnd()
glBegin(GL_TRIANGLES); glColor3f(0, 1, 0)
for x, y in ((-0.3, -0.3), (0.3, -0.3), (0, 0.3)): glVertex3f(x, y, -1)
glEnd()
gl = (tuple(surf.get_at((32, 32))[:3]), tuple(surf.get_at((2, 2))[:3]))
"""


# Winsock and DirectX called the way a program calls them, all in Python
DXNET_SCRIPT = r"""
import struct, pywin
from pywin import mem, process
from pywin.dlls import module
for n in ('ws2_32','ddraw','urlmon','winhttp','wininet','d3d9','dinput8','dsound','xinput1_4'): module(n)
p = process.Process('/share/pywin/ejemplos/hola.exe', cwd='/disk')
from pywin.dlls import ws2_32 as W, directx as D
b = p.heap.alloc(512)
r = [W.WSAStartup(p, 0x202, b), hex(W.htons(p, 0x1234)), hex(W.inet_addr(p, (mem.put_cstr(b+400, '10.0.2.2'), b+400)[1]))]
s = W.socket(p, 2, 1, 6); r.append(s not in (0, 0xFFFFFFFFFFFFFFFF)); r.append(W.closesocket(p, s))
d3d = D.Direct3D9(p); par = p.heap.alloc(64); mem.zero(par, 64); mem.put32(par, 64); mem.put32(par+4, 48); out = p.heap.alloc(8)
r.append(d3d.CreateDevice(0, 0, 1, 0, 0, par, out)); dev = p.state['com'][mem.u64(out)][0]
dev.Clear(0, 0, 0, 1, 0xFF0000, 0, 0); dev.SetFVF(0, 0x44)
v = p.heap.alloc(60)
for i, (x, y) in enumerate(((0, 0), (63, 0), (0, 47))): mem.write(v + 20*i, struct.pack('<ffffI', x, y, 0, 1, 0xFF00FF00))
dev.DrawPrimitiveUP(0, 4, 1, v, 20); r.append(tuple(dev.back.get_at((5, 5))[:3])); r.append(tuple(dev.back.get_at((60, 45))[:3]))
dd = D.DirectDraw(p); desc = p.heap.alloc(136); mem.zero(desc, 136); mem.put32(desc, 136); mem.put32(desc+4, 7); mem.put32(desc+8, 4); mem.put32(desc+12, 4); mem.put32(desc+112, 0x40)
r.append(dd.CreateSurface(0, desc, out, 0)); sf = p.state['com'][mem.u64(out)][0]
r.append(sf.Lock(0, 0, desc, 0, 0)); mem.put32(mem.u64(desc+40), 0x123456); sf.Unlock(0, 0); r.append(tuple(sf.picture().get_at((0, 0))[:3]))
di = D.DirectInput8(p); g = p.heap.alloc(16); from pywin.com import guid_bytes; mem.write(g, guid_bytes(D.GUID_SYSKEYBOARD))
r.append(di.CreateDevice(0, g, out, 0)); kb = p.state['com'][mem.u64(out)][0]; st = p.heap.alloc(256); r.append(kb.GetDeviceState(0, 256, st))
r.append(D.XInputGetState(p, 0, st)); ds = D.DirectSound(p); bd = p.heap.alloc(48); mem.zero(bd, 48); mem.put32(bd, 40); mem.put32(bd+8, 4000)
r.append(ds.CreateSoundBuffer(0, bd, out, 0))
print('DXNET', r)
"""


DESKTOP_SCRIPT = r"""
from desktop import wm
from pywin import host
import os
R = {}
H = {}
W = [0]
def app(title):
    for w in wm.wm.windows:
        if title in w.title:
            return w.app
def exists(path):
    try:
        return os.stat(path)[6] > 0
    except OSError:
        return False
#---
def notas_ready():
    h = H.get('notas')
    if h is None or h.p is None or 'user32' not in h.p.state or app('Notas') is None:
        return False
    from pywin.dlls import user32
    return bool(user32.state(h.p).focus)
def type_and_menu():
    from pywin.dlls import user32
    s = user32.state(H['notas'].p)
    for ch in 'Hola desde PyWin':
        s.post(s.focus, 0x102, ord(ch), 1)
    app('Notas').menu_click((12, 8))
def save():
    m = wm.wm.menu
    R['menu'] = [i[0].strip() for i in m.items if i]
    wm.wm.menu = None
    [i for i in m.items if i and 'Guardar' in i[0]][0][1]()
def answer():
    d = wm.wm.dialog
    d.field.text = '/disk/Documentos/prueba_notas.txt'
    d.done(True)
#---
def gl_drawn():
    a = app('OpenGL en PyWin')
    if a is None or getattr(a, 'wnd', None) is None or a.wnd.surface is None:
        return False
    s = a.wnd.surface
    w, h = s.get_size()
    return len(set(tuple(s.get_at((x, h // 2))[:3]) for x in range(0, w, 8))) > 4
def reg_has(word):
    try:
        return word in open('/disk/pywin/registro.json').read()
    except OSError:
        return False
def finish():
    R['file'] = open('/disk/Documentos/prueba_notas.txt').read() if exists('/disk/Documentos/prueba_notas.txt') else ''
    R['reg'] = open('/disk/pywin/registro.json').read() if exists('/disk/pywin/registro.json') else ''
    R['gl'] = gl_drawn()
    wm.wm.running = False
# Each step waits for what it needs (a slow emulator loads programs slowly)
STEPS = [(lambda: True, lambda: H.setdefault('notas', host.start('/share/pywin/ejemplos/notas.exe'))),
         (notas_ready, type_and_menu),
         (lambda: wm.wm.menu is not None, save),
         (lambda: wm.wm.dialog is not None, answer),
         (lambda: exists('/disk/Documentos/prueba_notas.txt') and reg_has('prueba_notas'), lambda: host.start('/share/pywin/ejemplos/cubo_gl.exe')),
         (gl_drawn, finish)]
def pump():
    W[0] += 250
    if STEPS and STEPS[0][0]():
        STEPS.pop(0)[1]()
    if wm.wm.running and W[0] < 150000:
        wm.SCRIPT.append((W[0], pump))
    elif wm.wm.running:
        R['stuck'] = len(STEPS)
        finish()
W[0] = 800
wm.SCRIPT = [(800, pump)]
"""


def dll_argument_counts():
    """Every Windows function written in Python says how many arguments it
    takes (@dll(n)); a wrong n crashes the program that calls it."""
    import ast
    wrong = []
    for path in sorted((ROOT / "pyos" / "lib" / "pywin" / "dlls").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.FunctionDef):
                for d in node.decorator_list:
                    if (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id.startswith("dll")
                            and d.args and isinstance(d.args[0], ast.Constant) and node.args.vararg is None
                            and len(node.args.args) - 1 != d.args[0].value):
                        wrong.append("%s:%s" % (path.name, node.name))
    return wrong


def main():
    wrong = dll_argument_counts()
    check("DLL functions take the number of arguments they declare", not wrong, wrong)
    # 32-bit test programs, written by tools/pe32.py, go into the image as /share/pywin/pruebas32
    import pe32
    extra = ROOT / "build" / "extra32"
    pe32.write_all(extra / "share" / "pywin" / "pruebas32")
    env = dict(os.environ, PYOS_EXTRA=os.pathsep.join(filter(None, [os.environ.get("PYOS_EXTRA"), str(extra)])))
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "--fs"], check=True, capture_output=True, env=env)
    m = T.Machine(make_disk(ROOT / "build" / "test-disk.img"))
    try:
        m.until(T.PROMPT, 90)
        m.cmd("import pywin", 30)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/hola.exe', ['uno'], cwd='/disk')", 60)
        check("console .exe: printf, malloc, files, a native loop", "Hola desde un .exe de Windows!" in out
              and "leido: escrito por un exe" in out and "bucle nativo: 2999998" in out, out)
        check("... and its exit code", m.cmd("pywin.process.Process('/share/pywin/ejemplos/hola.exe', cwd='/disk').run()",
                                             60).strip().endswith("7"), "")
        m.cmd("class UI(pywin.process.Console):\n    lines = ['Ana\\n', '30\\n']\n    def read_line(self):\n"
              "        return self.lines.pop(0) if self.lines else ''\n", 10)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/entrada.exe', ui=UI())", 60)
        check("scanf reads the keyboard", "Hola Ana, en 10 anos tendras 40." in out, out)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/cpp.exe')", 90)
        check("C++: STL and throw/catch", "C++ en PyWin: 1 3 5 7 9" in out and "excepcion capturada" in out, out)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/mensaje.exe')", 60)
        check("MessageBoxA (text mode)", "[PyWin] Hola desde Win32" in out, out)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/hilos.exe')", 90)
        check("threads: CreateThread, events, critical sections, WaitForMultipleObjects",
              "total = 4000 (esperado 4000), codigos = 406" in out, out)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/usadll.exe')", 60)
        check("the program's own DLL: import table, DllMain, LoadLibrary + GetProcAddress",
              "[milib.dll] cargada" in out and "suma(20, 22) = 42" in out and "contador() = 1" in out, out)
        out = m.cmd("pywin.run('/share/pywin/ejemplos/colores.exe')", 60)
        check("console colours, the registry and special folders", "registro: Numero = 7" in out
              and "Documentos: C:\\Documentos" in out and "\x1b[91m" in out, out)
        out = m.cmd("pywin.process.Process('/share/pywin/pruebas32/hola32.exe').run()", 90)
        check("32-bit: WriteConsoleA, printf with doubles and 64-bit numbers, sqrt in ST0, qsort callback",
              "Hola desde un .exe de 32 bits!" in out and "printf: 42 texto 3.14 1234567890123" in out
              and "sqrt(2) = 1.414" in out and "qsort: 10 20 30 40 50" in out, out)
        check("32-bit: SEH through FS:[0] (continue, and RtlUnwind to an __except block), a thread, exit code",
              "SEH: manejador llamado 1 vez" in out and "SEH: __except alcanzado" in out
              and "hilo: codigo 42" in out and out.strip().endswith("7"), out)
        out = m.cmd("pywin.run('/share/pywin/pruebas32/mensaje32.exe')", 60)
        check("32-bit: MessageBoxA", "[PyWin32] Hola desde Win32 de 32 bits" in out, out)
        m.cmd("class NoWindows(pywin.process.Console):\n    def open_window(self, w):\n        pass\n", 10)
        out = m.cmd("pywin.process.Process('/share/pywin/pruebas32/ventana32.exe', ui=NoWindows()).run()", 90)
        check("32-bit: a window: RegisterClassExA, WndProc callbacks, CREATESTRUCT, the message loop",
              "WM_CREATE: ancho" in out and "WM_USER: cerrando la ventana" in out and "WM_DESTROY" in out
              and "bucle de mensajes terminado: 5" in out, out)
        out = m.cmd("pywin.process.Process('/share/pywin/pruebas32/fallo32.exe').run()", 60)
        out2 = m.cmd("pywin.run('/share/pywin/ejemplos/mensaje.exe')", 60)
        check("32-bit: a CPU fault stops only the program; 64-bit programs still run after it",
              "antes del fallo" in out and "invalid opcode" in out and "[PyWin] Hola desde Win32" in out2, out + out2)
        out = m.cmd("from desktop.apps.pywin import check as c, find_programs as f; "
                    "[(p.rsplit('/', 1)[-1], c(p)['missing']) for p in f() if '/ejemplos/' in p]", 120)
        check("PyWin has every function the example programs use",
              out.count(", [])") >= 11 and "', ['" not in out, out)
        m.cmd("f = open('/disk/dxnet.py', 'w'); f.write(%r); f.close()" % DXNET_SCRIPT, 30)
        out = m.cmd("exec(open('/disk/dxnet.py').read(), {})", 120)
        check("Winsock, Direct3D 9, DirectDraw, DirectInput, XInput, DirectSound",
              "DXNET [0, '0x3412', '0x202000a', True, 0, 0, (0, 255, 0), (255, 0, 0), 0, 0, (18, 52, 86), 0, 0, 1167, 0]"
              in out, out)
        # installers unpacked by Python (pywin/installers): a Squirrel/Electron Setup.exe built on the PC
        import binascii
        import test_installers as TI
        setup = binascii.hexlify(TI.fake_squirrel_setup()).decode()
        m.cmd("import binascii; f = open('/disk/Claude Setup.exe', 'wb')", 20)
        for k in range(0, len(setup), 300):                  # short lines: the prompt's editor is slow
            m.cmd("f.write(binascii.unhexlify(%r))" % setup[k:k + 300], 20)
        m.cmd("f.close()", 20)
        out = m.cmd("from pywin import install; R2 = []; install.install('/disk/Claude Setup.exe', "
                    "lambda ok, msg: R2.append((ok, msg))); R2", 120)
        check("installer: a Squirrel (Electron) Setup.exe is unpacked and registered",
              "(True, 'Claude instalado en C:\\\\Program Files\\\\Claude" in out and "Electron" in out, out)
        # an NSIS setup (solid LZMA, decoded by compress/lzma.py's viper loop)
        TI.load_installers()
        sys.path.insert(0, str(ROOT / "tools"))
        import installer_fixtures as TF
        setup = binascii.hexlify(TF.small_nsis()).decode()
        m.cmd("f = open('/disk/miapp-setup.exe', 'wb')", 20)
        for k in range(0, len(setup), 300):
            m.cmd("f.write(binascii.unhexlify(%r))" % setup[k:k + 300], 20)
        m.cmd("f.close()", 20)
        out = m.cmd("R3 = []; install.install('/disk/miapp-setup.exe', lambda ok, msg: R3.append((ok, msg))); "
                    "R3, [s['name'] for s in install.shortcuts()], "
                    "open('/disk/Program Files/Mi App NSIS/datos/leeme.txt').read(17)", 120)
        check("installer: an NSIS setup is unpacked by Python, with its own Start menu shortcut",
              "(True, 'Mi App NSIS instalado en C:\\\\Program Files\\\\Mi App NSIS')" in out and "'Mi App'" in out
              and "Hola desde NSIS" in out, out)
        out = m.cmd("try:\n    pywin.Process('/disk/Program Files/Claude/Claude.exe')\nexcept Exception as e:\n"
                    "    print(type(e).__name__, e)\n", 60)
        # pywin.Process itself still refuses Chromium code: host.start sends Electron apps to
        # pyos/lib/electron instead (checked in tools/test_electron.py)
        check("... the machine-code loader refuses its Chromium .exe (host.start runs it with SnakeyOS's Electron)",
              "NotSupported" in out and "Chromium/Electron" in out, out)
        piece = ""
        for line in GL_SCRIPT.strip().splitlines(True):
            if len(piece) + len(line) > 400 and not line.startswith(" "):
                m.cmd("exec(%r)" % piece, 60)
                piece = ""
            piece += line
        m.cmd("exec(%r)" % piece, 60)
        out = m.cmd("gl", 20)
        check("OpenGL: depth test keeps the near quad, clear colour around it",
              "((255, 0, 0), (0, 0, 255))" in out, out)
        # on the desktop: a Win32 menu from resources, the Save dialog, and OpenGL for Windows
        for line in DESKTOP_SCRIPT.strip().split("\n#---\n"):
            m.cmd("exec(%r)" % line, 30)
        m.send(b"desktop\r")
        m.until(T.PROMPT, 240)
        m.cmd("", 10)
        out = m.cmd("R", 20)
        check("desktop: the notepad's menu (from its resources) has its items", "'Guardar como...'" in out, out)
        check("desktop: Save as dialog, file written, registry updated", "'Hola desde PyWin'" in out
              and "prueba_notas.txt" in out, out)
        check("desktop: an OpenGL program for Windows draws in its window", "'gl': True" in out, out)
    except TimeoutError as e:
        check("no timeout", False, str(e)[-1500:])
    finally:
        m.close()
    print("\n%d/%d PyWin/OpenGL checks passed" % (sum(T.CHECKS), len(T.CHECKS)))
    sys.exit(0 if all(T.CHECKS) else 1)


if __name__ == "__main__":
    main()
