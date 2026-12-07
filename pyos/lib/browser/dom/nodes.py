# Nodes: Node, Text, Comment, fragments, Element and the HTML element
# classes, class lists, inline styles, data-*, HTML in and out, and the
# document. The tree lives in Python lists (DNode.kids); childNodes is a
# JavaScript array over the same list, so it is always current.
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, truthy, to_str, throw_type
from browser.dom.core import (S, DNode, cls, new_this, guarded, opt, s, obj, fn, f0, resolved, report,
                              microtask, throw_dom, kebab, camel, to_js)
from browser.dom import select
from browser.dom.events import Ev, make_event, dispatch

HTML_NS = "http://www.w3.org/1999/xhtml"
SVG_NS = "http://www.w3.org/2000/svg"
VOID = ("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
        "param")
RAW = ("script", "style")
NAMES = {3: "#text", 8: "#comment", 9: "#document", 11: "#document-fragment"}


def touch():
    S.w.dirty = True


def nodelist(items):
    return JSArray(items, S.w.protos["NodeList"])


def is_checked(el):
    return el.chk if el.chk is not None else ("checked" in el.attrs)


def is_selected(el):
    return el.sel if el.sel is not None else ("selected" in el.attrs)


def need_node(v, what):
    if type(v) is not DNode:
        throw_type("Failed to execute '%s' on 'Node': parameter 1 is not of type 'Node'." % what)
    return v


# ---- making nodes ----

def new_node(proto_name, nt):
    n = DNode(S.w.protos[proto_name], nt)
    if nt == 1 or nt == 9 or nt == 11:
        n.kids = []
    if nt != 1:
        n.name = NAMES.get(nt, "")
    return n


def text_node(data):
    n = DNode(S.w.protos["Text"], 3)
    n.data = data
    n.name = "#text"
    return n


def comment_node(data):
    n = DNode(S.w.protos["Comment"], 8)
    n.data = data
    n.name = "#comment"
    return n


def fragment():
    return new_node("DocumentFragment", 11)


CLASSES = {
    "a": "HTMLAnchorElement", "area": "HTMLAreaElement", "img": "HTMLImageElement", "script": "HTMLScriptElement",
    "link": "HTMLLinkElement", "style": "HTMLStyleElement", "iframe": "HTMLIFrameElement",
    "template": "HTMLTemplateElement", "form": "HTMLFormElement", "input": "HTMLInputElement",
    "textarea": "HTMLTextAreaElement", "button": "HTMLButtonElement", "select": "HTMLSelectElement",
    "option": "HTMLOptionElement", "label": "HTMLLabelElement", "details": "HTMLDetailsElement",
    "dialog": "HTMLDialogElement", "video": "HTMLVideoElement", "audio": "HTMLAudioElement",
    "canvas": "HTMLCanvasElement", "meta": "HTMLMetaElement", "table": "HTMLTableElement",
    "tr": "HTMLTableRowElement",
}
SIMPLE = (("div", "Div"), ("span", "Span"), ("p", "Paragraph"), ("ul", "UList"), ("ol", "OList"), ("li", "LI"),
          ("h1", "Heading"), ("body", "Body"), ("head", "Head"), ("html", "Html"), ("br", "BR"), ("hr", "HR"),
          ("pre", "Pre"), ("title", "Title"), ("td", "TableCell"), ("th", "TableCell"), ("tbody", "TableSection"),
          ("thead", "TableSection"), ("tfoot", "TableSection"), ("source", "Source"), ("picture", "Picture"),
          ("slot", "Slot"), ("h2", "Heading"), ("h3", "Heading"), ("h4", "Heading"), ("h5", "Heading"),
          ("h6", "Heading"), ("main", "Element"), ("nav", "Element"))
for _t, _n in SIMPLE:
    if _n != "Element":
        CLASSES[_t] = "HTML%sElement" % _n


def new_element(proto, tag, ns):
    el = DNode(proto, 1)
    el.kids = []
    el.attrs = {}
    el.tag = tag.lower()
    el.ns = ns
    el.tname = el.tag.upper() if ns == HTML_NS else tag
    return el


def make_element(tag, ns=None):
    w = S.w
    tag = s(tag)
    low = tag.lower()
    if ns == SVG_NS or ((ns is None or ns is UNDEF) and (low == "svg" or low == "path")):
        return new_element(w.protos["SVGElement"], tag, SVG_NS)
    custom = w.ce_defs.get(low)
    if custom is not None:
        try:
            el = rt.construct(custom, [], custom)
            if type(el) is DNode:
                el.tag = low
                el.tname = low.upper()
                return el
        except rt.JSThrow as e:
            report(e)
    return new_element(w.protos[CLASSES.get(low, "HTMLElement")], low, HTML_NS)


def from_html(h, record=None):
    """The browser's html.Node -> our node (record: {id(html node): node} for the page's own tree)."""
    if h.tag is None:
        return text_node(h.text or "")
    el = make_element(h.tag)
    el.attrs = dict(h.attrs)
    if record is not None:
        record[id(h)] = el
        el.hn = h
    target = el
    if el.tag == "template":
        target = el.content = fragment()
    kids = target.kids
    for c in h.children:
        if c.tag is None:
            if not c.text:
                continue
            k = text_node(c.text)
        elif c.tag == "!--" or c.tag == "#comment":
            continue
        else:
            k = from_html(c, record)
        k.parent = target
        kids.append(k)
    return el


def parse_html(text):
    """innerHTML: the browser's parser, then our nodes."""
    out = []
    for h in S.w.host.parse_fragment(text):
        out.append(from_html(h))
    return out


# ---- HTML out ----

def _esc_text(t):
    if "&" in t:
        t = t.replace("&", "&amp;")
    if "<" in t:
        t = t.replace("<", "&lt;")
    if ">" in t:
        t = t.replace(">", "&gt;")
    if "\xa0" in t:
        t = t.replace("\xa0", "&nbsp;")
    return t


def _esc_attr(t):
    return _esc_text(t).replace('"', "&quot;")


def serialize(n, out):
    """n as HTML text, into the list out (a loop with its own stack: a script can nest any depth)."""
    work = [n]
    while work:
        n = work.pop()
        if type(n) is str:                     # a closing tag waiting for its children
            out.append(n)
            continue
        nt = n.nt
        if nt == 3:
            p = n.parent
            out.append(n.data if p is not None and p.tag in RAW else _esc_text(n.data))
            continue
        if nt == 8:
            out.append("<!--" + n.data + "-->")
            continue
        if nt != 1:
            work.extend(reversed(n.kids))
            continue
        out.append("<" + n.tag)
        for k, v in n.attrs.items():
            out.append(' %s="%s"' % (k, _esc_attr(v)))
        out.append(">")
        if n.tag in VOID:
            continue
        work.append("</" + n.tag + ">")
        work.extend(reversed(n.content.kids if n.content is not None else n.kids))


def html_of(n, outer=False):
    out = []
    if outer:
        serialize(n, out)
    else:
        for k in (n.content.kids if n.content is not None else n.kids):
            serialize(k, out)
    return "".join(out)


def set_html(el, html):
    target = el.content if el.content is not None else el
    for c in target.kids:
        c.parent = None
    removed = list(target.kids)
    del target.kids[:]
    for k in parse_html(s(html)):
        insert(target, k, None, False)
    touch()
    if removed or target.kids:
        queue_mutation(target, "childList", list(target.kids), removed)


# ---- the tree ----

def _index(lst, x):
    for i in range(len(lst)):
        if lst[i] is x:
            return i
    return -1


def connected(n):
    w = S.w
    while n.parent is not None:
        n = n.parent
    return n is w.doc


def adopt(node):
    if node.nt == 11:
        kids = list(node.kids)
        del node.kids[:]
        for k in kids:
            k.parent = None
        return kids
    if node.parent is not None:
        remove(node.parent, node)
    return [node]


def insert(p, node, ref, record=True):
    if p.nt not in (1, 9, 11):
        throw_dom("HierarchyRequestError", "This node type does not support this method.")
    a = p
    while a is not None:
        if a is node:
            throw_dom("HierarchyRequestError", "The new child element contains the parent.")
        a = a.parent
    kids = adopt(node)
    lst = p.kids
    i = len(lst)
    if ref is not None and ref is not UNDEF:
        j = _index(lst, ref)
        if j >= 0:
            i = j
    conn = connected(p)
    for k in kids:
        k.parent = p
        lst.insert(i, k)
        i += 1
        if conn and k.nt == 1:
            on_connected(k)
    touch()
    if record:
        queue_mutation(p, "childList", kids, [])
    return node


def remove(p, node):
    i = _index(p.kids, node)
    if i < 0:
        throw_dom("NotFoundError", "The node to be removed is not a child of this node.")
    conn = S.w.ce_defs and node.nt == 1 and connected(p)
    del p.kids[i]
    node.parent = None
    touch()
    if conn:
        for e in [node] + select.descendants(node):
            custom_callback(e, "disconnectedCallback")
    queue_mutation(p, "childList", [], [node])
    return node


def text_of(n):
    if n.nt == 3 or n.nt == 8:
        return n.data
    out = []
    _text_into(n, out)
    return "".join(out)


