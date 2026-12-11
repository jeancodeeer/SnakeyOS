# Windows installers unpacked in Python, without running their machine code.
#
# Many installers are only a wrapper around an archive. When the archive
# can be found and read, its files are copied into place directly:
#
#   Squirrel / Electron "Setup.exe"   a .nupkg (zip) in a resource or appended
#   Velopack Setup.exe                the .nupkg appended to the .exe
#   .nupkg                            lib/<framework>/ is the program
#   .msix / .appx / *bundle           zip + AppxManifest.xml
#   .msi                              OLE file: tables + cabinets (MSZIP)
#   .zip, zip self-extractors         the archive's files
#   .7z, 7-Zip self-extractors        the archive's files (LZMA/LZMA2/BCJ/BCJ2/bzip2/deflate)
#   NSIS (Nullsoft) installers        the script's File commands, to $INSTDIR (nsis.py)
#   Inno Setup 5.5 / 6.x              the [Files] entries, to {app} (inno.py)
#
# Others are recognised and explained (WiX Burn, InstallShield): those go on
# running in PyWin (64-bit, or 32-bit in its WOW64 mode), as do NSIS, Inno
# Setup and 7-Zip installers that cannot be read (install.py falls back when
# unpack raises Unsupported).
#
#   info = detect(path)       {"kind", "label", "bits", "can_unpack", "note"}
#   result = unpack(path, info, dest)
#       dest.folder(name) -> a new, empty folder for the program (host path)
#       dest.root(symbol) -> where an .msi root is ("PF", "LOCALAPPDATA"...)
#       dest.temp()       -> a folder for temporary files
#   result: {"name", "publisher", "version", "folder", "exe" (or None), "files", "chromium"}
import os
from pywin.installers.binfile import Unsupported, Region, file_size, safe_rel, text, xml_tag, xml_elements
from pywin.installers import zipread
from pywin.installers.pefile import PEFile

PACKAGES = (".zip", ".msi", ".msix", ".appx", ".msixbundle", ".appxbundle", ".nupkg")
SEVENZIP_SIG = b"7z\xBC\xAF\x27\x1C"
LABELS = {"squirrel": "instalador Squirrel (Electron)", "nupkg": "paquete NuGet / Squirrel", "msix": "paquete MSIX",
          "msixbundle": "paquete MSIX (bundle)", "msi": "paquete de Windows Installer (.msi)", "zip": "archivo .zip",
          "zip-sfx": "autoextraible .zip", "nsis": "instalador NSIS (Nullsoft)", "inno": "instalador Inno Setup",
          "7z": "autoextraible 7-Zip", "7zip": "archivo .7z", "burn": "instalador WiX Burn", "installshield": "instalador InstallShield",
          "exe": "programa .exe"}
UNPACKABLE = ("squirrel", "nupkg", "msix", "msixbundle", "msi", "zip", "zip-sfx", "7z", "7zip", "nsis", "inno")
TRY_FIRST = ("nsis", "inno", "7z")      # if unpacking fails, the installer can still run in PyWin
NOTES = {
    "nsis": "PyWin lee los instaladores NSIS (zlib, bzip2 y LZMA) y copia los archivos de su guion.",
    "inno": "PyWin lee los instaladores Inno Setup 5.5 y 6.x y copia los archivos de su lista [Files].",
    "7z": "PyWin descomprime los autoextraibles 7-Zip (LZMA, LZMA2, BCJ, BCJ2, bzip2 y deflate).",
    "burn": "Los instaladores WiX Burn contienen paquetes .msi dentro de un .cab: PyWin aun no sabe sacarlos.",
    "installshield": "Los instaladores InstallShield usan un formato propio que PyWin aun no sabe extraer.",
}
SKIP_MSIX = ("appxblockmap.xml", "appxsignature.p7x", "[content_types].xml", "appxmetadata/", "microsoft.system.package.metadata/")


# ---- what is it ----

def _zip_kind(z):
    names = [n.replace("\\", "/").lower() for n in z.names()]
    if "appxmanifest.xml" in names:
        return "msix"
    if "appxmetadata/appxbundlemanifest.xml" in names:
        return "msixbundle"
    if any(n.endswith(".nupkg") for n in names):
        return "squirrel"
    if any(n.endswith(".nuspec") and "/" not in n for n in names) and any(n.startswith("lib/") for n in names):
        return "nupkg"
    return "zip"


def _find_zip(region, pe):
    """A zip inside an .exe: in a resource (Squirrel keeps it as DATA 131) or appended."""
    for t, name, at, size in pe.resources():
        if size > 64 and region.read_at(at, 4) == b"PK\x03\x04":
            z = zipread.try_open(region.sub(at, size))
            if z is not None:
                return z
    if pe.overlay:
        at, size = pe.overlay
        z = zipread.try_open(region.sub(0, at + size))       # without the signature after it
        if z is not None:
            return z
    return None


