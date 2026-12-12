# ES modules (import/export) for Node code: SnakeyOS's JavaScript engine runs
# scripts, not modules, so module statements at the start of a line are
# rewritten to CommonJS before the file runs:
#
#   import X, { a, b as c } from "m"    ->  const __m1 = require("m"); const X = default of __m1; const { a, b: c } = __m1;
#   import * as ns from "m"             ->  const ns = require("m");
#   export const x = 1 / export function f() / export class C
#                                        ->  the declaration, and exports.x as a getter at the end
#   export default <expr>               ->  exports.default = <expr>
#   export { a, b as c } [from "m"]     ->  getters on exports
#   export * from "m"                   ->  copies m's exports
#   import.meta.url                     ->  the file's file:// URL
#
# Statements inside strings or template literals that happen to start a line
# are not told apart; top-level await is not supported.

_counter = [0]


def _name():
    _counter[0] += 1
    return "__esm%d" % _counter[0]


def _statement_end(text, i):
    """Where the module statement starting at i ends (after its ';' or its last string)."""
    depth = 0
    n = len(text)
    j = i
    while j < n:
        c = text[j]
        if c in "\"'`":
            q = c
            j += 1
            while j < n and text[j] != q:
                if text[j] == "\\":
                    j += 1
                j += 1
            j += 1
            if depth == 0 and _ends_after_string(text, i, j):
                return j
            continue
        if c in "{(":
            depth += 1
        elif c in "})":
            depth -= 1
        elif c == ";" and depth == 0:
            return j + 1
        elif c == "\n" and depth == 0 and _complete(text[i:j]):
            return j
        j += 1
    return n


def _ends_after_string(text, i, j):
    head = text[i:j].strip()
    return (head.startswith("import") or head.startswith("export")) and (" from" in head or "from\"" in head or
                                                                          "from'" in head or
                                                                          head.startswith(("import'", "import\"",
                                                                                           "import '", "import \"")))


def _complete(stmt):
    s = stmt.strip()
    return s.startswith("export default") and s.count("{") == s.count("}") and s.count("(") == s.count(")") and \
        not s.endswith(("=", ",", "(", "+", "-", "?", ":", "&&", "||"))


def _spec(stmt):
    """The module name of a statement's from "m" (or import "m")."""
    for q in ("\"", "'"):
        k = stmt.rfind(q)
        if k > 0:
            j = stmt.rfind(q, 0, k)
            if j >= 0:
                return stmt[j:k + 1]
    return None


def _names(body):
    """'{ a, b as c }' -> [(a, a), (b, c)]."""
    out = []
    for part in body.strip().strip("{}").split(","):
        part = part.strip()
        if not part:
            continue
        if " as " in part:
            a, b = part.split(" as ", 1)
            out.append((a.strip(), b.strip()))
        else:
            out.append((part, part))
    return out


def _import(stmt):
    s = stmt.strip().rstrip(";")
    spec = _spec(s)
    if spec is None:
        return stmt
    head = s[len("import"):s.rfind("from")].strip() if " from" in s or "from\"" in s or "from'" in s else ""
    if not head:
        return "require(%s);" % spec
    if head.startswith("type "):
        return ""
    m = _name()
    out = ["const %s = require(%s);" % (m, spec)]
    rest = head
    if rest.startswith("* as "):
        out.append("const %s = %s;" % (rest[5:].strip(), m))
        return " ".join(out)
    if not rest.startswith("{"):
        default, _, rest = rest.partition(",")
        out.append("const %s = (%s && %s.__esModule) ? %s.default : %s;" % (default.strip(), m, m, m, m))
        rest = rest.strip()
        if rest.startswith("* as "):
            out.append("const %s = %s;" % (rest[5:].strip(), m))
            return " ".join(out)
    if rest.startswith("{"):
        pairs = _names(rest)
        parts = []
        for a, b in pairs:
            if a.startswith("type "):
                continue
            if a == "default":
                out.append("const %s = (%s && %s.__esModule) ? %s.default : %s;" % (b, m, m, m, m))
            else:
                parts.append(a if a == b else "%s: %s" % (a, b))
        if parts:
            out.append("const { %s } = %s;" % (", ".join(parts), m))
    return " ".join(out)


