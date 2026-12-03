# Installing an .msi by copying its files where its tables say (msi.py),
# out of its cabinets (cab.py), embedded ("#name") or next to the .msi.
from pywin.installers.binfile import Region, Unsupported, file_size, make_dirs
from pywin.installers import cab, msi
from pywin.installers.cfb import Compound

MAIN_ROOTS = ("PF", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA")


def _common_dir(paths):
    """The deepest folder all these relative file paths share ("" if none)."""
    if not paths:
        return ""
    parts = [p.split("/")[:-1] for p in paths]
    first = parts[0]
    n = len(first)
    for p in parts[1:]:
        k = 0
        while k < n and k < len(p) and p[k].lower() == first[k].lower():
            k += 1
        n = k
    return "/".join(first[:n])


def install(path, region, dest, progress=None):
    db = msi.Database(Compound(region))
    msi.check_supported(db)
    p = msi.plan(db)
    files = p["files"]
    if not files:
        raise Unsupported("el paquete .msi no instala ningun archivo")
    roots = {}

    def root(sym):
        if sym not in roots:
            roots[sym] = dest.root(sym)
        return roots[sym]

    written = set()

    def sink(name, size):
        f = files.get(name)
        if f is None:
            return None
        target = root(f[0]) + "/" + f[1]
        make_dirs(target.rsplit("/", 1)[0])
        written.add(name)
        return open(target, "wb")

    folder = path.rsplit("/", 1)[0] if "/" in path else "."
    for name in p["cabinets"]:
        if name.startswith("#"):
            src = db.stream(name[1:])
            if src is None:
                raise Unsupported("falta el archivo %s dentro del .msi" % name[1:])
            cab.extract(src, sink, progress)
        else:
            cab_path = folder + "/" + name
            try:
                size = file_size(cab_path)
            except OSError:
                raise Unsupported("falta %s junto al .msi (el paquete viene en varios archivos)" % name)
            with open(cab_path, "rb") as f:
                cab.extract(Region(f, 0, size), sink, progress)
    if not written:
        raise Unsupported("no se encontro ningun archivo del programa dentro del .msi")
    # where the program is: the root with most files, and the folder they share
    count = {}
    for key in written:
        count[files[key][0]] = count.get(files[key][0], 0) + 1
    best = [r for r in count if r in MAIN_ROOTS] or list(count)
    main = max(best, key=lambda r: count[r])
    rel = _common_dir([files[k][1] for k in written if files[k][0] == main])
    location = root(main) + ("/" + rel if rel else "")
    from pywin import installers
    exe = installers._main_exe(location, [p["name"]] + p["shortcuts"])
    res = installers._result(p["name"], location, exe, len(written), p["publisher"], p["version"])
    res["missing"] = len(files) - len(written)
    res["product_code"] = p["code"]
    return res
