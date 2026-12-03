"""PyWin's installer unpackers (pyos/lib/pywin/installers), run on the PC with
CPython: synthetic packages are built here, in Python, and unpacked.

    python tools/test_installers.py

The fixture builders (fake_squirrel_setup, fake_msi...) are also used by
tools/test_pywin.py to try the same packages inside SnakeyOS.
"""
import io
import os
import struct
import sys
import tempfile
import types
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "pyos" / "lib"

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append(bool(ok))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok and detail:
        print("      " + str(detail)[:1500])


def load_installers():
    """pywin.installers without pywin/__init__.py (that one needs the kernel)."""
    if "pywin" not in sys.modules:
        pkg = types.ModuleType("pywin")
        pkg.__path__ = [str(LIB / "pywin")]
        sys.modules["pywin"] = pkg
    import pywin.installers as I
    return I


# ---- fixtures ----

def fake_exe_body(tag=b"programa"):
    """Something that starts like an .exe (enough for file lists and sizes)."""
    return b"MZ" + b"\0" * 62 + tag * 50


def zip_bytes(files, method=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def build_pe(bits=32, resources=(), overlay=b"", cert=b"", sections=()):
    """A small PE file: an .rsrc section with resources [(type, name, data)]
    (type/name: int or str), then the overlay and maybe a signature."""
    # resource tree: types -> names -> one language each -> data
    types_ = []
    for t, n, d in resources:
        for entry in types_:
            if entry[0] == t:
                entry[1].append((n, d))
                break
        else:
            types_.append((t, [(n, d)]))

    def table(entries):                         # entries: [(key, offset)]; key int or ("str", off)
        named = [e for e in entries if isinstance(e[0], tuple)]
        ids = [e for e in entries if not isinstance(e[0], tuple)]
        out = struct.pack("<IIHHHH", 0, 0, 0, 0, len(named), len(ids))
        for k, off in named + ids:
            out += struct.pack("<II", (0x80000000 | k[1]) if isinstance(k, tuple) else k, off)
        return out
    # sizes first, offsets after (two passes)
    n_tables = 1 + len(types_) + sum(len(ns) for _, ns in types_)
    n_entries = len(types_) + sum(len(ns) for _, ns in types_) * 2
    tables_size = 16 * n_tables + 8 * n_entries
    leaves_at = tables_size
    n_leaves = sum(len(ns) for _, ns in types_)
    strings_at = leaves_at + 16 * n_leaves
    strings = b""
    string_off = {}
    for t, ns in types_:
        for k in [t] + [n for n, _ in ns]:
            if isinstance(k, str) and k not in string_off:
                string_off[k] = strings_at + len(strings)
                strings += struct.pack("<H", len(k)) + k.encode("utf-16-le")
    data_at = (strings_at + len(strings) + 15) & ~15
    rsrc_rva = 0x1000
    blobs = b""
    blob_off = []
    for _, ns in types_:
        for _, d in ns:
            blob_off.append(data_at + len(blobs))
            blobs += d + b"\0" * ((-len(d)) % 8)
    key = lambda k: ("str", string_off[k]) if isinstance(k, str) else k
    # lay out tables: root, then per type: its name table, then per name: its language table
    root_entries, rest = [], b""
    at = 16 + 8 * len(types_)
    leaf_i = 0
    for t, ns in types_:
        name_tab_at = at
        name_tab_size = 16 + 8 * len(ns)
        lang_at = name_tab_at + name_tab_size
        name_entries = []
        langs = b""
        for n, d in ns:
            name_entries.append((key(n), 0x80000000 | (lang_at + len(langs))))
            langs += table([(1033, leaves_at + 16 * leaf_i)])
            leaf_i += 1
        rest += table(name_entries) + langs
        root_entries.append((key(t), 0x80000000 | name_tab_at))
        at = lang_at + len(langs)
    tree = table(root_entries) + rest
    assert len(tree) == tables_size, (len(tree), tables_size)
    leaves = b""
    k = 0
    for _, ns in types_:
        for _, d in ns:
            leaves += struct.pack("<IIII", rsrc_rva + blob_off[k], len(d), 0, 0)
            k += 1
    rsrc = tree + leaves + strings
    rsrc += b"\0" * (data_at - len(rsrc)) + blobs
    rsrc += b"\0" * ((-len(rsrc)) % 512)
    # headers
    nsec = 1 + len(sections)
    e_lfanew = 0x80
    opt_size = 240 if bits == 64 else 224
    hdr = bytearray(0x400)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, e_lfanew)
    hdr[e_lfanew:e_lfanew + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", hdr, e_lfanew + 4, 0x8664 if bits == 64 else 0x14C, nsec, 0, 0, 0, opt_size,
                     0x22 if bits == 64 else 0x102)
    opt = e_lfanew + 24
    struct.pack_into("<H", hdr, opt, 0x20B if bits == 64 else 0x10B)
    struct.pack_into("<I", hdr, opt + 56, 0x1000 + len(rsrc) + 0x1000 * len(sections))    # SizeOfImage
    dirs = opt + (112 if bits == 64 else 96)
    struct.pack_into("<I", hdr, dirs - 4, 16)
    if resources:
        struct.pack_into("<II", hdr, dirs + 8 * 2, rsrc_rva, len(tree) + len(leaves) + len(strings))
    sec = opt + opt_size
    body_at = 0x400
    hdr[sec:sec + 8] = b".rsrc\0\0\0"
    struct.pack_into("<IIII", hdr, sec + 8, len(rsrc), rsrc_rva, len(rsrc), body_at)
    body = rsrc
    for i, name in enumerate(sections):
        s = sec + 40 * (i + 1)
        hdr[s:s + 8] = name.encode().ljust(8, b"\0")
        struct.pack_into("<IIII", hdr, s + 8, 512, rsrc_rva + len(rsrc) + 0x1000 * i, 512, body_at + len(body))
        body += b"\0" * 512
    data = bytes(hdr) + body + overlay
    if cert:
        struct.pack_into("<II", hdr, dirs + 8 * 4, len(data), len(cert))
        data = bytes(hdr) + body + overlay + cert
    return data