def _text_into(n, out):
    work = list(reversed(n.kids))
    while work:                                # a loop: a script can nest any depth
        c = work.pop()
        if c.nt == 3:
            out.append(c.data)
        elif c.nt == 1 or c.nt == 11:
            work.extend(reversed(c.kids))


def set_text(n, v):
    if n.nt == 3 or n.nt == 8:
        n.data = "" if v is None else s(v)
        touch()
        return
    removed = list(n.kids)
    for c in removed:
        c.parent = None
    del n.kids[:]
    if v is not None and v is not UNDEF:
        v = s(v)
        if v:
            t = text_node(v)
            t.parent = n
            n.kids.append(t)
    touch()
    queue_mutation(n, "childList", list(n.kids), removed)


def to_nodes(args):
    out = []
    for a in args:
        if type(a) is DNode:
            out.append(a)
        else:
            out.append(text_node(s(a)))
    return out


def clone(n, deep):
    w = S.w
    nt = n.nt
    if deep and rt.too_deep():
        rt.throw_range("cloneNode: demasiada anidación")
    if nt == 3:
        c = text_node(n.data)
    elif nt == 8:
        c = comment_node(n.data)
    elif nt == 11:
        c = fragment()
    elif nt == 9:
        c = new_document()
    else:
        c = new_element(n.proto if n.proto is not None else w.protos["HTMLElement"], n.tag, n.ns)
        c.tname = n.tname
        c.attrs = dict(n.attrs)
        c.val = n.val
        c.chk = n.chk
        if n.content is not None:
            c.content = fragment()
            if deep:
                for k in n.content.kids:
                    insert(c.content, clone(k, True), None, False)
    if deep and nt != 3 and nt != 8:
        for k in n.kids:
            kc = clone(k, True)
            kc.parent = c
            c.kids.append(kc)
    return c


def all_nodes(root, out):
    work = [root]
    while work:                                # a loop: a script can nest any depth
        n = work.pop()
        out.append(n)
        work.extend(reversed(n.kids))
    return out


# ---- scripts put into the page run, as in browsers ----

_JS_TYPES = ("", "text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript",
             "module", "text/jscript", "application/x-javascript")


def on_connected(node):
    defs = S.w.ce_defs
    if node.tag == "script":
        lst = [node]
    else:
        if not node.kids and not defs:
            return
        lst = [e for e in select.descendants(node) if e.tag == "script" or e.tag in defs]
        if node.tag in defs:
            lst.insert(0, node)
    for sc in lst:
        if sc.tag != "script":
            custom_callback(sc, "connectedCallback")
            continue
        if sc.ran:
            continue
        sc.ran = True
        kind = sc.attrs.get("type", "").lower().strip()
        if kind not in _JS_TYPES or "nomodule" in sc.attrs:
            continue
        if "src" in sc.attrs:
            src = S.w.resolve(sc.attrs["src"])
            from browser.dom import web

            def later(sc=sc, src=src):
                code = S.w.host.load_script(src)
                if type(code) is str:
                    run_script(code, src, sc)
                dispatch(sc, make_event("Event", "load" if type(code) is str else "error"))
            web.add_timer(later, 0)
        else:
            run_script(text_of(sc), "inline", sc)


def custom_callback(el, name, *args):
    """A custom element's lifecycle callback (connectedCallback...), when its class has one."""
    if el.tag in S.w.ce_defs:
        f = el.get(name)
        if isinstance(f, JSFunction):
            guarded(f, el, *args)


def run_script(code, name, el):
    w = S.w
    doc = w.doc
    before = doc.get("currentScript")
    doc.put("currentScript", el)
    try:
        import js
        js.run_script(code, name)
    except Exception as e:
        if isinstance(e, rt.JSThrow) or not isinstance(e, rt.Control):
            report(e)
    finally:
        doc.put("currentScript", before)


# ---- mutation observers ----

def queue_mutation(target, kind, added, removed, attr=None, old=None):
    w = S.w
    if not w.observers:
        return
    for o in w.observers:
        for node, opts in o.targets:
            inside = node is target or (truthy(opts.get("subtree")) and _contains(node, target))
            if not inside:
                continue
            if kind == "childList" and not truthy(opts.get("childList")):
                continue
            filt = opts.get("attributeFilter")
            if kind == "attributes":
                if not (truthy(opts.get("attributes")) or isinstance(filt, JSArray)):
                    continue
                if isinstance(filt, JSArray) and attr not in filt.a:
                    continue
            if kind == "characterData" and not truthy(opts.get("characterData")):
                continue
            keep_old = truthy(opts.get("attributeOldValue")) or truthy(opts.get("characterDataOldValue"))
            o.records.append(obj("type", kind, "target", target, "addedNodes", nodelist(list(added)),
                                 "removedNodes", nodelist(list(removed)), "attributeName", attr,
                                 "attributeNamespace", None, "oldValue", old if keep_old else None,
                                 "previousSibling", None, "nextSibling", None))
            break
    if not w.mutations_pending:
        w.mutations_pending = True
        microtask(_deliver)


def _deliver():
    w = S.w
    w.mutations_pending = False
    for o in list(w.observers):
        if o.records:
            r = o.records
            o.records = []
            guarded(o.fn, o, JSArray(r), o)


def _contains(a, b):
    while b is not None:
        if b is a:
            return True
        b = b.parent
    return False


# ---- Node ----

Node = cls("Node", "EventTarget", guard=DNode)
for _k, _v in (("ELEMENT_NODE", 1), ("ATTRIBUTE_NODE", 2), ("TEXT_NODE", 3), ("CDATA_SECTION_NODE", 4),
               ("PROCESSING_INSTRUCTION_NODE", 7), ("COMMENT_NODE", 8), ("DOCUMENT_NODE", 9),
               ("DOCUMENT_TYPE_NODE", 10), ("DOCUMENT_FRAGMENT_NODE", 11), ("DOCUMENT_POSITION_DISCONNECTED", 1),
               ("DOCUMENT_POSITION_PRECEDING", 2), ("DOCUMENT_POSITION_FOLLOWING", 4),
               ("DOCUMENT_POSITION_CONTAINS", 8), ("DOCUMENT_POSITION_CONTAINED_BY", 16)):
    Node.const(_k, _v)
    Node.const(_k, _v, static=False)


def _kids_js(n):
    if n.jkids is None:
        n.jkids = JSArray(n.kids if type(n.kids) is list else [], S.w.protos["NodeList"])
    return n.jkids


def _elements(n):
    return [c for c in n.kids if c.nt == 1]


def _sib(n, d):
    p = n.parent
    if p is None:
        return None
    i = _index(p.kids, n) + d
    return p.kids[i] if 0 <= i < len(p.kids) else None


Node.acc("nodeType", lambda n: n.nt)
Node.acc("nodeName", lambda n: n.tname if n.nt == 1 else n.name)
Node.acc("parentNode", lambda n: n.parent)
Node.acc("parentElement", lambda n: n.parent if n.parent is not None and n.parent.nt == 1 else None)
Node.acc("ownerDocument", lambda n: None if n.nt == 9 else S.w.doc)
Node.acc("childNodes", _kids_js)
Node.acc("firstChild", lambda n: n.kids[0] if n.kids else None)
Node.acc("lastChild", lambda n: n.kids[-1] if n.kids else None)
Node.acc("previousSibling", lambda n: _sib(n, -1))
Node.acc("nextSibling", lambda n: _sib(n, 1))
Node.acc("isConnected", connected)
Node.acc("textContent", lambda n: None if n.nt == 9 else text_of(n), set_text)
Node.acc("nodeValue", lambda n: n.data if n.nt in (3, 8) else None,
         lambda n, v: set_text(n, v) if n.nt in (3, 8) else None)
Node.acc("children", lambda n: JSArray(_elements(n), S.w.protos["HTMLCollection"]))
Node.acc("childElementCount", lambda n: len(_elements(n)))


def _first_el(n):
    for c in n.kids:
        if c.nt == 1:
            return c
    return None


def _last_el(n):
    for i in range(len(n.kids) - 1, -1, -1):
        if n.kids[i].nt == 1:
            return n.kids[i]
    return None


Node.acc("firstElementChild", _first_el)
Node.acc("lastElementChild", _last_el)
Node.acc("baseURI", lambda n: S.w.base_uri())


@Node.m("hasChildNodes")
def _hcn(n, *a):
    return len(n.kids) > 0


@Node.m("getRootNode")
def _grn(n, *a):
    while n.parent is not None:
        n = n.parent
    return n


@Node.m("contains", 1)
def _contains_m(n, o=UNDEF, *a):
    return type(o) is DNode and _contains(n, o)


@Node.m("insertBefore", 2)
def _ib(n, node=UNDEF, ref=UNDEF, *a):
    need_node(node, "insertBefore")
    return insert(n, node, ref if type(ref) is DNode else None)


@Node.m("appendChild", 1)
def _ac(n, node=UNDEF, *a):
    need_node(node, "appendChild")
    return insert(n, node, None)


@Node.m("removeChild", 1)
def _rc(n, node=UNDEF, *a):
    need_node(node, "removeChild")
    return remove(n, node)


