# 7-Zip's BCJ2 filter (x86 CALL/JMP targets in streams of their own), the
# algorithm of the LZMA SDK's Bcj2.c (public domain), written again.
#
#   Bcj2Reader(main, calls, jumps, rc, size)   four readers in, `size` bytes out
from array import array
from compress import DataError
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


@micropython.viper
def _scan(buf: ptr8, start: int, end: int, prev: int) -> int:
    """The first i in [start, end) where buf[i] follows a byte that makes it a
    jump (E8/E9, or 0F 8x), or end."""
    i = start
    while i < end:
        b = int(buf[i])
        if (b & 0xFE) == 0xE8 or (prev == 0x0F and (b & 0xF0) == 0x80):
            return i
        prev = b
        i += 1
    return end


class _In:
    def __init__(self, r):
        self.r, self.buf, self.p = r, b"", 0

    def take(self, n):
        if self.p + n > len(self.buf):
            self.buf = self.buf[self.p:] + self.r.read(max(65536, n))
            self.p = 0
            if len(self.buf) < n:
                raise DataError("datos BCJ2 truncados")
        out = self.buf[self.p:self.p + n]
        self.p += n
        return out


class Bcj2Reader:
    def __init__(self, main, calls, jumps, rc, size):
        self.main = main
        self.calls, self.jumps, self.rc = _In(calls), _In(jumps), _In(rc)
        self.left = self.total = size
        self.done_before = 0
        self.buf = b""
        self.bp = 0
        self.prev = 0
        self.probs = array("H", [1024] * 258)
        init = self.rc.take(5)
        self.code = int.from_bytes(init, "big") & 0xFFFFFFFF
        self.range = 0xFFFFFFFF
        self.pending = b""          # bytes of a converted address not given out yet

    def _bit(self, i):
        p = self.probs[i]
        bound = (self.range >> 11) * p
        if self.code < bound:
            self.range = bound
            self.probs[i] = p + ((2048 - p) >> 5)
            bit = 0
        else:
            self.range -= bound
            self.code -= bound
            self.probs[i] = p - (p >> 5)
            bit = 1
        if self.range < 0x1000000:
            self.range = (self.range << 8) & 0xFFFFFFFF
            self.code = ((self.code << 8) | self.rc.take(1)[0]) & 0xFFFFFFFF
        return bit

    def read(self, n):
        out = []
        got = 0
        n = min(n, self.left)
        while got < n:
            if self.pending:
                k = min(len(self.pending), n - got)
                out.append(self.pending[:k])
                self.pending = self.pending[k:]
                got += k
                continue
            if self.bp >= len(self.buf):
                self.buf = self.main.read(65536)
                self.bp = 0
                if not self.buf:
                    break
            start = self.bp
            end = min(len(self.buf), start + (n - got))
            j = _scan(self.buf, start, end, self.prev)
            if j == end:
                out.append(self.buf[start:end])
                got += end - start
                self.prev = self.buf[end - 1]
                self.bp = end
                continue
            # bytes up to and including the jump opcode go out as they are
            prev = self.prev if j == start else self.buf[j - 1]
            out.append(self.buf[start:j + 1])
            got += j + 1 - start
            b = self.buf[j]
            self.bp = j + 1
            self.prev = b
            if self.done_before + got >= self.total:
                break                                   # the very end: nothing follows
            if b == 0xE8:
                pi = prev
            elif b == 0xE9:
                pi = 256
            else:
                pi = 257
            if self._bit(pi) == 0:
                continue
            v = int.from_bytes((self.calls if b == 0xE8 else self.jumps).take(4), "big")
            dest = (v - (self.done_before + got + 4)) & 0xFFFFFFFF
            self.pending = bytes((dest & 0xFF, (dest >> 8) & 0xFF, (dest >> 16) & 0xFF, dest >> 24))
            self.prev = dest >> 24
        data = b"".join(out)
        self.done_before += len(data)
        self.left -= len(data)
        return data
