"""Small 32-bit Windows programs (i386 PE), written from Python, to test
PyWin's 32-bit mode (pyos/lib/pywin/wow64.py) without a C compiler.

    python tools/pe32.py build/extra32/share/pywin/pruebas32

writes hola32.exe (console: WriteConsoleA, printf with doubles and 64-bit
numbers, sqrt in ST0, qsort calling back, SEH continue and __except,
a thread), mensaje32.exe (MessageBoxA) and ventana32.exe (a window with
its WndProc, the message loop, PostMessage, DestroyWindow, PostQuitMessage)
and fallo32.exe (a CPU fault in 32-bit code: only the program stops).

Asm is a tiny i386 assembler: raw bytes plus labels; `abs` places a 32-bit
address (with a relocation, so the loader may move the program) and `rel`
a jump/call displacement. PE puts code, data, imports and relocations in a
single section.
"""
import struct
import sys
from pathlib import Path

IMAGE_BASE = 0x00400000
SECTION_RVA = 0x1000
EAX, ECX, EDX, EBX, ESP, EBP, ESI, EDI = range(8)


class Asm:
    def __init__(self):
        self.b = bytearray()
        self.labels = {}
        self.fixups = []            # (position, kind "abs"/"rel", label, addend)
        self.imports = {}           # dll -> [names]

    # ---- building blocks ----
    def raw(self, *parts):
        for x in parts:
            self.b += bytes([x]) if isinstance(x, int) else x
        return self

    def label(self, name):
        self.labels[name] = len(self.b)

    def abs(self, label, add=0):
        self.fixups.append((len(self.b), "abs", label, add))
        self.b += bytes(4)

    def rel(self, label):
        self.fixups.append((len(self.b), "rel", label, 0))
        self.b += bytes(4)

    def imp(self, dll, name):
        """The label of the import slot for dll!name."""
        self.imports.setdefault(dll, [])
        if name not in self.imports[dll]:
            self.imports[dll].append(name)
        return "imp:%s!%s" % (dll, name)

    # ---- instructions ----
    def push(self, v):
        if isinstance(v, str):                      # push offset label
            self.raw(0x68)
            self.abs(v)
        elif -128 <= v < 128:
            self.raw(0x6A, v & 0xFF)
        else:
            self.raw(0x68, struct.pack("<I", v & 0xFFFFFFFF))

    def push_mem(self, label, add=0):               # push dword [label+add]
        self.raw(0xFF, 0x35)
        self.abs(label, add)

    def push_esp(self, disp):                       # push dword [esp+disp]
        self.raw(0xFF, 0x74, 0x24, disp)

    def call(self, dll, name):                      # call [import slot]
        self.raw(0xFF, 0x15)
        self.abs(self.imp(dll, name))

    def jmp_imp(self, dll, name):                   # jmp [import slot]
        self.raw(0xFF, 0x25)
        self.abs(self.imp(dll, name))

    def call_local(self, label):
        self.raw(0xE8)
        self.rel(label)

    def jmp(self, label):
        self.raw(0xE9)
        self.rel(label)

    def jcc(self, cc, label):                       # cc: 0x4 = e/z, 0x5 = ne/nz
        self.raw(0x0F, 0x80 | cc)
        self.rel(label)

    def mov_mem_eax(self, label, add=0):            # mov [label], eax
        self.raw(0xA3)
        self.abs(label, add)

    def mov_eax_mem(self, label, add=0):            # mov eax, [label]
        self.raw(0xA1)
        self.abs(label, add)

    def mov_r_esp(self, r, disp):                   # mov r, [esp+disp]
        self.raw(0x8B, 0x44 | r << 3, 0x24, disp)

    def cmp_eax(self, v):
        self.raw(0x3D, struct.pack("<I", v))

    def add_esp(self, n):
        self.raw(0x83, 0xC4, n)

    def ret(self, n=0):
        self.raw(0xC2, struct.pack("<H", n)) if n else self.raw(0xC3)

    def cdecl(self, dll, name, nargs):              # call, then pop the arguments ourselves
        self.call(dll, name)
        if nargs:
            self.add_esp(4 * nargs)

    # ---- data ----
    def string(self, name, text):
        self.label(name)
        self.b += text.encode() + b"\0"

    def dwords(self, name, *values):
        self.align(4)
        self.label(name)
        for v in values:
            if isinstance(v, str):
                self.abs(v)
            else:
                self.b += struct.pack("<I", v & 0xFFFFFFFF)

    def align(self, n):
        while len(self.b) % n:
            self.b += b"\0"