def detect(path):
    low = path.lower()
    info = {"kind": None, "bits": None, "zip": None, "note": ""}
    size = file_size(path)
    f = open(path, "rb")
    region = Region(f, 0, size)
    head = region.read_at(0, 8)
    try:
        if head[:8] == b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1":
            info["kind"] = "msi"
        elif head[:6] == SEVENZIP_SIG or low.endswith(".7z"):
            info["kind"] = "7zip"
        elif head[:4] == b"PK\x03\x04" or low.endswith(PACKAGES):
            z = zipread.try_open(region)
            if z is None:
                raise Unsupported("el archivo esta danado o no es un paquete que PyWin conozca")
            info["kind"] = _zip_kind(z)
        elif head[:2] == b"MZ":
            try:
                pe = PEFile(region)
            except Exception:
                pe = None
            if pe is not None:
                info["bits"] = pe.bits
                z = _find_zip(region, pe)
                if z is not None:
                    k = _zip_kind(z)
                    info["kind"] = "zip-sfx" if k == "zip" else k
                else:
                    info["kind"] = _exe_kind(region, pe)
            else:
                info["kind"] = "exe"
        else:
            raise Unsupported("no es un programa ni un instalador de Windows")
    finally:
        f.close()
    info["label"] = LABELS.get(info["kind"], info["kind"])
    info["can_unpack"] = info["kind"] in UNPACKABLE
    info["note"] = NOTES.get(info["kind"], "")
    return info


def _exe_kind(region, pe):
    if pe.section(".wixburn"):
        return "burn"
    head = region.read_at(0, min(region.size, 2 << 20))
    tail = b""
    if pe.overlay:
        tail = region.read_at(pe.overlay[0], min(pe.overlay[1], 1 << 16))
    both = head + tail
    if b"NullsoftInst" in both:
        return "nsis"
    if b"Inno Setup Setup Data" in both or b"rDlPtS" in head or b"JR.Inno.Setup" in head:
        return "inno"
    if SEVENZIP_SIG in tail:
        return "7z"
    if pe.overlay:
        from pywin.installers import sevenzip
        if sevenzip.find(region, pe.overlay[0], 4 << 20) >= 0:
            return "7z"
    if b"InstallShield" in head:
        return "installshield"
    return "exe"


# ---- unpacking ----

def unpack(path, info, dest, progress=None):
    kind = info["kind"]
    f = open(path, "rb")
    try:
        region = Region(f, 0, file_size(path))
        if kind == "msi":
            from pywin.installers import msi_install
            return msi_install.install(path, region, dest, progress)
        if kind == "nsis":
            from pywin.installers import nsis
            return nsis.install(region, dest, _nice(path), progress)
        if kind == "inno":
            from pywin.installers import inno
            return inno.install(region, PEFile(region), dest, _nice(path), progress)
        if kind in ("7z", "7zip"):
            return _sevenzip(path, region, dest, progress)
        if head_is_exe(region):
            z = _find_zip(region, PEFile(region))
        else:
            z = zipread.Zip(region)
        if z is None:
            raise Unsupported("no se encontro el paquete dentro del instalador")
        k = _zip_kind(z)
        if k == "squirrel":
            return _squirrel(path, z, dest, progress)
        if k == "nupkg":
            return _nupkg(z, dest, progress, _nice(path))
        if k == "msix":
            return _msix(z, dest, progress)
        if k == "msixbundle":
            return _bundle(z, dest, progress)
        return _plain_zip(path, z, dest, progress)
    finally:
        f.close()


def head_is_exe(region):
    return region.read_at(0, 2) == b"MZ"


def _nice(path):
    name = path.rsplit("/", 1)[-1]
    if "." in name:
        name = name.rsplit(".", 1)[0]
    low = name.lower()
    for junk in ("setup", "installer", "-portable", "_portable", " portable", "-win64", "_win64", "-x64", "_x64",
                 "-win32", "-full"):
        i = low.find(junk)
        if i > 0:
            name, low = name[:i], low[:i]
    return name.replace("_", " ").strip(" -.") or "Programa"


def _extract_all(z, entries, folder, strip, progress):
    """Entries (whose names start with `strip`) -> folder/<rest of the name>."""
    count = 0
    for e in entries:
        if z.is_dir(e):
            continue
        rel = safe_rel(e.name.replace("\\", "/")[len(strip):])
        if not rel:
            continue
        z.extract(e, folder + "/" + rel)
        count += 1
        if progress:
            progress(rel)
    return count


