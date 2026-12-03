# Windows Installer packages (.msi), read without Windows Installer: the
# database tables that say which file goes in which folder (File, Component,
# Directory), the cabinets that hold them (Media) and the product's name
# (Property). Custom actions (programs the package runs while installing)
# are not run.
#
# How the tables are stored follows Wine's dlls/msi (table.c, string.c;
# LGPL 2.1): each table is a stream named with a compact encoding, its data
# column by column; text is a number into a shared string pool.
#
#   db = Database(Compound(region))
#   db.table("File")        # [{"File": ..., "FileName": ..., ...}]
#   plan(db)                # what to install where (see below)
from pywin.installers.binfile import Unsupported, u16, u32, safe_rel, text

MSITYPE_VALID, MSITYPE_STRING, MSITYPE_NULLABLE = 0x0100, 0x0800, 0x1000


def _mime2utf(x):
    if x < 10:
        return chr(x + 48)
    if x < 36:
        return chr(x - 10 + 65)
    if x < 62:
        return chr(x - 36 + 97)
    return "." if x == 62 else "_"


def decode_name(name):
    """A stream's stored name -> (its real name, is it a table)."""
    out = []
    table = False
    for i, ch in enumerate(name):
        c = ord(ch)
        if i == 0 and c == 0x4840:
            table = True
            continue
        if 0x3800 <= c < 0x4840:
            if c >= 0x4800:
                out.append(_mime2utf(c - 0x4800))
            else:
                c -= 0x3800
                out.append(_mime2utf(c & 0x3F))
                out.append(_mime2utf((c >> 6) & 0x3F))
        else:
            out.append(ch)
    return "".join(out), table


class Database:
    def __init__(self, compound):
        self.cf = compound
        self.streams = {}                     # real name -> stored name
        self.tables_raw = {}
        for stored in compound.names():
            name, is_table = decode_name(stored)
            if is_table:
                self.tables_raw[name] = stored
            else:
                self.streams[name] = stored
        self._strings()
        self.columns = {}                     # table -> [(number, name, type)]
        for row in self._rows("_Columns", [("Table", 0x0D48), ("Number", 0x1502), ("Name", 0x0D48),
                                            ("Type", 0x1502)]):
            self.columns.setdefault(row["Table"], []).append((row["Number"], row["Name"], row["Type"]))
        for cols in self.columns.values():
            cols.sort()

    def _strings(self):
        pool = self._raw("_StringPool")
        data = self._raw("_StringData")
        if pool is None or data is None:
            raise ValueError("no es un paquete .msi (sin tabla de textos)")
        self.ref_size = 3 if u16(pool, 2) & 0x8000 else 2
        cp = u16(pool, 0) | (u16(pool, 2) & 0x7FFF) << 16
        self.strings = [""]
        off = 0
        i = 1
        count = len(pool) // 4
        while i < count:
            length, refs = u16(pool, 4 * i), u16(pool, 4 * i + 2)
            if length == 0 and refs == 0:
                self.strings.append("")
                i += 1
                continue
            if length == 0:                   # a string of 64 KiB or more: the length comes next
                length = u16(pool, 4 * i + 4) | refs << 16
                i += 2
            else:
                i += 1
            raw = data[off:off + length]
            off += length
            self.strings.append(text(raw) if cp in (0, 65001) else "".join(chr(b) for b in raw))

    def _raw(self, table):
        stored = self.tables_raw.get(table)
        if stored is None:
            return None
        s = self.cf.stream(stored)
        return s.read() if s is not None else b""

    def _width(self, kind):
        if kind & MSITYPE_STRING and (kind & ~MSITYPE_NULLABLE) & 0xFFFF == MSITYPE_STRING | MSITYPE_VALID:
            return 2                          # a binary (stream) column
        if kind & MSITYPE_STRING:
            return self.ref_size
        return 2 if (kind & 0xFF) <= 2 else 4

    def _rows(self, table, cols):
        raw = self._raw(table)
        if not raw:
            return []
        widths = [self._width(k) for _, k in cols]
        row_size = sum(widths)
        if not row_size:
            return []
        n = len(raw) // row_size
        out = [{} for _ in range(n)]
        at = 0
        for (name, kind), w in zip(cols, widths):     # stored column by column
            is_str = kind & MSITYPE_STRING
            for r in range(n):
                if w == 2:
                    v = raw[at] | raw[at + 1] << 8
                elif w == 3:
                    v = raw[at] | raw[at + 1] << 8 | raw[at + 2] << 16
                else:
                    v = u32(raw, at)
                at += w
                if is_str:
                    out[r][name] = self.strings[v] if v < len(self.strings) else ""
                elif v == 0:
                    out[r][name] = None
                else:
                    v ^= 0x8000 if w == 2 else 0x80000000
                    if w == 2 and v >= 0x8000:
                        v -= 0x10000
                    elif w == 4 and v >= 0x80000000:
                        v -= 1 << 32
                    out[r][name] = v
        return out

    def table(self, name):
        cols = self.columns.get(name)
        if not cols:
            return []
        return self._rows(name, [(n, k) for _, n, k in cols])

    def properties(self):
        return dict((r["Property"], r["Value"]) for r in self.table("Property"))

    def stream(self, name):
        """A stream that is not a table (an embedded cabinet, "#name" in Media)."""
        stored = self.streams.get(name)
        if stored is None:
            for real, st in self.streams.items():
                if real.lower() == name.lower():
                    stored = st
                    break
        return self.cf.stream(stored) if stored is not None else None