@Node.m("replaceChild", 2)
def _repc(n, node=UNDEF, old=UNDEF, *a):
    need_node(node, "replaceChild")
    need_node(old, "replaceChild")
    if node is old:
        return old
    insert(n, node, old)
    return remove(n, old)


@Node.m("remove")
def _remove(n, *a):
    if n.parent is not None:
        remove(n.parent, n)
    return UNDEF


@Node.m("before")
def _before(n, *a):
    p = n.parent
    if p is not None:
        for k in to_nodes(a):
            insert(p, k, n)
    return UNDEF


@Node.m("after")
def _after(n, *a):
    p = n.parent
    if p is not None:
        ref = _sib(n, 1)
        for k in to_nodes(a):
            insert(p, k, ref)
    return UNDEF


@Node.m("replaceWith")
def _rw(n, *a):
    p = n.parent
    if p is not None:
        nodes = to_nodes(a)
        for k in nodes:
            if k is not n:
                insert(p, k, n)
        if n.parent is p and n not in nodes:
            remove(p, n)
    return UNDEF


@Node.m("append")
def _append(n, *a):
    for k in to_nodes(a):
        insert(n, k, None)
    return UNDEF


@Node.m("prepend")
def _prepend(n, *a):
    first = n.kids[0] if n.kids else None
    for k in to_nodes(a):
        insert(n, k, first)
    return UNDEF


@Node.m("replaceChildren")
def _rch(n, *a):
    set_text(n, "")
    for k in to_nodes(a):
        insert(n, k, None)
    return UNDEF


@Node.m("cloneNode", 1)
def _clone(n, deep=UNDEF, *a):
    return clone(n, truthy(deep))


@Node.m("isEqualNode", 1)
def _ien(n, o=UNDEF, *a):
    return type(o) is DNode and o.nt == n.nt and html_of(n, True) == html_of(o, True)


@Node.m("isSameNode", 1)
def _isn(n, o=UNDEF, *a):
    return o is n


@Node.m("compareDocumentPosition", 1)
def _cdp(n, o=UNDEF, *a):
    need_node(o, "compareDocumentPosition")
    if o is n:
        return 0
    if _contains(n, o):
        return 20
    if _contains(o, n):
        return 10
    allnodes = all_nodes(S.w.doc, [])
    return 4 if _index(allnodes, o) > _index(allnodes, n) else 2


@Node.m("normalize")
def _norm(n, *a):
    return UNDEF


@Node.m("lookupNamespaceURI", 1)
def _lnu(n, *a):
    return None


@Node.m("querySelector", 1)
def _qs(n, sel=UNDEF, *a):
    r = select.qsa(n, s(sel), True)
    return r[0] if r else None


@Node.m("querySelectorAll", 1)
def _qsa(n, sel=UNDEF, *a):
    return nodelist(select.qsa(n, s(sel)))


@Node.m("getElementsByTagName", 1)
def _gtn(n, t=UNDEF, *a):
    t = s(t).lower()
    return JSArray([e for e in select.descendants(n) if t == "*" or e.tag == t], S.w.protos["HTMLCollection"])


@Node.m("getElementsByTagNameNS", 2)
def _gtnns(n, ns=UNDEF, t=UNDEF, *a):
    return _gtn(n, t)


@Node.m("getElementsByClassName", 1)
def _gcn(n, names=UNDEF, *a):
    want = s(names).split()
    out = []
    for e in select.descendants(n):
        c = e.attrs.get("class")
        if c is not None:
            mine = c.split()
            for k in want:
                if k not in mine:
                    break
            else:
                out.append(e)
    return JSArray(out, S.w.protos["HTMLCollection"])


@Node.m("getElementById", 1)
def _gid(n, i=UNDEF, *a):
    i = s(i)
    for e in select.descendants(n):
        if e.attrs.get("id") == i:
            return e
    return None


# ---- NodeList, HTMLCollection, NamedNodeMap: arrays with item() ----

def _array_base():
    from js import builtins
    return rt.ARRAY_PROTO, builtins.ARRAY


def _item(this, i=UNDEF, *a):
    if type(this) is not JSArray:
        return None
    i = rt.to_int(i)
    return this.a[int(i)] if 0 <= i < len(this.a) else None


def _named(this, name=UNDEF, *a):
    name = s(name)
    for e in this.a:
        if type(e) is DNode and (e.attrs.get("id") == name or e.attrs.get("name") == name):
            return e
    return None


NodeList = cls("NodeList", base=_array_base)
NodeList.m("item", 1)(_item)
HTMLCollection = cls("HTMLCollection", base=_array_base)
HTMLCollection.m("item", 1)(_item)
HTMLCollection.m("namedItem", 1)(_named)
NamedNodeMap = cls("NamedNodeMap", base=_array_base)
NamedNodeMap.m("item", 1)(_item)


@NamedNodeMap.m("getNamedItem", 1)
def _gni(this, name=UNDEF, *a):
    name = s(name).lower()
    if type(this) is JSArray:
        for x in this.a:
            if isinstance(x, JSObject) and x.get("name") == name:
                return x
    return None


# ---- text and comments ----

CharacterData = cls("CharacterData", "Node")


def _set_data(n, v):
    old = n.data
    n.data = "" if v is None else s(v)
    touch()
    queue_mutation(n, "characterData", [], [], None, old)


CharacterData.acc("data", lambda n: n.data, _set_data)
CharacterData.acc("length", lambda n: len(n.data))
CharacterData.acc("wholeText", lambda n: n.data)


@CharacterData.m("appendData", 1)
def _ad(n, t=UNDEF, *a):
    _set_data(n, n.data + s(t))
    return UNDEF


@CharacterData.m("substringData", 2)
def _sd(n, off=UNDEF, cnt=UNDEF, *a):
    o = int(rt.to_int(off))
    return n.data[o:o + int(rt.to_int(cnt))]


def _text_ctor(F, this, d=UNDEF, *a):
    n = DNode(new_this("Text"), 3)
    n.data = "" if d is UNDEF else s(d)
    n.name = "#text"
    return n


def _comment_ctor(F, this, d=UNDEF, *a):
    n = DNode(new_this("Comment"), 8)
    n.data = "" if d is UNDEF else s(d)
    n.name = "#comment"
    return n


Text = cls("Text", "CharacterData", _text_ctor, 1)
Comment = cls("Comment", "CharacterData", _comment_ctor, 1)


@Text.m("splitText", 1)
def _split(n, off=UNDEF, *a):
    o = int(rt.to_int(off))
    t = text_node(n.data[o:])
    _set_data(n, n.data[:o])
    if n.parent is not None:
        insert(n.parent, t, _sib(n, 1))
    return t


def _frag_ctor(F, this, *a):
    n = DNode(new_this("DocumentFragment"), 11)
    n.kids = []
    n.name = "#document-fragment"
    return n


DocumentFragment = cls("DocumentFragment", "Node", _frag_ctor)
DocumentFragment.acc("innerHTML", lambda n: html_of(n), set_html)
ShadowRoot = cls("ShadowRoot", "DocumentFragment")
ShadowRoot.acc("host", lambda n: n.host)


# ---- class names: DOMTokenList ----

class Tokens(JSObject):
    el = None
    attr = "class"

    def __init__(self, proto, el, attr):
        JSObject.__init__(self, proto)
        self.el = el
        self.attr = attr

    def list(self):
        v = self.el.attrs.get(self.attr)
        return v.split() if v else []

    def own(self, k):
        if type(k) is str and k.isdigit():
            lst = self.list()
            i = int(k)
            return lst[i] if i < len(lst) else MISSING
        return self.p.get(k, MISSING)

    def get(self, k, recv=None):
        if type(k) is str and k.isdigit():
            lst = self.list()
            i = int(k)
            return lst[i] if i < len(lst) else UNDEF
        return JSObject.get(self, k, recv)


DOMTokenList = cls("DOMTokenList", guard=Tokens)


def _tl_set(t, lst):
    set_attr(t.el, t.attr, " ".join(lst))


DOMTokenList.acc("length", lambda t: len(t.list()))
DOMTokenList.acc("value", lambda t: t.el.attrs.get(t.attr, ""), lambda t, v: set_attr(t.el, t.attr, s(v)))


@DOMTokenList.m("item", 1)
def _tl_item(t, i=UNDEF, *a):
    lst = t.list()
    i = rt.to_int(i)
    return lst[int(i)] if 0 <= i < len(lst) else None


@DOMTokenList.m("contains", 1)
def _tl_has(t, c=UNDEF, *a):
    return s(c) in t.list()


@DOMTokenList.m("add")
def _tl_add(t, *cs):
    lst = t.list()
    ch = False
    for c in cs:
        c = s(c)
        if c not in lst:
            lst.append(c)
            ch = True
    if ch or t.attr not in t.el.attrs:
        _tl_set(t, lst)
    return UNDEF


@DOMTokenList.m("remove")
def _tl_remove(t, *cs):
    lst = t.list()
    rm = [s(c) for c in cs]
    keep = [c for c in lst if c not in rm]
    if len(keep) != len(lst):
        _tl_set(t, keep)
    return UNDEF


