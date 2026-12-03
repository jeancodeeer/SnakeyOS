# CSS selectors for querySelector, matches and closest: parsed once
# (cached), matched right to left against the scripts' tree.
from js import rt
from browser.dom.core import S, DNode

_cache = {}
_WS = " \t\n\r\f"


class Compound:
    __slots__ = ("tag", "id", "classes", "attrs", "pseudos")

    def __init__(self):
        self.tag = None
        self.id = None
        self.classes = []
        self.attrs = []             # (name, op, value, case-insensitive)
        self.pseudos = []           # (name, argument)


def parse(sel):
    """'a > b, c' -> [[(compound, combinator to its left), ...], ...]"""
    r = _cache.get(sel)
    if r is not None:
        return r
    r = []
    for one in split_top(sel, ","):
        s = one.strip()
        if not s:
            continue
        parts = []
        i, n, comb = 0, len(s), None
        while i < n:
            while i < n and s[i] in _WS:
                i += 1
                if comb is None and parts:
                    comb = " "
            if i >= n:
                break
            if s[i] in ">+~":
                comb = s[i]
                i += 1
                continue
            j, depth, quote = i, 0, None
            while j < n:
                c = s[j]
                if quote:
                    if c == quote:
                        quote = None
                elif c == '"' or c == "'":
                    quote = c
                elif c == "(" or c == "[":
                    depth += 1
                elif c == ")" or c == "]":
                    depth -= 1
                elif c == "\\":
                    j += 2
                    continue
                elif depth == 0 and (c in _WS or c in ">+~"):
                    break
                j += 1
            parts.append((compound(s[i:j]), (comb or " ") if parts else None))
            comb = None
            i = j
        if not parts:
            raise ValueError(sel)
        r.append(parts)
    if not r:
        raise ValueError(sel)
    if len(_cache) > 400:
        _cache.clear()
    _cache[sel] = r
    return r


def split_top(s, sep):
    out, cur, depth, quote = [], [], 0, None
    for c in s:
        if quote:
            if c == quote:
                quote = None
        elif c == '"' or c == "'":
            quote = c
        elif c == "(" or c == "[":
            depth += 1
        elif c == ")" or c == "]":
            depth -= 1
        elif c == sep and depth == 0:
            out.append("".join(cur))
            cur = []
            continue
        cur.append(c)
    out.append("".join(cur))
    return out


_STOP = ".#[:"


def compound(s):
    c = Compound()
    i, n = 0, len(s)

    def name():
        nonlocal i
        out = []
        while i < n and s[i] not in _STOP:
            if s[i] == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
            else:
                out.append(s[i])
                i += 1
        return "".join(out)

    if i < n and s[i] not in _STOP:
        t = name().lower()
        c.tag = None if t == "*" else t
    while i < n:
        ch = s[i]
        i += 1
        if ch == ".":
            c.classes.append(name())
        elif ch == "#":
            c.id = name()
        elif ch == "[":
            j, quote = i, None
            while j < n and (quote or s[j] != "]"):
                if quote:
                    if s[j] == quote:
                        quote = None
                elif s[j] == '"' or s[j] == "'":
                    quote = s[j]
                j += 1
            c.attrs.append(_attr(s[i:j]))
            i = j + 1
        elif ch == ":":
            if i < n and s[i] == ":":
                i += 1
            j = i
            while j < n and (s[j].isalpha() or s[j].isdigit() or s[j] in "-_"):
                j += 1
            p = s[i:j].lower()
            i = j
            arg = None
            if i < n and s[i] == "(":
                depth, j = 1, i + 1
                while j < n and depth:
                    if s[j] == "(":
                        depth += 1
                    elif s[j] == ")":
                        depth -= 1
                    j += 1
                arg = s[i + 1:j - 1]
                i = j
            c.pseudos.append((p, arg))
        else:
            raise ValueError(s)
    return c


