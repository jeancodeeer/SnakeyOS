# Microsoft cabinet files (.cab): where Windows Installer packages keep
# their files. Format: Microsoft's "Cabinet File Format" (MS-CAB) - a header,
# "folders" (compressed streams), the files' table, then CFDATA blocks.
#
#   files = listing(src)                            # [(name, size)]
#   extract(src, sink)                              # sink(name, size) -> open file or None
#
# src is anything with read_at(offset, n) and size (a Region, a stream of an
# .msi). Uncompressed and MSZIP (deflate) folders are understood; LZX and
# Quantum are not yet, and say so.
from pywin.installers.binfile import Unsupported, inflate_raw, u16, u32

NONE, MSZIP, QUANTUM, LZX = 0, 1, 2, 3
_KIND = {QUANTUM: "Quantum", LZX: "LZX"}


class Cabinet:
    def __init__(self, src):
        self.src = src
        h = src.read_at(0, 36)
        if h[:4] != b"MSCF":
            raise ValueError("no es un archivo .cab")
        files_at = u32(h, 16)
        nfolders, nfiles, flags = u16(h, 26), u16(h, 28), u16(h, 30)
        at = 36
        self.folder_extra = self.data_extra = 0
        if flags & 4:                                      # reserved areas
            r = src.read_at(at, 4)
            at += 4 + u16(r, 0)
            self.folder_extra, self.data_extra = r[2], r[3]
        self.spanned = bool(flags & 3)                     # continues from / to another .cab
        if flags & 1:
            at = self._skip_strings(at, 2)
        if flags & 2:
            at = self._skip_strings(at, 2)
        self.folders = []
        raw = src.read_at(at, nfolders * (8 + self.folder_extra))
        for i in range(nfolders):
            k = i * (8 + self.folder_extra)
            self.folders.append((u32(raw, k), u16(raw, k + 4), u16(raw, k + 6)))   # first block, blocks, kind
        self.files = []                                    # (name, size, offset in folder, folder)
        raw = src.read_at(files_at, min(src.size - files_at, nfiles * 300 + 64))
        k = 0
        for _ in range(nfiles):
            size, off, folder = u32(raw, k), u32(raw, k + 4), u16(raw, k + 8)
            attribs = u16(raw, k + 14)
            end = raw.find(b"\0", k + 16)
            if end < 0:                                    # names longer than guessed: read more
                raw += src.read_at(files_at + len(raw), 4096)
                end = raw.find(b"\0", k + 16)
            name_raw = raw[k + 16:end]
            if attribs & 0x80:                             # _A_NAME_IS_UTF
                try:
                    name = name_raw.decode()
                except UnicodeError:
                    name = "".join(chr(b) for b in name_raw)
            else:
                name = "".join(chr(b) for b in name_raw)
            self.files.append((name, size, off, folder))
            k = end + 1

    def _skip_strings(self, at, n):
        for _ in range(n):
            raw = self.src.read_at(at, 256)
            at += raw.find(b"\0") + 1
        return at

    def compression(self, folder):
        return self.folders[folder][2] & 0x0F

    def check(self):
        """Unsupported when this cabinet cannot be unpacked here (said in Spanish)."""
        for i in range(len(self.folders)):
            kind = self.compression(i)
            if kind in _KIND:
                raise Unsupported("el paquete usa compresion %s, que PyWin aun no sabe descomprimir "
                                  "(solo .cab sin comprimir o MSZIP)" % _KIND[kind])
            if kind not in (NONE, MSZIP):
                raise Unsupported("el paquete usa una compresion desconocida (%d)" % kind)
        for f in self.files:
            if f[3] >= 0xFFFD:
                raise Unsupported("el paquete esta repartido en varios .cab (no soportado aun)")

    def blocks(self, folder):
        """The uncompressed blocks of one folder, in order."""
        first, count, kind = self.folders[folder]
        kind &= 0x0F
        at = first
        history = b""
        for _ in range(count):
            h = self.src.read_at(at, 8 + self.data_extra)
            csize, usize = u16(h, 4), u16(h, 6)
            data = self.src.read_at(at + 8 + self.data_extra, csize)
            at += 8 + self.data_extra + csize
            if kind == NONE:
                yield data
            elif kind == MSZIP:
                if data[:2] != b"CK":
                    raise ValueError("bloque MSZIP danado")
                out = inflate_raw(data[2:], history)
                if usize and len(out) != usize:
                    raise ValueError("bloque MSZIP danado")
                history = out if len(out) >= 32768 else (history + out)[-32768:]
                yield out
            else:
                self.check()

    def extract(self, sink, progress=None):
        """Unpack every file: sink(name, size) gives an open file to write to
        (or None to skip that file). Files are written in pieces as their
        folder is unpacked, so memory stays small."""
        self.check()
        for folder in range(len(self.folders)):
            files = sorted((f for f in self.files if f[3] == folder), key=lambda f: f[2])
            if not files:
                continue
            pos = 0
            i = 0
            out = None
            cur = None
            for block in self.blocks(folder):
                b_end = pos + len(block)
                while i < len(files):
                    name, size, off, _ = files[i]
                    if cur != i:
                        out = sink(name, size)
                        cur = i
                    f_end = off + size
                    lo, hi = max(off, pos), min(f_end, b_end)
                    if out is not None and hi > lo:
                        out.write(block[lo - pos:hi - pos])
                    if f_end <= b_end:                     # this file is complete
                        if out is not None:
                            out.close()
                            if progress:
                                progress(name)
                        out = None
                        i += 1
                    else:
                        break
                pos = b_end
                if i >= len(files):
                    break
            if out is not None:
                out.close()
            while i < len(files) and files[i][2] + files[i][1] <= pos:     # empty files at the end
                out = sink(files[i][0], 0)
                if out is not None:
                    out.close()
                i += 1
            if i < len(files):
                raise ValueError("el .cab termina antes de tiempo (%s)" % files[i][0])


def listing(src):
    return [(f[0], f[1]) for f in Cabinet(src).files]


def extract(src, sink, progress=None):
    Cabinet(src).extract(sink, progress)