@DOMTokenList.m("toggle", 2)
def _tl_toggle(t, c=UNDEF, force=UNDEF, *a):
    c = s(c)
    has = c in t.list()
    if force is True or (force is UNDEF and not has) or (force is not UNDEF and truthy(force)):
        if not has:
            _tl_add(t, c)
        return True
    if has:
        _tl_remove(t, c)
    return False


@DOMTokenList.m("replace", 2)
def _tl_replace(t, a=UNDEF, b=UNDEF, *x):
    lst = t.list()
    a = s(a)
    if a not in lst:
        return False
    lst[lst.index(a)] = s(b)
    _tl_set(t, lst)
    return True


DOMTokenList.m("supports", 1)(lambda t, *a: True)


@DOMTokenList.m("forEach", 2)
def _tl_each(t, f=UNDEF, this=UNDEF, *a):
    lst = t.list()
    for i in range(len(lst)):
        rt.call(f, this, lst[i], i, t)
    return UNDEF


def _tl_iter(t, *a):
    from js import builtins
    return builtins.py_iterator(iter(t.list()))


DOMTokenList.m(rt.SYM_ITERATOR)(_tl_iter)
DOMTokenList.m("values")(_tl_iter)
DOMTokenList.m("toString")(lambda t, *a: t.el.attrs.get(t.attr, ""))


# ---- inline style ----

def parse_style(text):
    out = {}
    if not text:
        return out
    for part in text.split(";"):
        i = part.find(":")
        if i > 0:
            out[part[:i].strip().lower()] = part[i + 1:].strip()
    return out


def _style_write(el, m):
    set_attr(el, "style", "; ".join("%s: %s" % (k, v) for k, v in m.items()))


def _css_name(k):
    if k == "cssFloat":
        return "float"
    return kebab(k)


class Style(JSObject):
    el = None

    def __init__(self, proto, el):
        JSObject.__init__(self, proto)
        self.el = el

    def read(self):
        return parse_style(self.el.attrs.get("style"))

    def get(self, k, recv=None):
        if type(k) is str:
            if k == "cssText":
                return self.el.attrs.get("style", "")
            if k == "length":
                return len(self.read())
            v = JSObject.get(self, k, recv)
            if v is not UNDEF:
                return v
            if k.isdigit():
                ks = list(self.read())
                i = int(k)
                return ks[i] if i < len(ks) else UNDEF
            return self.read().get(_css_name(k), "")
        return JSObject.get(self, k, recv)

    def put(self, k, v, recv=None):
        if type(k) is str:
            if k == "cssText":
                set_attr(self.el, "style", s(v))
                return
            if k in self.p or k[:1] == "_":
                JSObject.put(self, k, v, recv)
                return
            style_set(self.el, _css_name(k), "" if v is None or v is UNDEF else s(v))
            return
        JSObject.put(self, k, v, recv)

    def has(self, k):
        if type(k) is str and k[:1].islower() and not k.startswith("moz"):
            return True
        return JSObject.has(self, k)


def style_set(el, name, v, prio=""):
    m = parse_style(el.attrs.get("style"))
    if not v:
        if name not in m:
            return
        del m[name]
    else:
        m[name] = v + (" !important" if prio else "")
    _style_write(el, m)


CSSStyleDeclaration = cls("CSSStyleDeclaration", guard=Style)


@CSSStyleDeclaration.m("getPropertyValue", 1)
def _gpv(st, n=UNDEF, *a):
    return st.read().get(s(n), "")


@CSSStyleDeclaration.m("setProperty", 3)
def _setp(st, n=UNDEF, v=UNDEF, prio=UNDEF, *a):
    style_set(st.el, s(n), "" if v is None or v is UNDEF else s(v), truthy(prio))
    return UNDEF


@CSSStyleDeclaration.m("removeProperty", 1)
def _remp(st, n=UNDEF, *a):
    n = s(n)
    m = st.read()
    v = m.get(n, "")
    style_set(st.el, n, "")
    return v


CSSStyleDeclaration.m("getPropertyPriority", 1)(lambda st, *a: "")


@CSSStyleDeclaration.m("item", 1)
def _sitem(st, i=UNDEF, *a):
    ks = list(st.read())
    i = rt.to_int(i)
    return ks[int(i)] if 0 <= i < len(ks) else ""


# ---- data-* ----

class Dataset(JSObject):
    el = None

    def __init__(self, el):
        JSObject.__init__(self, rt.OBJECT_PROTO)
        self.el = el

    def own(self, k):
        if type(k) is str:
            v = self.el.attrs.get("data-" + kebab(k))
            if v is not None:
                return v
        return MISSING

    def get(self, k, recv=None):
        if type(k) is str:
            v = self.el.attrs.get("data-" + kebab(k))
            return UNDEF if v is None else v
        return UNDEF

    def put(self, k, v, recv=None):
        set_attr(self.el, "data-" + kebab(s(k)), s(v))

    def remove(self, k):
        remove_attr(self.el, "data-" + kebab(s(k)))
        return True

    def has(self, k):
        return type(k) is str and ("data-" + kebab(k)) in self.el.attrs

    def own_keys(self):
        return [camel(a[5:]) for a in self.el.attrs if a[:5] == "data-"]


# ---- Element ----

def _attr_changed(el, n, old, v):
    if el.tag in S.w.ce_defs:
        c = el.get("constructor")
        obs = c.get("observedAttributes") if isinstance(c, JSObject) else UNDEF
        if isinstance(obs, JSArray) and n in obs.a:
            custom_callback(el, "attributeChangedCallback", n, old, v)


def set_attr(el, n, v):
    a = el.attrs
    old = a.get(n)
    a[n] = v
    touch()
    if S.w.ce_defs:
        _attr_changed(el, n, old, v)
    if S.w.observers:
        queue_mutation(el, "attributes", [], [], n, old)


def remove_attr(el, n):
    a = el.attrs
    if n in a:
        old = a.pop(n)
        touch()
        if S.w.ce_defs:
            _attr_changed(el, n, old, None)
        if S.w.observers:
            queue_mutation(el, "attributes", [], [], n, old)


def _el_ctor(name):
    def ctor(F, this, *a):
        nt = rt.take_newtarget()
        if nt is UNDEF:
            throw_type("Illegal constructor")
        w = S.w
        proto = nt.get("prototype")
        tag = "unknown"
        for k, c in w.ce_defs.items():
            if c is nt:
                tag = k
        return new_element(proto if isinstance(proto, JSObject) else w.protos[name], tag, HTML_NS)
    return ctor


Element = cls("Element", "Node", _el_ctor("Element"))
Element.acc("localName", lambda e: e.tag)
Element.acc("tagName", lambda e: e.tname)
Element.acc("namespaceURI", lambda e: e.ns)
Element.acc("prefix", lambda e: None)


def _attributes(e):
    out = []
    for k, v in e.attrs.items():
        out.append(obj("name", k, "localName", k, "value", v, "nodeName", k, "nodeValue", v, "specified", True,
                       "namespaceURI", None, "ownerElement", e))
    return JSArray(out, S.w.protos["NamedNodeMap"])


Element.acc("attributes", _attributes)


@Element.m("getAttribute", 1)
def _ga(e, n=UNDEF, *a):
    v = e.attrs.get(s(n).lower())
    return None if v is None else v


@Element.m("getAttributeNS", 2)
def _gans(e, ns=UNDEF, n=UNDEF, *a):
    return _ga(e, n)


@Element.m("setAttribute", 2)
def _sa(e, n=UNDEF, v=UNDEF, *a):
    set_attr(e, s(n).lower(), s(v))
    return UNDEF


@Element.m("setAttributeNS", 3)
def _sans(e, ns=UNDEF, n=UNDEF, v=UNDEF, *a):
    n = s(n)
    set_attr(e, n[n.find(":") + 1:].lower(), s(v))
    return UNDEF


@Element.m("removeAttribute", 1)
def _ra(e, n=UNDEF, *a):
    remove_attr(e, s(n).lower())
    return UNDEF


@Element.m("removeAttributeNS", 2)
def _rans(e, ns=UNDEF, n=UNDEF, *a):
    return _ra(e, n)


@Element.m("hasAttribute", 1)
def _ha(e, n=UNDEF, *a):
    return s(n).lower() in e.attrs


Element.m("hasAttributeNS", 2)(lambda e, ns=UNDEF, n=UNDEF, *a: s(n).lower() in e.attrs)
Element.m("hasAttributes")(lambda e, *a: len(e.attrs) > 0)
Element.m("getAttributeNames")(lambda e, *a: JSArray(list(e.attrs)))


@Element.m("toggleAttribute", 2)
def _ta(e, n=UNDEF, force=UNDEF, *a):
    n = s(n).lower()
    has = n in e.attrs
    if force is True or (force is UNDEF and not has) or (force is not UNDEF and truthy(force)):
        if not has:
            set_attr(e, n, "")
        return True
    remove_attr(e, n)
    return False


Element.acc("id", lambda e: e.attrs.get("id", ""), lambda e, v: set_attr(e, "id", s(v)))
Element.acc("className", lambda e: e.attrs.get("class", ""), lambda e, v: set_attr(e, "class", s(v)))
Element.acc("slot", lambda e: e.attrs.get("slot", ""), lambda e, v: set_attr(e, "slot", s(v)))