APP_FILES = {
    "lib/net45/Claude.exe": fake_exe_body(b"claude"),
    "lib/net45/squirrel.exe": fake_exe_body(b"update"),
    "lib/net45/libEGL.dll": b"MZ egl",
    "lib/net45/v8_context_snapshot.bin": b"\1\2\3" * 1000,
    "lib/net45/icudtl.dat": b"icu" * 100,
    "lib/net45/resources/app.asar": b"asar" * 3000,
    "lib/net45/locales/es.pak": b"pak",
}
NUSPEC = ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://schemas.microsoft.com/packaging/2010/07/'
          'nuspec.xsd"><metadata><id>AnthropicClaude</id><version>0.9.3</version><title>Claude</title>'
          '<authors>Anthropic, PBC</authors><description>Claude &amp; amigos</description></metadata></package>')


def fake_nupkg(method=zipfile.ZIP_DEFLATED):
    files = {"AnthropicClaude.nuspec": NUSPEC, "[Content_Types].xml": "<Types/>", "_rels/.rels": "<Relationships/>"}
    files.update(APP_FILES)
    return zip_bytes(files, method)


def fake_squirrel_setup(inner_method=zipfile.ZIP_DEFLATED):
    """Squirrel's Setup.exe: a zip in the DATA 131 resource with the full .nupkg."""
    setup_zip = zip_bytes({"Update.exe": fake_exe_body(b"update"), "RELEASES": "abc AnthropicClaude-0.9.3-full.nupkg 1",
                           "AnthropicClaude-0.9.3-full.nupkg": fake_nupkg()}, inner_method)
    return build_pe(32, [(3, 1, b"icon" * 10), ("DATA", 131, setup_zip)], cert=b"\0" * 64)


