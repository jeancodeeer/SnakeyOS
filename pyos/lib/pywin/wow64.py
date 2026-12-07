# 32-bit Windows programs (i386), run the way 64-bit Windows runs them
# ("WOW64"): the processor stays in long mode, but the program's code runs
# in "compatibility mode", a 32-bit code segment of our own.
#
# The kernel's GDT (rust/boot.rs) only has a 64-bit code segment, so PyWin
# makes its own copy with one more entry and loads it (lgdt) only while a
# 32-bit program is on the CPU; leaving puts the kernel's back:
#
#   0x00 null   0x08 64-bit code (as the kernel's)   0x10 flat data (4 GiB)
#   0x18 32-bit code (flat, 4 GiB)
#
# 0x08 and 0x10 keep their places, so the interrupt table, the scheduler
# and every other thread work as before. In long mode an interrupt always
# runs 64-bit code and `iretq` puts CS and SS back, so a thread preempted
# in the middle of 32-bit code resumes there. Only CPU faults need care:
# the kernel turns a fault into a Python exception by changing the return
# address to its own 64-bit code, keeping CS. While a 32-bit program runs
# PyWin also loads a copy of the IDT whose fault entries first change a
# saved CS of 0x18 into 0x08, then go on to the kernel's handler.
#
# The switch, both ways:
#   enter32   save Python's registers and FPU state, load our GDT/IDT,
#             flat DS/ES/SS/FS, FS base = the thread's TEB, the program's
#             registers, then `jmp far` to 0x18:EIP
#   thunk n   (32-bit code) push n ; jmp far 0x08:leave32
#   leave32   (64-bit again) pop n, save the program's registers and FPU
#             state, the kernel's GDT/IDT back, return n to Python
#
# Then process.py does the Windows function in Python, reading its
# arguments from the 32-bit stack (stdcall or cdecl), puts the result in
# EAX (EDX:EAX for 64-bit numbers, ST0 for floating point) and goes back to
# the return address, popping the arguments for stdcall functions.
import struct
import _kernel
from kernel import mm
from pywin import mem, cpu
from pywin.cpu import RAX, RBX, RCX, RDX, RSI, RDI, RBP, RSP, R10, R11, SLOT, HOST_SAVED

LOW = 1 << 32
CODE64, DATA, CODE32 = 0x08, 0x10, 0x18
FS_BASE = 0xC0000100
FLAT_DATA = 0x00CF92000000FFFF          # base 0, limit 4 GiB, writable data, 32-bit
FLAT_CODE32 = 0x00CF9A000000FFFF        # base 0, limit 4 GiB, readable code, 32-bit (L=0, D=1)
ERROR_CODE_VECTORS = (8, 10, 11, 12, 13, 14, 17, 21, 29, 30)

# the context of one 32-bit thread (byte offsets); the general registers sit
# where cpu.py keeps them, so Registers.get(RAX) means EAX here
HOST_RSP, GUEST_ESP, NUMBER = cpu.HOST_RSP, cpu.GUEST_RSP, cpu.NUMBER
EIP = 128                       # EIP (4 bytes) then the code selector (2): what `jmp far` reads
TEB = 136
HOST_FX = 144                   # fxsave images: 512 bytes, 16-byte aligned
GUEST_FX = HOST_FX + 512
CONTEXT_SIZE = GUEST_FX + 512
REGS32 = (RAX, RBX, RCX, RDX, RSI, RDI, RBP)
THUNK_SIZE = cpu.THUNK_SIZE


def alloc_low(pages):
    """Physical (= virtual) memory below 4 GiB: a 32-bit program cannot reach above."""
    need = pages * 4096
    for r in mm.regions:
        if r[1] - r[0] >= need and r[0] + need <= LOW:
            addr = r[0]
            r[0] += need
            return addr
    raise MemoryError("PyWin: no queda memoria por debajo de 4 GB para el programa de 32 bits")


def alloc_at(addr, pages):
    """Exactly [addr, addr + pages pages) if that memory is free, else None
    (for 32-bit programs that cannot be moved from their ImageBase)."""
    end = addr + pages * 4096
    for r in mm.regions:
        if r[0] <= addr and end <= r[1]:
            if end < r[1]:
                mm.regions.append([end, r[1]])
            r[1] = addr
            return addr
    return None


# ---- machine code ----

