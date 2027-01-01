# The switch between Python and the Windows program.
#
# A Windows program runs natively on the CPU, in ring 3 (see aspace.py for
# what it can touch), 64-bit code or 32-bit code. When it calls a Windows
# function it really jumps to a tiny "thunk" we made: `int 0x90; ret`. The
# interrupt takes us back into the kernel (rust/guest.rs), which saves the
# program's registers in a block of memory (the context) and returns to
# Python. Python does the work, puts the result in the context's RAX and runs
# the program again: the thunk's `ret` goes back to the caller. For 32-bit
# stdcall functions the thunk is `ret N`, which also removes the arguments.
#
# A program that just computes is interrupted by the timer like any other
# thread, and one that does something wrong faults: GuestFault.
import struct
import _kernel
from kernel import mm
from pywin import mem

# register numbers, as the CPU encodes them
RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI = range(8)
R8, R9, R10, R11, R12, R13, R14, R15 = range(8, 16)

# the context block (rust/guest.rs): 16 registers in CPU order, then
RIP, RFLAGS, MODE32, CR3, FS_BASE, GS_BASE, KILL, VECTOR, ERR, CR2 = [8 * i for i in range(16, 26)]
FXSAVE = 512
XMM = FXSAVE + 160                        # 16 registers of 16 bytes inside it
SAVED_XMM = tuple(range(16))
SLOT = {r: 8 * r for r in range(16) if r != RSP}

CALL, KILLED = 0x90, 0xFFFF
THUNK_SIZE = 16
MAX_THUNKS = 4096


class GuestFault(Exception):
    """The program did something the CPU or PyWin does not allow."""

    NAMES = {0: "división entre cero", 1: "paso a paso (depuración)", 3: "punto de parada (int3)",
             4: "desbordamiento", 6: "instrucción no válida", 12: "fallo de pila",
             13: "instrucción no permitida", 14: "acceso a memoria no válido", 16: "error de coma flotante",
             19: "error de coma flotante SSE"}

    def __init__(self, vector, err, addr, rip):
        self.vector, self.err, self.addr, self.rip = vector, err, addr, rip
        text = self.NAMES.get(vector, "excepción %d" % vector)
        if vector == 14:
            text += " (%s %#x)" % ("al escribir en" if err & 2 else "al leer", addr)
        elif vector == 13 and err == 0x29 * 8 + 2:
            text = "el programa se ha abortado a sí mismo (__fastfail)"
        super().__init__(text, err, rip)

    def status(self):
        """The Windows exception code a program sees as its exit code."""
        return {0: 0xC0000094, 3: 0x80000003, 6: 0xC000001D, 13: 0xC0000096, 14: 0xC0000005,
                16: 0xC0000090, 19: 0xC00002B5}.get(self.vector, 0xC0000005)


class Switch:
    """The thunks of one Windows process."""

    def __init__(self, space, bits=64):
        self.space, self.bits = space, bits
        self.pages = MAX_THUNKS * THUNK_SIZE // 4096
        self.base = self.thunk_base = mm.alloc_contiguous(self.pages)
        space.map(self.base, self.pages * 4096, writable=False)
        mem.zero(self.base, self.pages * 4096)
        self.count = 0

    def new_thunk(self, pop=0):
        """Machine code that hands control to Python with a new number; `pop`
        bytes of arguments are removed on return (32-bit stdcall)."""
        n = self.count
        if n >= MAX_THUNKS:
            raise RuntimeError("too many imported functions")
        addr = self.thunk_base + n * THUNK_SIZE
        mem.write(addr, b"\xcd\x90" + (b"\xc2" + struct.pack("<H", pop) if pop else b"\xc3"))
        self.count += 1
        return n, addr

    def run(self, regs):
        """Run the thread until it calls a thunk (returns its number), is
        killed (None) or faults."""
        reason = _kernel.guest_run(regs.ctx)
        if reason == CALL:
            n = regs.at(RIP) - 2 - self.thunk_base
            if 0 <= n < self.count * THUNK_SIZE and not n % THUNK_SIZE:
                return n // THUNK_SIZE
            reason = 13
        if reason == KILLED:
            return None
        raise GuestFault(reason, regs.at(ERR), regs.at(CR2), regs.at(RIP))

    def free(self):
        mm.free_contiguous(self.base, self.pages)


class Registers:
    """The saved registers of one thread of the program. The block lives in
    kernel memory: the program cannot touch it (it holds its page tables)."""

    def __init__(self, space, teb=0, bits=64):
        self.ctx = mm.alloc_frame()
        mem.raw_write(self.ctx, bytes(4096))
        self.put(CR3, space.root)
        self.put(MODE32, bits == 32)
        self.put(FS_BASE if bits == 32 else GS_BASE, teb)

    # The block is kernel memory, never among what mem.py lets a Windows call
    # touch: everything here goes through the raw accessors.
    def put(self, offset, value):
        mem.raw_write(self.ctx + offset, struct.pack("<Q", value))

    def at(self, offset):
        return struct.unpack("<Q", mem.raw_read(self.ctx + offset, 8))[0]

    def get(self, r):
        return self.at(8 * r)

    def set(self, r, value):
        self.put(8 * r, value & 0xFFFFFFFFFFFFFFFF)

    def kill(self):
        self.put(KILL, 1)

    def xmm(self, x):
        return mem.raw_read(self.ctx + XMM + 16 * x, 16)

    def set_xmm(self, x, data):
        mem.raw_write(self.ctx + XMM + 16 * x, data)

    def get_double(self, x):
        return struct.unpack("<d", self.xmm(x)[:8])[0]

    def get_float(self, x):
        return struct.unpack("<f", self.xmm(x)[:4])[0]

    def set_double(self, x, value):
        mem.raw_write(self.ctx + XMM + 16 * x, struct.pack("<d", value))

    def set_float(self, x, value):
        self.set_xmm(x, struct.pack("<f", value) + bytes(12))

    def save(self):
        return mem.raw_read(self.ctx, CR3), mem.raw_read(self.ctx + FXSAVE, 512)

    def restore(self, saved):
        mem.raw_write(self.ctx, saved[0])
        mem.raw_write(self.ctx + FXSAVE, saved[1])

    def free(self):
        mm.free_frame(self.ctx)