def _result(name, folder, exe, files, publisher="", version=""):
    from pywin.installers import electron
    return {"name": name, "publisher": publisher, "version": version, "folder": folder, "exe": exe,
            "files": files, "chromium": electron.kind(exe.rsplit("/", 1)[0]) if exe else electron.kind(folder)}


def _inner(z, e, dest):
    """A package inside a package: straight from the file if stored, else unpacked to a temporary file."""
    r = z.region_of(e)
    if r is not None:
        return r, None
    tmp = dest.temp() + "/" + safe_rel(e.name).rsplit("/", 1)[-1]
    z.extract(e, tmp)
    return Region(open(tmp, "rb"), 0, file_size(tmp)), tmp


def _drop(region, tmp):
    if tmp:
        region.f.close()
        try:
            os.remove(tmp)
        except OSError:
            pass


def _squirrel(path, z, dest, progress):
    nupkgs = [e for e in z.entries if e.name.lower().endswith(".nupkg")]
    full = [e for e in nupkgs if e.name.lower().endswith("-full.nupkg")] or nupkgs
    full.sort(key=lambda e: -e.size)
    inner, tmp = _inner(z, full[0], dest)
    try:
        return _nupkg(zipread.Zip(inner), dest, progress, _nice(path))
    finally:
        _drop(inner, tmp)


def _nupkg(z, dest, progress, fallback):
    spec = [e for e in z.entries if e.name.lower().endswith(".nuspec") and "/" not in e.name]
    meta = {}
    if spec:
        xml = text(z.read(spec[0]))
        for tag in ("id", "title", "version", "authors", "description"):
            meta[tag] = xml_tag(xml, tag)
    # the program is lib/<framework>/ (Squirrel: lib/net45, Velopack: lib/app)
    groups = {}
    for e in z.entries:
        parts = e.name.replace("\\", "/").split("/")
        if len(parts) >= 3 and parts[0].lower() == "lib" and not z.is_dir(e):
            groups.setdefault(parts[1], []).append(e)
    if not groups:
        raise Unsupported("el paquete .nupkg no tiene la carpeta lib/ con el programa")

    def score(item):
        fw, es = item
        exes = sum(1 for e in es if e.name.lower().endswith(".exe"))
        return (exes > 0, fw.lower() in ("net45", "app"), len(es))
    fw, entries = max(groups.items(), key=score)
    name = meta.get("title") or meta.get("id") or fallback
    folder = dest.folder(safe_rel(name).replace("/", " ") or fallback)
    n = _extract_all(z, entries, folder, "lib/" + fw + "/", progress)
    exe = _main_exe(folder, [meta.get("id", ""), name])
    return _result(name, folder, exe, n, meta.get("authors", ""), meta.get("version", ""))