def _class_list(e):
    if e.cl is None:
        e.cl = Tokens(S.w.protos["DOMTokenList"], e, "class")
    return e.cl


def _set_class_list(e, v):
    set_attr(e, "class", s(v))


Element.acc("classList", _class_list, _set_class_list)


def _style(e):
    if e.st is None:
        e.st = Style(S.w.protos["CSSStyleDeclaration"], e)
    return e.st


Element.acc("style", _style, lambda e, v: set_attr(e, "style", s(v)))
Element.acc("dataset", lambda e: Dataset(e))
Element.acc("innerHTML", lambda e: html_of(e), set_html)


def _set_outer(e, v):
    p = e.parent
    if p is None:
        return
    for k in parse_html(s(v)):
        insert(p, k, e)
    remove(p, e)


Element.acc("outerHTML", lambda e: html_of(e, True), _set_outer)
Element.acc("innerText", text_of, set_text)
Element.acc("outerText", text_of)


def _insert_at(e, where, node):
    where = s(where).lower()
    if where == "beforebegin":
        if e.parent is not None:
            insert(e.parent, node, e)
    elif where == "afterbegin":
        insert(e, node, e.kids[0] if e.kids else None)
    elif where == "beforeend":
        insert(e, node, None)
    elif where == "afterend":
        if e.parent is not None:
            insert(e.parent, node, _sib(e, 1))
    else:
        throw_dom("SyntaxError", "The value provided ('%s') is not one of 'beforeBegin', 'afterBegin', "
                                 "'beforeEnd', or 'afterEnd'." % where)


@Element.m("insertAdjacentHTML", 2)
def _iah(e, where=UNDEF, html=UNDEF, *a):
    f = fragment()
    for k in parse_html(s(html)):
        insert(f, k, None, False)
    _insert_at(e, where, f)
    return UNDEF


@Element.m("insertAdjacentElement", 2)
def _iae(e, where=UNDEF, el=UNDEF, *a):
    need_node(el, "insertAdjacentElement")
    _insert_at(e, where, el)
    return el


@Element.m("insertAdjacentText", 2)
def _iat(e, where=UNDEF, t=UNDEF, *a):
    _insert_at(e, where, text_node(s(t)))
    return UNDEF


@Element.m("matches", 1)
def _matches(e, sel=UNDEF, *a):
    return select.matches(e, s(sel))


Element.m("webkitMatchesSelector", 1)(_matches)
Element.m("msMatchesSelector", 1)(_matches)


@Element.m("closest", 1)
def _closest(e, sel=UNDEF, *a):
    sel = s(sel)
    n = e
    while n is not None and n.nt == 1:
        if select.matches(n, sel):
            return n
        n = n.parent
    return None


def _prev_el(e):
    p = e.parent
    if p is None:
        return None
    i = _index(p.kids, e) - 1
    while i >= 0:
        if p.kids[i].nt == 1:
            return p.kids[i]
        i -= 1
    return None


def _next_el(e):
    p = e.parent
    if p is None:
        return None
    i = _index(p.kids, e) + 1
    while i < len(p.kids):
        if p.kids[i].nt == 1:
            return p.kids[i]
        i += 1
    return None


Element.acc("previousElementSibling", _prev_el)
Element.acc("nextElementSibling", _next_el)


def rect_of(e):
    r = S.w.host.rect(e) or (0, 0, 0, 0)
    return r


def _dom_rect(x, y, w, h):
    o = obj("x", x, "y", y, "width", w, "height", h, "left", x, "top", y, "right", x + w, "bottom", y + h)
    o.define("toJSON", fn(lambda F, this, *a: this, "toJSON"))
    return o


@Element.m("getBoundingClientRect")
def _gbcr(e, *a):
    x, y, w, h = rect_of(e)
    return _dom_rect(x, y, w, h)


@Element.m("getClientRects")
def _gcr(e, *a):
    x, y, w, h = rect_of(e)
    return JSArray([_dom_rect(x, y, w, h)] if w or h else [])


Element.acc("offsetWidth", lambda e: rect_of(e)[2])
Element.acc("offsetHeight", lambda e: rect_of(e)[3])
Element.acc("offsetTop", lambda e: rect_of(e)[1])
Element.acc("offsetLeft", lambda e: rect_of(e)[0])
Element.acc("offsetParent", lambda e: e.parent if e.parent is not None and e.parent.nt == 1 else None)
Element.acc("clientWidth", lambda e: rect_of(e)[2])
Element.acc("clientHeight", lambda e: rect_of(e)[3])
Element.acc("scrollWidth", lambda e: rect_of(e)[2])
Element.acc("scrollHeight", lambda e: rect_of(e)[3])
Element.acc("clientTop", lambda e: 0)
Element.acc("clientLeft", lambda e: 0)
Element.acc("scrollTop", lambda e: getattr(e, "_sy", 0), lambda e, v: setattr(e, "_sy", rt.to_num(v)))
Element.acc("scrollLeft", lambda e: getattr(e, "_sx", 0), lambda e, v: setattr(e, "_sx", rt.to_num(v)))


@Element.m("scrollIntoView")
def _siv(e, *a):
    S.w.host.scroll_to(e)
    return UNDEF


for _k in ("scrollTo", "scrollBy", "scroll", "setPointerCapture", "releasePointerCapture"):
    Element.m(_k)(lambda e, *a: UNDEF)
Element.m("hasPointerCapture")(lambda e, *a: False)
Element.m("getAnimations")(lambda e, *a: JSArray([]))


@Element.m("focus")
def _focus(e, *a):
    w = S.w
    w.doc.put("activeElement", e)
    dispatch(e, make_event("FocusEvent", "focus"))
    dispatch(e, make_event("FocusEvent", "focusin", obj("bubbles", True)))
    return UNDEF


@Element.m("blur")
def _blur(e, *a):
    w = S.w
    if w.doc.get("activeElement") is e:
        w.doc.put("activeElement", w.body())
    dispatch(e, make_event("FocusEvent", "blur"))
    dispatch(e, make_event("FocusEvent", "focusout", obj("bubbles", True)))
    return UNDEF


@Element.m("click")
def _click(e, *a):
    dispatch(e, make_event("MouseEvent", "click", obj("bubbles", True, "cancelable", True)))
    return UNDEF


@Element.m("attachShadow", 1)
def _attach_shadow(e, init=UNDEF, *a):
    sr = new_node("ShadowRoot", 11)
    sr.host = e
    mode = opt(init, "mode")
    sr.define("mode", "open" if mode is UNDEF else s(mode))
    e.shadow = sr
    return sr


Element.acc("shadowRoot", lambda e: e.shadow if e.shadow is not None and e.shadow.get("mode") == "open" else None)


@Element.m("animate")
def _animate(e, *a):
    o = obj("finished", resolved(), "onfinish", None, "playState", "finished")
    for k in ("cancel", "play", "pause", "finish", "reverse", "addEventListener", "removeEventListener"):
        o.define(k, f0())
    return o


Element.m("requestFullscreen")(lambda e, *a: resolved())


# attributes that are also properties (el.title, el.hidden, el.href...)
def reflect(spec, names, kind="str"):
    for n in names:
        attr = n.lower()
        if kind == "bool":
            spec.acc(n, lambda e, attr=attr: attr in e.attrs,
                     lambda e, v, attr=attr: set_attr(e, attr, "") if truthy(v) else remove_attr(e, attr))
        elif kind == "url":
            spec.acc(n, lambda e, attr=attr: S.w.resolve(e.attrs[attr]) if attr in e.attrs else "",
                     lambda e, v, attr=attr: set_attr(e, attr, s(v)))
        else:
            spec.acc(n, lambda e, attr=attr: e.attrs.get(attr, ""), lambda e, v, attr=attr: set_attr(e, attr, s(v)))


HTMLElement = cls("HTMLElement", "Element", _el_ctor("HTMLElement"))
reflect(HTMLElement, ("title", "lang", "dir", "accessKey", "role", "translate", "autocapitalize", "nonce"))
reflect(HTMLElement, ("hidden", "inert", "draggable", "spellcheck"), "bool")


def _num_attr(e, name, default):
    v = e.attrs.get(name)
    if v is None:
        return default
    n = rt.str_to_num(v)
    return default if n != n else n


HTMLElement.acc("tabIndex", lambda e: _num_attr(e, "tabindex", -1), lambda e, v: set_attr(e, "tabindex", s(v)))
HTMLElement.acc("contentEditable", lambda e: e.attrs.get("contenteditable", "inherit"),
                lambda e, v: set_attr(e, "contenteditable", s(v)))
HTMLElement.acc("isContentEditable", lambda e: e.attrs.get("contenteditable") == "true")


def _url_part(part):
    def g(e):
        from browser.dom import web
        href = e.attrs.get("href")
        u = web.url_parts(S.w.resolve(href) if href is not None else S.w.href())
        if u is None:
            return ""
        if part == "host":
            return u["hostname"] + (":" + u["port"] if u["port"] else "")
        if part == "origin":
            return u["protocol"] + "//" + u["hostname"] + (":" + u["port"] if u["port"] else "")
        return u[part]
    return g


