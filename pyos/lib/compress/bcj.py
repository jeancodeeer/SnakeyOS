# Branch filters for x86 code: CALL/JMP targets were made absolute before
# compressing (they repeat more), these make them relative again.
#
#   X86Reader(reader)               7-Zip's BCJ (also NSIS, xz)
#   inno_calls(buf, offset)         Inno Setup 5.2+'s CALL/JMP filter, in place
#
# The algorithm of the LZMA SDK's Bra86.c (public domain), written again.
from array import array
try:
    import micropython
except ImportError:                     # CPython: the viper functions run as plain Python
    import builtins

    class micropython:
        @staticmethod
        def viper(f):
            return f
    for _name in ("ptr8", "ptr16", "ptr32"):
        if not hasattr(builtins, _name):
            setattr(builtins, _name, object)


# st[0]: the stream position of buf[0] (low 32 bits), st[1]: the mask of the
# last bytes that looked like E8/E9. Converts buf[0:size]; returns how many
# bytes are final (the last 4 may wait for what comes after them).
@micropython.viper
def _x86(buf: ptr8, size: int, st: ptr32) -> int:
    if size < 5:
        return 0
    ip = int(st[0]) + 5
    mask = int(st[1]) & 7
    pos = 0
    prev = -5
    limit = size - 4
    while True:
        while pos < limit:
            if (int(buf[pos]) & 0xFE) == 0xE8:
                break
            pos += 1
        if pos >= limit:
            break
        d = pos - prev
        if d > 3:
            mask = 0
        else:
            mask = (mask << (d - 1)) & 7
            if mask != 0:
                nb = 3
                if mask == 1:
                    nb = 1
                elif mask < 4:
                    nb = 2
                b = int(buf[pos + 4 - nb])
                if (mask == 3 or mask > 4) or b == 0 or b == 0xFF:
                    prev = pos
                    mask = ((mask << 1) & 7) | 1
                    pos += 1
                    continue
        prev = pos
        b4 = int(buf[pos + 4])
        if b4 == 0 or b4 == 0xFF:
            src = (b4 << 24) | (int(buf[pos + 3]) << 16) | (int(buf[pos + 2]) << 8) | int(buf[pos + 1])
            while True:
                dest = (src - (ip + pos)) & 0xFFFFFFFF
                if mask == 0:
                    break
                nb = 3
                if mask == 1:
                    nb = 1
                elif mask < 4:
                    nb = 2
                idx = nb * 8
                b = (dest >> (24 - idx)) & 0xFF
                if not (b == 0 or b == 0xFF):
                    break
                src = dest ^ ((1 << (32 - idx)) - 1)
            if (dest >> 24) & 1:
                buf[pos + 4] = 0xFF
            else:
                buf[pos + 4] = 0
            buf[pos + 3] = (dest >> 16) & 0xFF
            buf[pos + 2] = (dest >> 8) & 0xFF
            buf[pos + 1] = dest & 0xFF
            pos += 5
        else:
            mask = ((mask << 1) & 7) | 1
            pos += 1
    d = pos - prev
    if d > 3:
        st[1] = 0
    else:
        st[1] = (mask << (d - 1)) & 7
    st[0] = (int(st[0]) + pos) & 0xFFFFFFFF
    return pos


class X86Reader:
    def __init__(self, inner, start=0):
        self.inner = inner
        self.st = array("I", [start & 0xFFFFFFFF, 0])
        self.buf = bytearray()          # bytes read, not converted yet
        self.ready = b""                # converted, not given out yet
        self.eof = False

    def read(self, n):
        while len(self.ready) < n and not (self.eof and not self.buf):
            if not self.eof:
                piece = self.inner.read(max(n, 65536))
                if piece:
                    self.buf += piece
                else:
                    self.eof = True
            if self.eof:
                done = _x86(self.buf, len(self.buf), self.st)
                self.ready += bytes(self.buf)           # the tail stays as it is
                self.buf = bytearray()
                break
            if len(self.buf) >= 4096:
                done = _x86(self.buf, len(self.buf), self.st)
                self.ready += bytes(self.buf[:done])
                self.buf = self.buf[done:]
        out, self.ready = self.ready[:n], self.ready[n:]
        return out


@micropython.viper
def _inno(buf: ptr8, size: int, offset: int):
    if size < 5:
        return
    end = size - 4
    i = 0
    while i < end:
        b = int(buf[i])
        if b == 0xE8 or b == 0xE9:
            i += 1
            hi = int(buf[i + 3])
            if hi == 0 or hi == 0xFF:
                addr = (offset + i + 4) & 0xFFFFFF
                rel = int(buf[i]) | (int(buf[i + 1]) << 8) | (int(buf[i + 2]) << 16)
                rel = (rel - addr) & 0xFFFFFFFF
                if rel & 0x800000:
                    buf[i + 3] = (hi ^ 0xFF) & 0xFF
                buf[i] = rel & 0xFF
                buf[i + 1] = (rel >> 8) & 0xFF
                buf[i + 2] = (rel >> 16) & 0xFF
            i += 4
        else:
            i += 1


def inno_calls(buf, offset):
    """Undo Inno Setup 5.2+'s call filter on one 64 KiB block (bytearray, in
    place); offset: where the block starts in the file."""
    _inno(buf, len(buf), offset)
