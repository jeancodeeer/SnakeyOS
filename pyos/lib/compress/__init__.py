# Decompressors written in Python for the archive and installer readers
# (pywin/installers: 7-Zip, NSIS, Inno Setup). All of them are streams:
#
#   r = lzma.LzmaReader(src, props, size=None)   # raw LZMA (5 property bytes)
#   r = lzma.Lzma2Reader(src, dict_size)         # LZMA2 chunks
#   r = bzip2.Bzip2Reader(src, nsis=False)       # .bz2 (or NSIS's headerless variant)
#   r = inflate.InflateReader(src, zlib=False)   # deflate (raw or with the zlib header)
#   r = bcj.X86Reader(r)                         # undo the x86 BCJ filter (7-Zip, NSIS)
#   r.read(n) -> up to n bytes, b"" at the end
#
# `src` is anything with read(n) -> bytes (a file, or a RegionSource: a piece
# of a big file read in chunks). The hot loops are compiled by MicroPython's
# viper emitter; written so that they also run as plain Python (ARM64, CPython).


class DataError(ValueError):
    """The compressed data is damaged (or not what it was said to be)."""


class RegionSource:
    """Bytes [off, off + size) of a binfile.Region (or anything with read_at),
    read in order. Keeps its own position: several may share one file."""

    def __init__(self, region, off=0, size=None):
        self.region, self.pos = region, off
        self.end = region.size if size is None else min(region.size, off + size)

    def read(self, n):
        n = min(n, self.end - self.pos)
        if n <= 0:
            return b""
        out = self.region.read_at(self.pos, n)
        self.pos += len(out)
        return out


class BytesSource:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def read(self, n):
        out = self.data[self.pos:self.pos + n]
        self.pos += len(out)
        return bytes(out)


def read_all(reader, limit=None):
    """Everything a reader gives (up to limit bytes)."""
    parts = []
    got = 0
    while limit is None or got < limit:
        piece = reader.read(65536 if limit is None else min(65536, limit - got))
        if not piece:
            break
        parts.append(piece)
        got += len(piece)
    return b"".join(parts)


def skip(reader, n):
    """Read and drop n bytes; the number actually dropped."""
    done = 0
    while done < n:
        piece = reader.read(min(65536, n - done))
        if not piece:
            break
        done += len(piece)
    return done
