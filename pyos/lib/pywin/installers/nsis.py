# NSIS (Nullsoft) installers unpacked without running them: the script's
# compiled header is read, and the files its File commands extract are put
# where SetOutPath says ($INSTDIR -> Program Files\<name>). The layout
# follows NSIS's fileform.h (zlib licence); the way through it is the same
# idea as 7-Zip's NsisIn.cpp (re-implemented, not copied).
#
#   a = Installer(region)     Unsupported if it is not one PyWin can read
#   a.install(dest, fallback_name, progress) -> result dict (see installers/__init__)
import struct
from compress import RegionSource, DataError, skip, read_all
from pywin.installers.binfile import Unsupported, safe_rel, make_dirs, u32

SIG = b"\xEF\xBE\xAD\xDENullsoftInst"
EW_CREATEDIR, EW_EXTRACTFILE, EW_ASSIGNVAR = 11, 20, 25
ENTRY = 28                                  # which + 6 parameters
VARS = ("CMDLINE", "INSTDIR", "OUTDIR", "EXEDIR", "LANGUAGE", "TEMP", "PLUGINSDIR", "EXEPATH", "EXEFILE",
        "HWNDPARENT", "_CLICK", "_OUTDIR")
SHELL = {0x00: "DESKTOP", 0x02: "SMPROGRAMS", 0x05: "DOCUMENTS", 0x06: "FAVORITES", 0x07: "SMSTARTUP",
         0x08: "RECENT", 0x09: "SENDTO", 0x0B: "STARTMENU", 0x0D: "MUSIC", 0x0E: "VIDEOS", 0x10: "DESKTOP",
         0x13: "NETHOOD", 0x14: "FONTS", 0x15: "TEMPLATES", 0x16: "STARTMENU", 0x17: "SMPROGRAMS",
         0x18: "SMSTARTUP", 0x19: "DESKTOP", 0x1A: "APPDATA", 0x1B: "PRINTHOOD", 0x1C: "LOCALAPPDATA",
         0x20: "INTERNET_CACHE", 0x21: "COOKIES", 0x22: "HISTORY", 0x23: "APPDATA", 0x24: "WINDIR",
         0x25: "SYSDIR", 0x26: "PROGRAMFILES", 0x27: "PICTURES", 0x28: "PROFILE", 0x2A: "PROGRAMFILES",
         0x2B: "COMMONFILES", 0x2C: "COMMONFILES", 0x2D: "TEMPLATES", 0x2E: "DOCUMENTS", 0x2F: "ADMINTOOLS",
         0x30: "ADMINTOOLS", 0x35: "MUSIC", 0x36: "PICTURES", 0x37: "VIDEOS", 0x38: "RESOURCES",
         0x39: "RESOURCES_LOCALIZED", 0x3B: "CDBURN_AREA"}
# where things go: a root of PyWin's disk, or None (not copied)
ROOTS = {"INSTDIR": "INSTDIR", "PROGRAMFILES": "PF", "PROGRAMFILES32": "PF", "PROGRAMFILES64": "PF",
         "COMMONFILES": "PF/Common Files", "COMMONFILES32": "PF/Common Files", "COMMONFILES64": "PF/Common Files",
         "APPDATA": "APPDATA", "LOCALAPPDATA": "LOCALAPPDATA", "DOCUMENTS": "DOCUMENTS"}
UNINSTALL_VALUES = ("DisplayName", "DisplayVersion", "Publisher")


def find(region, limit=None):
    """Offset of the first header (the flags before the signature), or -1."""
    end = region.size if limit is None else min(region.size, limit)
    pos = 0
    while pos < end:
        chunk = region.read_at(pos, (1 << 20) + 32)
        if not chunk:
            break
        i = chunk.find(SIG)
        while i >= 0:
            at = pos + i - 4
            if at >= 0 and at % 512 == 0:
                return at
            i = chunk.find(SIG, i + 1)
        pos += 1 << 20
    return -1


def _is_lzma(b):
    return len(b) >= 6 and b[0] == 0x5D and b[1] == 0 and b[5] == 0