class Code:
    def __init__(self):
        self.b = bytearray()

    def raw(self, *parts):
        for x in parts:
            self.b += x if isinstance(x, (bytes, bytearray)) else bytes([x])

    def r11(self, opcode, reg, off, rex=0x41):
        """opcode with ModRM [r11 + disp32]"""
        self.raw(rex, opcode, 0x80 | ((reg & 7) << 3) | 3, struct.pack("<i", off))

    def rip(self, opcode, reg, target):
        """opcode with ModRM [rip + to target] (absolute offsets in the block)"""
        at = len(self.b) + len(opcode) + 5
        self.raw(opcode, 0x05 | ((reg & 7) << 3), struct.pack("<i", target - at))


def _enter32(c, cur, gdtr, idtr):
    a = cpu.Asm()
    a.code = c.b                                        # both write into the same bytes
    for r in HOST_SAVED:
        a.push(r)
    a.r11_from(cur)                                     # r11 = the context in use
    a.store(HOST_RSP, RSP)
    c.r11(b"\x0f\xae", 0, HOST_FX, 0x49)                 # fxsave64 [r11+HOST_FX]
    c.r11(b"\x0f\xae", 1, GUEST_FX, 0x49)                # fxrstor64 [r11+GUEST_FX]
    c.rip(b"\x0f\x01", 2, gdtr)                         # lgdt [our GDT]
    c.rip(b"\x0f\x01", 3, idtr)                         # lidt [our IDT]
    c.raw(0xB8, struct.pack("<I", DATA))                # mov eax, 0x10
    for modrm in (0xD8, 0xC0, 0xD0, 0xE0):              # mov ds/es/ss/fs, eax: flat now
        c.raw(0x8E, modrm)
    c.raw(0xB9, struct.pack("<I", FS_BASE))             # FS base = this thread's TEB
    c.r11(b"\x8b", RAX, TEB)                            # mov eax, [r11+TEB]
    c.raw(0x31, 0xD2, 0x0F, 0x30)                       # xor edx, edx ; wrmsr
    for r in REGS32:
        a.load(r, SLOT[r])
    a.load(RSP, GUEST_ESP)
    c.r11(b"\xff", 5, EIP)                              # jmp far [r11+EIP]  (m16:32)


def _leave32(c, cur, gdtr, idtr):
    a = cpu.Asm()
    a.code = c.b
    c.raw(0x89, 0xE4)                                   # mov esp, esp: the upper half is undefined
    a.r11_from(cur)
    c.raw(0x44, 0x8B, 0x14, 0x24)                       # mov r10d, [rsp]: the thunk's number
    c.raw(0x48, 0x83, 0xC4, 0x04)                       # add rsp, 4
    a.store(NUMBER, R10)
    a.store(GUEST_ESP, RSP)
    for r in REGS32:
        c.r11(b"\x89", r, SLOT[r])                      # mov [r11+slot], r32
    c.r11(b"\x0f\xae", 0, GUEST_FX, 0x49)               # fxsave64 [r11+GUEST_FX]
    c.r11(b"\x0f\xae", 1, HOST_FX, 0x49)                # fxrstor64 [r11+HOST_FX]
    c.rip(b"\x0f\x01", 2, gdtr)                         # the kernel's GDT and IDT again
    c.rip(b"\x0f\x01", 3, idtr)
    a.load(RSP, HOST_RSP)
    for r in reversed(HOST_SAVED):
        a.pop(r)
    a.load(RAX, NUMBER)
    a.ret()


def _restore(c, gdtr, idtr):
    """After a CPU fault in 32-bit code (rdi = the context): the kernel's tables
    and Python's FPU state back."""
    c.rip(b"\x0f\x01", 2, gdtr)
    c.rip(b"\x0f\x01", 3, idtr)
    c.raw(0x48, 0x0F, 0xAE, 0x8F, struct.pack("<i", HOST_FX))     # fxrstor64 [rdi+HOST_FX]
    c.raw(0xC3)


def _fault_stub(cs_at, target):
    """cmp word [rsp+cs_at], 0x18 ; jne go ; mov word [rsp+cs_at], 0x08 ; go: jmp [kernel's handler]"""
    return (bytes([0x66, 0x83, 0x7C, 0x24, cs_at, CODE32, 0x75, 0x07,
                   0x66, 0xC7, 0x44, 0x24, cs_at, CODE64, 0x00,
                   0xFF, 0x25, 0, 0, 0, 0]) + struct.pack("<Q", target)) + b"\xcc\xcc\xcc"


