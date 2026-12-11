# Deflate as a stream over any src with read(n): MicroPython's deflate
# module (C) through an io.IOBase adapter, or zlib on CPython.
#
#   InflateReader(src)              raw deflate (NSIS, zip, 7z)
#   InflateReader(src, zlib=True)   with the 2-byte zlib header (Inno Setup)
from compress import DataError


class InflateReader:
    def __init__(self, src, zlib=False):
        self.src = src
        self.d = self.z = None
        try:
            import deflate
            import io

            class _Adapter(io.IOBase):
                def readinto(self, buf):
                    piece = src.read(len(buf))
                    buf[:len(piece)] = piece
                    return len(piece)
            self.d = deflate.DeflateIO(_Adapter(), deflate.ZLIB if zlib else deflate.RAW, 15)
        except ImportError:
            import zlib as Z
            self.z = Z.decompressobj(15 if zlib else -15)
            self.buf = b""

    def read(self, n):
        if self.d is not None:
            try:
                out = self.d.read(n)
                while out and len(out) < n:
                    more = self.d.read(n - len(out))
                    if not more:
                        break
                    out += more
            except OSError:
                raise DataError("datos deflate danados")
            return out or b""
        try:
            while len(self.buf) < n and not self.z.eof:
                piece = self.z.unconsumed_tail or self.src.read(65536)
                if not piece:
                    break
                self.buf += self.z.decompress(piece, 262144)
        except Exception:
            raise DataError("datos deflate danados")
        out, self.buf = self.buf[:n], self.buf[n:]
        return out
