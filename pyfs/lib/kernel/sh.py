# The command shell: what runs `ls -la | grep py > lista.txt`.
#
# It lives next to Python instead of replacing it. classify() decides whether a
# line typed at a prompt is a shell command or Python; Shell.run() runs the
# shell ones. It has quoting, $variables, $(commands), globs, braces, pipes,
# redirections, && || ; & and exit codes. Loops and functions are Python's job.
#
#   sh = Shell(tty, ns)          one per terminal (own directory, variables, jobs)
#   sh.run("ls | wc -l")         -> exit code (also in $?)
#   sh.output("uname -r")        -> what it printed, as text
#
# A command is a function in kernel.coreutils that takes a Ctx and usually is a
# generator: it yields its output (str or bytes) piece by piece. A pipe is one
# generator reading another, so `yes | head -3` stops by itself, no threads needed.
import builtins
import os
import sys
import _thread
import _kernel

STRERROR = {1: "Operación no permitida", 2: "No existe el fichero o el directorio", 5: "Error de entrada/salida",
            11: "Recurso no disponible", 13: "Permiso denegado", 16: "Dispositivo ocupado", 17: "El fichero ya existe",
            19: "No existe el dispositivo", 20: "No es un directorio", 21: "Es un directorio",
            22: "Argumento inválido", 28: "No queda espacio en el disco", 30: "Sistema de ficheros de solo lectura",
            36: "Nombre demasiado largo", 39: "El directorio no está vacío", 104: "Conexión reiniciada",
            110: "Se agotó el tiempo de espera", 111: "Conexión rehusada", 113: "No hay ruta hasta el host"}


def strerror(e):
    args = e.args
    if args and isinstance(args[0], int):
        if len(args) > 1 and isinstance(args[1], str) and args[0] not in STRERROR:
            return args[1]
        return STRERROR.get(args[0], "error %d" % args[0])
    return str(e)


class Usage(Exception):
    """Wrong options: the message is shown and the exit code is 2."""


class SyntaxErr(Exception):
    pass


class Incomplete(Exception):
    """The line goes on (an open quote, or it ends in | && \\)."""


# ---- text helpers ----

def dec(b):
    """bytes -> text; what is not UTF-8 is shown as Latin-1 instead of failing."""
    if isinstance(b, str):
        return b
    try:
        return str(b, "utf8")
    except Exception:
        return "".join([chr(c) for c in b])


def enc(s):
    return s.encode() if isinstance(s, str) else s


def lines(src):
    """The lines (text, without the newline) of an iterator of str/bytes pieces."""
    rest = b""
    for chunk in src:
        if isinstance(chunk, str):
            chunk = chunk.encode()
        if rest:
            chunk = rest + chunk
        parts = bytes(chunk).split(b"\n")
        rest = parts.pop()
        for p in parts:
            yield dec(p)
    if rest:
        yield dec(rest)


def normpath(path, cwd="/"):
    if not path.startswith("/"):
        path = cwd.rstrip("/") + "/" + path
    out = []
    for p in path.split("/"):
        if p == "..":
            if out:
                out.pop()
        elif p and p != ".":
            out.append(p)
    return "/" + "/".join(out)


def stat(path):
    try:
        return os.stat(path)
    except OSError:
        return None


def isdir(path):
    st = stat(path)
    return st is not None and bool(st[0] & 0x4000)


def chunks(path, size=16384):
    with open(path, "rb") as f:
        while True:
            b = f.read(size)
            if not b:
                return
            yield b


# ---- wildcards ----

def match(name, pat):
    """fnmatch with * ? [abc] [a-z] [!abc]; pat is a list of (char, is_special)."""
    return _match(name, 0, pat, 0)


def _match(s, i, p, j):
    n, m = len(s), len(p)
    while j < m:
        ch, special = p[j]
        if special and ch == "*":
            while j < m and p[j][1] and p[j][0] == "*":
                j += 1
            if j == m:
                return True
            for k in range(i, n + 1):
                if _match(s, k, p, j):
                    return True
            return False
        if i >= n:
            return False
        if special and ch == "?":
            i += 1
            j += 1
            continue
        if special and ch == "[":
            end = j + 1
            if end < m and p[end][0] in "!^":
                end += 1
            if end < m and p[end][0] == "]":
                end += 1
            while end < m and p[end][0] != "]":
                end += 1
            if end < m:
                k = j + 1
                neg = p[k][0] in "!^"
                if neg:
                    k += 1
                hit = False
                while k < end:
                    a = p[k][0]
                    if k + 2 < end and p[k + 1][0] == "-":
                        if a <= s[i] <= p[k + 2][0]:
                            hit = True
                        k += 3
                    else:
                        if a == s[i]:
                            hit = True
                        k += 1
                if hit == neg:
                    return False
                i += 1
                j = end + 1
                continue
        if s[i] != ch:
            return False
        i += 1
        j += 1
    return i == n


def pattern(text):
    return [(c, c in "*?[") for c in text]


