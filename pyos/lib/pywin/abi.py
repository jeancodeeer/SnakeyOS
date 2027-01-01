"""Pointer size and calling convention of the running Windows program.

PyWin runs x64 (PE32+) and x86 (PE32) programs. Every DLL function written in
Python must work for both. `p` is the Process.

WHAT IS 32 OR 64 BITS
    p.bits                64 or 32
    p.ptr                 size of a pointer / HANDLE / size_t / WPARAM / LPARAM / HWND...: 8 or 4
    p.getp(addr)          read one of those from the program's memory
    p.putp(addr, v)       write one (use this, not mem.put64, for every HANDLE* / void** out value,
                          and p.getp, not mem.u64, to read one; arrays step by p.ptr)
    p.signed(v)           a pointer-size value as a signed number (LPARAM, LONG_PTR)
    p.handle(v)           a handle argument with the pseudo values (-1, -2...) widened to the
                          64-bit form, so `h == INVALID_HANDLE_VALUE` (0xFFFFFFFFFFFFFFFF) works
    Keep mem.put64/u64 only for values that are 64 bits on both (FILETIME, LARGE_INTEGER,
    ULONGLONG, __time64_t).

ARGUMENTS
    Functions declared `@dll(n)` receive n plain ints, as before. On x86 each is read
    from a 4-byte stack slot and the thunk does `ret 4*n` (stdcall). Say when that is wrong:
        @dll(3, x86="wqw")        the 2nd argument is 64 bits (LONGLONG, double by value):
                                  it takes two slots. 'w' = 4 bytes, 'q' = 8, 'f' = float.
                                  A struct passed by value: one 'w' per 4 bytes, and the
                                  function then receives each as its own argument on x86.
        @dll(1, x86="w:q")        returns 64 bits (EDX:EAX)
        @dll(2, cdecl=True)       the caller removes the arguments (variadic: wsprintf...).
                                  Every function of msvcrt is cdecl already.
    A variadic function reads more arguments with p.arg(i) (i = index after the fixed ones,
    in pointer-size slots), or p.varargs(i) / p.va(va_list) which give .int(bits) and .double().
    p.arg_double(i) / p.arg_float(i) work on both.
    A returned Python float goes to XMM0 (x64) or ST0 (x86).

STRUCTURES
    s = abi.struct(p, "cbSize:u32 hwnd:ptr message:u32 wParam:ptr lParam:ptr time:u32 x:i32 y:i32")
    s.total (= s.size unless a field has that name), s.hwnd (offset of the field), with Windows' natural alignment for p.ptr.
    Types: u8 u16 u32 i32 u64 ptr, and name:u16[260] for arrays; name:24 for 24 raw bytes.

CALLBACKS AND VTABLES
    p.call(addr, a, b, c)     calls program code on either size (stdcall or cdecl).
    Vtables and tables of function pointers hold p.ptr-sized entries.
    p._thunk(fn, nargs, "label", x86=None, cdecl=False) makes a callable address for fn(p, ...).
"""
import struct as _struct
from pywin import mem

_SIZES = {"u8": 1, "u16": 2, "u32": 4, "i32": 4, "u64": 8}
_cache = {}


class Struct:
    pass


def struct(p, spec):
    """Field offsets and total size of a Windows structure for this program."""
    key = (p.ptr, spec)
    s = _cache.get(key)
    if s is None:
        s = _cache[key] = Struct()
        at, biggest = 0, 1
        for field in spec.split():
            name, kind = field.split(":")
            count = 1
            if kind.endswith("]"):
                kind, count = kind[:-1].split("[")
                count = int(count)
            if kind.isdigit():
                size, align = int(kind), 1
            else:
                size = align = p.ptr if kind == "ptr" else _SIZES[kind]
            at = (at + align - 1) // align * align
            setattr(s, name, at)
            at += size * count
            biggest = max(biggest, align)
        s.total = (at + biggest - 1) // biggest * biggest
        if not hasattr(s, "size"):          # a field called `size` keeps its offset
            s.size = s.total
    return s


def slots(sig):
    """How many 4-byte stack slots the x86 arguments of a signature take."""
    return sum(2 if c == "q" else 1 for c in sig)


def offsets(sig):
    """The stack offset (from the first argument) of each argument."""
    out, at = [], 0
    for c in sig:
        out.append(at)
        at += 8 if c == "q" else 4
    return out


class VaList:
    """The variable arguments of printf and friends, one after another, at `at`."""

    def __init__(self, p, at):
        self.p, self.at = p, at

    def int(self, bits=None):
        """The next argument: pointer-size, or `bits` (32 or 64) wide."""
        n = 8 if self.p.ptr == 8 or bits == 64 else 4
        v = mem.u64(self.at) if n == 8 else mem.u32(self.at)
        self.at += n
        return v

    def double(self):
        v = _struct.unpack("<d", mem.read(self.at, 8))[0]
        self.at += 8
        return v


def x87_push(fx, value):
    """Put a double in ST0 of an FXSAVE image whose x87 stack is empty (the
    way a 32-bit function returns a float)."""
    bits = _struct.unpack("<Q", _struct.pack("<d", value))[0]
    sign, exp, frac = bits >> 63, (bits >> 52) & 0x7FF, bits & ((1 << 52) - 1)
    if exp == 0x7FF:
        ext, mant = 0x7FFF, (1 << 63) | (frac << 11)
    elif exp:
        ext, mant = exp - 1023 + 16383, (1 << 63) | (frac << 11)
    elif frac:                                    # a subnormal double is normal here
        ext, mant = 16383 - 1022, frac << 11
        while not mant >> 63:
            mant <<= 1
            ext -= 1
    else:
        ext = mant = 0
    mem.raw_write(fx + 2, _struct.pack("<H", 7 << 11))          # TOP = 7: ST0 is register 7
    mem.raw_write(fx + 4, b"\x80")                              # only register 7 in use
    mem.raw_write(fx + 32, _struct.pack("<QH", mant, (sign << 15) | ext))