def pe(asm, entry, gui=False):
    """The bytes of the .exe: one section with everything, then relocations."""
    a = asm
    # import tables
    a.align(4)
    dlls = list(a.imports)
    desc_at = len(a.b)
    a.b += bytes(20 * (len(dlls) + 1))
    tables = {}
    for dll in dlls:
        names = a.imports[dll]
        ilt = len(a.b)
        a.b += bytes(4 * (len(names) + 1))
        iat = len(a.b)
        for k, n in enumerate(names):
            a.labels["imp:%s!%s" % (dll, n)] = iat + 4 * k
        a.b += bytes(4 * (len(names) + 1))
        tables[dll] = (ilt, iat)
    for dll in dlls:
        ilt, iat = tables[dll]
        for k, n in enumerate(a.imports[dll]):
            a.align(2)
            hint = len(a.b)
            a.b += b"\0\0" + n.encode() + b"\0"
            for t in (ilt, iat):
                struct.pack_into("<I", a.b, t + 4 * k, SECTION_RVA + hint)
        name_at = len(a.b)
        a.b += dll.encode() + b"\0"
        k = dlls.index(dll)
        struct.pack_into("<IIIII", a.b, desc_at + 20 * k, SECTION_RVA + ilt, 0, 0,
                         SECTION_RVA + name_at, SECTION_RVA + iat)
    # fixups and relocations
    pages = {}
    for pos, kind, label, add in a.fixups:
        target = SECTION_RVA + a.labels[label] + add
        if kind == "abs":
            struct.pack_into("<I", a.b, pos, IMAGE_BASE + target)
            rva = SECTION_RVA + pos
            pages.setdefault(rva & ~0xFFF, []).append(rva & 0xFFF)
        else:
            struct.pack_into("<i", a.b, pos, target - (SECTION_RVA + pos + 4))
    a.align(4)
    reloc_at = len(a.b)
    for page in sorted(pages):
        entries = [0x3000 | off for off in sorted(pages[page])]
        if len(entries) % 2:
            entries.append(0)
        a.b += struct.pack("<II", page, 8 + 2 * len(entries)) + struct.pack("<%dH" % len(entries), *entries)
    reloc_size = len(a.b) - reloc_at
    body = bytes(a.b)
    vsize = len(body)
    raw_size = (vsize + 0x1FF) & ~0x1FF
    image_size = SECTION_RVA + ((vsize + 0xFFF) & ~0xFFF)
    # headers
    dirs = [(0, 0)] * 16
    dirs[1] = (SECTION_RVA + desc_at, 20 * (len(dlls) + 1))
    dirs[5] = (SECTION_RVA + reloc_at, reloc_size)
    opt = struct.pack("<HBBIIIIIIIIIHHHHHHIIIIHHIIIIII",
                      0x10B, 1, 0, raw_size, 0, 0, SECTION_RVA + a.labels[entry], SECTION_RVA, SECTION_RVA,
                      IMAGE_BASE, 0x1000, 0x200, 4, 0, 0, 0, 4, 0, 0, image_size, 0x200, 0,
                      2 if gui else 3, 0x40, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    opt += b"".join(struct.pack("<II", *d) for d in dirs)
    coff = struct.pack("<HHIIIHH", 0x14C, 1, 0, 0, 0, len(opt), 0x0102)
    section = struct.pack("<8sIIIIIIHHI", b".text", vsize, SECTION_RVA, raw_size, 0x200, 0, 0, 0, 0, 0xE0000060)
    head = bytearray(0x200)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    hdr = b"PE\0\0" + coff + opt + section
    head[0x40:0x40 + len(hdr)] = hdr
    return bytes(head) + body.ljust(raw_size, b"\0")


# ---- the test programs ----

def hola32():
    a = Asm()
    K, C = "kernel32.dll", "msvcrt.dll"
    a.label("start")
    a.push(-11)
    a.call(K, "GetStdHandle")
    a.mov_mem_eax("hout")
    text = "Hola desde un .exe de 32 bits!\r\n"
    a.push(0), a.push("written"), a.push(len(text)), a.push("msg"), a.push_mem("hout")
    a.call(K, "WriteConsoleA")
    # printf: an int, a string, a double (two slots), a 64-bit number (two slots)
    a.push(0x11F), a.push(0x71FB04CB)               # 1234567890123 = 0x11F_71FB04CB
    a.push_mem("dbl", 4), a.push_mem("dbl")
    a.push("texto"), a.push(42), a.push("fmt1")
    a.cdecl(C, "printf", 7)
    # sqrt: the result comes back on the x87 stack
    a.push_mem("two", 4), a.push_mem("two")
    a.cdecl(C, "sqrt", 2)
    a.raw(0xDD, 0x1D)                               # fstp qword [res]
    a.abs("res")
    a.push_mem("res", 4), a.push_mem("res"), a.push("fmt2")
    a.cdecl(C, "printf", 3)
    # qsort: Python calls the program's comparison function back
    a.push("compare"), a.push(4), a.push(5), a.push("arr")
    a.cdecl(C, "qsort", 4)
    for k in (4, 3, 2, 1, 0):
        a.push_mem("arr", 4 * k)
    a.push("fmt3")
    a.cdecl(C, "printf", 6)
    # SEH 1: the handler says "continue execution"
    a.push("handler1")
    a.raw(0x64, 0xFF, 0x35, bytes(4))               # push fs:[0]
    a.raw(0x64, 0x89, 0x25, bytes(4))               # mov fs:[0], esp
    a.push(0), a.push(0), a.push(0), a.push(0xE0000001)
    a.call(K, "RaiseException")
    a.raw(0x64, 0x8F, 0x05, bytes(4))               # pop fs:[0]
    a.add_esp(4)
    a.push_mem("count"), a.push("fmt4")
    a.cdecl(C, "printf", 2)
    # SEH 2: the handler unwinds and jumps to the "__except" block
    a.push("handler2")
    a.raw(0x64, 0xFF, 0x35, bytes(4))
    a.raw(0x64, 0x89, 0x25, bytes(4))
    a.raw(0x89, 0x25)                               # mov [saved_esp], esp
    a.abs("saved_esp")
    a.push(0), a.push(0), a.push(0), a.push(0xE0000002)
    a.call(K, "RaiseException")
    a.push("bad")
    a.cdecl(C, "printf", 1)
    a.label("except_block")
    a.raw(0x8B, 0x25)                               # mov esp, [saved_esp]
    a.abs("saved_esp")
    a.raw(0x64, 0x8F, 0x05, bytes(4))
    a.add_esp(4)
    a.push("fmt5")
    a.cdecl(C, "printf", 1)
    # a thread: CreateThread, WaitForSingleObject, its exit code
    a.push("tid"), a.push(0), a.push(21), a.push("thread"), a.push(0), a.push(0)
    a.call(K, "CreateThread")
    a.mov_mem_eax("hthread")
    a.push(-1), a.raw(0x50)                         # push INFINITE ; push eax
    a.call(K, "WaitForSingleObject")
    a.push("code"), a.push_mem("hthread")
    a.call(K, "GetExitCodeThread")
    a.push_mem("code"), a.push("fmt6")
    a.cdecl(C, "printf", 2)
    a.push(7)
    a.call(K, "ExitProcess")

    a.label("thread")                               # DWORD WINAPI thread(void *param)
    a.push("fmt7")
    a.cdecl(C, "printf", 1)
    a.mov_r_esp(EAX, 4)
    a.raw(0x01, 0xC0)                               # add eax, eax
    a.ret(4)

    a.label("compare")                              # int compare(const int *x, const int *y)
    a.mov_r_esp(EAX, 4)
    a.raw(0x8B, 0x00)                               # mov eax, [eax]
    a.mov_r_esp(ECX, 8)
    a.raw(0x2B, 0x01)                               # sub eax, [ecx]
    a.ret()

    a.label("handler1")                             # (record, frame, context, dispatcher)
    a.raw(0xFF, 0x05)                               # inc dword [count]
    a.abs("count")
    a.raw(0x31, 0xC0)                               # ExceptionContinueExecution
    a.ret()

    a.label("handler2")
    a.mov_r_esp(EAX, 8)                             # the frame (our record)
    a.push(0), a.push(0), a.push(0), a.raw(0x50)
    a.call(K, "RtlUnwind")
    a.jmp("except_block")

    a.string("msg", text)
    a.string("texto", "texto")
    a.string("fmt1", "printf: %d %s %.2f %lld\n")
    a.string("fmt2", "sqrt(2) = %.3f\n")
    a.string("fmt3", "qsort: %d %d %d %d %d\n")
    a.string("fmt4", "SEH: manejador llamado %d vez\n")
    a.string("fmt5", "SEH: __except alcanzado\n")
    a.string("fmt6", "hilo: codigo %d\n")
    a.string("fmt7", "hola desde un hilo de 32 bits\n")
    a.string("bad", "ERROR: RaiseException ha vuelto\n")
    a.align(8)
    a.label("dbl")
    a.b += struct.pack("<d", 3.14159)
    a.label("two")
    a.b += struct.pack("<d", 2.0)
    a.label("res")
    a.b += bytes(8)
    a.dwords("arr", 50, 10, 40, 20, 30)
    a.dwords("hout", 0)
    a.dwords("written", 0)
    a.dwords("count", 0)
    a.dwords("saved_esp", 0)
    a.dwords("tid", 0)
    a.dwords("hthread", 0)
    a.dwords("code", 0)
    return pe(a, "start")


def mensaje32():
    a = Asm()
    a.label("start")
    a.push(0), a.push("caption"), a.push("text"), a.push(0)
    a.call("user32.dll", "MessageBoxA")
    a.raw(0x50)                                     # push eax (IDOK = 1)
    a.call("kernel32.dll", "ExitProcess")
    a.string("caption", "PyWin32")
    a.string("text", "Hola desde Win32 de 32 bits")
    return pe(a, "start", gui=True)


def ventana32():
    a = Asm()
    U, K, C = "user32.dll", "kernel32.dll", "msvcrt.dll"
    a.label("start")
    a.push("wc")
    a.call(U, "RegisterClassExA")
    for v in (0, 0, 0, 0, 200, 300, 0x80000000, 0x80000000, 0x00CF0000, "title", "cls", 0):
        a.push(v)
    a.call(U, "CreateWindowExA")
    a.mov_mem_eax("hwnd")
    a.push(1), a.raw(0x50)
    a.call(U, "ShowWindow")
    a.label("loop")
    a.push(0), a.push(0), a.push(0), a.push("msg")
    a.call(U, "GetMessageA")
    a.raw(0x85, 0xC0)                               # test eax, eax
    a.jcc(0x4, "done")
    a.push("msg")
    a.call(U, "TranslateMessage")
    a.push("msg")
    a.call(U, "DispatchMessageA")
    a.jmp("loop")
    a.label("done")
    a.push_mem("msg", 8), a.push("fmt_done")
    a.cdecl(C, "printf", 2)
    a.push_mem("msg", 8)
    a.call(K, "ExitProcess")

    a.label("wndproc")                              # LRESULT WINAPI wndproc(hwnd, msg, wp, lp)
    a.mov_r_esp(EAX, 8)
    for value, where in ((1, "on_create"), (0x400, "on_user"), (2, "on_destroy")):
        a.cmp_eax(value)
        a.jcc(0x4, where)
    a.jmp_imp(U, "DefWindowProcA")                  # the same arguments: DefWindowProc returns for us
    a.label("on_create")
    a.mov_r_esp(ECX, 16)                            # CREATESTRUCT *: cx is at 20
    a.raw(0xFF, 0x71, 20)                           # push dword [ecx+20]
    a.push("fmt_create")
    a.cdecl(C, "printf", 2)
    a.push(0), a.push(0), a.push(0x400)
    a.push_esp(16)                                  # hwnd (3 pushes and the return address above)
    a.call(U, "PostMessageA")
    a.raw(0x31, 0xC0)
    a.ret(16)
    a.label("on_user")
    a.push("fmt_user")
    a.cdecl(C, "printf", 1)
    a.push_esp(4)
    a.call(U, "DestroyWindow")
    a.raw(0x31, 0xC0)
    a.ret(16)
    a.label("on_destroy")
    a.push("fmt_destroy")
    a.cdecl(C, "printf", 1)
    a.push(5)
    a.call(U, "PostQuitMessage")
    a.raw(0x31, 0xC0)
    a.ret(16)

    a.string("cls", "Ventana32")
    a.string("title", "Ventana de 32 bits")
    a.string("fmt_create", "WM_CREATE: ancho %d\n")
    a.string("fmt_user", "WM_USER: cerrando la ventana\n")
    a.string("fmt_destroy", "WM_DESTROY\n")
    a.string("fmt_done", "bucle de mensajes terminado: %d\n")
    # WNDCLASSEXA: size, style, proc, extras, instance, icon, cursor, brush, menu, name, small icon
    a.dwords("wc", 48, 0, "wndproc", 0, 0, 0, 0, 0, 6, 0, "cls", 0)
    a.dwords("hwnd", 0)
    a.dwords("msg", 0, 0, 0, 0, 0, 0, 0)
    return pe(a, "start", gui=True)


def fallo32():
    """A CPU fault (ud2) in 32-bit code: PyWin must stop the program, not the machine."""
    a = Asm()
    a.label("start")
    a.push("text")
    a.cdecl("msvcrt.dll", "printf", 1)
    a.raw(0x0F, 0x0B)                               # ud2
    a.push(0)
    a.call("kernel32.dll", "ExitProcess")
    a.string("text", "antes del fallo\n")
    return pe(a, "start")


PROGRAMS = {"hola32.exe": hola32, "mensaje32.exe": mensaje32, "ventana32.exe": ventana32, "fallo32.exe": fallo32}


def write_all(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, make in PROGRAMS.items():
        (folder / name).write_bytes(make())
    return folder


if __name__ == "__main__":
    out = write_all(sys.argv[1] if len(sys.argv) > 1 else "build/extra32/share/pywin/pruebas32")
    print("written to", out)