def fake_velopack_setup():
    """A 64-bit Setup.exe with the .nupkg appended (and a signature after it)."""
    files = {"MiApp.nuspec": NUSPEC.replace("<title>Claude</title>", "<title>Mi App</title>"),
             "lib/app/MiApp.exe": fake_exe_body(b"miapp"), "lib/app/datos/a.txt": "hola"}
    return build_pe(64, [(3, 1, b"icon")], overlay=zip_bytes(files), cert=b"\x30\x82" + b"\0" * 200)


MANIFEST = ('<?xml version="1.0" encoding="utf-8"?><Package xmlns="http://schemas.microsoft.com/appx/manifest/'
            'foundation/windows10" xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10">'
            '<Identity Name="Anthropic.Claude" Publisher="CN=Anthropic" Version="1.2.3.0" '
            'ProcessorArchitecture="%s"/><Properties><DisplayName>Claude</DisplayName><PublisherDisplayName>'
            'Anthropic</PublisherDisplayName><Logo>Assets\\logo.png</Logo></Properties><Applications>'
            '<Application Id="Claude" Executable="app\\Claude App.exe" EntryPoint="Windows.FullTrustApplication">'
            '<uap:VisualElements DisplayName="Claude" Description="x"/></Application></Applications></Package>')


def fake_msix(arch="x64"):
    return zip_bytes({"AppxManifest.xml": MANIFEST % arch, "AppxBlockMap.xml": "<BlockMap/>",
                      "[Content_Types].xml": "<Types/>", "AppxSignature.p7x": b"sig",
                      "app/Claude%20App.exe": fake_exe_body(arch.encode()), "Assets/logo.png": b"\x89PNG",
                      "app/resources/app.asar": b"asar"})


def fake_msixbundle():
    bm = ('<?xml version="1.0"?><Bundle xmlns="http://schemas.microsoft.com/appx/2013/bundle"><Packages>'
          '<Package Type="application" Version="1.2.3.0" Architecture="x86" FileName="Claude_x86.msix"/>'
          '<Package Type="resource" Version="1.2.3.0" ResourceId="es" FileName="Claude_es.msix"/>'
          '<Package Type="application" Version="1.2.3.0" Architecture="x64" FileName="Claude_x64.msix"/>'
          '</Packages></Bundle>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AppxMetadata/AppxBundleManifest.xml", bm, zipfile.ZIP_DEFLATED)
        z.writestr("Claude_x86.msix", fake_msix("x86"), zipfile.ZIP_STORED)
        z.writestr("Claude_x64.msix", fake_msix("x64"), zipfile.ZIP_DEFLATED)     # unpacked to a temp file
    return buf.getvalue()


# -- cabinets --

def cab_bytes(files, kind=1, block=32768):
    """A .cab with one folder; kind 0 = stored, 1 = MSZIP (blocks share their history), 3 = LZX (header only)."""
    names = list(files)
    stream = b"".join(files[n] for n in names)
    blocks = []
    hist = b""
    for i in range(0, max(len(stream), 1), block):
        chunk = stream[i:i + block]
        if kind == 1:
            c = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=hist[-32768:]) if hist else zlib.compressobj(
                9, zlib.DEFLATED, -15)
            data = b"CK" + c.compress(chunk) + c.flush()
            hist = (hist + chunk)[-32768:]
        else:
            data = chunk
        blocks.append(struct.pack("<IHH", 0, len(data), len(chunk)) + data)
    header_size = 36
    folder_size = 8
    files_at = header_size + folder_size
    file_tab = b""
    off = 0
    for n in names:
        file_tab += struct.pack("<IIHHHH", len(files[n]), off, 0, 0, 0, 0x20) + n.encode() + b"\0"
        off += len(files[n])
    data_at = files_at + len(file_tab)
    body = b"".join(blocks)
    total = data_at + len(body)
    head = struct.pack("<4sIIIIIBBHHHHH", b"MSCF", 0, total, 0, files_at, 0, 3, 1, 1, len(names), 0, 0, 0)
    folder = struct.pack("<IHH", data_at, len(blocks), kind)
    return head + folder + file_tab + body