HTMLAnchorElement = cls("HTMLAnchorElement", "HTMLElement")
reflect(HTMLAnchorElement, ("href",), "url")
reflect(HTMLAnchorElement, ("target", "rel", "download", "type", "hreflang", "ping", "referrerPolicy"))
for _p in ("pathname", "hostname", "host", "protocol", "search", "hash", "origin", "port"):
    HTMLAnchorElement.acc(_p, _url_part(_p))
HTMLAnchorElement.m("toString")(lambda e, *a: S.w.resolve(e.attrs["href"]) if "href" in e.attrs else "")
HTMLAnchorElement.acc("text", text_of, set_text)
HTMLAreaElement = cls("HTMLAreaElement", "HTMLAnchorElement")

HTMLImageElement = cls("HTMLImageElement", "HTMLElement")
HTMLImageElement.acc("complete", lambda e: True)
HTMLImageElement.acc("naturalWidth", lambda e: _num_attr(e, "width", 0))
HTMLImageElement.acc("naturalHeight", lambda e: _num_attr(e, "height", 0))
HTMLImageElement.acc("width", lambda e: _num_attr(e, "width", 0), lambda e, v: set_attr(e, "width", s(v)))
HTMLImageElement.acc("height", lambda e: _num_attr(e, "height", 0), lambda e, v: set_attr(e, "height", s(v)))
reflect(HTMLImageElement, ("src",), "url")
HTMLImageElement.acc("currentSrc", lambda e: S.w.resolve(e.attrs["src"]) if "src" in e.attrs else "")
reflect(HTMLImageElement, ("alt", "srcset", "sizes", "loading", "decoding", "crossOrigin", "useMap"))
HTMLImageElement.m("decode")(lambda e, *a: resolved())

HTMLScriptElement = cls("HTMLScriptElement", "HTMLElement")
HTMLScriptElement.acc("text", text_of, set_text)
reflect(HTMLScriptElement, ("src",), "url")
reflect(HTMLScriptElement, ("type", "charset", "crossOrigin", "integrity", "nonce", "referrerPolicy"))
reflect(HTMLScriptElement, ("async", "defer", "noModule"), "bool")
HTMLScriptElement.m("supports", 1, static=True)(lambda this, t=UNDEF, *a: s(t) == "classic")

HTMLLinkElement = cls("HTMLLinkElement", "HTMLElement")
HTMLLinkElement.acc("sheet", lambda e: None)
reflect(HTMLLinkElement, ("href",), "url")
reflect(HTMLLinkElement, ("rel", "type", "media", "as", "crossOrigin", "hreflang", "integrity"))
HTMLLinkElement.acc("relList", lambda e: Tokens(S.w.protos["DOMTokenList"], e, "rel"))


def _sheet(e):
    o = obj("cssRules", JSArray([]), "rules", JSArray([]))
    o.define("insertRule", f0(0))
    o.define("deleteRule", f0())
    o.define("addRule", f0(-1))
    return o


HTMLStyleElement = cls("HTMLStyleElement", "HTMLElement")
HTMLStyleElement.acc("sheet", _sheet)
reflect(HTMLStyleElement, ("media", "type"))
HTMLIFrameElement = cls("HTMLIFrameElement", "HTMLElement")
HTMLIFrameElement.acc("contentWindow", lambda e: None)
HTMLIFrameElement.acc("contentDocument", lambda e: None)
reflect(HTMLIFrameElement, ("src",), "url")
reflect(HTMLIFrameElement, ("name", "width", "height", "allow", "loading", "srcdoc"))

HTMLTemplateElement = cls("HTMLTemplateElement", "HTMLElement")


def _content(e):
    if e.content is None:
        e.content = fragment()
    return e.content


HTMLTemplateElement.acc("content", _content)
HTMLTemplateElement.acc("innerHTML", lambda e: html_of(_content(e)), lambda e, v: set_html(_content(e), v))

FORM_FIELDS = ("input", "select", "textarea", "button", "fieldset", "output", "object")


def form_elements(f):
    return [e for e in select.descendants(f) if e.tag in FORM_FIELDS and e.tag != "fieldset"]


HTMLFormElement = cls("HTMLFormElement", "HTMLElement")
HTMLFormElement.acc("elements", lambda f: JSArray(form_elements(f), S.w.protos["HTMLCollection"]))
HTMLFormElement.acc("length", lambda f: len(form_elements(f)))
reflect(HTMLFormElement, ("action",), "url")
reflect(HTMLFormElement, ("method", "target", "enctype", "name", "acceptCharset", "autocomplete"))
reflect(HTMLFormElement, ("noValidate",), "bool")


@HTMLFormElement.m("submit")
def _submit(f, *a):
    S.w.host.submit(f)
    return UNDEF


@HTMLFormElement.m("requestSubmit", 1)
def _rsubmit(f, btn=UNDEF, *a):
    ev = make_event("SubmitEvent", "submit", obj("bubbles", True, "cancelable", True,
                                                 "submitter", None if btn is UNDEF else btn))
    if dispatch(f, ev):
        _submit(f)
    return UNDEF


@HTMLFormElement.m("reset")
def _reset(f, *a):
    for e in form_elements(f):
        if e.val is not None or e.chk is not None:
            e.val = None
            e.chk = None
            touch()
    return UNDEF


HTMLFormElement.m("checkValidity")(lambda f, *a: True)
HTMLFormElement.m("reportValidity")(lambda f, *a: True)


def _input_value(e):
    if e.val is not None:
        return e.val
    v = e.attrs.get("value")
    if v is not None:
        return v
    t = e.attrs.get("type", "").lower()
    return "on" if t in ("checkbox", "radio") else ""


def _set_value(e, v):
    e.val = "" if v is None else s(v)
    touch()


def _set_checked(e, v):
    e.chk = truthy(v)
    if e.chk and e.attrs.get("type", "").lower() == "radio":
        name = e.attrs.get("name")
        f = e.parent
        while f is not None and f.tag != "form":
            f = f.parent
        root = f if f is not None else S.w.doc
        if name:
            for o in select.descendants(root):
                if o is not e and o.tag == "input" and o.attrs.get("name") == name and \
                        o.attrs.get("type", "").lower() == "radio":
                    o.chk = False
    touch()


def _form_of(e):
    n = e.parent
    while n is not None:
        if n.tag == "form":
            return n
        n = n.parent
    return None


def _validity(e):
    return obj("valid", True, "valueMissing", False, "typeMismatch", False, "patternMismatch", False,
               "tooLong", False, "tooShort", False, "rangeUnderflow", False, "rangeOverflow", False,
               "stepMismatch", False, "badInput", False, "customError", False)


HTMLInputElement = cls("HTMLInputElement", "HTMLElement")
HTMLInputElement.acc("value", _input_value, _set_value)
HTMLInputElement.acc("defaultValue", lambda e: e.attrs.get("value", ""), lambda e, v: set_attr(e, "value", s(v)))
HTMLInputElement.acc("checked", is_checked, _set_checked)
HTMLInputElement.acc("defaultChecked", lambda e: "checked" in e.attrs,
                     lambda e, v: set_attr(e, "checked", "") if truthy(v) else remove_attr(e, "checked"))
HTMLInputElement.acc("type", lambda e: e.attrs.get("type", "text").lower() or "text",
                     lambda e, v: set_attr(e, "type", s(v)))
HTMLInputElement.acc("form", _form_of)
HTMLInputElement.acc("valueAsNumber", lambda e: rt.str_to_num(_input_value(e)) if _input_value(e) else rt.NAN,
                     lambda e, v: _set_value(e, rt.to_str(v)))
HTMLInputElement.acc("files", lambda e: JSArray([]))
HTMLInputElement.acc("validity", _validity)
HTMLInputElement.acc("validationMessage", lambda e: "")
HTMLInputElement.acc("willValidate", lambda e: True)
HTMLInputElement.acc("labels", lambda e: nodelist([]))
HTMLInputElement.acc("selectionStart", lambda e: len(_input_value(e)), lambda e, v: None)
HTMLInputElement.acc("selectionEnd", lambda e: len(_input_value(e)), lambda e, v: None)
HTMLInputElement.acc("indeterminate", lambda e: False, lambda e, v: None)
for _k in ("select", "setSelectionRange", "setRangeText", "setCustomValidity", "showPicker", "stepUp", "stepDown"):
    HTMLInputElement.m(_k)(lambda e, *a: UNDEF)
HTMLInputElement.m("checkValidity")(lambda e, *a: True)
HTMLInputElement.m("reportValidity")(lambda e, *a: True)
reflect(HTMLInputElement, ("name", "placeholder", "autocomplete", "min", "max", "step", "pattern", "accept",
                           "inputMode", "size", "maxLength", "minLength", "list", "enterKeyHint"))
reflect(HTMLInputElement, ("disabled", "readOnly", "required", "multiple", "autofocus"), "bool")

HTMLTextAreaElement = cls("HTMLTextAreaElement", "HTMLInputElement")
HTMLTextAreaElement.acc("value", lambda e: e.val if e.val is not None else text_of(e), _set_value)
HTMLTextAreaElement.acc("defaultValue", text_of, set_text)
HTMLTextAreaElement.acc("type", lambda e: "textarea")
reflect(HTMLTextAreaElement, ("rows", "cols", "wrap"))

