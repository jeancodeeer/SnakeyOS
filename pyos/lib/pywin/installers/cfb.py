# OLE compound files ("structured storage"): a little FAT file system inside
# one file. Windows Installer packages (.msi) are one. Format: Microsoft's
# [MS-CFB] - a 512-byte header, sectors chained by a FAT, a directory of
# 128-byte entries, and a "mini stream" of 64-byte sectors for small streams.
#
#   c = Compound(region)
#   c.names()                      # stream names (as stored: may be encoded)
#   s = c.stream(name)             # s.size, s.read_at(off, n), s.read()
from pywin.installers.binfile import u16, u32, utf16

SIGNATURE = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
END, FREE = 0xFFFFFFFE, 0xFFFFFFFF


class Stream:
    """A stream as a list of runs of consecutive sectors (cheap even for a
    100 MB cabinet), read by offset like a Region."""

    def __init__(self, read_sector_run, sector_size, chain, size):
        self.read_run = read_sector_run
        self.ss = sector_size
        self.size = size
        self.runs = []                       # (first sector, count, offset in stream)
        pos = 0
        for s in chain:
            if self.runs and self.runs[-1][0] + self.runs[-1][1] == s:
                r = self.runs[-1]
                self.runs[-1] = (r[0], r[1] + 1, r[2])
            else:
                self.runs.append((s, 1, pos))
            pos += sector_size

    def read_at(self, off, n):
        if off < 0 or n <= 0 or off >= self.size:
            return b""
        n = min(n, self.size - off)
        out = []
        got = 0
        # binary search for the run holding `off`
        lo, hi = 0, len(self.runs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.runs[mid][2] <= off:
                lo = mid
            else:
                hi = mid - 1
        k = lo
        while got < n and k < len(self.runs):
            first, count, start = self.runs[k]
            inside = off + got - start
            take = min(n - got, count * self.ss - inside)
            if take > 0:
                out.append(self.read_run(first, inside, take))
                got += take
            k += 1
        return b"".join(out)

    def read(self):
        return self.read_at(0, self.size)


class Compound:
    def __init__(self, region):
        self.region = region
        h = region.read_at(0, 512)
        if h[:8] != SIGNATURE:
            raise ValueError("no es un archivo OLE (.msi)")
        self.ss = 1 << u16(h, 0x1E)
        self.mss = 1 << u16(h, 0x20)
        if self.ss not in (512, 4096) or self.mss != 64:
            raise ValueError("archivo OLE danado")
        n_fat, dir_first = u32(h, 0x2C), u32(h, 0x30)
        self.cutoff = u32(h, 0x38)
        mfat_first, n_mfat = u32(h, 0x3C), u32(h, 0x40)
        difat_next, n_difat = u32(h, 0x44), u32(h, 0x48)
        self.max_sectors = region.size // self.ss + 1
        fat_sectors = [u32(h, 0x4C + 4 * i) for i in range(109)]
        per = self.ss // 4 - 1
        seen = 0
        while difat_next not in (END, FREE) and seen < n_difat + 1 and seen < self.max_sectors:
            raw = self._sector(difat_next)
            fat_sectors += [u32(raw, 4 * i) for i in range(per)]
            difat_next = u32(raw, 4 * per)
            seen += 1
        fat_sectors = [s for s in fat_sectors[:n_fat] if s < self.max_sectors]
        self.fat = b"".join(self._sector(s) for s in fat_sectors)
        # the directory
        raw = self._chain_bytes(dir_first)
        self.entries = []
        for at in range(0, len(raw) - 127, 128):
            e = raw[at:at + 128]
            kind = e[66]
            name = utf16(e[:min(u16(e, 64), 64)])
            self.entries.append((name, kind, u32(e, 116), u32(e, 120) if self.ss == 512 else
                                 u32(e, 120) | u32(e, 124) << 32))
        if not self.entries or self.entries[0][1] != 5:
            raise ValueError("archivo OLE sin directorio raiz")
        root = self.entries[0]
        self.mini = self._stream_of(root[2], root[3])          # where the small streams live
        self.mfat = self._chain_bytes(mfat_first)[:n_mfat * self.ss] if n_mfat else b""

    # ---- sectors ----
    def _sector(self, n):
        return self.region.read_at((n + 1) * self.ss, self.ss)

    def _read_run(self, first, inside, n):
        return self.region.read_at((first + 1) * self.ss + inside, n)

    def _next(self, s):
        return u32(self.fat, 4 * s) if 4 * s + 4 <= len(self.fat) else END

    def _chain(self, first, table=None, limit=None):
        out = []
        s = first
        nxt = self._next if table is None else (lambda k: u32(table, 4 * k) if 4 * k + 4 <= len(table) else END)
        limit = limit or self.max_sectors
        while s not in (END, FREE) and s < 0xFFFFFFFA and len(out) < limit:
            out.append(s)
            s = nxt(s)
        return out

    def _chain_bytes(self, first):
        return b"".join(self._sector(s) for s in self._chain(first))

    def _stream_of(self, first, size):
        need = (size + self.ss - 1) // self.ss
        return Stream(self._read_run, self.ss, self._chain(first, limit=need + 1)[:need], size)

    # ---- streams ----
    def names(self):
        return [e[0] for e in self.entries if e[1] == 2]

    def stream(self, name):
        for e in self.entries:
            if e[1] == 2 and e[0] == name:
                return self._open(e)
        return None

    def _open(self, e):
        _, _, first, size = e
        if size < self.cutoff:                                 # in the mini stream
            need = (size + self.mss - 1) // self.mss
            chain = self._chain(first, self.mfat, need + 1)[:need]
            mini = self.mini

            def run(first_sector, inside, n):
                return mini.read_at(first_sector * 64 + inside, n)
            return Stream(run, self.mss, chain, size)
        return self._stream_of(first, size)