def _url_decode(s):
    if "%" not in s:
        return s
    out = bytearray()
    i = 0
    raw = s.encode()
    while i < len(raw):
        c = raw[i]
        if c == 37 and i + 2 < len(raw):
            try:
                out.append(int(raw[i + 1:i + 3].decode(), 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(c)
        i += 1
    return text(bytes(out))


def _msix(z, dest, progress):
    xml = text(z.read("AppxManifest.xml"))
    ident = (xml_elements(xml, "Identity") or [{}])[0]
    display = xml_tag(xml, "DisplayName")
    if not display or display.startswith("ms-resource:"):
        visual = xml_elements(xml, "VisualElements")
        display = visual[0].get("DisplayName", "") if visual else ""
    if not display or display.startswith("ms-resource:"):
        display = ident.get("Name", "") or "Programa"
    publisher = xml_tag(xml, "PublisherDisplayName")
    if publisher.startswith("ms-resource:"):
        publisher = ""
    apps = [a for a in xml_elements(xml, "Application") if a.get("Executable")]
    folder = dest.folder(safe_rel(display).replace("/", " ") or "Programa")
    keep = []
    for e in z.entries:
        low = e.name.lower()
        if low in SKIP_MSIX or any(low.startswith(s) for s in SKIP_MSIX if s.endswith("/")):
            continue
        keep.append(e)
    count = 0
    for e in keep:
        if z.is_dir(e):
            continue
        rel = safe_rel(_url_decode(e.name))
        if rel:
            z.extract(e, folder + "/" + rel)
            count += 1
            if progress:
                progress(rel)
    exe = None
    for a in apps:
        cand = folder + "/" + safe_rel(a["Executable"])
        try:
            os.stat(cand)
            exe = cand
            break
        except OSError:
            pass
    if exe is None:
        exe = _main_exe(folder, [display])
    return _result(display, folder, exe, count, publisher, ident.get("Version", ""))


ARCH_ORDER = ("x64", "neutral", "x86", "arm64", "arm")


def _bundle(z, dest, progress):
    xml = text(z.read("AppxMetadata/AppxBundleManifest.xml"))
    best = None
    for pkg in xml_elements(xml, "Package"):
        if pkg.get("Type", "application").lower() != "application" or not pkg.get("FileName"):
            continue
        arch = pkg.get("Architecture", "neutral").lower()
        rank = ARCH_ORDER.index(arch) if arch in ARCH_ORDER else len(ARCH_ORDER)
        if best is None or rank < best[0]:
            best = (rank, pkg["FileName"])
    if best is None:
        raise Unsupported("el paquete .msixbundle no tiene ningun paquete de aplicacion")
    e = z.get(_url_decode(best[1]).replace("\\", "/")) or z.get(best[1])
    if e is None:
        raise Unsupported("falta %s dentro del .msixbundle" % best[1])
    inner, tmp = _inner(z, e, dest)
    try:
        return _msix(zipread.Zip(inner), dest, progress)
    finally:
        _drop(inner, tmp)


def _plain_zip(path, z, dest, progress):
    name = _nice(path)
    names = [e.name.replace("\\", "/") for e in z.entries if not z.is_dir(e)]
    tops = set(n.split("/", 1)[0] for n in names)
    strip = ""
    if len(tops) == 1 and all("/" in n for n in names):
        strip = tops.pop() + "/"
    folder = dest.folder(name)
    n = _extract_all(z, [e for e in z.entries if e.name.replace("\\", "/").startswith(strip)], folder, strip, progress)
    exe = _main_exe(folder, [name])
    return _result(name, folder, exe, n)


def _sevenzip(path, region, dest, progress):
    """A .7z or a 7-Zip self-extractor: its files, like a .zip. If it only
    wraps another installer (setup.exe, an .msi), that one is unpacked."""
    from pywin.installers import sevenzip
    at = 0
    if head_is_exe(region):
        pe = PEFile(region)
        at = sevenzip.find(region, pe.overlay[0] if pe.overlay else 0)
        if at < 0:
            raise Unsupported("no se encontro el archivo 7z dentro del autoextraible")
    a = sevenzip.Archive(region.sub(at, region.size - at))
    files = [f for f in a.files if not f.is_dir]
    names = [f.name.replace("\\", "/") for f in files]
    programs = [n for n in names if n.lower().endswith(".exe")
                and not any(w in n.rsplit("/", 1)[-1].lower() for w in HELPERS)]
    if not programs:
        inner = [f for f in files if f.name.lower().endswith(".msi")] or \
                [f for f in files if f.name.lower().endswith(".exe")]
        if inner:
            inner.sort(key=lambda f: -f.size)
            tmp = dest.temp() + "/" + safe_rel(inner[0].name).rsplit("/", 1)[-1]
            a.extract(lambda f: open(tmp, "wb") if f is inner[0] else None)
            try:
                info = detect(tmp)
                if info["can_unpack"]:
                    return unpack(tmp, info, dest, progress)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    name = _nice(path)
    tops = set(n.split("/", 1)[0] for n in names)
    strip = ""
    if len(tops) == 1 and all("/" in n for n in names):
        strip = tops.pop() + "/"
    folder = dest.folder(name)

    def sink(f):
        rel = safe_rel(f.name.replace("\\", "/")[len(strip):] if f.name.replace("\\", "/").startswith(strip)
                       else f.name)
        if not rel:
            return None
        from pywin.installers.binfile import make_dirs
        make_dirs((folder + "/" + rel).rsplit("/", 1)[0])
        return open(folder + "/" + rel, "wb")
    n = a.extract(sink, progress)
    exe = _main_exe(folder, [name])
    return _result(name, folder, exe, n)


HELPERS = ("unins", "setup", "update", "crash", "helper", "install", "squirrel", "stub", "elevate",
           "notification_helper", "createdump")


def _main_exe(folder, hints):
    """The program in a folder: an .exe that is not an uninstaller or helper, the name's one first."""
    found = []
    stack = [folder]
    while stack:
        d = stack.pop()
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            p = d + "/" + n
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st[0] & 0x4000:
                stack.append(p)
            elif n.lower().endswith(".exe") and not any(w in n.lower() for w in HELPERS):
                found.append((p, st[6]))
    if not found:
        return None
    for hint in hints:
        want = (hint or "").lower().replace(" ", "")
        if not want:
            continue
        for p, size in found:
            if want == p.rsplit("/", 1)[-1].lower().replace(" ", "")[:-4]:
                return p
        for p, size in found:
            if want in p.rsplit("/", 1)[-1].lower().replace(" ", ""):
                return p
    found.sort(key=lambda x: (x[0].count("/"), -x[1]))       # near the top, the biggest
    return found[0][0]