def glob(chars, cwd):
    """Paths that match; chars is [(char, special)]. Hidden names need an explicit dot."""
    parts, cur = [], []
    absolute = bool(chars) and chars[0][0] == "/"
    for c in chars:
        if c[0] == "/":
            if cur:
                parts.append(cur)
            cur = []
        else:
            cur.append(c)
    only_dirs = not cur
    if cur:
        parts.append(cur)
    found = ["/" if absolute else ""]
    for k, part in enumerate(parts):
        last = k == len(parts) - 1
        nxt = []
        wild = any(sp for _, sp in part)
        plain = "".join([c for c, _ in part])
        for base in found:
            if not wild:
                full = base + plain
                if stat(normpath(full, cwd)):
                    nxt.append(full if last and not only_dirs else full + "/")
                continue
            try:
                entries = list(os.ilistdir(normpath(base or ".", cwd)))
            except OSError:
                continue
            for e in entries:
                name = e[0]
                if name.startswith(".") and part[0][0] != ".":
                    continue
                if (not last or only_dirs) and not e[1] & 0x4000:
                    continue
                if match(name, part):
                    nxt.append(base + name + ("" if last and not only_dirs else "/"))
        found = nxt
    return sorted(found)


# ---- parsing ----
# word = [(kind, text, quoted)], kind: "s" text, "v" $variable, "c" $(command)

_OPS = ("&&", "||", "2>&1", "&>>", "&>", "2>>", "2>", "1>>", "1>", ">>", "<<<", ">", "<", "|", "&", ";", "\n")
_REDIR = ("2>&1", "&>>", "&>", "2>>", "2>", "1>>", "1>", ">>", "<<<", ">", "<")


def _is_name(ch):
    return ch.isalpha() or ch.isdigit() or ch == "_"


def _dollar(s, i, quoted, word):
    """s[i] is '$': add the expansion to word; returns the next position."""
    n = len(s)
    if i + 1 >= n:
        word.append(("s", "$", True))
        return i + 1
    c = s[i + 1]
    if c == "(":
        depth, j, q = 1, i + 2, ""
        while j < n:
            if q:
                if s[j] == "\\" and q == '"':
                    j += 1
                elif s[j] == q:
                    q = ""
            elif s[j] in "'\"":
                q = s[j]
            elif s[j] == "(":
                depth += 1
            elif s[j] == ")":
                depth -= 1
                if not depth:
                    break
            j += 1
        if depth:
            raise Incomplete()
        word.append(("c", s[i + 2:j], quoted))
        return j + 1
    if c == "{":
        j = s.find("}", i)
        if j < 0:
            raise Incomplete()
        word.append(("v", s[i + 2:j], quoted))
        return j + 1
    if c in "?$!#@*" or c.isdigit():
        word.append(("v", c, quoted))
        return i + 2
    j = i + 1
    while j < n and _is_name(s[j]):
        j += 1
    if j == i + 1:
        word.append(("s", "$", True))
    else:
        word.append(("v", s[i + 1:j], quoted))
    return j


def tokenize(s):
    """[word or operator string]"""
    out = []
    word = None
    i, n = 0, len(s)
    plain = []

    def flush():
        if plain:
            word.append(("s", "".join(plain), False))
            plain.clear()

    while i < n:
        c = s[i]
        if c in " \t\r":
            if word is not None:
                flush()
                out.append(word)
                word = None
            i += 1
            continue
        if c == "#" and word is None:
            while i < n and s[i] != "\n":
                i += 1
            continue
        op = None
        if c in "&|;<>\n" or (c in "12" and word is None and s[i + 1:i + 2] == ">"):
            for o in _OPS:
                if s.startswith(o, i):
                    op = o
                    break
        if op:
            if word is not None:
                flush()
                out.append(word)
                word = None
            out.append(op)
            i += len(op)
            continue
        if word is None:
            word = []
        if c == "\\":
            if i + 1 >= n:
                raise Incomplete()
            if s[i + 1] != "\n":
                flush()
                word.append(("s", s[i + 1], True))
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            if j < 0:
                raise Incomplete()
            flush()
            word.append(("s", s[i + 1:j], True))
            i = j + 1
        elif c == '"':
            flush()
            i += 1
            buf = []
            word.append(("s", "", True))             # "" is an argument too
            while True:
                if i >= n:
                    raise Incomplete()
                c = s[i]
                if c == '"':
                    break
                if c == "\\" and i + 1 < n and s[i + 1] in '"\\$`\n':
                    if s[i + 1] != "\n":
                        buf.append(s[i + 1])
                    i += 2
                elif c in "$`":
                    if buf:
                        word.append(("s", "".join(buf), True))
                        buf = []
                    if c == "$":
                        i = _dollar(s, i, True, word)
                    else:
                        j = s.find("`", i + 1)
                        if j < 0:
                            raise Incomplete()
                        word.append(("c", s[i + 1:j], True))
                        i = j + 1
                else:
                    buf.append(c)
                    i += 1
            if buf:
                word.append(("s", "".join(buf), True))
            i += 1
        elif c == "$":
            flush()
            i = _dollar(s, i, False, word)
        elif c == "`":
            j = s.find("`", i + 1)
            if j < 0:
                raise Incomplete()
            flush()
            word.append(("c", s[i + 1:j], False))
            i = j + 1
        else:
            plain.append(c)
            i += 1
    if word is not None:
        flush()
        out.append(word)
    return out


def _bare(word):
    """The text of a word without quotes or expansions, else None."""
    if isinstance(word, list) and all([k == "s" and not q for k, _, q in word]):
        return "".join([t for _, t, _ in word])
    return None


class Simple:
    __slots__ = ("assigns", "words", "redirs")

    def __init__(self):
        self.assigns, self.words, self.redirs = [], [], []