HTMLButtonElement = cls("HTMLButtonElement", "HTMLElement")
HTMLButtonElement.acc("type", lambda e: e.attrs.get("type", "submit").lower() or "submit",
                      lambda e, v: set_attr(e, "type", s(v)))
HTMLButtonElement.acc("form", _form_of)
HTMLButtonElement.acc("value", lambda e: e.attrs.get("value", ""), lambda e, v: set_attr(e, "value", s(v)))
HTMLButtonElement.acc("labels", lambda e: nodelist([]))
reflect(HTMLButtonElement, ("name", "formAction", "formMethod"))
reflect(HTMLButtonElement, ("disabled", "autofocus"), "bool")
HTMLButtonElement.m("checkValidity")(lambda e, *a: True)
HTMLButtonElement.m("setCustomValidity")(lambda e, *a: UNDEF)


def _options(e):
    return [o for o in select.descendants(e) if o.tag == "option"]


def _sel_index(e):
    opts = _options(e)
    for i in range(len(opts)):
        if is_selected(opts[i]):
            return i
    return 0 if opts else -1


def _set_sel_index(e, v):
    i = rt.to_int(v)
    opts = _options(e)
    for k in range(len(opts)):
        _set_selected(opts[k], k == i)


def _sel_value(e):
    opts = _options(e)
    i = _sel_index(e)
    return _option_value(opts[i]) if i >= 0 else ""


def _set_sel_value(e, v):
    v = s(v)
    for o in _options(e):
        _set_selected(o, _option_value(o) == v)


HTMLSelectElement = cls("HTMLSelectElement", "HTMLElement")
HTMLSelectElement.acc("options", lambda e: JSArray(_options(e), S.w.protos["HTMLCollection"]))
HTMLSelectElement.acc("selectedOptions",
                      lambda e: JSArray([o for o in _options(e) if is_selected(o)], S.w.protos["HTMLCollection"]))
HTMLSelectElement.acc("selectedIndex", _sel_index, _set_sel_index)
HTMLSelectElement.acc("value", _sel_value, _set_sel_value)
HTMLSelectElement.acc("type", lambda e: "select-multiple" if "multiple" in e.attrs else "select-one")
HTMLSelectElement.acc("length", lambda e: len(_options(e)))
HTMLSelectElement.acc("form", _form_of)
reflect(HTMLSelectElement, ("name",))
reflect(HTMLSelectElement, ("disabled", "multiple", "required", "autofocus"), "bool")


@HTMLSelectElement.m("add", 2)
def _sel_add(e, o=UNDEF, before=UNDEF, *a):
    need_node(o, "add")
    insert(e, o, before if type(before) is DNode else None)
    return UNDEF


@HTMLSelectElement.m("item", 1)
def _sel_item(e, i=UNDEF, *a):
    opts = _options(e)
    i = rt.to_int(i)
    return opts[int(i)] if 0 <= i < len(opts) else None


HTMLSelectElement.m("checkValidity")(lambda e, *a: True)


def _option_value(o):
    v = o.attrs.get("value")
    return v if v is not None else " ".join(text_of(o).split())


def _set_selected(o, v):
    o.sel = truthy(v)
    if o.sel:
        set_attr(o, "selected", "")
    else:
        remove_attr(o, "selected")


HTMLOptionElement = cls("HTMLOptionElement", "HTMLElement")
HTMLOptionElement.acc("value", _option_value, lambda e, v: set_attr(e, "value", s(v)))
HTMLOptionElement.acc("text", text_of, set_text)
HTMLOptionElement.acc("selected", is_selected, _set_selected)
HTMLOptionElement.acc("defaultSelected", lambda e: "selected" in e.attrs)
HTMLOptionElement.acc("index", lambda e: _index(_options(e.parent), e) if e.parent is not None else 0)
reflect(HTMLOptionElement, ("label",))
reflect(HTMLOptionElement, ("disabled",), "bool")

HTMLLabelElement = cls("HTMLLabelElement", "HTMLElement")
HTMLLabelElement.acc("htmlFor", lambda e: e.attrs.get("for", ""), lambda e, v: set_attr(e, "for", s(v)))


def _control(e):
    f = e.attrs.get("for")
    if f:
        return _gid(S.w.doc, f)
    for d in select.descendants(e):
        if d.tag in ("input", "select", "textarea", "button"):
            return d
    return None


HTMLLabelElement.acc("control", _control)
HTMLDetailsElement = cls("HTMLDetailsElement", "HTMLElement")
reflect(HTMLDetailsElement, ("open",), "bool")
HTMLDialogElement = cls("HTMLDialogElement", "HTMLElement")
reflect(HTMLDialogElement, ("open",), "bool")


@HTMLDialogElement.m("show")
def _show(e, *a):
    set_attr(e, "open", "")
    return UNDEF


HTMLDialogElement.m("showModal")(_show)


@HTMLDialogElement.m("close", 1)
def _dclose(e, v=UNDEF, *a):
    remove_attr(e, "open")
    e.put("returnValue", "" if v is UNDEF else s(v))
    dispatch(e, make_event("Event", "close"))
    return UNDEF


HTMLMediaElement = cls("HTMLMediaElement", "HTMLElement")
HTMLMediaElement.m("play")(lambda e, *a: resolved())
for _k in ("pause", "load", "fastSeek"):
    HTMLMediaElement.m(_k)(lambda e, *a: UNDEF)
HTMLMediaElement.m("canPlayType", 1)(lambda e, *a: "")
HTMLMediaElement.acc("paused", lambda e: True)
HTMLMediaElement.acc("ended", lambda e: False)
HTMLMediaElement.acc("duration", lambda e: rt.NAN)
HTMLMediaElement.acc("readyState", lambda e: 0)
HTMLMediaElement.acc("currentTime", lambda e: 0, lambda e, v: None)
HTMLMediaElement.acc("volume", lambda e: 1, lambda e, v: None)
reflect(HTMLMediaElement, ("src",), "url")
reflect(HTMLMediaElement, ("poster", "preload", "crossOrigin"))
reflect(HTMLMediaElement, ("autoplay", "controls", "loop", "muted", "playsInline"), "bool")
HTMLVideoElement = cls("HTMLVideoElement", "HTMLMediaElement")
HTMLAudioElement = cls("HTMLAudioElement", "HTMLMediaElement")

HTMLCanvasElement = cls("HTMLCanvasElement", "HTMLElement")
HTMLCanvasElement.m("getContext", 1)(lambda e, *a: None)         # no canvas drawing (yet)
HTMLCanvasElement.m("toDataURL")(lambda e, *a: "data:,")
HTMLCanvasElement.m("toBlob")(lambda e, *a: UNDEF)
HTMLCanvasElement.acc("width", lambda e: _num_attr(e, "width", 300), lambda e, v: set_attr(e, "width", s(v)))
HTMLCanvasElement.acc("height", lambda e: _num_attr(e, "height", 150), lambda e, v: set_attr(e, "height", s(v)))
HTMLMetaElement = cls("HTMLMetaElement", "HTMLElement")
reflect(HTMLMetaElement, ("name", "content", "httpEquiv", "charset", "media"))
HTMLTableElement = cls("HTMLTableElement", "HTMLElement")
HTMLTableElement.acc("rows", lambda e: JSArray([x for x in select.descendants(e) if x.tag == "tr"],
                                               S.w.protos["HTMLCollection"]))
HTMLTableElement.acc("tBodies", lambda e: JSArray([x for x in e.kids if x.tag == "tbody"],
                                                  S.w.protos["HTMLCollection"]))
HTMLTableRowElement = cls("HTMLTableRowElement", "HTMLElement")
HTMLTableRowElement.acc("cells", lambda e: JSArray([x for x in e.kids if x.tag in ("td", "th")],
                                                   S.w.protos["HTMLCollection"]))
SVGElement = cls("SVGElement", "Element")
SVGElement.acc("ownerSVGElement", lambda e: _closest(e.parent, "svg") if e.parent is not None and
               e.parent.nt == 1 else None)
from browser.dom.core import SPECS as _SPECS
for _t, _n in SIMPLE:
    if _n != "Element" and ("HTML%sElement" % _n) not in _SPECS:
        cls("HTML%sElement" % _n, "HTMLElement")

ELEMENT_CLASSES = sorted(set(CLASSES.values())) + ["HTMLElement", "Element", "SVGElement", "HTMLAreaElement",
                                                   "HTMLMediaElement"]


# ---- the document ----

def new_document():
    d = new_node("Document", 9)
    d.name = "#document"
    for k, v in (("readyState", "loading"), ("activeElement", None), ("currentScript", None),
                 ("visibilityState", "visible"), ("hidden", False), ("characterSet", "UTF-8"),
                 ("charset", "UTF-8"), ("inputEncoding", "UTF-8"), ("compatMode", "CSS1Compat"),
                 ("contentType", "text/html"), ("designMode", "off"), ("dir", ""),
                 ("lastModified", ""), ("prerendering", False), ("fullscreenElement", None),
                 ("pointerLockElement", None), ("pictureInPictureElement", None), ("onreadystatechange", None)):
        d.define(k, v)
    fonts = obj("ready", resolved(), "status", "loaded", "size", 0)
    for k, v in (("load", lambda F, t, *a: resolved(JSArray([]))), ("check", lambda F, t, *a: True),
                 ("add", lambda F, t, *a: UNDEF), ("delete", lambda F, t, *a: False),
                 ("forEach", lambda F, t, *a: UNDEF), ("addEventListener", lambda F, t, *a: UNDEF),
                 ("removeEventListener", lambda F, t, *a: UNDEF)):
        fonts.define(k, fn(v, k))
    d.define("fonts", fonts)
    impl = obj()
    impl.define("createHTMLDocument", fn(_create_html_document, "createHTMLDocument", 1))
    impl.define("hasFeature", f0(True))
    d.define("implementation", impl)
    return d