def _method(b):
    """('lzma' | 'bzip2' | 'zlib', filter flag present) from a stream's first bytes."""
    if _is_lzma(b):
        return "lzma", False
    if len(b) >= 7 and b[0] <= 1 and _is_lzma(b[1:]):
        return "lzma", True
    if len(b) >= 2 and b[0] == 0x31 and b[1] < 14:
        return "bzip2", False
    return "zlib", False


def _decoder(src, method, flag, size=None):
    if method == "lzma":
        from compress import lzma, bcj
        head = src.read(6 if flag else 5)
        if len(head) < (6 if flag else 5):
            raise DataError("datos LZMA truncados")
        r = lzma.LzmaReader(src, head[-5:], size)
        return bcj.X86Reader(r) if flag and head[0] == 1 else r
    if method == "bzip2":
        from compress import bzip2
        return bzip2.Bzip2Reader(src, nsis=True)
    from compress import inflate
    return inflate.InflateReader(src)


class Installer:
    def __init__(self, region, start=None):
        self.region = region
        fh = find(region) if start is None else start
        if fh < 0:
            raise Unsupported("no se encontro la cabecera NSIS dentro del instalador")
        head = region.read_at(fh, 28)
        self.flags, self.header_size, self.archive_size = u32(head, 0), u32(head, 20), u32(head, 24)
        if self.archive_size < 28 or fh + self.archive_size > region.size + 4:
            raise Unsupported("el instalador NSIS esta incompleto o danado")
        if self.header_size > 64 << 20:
            raise Unsupported("cabecera NSIS no valida")
        self.data_at = fh + 28
        self.data_end = fh + self.archive_size - (0 if self.flags & 4 else 4)   # without the CRC
        first = region.read_at(self.data_at, 16)
        csize = u32(first, 0)
        if csize == self.header_size:
            self.solid, self.method, self.flag = False, "copy", False
        else:
            # the order 7-Zip tries them in
            m, flag = _method(first)
            if m == "lzma":
                self.solid, self.method, self.flag = True, m, flag
            elif _method(first[4:])[0] == "lzma" or first[3] == 0x80:
                self.solid = False
                self.method, self.flag = _method(first[4:])
            else:
                self.solid, self.method, self.flag = True, m, flag
        self._read_header()

    # ---- the header ----
    def _read_header(self):
        if self.solid:
            self.stream = _decoder(RegionSource(self.region, self.data_at, self.data_end - self.data_at),
                                   self.method, self.flag)
            n = self.stream.read(4)
            if len(n) < 4 or u32(n) != self.header_size:
                raise Unsupported("no se pudo descomprimir la cabecera NSIS (%s)" % self.method)
            self.header = read_all(self.stream, self.header_size)
            self.stream_pos = 0                 # in the data after the header
        else:
            n = u32(self.region.read_at(self.data_at, 4))
            if n & 0x80000000:
                src = RegionSource(self.region, self.data_at + 4, n & 0x7FFFFFFF)
                self.header = read_all(_decoder(src, self.method, self.flag), self.header_size)
            else:
                self.header = self.region.read_at(self.data_at + 4, n)
            self.files_at = self.data_at + 4 + (n & 0x7FFFFFFF)
        h = self.header
        if len(h) < self.header_size or len(h) < 4 + 8 * 8:
            raise Unsupported("no se pudo descomprimir la cabecera NSIS")
        blocks = [struct.unpack_from("<II", h, 4 + 8 * i) for i in range(8)]
        self.entries_at, self.n_entries = blocks[2]
        self.strings_at = blocks[3][0]
        lang_at, n_lang = blocks[4]
        ends = sorted(set(b[0] for b in blocks if b[0] > self.strings_at)) + [len(h)]
        self.strings_end = ends[0]
        if not (0 < self.entries_at < len(h) and self.entries_at + ENTRY * self.n_entries <= len(h)
                and self.strings_at < len(h)):
            raise Unsupported("cabecera NSIS no valida (version de NSIS desconocida)")
        s = h[self.strings_at:self.strings_end]
        self.unicode = len(s) >= 2 and s[0] == 0 and s[1] == 0
        if self.unicode:
            self.codes = 3
            for i in range(0, len(s) - 1, 2):
                if s[i + 1] == 0xE0 and s[i] <= 3:
                    self.codes = 2                    # Jim Park's Unicode NSIS 2
                    break
        else:
            new = sum(1 for c in s if 1 <= c <= 4)
            old = sum(1 for c in s if c >= 252)
            self.codes = 3 if new >= old else 1
        # the first language table: its strings ($(^Name) and the like)
        self.lang = None
        if n_lang:
            nxt = [b[0] for b in blocks if b[0] > lang_at] + [len(h)]
            size = (min(nxt) - lang_at) // n_lang
            if size > 10:
                self.lang = (lang_at, (size - 10) // 4)

    def entry(self, i):
        return struct.unpack_from("<7i", self.header, self.entries_at + ENTRY * i)

    # ---- strings ----
    def _char(self, at):
        h = self.header
        if self.unicode:
            return h[at] | h[at + 1] << 8 if at + 1 < self.strings_end else 0
        return h[at] if at < self.strings_end else 0

    def string(self, ptr, vars=None, depth=0):
        if ptr < 0:
            return self.lang_string(-(ptr + 1), vars, depth)
        w = 2 if self.unicode else 1
        at = self.strings_at + ptr * w
        out = []
        if self.codes == 3:
            LANG, SHELL_, VAR, SKIP = 1, 2, 3, 4
        elif self.codes == 2:
            SKIP, VAR, SHELL_, LANG = 0xE000, 0xE001, 0xE002, 0xE003
        else:
            SKIP, VAR, SHELL_, LANG = 252, 253, 254, 255
        while at < self.strings_end:
            c = self._char(at)
            at += w
            if c == 0:
                break
            if c in (LANG, SHELL_, VAR, SKIP):
                if self.unicode:
                    d = self._char(at)
                    at += 2
                    b1, b2 = d & 0xFF, d >> 8
                else:
                    if c == SKIP:
                        out.append(chr(self._char(at)))
                        at += 1
                        continue
                    b1, b2 = self._char(at), self._char(at + 1)
                    at += 2
                if c == SKIP:
                    out.append(chr(d))
                    continue
                n = (b1 & 0x7F) | ((b2 & 0x7F) << 7)
                if c == VAR:
                    out.append(self.var(n, vars))
                elif c == SHELL_:
                    out.append(self.shell(b1, b2))
                else:
                    out.append(self.lang_string(n, vars, depth))
                continue
            out.append(chr(c))
        return "".join(out)

    def var(self, n, vars):
        if n < 10:
            name = "$%d" % n
        elif n < 20:
            name = "$R%d" % (n - 10)
        elif n - 20 < len(VARS):
            name = "$" + VARS[n - 20]
        else:
            name = "$_%d_" % n
        if vars is not None and name in vars:
            return vars[name]
        return name

    def shell(self, b1, b2):
        if b1 & 0x80:
            # the folder is read from the registry: the value's name is a string
            name = self.string(b1 & 0x3F)
            if "CommonFiles" in name:
                return "$COMMONFILES"
            return "$PROGRAMFILES"
        name = SHELL.get(b1) or SHELL.get(b2)
        return "$" + (name or "SHELL%d" % b1)

    def lang_string(self, n, vars=None, depth=0):
        if self.lang is None or depth > 4 or n >= self.lang[1]:
            return ""
        ptr = struct.unpack_from("<i", self.header, self.lang[0] + 10 + 4 * n)[0]
        if ptr < 0:
            return ""
        return self.string(ptr, vars, depth + 1)

    # ---- the script ----
    def plan(self):
        """Walk the script once, in order: the files it extracts and where,
        its shortcuts and its Uninstall registry values."""
        vars = {"$OUTDIR": "$INSTDIR"}
        files = []                      # (windows path, data position)
        links = []                      # (link path, target)
        reg = {}
        for i in range(self.n_entries):
            e = self.entry(i)
            op = e[0]
            try:
                if op == EW_CREATEDIR and e[2] == 1:
                    vars["$OUTDIR"] = self.string(e[1], vars).rstrip("\\")
                elif op == EW_ASSIGNVAR and e[3] == 0 and e[4] == 0 and 0 <= e[1] < 1024:
                    name = self.var(e[1], None)
                    if name != "$INSTDIR":
                        vars[name] = self.string(e[2], vars)
                elif op == EW_EXTRACTFILE:
                    name = self.string(e[2], vars)
                    if not name:
                        continue
                    if not (name.startswith("$") or ":" in name or name.startswith("\\")):
                        name = vars["$OUTDIR"] + "\\" + name
                    files.append((name, e[3]))
                elif 40 <= op <= 80:
                    self._other(e, vars, links, reg)
            except (IndexError, struct.error):
                continue
        return files, links, reg

    def _other(self, e, vars, links, reg):
        """Shortcuts and registry values, recognised by their shape (their
        opcode numbers moved between NSIS versions)."""
        if e[1] >= 0 and e[2] > 0:
            link = self.string(e[1], vars)
            if link.lower().endswith(".lnk"):
                links.append((link, self.string(e[2], vars)))
                return
        if e[2] > 0 and e[3] > 0 and e[4] != 0:
            key = self.string(e[2], vars)
            if "\\uninstall\\" in key.lower():
                value = self.string(e[3], vars)
                if value in UNINSTALL_VALUES and value not in reg:
                    reg[value] = self.string(e[4], vars)

    def install_dir(self):
        """The InstallDir the script was compiled with (when it is where NSIS 2/3 keep it)."""
        try:
            ptr = struct.unpack_from("<i", self.header, 280)[0]
            s = self.string(ptr) if 0 < ptr < (self.strings_end - self.strings_at) else ""
        except struct.error:
            s = ""
        return s if ("\\" in s or s.startswith("$")) else ""

    # ---- data ----
    def _data(self, pos):
        """A reader for the data block at `pos` (non-solid installers)."""
        at = self.files_at + pos
        n = u32(self.region.read_at(at, 4))
        if n & 0x80000000:
            m, flag = _method(self.region.read_at(at + 4, 8))
            return _decoder(RegionSource(self.region, at + 4, n & 0x7FFFFFFF), m, flag)
        return RegionSource(self.region, at + 4, n)

    def extract(self, wanted, sink, progress=None):
        """wanted: {data position: [target...]}; sink(target) -> open file or None."""
        count = 0
        for pos in sorted(wanted):
            if self.solid:
                if pos < self.stream_pos:
                    continue
                if pos > self.stream_pos:
                    self.stream_pos += skip(self.stream, pos - self.stream_pos)
                n = self.stream.read(4)
                if len(n) < 4:
                    raise Unsupported("los datos del instalador NSIS estan incompletos")
                size = u32(n)
                self.stream_pos += 4 + size
                outs = [o for o in (sink(t) for t in wanted[pos]) if o is not None]
                left = size
                while left > 0:
                    piece = self.stream.read(min(65536, left))
                    if not piece:
                        break
                    for o in outs:
                        o.write(piece)
                    left -= len(piece)
                for o in outs:
                    o.close()
                if left:
                    raise Unsupported("los datos del instalador NSIS estan incompletos")
            else:
                r = self._data(pos)
                outs = [o for o in (sink(t) for t in wanted[pos]) if o is not None]
                while True:
                    piece = r.read(65536)
                    if not piece:
                        break
                    for o in outs:
                        o.write(piece)
                for o in outs:
                    o.close()
            count += len(wanted[pos])
            if progress:
                progress(wanted[pos][0][1])
        return count


def split_root(path):
    """'$INSTDIR\\bin\\a.exe' -> ('INSTDIR', 'bin/a.exe'); root None: not copied."""
    p = path.replace("/", "\\")
    if not p.startswith("$"):
        return None, ""
    i = 1
    while i < len(p) and (p[i].isalpha() or p[i].isdigit() or p[i] == "_"):
        i += 1
    name = p[1:i]
    return ROOTS.get(name), safe_rel(p[i:].replace("\\", "/"))


def install(region, dest, fallback, progress=None):
    from pywin import installers
    inst = Installer(region)
    files, links, reg = inst.plan()
    name = reg.get("DisplayName", "").strip()
    if not name or "$" in name:
        for link, target in links:
            if target.lower().endswith(".exe") and "unins" not in target.lower():
                name = link.replace("/", "\\").rsplit("\\", 1)[-1][:-4]
                break
    if not name or "$" in name:
        d = inst.install_dir()
        name = d.rstrip("\\").rsplit("\\", 1)[-1] if d else ""
    if not name or "$" in name:
        name = fallback
    name = safe_rel(name).replace("/", " ") or fallback
    folder = dest.folder(name)
    roots = {"INSTDIR": folder}

    def root(sym):
        if sym not in roots:
            first, _, rest = sym.partition("/")
            roots[sym] = dest.root(first) + ("/" + rest if rest else "")
        return roots[sym]

    wanted = {}
    archives = []                       # .7z files the script unpacks with a plugin (electron-builder)
    seen = set()
    for path, pos in files:
        sym, rel = split_root(path)
        low = path.lower()
        if sym is None or not rel:
            if low.endswith(".7z") and ("$pluginsdir" in low or "$temp" in low):
                tmp = dest.temp() + "/" + rel.rsplit("/", 1)[-1]
                archives.append(tmp)
                wanted.setdefault(pos, []).append((tmp, rel))
            continue
        target = root(sym) + "/" + rel
        if target.lower() in seen:
            continue                    # the same file for another case (32/64 bits): the first one
        seen.add(target.lower())
        wanted.setdefault(pos, []).append((target, rel))

    def sink(t):
        make_dirs(t[0].rsplit("/", 1)[0])
        return open(t[0], "wb")
    count = inst.extract(wanted, sink, progress)
    count -= len(archives)
    if archives:
        count += _unpack_7z(archives, folder, progress)
    # the program: what the Start menu shortcuts point at
    shortcuts = []
    for link, target in links:
        sym, rel = split_root(target)
        if sym is None or not rel or not rel.lower().endswith(".exe") or "unins" in rel.lower():
            continue
        host = root(sym) + "/" + rel
        item = (link.replace("/", "\\").rsplit("\\", 1)[-1][:-4], host)
        if (host.lower() in seen or _exists(host)) and item not in shortcuts:   # Start menu and desktop: one each
            shortcuts.append(item)
    exe = None
    for _, host in shortcuts:
        if _exists(host):
            exe = host
            break
    if exe is None:
        exe = installers._main_exe(folder, [name] + [s[0] for s in shortcuts])
    if count == 0:
        raise Unsupported("el instalador NSIS no copia ningun archivo que PyWin sepa colocar")
    res = installers._result(name, folder, exe, count, reg.get("Publisher", ""), reg.get("DisplayVersion", ""))
    res["shortcuts"] = shortcuts
    return res


def _exists(p):
    import os
    try:
        os.stat(p)
        return True
    except OSError:
        return False


def _unpack_7z(paths, folder, progress):
    """electron-builder: the program is app-64.7z (or -32, -arm64), unpacked by a plugin."""
    import os
    from pywin.installers import sevenzip
    from pywin.installers.binfile import Region, file_size

    def rank(p):
        low = p.lower()
        return (0 if "64" in low and "arm" not in low else 1 if "32" not in low and "arm" not in low else 2,
                -file_size(p) if _exists(p) else 0)
    paths = sorted(set(p for p in paths if _exists(p)), key=rank)
    count = 0
    for p in paths[:1]:
        f = open(p, "rb")
        try:
            a = sevenzip.Archive(Region(f, 0, file_size(p)))

            def sink(x):
                rel = safe_rel(x.name)
                if not rel:
                    return None
                make_dirs((folder + "/" + rel).rsplit("/", 1)[0])
                return open(folder + "/" + rel, "wb")
            count += a.extract(sink, progress)
        finally:
            f.close()
    for p in paths:
        try:
            os.remove(p)
        except OSError:
            pass
    return count
