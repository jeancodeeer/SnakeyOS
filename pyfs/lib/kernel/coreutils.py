# The commands of the shell (kernel/sh.py): ls, cp, grep, ps...
#
# A command is fn(c) where c is a sh.Ctx. It is usually a generator that yields
# its output; it reports problems with c.err() / c.oserr(), which set the exit code.
import os
import sys
import time
import _kernel
from kernel.sh import (Usage, STRERROR, strerror, dec, enc, lines, normpath, stat, isdir, chunks,
                       match, pattern, quote)

COMMANDS = {}
DOCS = {}              # name -> (summary, usage)
SYSTEM = ("/", "/lib", "/bin", "/etc", "/share", "/disk", "/dev", "/proc", "/tmp", "/sys")


def cmd(name, usage="", summary=""):
    def wrap(fn):
        COMMANDS[name] = fn
        DOCS[name] = (summary, usage)
        return fn
    return wrap


def manual(name):
    summary, usage = DOCS[name]
    return "%s - %s\n\nUso: %s %s\n" % (name, summary, name, usage)


def _distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a):
        cur = [i + 1]
        for j, y in enumerate(b):
            cur.append(min(prev[j + 1] + 1, cur[j] + 1, prev[j] + (x != y)))
        prev = cur
    return prev[-1]


def suggest(name, sh):
    if len(name) < 3 or "/" in name:
        return ""
    best = [(_distance(name, n), n) for n in COMMANDS if abs(len(n) - len(name)) < 2]
    best = [n for d, n in sorted(best) if d <= (1 if len(name) < 5 else 2)]
    return " (¿querías decir '%s'?)" % best[0] if best else ""


# ---- helpers ----

def _human(n):
    for unit in ("B", "K", "M", "G"):
        if n < 1024 or unit == "G":
            break
        n /= 1024
    return "%d%s" % (n, unit) if unit == "B" or n >= 10 else "%.1f%s" % (n, unit)


def _join(a, b):
    return a.rstrip("/") + "/" + b


def _base(p):
    return p.rstrip("/").rsplit("/", 1)[-1] or "/"


def _entries(p):
    found = {}                            # "/" lists mount points twice
    for e in os.ilistdir(p):
        if e[0] not in (".", ".."):
            found[e[0]] = e[1]
    return sorted(found.items(), key=lambda e: e[0].lower())


def _walk(path, show):
    """(real path, shown path, is_dir) of everything below path, depth first, parents first."""
    stack = [(path, show)]
    while stack:
        p, s = stack.pop()
        d = isdir(p)
        yield p, s, d
        if d:
            try:
                names = _entries(p)
            except OSError:
                continue
            for n, _ in reversed(names):
                stack.append((_join(p, n), _join(s, n)))


def _copyfile(a, b):
    with open(a, "rb") as fi, open(b, "wb") as fo:
        while True:
            x = fi.read(16384)
            if not x:
                break
            fo.write(x)


def _color(c, code, text):
    return "\x1b[%sm%s\x1b[0m" % (code, text) if c.out_tty else text


# ---- directories and listing ----

@cmd("cd", "[carpeta | -]", "cambia de directorio")
def cd(c):
    sh = c.sh
    arg = c.args[0] if c.args else sh.home()
    if len(c.args) > 1:
        raise Usage("demasiados argumentos")
    back = arg == "-"
    if back:
        arg = sh.env.get("OLDPWD") or sh.cwd
    p = c.path(arg)
    st = stat(p)
    if st is None or not st[0] & 0x4000:
        c.err("%s: %s" % (arg, STRERROR[2 if st is None else 20]))
        return
    sh.env["OLDPWD"], sh.cwd, sh.env["PWD"] = sh.cwd, p, p
    if back:
        yield p + "\n"


@cmd("pwd", "", "muestra el directorio actual")
def pwd(c):
    yield c.sh.cwd + "\n"


def _mtime(t):
    try:
        y, mo, d, h, mi = time.localtime(t)[:5]
        if not 1970 <= y < 2200:          # the filesystem has no date for it yet
            return " " * 15 + "-"
        return "%04d-%02d-%02d %02d:%02d" % (y, mo, d, h, mi)
    except Exception:
        return "-"