def parse(text):
    """[(and_or, background, source)]; and_or = [(op, negated, [Simple, ...])]"""
    toks = tokenize(text)
    out, i, n = [], 0, len(toks)

    def simple():
        nonlocal i
        cmd = Simple()
        while i < n:
            t = toks[i]
            if isinstance(t, str):
                if t not in _REDIR:
                    break
                i += 1
                if t == "2>&1":
                    cmd.redirs.append((t, None))
                    continue
                if i >= n:
                    raise Incomplete() if text.endswith("\\") else SyntaxErr("falta el fichero después de '%s'" % t)
                if isinstance(toks[i], str):
                    raise SyntaxErr("no se esperaba '%s'" % toks[i].replace("\n", "fin de línea"))
                cmd.redirs.append((t, toks[i]))
                i += 1
                continue
            i += 1
            if not cmd.words:
                k, s, q = t[0]
                eq = s.find("=") if k == "s" and not q else -1
                if eq > 0 and not s[0].isdigit() and all([_is_name(c) for c in s[:eq]]):
                    cmd.assigns.append((s[:eq], [("s", s[eq + 1:], False)] + t[1:]))
                    continue
            cmd.words.append(t)
        return cmd

    while i < n:
        if toks[i] in (";", "\n"):
            i += 1
            continue
        chain, op = [], None
        while True:
            negated = False
            while i < n and _bare(toks[i]) == "!":
                negated = not negated
                i += 1
            pipe = []
            while True:
                cmd = simple()
                if not (cmd.words or cmd.assigns or cmd.redirs):
                    if i >= n:
                        raise Incomplete()
                    raise SyntaxErr("no se esperaba '%s'" % toks[i].replace("\n", "fin de línea"))
                pipe.append(cmd)
                if i < n and toks[i] == "|":
                    i += 1
                    while i < n and toks[i] == "\n":
                        i += 1
                    continue
                break
            chain.append((op, negated, pipe))
            if i < n and toks[i] in ("&&", "||"):
                op = toks[i]
                i += 1
                while i < n and toks[i] == "\n":
                    i += 1
                continue
            break
        back = i < n and toks[i] == "&"
        if back or (i < n and toks[i] in (";", "\n")):
            i += 1
        out.append((chain, back))
    return out


def _braces(word):
    """a{b,c}d -> abd acd ; {1..5}. Only unquoted text."""
    for k, (kind, s, q) in enumerate(word):
        if kind != "s" or q:
            continue
        a = s.find("{")
        while a >= 0:
            depth, b, cuts = 0, a, [a]
            while b < len(s):
                if s[b] == "{":
                    depth += 1
                elif s[b] == "}":
                    depth -= 1
                    if not depth:
                        break
                elif s[b] == "," and depth == 1:
                    cuts.append(b)
                b += 1
            if depth:
                return [word]
            inner = s[a + 1:b]
            items = None
            if len(cuts) > 1:
                cuts.append(b)
                items = [s[cuts[x] + 1:cuts[x + 1]] for x in range(len(cuts) - 1)]
            elif ".." in inner:
                lo, _, hi = inner.partition("..")
                try:
                    lo, hi = int(lo), int(hi)
                    if abs(hi - lo) <= 10000:
                        items = [str(v) for v in range(lo, hi + (1 if hi >= lo else -1), 1 if hi >= lo else -1)]
                except ValueError:
                    if len(lo) == 1 and len(hi) == 1:
                        items = [chr(v) for v in range(ord(lo), ord(hi) + 1)]
            if items is None:
                a = s.find("{", a + 1)
                continue
            out = []
            for it in items:
                out += _braces(word[:k] + [("s", s[:a] + it + s[b + 1:], False)] + word[k + 1:])
            return out
    return [word]


# ---- where output and input go, per thread ----

_sinks = {}                 # thread id -> function(bytes)
_readers = {}               # thread id -> function(prompt) -> line
_base_out = None
_base_input = None


def _dispatch(data):
    f = _sinks.get(_thread.get_ident())
    if f is not None:
        f(bytes(data))
    elif _base_out is not None:
        _base_out(data)


def _input(prompt=""):
    f = _readers.get(_thread.get_ident())
    if f is not None:
        return f(str(prompt))
    return _base_input(prompt)


def install():
    """Give every thread its own stdout and input(). Threads without one use the console."""
    global _base_out, _base_input
    old = _kernel.stdout_hook(_dispatch)
    if old is not _dispatch:
        _base_out = old if old is not None else _kernel.serial_write
    if builtins.input is not _input:
        _base_input = builtins.input
        builtins.input = _input


def with_output(sink, fn, *args, **kw):
    """fn(...) with everything this thread prints going to sink(bytes)."""
    install()
    me = _thread.get_ident()
    old = _sinks.get(me)
    _sinks[me] = sink
    try:
        return fn(*args, **kw)
    finally:
        if old is None:
            _sinks.pop(me, None)
        else:
            _sinks[me] = old


def with_input(reader, fn, *args, **kw):
    install()
    me = _thread.get_ident()
    old = _readers.get(me)
    _readers[me] = reader
    try:
        return fn(*args, **kw)
    finally:
        if old is None:
            _readers.pop(me, None)
        else:
            _readers[me] = old


# ---- the terminal a shell talks to ----