def _export(stmt, tail):
    s = stmt.strip()
    body = s[len("export"):].strip()
    if body.startswith("default "):
        expr = body[8:].strip()
        for kw in ("async function", "function", "class"):
            if expr.startswith(kw):
                rest = expr[len(kw):].strip()
                name = rest.split("(")[0].split("{")[0].split(" ")[0].strip().lstrip("*").strip()
                if name and name not in ("extends",):
                    tail.append("exports.default = %s;" % name)
                    return expr
                return "exports.default = " + expr
        return "exports.default = " + expr
    if body.startswith(("{", "*")):
        spec = _spec(body) if " from" in body or "from\"" in body or "from'" in body else None
        if body.startswith("*"):
            m = _name()
            if " as " in body.split("from")[0]:
                alias = body.split(" as ", 1)[1].split("from")[0].strip()
                return "exports.%s = require(%s);" % (alias, spec)
            return ("const %s = require(%s); for (const k in %s) if (k !== 'default' && !(k in exports)) "
                    "Object.defineProperty(exports, k, { enumerable: true, get: () => %s[k] });" % (m, spec, m, m))
        names = _names(body[:body.find("}") + 1])
        if spec:
            m = _name()
            out = ["const %s = require(%s);" % (m, spec)]
            for a, b in names:
                out.append("Object.defineProperty(exports, %r, { enumerable: true, get: () => %s%s });" % (
                    b, m, ".default" if a == "default" else "." + a))
            return " ".join(out)
        for a, b in names:
            tail.append("Object.defineProperty(exports, %r, { enumerable: true, get: () => %s });" % (b, a))
        return ""
    decl = body
    for kw in ("async function*", "async function", "function*", "function", "class", "const", "let", "var"):
        if decl.startswith(kw + " ") or decl.startswith(kw + "*"):
            rest = decl[len(kw):].strip().lstrip("*").strip()
            if kw in ("const", "let", "var"):
                names = _decl_names(rest)
            else:
                names = [rest.split("(")[0].split("{")[0].split(" ")[0].strip()]
            for n in names:
                if n:
                    tail.append("Object.defineProperty(exports, %r, { enumerable: true, get: () => %s });" % (n, n))
            return decl
    return decl


def _decl_names(rest):
    """`a = 1, { b, c: d } = x` -> the names declared (simple cases)."""
    out = []
    depth = 0
    cur = []
    for c in rest + ",":
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        if c == "," and depth == 0:
            part = "".join(cur).split("=")[0].strip()
            if part.startswith(("{", "[")):
                for p in part.strip("{}[]").split(","):
                    p = p.split(":")[-1].split("=")[0].strip().lstrip(".")
                    if p:
                        out.append(p)
            elif part:
                out.append(part)
            cur = []
        else:
            cur.append(c)
    return out


def to_commonjs(text, filename=""):
    out = []
    tail = []
    i = 0
    n = len(text)
    line_start = True
    has_module = False
    while i < n:
        if line_start and (text.startswith("import", i) or text.startswith("export", i)):
            word = text[i:i + 6]
            nxt = text[i + 6:i + 7]
            if nxt in (" ", "{", "*", "\"", "'", "\t") and not (word == "import" and text[i + 6:i + 7] in ("(", ".")):
                end = _statement_end(text, i)
                stmt = text[i:end]
                out.append(_import(stmt) if word == "import" else _export(stmt, tail))
                out.append("\n" * stmt.count("\n"))
                has_module = True
                i = end
                line_start = False
                continue
        c = text[i]
        out.append(c)
        line_start = c == "\n"
        i += 1
    body = "".join(out)
    if "import.meta" in body:
        body = body.replace("import.meta.url", "require('url').pathToFileURL(__filename).href")
        body = body.replace("import.meta.dirname", "__dirname").replace("import.meta.filename", "__filename")
    if not has_module:
        return text
    return "Object.defineProperty(exports, '__esModule', { value: true });" + body + "\n" + "\n".join(tail)