def _attr(body):
    body = body.strip()
    ci = False
    if len(body) > 2 and body[-2] in _WS + "\"'" and body[-1] in "iI":
        ci = True
        body = body[:-1].rstrip()
    for op in ("~=", "|=", "^=", "$=", "*=", "="):
        k = body.find(op)
        if k > 0:
            name = body[:k].strip().lower()
            if not name or not _name_ok(name):
                raise ValueError(body)
            v = body[k + len(op):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            return (name, op, v, ci)
    if not body or not _name_ok(body):
        raise ValueError(body)
    return (body.lower(), None, None, False)


def _name_ok(n):
    for c in n:
        if not (c.isalpha() or c.isdigit() or c in "-_:"):
            return False
    return True


def nth(arg, k):
    arg = "".join(arg.split()).lower()
    if arg == "odd":
        return k % 2 == 1
    if arg == "even":
        return k % 2 == 0
    if "n" not in arg:
        try:
            return k == int(arg)
        except ValueError:
            return False
    a_s, _, b_s = arg.partition("n")
    try:
        a = 1 if a_s in ("", "+") else -1 if a_s == "-" else int(a_s)
        b = int(b_s) if b_s else 0
    except ValueError:
        return False
    if a == 0:
        return k == b
    return (k - b) / a >= 0 and (k - b) % a == 0


def _sibs(el):
    p = el.parent
    if p is None:
        return [el]
    return [x for x in p.kids if x.nt == 1]


def match_compound(el, c, scope):
    if el.nt != 1:
        return False
    if c.tag is not None and el.tag != c.tag:
        return False
    a = el.attrs
    if c.id is not None and a.get("id") != c.id:
        return False
    if c.classes:
        mine = a.get("class")
        if mine is None:
            return False
        mine = mine.split()
        for k in c.classes:
            if k not in mine:
                return False
    for name, op, v, ci in c.attrs:
        have = a.get(name)
        if have is None:
            return False
        if op is None:
            continue
        if ci:
            have = have.lower()
            v = v.lower()
        if op == "=":
            if have != v:
                return False
        elif op == "~=":
            if v not in have.split():
                return False
        elif op == "^=":
            if not (v and have.startswith(v)):
                return False
        elif op == "$=":
            if not (v and have.endswith(v)):
                return False
        elif op == "*=":
            if not (v and v in have):
                return False
        elif op == "|=":
            if not (have == v or have.startswith(v + "-")):
                return False
    for p, arg in c.pseudos:
        if not _pseudo(el, p, arg, scope):
            return False
    return True


def _pseudo(el, p, arg, scope):
    w = S.w
    if p == "not":
        return not matches(el, arg or "", scope)
    if p in ("is", "where", "matches", "-webkit-any"):
        return matches(el, arg or "", scope)
    if p == "has":
        a = (arg or "").strip()
        if a[:1] == ">":
            a = ":scope " + a
        return bool(qsa(el, a, True, el))
    if p == "first-child":
        return _sibs(el)[0] is el
    if p == "last-child":
        return _sibs(el)[-1] is el
    if p == "only-child":
        return len(_sibs(el)) == 1
    if p in ("first-of-type", "last-of-type", "only-of-type", "nth-of-type", "nth-last-of-type"):
        same = [x for x in _sibs(el) if x.tag == el.tag]
        if p == "first-of-type":
            return same[0] is el
        if p == "last-of-type":
            return same[-1] is el
        if p == "only-of-type":
            return len(same) == 1
        i = _index(same, el)
        return nth(arg or "", i + 1 if p == "nth-of-type" else len(same) - i)
    if p == "nth-child":
        a = (arg or "").split(" of ")[0]
        return nth(a, _index(_sibs(el), el) + 1)
    if p == "nth-last-child":
        sb = _sibs(el)
        return nth(arg or "", len(sb) - _index(sb, el))
    if p == "empty":
        for x in el.kids:
            if x.nt == 1 or (x.nt == 3 and x.data):
                return False
        return True
    if p == "root":
        return w is not None and el is w.document_element()
    if p == "scope":
        return el is (scope if scope is not None else (w.document_element() if w else None))
    if p == "checked":
        from browser.dom import nodes
        return nodes.is_checked(el) or nodes.is_selected(el)
    if p == "disabled":
        return "disabled" in el.attrs
    if p == "enabled":
        return "disabled" not in el.attrs
    if p == "required":
        return "required" in el.attrs
    if p == "optional":
        return "required" not in el.attrs
    if p == "link" or p == "any-link":
        return el.tag == "a" and "href" in el.attrs
    if p == "defined" or p == "valid":
        return True
    if p in ("focus", "focus-within", "focus-visible"):
        return w is not None and w.doc.get("activeElement") is el
    return False


def _index(lst, x):
    for i in range(len(lst)):
        if lst[i] is x:
            return i
    return -1


def match_parts(el, parts, k, scope):
    if not match_compound(el, parts[k][0], scope):
        return False
    if k == 0:
        return True
    comb = parts[k][1]
    if comb == ">":
        p = el.parent
        return p is not None and p.nt == 1 and match_parts(p, parts, k - 1, scope)
    if comb == " ":
        a = el.parent
        while a is not None and a.nt == 1:
            if match_parts(a, parts, k - 1, scope):
                return True
            a = a.parent
        return False
    sb = _sibs(el) if el.parent is not None else []
    i = _index(sb, el)
    if comb == "+":
        return i > 0 and match_parts(sb[i - 1], parts, k - 1, scope)
    if comb == "~":
        for j in range(i - 1, -1, -1):
            if match_parts(sb[j], parts, k - 1, scope):
                return True
    return False


def _list(sel):
    try:
        return parse(sel)
    except (ValueError, IndexError):
        from browser.dom.core import throw_dom
        throw_dom("SyntaxError", "'%s' is not a valid selector" % sel)


def matches(el, sel, scope=None):
    for parts in _list(sel):
        if match_parts(el, parts, len(parts) - 1, scope):
            return True
    return False


def descendants(root, out=None):
    """The elements under root, in document order (a shadow root's after)."""
    if out is None:
        out = []
    stack = list(reversed(root.kids))
    while stack:
        n = stack.pop()
        if n.nt == 1:
            out.append(n)
            k = n.kids
            if k:
                stack.extend(reversed(k))
    if root.shadow is not None:
        descendants(root.shadow, out)
    return out


def qsa(root, sel, first=False, scope=None):
    lst = _list(rt.to_str(sel) if type(sel) is not str else sel)
    sc = scope if scope is not None else (root if root.nt == 1 else None)
    out = []
    # the common one: '#id'
    if len(lst) == 1 and len(lst[0]) == 1:
        c = lst[0][0][0]
        if c.id is not None and c.tag is None and not c.classes and not c.attrs and not c.pseudos:
            for el in descendants(root):
                if el.attrs.get("id") == c.id:
                    out.append(el)
                    if first:
                        break
            return out
    for el in descendants(root):
        for parts in lst:
            if match_parts(el, parts, len(parts) - 1, sc):
                out.append(el)
                break
        if first and out:
            break
    return out