def _long(name):
    """'SHORT~1|Long name' -> 'Long name'."""
    return name.split("|", 1)[-1]


# Standard folders -> the root they stand for (install.py knows where each is)
ROOTS = {"ProgramFilesFolder": "PF", "ProgramFiles64Folder": "PF", "ProgramFiles6432Folder": "PF",
         "CommonFilesFolder": "PF/Common Files", "CommonFiles64Folder": "PF/Common Files",
         "CommonFiles6432Folder": "PF/Common Files",
         "LocalAppDataFolder": "LOCALAPPDATA", "AppDataFolder": "APPDATA", "CommonAppDataFolder": "PROGRAMDATA",
         "ProgramMenuFolder": "PROGRAMS", "StartMenuFolder": "STARTMENU", "StartupFolder": "PROGRAMS/Startup",
         "DesktopFolder": "DESKTOP", "PersonalFolder": "DOCUMENTS", "SystemFolder": "SYSTEM",
         "System64Folder": "SYSTEM", "System16Folder": "SYSTEM", "WindowsFolder": "WINDOWS",
         "FontsFolder": "WINDOWS/Fonts", "TempFolder": "TEMP", "TemplateFolder": "WINDOWS/Templates"}


def directories(db, product):
    """Directory key -> (root, relative path). Folders under TARGETDIR that are
    no standard folder end up in Program Files/<product>."""
    rows = dict((r["Directory"], r) for r in db.table("Directory"))
    done = {}

    def resolve(key, depth=0):
        if key in done:
            return done[key]
        if key in ROOTS:
            root, _, rel = ROOTS[key].partition("/")
            done[key] = (root, rel)
            return done[key]
        r = rows.get(key)
        parent = r and r.get("Directory_Parent")
        if r is None or depth > 64 or not parent or parent == key:
            done[key] = ("PF", safe_rel(product))           # TARGETDIR / SourceDir
            return done[key]
        root, rel = resolve(parent, depth + 1)
        target = (r.get("DefaultDir") or ".").split(":", 1)[0]
        part = _long(target)
        if part not in (".", "SourceDir", "SOURCEDIR") and part:
            part = safe_rel(part)
            if root == "PF" and not rel and parent not in ROOTS:
                rel = safe_rel(product)                     # straight under TARGETDIR: keep it together
            rel = (rel + "/" + part) if rel else part
        done[key] = (root, rel)
        return done[key]
    return resolve


def plan(db):
    """{"name", "publisher", "version", "files": {file key: (root, relative path, size)},
    "cabinets": [cabinet names ("#stream" inside the .msi)]}"""
    props = db.properties()
    product = props.get("ProductName") or "Programa"
    where = directories(db, product)
    components = dict((r["Component"], r["Directory_"]) for r in db.table("Component"))
    files = {}
    for r in db.table("File"):
        d = components.get(r["Component_"])
        if d is None:
            continue
        root, rel = where(d)
        name = safe_rel(_long(r["FileName"] or r["File"]))
        if not name:
            continue
        files[r["File"]] = (root, (rel + "/" + name) if rel else name, r.get("FileSize") or 0,
                            r.get("Sequence") or 0)
    media = sorted(db.table("Media"), key=lambda m: m.get("LastSequence") or 0)
    cabinets = [m["Cabinet"] for m in media if m.get("Cabinet")]
    return {"name": product, "publisher": props.get("Manufacturer") or "", "version": props.get("ProductVersion") or "",
            "code": props.get("ProductCode") or "", "files": files, "cabinets": cabinets,
            "shortcuts": [_long(s.get("Name") or "") for s in db.table("Shortcut")]}


def check_supported(db):
    """Unsupported with the reason when a package cannot be installed by copying files."""
    for r in db.table("File"):
        if (r.get("Attributes") or 0) & 0x2000:             # msidbFileAttributesNoncompressed
            raise Unsupported("los archivos del paquete van sueltos junto al .msi (paquete sin comprimir): "
                              "copia la carpeta completa del instalador")