def _create_html_document(F, this, title=UNDEF, *a):
    d = new_document()
    html = make_element("html")
    head = make_element("head")
    body = make_element("body")
    insert(html, head, None, False)
    insert(html, body, None, False)
    insert(d, html, None, False)
    if title is not UNDEF:
        t = make_element("title")
        insert(t, text_node(s(title)), None, False)
        insert(head, t, None, False)
    return d


def _doc_ctor(F, this, *a):
    d = new_document()
    d.proto = new_this("Document")
    return d


Document = cls("Document", "Node", _doc_ctor)


def doc_element(d):
    for c in d.kids:
        if c.nt == 1:
            return c
    return None


def _child(d, tag):
    h = doc_element(d)
    if h is None:
        return None
    for c in h.kids:
        if c.tag == tag:
            return c
    return None


def _title(d):
    r = select.qsa(d, "title", True)
    return " ".join(text_of(r[0]).split()) if r else ""


def _set_title(d, v):
    r = select.qsa(d, "title", True)
    if r:
        t = r[0]
    else:
        t = make_element("title")
        head = _child(d, "head")
        if head is not None:
            insert(head, t, None)
    set_text(t, s(v))


Document.acc("documentElement", doc_element)
Document.acc("head", lambda d: _child(d, "head"))
Document.acc("body", lambda d: _child(d, "body"))
Document.acc("title", _title, _set_title)
Document.acc("cookie", lambda d: S.w.host.cookie_get() or "", lambda d, v: S.w.host.cookie_set(s(v)))
Document.acc("URL", lambda d: S.w.href())
Document.acc("documentURI", lambda d: S.w.href())
Document.acc("referrer", lambda d: "")
Document.acc("domain", lambda d: S.w.loc.get("hostname"), lambda d, v: None)
Document.acc("defaultView", lambda d: S.w.g)
Document.acc("location", lambda d: S.w.loc, lambda d, v: S.w.loc.put("href", v))
Document.acc("forms", lambda d: _gtn(d, "form"))
Document.acc("images", lambda d: _gtn(d, "img"))
Document.acc("scripts", lambda d: _gtn(d, "script"))
Document.acc("links", lambda d: JSArray([e for e in select.descendants(d) if e.tag in ("a", "area") and
                                         "href" in e.attrs], S.w.protos["HTMLCollection"]))
Document.acc("embeds", lambda d: _gtn(d, "embed"))
Document.acc("plugins", lambda d: _gtn(d, "embed"))
Document.acc("scrollingElement", doc_element)
Document.acc("styleSheets", lambda d: JSArray([]))
Document.acc("adoptedStyleSheets", lambda d: JSArray([]), lambda d, v: None)
Document.acc("doctype", lambda d: None)
Document.acc("timeline", lambda d: obj("currentTime", 0))


@Document.m("createElement", 1)
def _ce(d, t=UNDEF, *a):
    return make_element(s(t))


@Document.m("createElementNS", 2)
def _cens(d, ns=UNDEF, t=UNDEF, *a):
    return make_element(s(t), None if ns is UNDEF or ns is None else s(ns))


Document.m("createTextNode", 1)(lambda d, t=UNDEF, *a: text_node(s(t)))
Document.m("createComment", 1)(lambda d, t=UNDEF, *a: comment_node(s(t)))
Document.m("createDocumentFragment")(lambda d, *a: fragment())


@Document.m("createAttribute", 1)
def _cattr(d, n=UNDEF, *a):
    return obj("name", s(n).lower(), "value", "")


_EVENT_KINDS = {"customevent": "CustomEvent", "mouseevent": "MouseEvent", "mouseevents": "MouseEvent",
                "keyboardevent": "KeyboardEvent", "uievent": "UIEvent", "uievents": "UIEvent",
                "focusevent": "FocusEvent", "messageevent": "MessageEvent", "inputevent": "InputEvent"}


@Document.m("createEvent", 1)
def _cev(d, kind=UNDEF, *a):
    return make_event(_EVENT_KINDS.get(s(kind).lower(), "Event"), "")


def _range_fragment(F, this, html=UNDEF, *a):
    f = fragment()
    for k in parse_html(s(html)):
        insert(f, k, None, False)
    return f


@Document.m("createRange")
def _crange(d, *a):
    r = obj("collapsed", True, "startOffset", 0, "endOffset", 0, "startContainer", d, "endContainer", d,
            "commonAncestorContainer", d)
    for k in ("setStart", "setEnd", "setStartBefore", "setStartAfter", "setEndBefore", "setEndAfter",
              "selectNode", "selectNodeContents", "collapse", "detach", "insertNode", "deleteContents",
              "surroundContents"):
        r.define(k, f0())
    r.define("getBoundingClientRect", fn(lambda F, t, *a: _dom_rect(0, 0, 0, 0), "getBoundingClientRect"))
    r.define("getClientRects", fn(lambda F, t, *a: JSArray([]), "getClientRects"))
    r.define("createContextualFragment", fn(_range_fragment, "createContextualFragment", 1))
    r.define("cloneRange", fn(lambda F, t, *a: _crange(d), "cloneRange"))
    r.define("toString", f0(""))
    return r


def _walker(d, root=UNDEF, what=UNDEF, filt=UNDEF, *a):
    need_node(root, "createTreeWalker")
    show = 0xFFFFFFFF if what is UNDEF else int(rt.to_num(what)) & 0xFFFFFFFF
    nodes = []
    for n in all_nodes(root, [])[1:]:
        if show == 0xFFFFFFFF or ((show & 1) and n.nt == 1) or ((show & 4) and n.nt == 3) or \
                ((show & 128) and n.nt == 8):
            if isinstance(filt, JSObject):
                f = filt if isinstance(filt, JSFunction) else filt.get("acceptNode")
                if isinstance(f, JSFunction):
                    r = rt.call(f, filt, n)
                    if r != 1:
                        continue
            nodes.append(n)
    pos = [-1]
    wk = obj("root", root, "currentNode", root, "whatToShow", show, "filter", None if filt is UNDEF else filt)

    def step(F, this, d1=1):
        i = pos[0] + d1
        if 0 <= i < len(nodes):
            pos[0] = i
            wk.put("currentNode", nodes[i])
            return nodes[i]
        return None
    wk.define("nextNode", fn(lambda F, t, *a: step(F, t, 1), "nextNode"))
    wk.define("previousNode", fn(lambda F, t, *a: step(F, t, -1), "previousNode"))
    wk.define("firstChild", fn(lambda F, t, *a: step(F, t, 1), "firstChild"))
    wk.define("parentNode", fn(lambda F, t, *a: None, "parentNode"))
    wk.define("nextSibling", fn(lambda F, t, *a: step(F, t, 1), "nextSibling"))
    wk.define("detach", f0())
    return wk


Document.m("createTreeWalker", 3)(_walker)
Document.m("createNodeIterator", 3)(_walker)
Document.m("importNode", 2)(lambda d, n=UNDEF, deep=UNDEF, *a: clone(need_node(n, "importNode"), truthy(deep)))


@Document.m("adoptNode", 1)
def _adopt(d, n=UNDEF, *a):
    need_node(n, "adoptNode")
    if n.parent is not None:
        remove(n.parent, n)
    return n


Document.m("hasFocus")(lambda d, *a: True)
Document.m("getSelection")(lambda d, *a: S.w.selection())
Document.m("execCommand")(lambda d, *a: False)
Document.m("queryCommandSupported")(lambda d, *a: False)
Document.m("elementFromPoint", 2)(lambda d, *a: _child(d, "body"))
Document.m("elementsFromPoint", 2)(lambda d, *a: JSArray([x for x in (_child(d, "body"),) if x is not None]))
Document.m("open")(lambda d, *a: d)
Document.m("close")(lambda d, *a: UNDEF)
Document.m("exitFullscreen")(lambda d, *a: resolved())


@Document.m("getElementsByName", 1)
def _gebn(d, n=UNDEF, *a):
    n = s(n)
    return nodelist([e for e in select.descendants(d) if e.attrs.get("name") == n])


@Document.m("write")
def _write(d, *parts):
    S.w.host.document_write("".join(s(p) for p in parts))
    return UNDEF


@Document.m("writeln")
def _writeln(d, *parts):
    return _write(d, *(parts + ("\n",)))


@Document.m("startViewTransition", 1)
def _svt(d, f=UNDEF, *a):
    if isinstance(f, JSFunction):
        guarded(f, UNDEF)
    return obj("finished", resolved(), "ready", resolved(), "updateCallbackDone", resolved(),
               "skipTransition", f0())