class Tty:
    """The text console. The Terminal app has its own (same methods)."""
    graphical = False
    cols = 80
    rows = 24

    def write(self, data):
        if isinstance(data, str):
            sys.stdout.write(data)
        else:
            sys.stdout.buffer.write(data)

    def readline(self, prompt="", hide=False):
        if hide:
            from kernel import lineedit
            self.write(prompt)
            s = ""
            while True:
                k = lineedit.read_key()
                if k == "enter":
                    self.write("\n")
                    return s
                if k == "ctrl-c":
                    raise KeyboardInterrupt()
                if k == "backspace":
                    s = s[:-1]
                elif len(k) == 1:
                    s += k
        return (_base_input or builtins.input)(prompt)

    def getkey(self):
        from kernel import lineedit
        return lineedit.read_key()

    def clear(self):
        from kernel import keyboard
        keyboard._clear_screen()


# ---- one running command ----

class Ctx:
    """What a command gets: its arguments, its input and where errors go."""

    def __init__(self, sh, name, args, stdin, out_tty):
        self.sh, self.name, self.args, self.stdin = sh, name, args, stdin
        self.out_tty = out_tty                   # output goes straight to the terminal
        self.code = 0
        self.err_sink = None                     # 2> : where errors go (None: terminal)

    @property
    def cols(self):
        return self.sh.tty.cols

    def path(self, p):
        return normpath(p, self.sh.cwd)

    def err_raw(self, text):
        (self.err_sink or self.sh.tty.write)(text)

    def err(self, msg, code=1):
        self.code = code
        self.err_raw("%s: %s\n" % (self.name, msg))

    def oserr(self, path, e):
        self.err("%s: %s" % (path, strerror(e)))

    def opts(self, spec="", long=None):
        """Parse options. spec: letters, 'n:' takes a value. long: {"all": "a"}.
        Returns (dict, operands). -- ends the options; -5 is given as opt "#"."""
        takes, flags = "", ""
        for k, ch in enumerate(spec):
            if ch == ":":
                continue
            if spec[k + 1:k + 2] == ":":
                takes += ch
            else:
                flags += ch
        o, rest, a, i = {}, [], self.args, 0
        while i < len(a):
            s = a[i]
            i += 1
            if s == "--":
                rest += a[i:]
                break
            if s.startswith("--"):
                key, eq, val = s[2:].partition("=")
                ch = (long or {}).get(key)
                if key == "help":
                    raise Usage("")
                if ch is None:
                    raise Usage("opción no reconocida '%s'" % s)
                if ch in takes:
                    if not eq:
                        if i >= len(a):
                            raise Usage("la opción '%s' necesita un valor" % s)
                        val = a[i]
                        i += 1
                    o[ch] = val
                else:
                    o[ch] = True
            elif len(s) > 1 and s[0] == "-":
                if s[1:].isdigit() and "#" in flags:
                    o["#"] = int(s[1:])
                    continue
                j = 1
                while j < len(s):
                    ch = s[j]
                    j += 1
                    if ch in takes:
                        if j < len(s):
                            o[ch] = s[j:]
                        elif i < len(a):
                            o[ch] = a[i]
                            i += 1
                        else:
                            raise Usage("la opción '-%s' necesita un valor" % ch)
                        break
                    if ch not in flags or ch == "#":
                        raise Usage("opción inválida -- '%s'" % ch)
                    o[ch] = True
            else:
                rest.append(s)
        return o, rest

    def inputs(self, files):
        """[(name, pieces)] of each file, or of the input when there are none."""
        if not files:
            files = ["-"]
        for f in files:
            if f == "-":
                yield "(entrada estándar)", self.input()
                continue
            p = self.path(f)
            st = stat(p)
            if st is None:
                self.err("%s: %s" % (f, STRERROR[2]))
            elif st[0] & 0x4000:
                self.err("%s: %s" % (f, STRERROR[21]))
            else:
                try:
                    yield f, chunks(p)
                except OSError as e:
                    self.oserr(f, e)

    def input(self):
        """The pieces of the standard input (typed by the user if it is the terminal)."""
        if self.stdin is not None:
            return self.stdin
        return self._typed()

    def _typed(self):
        while True:
            try:
                yield self.sh.tty.readline("") + "\n"
            except EOFError:
                return

    def lines(self, files=()):
        for _, src in self.inputs(files):
            for ln in lines(src):
                yield ln

    def call(self, fn, *args, **kw):
        """Run ordinary Python code that uses print() and input() as part of this command."""
        got = []
        sink = self.sh.tty.write if self.out_tty else got.append
        reader = self.sh.tty.readline
        if self.stdin is not None:
            src = lines(self.stdin)

            def reader(prompt=""):
                try:
                    return next(src)
                except StopIteration:
                    raise EOFError()
        exc = None
        try:
            with_input(reader, with_output, sink, fn, *args, **kw)
        except Exception as e:
            exc = e
        for g in got:
            yield g
        if exc is not None:
            raise exc

    def sub(self, args, stdin=None, out_tty=None):
        """Run another command inside this one (sudo, xargs, time...)."""
        c = Ctx(self.sh, args[0], list(args[1:]), stdin, self.out_tty if out_tty is None else out_tty)
        c.err_sink = self.err_sink
        try:
            yield from self.sh.body(c)
        finally:
            self.code = c.code


class Job:
    def __init__(self, n, text, pid):
        self.n, self.text, self.pid, self.code = n, text, pid, None

    def running(self):
        from kernel import proc
        p = proc.table.get(self.pid)
        return self.code is None and p is not None and p.state != "Z"


RC = "/disk/.shrc"