# -- compound files (.msi) --

def _utf2mime(c):
    o = ord(c)
    if "0" <= c <= "9":
        return o - 48
    if "A" <= c <= "Z":
        return o - 65 + 10
    if "a" <= c <= "z":
        return o - 97 + 36
    if c == ".":
        return 62
    if c == "_":
        return 63
    return -1


def msi_stream_name(name, table=False):
    """Windows Installer's stream name encoding (two name characters per UTF-16 unit)."""
    out = [chr(0x4840)] if table else []
    i = 0
    while i < len(name):
        a = _utf2mime(name[i])
        if a < 0:
            out.append(name[i])
            i += 1
            continue
        b = _utf2mime(name[i + 1]) if i + 1 < len(name) else -1
        if b >= 0:
            out.append(chr(0x3800 + a + (b << 6)))
            i += 2
        else:
            out.append(chr(0x4800 + a))
            i += 1
    return "".join(out)


def cfb_bytes(streams):
    """An OLE compound file (version 3, 512-byte sectors) with these {name: bytes}
    streams at its root. Streams under 4096 bytes go in the mini stream."""
    SS = 512
    END, FREE, FATSECT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
    names = list(streams)
    mini = b""
    mini_fat = []
    big = []
    entries = []                                      # (name, start, size)
    for n in names:
        d = streams[n]
        if len(d) < 4096:
            start = len(mini) // 64
            count = max(1, (len(d) + 63) // 64)
            for k in range(count):
                mini_fat.append(start + k + 1 if k < count - 1 else END)
            mini += d + b"\0" * (count * 64 - len(d))
            entries.append((n, start if d else END, len(d)))
        else:
            big.append(n)
            entries.append((n, None, len(d)))
    n_dir = (len(entries) + 1 + 3) // 4
    mf_bytes = b"".join(struct.pack("<I", v) for v in mini_fat)
    n_mfat = (len(mf_bytes) + SS - 1) // SS
    n_mini = (len(mini) + SS - 1) // SS
    big_sizes = [(len(streams[n]) + SS - 1) // SS for n in big]
    content = n_dir + n_mfat + n_mini + sum(big_sizes)
    n_fat = 1
    while n_fat * (SS // 4) < content + n_fat:
        n_fat += 1
    fat = [FATSECT] * n_fat
    at = n_fat

    def chain(count):
        nonlocal at
        first = at
        for k in range(count):
            fat.append(at + 1 if k < count - 1 else END)
            at += 1
        return first if count else END
    dir_first = chain(n_dir)
    mfat_first = chain(n_mfat)
    mini_first = chain(n_mini)
    big_first = {n: chain(c) for n, c in zip(big, big_sizes)}
    fat += [FREE] * (n_fat * (SS // 4) - len(fat))

    def dir_entry(name, kind, start, size, child=FREE, right=FREE):
        raw = name.encode("utf-16-le") + b"\0\0"
        return (raw.ljust(64, b"\0") + struct.pack("<HBBIII", len(raw), kind, 1, FREE, right, child) + b"\0" * 36
                + struct.pack("<IIi", start, size, 0))
    dirs = dir_entry("Root Entry", 5, mini_first if mini else END, len(mini), child=1 if entries else FREE)
    for i, (n, start, size) in enumerate(entries):
        if start is None:
            start = big_first[n]
        dirs += dir_entry(n, 2, start, size, right=i + 2 if i + 1 < len(entries) else FREE)
    dirs += b"\0" * (n_dir * SS - len(dirs))
    header = bytearray(512)
    header[0:8] = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    struct.pack_into("<HHHHH", header, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", header, 0x28, 0, n_fat, dir_first, 0, 4096, mfat_first if n_mfat else END,
                     n_mfat, END, 0)
    for i in range(109):
        struct.pack_into("<I", header, 0x4C + 4 * i, i if i < n_fat else FREE)
    pad = lambda b: b + b"\0" * ((-len(b)) % SS)
    body = b"".join(struct.pack("<I", v) for v in fat) + dirs + pad(mf_bytes) + pad(mini)
    for n in big:
        body += pad(streams[n])
    return bytes(header) + body


class MsiBuilder:
    """The tables of a minimal .msi: column-major rows, a string pool."""
    S, I2, I4 = 0x0D48, 0x1502, 0x0104

    def __init__(self):
        self.strings = [""]
        self.index = {"": 0}
        self.tables = {}

    def sid(self, s):
        if s not in self.index:
            self.index[s] = len(self.strings)
            self.strings.append(s)
        return self.index[s]

    def table(self, name, cols, rows):
        self.tables[name] = (cols, rows)

    def _data(self, cols, rows):
        out = b""
        for k, (cname, ctype) in enumerate(cols):
            for r in rows:
                v = r[k]
                if ctype & 0x0800:
                    out += struct.pack("<H", self.sid(v or ""))
                elif (ctype & 0xFF) <= 2:
                    out += struct.pack("<H", 0 if v is None else (v + 0x8000) & 0xFFFF)
                else:
                    out += struct.pack("<I", 0 if v is None else (v + 0x80000000) & 0xFFFFFFFF)
        return out

    def streams(self, extra):
        col_rows = []
        for t, (cols, _) in self.tables.items():
            for k, (cname, ctype) in enumerate(cols):
                col_rows.append((t, k + 1, cname, ctype))
        out = {}
        for t, (cols, rows) in self.tables.items():
            out[msi_stream_name(t, True)] = self._data(cols, rows)
        out[msi_stream_name("_Columns", True)] = self._data(
            [("Table", self.S), ("Number", self.I2), ("Name", self.S), ("Type", self.I2)], col_rows)
        out[msi_stream_name("_Tables", True)] = self._data([("Name", self.S)], [(t,) for t in self.tables])
        pool = struct.pack("<HH", 1252, 0)
        data = b""
        for s in self.strings[1:]:
            raw = s.encode("latin-1")
            pool += struct.pack("<HH", len(raw), 1)
            data += raw
        out[msi_stream_name("_StringPool", True)] = pool
        out[msi_stream_name("_StringData", True)] = data
        for name, blob in extra.items():
            out[msi_stream_name(name)] = blob
        out["\x05SummaryInformation"] = b"\xFE\xFF" + b"\0" * 46
        return out


MSI_FILES = {"claude_exe": b"MZ" + b"claude! " * 9000, "readme": b"Lee esto " * 50, "core_dll": bytes(range(256)) * 200,
             "empty": b""}


def fake_msi(cab_kind=1):
    m = MsiBuilder()
    S, I2, I4 = m.S, m.I2, m.I4
    m.table("Property", [("Property", S), ("Value", S)],
            [("ProductName", "Claude MSI"), ("Manufacturer", "Anthropic"), ("ProductVersion", "2.0.1"),
             ("ProductCode", "{11111111-2222-3333-4444-555555555555}")])
    m.table("Directory", [("Directory", S), ("Directory_Parent", S), ("DefaultDir", S)],
            [("TARGETDIR", None, "SourceDir"), ("ProgramFiles64Folder", "TARGETDIR", "."),
             ("COMPANY", "ProgramFiles64Folder", "ANTHRO~1|Anthropic"), ("INSTALLDIR", "COMPANY", "Claude"),
             ("BIN", "INSTALLDIR", "bin"), ("DOCS", "INSTALLDIR", "DOCUME~1|docs:fuente")])
    m.table("Component", [("Component", S), ("ComponentId", S), ("Directory_", S), ("Attributes", I2),
                          ("Condition", S), ("KeyPath", S)],
            [("Main", "{A}", "INSTALLDIR", 256, None, "claude_exe"), ("Core", "{B}", "BIN", 256, None, "core_dll"),
             ("Docs", "{C}", "DOCS", 256, None, "readme")])
    m.table("File", [("File", S), ("Component_", S), ("FileName", S), ("FileSize", I4), ("Version", S),
                     ("Language", S), ("Attributes", I2), ("Sequence", I4)],
            [("claude_exe", "Main", "CLAUDE~1.EXE|Claude.exe", len(MSI_FILES["claude_exe"]), "2.0.1", None, 0, 1),
             ("core_dll", "Core", "core.dll", len(MSI_FILES["core_dll"]), None, None, 0, 2),
             ("readme", "Docs", "LEEME~1.TXT|Leeme primero.txt", len(MSI_FILES["readme"]), None, None, 0, 3),
             ("empty", "Docs", "vacio.txt", 0, None, None, 0, 4)])
    m.table("Media", [("DiskId", I2), ("LastSequence", I4), ("DiskPrompt", S), ("Cabinet", S), ("VolumeLabel", S),
                      ("Source", S)], [(1, 4, None, "#product.cab", None, None)])
    m.table("Shortcut", [("Shortcut", S), ("Directory_", S), ("Name", S)], [("sc", "ProgramMenuFolder", "Claude")])
    return cfb_bytes(m.streams({"product.cab": cab_bytes(MSI_FILES, cab_kind)}))


def nsis_setup():
    return build_pe(32, [(3, 1, b"icon")], overlay=b"\0\0\0\0\xEF\xBE\xAD\xDENullsoftInst" + b"\0" * 300)


def inno_setup():
    return build_pe(32, [(3, 1, b"icon")], overlay=b"Inno Setup Setup Data (6.2.2)" + b"\0" * 300)


def sevenzip_sfx():
    return build_pe(64, [(3, 1, b"icon")], overlay=b";!@Install@!UTF-8!\n;!@InstallEnd@!7z\xBC\xAF\x27\x1C" + b"\0" * 64)


def zip_sfx():
    return build_pe(64, [(3, 1, b"icon")], overlay=zip_bytes({"Juego/juego.exe": fake_exe_body(b"juego"),
                                                              "Juego/datos.bin": b"x" * 5000}))


class Dest:
    def __init__(self, base):
        self.base = base

    def folder(self, name):
        p = self.base + "/Program Files/" + name
        os.makedirs(p, exist_ok=True)
        return p

    def root(self, sym):
        p = self.base + "/" + {"PF": "Program Files"}.get(sym, sym)
        os.makedirs(p, exist_ok=True)
        return p

    def temp(self):
        p = self.base + "/Temp"
        os.makedirs(p, exist_ok=True)
        return p


def rel_files(folder):
    out = {}
    for dirpath, _, names in os.walk(folder):
        for n in names:
            p = os.path.join(dirpath, n)
            out[os.path.relpath(p, folder).replace(os.sep, "/")] = open(p, "rb").read()
    return out


def run_one(I, tmp, name, data):
    path = os.path.join(tmp, name)
    with open(path, "wb") as f:
        f.write(data)
    info = I.detect(path)
    base = os.path.join(tmp, "out-" + name.replace(" ", "_"))
    res = I.unpack(path, info, Dest(base)) if info["can_unpack"] else None
    return info, res, base


def main():
    I = load_installers()
    from pywin.installers import binfile, cab, cfb, msi, electron
    tmp = tempfile.mkdtemp(prefix="pywin-inst-")

    # the MSZIP history trick: a block that copies from the one before
    hist = os.urandom(20000)
    c = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=hist)
    blk = c.compress(hist[5000:15000] + b"nuevo") + c.flush()
    check("inflate with a preset history (MSZIP blocks)", binfile.inflate_raw(blk, hist) == hist[5000:15000] + b"nuevo")

    # Squirrel / Electron
    info, res, base = run_one(I, tmp, "Claude Setup.exe", fake_squirrel_setup())
    check("Squirrel Setup.exe (32-bit, nupkg in a resource) is recognised",
          info["kind"] == "squirrel" and info["bits"] == 32 and info["can_unpack"], info)
    files = rel_files(res["folder"]) if res else {}
    check("... lib/net45 is installed, metadata from the .nuspec",
          res and res["name"] == "Claude" and res["publisher"] == "Anthropic, PBC" and res["version"] == "0.9.3"
          and files.get("resources/app.asar") == APP_FILES["lib/net45/resources/app.asar"]
          and "Claude.exe" in files and not any(k.endswith(".nuspec") for k in files), (res, sorted(files)))
    check("... the main program is Claude.exe (not squirrel.exe)", res and res["exe"].endswith("/Claude.exe"), res)
    check("... and it is seen to be an Electron app", res and res["chromium"] == "Electron", res)
    check("Electron folder detection: message in Spanish",
          "Chromium/Electron" in electron.message(res["exe"], "Electron") and
          electron.kind_of_exe(res["exe"]) == "Electron", "")
    check("temporary files are removed", not os.listdir(os.path.join(base, "Temp")), os.listdir(os.path.join(base, "Temp")))
    info, res, _ = run_one(I, tmp, "Stored Setup.exe", fake_squirrel_setup(zipfile.ZIP_STORED))
    check("Squirrel with the .nupkg stored (read in place)", res and res["files"] == 7, res)

    # Velopack-like: appended .nupkg + signature
    info, res, _ = run_one(I, tmp, "MiApp-win-Setup.exe", fake_velopack_setup())
    check("appended .nupkg after the image, signature at the end",
          info["kind"] == "nupkg" and res and res["name"] == "Mi App" and res["exe"].endswith("/MiApp.exe")
          and rel_files(res["folder"]).get("datos/a.txt") == b"hola" and res["chromium"] is None, (info, res))

    # a .nupkg on its own
    info, res, _ = run_one(I, tmp, "AnthropicClaude-0.9.3-full.nupkg", fake_nupkg())
    check(".nupkg file", info["kind"] == "nupkg" and res and res["name"] == "Claude", (info, res))

    # MSIX and bundles
    info, res, _ = run_one(I, tmp, "Claude.msix", fake_msix())
    files = rel_files(res["folder"]) if res else {}
    check(".msix: manifest read, names decoded, metadata files left out",
          info["kind"] == "msix" and res and res["name"] == "Claude" and res["publisher"] == "Anthropic"
          and res["version"] == "1.2.3.0" and res["exe"].endswith("/app/Claude App.exe")
          and "AppxBlockMap.xml" not in files and "AppxManifest.xml" in files, (res, sorted(files)))
    info, res, _ = run_one(I, tmp, "Claude.msixbundle", fake_msixbundle())
    check(".msixbundle: the x64 package is chosen",
          info["kind"] == "msixbundle" and res and rel_files(res["folder"]).get("app/Claude App.exe", b"").endswith(
              b"x64" * 50), res)

    # cabinets
    cab_files = {"a.txt": b"hola " * 30000, "b.bin": os.urandom(50000), "c": b""}
    for kind in (0, 1):
        src = binfile.Region(io.BytesIO(cab_bytes(cab_files, kind)))
        got = {}

        class Sink(io.BytesIO):
            def __init__(self, name):
                super().__init__()
                self.name_ = name

            def close(self):
                got[self.name_] = self.getvalue()
        cab.extract(src, lambda n, s: Sink(n))
        check(".cab %s: every file, across blocks" % ("stored" if kind == 0 else "MSZIP"), got == cab_files,
              sorted((k, len(v)) for k, v in got.items()))
    try:
        cab.extract(binfile.Region(io.BytesIO(cab_bytes({"x": b"y"}, 3))), lambda n, s: None)
        check("LZX cabinets are refused with a clear message", False, "no error")
    except binfile.Unsupported as e:
        check("LZX cabinets are refused with a clear message", "LZX" in str(e), str(e))

    # compound file + MSI tables
    blob = os.urandom(10000)
    cf = cfb.Compound(binfile.Region(io.BytesIO(cfb_bytes({"pequeno": b"abc" * 10, "grande": blob}))))
    check("compound file: small (mini stream) and big streams",
          cf.stream("pequeno").read() == b"abc" * 10 and cf.stream("grande").read() == blob
          and cf.stream("grande").read_at(1000, 3000) == blob[1000:4000], "")
    check("MSI stream names decode", msi.decode_name(msi_stream_name("_StringPool", True)) == ("_StringPool", True)
          and msi.decode_name(msi_stream_name("product.cab")) == ("product.cab", False), "")
    info, res, base = run_one(I, tmp, "claude.msi", fake_msi())
    pf = rel_files(os.path.join(base, "Program Files")) if res else {}
    check(".msi: files placed from the Directory/Component/File tables",
          info["kind"] == "msi" and res and pf.get("Anthropic/Claude/Claude.exe") == MSI_FILES["claude_exe"]
          and pf.get("Anthropic/Claude/bin/core.dll") == MSI_FILES["core_dll"]
          and pf.get("Anthropic/Claude/docs/Leeme primero.txt") == MSI_FILES["readme"]
          and pf.get("Anthropic/Claude/docs/vacio.txt") == b"", (res, sorted(pf)))
    check("... product name, publisher, version, folder, program",
          res and res["name"] == "Claude MSI" and res["publisher"] == "Anthropic" and res["version"] == "2.0.1"
          and res["folder"].endswith("Program Files/Anthropic/Claude") and res["exe"].endswith("/Claude.exe")
          and res["missing"] == 0, res)
    path = os.path.join(tmp, "lzx.msi")
    with open(path, "wb") as f:
        f.write(fake_msi(3))
    try:
        I.unpack(path, I.detect(path), Dest(os.path.join(tmp, "out-lzx")))
        check(".msi with LZX: clear message", False, "no error")
    except binfile.Unsupported as e:
        check(".msi with LZX: clear message", "LZX" in str(e), str(e))

    # recognised, not unpacked
    for name, data, kind in (("nsis-setup.exe", nsis_setup(), "nsis"), ("inno-setup.exe", inno_setup(), "inno"),
                             ("7z-sfx.exe", sevenzip_sfx(), "7z")):
        info, res, _ = run_one(I, tmp, name, data)
        check("%s is recognised and explained" % kind, info["kind"] == kind and not info["can_unpack"]
              and info["note"], info)
    info, res, _ = run_one(I, tmp, "juego-sfx.exe", zip_sfx())
    check("zip self-extractor: the top folder is stripped", info["kind"] == "zip-sfx" and res
          and res["exe"].endswith("/juego.exe") and "datos.bin" in rel_files(res["folder"]), (info, res))
    info, res, _ = run_one(I, tmp, "portable.zip", zip_bytes({"p.exe": fake_exe_body(), "../../malo.txt": "x"}))
    check(".zip: names that climb out of the folder are tamed", res and set(rel_files(res["folder"])) ==
          {"p.exe", "malo.txt"}, res and rel_files(res["folder"]))
    try:
        run_one(I, tmp, "nada.exe", b"hola")
        check("not a Windows file: Unsupported", False, "")
    except binfile.Unsupported:
        check("not a Windows file: Unsupported", True)

    print("\n%d/%d installer checks passed" % (sum(CHECKS), len(CHECKS)))
    sys.exit(0 if all(CHECKS) else 1)


if __name__ == "__main__":
    main()
