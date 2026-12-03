# An .exe looked at from the file, without loading it: whether it is 32 or
# 64 bits, its sections, its resources and what is appended after the image
# (the "overlay", where many installers keep their payload).
#
#   pe = PEFile(region)          # ValueError if it is not an .exe
#   pe.bits, pe.overlay          # 32/64, (offset, size) or None
#   pe.resources()               # [(type, name, offset in file, size)]
from pywin.installers.binfile import u16, u32, utf16

MAX_RESOURCES = 4096


class PEFile:
    def __init__(self, region):
        self.region = region
        head = region.read_at(0, 1024)
        if head[:2] != b"MZ" or len(head) < 0x40:
            raise ValueError("no es un .exe")
        pe = u32(head, 0x3C)
        if pe + 264 > len(head):
            head = region.read_at(0, pe + 4096)
        if head[pe:pe + 4] != b"PE\0\0":
            raise ValueError("no es un .exe (sin cabecera PE)")
        self.machine, nsec = u16(head, pe + 4), u16(head, pe + 6)
        opt_size = u16(head, pe + 20)
        opt = pe + 24
        magic = u16(head, opt)
        self.bits = 64 if magic == 0x20B else 32
        dirs_at = opt + (112 if self.bits == 64 else 96)
        ndirs = min(u32(head, dirs_at - 4), 16)
        self.dirs = [(u32(head, dirs_at + 8 * i), u32(head, dirs_at + 8 * i + 4)) for i in range(ndirs)]
        first = opt + opt_size
        if first + 40 * nsec > len(head):
            head = region.read_at(0, first + 40 * nsec)
        self.sections = []
        end = 0
        for i in range(min(nsec, 96)):
            at = first + 40 * i
            name = "".join(chr(c) for c in head[at:at + 8].rstrip(b"\0"))
            vsize, rva, raw_size, raw_at = u32(head, at + 8), u32(head, at + 12), u32(head, at + 16), u32(head, at + 20)
            self.sections.append((name, rva, vsize, raw_at, raw_size))
            if raw_size:
                end = max(end, raw_at + raw_size)
        self.image_end = end
        # the signature (security directory: a file offset, not an address) is the last thing
        cert_at, cert_size = self.directory(4)
        stop = region.size
        if cert_size and cert_at >= end and cert_at + cert_size <= region.size:
            stop = cert_at
        self.overlay = (end, stop - end) if stop > end else None

    def directory(self, n):
        return self.dirs[n] if n < len(self.dirs) else (0, 0)

    def section(self, name):
        for s in self.sections:
            if s[0] == name:
                return s
        return None

    def offset(self, rva):
        """File offset of an address in the image, or -1."""
        for _, s_rva, vsize, raw_at, raw_size in self.sections:
            if s_rva <= rva < s_rva + max(vsize, raw_size):
                return raw_at + rva - s_rva if rva - s_rva < raw_size else -1
        return -1

    def resources(self):
        """Every resource: (type, name, file offset, size). Types and names are
        numbers or upper-case text, as in the resource script."""
        rva, size = self.directory(2)
        base = self.offset(rva) if size else -1
        if base < 0:
            return []
        r = self.region
        out = []

        def key(k):
            if k & 0x80000000:
                at = base + (k & 0x7FFFFFFF)
                n = u16(r.read_at(at, 2) or b"\0\0")
                return utf16(r.read_at(at + 2, 2 * n)).upper()
            return k

        def table(off):
            hdr = r.read_at(base + off, 16)
            if len(hdr) < 16:
                return []
            n = min(u16(hdr, 12) + u16(hdr, 14), MAX_RESOURCES)
            raw = r.read_at(base + off + 16, 8 * n)
            return [(u32(raw, 8 * i), u32(raw, 8 * i + 4)) for i in range(len(raw) // 8)]

        for t, t_off in table(0):
            if not t_off & 0x80000000:
                continue
            for nm, n_off in table(t_off & 0x7FFFFFFF):
                if not n_off & 0x80000000:
                    continue
                for _, l_off in table(n_off & 0x7FFFFFFF)[:1]:      # the first language is enough
                    if l_off & 0x80000000:
                        continue
                    leaf = r.read_at(base + l_off, 8)
                    if len(leaf) < 8:
                        continue
                    at = self.offset(u32(leaf, 0))
                    if at >= 0:
                        out.append((key(t), key(nm), at, u32(leaf, 4)))
                    if len(out) >= MAX_RESOURCES:
                        return out
        return out