class Shell:
    def __init__(self, tty=None, ns=None, env=None, cwd=None):
        self.tty = tty or Tty()
        self.ns = ns if ns is not None else {}
        if env is None:
            from kernel import proc
            env = proc.current().env
        self.env = dict(env)
        self.vars = {}                           # not exported
        self.args = []
        self.cwd = cwd or os.getcwd() or "/"
        self.env["PWD"] = self.cwd
        self.last = 0
        self.last_bg = ""
        self.jobs = []
        self.history = None                      # list, oldest first (None: the console's)
        self.aliases = {"ll": "ls -l", "la": "ls -A", "l": "ls", "cls": "clear", "copy": "cp -v", "move": "mv -v",
                        "del": "rm", "dir": "ls -l", "md": "mkdir", "rd": "rmdir", "..": "cd .."}
        self.out = None                          # None: the terminal; else function(chunk)
        self.depth = 0

    # -- names and variables --
    def home(self):
        h = self.env.get("HOME") or "/"
        return "/disk" if h == "/" and isdir("/disk") else h

    def get(self, name):
        if name == "?":
            return str(self.last)
        if name == "$":
            from kernel import proc
            return str(proc.current().pid)
        if name == "!":
            return str(self.last_bg)
        if name == "#":
            return str(max(0, len(self.args) - 1))
        if name in ("@", "*"):
            return " ".join(self.args[1:])
        if name.isdigit():
            return self.args[int(name)] if int(name) < len(self.args) else ""
        if name in self.vars:
            return self.vars[name]
        if name in self.env:
            return self.env[name]
        if name == "HOME":
            return self.home()
        v = self.ns.get(name)                    # Python's variables can be used too
        return str(v) if isinstance(v, (str, int, float)) else None

    def set(self, name, value):
        if name in self.env:
            self.env[name] = value
        else:
            self.vars[name] = value

    def _var(self, s):
        for op in (":-", ":=", ":+", "#", "%"):
            k = s.find(op)
            if k > 0:
                name, arg = s[:k], s[k + len(op):]
                v = self.get(name)
                if op == ":-":
                    return v or arg
                if op == ":+":
                    return arg if v else ""
                if op == ":=":
                    if not v:
                        self.set(name, arg)
                    return v or arg
                v = v or ""
                pat = pattern(arg.strip(op) if arg.startswith(op) else arg)
                cuts = range(len(v) + 1) if (op == "#") != arg.startswith(op) else range(len(v), -1, -1)
                for c in cuts:
                    if op == "#" and match(v[:c], pat):
                        return v[c:]
                    if op == "%" and match(v[c:], pat):
                        return v[:c]
                return v
        if s.startswith("#"):
            return str(len(self.get(s[1:]) or ""))
        return self.get(s) or ""

    # -- expansion --
    def expand(self, word, split=True):
        """A word -> its arguments."""
        if not split:
            return ["".join([self._part(k, s) for k, s, _ in self._tilde(word)])]
        out = []
        for w in _braces(word):
            w = self._tilde(w)
            fields, cur, some = [], [], False
            for kind, s, quoted in w:
                text = self._part(kind, s)
                if quoted:
                    cur += [(c, False) for c in text]
                    some = True
                elif kind == "s":
                    cur += [(c, c in "*?[") for c in text]
                    some = True
                else:                                # unquoted $x: split at spaces
                    bits = text.split()
                    if text[:1] in (" ", "\t", "\n") and (cur or some):
                        fields.append(cur)
                        cur, some = [], False
                    for k, b in enumerate(bits):
                        if k:
                            fields.append(cur)
                            cur = []
                        cur += [(c, c in "*?[") for c in b]
                        some = True
            if some:
                fields.append(cur)
            for f in fields:
                if any([sp for _, sp in f]):
                    hits = glob(f, self.cwd)
                    if hits:
                        out += hits
                        continue
                out.append("".join([c for c, _ in f]))
        return out

    def _tilde(self, w):
        k, s, q = w[0] if w else ("", "", True)
        if k != "s" or q or not s.startswith("~") or not (s[1:2] == "/" or (s == "~" and len(w) == 1)):
            return w
        return [("s", self.home().rstrip("/") or ("" if s[1:] else "/"), True), ("s", s[1:], False)] + w[1:]

    def _part(self, kind, s):
        if kind == "s":
            return s
        if kind == "v":
            return self._var(s)
        return self.output(s).rstrip("\n")

    # -- running --
    def output(self, text):
        """Run a line and return what it prints."""
        got = []
        old, self.out = self.out, got.append
        try:
            self.run(text)
        finally:
            self.out = old
        return "".join([dec(g) for g in got])

    def run(self, text):
        """Run a line (or a script); returns the exit code."""
        try:
            tree = parse(text)
        except SyntaxErr as e:
            self.tty.write("sh: error de sintaxis: %s\n" % e)
            self.last = 2
            return 2
        except Incomplete:
            self.tty.write("sh: error de sintaxis: la orden no está completa (¿falta una comilla?)\n")
            self.last = 2
            return 2
        self.depth += 1
        try:
            if self.depth > 20:
                self.tty.write("sh: demasiadas órdenes anidadas\n")
                self.last = 1
                return 1
            for chain, back in tree:
                if back:
                    self.background(chain, text)
                    continue
                self.chain(chain)
        finally:
            self.depth -= 1
        return self.last

    def chain(self, chain):
        for op, negated, pipe in chain:
            if op == "&&" and self.last or op == "||" and not self.last:
                continue
            code = self.pipeline(pipe)
            self.last = (0 if code else 1) if negated else code
        return self.last

    def pipeline(self, cmds):
        stdin, gens, c = None, [], None
        out = self.out or self.tty.write
        try:
            for k, cmd in enumerate(cmds):
                last = k == len(cmds) - 1
                c, g = self.stage(cmd, stdin, last and self.out is None)
                gens.append(g)
                stdin = g if last else _primed(g)
            for chunk in stdin:
                if chunk:
                    out(chunk)
        finally:
            for g in reversed(gens):
                g.close()
        return c.code

    def stage(self, cmd, stdin, out_tty):
        c = Ctx(self, "sh", [], stdin, out_tty)
        return c, self._stage(c, cmd)

    def _stage(self, c, cmd):
        extra = None
        opened = []
        mixed = None
        target = None
        ready = False                                # there is a command to run (not only X=1 or > file)
        try:
            try:
                words = cmd.words
                first = _bare(words[0]) if words else None
                seen = set()
                while first in self.aliases and first not in seen:
                    seen.add(first)
                    new = [t for t in tokenize(self.aliases[first])]
                    if any([isinstance(t, str) for t in new]):      # an alias with pipes: run it as a line
                        rest = " ".join([quote(a) for w in words[1:] for a in self.expand(w)])
                        sub = self.aliases[first] + " " + rest
                        c.name, c.args = "sh", ["-c", sub]
                        words, ready = None, True
                        break
                    words = new + words[1:]
                    first = _bare(words[0]) if words else None
                if words is not None:
                    argv = []
                    for w in words:
                        argv += self.expand(w)
                    assigns = [(n, self.expand(v, False)[0]) for n, v in cmd.assigns]
                    if not argv:
                        self.last = 0
                        for n, v in assigns:
                            self.set(n, v)
                        c.code = self.last if any([k == "c" for _, v in cmd.assigns for k, _, _ in v]) else 0
                    else:
                        c.name, c.args = argv[0], argv[1:]
                        extra, ready = assigns, True
                for op, w in cmd.redirs:
                    if op == "2>&1":
                        if target is None:
                            mixed = c.err_sink = []
                            c.err_sink = mixed.append
                        else:
                            c.err_sink = _writer(target)
                        continue
                    names = self.expand(w)
                    if op == "<<<":
                        c.stdin = iter([" ".join(names) + "\n"])
                        continue
                    if len(names) != 1:
                        raise Usage("redirección ambigua")
                    path = normpath(names[0], self.cwd)
                    if op == "<":
                        if isdir(path):
                            raise OSError(21)
                        open(path, "rb").close()
                        c.stdin = chunks(path)
                        continue
                    if op != "2>" and op != "2>>" and not op.endswith(">>") and stat(path) \
                            and not path.startswith("/dev/") and c.name not in ("echo", "printf") \
                            and any([normpath(a, self.cwd) == path for a in c.args]):
                        c.name = "sh"
                        raise Usage("%s: el fichero de salida es también el de entrada; no se ha tocado" % names[0])
                    try:
                        f = open(path, "ab" if op.endswith(">>") else "wb")
                    except OSError as e:
                        c.name = "sh"
                        raise Usage("%s: %s" % (names[0], strerror(e)))
                    opened.append(f)
                    if op.startswith("2"):
                        c.err_sink = _writer(f)
                    else:
                        target = f
                        c.out_tty = False
                        if op.startswith("&"):
                            c.err_sink = _writer(f)
            except Usage as e:
                c.err(str(e))
                return
            except OSError as e:
                c.err(strerror(e))
                return
            if not ready:
                return
            saved = []
            if extra:                                        # X=1 command: only for that command
                for n, v in extra:
                    saved.append((n, self.env.get(n)))
                    self.env[n] = v
            g = self.body(c)
            if mixed is not None:
                c.out_tty = False
            try:
                for chunk in g:
                    if mixed:
                        for m in mixed:
                            yield m
                        mixed.clear()
                    if target is not None:
                        target.write(enc(chunk))
                    else:
                        yield chunk
                if mixed:
                    for m in mixed:
                        yield m
            except OSError as e:
                c.err(strerror(e))
            finally:
                g.close()
                for n, v in saved:
                    if v is None:
                        self.env.pop(n, None)
                    else:
                        self.env[n] = v
        finally:
            for f in opened:
                f.close()

    def find(self, name):
        """What a command name is: ("builtin"|"python"|"program", object) or None."""
        from kernel import coreutils, shell
        if "/" in name:
            p = normpath(self.home() + name[1:] if name.startswith("~/") else name, self.cwd)
            return ("program", p) if stat(p) else None
        fn = coreutils.COMMANDS.get(name)
        if fn is not None:
            return "builtin", fn
        c = shell._commands.get(name)
        if c is not None:
            return "python", c
        for d in (self.env.get("PATH") or "/bin:/disk/bin").split(":"):
            for ext in ("", ".py", ".sh"):
                p = d.rstrip("/") + "/" + name + ext
                st = stat(p)
                if st and not st[0] & 0x4000:
                    return "program", p
        return None

    def body(self, c):
        """The output of one command. Errors become messages and exit codes."""
        from kernel import coreutils
        try:
            what = self.find(c.name)
            if what is None:
                c.code = 127
                hint = coreutils.suggest(c.name, self)
                name, c.name = c.name, "sh"
                if "/" in name:
                    c.err("%s: %s" % (name, STRERROR[2]), 127)
                else:
                    c.err("%s: orden no encontrada%s" % (name, hint), 127)
                return
            kind, fn = what
            if kind == "python":
                yield from coreutils.python_command(c, fn)
            elif kind == "program":
                yield from coreutils.run_file(c, fn, [c.name] + c.args)
            else:
                r = fn(c)
                if hasattr(r, "__next__"):
                    try:
                        for chunk in r:
                            yield chunk
                    finally:
                        r.close()
                elif isinstance(r, str):
                    yield r
                elif isinstance(r, int):
                    c.code = r
        except Usage as e:
            doc = coreutils.DOCS.get(c.name)
            if str(e):
                c.err(str(e), 2)
                c.err_raw("Prueba 'man %s' para ver cómo se usa.\n" % c.name)
            elif doc:
                yield coreutils.manual(c.name)
        except OSError as e:
            c.err(strerror(e))
        except EOFError:
            c.err("se acabó la entrada")
        except MemoryError:
            c.err("no queda memoria para completar la orden")
        except Exception as e:
            from kernel import errors
            c.code = 1
            c.err_raw(errors.format(e) + "\n")

    # -- jobs --
    def fork(self):
        s = Shell(self.tty, self.ns, self.env, self.cwd)
        s.vars, s.aliases, s.args = dict(self.vars), dict(self.aliases), list(self.args)
        s.history = self.history
        return s

    def background(self, chain, text):
        from kernel import proc
        child = self.fork()
        text = text.strip()
        if text.endswith("&"):
            text = text[:-1].strip()

        def work():
            try:
                return child.chain(chain)
            except SystemExit:
                return 0
        first = chain[0][2][0].words
        name = _bare(first[0]) if first else None
        pid = proc.spawn(None, [text], fn=lambda *a: work(), name=name or "sh")
        n = max([j.n for j in self.jobs] or [0]) + 1
        self.jobs.append(Job(n, text, pid))
        self.last_bg = pid
        self.last = 0
        self.tty.write("[%d] %d\n" % (n, pid))

    def reap(self):
        """Messages about the jobs that ended since the last time."""
        from kernel import proc
        out = []
        for j in self.jobs[:]:
            if j.running():
                continue
            p = proc.table.get(j.pid)
            if p is not None and p.state == "Z":
                j.code = p.status
                proc.table.pop(j.pid, None)
            self.jobs.remove(j)
            st = "Hecho" if not j.code else "Terminado" if j.code > 128 else "Salida %s" % j.code
            out.append("[%d]+  %-12s %s\n" % (j.n, st, j.text))
        return "".join(out)

    def load_rc(self, path=RC):
        """The user's start-up file: aliases, variables, PS1."""
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            return
        self.run(text)