@cmd("ls", "[-laA1hRSt] [ruta...]", "lista ficheros y carpetas")
def ls(c):
    o, args = c.opts("laA1hRStrdF")
    args = args or ["."]
    files, dirs = [], []
    for a in args:
        p = c.path(a)
        st = stat(p)
        if st is None:
            c.err("no se puede acceder a '%s': %s" % (a, STRERROR[2]), 2)
        elif st[0] & 0x4000 and "d" not in o:
            dirs.append((a, p))
        else:
            files.append((a, st))

    def show(items):
        if "S" in o:
            items.sort(key=lambda e: -e[1][6])
        if "t" in o:
            items.sort(key=lambda e: -e[1][8])
        if "r" in o:
            items.reverse()

        def label(name, st):
            if st[0] & 0x4000:
                return _color(c, "1;34", name) + ("/" if "F" in o else "")
            if name[-3:] in (".py", ".sh") or name[-4:] == ".exe":
                return _color(c, "1;32", name)
            return name
        if "l" in o:
            for name, st in items:
                size = _human(st[6]) if "h" in o else str(st[6])
                yield "%s %9s  %s  %s\n" % ("drwxr-xr-x" if st[0] & 0x4000 else "-rw-r--r--", size,
                                           _mtime(st[8]), label(name, st))
        elif "1" in o or not c.out_tty or not items:
            for name, st in items:
                yield label(name, st) + "\n"
        else:
            widths = [len(n) + 1 for n, _ in items]
            col = max(widths) + 1
            per = max(1, c.cols // col)
            rows = (len(items) + per - 1) // per
            for r in range(rows):
                row = ""
                for i in range(r, len(items), rows):
                    name, st = items[i]
                    row += label(name, st) + " " * (col - len(name))
                yield row.rstrip() + "\n"

    yield from show(files)
    k = 0
    while k < len(dirs):
        a, p = dirs[k]
        k += 1
        try:
            names = _entries(p)
        except OSError as e:
            c.oserr(a, e)
            continue
        if len(args) > 1 or "R" in o:
            yield "%s%s:\n" % ("\n" if k > 1 or files else "", a)
        items = []
        if "a" in o:
            items += [(".", stat(p)), ("..", stat(normpath("..", p)))]
        for n, _ in names:
            if n.startswith(".") and "a" not in o and "A" not in o:
                continue
            st = stat(_join(p, n))
            if st:
                items.append((n, st))
        if "R" in o:
            dirs[k:k] = [(_join(a, n), _join(p, n)) for n, st in items if st[0] & 0x4000 and n not in (".", "..")]
        yield from show(items)


@cmd("tree", "[ruta]", "dibuja el árbol de carpetas")
def tree(c):
    _, args = c.opts("")
    top = args[0] if args else "."
    yield top + "\n"
    count = [0, 0]

    def rec(p, pre):
        try:
            names = [e for e in _entries(p) if not e[0].startswith(".")]
        except OSError as e:
            c.oserr(p, e)
            return
        for i, (n, mode) in enumerate(names):
            last = i == len(names) - 1
            yield pre + ("└── " if last else "├── ") + n + "\n"
            if mode & 0x4000:
                count[0] += 1
                yield from rec(_join(p, n), pre + ("    " if last else "│   "))
            else:
                count[1] += 1
    if not isdir(c.path(top)):
        c.err("%s: %s" % (top, STRERROR[20]))
        return
    yield from rec(c.path(top), "")
    yield "\n%d carpetas, %d ficheros\n" % tuple(count)


# ---- files ----

@cmd("cat", "[-n] [fichero...]", "muestra o une ficheros")
def cat(c):
    o, files = c.opts("n")
    n = 0
    for name, src in c.inputs(files):
        try:
            if "n" in o:
                for ln in lines(src):
                    n += 1
                    yield "%6d  %s\n" % (n, ln)
            else:
                for piece in src:
                    yield piece
        except OSError as e:
            c.oserr(name, e)


@cmd("tac", "[fichero...]", "muestra las líneas al revés")
def tac(c):
    _, files = c.opts("")
    for ln in reversed(list(c.lines(files))):
        yield ln + "\n"


@cmd("rev", "[fichero...]", "invierte los caracteres de cada línea")
def rev(c):
    _, files = c.opts("")
    for ln in c.lines(files):
        yield "".join(reversed(ln)) + "\n"


@cmd("head", "[-n N] [fichero...]", "primeras líneas")
def head(c):
    yield from _ends(c, True)


@cmd("tail", "[-n N] [fichero...]", "últimas líneas")
def tail(c):
    yield from _ends(c, False)


def _ends(c, first):
    o, files = c.opts("n:#")
    try:
        n = o.get("#", int(o.get("n", 10)))
    except ValueError:
        raise Usage("número de líneas inválido: '%s'" % o["n"])
    for k, (name, src) in enumerate(c.inputs(files)):
        if len(files) > 1:
            yield "%s==> %s <==\n" % ("\n" if k else "", name)
        if first:
            if n > 0:
                got = 0
                for ln in lines(src):
                    yield ln + "\n"
                    got += 1
                    if got >= n:
                        break
        else:
            keep = []
            for ln in lines(src):
                keep.append(ln)
                if len(keep) > n:
                    keep.pop(0)
            for ln in keep:
                yield ln + "\n"


@cmd("wc", "[-lwc] [fichero...]", "cuenta líneas, palabras y bytes")
def wc(c):
    o, files = c.opts("lwcm")
    total = [0, 0, 0]
    seen = 0
    for name, src in c.inputs(files):
        nl = nw = nb = 0
        inword = False
        for piece in src:
            b = enc(piece)
            nb += len(b)
            nl += b.count(b"\n")
            parts = bytes(b).split()
            nw += len(parts)
            if parts and inword and b[:1] not in (b" ", b"\n", b"\t"):
                nw -= 1
            inword = bool(b) and b[-1:] not in (b" ", b"\n", b"\t")
        seen += 1
        total = [total[0] + nl, total[1] + nw, total[2] + nb]
        yield _wcrow(o, (nl, nw, nb), name if files else "")
    if seen > 1:
        yield _wcrow(o, total, "total")


def _wcrow(o, v, name):
    pick = [v[i] for i, k in enumerate("lwc") if k in o] or list(v)
    return (" ".join(["%7d" % x for x in pick]) + (" " + name if name else "")).lstrip() + "\n"


@cmd("sort", "[-rnuf] [-k N] [-t SEP] [fichero...]", "ordena líneas")
def sort(c):
    o, files = c.opts("rnufk:t:")
    rows = list(c.lines(files))

    def key(s):
        if "k" in o:
            f = s.split(o.get("t"))
            k = int(o["k"].split(",")[0]) - 1
            s = f[k] if 0 <= k < len(f) else ""
        if "n" in o:
            t = s.strip()
            i = 0
            while i < len(t) and (t[i].isdigit() or (t[i] in "-." and (i or t[i] == "-"))):
                i += 1
            try:
                return float(t[:i])
            except ValueError:
                return 0.0
        return s.lower() if "f" in o else s
    rows.sort(key=key, reverse="r" in o)
    prev = None
    for s in rows:
        if "u" in o and prev is not None and key(prev) == key(s):
            continue
        prev = s
        yield s + "\n"


@cmd("uniq", "[-cdu] [fichero]", "quita líneas repetidas seguidas")
def uniq(c):
    o, files = c.opts("cdu")
    prev, n = None, 0

    def out():
        if prev is None or ("d" in o and n < 2) or ("u" in o and n > 1):
            return ""
        return ("%7d %s\n" % (n, prev)) if "c" in o else prev + "\n"
    for ln in c.lines(files):
        if ln == prev:
            n += 1
            continue
        yield out()
        prev, n = ln, 1
    yield out()


@cmd("cut", "(-f LISTA [-d SEP] | -c LISTA) [fichero...]", "recorta columnas")
def cut(c):
    o, files = c.opts("f:d:c:")
    spec = o.get("f") or o.get("c")
    if not spec:
        raise Usage("indica -f o -c")
    ranges = []
    try:
        for part in spec.split(","):
            a, dash, b = part.partition("-")
            ranges.append((int(a or 1) - 1, int(b) if b else (10 ** 9 if dash else int(a))))
    except ValueError:
        raise Usage("lista inválida: '%s'" % spec)
    d = o.get("d", "\t")
    for ln in c.lines(files):
        f = ln.split(d) if "f" in o else ln
        got = []
        for i in range(len(f)):
            if any([a <= i < b for a, b in ranges]):
                got.append(f[i])
        yield (d if "f" in o else "").join(got) + "\n"


def _charset(s):
    out, i = [], 0
    s = s.replace("\\n", "\n").replace("\\t", "\t")
    while i < len(s):
        if i + 2 < len(s) and s[i + 1] == "-":
            out += [chr(x) for x in range(ord(s[i]), ord(s[i + 2]) + 1)]
            i += 3
        else:
            out.append(s[i])
            i += 1
    return out


@cmd("tr", "[-d] CONJ1 [CONJ2]", "cambia o borra caracteres")
def tr(c):
    o, args = c.opts("d")
    if len(args) != (1 if "d" in o else 2):
        raise Usage("número de argumentos incorrecto")
    a = _charset(args[0])
    b = _charset(args[1]) if "d" not in o else []
    table = {ch: (b[min(i, len(b) - 1)] if b else "") for i, ch in enumerate(a)}
    for piece in c.input():
        yield "".join([table.get(ch, ch) for ch in dec(piece)])


@cmd("grep", "[-ivnclrwFE] PATRÓN [fichero...]", "busca texto (admite expresiones regulares)")
def grep(c):
    o, args = c.opts("ivnclrRwFEqohHe:")
    pat = o.get("e")
    if pat is None:
        if not args:
            raise Usage("falta el patrón")
        pat = args.pop(0)
    recurse = "r" in o or "R" in o
    low = "i" in o
    rx = None
    if "F" not in o and any([ch in pat for ch in ".^$*+?[](){}|\\"]):
        import re
        try:
            rx = re.compile(pat.lower() if low else pat)
        except Exception:
            raise Usage("expresión regular no válida: %s" % pat)
    needle = pat.lower() if low else pat

    def find(s):
        t = s.lower() if low else s
        if rx:
            m = rx.search(t)
            if not m:
                return None
            hit = m.group(0)
            k = t.find(hit)
        else:
            k = t.find(needle)
            if k < 0:
                return None
            hit = needle
        if "w" in o:
            before = t[k - 1] if k else " "
            after = t[k + len(hit)] if k + len(hit) < len(t) else " "
            if before.isalpha() or before.isdigit() or before == "_" or after.isalpha() or after.isdigit() or after == "_":
                return None
        return k, len(hit)

    sources = []
    if recurse:
        for a in args or ["."]:
            p = c.path(a)
            if not stat(p):
                c.err("%s: %s" % (a, STRERROR[2]), 2)
                continue
            sources += [(s, chunks(rp)) for rp, s, d in _walk(p, a) if not d]
    else:
        sources = c.inputs(args)
    many = recurse or len(args) > 1
    matched = False
    for name, src in sources:
        count, n = 0, 0
        try:
            for ln in lines(src):
                n += 1
                hit = find(ln)
                if (hit is None) != ("v" in o):
                    continue
                count += 1
                matched = True
                if "q" in o:
                    return
                if "l" in o:
                    yield name + "\n"
                    break
                if "c" in o:
                    continue
                text = ln
                if hit and hit[1]:
                    k, length = hit
                    if "o" in o:
                        text = ln[k:k + length]
                    else:
                        text = ln[:k] + _color(c, "1;31", ln[k:k + length]) + ln[k + length:]
                pre = _color(c, "35", name) + ":" if (many or "H" in o) and "h" not in o else ""
                if "n" in o:
                    pre += _color(c, "32", str(n)) + ":"
                yield pre + text + "\n"
        except OSError as e:
            c.oserr(name, e)
            continue
        if "c" in o and "l" not in o:
            yield ("%s:%d\n" % (name, count)) if many else "%d\n" % count
    if not matched and not c.code:
        c.code = 1


@cmd("find", "[ruta...] [-name PAT] [-iname PAT] [-type f|d] [-size +N[k|M]] [-delete]", "busca ficheros")
def find(c):
    roots, tests, a, i, delete = [], [], c.args, 0, False
    while i < len(a) and not a[i].startswith("-"):
        roots.append(a[i])
        i += 1
    while i < len(a):
        k = a[i]
        i += 1
        if k == "-delete":
            delete = True
            continue
        if k == "-print":
            continue
        if k not in ("-name", "-iname", "-type", "-size", "-maxdepth") or i >= len(a):
            raise Usage("opción no válida o sin valor: %s" % k)
        tests.append((k, a[i]))
        i += 1
    if delete and not [k for k, _ in tests if k != "-maxdepth"]:
        raise Usage("-delete necesita al menos -name, -type o -size; no se ha borrado nada")
    for root in roots or ["."]:
        p = c.path(root)
        if not stat(p):
            c.err("%s: %s" % (root, STRERROR[2]))
            continue
        hits = []
        for rp, shown, d in _walk(p, root):
            ok = True
            for k, v in tests:
                if k == "-name":
                    ok = match(_base(rp), pattern(v))
                elif k == "-iname":
                    ok = match(_base(rp).lower(), pattern(v.lower()))
                elif k == "-type":
                    ok = d == (v == "d")
                elif k == "-maxdepth":
                    ok = rp[len(p.rstrip("/")):].count("/") <= int(v)
                else:
                    sign = v[0] if v[0] in "+-" else ""
                    num = v[len(sign):]
                    mult = {"k": 1024, "M": 1 << 20, "c": 1}.get(num[-1:], 0)
                    num = int(num[:-1]) * mult if mult else int(num) * 512
                    size = stat(rp)[6]
                    ok = size > num if sign == "+" else size < num if sign == "-" else size == num
                if not ok:
                    break
            if ok:
                if delete:
                    hits.append((rp, shown, d))
                else:
                    yield shown + "\n"
        for rp, shown, d in reversed(hits):
            if _protected(c, rp):
                c.err("%s: protegido, no se borra" % shown)
                continue
            try:
                os.rmdir(rp) if d else os.remove(rp)
            except OSError as e:
                c.oserr(shown, e)


@cmd("mkdir", "[-p] carpeta...", "crea carpetas")
def mkdir(c):
    o, args = c.opts("pv")
    if not args:
        raise Usage("falta el nombre de la carpeta")
    for a in args:
        p = c.path(a)
        parts = p.strip("/").split("/")
        todo = ["/" + "/".join(parts[:i + 1]) for i in range(len(parts))] if "p" in o else [p]
        for d in todo:
            if "p" in o and isdir(d):
                continue
            try:
                os.mkdir(d)
                if "v" in o:
                    yield "mkdir: se ha creado la carpeta '%s'\n" % a
            except OSError as e:
                c.err("no se puede crear '%s': %s" % (a, strerror(e)))
                break


@cmd("rmdir", "carpeta...", "borra carpetas vacías")
def rmdir(c):
    _, args = c.opts("")
    if not args:
        raise Usage("falta el nombre de la carpeta")
    for a in args:
        p = c.path(a)
        if _protected(c, p):
            c.err("'%s' está protegida" % a)
            continue
        try:
            if not isdir(p):
                raise OSError(20 if stat(p) else 2)
            if _entries(p):
                raise OSError(39)
            os.rmdir(p)
        except OSError as e:
            c.err("%s: %s" % (a, strerror(e)))


@cmd("touch", "fichero...", "crea ficheros vacíos")
def touch(c):
    _, args = c.opts("")
    if not args:
        raise Usage("falta el nombre del fichero")
    for a in args:
        p = c.path(a)
        try:
            if not isdir(p):
                open(p, "ab").close()
        except OSError as e:
            c.oserr(a, e)


def _protected(c, p):
    """Folders that must not be destroyed: the system's, and the one you are in."""
    return p in SYSTEM or p == c.sh.home() or (c.sh.cwd + "/").startswith(p.rstrip("/") + "/")


@cmd("rm", "[-rfiv] ruta...", "borra ficheros (-r para carpetas; no hay papelera)")
def rm(c):
    o, args = c.opts("rRfiv", {"recursive": "r", "force": "f", "interactive": "i"})
    if not args:
        if "f" not in o:
            raise Usage("falta qué borrar")
        return
    rec = "r" in o or "R" in o
    for a in args:
        if a.rstrip("/").rsplit("/", 1)[-1] in (".", ".."):
            c.err("no se puede borrar '.' ni '..': se ha omitido '%s'" % a)
            continue
        p = c.path(a)
        st = stat(p)
        if st is None:
            if "f" not in o:
                c.err("no se puede borrar '%s': %s" % (a, STRERROR[2]))
            continue
        d = st[0] & 0x4000
        if d and not rec:
            c.err("no se puede borrar '%s': es un directorio (usa rm -r)" % a)
            continue
        if _protected(c, p):
            c.err("'%s' está protegida (es del sistema, tu carpeta personal o la actual); no se ha borrado" % a)
            continue
        if "i" in o and not _ask(c, "rm: ¿borrar %s '%s'? (s/n) " % ("la carpeta" if d else "el fichero", a)):
            continue
        items = list(_walk(p, a)) if d else [(p, a, False)]
        for rp, shown, isd in reversed(items):
            try:
                os.rmdir(rp) if isd else os.remove(rp)
                if "v" in o:
                    yield "borrado '%s'\n" % shown
            except OSError as e:
                c.oserr(shown, e)


def _ask(c, prompt):
    try:
        return c.sh.tty.readline(prompt).strip().lower()[:1] in ("s", "y")
    except EOFError:
        return False


def _transfer(c, move):
    o, args = c.opts("rRvfina", {"recursive": "r", "no-clobber": "n", "interactive": "i"})
    if len(args) < 2:
        raise Usage("indica el origen y el destino")
    dst = c.path(args[-1])
    into = isdir(dst)
    if len(args) > 2 and not into:
        c.err("el destino '%s' no es un directorio" % args[-1])
        return
    for a in args[:-1]:
        src = c.path(a)
        st = stat(src)
        if st is None:
            c.err("%s: %s" % (a, STRERROR[2]))
            continue
        d = st[0] & 0x4000
        out = _join(dst, _base(src)) if into else dst
        if d and not move and not ("r" in o or "R" in o or "a" in o):
            c.err("'%s' es un directorio (usa cp -r)" % a)
            continue
        if out == src:
            c.err("'%s' y el destino son el mismo fichero" % a)
            continue
        if d and (out + "/").startswith(src + "/"):
            c.err("no se puede copiar '%s' dentro de sí mismo" % a)
            continue
        if move and _protected(c, src):
            c.err("'%s' está protegida; no se ha movido" % a)
            continue
        if stat(out):
            if "n" in o:
                continue
            if "i" in o and not _ask(c, "%s: ¿sobrescribir '%s'? (s/n) " % (c.name, out)):
                continue
            if isdir(out) and not d:
                c.err("no se puede sustituir la carpeta '%s' por un fichero" % out)
                continue
        try:
            done = False
            if move:
                try:
                    os.rename(src, out)
                    done = True
                except OSError:
                    pass              # other filesystem, or the target exists: copy and delete
            if not done:
                items = list(_walk(src, src)) if d else [(src, src, False)]
                for rp, _, isd in items:
                    t = out + rp[len(src):]
                    if isd:
                        if not isdir(t):
                            os.mkdir(t)
                    else:
                        _copyfile(rp, t)
                if move:
                    for rp, _, isd in reversed(items):
                        os.rmdir(rp) if isd else os.remove(rp)
            if "v" in o:
                yield "'%s' -> '%s'\n" % (a, out)
        except OSError as e:
            c.err("%s: %s" % (a, strerror(e)))


@cmd("cp", "[-rvni] origen... destino", "copia ficheros y carpetas")
def cp(c):
    yield from _transfer(c, False)


@cmd("mv", "[-vni] origen... destino", "mueve o renombra")
def mv(c):
    yield from _transfer(c, True)


@cmd("stat", "fichero...", "detalles de un fichero")
def stat_(c):
    _, args = c.opts("")
    if not args:
        raise Usage("falta el fichero")
    for a in args:
        st = stat(c.path(a))
        if st is None:
            c.err("%s: %s" % (a, STRERROR[2]))
            continue
        yield "  Fichero: %s\n     Tipo: %s\n   Tamaño: %d bytes\n Modificado: %s\n" % (
            a, "directorio" if st[0] & 0x4000 else "fichero normal", st[6], _mtime(st[8]))


@cmd("file", "fichero...", "dice de qué tipo es cada fichero")
def file_(c):
    _, args = c.opts("")
    magic = ((b"\x89PNG", "imagen PNG"), (b"\xff\xd8", "imagen JPEG"), (b"GIF8", "imagen GIF"), (b"BM", "imagen BMP"),
             (b"PK\x03\x04", "archivo ZIP"), (b"MZ", "programa de Windows (PE)"), (b"RIFF", "audio o vídeo RIFF"),
             (b"%PDF", "documento PDF"), (b"ID3", "audio MP3"), (b"\x7fELF", "programa ELF"), (b"\x1f\x8b", "datos gzip"))
    for a in args:
        p = c.path(a)
        if isdir(p):
            yield "%s: directorio\n" % a
            continue
        try:
            with open(p, "rb") as f:
                b = f.read(512)
        except OSError as e:
            c.oserr(a, e)
            continue
        kind = "vacío" if not b else None
        for m, k in magic:
            if b.startswith(m):
                kind = k
                break
        if kind is None:
            if a.endswith(".py"):
                kind = "programa Python"
            else:
                kind = "datos binarios" if 0 in b else "texto"
        yield "%s: %s\n" % (a, kind)


@cmd("du", "[-shac] [ruta...]", "espacio que ocupan las carpetas")
def du(c):
    o, args = c.opts("shacb")
    fmt = (lambda n: _human(n)) if "h" in o else (lambda n: str((n + 1023) // 1024))
    total = 0
    for a in args or ["."]:
        p = c.path(a)
        if not stat(p):
            c.err("%s: %s" % (a, STRERROR[2]))
            continue
        sums, order = {}, []
        for rp, shown, d in _walk(p, a):
            if d:
                order.append((rp, shown))
                sums[rp] = 0
            else:
                n = stat(rp)[6]
                parent = rp.rsplit("/", 1)[0] or "/"
                if parent in sums:
                    sums[parent] += n
                else:
                    sums[rp] = n
                    order.append((rp, shown))
                if "a" in o and rp != p:
                    yield "%s\t%s\n" % (fmt(n), shown)
        for rp, shown in reversed(order):
            parent = rp.rsplit("/", 1)[0] or "/"
            if rp != p and parent in sums:
                sums[parent] += sums[rp]
            if "s" not in o or rp == p:
                yield "%s\t%s\n" % (fmt(sums[rp]), shown)
        total += sums.get(p, 0)
    if "c" in o:
        yield "%s\ttotal\n" % fmt(total)


@cmd("df", "[-h]", "espacio libre en los discos")
def df(c):
    o, _ = c.opts("h")
    yield "%-10s %9s %9s %9s %5s\n" % ("Montado", "Tamaño", "Usado", "Libre", "Uso%")
    for m in ("/disk", "/tmp", "/"):
        try:
            v = os.statvfs(m)
        except (OSError, AttributeError):
            continue
        size, free = v[1] * v[2], v[1] * v[3]
        if not size:
            continue
        f = _human if "h" in o else (lambda n: str(n // 1024))
        yield "%-10s %9s %9s %9s %4d%%\n" % (m, f(size), f(size - free), f(free), (size - free) * 100 // size)


@cmd("free", "[-h]", "memoria usada y libre")
def free(c):
    import gc
    from kernel import mm
    o, _ = c.opts("hmg")
    gc.collect()
    used, fr = gc.mem_alloc(), gc.mem_free()
    f = _human if "h" in o else (lambda n: str(n // 1024))
    yield "%-10s %10s %10s %10s\n" % ("", "total", "usado", "libre")
    yield "%-10s %10s %10s %10s\n" % ("RAM", f(mm.total_ram), f(mm.total_ram - mm.free_bytes() - fr), f(mm.free_bytes() + fr))
    yield "%-10s %10s %10s %10s\n" % ("Python", f(used + fr), f(used), f(fr))


def _hash(c, name):
    import hashlib
    cls = getattr(hashlib, name, None)
    if cls is None:
        c.err("este sistema no tiene %s" % name)
        return
    _, args = c.opts("")
    for fname, src in c.inputs(args):
        h = cls()
        for piece in src:
            h.update(enc(piece))
        yield "%s  %s\n" % ("".join(["%02x" % b for b in h.digest()]), fname if args else "-")


def md5sum(c):
    yield from _hash(c, "md5")


try:
    import hashlib
    if hasattr(hashlib, "md5"):
        cmd("md5sum", "[fichero...]", "suma MD5")(md5sum)
except ImportError:
    pass


@cmd("sha256sum", "[fichero...]", "suma SHA-256")
def sha256sum(c):
    yield from _hash(c, "sha256")


@cmd("diff", "[-q] fichero1 fichero2", "compara dos ficheros de texto")
def diff(c):
    o, args = c.opts("qu")
    if len(args) != 2:
        raise Usage("indica dos ficheros")
    data = []
    for a in args:
        try:
            data.append(list(lines(chunks(c.path(a)))))
        except OSError as e:
            c.oserr(a, e)
            c.code = 2
            return
    a, b = data
    if a == b:
        return
    c.code = 1
    if "q" in o:
        yield "Los ficheros %s y %s son distintos\n" % tuple(args)
        return
    s = 0
    while s < min(len(a), len(b)) and a[s] == b[s]:
        s += 1
    e = 0
    while e < min(len(a), len(b)) - s and a[-1 - e] == b[-1 - e]:
        e += 1
    a2, b2 = a[s:len(a) - e], b[s:len(b) - e]
    if len(a2) * len(b2) > 250000:
        ops = [("-", x) for x in a2] + [("+", x) for x in b2]
    else:
        n, m = len(a2), len(b2)
        t = [[0] * (m + 1) for _ in range(n + 1)]
        for i in range(n - 1, -1, -1):
            for j in range(m - 1, -1, -1):
                t[i][j] = t[i + 1][j + 1] + 1 if a2[i] == b2[j] else max(t[i + 1][j], t[i][j + 1])
        ops, i, j = [], 0, 0
        while i < n or j < m:
            if i < n and j < m and a2[i] == b2[j]:
                ops.append((" ", a2[i]))
                i += 1
                j += 1
            elif i < n and (j >= m or t[i + 1][j] >= t[i][j + 1]):
                ops.append(("-", a2[i]))
                i += 1
            else:
                ops.append(("+", b2[j]))
                j += 1
    yield "@@ línea %d @@\n" % (s + 1)
    for k, x in ops:
        yield _color(c, "31" if k == "-" else "32" if k == "+" else "0", k + x) + "\n"


# ---- archives ----

def _members(c, args):
    """(path on disk, name in the archive, is_dir) of the things to pack."""
    for a in args:
        p = c.path(a)
        if not stat(p):
            c.err("%s: %s" % (a, STRERROR[2]))
            continue
        name = _base(p) if a[:1] == "/" or a[:2] == ".." else a.rstrip("/")
        for rp, shown, d in _walk(p, name):
            shown = shown[2:] if shown.startswith("./") else shown
            if shown != ".":
                yield rp, shown, d


def _safe(c, folder, name):
    """Where to extract `name`; None if it would escape the folder."""
    out = normpath(name.lstrip("/"), folder)
    if ".." in name.split("/") or not (out + "/").startswith(folder.rstrip("/") + "/"):
        c.err("nombre peligroso en el archivo, se omite: %s" % name)
        return None
    return out


def _mkdirs(p):
    cur = ""
    for part in p.strip("/").split("/"):
        cur += "/" + part
        if not isdir(cur):
            os.mkdir(cur)


@cmd("tar", "(-c|-x|-t)[v] -f archivo.tar [-C carpeta] [ficheros...]", "empaqueta en formato tar")
def tar(c):
    a = list(c.args)
    if a and a[0] and a[0][0] != "-":
        a[0] = "-" + a[0]
    c.args = a
    o, args = c.opts("cxtvf:C:z")
    modes = [m for m in "cxt" if m in o]
    if len(modes) != 1 or "f" not in o:
        raise Usage("usa una de -c, -x o -t, y -f ARCHIVO")
    if "z" in o:
        raise Usage("este sistema no comprime con gzip; usa tar sin -z, o zip")
    arc = c.path(o["f"])
    folder = c.path(o.get("C", "."))
    if "c" in o:
        if not args:
            raise Usage("no se creará un archivo vacío")
        with open(arc, "wb") as out:
            for rp, name, d in _members(c, args):
                if rp == arc:
                    continue
                size = 0 if d else stat(rp)[6]
                h = bytearray(512)
                nm = (name + ("/" if d else "")).encode()
                if len(nm) > 100:
                    c.err("nombre demasiado largo: %s" % name)
                    continue
                h[0:len(nm)] = nm
                for off, val in ((100, "0000755\0" if d else "0000644\0"), (108, "0000000\0"), (116, "0000000\0"),
                                 (124, "%011o\0" % size), (136, "%011o\0" % max(0, stat(rp)[8])), (148, "        "),
                                 (156, "5" if d else "0"), (257, "ustar\0"), (263, "00")):
                    h[off:off + len(val)] = val.encode()
                h[148:156] = ("%06o\0 " % sum(h)).encode()
                out.write(h)
                if not d:
                    n = 0
                    for piece in chunks(rp):
                        out.write(piece)
                        n += len(piece)
                    out.write(bytes(-n % 512))
                if "v" in o:
                    yield name + "\n"
            out.write(bytes(1024))
        return
    with open(arc, "rb") as f:
        while True:
            h = f.read(512)
            if len(h) < 512 or not h[0]:
                break
            try:
                name = str(h[0:100].split(b"\0")[0], "utf8")
                size = int(h[124:136].strip(b"\0 ") or b"0", 8)
            except ValueError:
                c.err("el archivo está dañado o no es un tar")
                return
            left = size + (-size % 512)
            kind = h[156:157]
            wanted = not args or any([name.rstrip("/") == x.rstrip("/") or name.startswith(x.rstrip("/") + "/") for x in args])
            target = _safe(c, folder, name) if wanted and "x" in o and kind in (b"0", b"\0", b"5") else None
            if wanted and ("t" in o or "v" in o):
                yield name + "\n"
            out = None
            if target:
                if kind == b"5":
                    _mkdirs(target)
                else:
                    _mkdirs(target.rsplit("/", 1)[0] or "/")
                    out = open(target, "wb")
            while left:
                piece = f.read(min(left, 16384))
                if not piece:
                    c.err("el archivo está cortado")
                    break
                left -= len(piece)
                if out:
                    out.write(piece[:max(0, min(len(piece), size))])
                    size -= len(piece)
            if out:
                out.close()


def _crc32(data):
    import binascii
    return binascii.crc32(data) & 0xFFFFFFFF


def _le(n, k):
    return n.to_bytes(k, "little")


@cmd("zip", "[-r] archivo.zip ficheros...", "crea un ZIP (sin comprimir)")
def zip_(c):
    o, args = c.opts("rq")
    if len(args) < 2:
        raise Usage("indica el archivo y qué meter en él")
    arc = c.path(args[0])
    central, pos = [], 0
    items = [m for m in _members(c, args[1:]) if m[0] != arc and ("r" in o or not m[2])]
    if not items:
        c.err("nada que añadir")
        return
    with open(arc, "wb") as out:
        for rp, name, d in items:
            data = b""
            if not d:
                with open(rp, "rb") as f:
                    data = f.read()
            nm = (name + ("/" if d else "")).encode()
            common = _le(0x0800, 2) + _le(0, 2) + _le(0x00210000, 4) + _le(_crc32(data), 4) + \
                _le(len(data), 4) + _le(len(data), 4) + _le(len(nm), 2) + _le(0, 2)
            out.write(b"PK\x03\x04" + _le(20, 2) + common + nm)
            out.write(data)
            central.append(b"PK\x01\x02" + _le(20, 2) + _le(20, 2) + common + bytes(10) + _le(pos, 4) + nm)
            pos += 30 + len(nm) + len(data)
            if "q" not in o:
                yield "  añadido: %s\n" % name
        size = 0
        for e in central:
            out.write(e)
            size += len(e)
        out.write(b"PK\x05\x06" + bytes(4) + _le(len(central), 2) * 2 + _le(size, 4) + _le(pos, 4) + bytes(2))


@cmd("unzip", "[-l] [-o] archivo.zip [-d carpeta]", "extrae un ZIP")
def unzip(c):
    o, args = c.opts("lod:q")
    if not args:
        raise Usage("falta el archivo")
    folder = c.path(o.get("d", "."))
    i = lambda b: int.from_bytes(b, "little")
    with open(c.path(args[0]), "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - 66000))
        tail_ = f.read()
        k = tail_.rfind(b"PK\x05\x06")
        if k < 0:
            c.err("%s: no es un fichero ZIP" % args[0])
            return
        count, at = i(tail_[k + 10:k + 12]), i(tail_[k + 16:k + 20])
        for _ in range(count):
            f.seek(at)
            h = f.read(46)
            method, csize, usize = i(h[10:12]), i(h[20:24]), i(h[24:28])
            nlen, extra, comment, local = i(h[28:30]), i(h[30:32]), i(h[32:34]), i(h[42:46])
            name = dec(f.read(nlen))
            at += 46 + nlen + extra + comment
            if "l" in o:
                yield "%10d  %s\n" % (usize, name)
                continue
            target = _safe(c, folder, name)
            if not target:
                continue
            if name.endswith("/"):
                _mkdirs(target)
                continue
            if stat(target) and "o" not in o and not _ask(c, "¿sobrescribir %s? (s/n) " % name):
                continue
            f.seek(local + 26)
            x = f.read(4)
            f.seek(local + 30 + i(x[:2]) + i(x[2:]))
            data = f.read(csize)
            if method == 8:
                try:
                    import deflate, io
                    data = deflate.DeflateIO(io.BytesIO(data), deflate.RAW, 15).read()
                except ImportError:
                    c.err("%s: este sistema no puede descomprimir" % name)
                    continue
            elif method:
                c.err("%s: método de compresión %d no admitido" % (name, method))
                continue
            _mkdirs(target.rsplit("/", 1)[0] or "/")
            with open(target, "wb") as out:
                out.write(data)
            if "q" not in o:
                yield "  extraído: %s\n" % name


# ---- text output ----

@cmd("echo", "[-ne] texto...", "escribe texto")
def echo(c):
    a, nl, esc = list(c.args), True, False
    while a and a[0] in ("-n", "-e", "-ne", "-en"):
        k = a.pop(0)
        nl = nl and "n" not in k
        esc = esc or "e" in k
    s = " ".join(a)
    if esc:
        s = _escapes(s)
    yield s + ("\n" if nl else "")


def _escapes(s):
    return s.replace("\\\\", "\0").replace("\\n", "\n").replace("\\t", "\t").replace("\\e", "\x1b").replace("\\033", "\x1b").replace("\0", "\\")


@cmd("printf", "FORMATO [args...]", "escribe con formato (%s %d)")
def printf(c):
    if not c.args:
        raise Usage("falta el formato")
    fmt, args = _escapes(c.args[0]), list(c.args[1:])
    while True:
        out, i, used = "", 0, 0
        while i < len(fmt):
            ch = fmt[i]
            if ch != "%" or i + 1 >= len(fmt):
                out += ch
                i += 1
                continue
            j = i + 1
            while j < len(fmt) - 1 and fmt[j] in "-0123456789. +":
                j += 1
            k = fmt[j]
            if k == "%":
                out += "%"
            else:
                v = args.pop(0) if args else ""
                used += 1
                try:
                    if k in "dix":
                        v = int(v or 0)
                    elif k == "f":
                        v = float(v or 0)
                    out += fmt[i:j + 1] % v
                except ValueError:
                    c.err("'%s': se esperaba un número" % v)
            i = j + 1
        yield out
        if not args or not used:
            break


@cmd("yes", "[texto]", "repite una línea sin parar")
def yes(c):
    s = (" ".join(c.args) or "y") + "\n"
    while True:
        yield s


@cmd("seq", "[inicio [paso]] fin", "cuenta números")
def seq(c):
    try:
        v = [int(x) for x in c.args]
        if not 1 <= len(v) <= 3:
            raise ValueError
    except ValueError:
        raise Usage("indica de 1 a 3 números enteros")
    a, step, b = (1, 1, v[0]) if len(v) == 1 else (v[0], 1, v[1]) if len(v) == 2 else v
    if not step:
        raise Usage("el paso no puede ser 0")
    for n in range(a, b + (1 if step > 0 else -1), step):
        yield "%d\n" % n


@cmd("tee", "[-a] fichero...", "copia la entrada a la pantalla y a ficheros")
def tee(c):
    o, args = c.opts("a")
    files = []
    try:
        for a in args:
            try:
                files.append(open(c.path(a), "ab" if "a" in o else "wb"))
            except OSError as e:
                c.oserr(a, e)
        for piece in c.input():
            for f in files:
                f.write(enc(piece))
            yield piece
    finally:
        for f in files:
            f.close()


@cmd("xargs", "[-n N] orden [args...]", "usa la entrada como argumentos de una orden")
def xargs(c):
    a, n = list(c.args), 0
    if a[:1] == ["-n"] and len(a) > 1:
        n, a = int(a[1]), a[2:]
    words = []
    for ln in c.lines():
        words += ln.split()
    a = a or ["echo"]
    step = n or len(words) or 1
    for i in range(0, max(1, len(words)), step):
        yield from c.sub(a + words[i:i + step], stdin=iter([]))


@cmd("basename", "ruta [sufijo]", "nombre sin la carpeta")
def basename(c):
    if not c.args:
        raise Usage("falta la ruta")
    n = _base(c.args[0])
    if len(c.args) > 1 and n.endswith(c.args[1]) and n != c.args[1]:
        n = n[:-len(c.args[1])]
    yield n + "\n"


@cmd("dirname", "ruta", "carpeta de una ruta")
def dirname(c):
    if not c.args:
        raise Usage("falta la ruta")
    p = c.args[0].rstrip("/")
    yield (p.rsplit("/", 1)[0] or "/" if "/" in p else ".") + "\n"


@cmd("realpath", "ruta...", "ruta completa")
def realpath(c):
    for a in c.args:
        yield c.path(a) + "\n"


@cmd("more", "[fichero]", "muestra un texto")
def more(c):
    yield from cat(c)


COMMANDS["less"] = COMMANDS["more"]
DOCS["less"] = DOCS["more"]


# ---- conditions ----

@cmd("true", "", "no hace nada, con éxito")
def true(c):
    c.code = 0


@cmd("false", "", "no hace nada, con error")
def false(c):
    c.code = 1


@cmd("test", "expresión", "comprueba ficheros y valores")
def test(c):
    a = list(c.args)
    if c.name == "[":
        if a[-1:] != ["]"]:
            raise Usage("falta ']'")
        a.pop()
    neg = a[:1] == ["!"]
    if neg:
        a = a[1:]
    try:
        if len(a) < 2:
            r = bool(a and a[0])
        elif len(a) == 2:
            op, v = a
            st = stat(c.path(v))
            r = {"-z": not v, "-n": bool(v), "-e": st is not None, "-d": bool(st and st[0] & 0x4000),
                 "-f": bool(st and not st[0] & 0x4000), "-s": bool(st and st[6])}[op]
        else:
            x, op, y = a
            if op in ("=", "=="):
                r = x == y
            elif op == "!=":
                r = x != y
            else:
                x, y = int(x), int(y)
                r = {"-eq": x == y, "-ne": x != y, "-lt": x < y, "-le": x <= y, "-gt": x > y, "-ge": x >= y}[op]
    except (KeyError, ValueError):
        raise Usage("expresión no válida")
    c.code = 0 if r != neg else 1


COMMANDS["["] = test


# ---- the shell's own state ----

@cmd("env", "", "variables de entorno")
def env(c):
    for k in sorted(c.sh.env):
        yield "%s=%s\n" % (k, c.sh.env[k])


@cmd("set", "", "todas las variables")
def set_(c):
    for d in (c.sh.env, c.sh.vars):
        for k in sorted(d):
            yield "%s=%s\n" % (k, quote(str(d[k])))


@cmd("export", "NOMBRE[=valor]...", "define variables de entorno")
def export(c):
    if not c.args:
        yield from env(c)
    for a in c.args:
        k, eq, v = a.partition("=")
        c.sh.env[k] = v if eq else c.sh.vars.pop(k, c.sh.env.get(k, ""))


@cmd("unset", "NOMBRE...", "borra variables")
def unset(c):
    for a in c.args:
        c.sh.env.pop(a, None)
        c.sh.vars.pop(a, None)


@cmd("alias", "[nombre[=orden]]", "atajos de órdenes")
def alias(c):
    al = c.sh.aliases
    if not c.args:
        for k in sorted(al):
            yield "alias %s=%s\n" % (k, quote(al[k]))
    for a in c.args:
        k, eq, v = a.partition("=")
        if eq:
            al[k] = v
        elif k in al:
            yield "alias %s=%s\n" % (k, quote(al[k]))
        else:
            c.err("%s: no existe" % k)


@cmd("unalias", "nombre...", "quita un atajo")
def unalias(c):
    for a in c.args:
        if c.sh.aliases.pop(a, None) is None:
            c.err("%s: no existe" % a)


@cmd("history", "[N]", "órdenes anteriores (repite con !! o !N)")
def history(c):
    h = c.sh.history
    if h is None:
        h = list(reversed(_kernel.history()))
    n = int(c.args[0]) if c.args and c.args[0].isdigit() else len(h)
    for i in range(max(0, len(h) - n), len(h)):
        yield "%5d  %s\n" % (i + 1, h[i])


@cmd("exit", "[código]", "cierra la terminal o el script")
def exit_(c):
    raise SystemExit(int(c.args[0]) if c.args and c.args[0].isdigit() else c.sh.last)


@cmd("clear", "", "limpia la pantalla")
def clear(c):
    c.sh.tty.clear()


@cmd("source", "fichero", "ejecuta un guion en esta terminal")
def source(c):
    if not c.args:
        raise Usage("falta el fichero")
    with open(c.path(c.args[0])) as f:
        text = f.read()
    c.code = c.sh.run(text)


COMMANDS["."] = source


@cmd("sh", "[-c orden | guion.sh]", "ejecuta órdenes en otra shell")
def sh_(c):
    a = c.args
    s = c.sh.fork()
    s.out = None
    if a[:1] == ["-c"] and len(a) > 1:
        text = a[1]
    elif a:
        with open(c.path(a[0])) as f:
            text = f.read()
        s.args = list(a)
    else:
        raise Usage("indica -c 'orden' o un guion")
    got = []
    if not c.out_tty:
        s.out = got.append
    try:
        c.code = s.run(text)
    except SystemExit as e:
        c.code = e.args[0] if e.args else 0
    for g in got:
        yield g


@cmd("read", "[-p texto] NOMBRE", "lee una línea en una variable")
def read(c):
    o, args = c.opts("p:r")
    try:
        if c.stdin is not None:
            v = ""
            for v in lines(c.stdin):
                break
        else:
            v = c.sh.tty.readline(o.get("p", ""))
    except EOFError:
        c.code = 1
        return
    c.sh.vars[args[0] if args else "REPLY"] = v


@cmd("which", "orden...", "dónde está una orden")
def which(c):
    if not c.args:
        raise Usage("falta el nombre")
    for a in c.args:
        if a in c.sh.aliases:
            yield "%s: atajo de '%s'\n" % (a, c.sh.aliases[a])
            continue
        w = c.sh.find(a)
        if w is None:
            c.code = 1
        elif w[0] == "program":
            yield w[1] + "\n"
        else:
            yield "%s: orden interna\n" % a


COMMANDS["type"] = which
DOCS["type"] = DOCS["which"]


@cmd("man", "orden", "manual de una orden")
def man(c):
    if not c.args:
        raise Usage("¿de qué orden quieres el manual?")
    a = c.args[0]
    if a in DOCS:
        yield manual(a)
        return
    from kernel import shell
    k = shell._commands.get(a)
    if k is None:
        c.err("no hay manual para %s" % a)
    else:
        yield "%s - %s\n\n%s\n" % (a, k.summary, k.usage)


@cmd("help", "[orden]", "esta ayuda")
def help_(c):
    if c.args:
        yield from man(c)
        return
    yield "Órdenes disponibles (man ORDEN explica cada una):\n\n"
    names = sorted(DOCS)
    for n in names:
        yield "  %-10s %s\n" % (n, DOCS[n][0])
    yield ("\nTuberías |, redirecciones > >> <, && || ;, & (segundo plano), comodines * ? y $VARIABLES.\n"
           "Las expresiones de Python también funcionan: 2+2, import math, for ... :\n")


@cmd("edit", "fichero", "abre el editor")
def edit(c):
    if len(c.args) != 1:
        raise Usage("indica un fichero")
    p = c.path(c.args[0])
    if c.sh.tty.graphical:
        c.sh.tty.open_editor(p)
    else:
        from kernel import editor
        editor.Editor(p).run()


COMMANDS["nano"] = edit
DOCS["nano"] = DOCS["edit"]


# ---- system ----

@cmd("uname", "[-asnrvmo]", "datos del sistema")
def uname(c):
    o, _ = c.opts("asnrvmo")
    from kernel import VERSION
    from kernel.arch import NAME
    vals = {"s": "SnakeyOS", "n": c.sh.env.get("HOSTNAME", "snakey"), "r": VERSION,
            "v": "PyKernel (MicroPython %s)" % ".".join([str(v) for v in sys.implementation[1][:3]]), "m": NAME, "o": "SnakeyOS"}
    keys = "snrvm" if "a" in o else [k for k in "snrvmo" if k in o] or "s"
    yield " ".join([vals[k] for k in keys]) + "\n"


@cmd("hostname", "", "nombre del equipo")
def hostname(c):
    yield c.sh.env.get("HOSTNAME", "snakey") + "\n"


@cmd("whoami", "", "usuario actual")
def whoami(c):
    from kernel import users
    yield users.whoami() + "\n"


@cmd("id", "", "usuario y número de usuario")
def id_(c):
    from kernel import users, proc
    u = proc.current().uid
    yield "uid=%d(%s)\n" % (u, users.name_of(u))


@cmd("date", "[+FORMATO]", "fecha y hora")
def date(c):
    t = time.localtime()
    y, mo, d, h, mi, s = t[:6]
    if c.args and c.args[0].startswith("+"):
        out = c.args[0][1:]
        for k, v in (("%Y", "%04d" % y), ("%m", "%02d" % mo), ("%d", "%02d" % d), ("%H", "%02d" % h),
                     ("%M", "%02d" % mi), ("%S", "%02d" % s), ("%F", "%04d-%02d-%02d" % (y, mo, d)),
                     ("%T", "%02d:%02d:%02d" % (h, mi, s))):
            out = out.replace(k, v)
        yield out + "\n"
    else:
        days = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
        yield "%s %02d/%02d/%04d %02d:%02d:%02d\n" % (days[t[6]], d, mo, y, h, mi, s)


@cmd("uptime", "", "tiempo encendido")
def uptime(c):
    from kernel import timer
    s = timer.ms() // 1000
    yield "encendido %d:%02d:%02d\n" % (s // 3600, s % 3600 // 60, s % 60)


@cmd("sleep", "segundos", "espera")
def sleep(c):
    try:
        total = sum([float(a[:-1]) * {"s": 1, "m": 60, "h": 3600}[a[-1]] if a[-1] in "smh" else float(a) for a in c.args])
    except (ValueError, IndexError):
        raise Usage("tiempo no válido")
    end = time.ticks_add(time.ticks_ms(), int(total * 1000))
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        time.sleep_ms(min(50, max(1, time.ticks_diff(end, time.ticks_ms()))))


@cmd("time", "orden [args...]", "mide lo que tarda una orden")
def time_(c):
    t = time.ticks_ms()
    if c.args:
        yield from c.sub(c.args, stdin=c.stdin)
    ms = time.ticks_diff(time.ticks_ms(), t)
    c.err_raw("\nreal\t%d.%03ds\n" % (ms // 1000, ms % 1000))


@cmd("ps", "", "procesos en marcha")
def ps(c):
    from kernel import proc
    yield proc.listing() + "\n"


@cmd("kill", "[-SEÑAL] PID | %N", "termina un proceso")
def kill(c):
    from kernel import proc
    names = {"HUP": 1, "INT": 2, "KILL": 9, "TERM": 15, "CONT": 18, "STOP": 19}
    sig, args = 15, list(c.args)
    if args[:1] == ["-l"]:
        yield " ".join(sorted(names)) + "\n"
        return
    if args and args[0].startswith("-"):
        s = args.pop(0)[1:].upper()
        s = s[3:] if s.startswith("SIG") else s
        sig = int(s) if s.isdigit() else names.get(s)
        if sig is None:
            raise Usage("señal desconocida: %s" % s)
    if not args:
        raise Usage("falta el número de proceso")
    for a in args:
        try:
            if a.startswith("%"):
                pid = [j.pid for j in c.sh.jobs if j.n == int(a[1:])][0]
            else:
                pid = int(a)
            proc.kill(pid, sig)
        except (ValueError, IndexError):
            c.err("%s: no existe ese trabajo o proceso" % a)
        except OSError as e:
            c.err("%s: %s" % (a, "no existe el proceso" if e.args[0] == 3 else strerror(e)))


@cmd("jobs", "", "tareas en segundo plano")
def jobs(c):
    yield c.sh.reap()
    for j in c.sh.jobs:
        yield "[%d]   %-12s %s  (pid %d)\n" % (j.n, "Ejecutando", j.text, j.pid)


@cmd("wait", "", "espera a las tareas en segundo plano")
def wait(c):
    while any([j.running() for j in c.sh.jobs]):
        time.sleep_ms(50)
    yield c.sh.reap()


# ---- network ----

def _net():
    from kernel import net
    if net.nic is None or not net.ip:
        net.up()
    return net


@cmd("ping", "[-c N] equipo", "comprueba la conexión con un equipo")
def ping(c):
    o, args = c.opts("c:")
    if len(args) != 1:
        raise Usage("indica un equipo")
    net = _net()
    addr = net.ntoa(net.resolve(args[0]))
    yield "PING %s (%s)\n" % (args[0], addr)
    n, got = int(o.get("c", 4)), []
    for seq_ in range(1, n + 1):
        rtt = net.ping(addr, seq_)
        if rtt is None:
            yield "sin respuesta: seq=%d\n" % seq_
        else:
            got.append(rtt)
            yield "respuesta de %s: seq=%d tiempo=%d ms\n" % (addr, seq_, rtt)
            if seq_ < n:
                time.sleep_ms(500)
    yield "%d enviados, %d recibidos%s\n" % (n, len(got), ", media %d ms" % (sum(got) // len(got)) if got else "")
    if not got:
        c.code = 1


def _fetch(c, url):
    from urllib import request
    if "://" not in url:
        url = "http://" + url
    try:
        return request.urlopen(url)
    except Exception as e:
        c.err("%s: %s" % (url, strerror(e) or type(e).__name__))


@cmd("curl", "[-o fichero] [-O] [-s] URL", "muestra o descarga una URL")
def curl(c):
    o, args = c.opts("o:OsLk")
    if not args:
        raise Usage("falta la URL")
    for url in args:
        r = _fetch(c, url)
        if r is None:
            continue
        data = r.read()
        path = o.get("o") or (_url_name(url) if "O" in o else None)
        if path and path != "-":
            with open(c.path(path), "wb") as f:
                f.write(data)
        else:
            yield data


def _url_name(url):
    u = url.split("://")[-1].split("?")[0].split("#")[0]
    return (u.split("/", 1)[1].rstrip("/").rsplit("/", 1)[-1] if "/" in u else "") or "index.html"


@cmd("wget", "[-q] [-O fichero] URL", "descarga a un fichero")
def wget(c):
    o, args = c.opts("O:q")
    if not args:
        raise Usage("falta la URL")
    for url in args:
        r = _fetch(c, url)
        if r is None:
            continue
        data = r.read()
        path = o.get("O")
        if path == "-":
            yield data
            continue
        if not path:
            path = _url_name(url)
            n = 1
            while stat(c.path(path)):            # like GNU wget: never overwrite on its own
                path = "%s.%d" % (_url_name(url), n)
                n += 1
        with open(c.path(path), "wb") as f:
            f.write(data)
        if "q" not in o:
            c.err_raw("'%s' guardado (%d bytes)\n" % (path, len(data)))


# ---- Python commands and programs ----

# names kernel.shell also has but that are better as they are there
def python_command(c, k):
    """A command registered with kernel.shell.command (pkg, dmesg, lspci...)."""
    args = []
    for a in c.args:
        args.append(int(a) if a.isdigit() else a)
    old = os.getcwd()

    def go():
        try:
            os.chdir(c.sh.cwd)
            r = k.fn(*(k.args + tuple(args)))
            if r is not None:
                print(r)
        finally:
            os.chdir(old)
    try:
        yield from c.call(go)
    except TypeError as e:
        c.err("%s (prueba: man %s)" % (e, c.name), 2)


@cmd("python", "[-c código | programa.py args...]", "ejecuta Python")
def python(c):
    a = c.args
    if a[:1] == ["-c"] and len(a) > 1:
        yield from _python(c, a[1], "<orden>", ["-c"] + a[2:])
    elif a:
        yield from run_file(c, c.path(a[0]), a)
    elif c.stdin is not None:
        yield from _python(c, "".join([dec(x) for x in c.stdin]), "<entrada>", ["-"])
    else:
        c.sh.tty.write("Escribe las expresiones de Python directamente en esta terminal.\n")


COMMANDS["python3"] = python
DOCS["python3"] = DOCS["python"]


def run_file(c, path, argv):
    if isdir(path):
        c.err("%s: es un directorio" % argv[0], 126)
        return
    try:
        with open(path) as f:
            src = f.read()
    except OSError as e:
        c.oserr(argv[0], e)
        return
    except UnicodeError:
        c.err("%s: no es un programa de texto" % argv[0], 126)
        return
    if path.endswith(".sh") or src.startswith("#!/bin/sh"):
        c.args = [path] + list(argv[1:])
        yield from sh_(c)
    elif path.endswith(".py") or src.startswith("#!"):
        yield from _python(c, src, path, argv)
    else:
        c.err("%s: no es un programa (.py o .sh)" % argv[0], 126)


def _python(c, src, path, argv):
    old_argv, old = list(sys.argv), os.getcwd()

    def go():
        sys.argv[:] = argv
        try:
            os.chdir(c.sh.cwd)
            exec(compile(src, path, "exec"), {"__name__": "__main__", "__file__": path})
        finally:
            sys.argv[:] = old_argv
            os.chdir(old)
    try:
        yield from c.call(go)
    except SystemExit as e:
        v = e.args[0] if e.args else 0
        c.code = v if isinstance(v, int) else 1