# layout of the block (offsets)
CODE_ROOM = 1024
CURRENT = CODE_ROOM               # pointer to the context in use
KERNEL_GDTR, KERNEL_IDTR = CURRENT + 16, CURRENT + 32       # 10 bytes each (limit, base)
OUR_GDTR, OUR_IDTR = CURRENT + 48, CURRENT + 64
GDT = CURRENT + 128               # our GDT (up to 32 entries)
STUBS = GDT + 256                 # 32 fault stubs of 32 bytes
IDT = 4096 * 2                    # our IDT: 256 gates of 16 bytes (one page)
THUNKS = IDT + 4096


class Switch32:
    """The machine code of one 32-bit process: enter, leave, the thunks and
    the GDT/IDT copies. All of it below 4 GiB (the thunks are 32-bit code)."""

    def __init__(self, max_thunks=2048):
        self.pages = (THUNKS + max_thunks * THUNK_SIZE + 4095) // 4096
        self.base = alloc_low(self.pages)
        b = self.base
        mem.zero(b, self.pages * 4096)
        self.current = b + CURRENT
        self.thunk_base = b + THUNKS
        self.max_thunks = max_thunks
        self.count = 0
        # the kernel's GDTR and IDTR: sgdt [rdi] ; sidt [rdi+16] ; ret
        probe = bytes([0x0F, 0x01, 0x07, 0x0F, 0x01, 0x4F, 0x10, 0xC3])
        mem.write(b, probe)
        _kernel.call(b, b + KERNEL_GDTR)
        glimit, gbase = struct.unpack("<HQ", mem.read(b + KERNEL_GDTR, 10))
        ilimit, ibase = struct.unpack("<HQ", mem.read(b + KERNEL_IDTR, 10))
        # our GDT: the kernel's entries, flat data at 0x10, 32-bit code at 0x18
        n = max(4, min(32, (glimit + 1) // 8))
        gdt = bytearray(8 * n)                              # (MicroPython bytes have no ljust)
        gdt[:min(glimit + 1, 8 * n)] = mem.read(gbase, min(glimit + 1, 8 * n))
        if glimit + 1 > 8 * 3 and gdt[24:32] != bytes(8):
            raise RuntimeError("PyWin: la GDT del kernel ya usa la entrada 0x18")
        gdt[16:24] = struct.pack("<Q", FLAT_DATA)
        gdt[24:32] = struct.pack("<Q", FLAT_CODE32)
        mem.write(b + GDT, gdt)
        mem.write(b + OUR_GDTR, struct.pack("<HQ", len(gdt) - 1, b + GDT))
        # our IDT: the kernel's, with the fault entries going through a stub first
        idt = bytearray(mem.read(ibase, min(ilimit + 1, 4096)))
        for v in range(32):
            if v in (1, 2, 3) or 16 * v + 16 > len(idt):
                continue
            lo, sel, ist, attr, mid, hi = struct.unpack_from("<HHBBHI", idt, 16 * v)
            target = lo | mid << 16 | hi << 32
            stub = b + STUBS + 32 * v
            mem.write(stub, _fault_stub(16 if v in ERROR_CODE_VECTORS else 8, target))
            struct.pack_into("<HHBBHI", idt, 16 * v, stub & 0xFFFF, sel, ist, attr, (stub >> 16) & 0xFFFF, stub >> 32)
        mem.write(b + IDT, idt)
        mem.write(b + OUR_IDTR, struct.pack("<HQ", len(idt) - 1, b + IDT))
        # the code
        c = Code()
        _enter32(c, CURRENT, OUR_GDTR, OUR_IDTR)
        self.leave = b + len(c.b)
        _leave32(c, CURRENT, KERNEL_GDTR, KERNEL_IDTR)
        self.restore = b + len(c.b)
        _restore(c, KERNEL_GDTR, KERNEL_IDTR)
        if len(c.b) > CODE_ROOM:
            raise RuntimeError("trampolines do not fit")
        mem.write(b, c.b)
        if self.base + self.pages * 4096 > LOW:
            raise RuntimeError("PyWin: 32-bit switch above 4 GiB")

    def new_thunk(self):
        """32-bit code: push n ; jmp far 0x08:leave32"""
        n = self.count
        if n >= self.max_thunks:
            raise RuntimeError("too many imported functions")
        addr = self.thunk_base + n * THUNK_SIZE
        mem.write(addr, b"\x68" + struct.pack("<I", n) + b"\xea" + struct.pack("<IH", self.leave, CODE64))
        self.count += 1
        return n, addr

    def use(self, regs):
        mem.put64(self.current, regs.ctx)

    def free(self):
        mm.free_contiguous(self.base, self.pages)


class Registers32:
    """The saved registers of one 32-bit thread."""

    def __init__(self, heap):
        self.heap = heap
        self.ctx = heap.alloc(CONTEXT_SIZE)
        mem.put16(self.ctx + EIP + 4, CODE32)
        fx = self.ctx + GUEST_FX
        mem.put16(fx, 0x27F)                     # x87: what 32-bit Windows programs start with
        mem.put32(fx + 24, 0x1F80)               # MXCSR

    def get(self, r):
        if r == RSP:
            return mem.u32(self.ctx + GUEST_ESP)
        return mem.u32(self.ctx + SLOT[r])

    def set(self, r, value):
        mem.put64(self.ctx + (GUEST_ESP if r == RSP else SLOT[r]), value & 0xFFFFFFFF)

    def eip(self):
        return mem.u32(self.ctx + EIP)

    def set_eip(self, v):
        mem.put32(self.ctx + EIP, v)

    def set_teb(self, teb):
        mem.put64(self.ctx + TEB, teb)

    def push_st0(self, value):
        """A floating point result: pushed on the x87 stack, as 32-bit code expects."""
        fx = self.ctx + GUEST_FX
        fsw = mem.u16(fx + 2)
        top = ((fsw >> 11) - 1) & 7
        regs = mem.read(fx + 32, 128)
        mem.write(fx + 32, _ext80(value) + regs[:112])
        mem.put16(fx + 2, (fsw & ~0x3800) | top << 11)
        mem.put8(fx + 4, mem.u8(fx + 4) | 1 << top)

    def get_double(self, x):
        return 0.0

    get_float = get_double

    def set_double(self, x, value):
        self.push_st0(value)

    set_float = set_double

    def save(self):
        return mem.read(self.ctx, CONTEXT_SIZE)

    def restore(self, saved):
        mem.write(self.ctx, saved)


def _ext80(v):
    """A Python float as the 16 bytes of an x87 register (80-bit extended)."""
    bits = struct.unpack("<Q", struct.pack("<d", v))[0]
    sign, e, m = bits >> 63, (bits >> 52) & 0x7FF, bits & ((1 << 52) - 1)
    if e == 0 and m == 0:
        exp, mant = 0, 0
    elif e == 0x7FF:
        exp, mant = 0x7FFF, (1 << 63) | (m << 11)
    elif e == 0:                                   # a denormal double is a normal extended
        exp, mant = 1 - 1023 + 16383, m << 11
        while not mant >> 63:
            mant <<= 1
            exp -= 1
    else:
        exp, mant = e - 1023 + 16383, (1 << 63) | (m << 11)
    return struct.pack("<QH", mant, sign << 15 | exp) + bytes(6)


# ---- calling conventions ----

CDECL_DLLS = ("msvcrt",)                       # the C library: the caller pops the arguments
CDECL_NAMES = ("wsprintfA", "wsprintfW", "DbgPrint")


def is_cdecl(label):
    dll, _, name = label.partition("!")
    return dll in CDECL_DLLS or name in CDECL_NAMES


def width(kind):
    """Stack slots (4 bytes) an argument of this kind takes: d (double) and q (64-bit) take two."""
    return 2 if kind in "dq" else 1


def layout_from_sig(sig):
    """opengl32's signatures ("ddd", "3f", "if"...) -> one kind per argument."""
    out = ""
    k = 0
    while k < len(sig):
        ptr = False
        while sig[k].isdigit():
            ptr = True
            k += 1
        out += "p" if ptr else sig[k]
        k += 1
    return out


class Jump(Exception):
    """The Windows function changed the registers itself (SEH resuming a
    context): go back to the program as they are now, no return to do."""


class Escape(Exception):
    """The program left a callback without returning (an SEH handler jumped
    to an __except block in a function further up): Python's frames down to
    the one that owns that part of the stack are dropped, and that one
    carries on with these registers."""

    def __init__(self, n, regs, esp):
        super().__init__()
        self.n, self.regs, self.esp = n, regs, esp


# ---- SEH, the 32-bit way: a chain of records at FS:[0] ----
#
# Each function with __try (or C++ try) pushes a record {next, handler} on
# its stack and puts it at the head of the chain. RaiseException calls each
# handler, newest first: it returns "continue execution" (0), "continue
# search" (1), or it does not return: it calls RtlUnwind and jumps to its
# __except block (see Escape).

CONTEXT32_SIZE = 0x2CC
C_EDI, C_ESI, C_EBX, C_EDX, C_ECX, C_EAX, C_EBP, C_EIP, C_CS, C_EFLAGS, C_ESP, C_SS = \
    0x9C, 0xA0, 0xA4, 0xA8, 0xAC, 0xB0, 0xB4, 0xB8, 0xBC, 0xC0, 0xC4, 0xC8
_CTX_REGS = ((C_EDI, RDI), (C_ESI, RSI), (C_EBX, RBX), (C_EDX, RDX), (C_ECX, RCX), (C_EAX, RAX), (C_EBP, RBP))
END_OF_CHAIN = 0xFFFFFFFF
UNWINDING, EXIT_UNWIND = 2, 4


def capture(p, ctx, eip, esp):
    s = p.regs
    mem.zero(ctx, CONTEXT32_SIZE)
    mem.put32(ctx, 0x1003F)                              # CONTEXT_ALL (i386)
    for off, r in _CTX_REGS:
        mem.put32(ctx + off, s.get(r))
    mem.put32(ctx + C_EIP, eip)
    mem.put32(ctx + C_ESP, esp)
    mem.put32(ctx + C_CS, CODE32)
    mem.put32(ctx + C_SS, DATA)
    mem.put32(ctx + C_EFLAGS, 0x202)
    for off in (0x8C, 0x90, 0x94, 0x98):                 # gs, fs, es, ds
        mem.put32(ctx + off, DATA)


def load(p, ctx):
    s = p.regs
    for off, r in _CTX_REGS:
        s.set(r, mem.u32(ctx + off))
    s.set(RSP, mem.u32(ctx + C_ESP))
    s.set_eip(mem.u32(ctx + C_EIP))


def raise_exception(p, code, flags, nargs, args):
    """RaiseException from 32-bit code: dispatch along the FS:[0] chain."""
    s = p.regs
    esp = s.get(RSP)
    ret = mem.u32(esp)
    record = p.heap.alloc(80)
    mem.put32(record, code)
    mem.put32(record + 4, flags & 1)
    mem.put32(record + 12, ret)
    nargs = min(nargs, 15)
    mem.put32(record + 16, nargs)
    if args:
        for k in range(nargs):
            mem.put32(record + 20 + 4 * k, mem.u32(args + 4 * k))
    ctx = p.heap.alloc(CONTEXT32_SIZE)
    capture(p, ctx, ret, esp + 4 + 16)                   # as after RaiseException returned
    dispatch(p, record, ctx)


def dispatch(p, record, ctx):
    teb = p.thread().teb
    reg = mem.u32(teb)
    dc = p.heap.alloc(16)
    while reg not in (END_OF_CHAIN, 0):
        handler = mem.u32(reg + 4)
        r = p.call(handler, record, reg, ctx, dc) & 0xFFFFFFFF
        if r == 0:                                       # ExceptionContinueExecution
            if mem.u32(record + 4) & 1:
                raise RuntimeError("excepcion no continuable %#x" % mem.u32(record))
            load(p, ctx)
            raise Jump()
        reg = mem.u32(reg)
    raise RuntimeError("excepcion no controlada %#x en %#x" % (mem.u32(record), mem.u32(record + 12)))


def unwind(p, target, record):
    """RtlUnwind: call the handlers between the head of the chain and target
    with the "unwinding" flag, then make target the head."""
    teb = p.thread().teb
    if not record:
        record = p.heap.alloc(80)
        mem.put32(record, 0xC0000027)                    # STATUS_UNWIND
    mem.put32(record + 4, mem.u32(record + 4) | (UNWINDING if target else UNWINDING | EXIT_UNWIND))
    ctx = p.heap.alloc(CONTEXT32_SIZE)
    dc = p.heap.alloc(16)
    capture(p, ctx, mem.u32(p.regs.get(RSP)), p.regs.get(RSP) + 4 + 16)
    reg = mem.u32(teb)
    while reg not in (END_OF_CHAIN, 0) and reg != target:
        nxt = mem.u32(reg)
        mem.put32(teb, nxt)
        p.call(mem.u32(reg + 4), record, reg, ctx, dc)
        reg = nxt
    if target:
        mem.put32(teb, target)