def _primed(g):
    """Start a command of a pipe (so that it does its work even if nobody reads it)."""
    try:
        first = next(g)                  # (MicroPython's next() takes no default)
    except StopIteration:
        first = None
    return _rest(first, g)


def _rest(first, g):
    if first is not None:
        yield first
        for x in g:
            yield x


def _writer(f):
    return lambda s: f.write(enc(s))


def quote(s):
    """s written so that the shell reads it back as one word."""
    if s and all([c.isalpha() or c.isdigit() or c in "_-./:,+@%=" for c in s]):
        return s
    return "'" + s.replace("'", "'\\''") + "'"


# ---- shell or Python? ----

_WORDS = None


def _compiles(text):
    try:
        compile(text, "<stdin>", "exec")
        return True
    except SyntaxError:
        return False
    except Exception:
        return False


def _legacy(text, ns):
    """ls['/lib'] | find['boot'] : the Python way of piping commands."""
    from kernel import shell
    for sep in "[(":
        i = text.find(sep)
        while i > 0:
            j = i
            while j > 0 and _is_name(text[j - 1]):
                j -= 1
            if text[j:i] in shell._commands and text[:j].rstrip()[-1:] in ("|", ""):
                return True
            i = text.find(sep, i + 1)
    return False


def classify(text, ns, sh, strict=False):
    """The shell line to run, or None if text is Python. strict: names that do
    not exist are Python's business too (NameError), as in CPython's console."""
    global _WORDS
    from kernel import shell
    s = text.strip()
    if not s or s[0] in "#@":
        return None
    if s[0] == "!":
        return s[1:].strip() or None
    if s[:1] == "/" or s[:2] in ("./", "~/") or s[:3] == "../" or s in ("..", "~"):
        return s
    if s.startswith("[ ") and s.endswith(" ]"):
        return None if _compiles(s) else s
    i = 0
    while i < len(s) and (_is_name(s[i]) or (i and s[i] in "-.+")):
        i += 1
    word, rest = s[:i], s[i:]
    if not word or s[0].isdigit():
        return None
    if _WORDS is None:
        from kernel.lineedit import KEYWORDS
        _WORDS = KEYWORDS
    if word in _WORDS:
        return None
    if "." in word and word not in sh.aliases:                      # time.sleep(1), os.getcwd()
        root = word.split(".")[0]
        if root in ns or root in shell._commands or hasattr(builtins, root):
            return None
    r = rest.lstrip()
    if rest[:1] == "=" and rest[:2] != "==" and not _compiles(s):   # X=1 command   PATH=/bin:$PATH
        return s
    if r[:1] in ("(", ",") or rest[:1] in ("[", ".") or (r[:1] == "=" and rest[:1] != "="):
        return None
    if rest[:1] == "=":
        return None
    mine = ns.get(word)
    if mine is not None and not isinstance(mine, shell.Command) and not callable(mine) and _compiles(s):
        return None                                  # the user's own variable wins
    if word in sh.aliases or sh.find(word):
        if "\n" in s and _compiles(s):
            return None
        if _legacy(s, ns) and _compiles(s):
            return None
        return s
    if word in ns or hasattr(builtins, word):
        return None
    if strict:
        return s if r and r[0] in "-/~$'\"*" and rest[0] == " " and not _compiles(s) else None
    if not r:
        return s                                     # an unknown word alone: "orden no encontrada"
    if rest[0] in " \t" and (_is_name(r[0]) or r[0] in "-./~$'\"*") and not _compiles(s):
        return s
    return None


def incomplete(text):
    try:
        parse(text)
        return False
    except Incomplete:
        return True
    except SyntaxErr:
        return False


# ---- history shortcuts: !!  !5  !-2 ----

def recall(text, hist):
    """Replace !! and !n at the start of a line; None if there is no such entry."""
    s = text.strip()
    if s.startswith("!!"):
        return hist[-1] + s[2:] if hist else None
    if s.startswith("!") and len(s) > 1 and (s[1].isdigit() or s[1] == "-" and s[2:3].isdigit()):
        j = 2
        while j < len(s) and s[j].isdigit():
            j += 1
        n = int(s[1:j])
        k = n - 1 if n > 0 else len(hist) + n
        return hist[k] + s[j:] if 0 <= k < len(hist) else None
    return text


# ---- Tab completion ----

def complete(text, sh):
    """text up to the cursor -> (start of the word, [candidates]) for commands and
    paths. Candidates are quoted text ready to put in place of the word."""
    i, q, start, first = 0, "", 0, True
    n = len(text)
    word_seen = False
    raw = []
    while i < n:
        c = text[i]
        if q:
            if c == q:
                q = ""
            else:
                raw.append(c)
        elif c == "\\" and i + 1 < n:
            i += 1
            raw.append(text[i])
            word_seen = True
        elif c in "'\"":
            q = c
            word_seen = True
        elif c in " \t":
            if word_seen:
                first = first and "=" in "".join(raw) and "/" not in "".join(raw).split("=")[0]
            start, raw, word_seen = i + 1, [], False
        elif c in "|;&<>":
            first = c in "|;&"
            start, raw, word_seen = i + 1, [], False
        else:
            raw.append(c)
            word_seen = True
        i += 1
    word = "".join(raw)
    out = []
    head = text[:start].strip()
    cmd = head.split()[0] if head else ""
    if word.startswith("$") and "/" not in word:
        names = list(sh.env) + list(sh.vars)
        return start, sorted(["$" + v for v in names if v.startswith(word[1:])])
    if first and "/" not in word:
        from kernel import coreutils, shell
        names = set(coreutils.COMMANDS)
        names.update(shell._commands)
        names.update(sh.aliases)
        for d in (sh.env.get("PATH") or "/bin").split(":"):
            try:
                for e in os.ilistdir(d):
                    if e[0].endswith(".py") or e[0].endswith(".sh"):
                        names.add(e[0][:-3])
            except OSError:
                pass
        out = sorted([v + " " for v in names if v.startswith(word)])
        if out or not word:
            return start, out
    if cmd in ("man", "help", "which", "type") and "/" not in word:
        from kernel import coreutils
        return start, sorted([v + " " for v in coreutils.COMMANDS if v.startswith(word)])
    folder, slash, stem = word.rpartition("/")
    base = folder + slash
    real = normpath(sh.home() + base[1:] if base.startswith("~/") else (base or "."), sh.cwd)
    try:
        entries = list(os.ilistdir(real))
    except OSError:
        return start, []
    for e in entries:
        name = e[0]
        low = name.lower().startswith(stem.lower())
        if not low or (name.startswith(".") and not stem.startswith(".")):
            continue
        d = e[1] & 0x4000
        if cmd in ("cd", "rmdir") and not d:
            continue
        full = base + name
        if base.startswith("~/"):
            full = "~/" + _escape(full[2:])
        else:
            full = _escape(full)
        out.append(full + ("/" if d else " "))
    exact = [o for o in out if o.startswith(_escape(word) if not word.startswith("~/") else word)]
    return start, sorted(exact or out)


def _escape(s):
    out = []
    for c in s:
        if c in " '\"\\$&|;<>()*?[]#`!{}":
            out.append("\\")
        out.append(c)
    return "".join(out)


def common(items):
    if not items:
        return ""
    a = items[0]
    for b in items[1:]:
        while not b.startswith(a):
            a = a[:-1]
    return a


# ---- the shell of the text console ----

_console = None


def console_shell():
    global _console
    import __main__
    if _console is None:
        install()
        _console = Shell(Tty(), __main__.__dict__)
        _console.load_rc()
    _console.cwd = os.getcwd() or "/"
    return _console


def console_line(text):
    """For the >>> prompt: runs text if it is a shell line. Returns True if it did."""
    import __main__
    try:
        sh = console_shell()
        line = classify(text, __main__.__dict__, sh, strict=True)
    except Exception as e:
        sys.print_exception(e)
        return False
    if line is None:
        return False
    import micropython
    micropython.kbd_intr(3)                          # Ctrl+C stops the command
    try:
        sh.run(line)
    except KeyboardInterrupt:
        sh.last = 130
        print("^C")
    finally:
        micropython.kbd_intr(-1)
    done = sh.reap()
    if done:
        print(done, end="")
    if (os.getcwd() or "/") != sh.cwd:
        os.chdir(sh.cwd)
    return True
