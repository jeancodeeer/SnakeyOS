# More of Node's built-in modules, as native objects: os, crypto, url,
# querystring, child_process (refused cleanly), stream, http/https (over the
# browser's fetch), fetch(), and small or stand-in versions of the rest
# (assert, string_decoder, readline, vm, v8, worker_threads, net, zlib...),
# so that requiring them works and using what SnakeyOS cannot do fails with
# a clear error instead of a crash.
from js import rt
from js.rt import UNDEF, MISSING, JSObject, JSArray, JSFunction, Slot, R, OBJECT_PROTO
from js.interp import native_fn
from electron import jsobj as J
from electron.jsobj import s, hidden, method, func
from electron import node as N
from electron import builtins as B
from electron.builtins import opt, ee_emit, ee_on, new_emitter, sym


def register(env):
    m = env.makers
    m.update({"os": make_os, "crypto": make_crypto, "url": make_url, "querystring": make_querystring,
              "child_process": make_child_process, "stream": make_stream,
              "stream/promises": lambda e: make_stream(e).get("promises"),
              "http": lambda e: make_http(e, "http"), "https": lambda e: make_http(e, "https"),
              "_fetch": make_fetch, "perf_hooks": make_perf, "assert": make_assert,
              "assert/strict": make_assert, "string_decoder": make_string_decoder, "readline": make_readline,
              "readline/promises": make_readline, "worker_threads": make_workers, "vm": make_vm, "v8": make_v8,
              "async_hooks": make_async_hooks, "tty": make_tty, "zlib": make_zlib, "net": make_net,
              "tls": make_net, "dns": make_dns, "dns/promises": lambda e: make_dns(e).get("promises"),
              "dgram": make_dgram, "constants": lambda e: B._constants(), "sys": lambda e: e.builtin("util"),
              "diagnostics_channel": make_diag, "inspector": make_inspector, "cluster": make_cluster,
              "http2": make_http2, "punycode": make_punycode, "trace_events": make_trace,
              "wasi": lambda e: J.module({"WASI": _refuse_ctor("WASI")})})


def _refuse(what):
    def f(*a):
        J.throw("Error", "%s no esta disponible en SnakeyOS" % what, code="ERR_NOT_SUPPORTED")
    return f


def _refuse_ctor(name):
    return J.klass(name, lambda this, *a: _refuse(name)())[0]


def _later(env, f):
    env.add_timer(J.func(lambda *a: (f(), UNDEF)[1]), 0, (), False)


# ---- random and hashes ----

def random_bytes(n):
    try:
        import os
        return os.urandom(n)
    except (AttributeError, NotImplementedError, OSError, ImportError):
        pass
    try:
        import crypto
        return crypto.random_bytes(n)
    except ImportError:
        import random
        return bytes(random.getrandbits(8) for _ in range(n))


ALGS = {"sha256": "sha256", "sha-256": "sha256", "sha1": "sha1", "sha-1": "sha1", "md5": "md5",
        "sha512": "sha512", "sha-512": "sha512", "sha384": "sha384", "sha-384": "sha384"}
BLOCK = {"sha256": 64, "sha1": 64, "md5": 64, "sha512": 128, "sha384": 128}


def digest(name, data):
    alg = ALGS.get(s(name).lower())
    if alg is not None:
        try:
            import hashlib
            h = getattr(hashlib, alg, None)
            if h is not None:
                return h(data).digest()
        except ImportError:
            pass
        try:
            import crypto
            if alg in crypto.HASHES:
                return crypto.digest(alg, data)
        except ImportError:
            pass
    J.throw("Error", "Digest method not supported: %s" % s(name), code="ERR_CRYPTO_INVALID_DIGEST")


def hmac(name, key, data):
    alg = ALGS.get(s(name).lower(), s(name))
    block = BLOCK.get(alg, 64)
    if len(key) > block:
        key = digest(alg, key)
    key = key + bytes(block - len(key))
    inner = digest(alg, bytes(k ^ 0x36 for k in key) + data)
    return digest(alg, bytes(k ^ 0x5C for k in key) + inner)


def _bytes_arg(v, enc=UNDEF):
    b = J.bytes_of(v)
    if b is not None:
        return b
    return B.encode(s(v), "utf8" if enc is UNDEF else s(enc))


def make_crypto(env):
    def new_hasher(name, key=None):
        digest(name, b"")                           # an unknown algorithm fails now, as in Node
        h = J.new()
        h.x = [bytearray(), False]

        def update(this, d=UNDEF, enc=UNDEF, *a):
            this.x[0] += _bytes_arg(d, enc)
            return this

        def dig(this, enc=UNDEF, *a):
            data = bytes(this.x[0])
            out = hmac(name, key, data) if key is not None else digest(name, data)
            return B.to_buffer(env, out) if enc is UNDEF else B.decode(out, s(enc))

        def copy(this, *a):
            c = new_hasher(name, key)
            c.x[0] += this.x[0]
            return c
        J.methods(h, {"update": update, "digest": dig, "copy": copy})
        return h

    def rand_bytes(n=UNDEF, cb=UNDEF, *a):
        b = B.to_buffer(env, random_bytes(int(rt.to_int(n))))
        if isinstance(cb, JSFunction):
            _later(env, lambda: env.guard(cb, UNDEF, None, b))
            return UNDEF
        return b

    def uuid(*a):
        b = bytearray(random_bytes(16))
        b[6] = (b[6] & 0x0F) | 0x40
        b[8] = (b[8] & 0x3F) | 0x80
        h = "".join("%02x" % x for x in b)
        return "%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:])

    def fill(arr=UNDEF, *a):
        if J.bytes_of(arr) is None:
            J.throw("TypeError", "The data argument must be an instance of TypedArray")
        n = arr.length * arr.size
        data = random_bytes(n)
        for i in range(n):
            arr.buf.x[arr.off * 1 + i] = data[i]
        return arr

    def rand_int(a=UNDEF, b=UNDEF, cb=UNDEF, *x):
        if b is UNDEF or isinstance(b, JSFunction):
            lo, hi, cb = 0, int(rt.to_int(a)), b
        else:
            lo, hi = int(rt.to_int(a)), int(rt.to_int(b))
        span = max(1, hi - lo)
        v = lo + int.from_bytes(random_bytes(6), "big") % span
        if isinstance(cb, JSFunction):
            _later(env, lambda: env.guard(cb, UNDEF, None, v))
            return UNDEF
        return v

    def subtle_digest(alg=UNDEF, data=UNDEF, *a):
        name = s(alg.get("name")) if isinstance(alg, JSObject) else s(alg)
        try:
            from js import builtins2
            return J.resolved(builtins2.new_buffer(bytearray(digest(name, _bytes_arg(data)))))
        except rt.JSThrow as e:
            return J.rejected(e.value)
    subtle = J.module({"digest": subtle_digest})
    for name in ("encrypt", "decrypt", "sign", "verify", "generateKey", "importKey", "exportKey", "deriveKey",
                 "deriveBits", "wrapKey", "unwrapKey"):
        subtle.define(name, func(lambda *a, n=name: J.rejected(J.error("Error", "crypto.subtle.%s no esta "
                                                                        "disponible en SnakeyOS" % n)), name))
    webcrypto = J.module({"getRandomValues": fill, "randomUUID": uuid, "subtle": subtle})

    def timing_safe(a=UNDEF, b=UNDEF, *x):
        a, b = J.bytes_of(a) or b"", J.bytes_of(b) or b""
        if len(a) != len(b):
            J.throw("RangeError", "Input buffers must have the same byte length")
        return a == b

    def pbkdf2_sync(pw=UNDEF, salt=UNDEF, it=UNDEF, keylen=UNDEF, alg=UNDEF, *a):
        p, sa = _bytes_arg(pw), _bytes_arg(salt)
        n, kl, name = int(rt.to_int(it)), int(rt.to_int(keylen)), s(alg) if alg is not UNDEF else "sha1"
        out = b""
        block = 1
        while len(out) < kl:
            u = hmac(name, p, sa + block.to_bytes(4, "big"))
            t = bytearray(u)
            for _ in range(n - 1):
                u = hmac(name, p, u)
                for i in range(len(t)):
                    t[i] ^= u[i]
            out += bytes(t)
            block += 1
        return B.to_buffer(env, out[:kl])

    return J.module({
        "createHash": lambda alg=UNDEF, *a: new_hasher(s(alg)),
        "createHmac": lambda alg=UNDEF, key=UNDEF, *a: new_hasher(s(alg), _bytes_arg(key)),
        "hash": lambda alg=UNDEF, d=UNDEF, enc=UNDEF, *a: B.decode(digest(s(alg), _bytes_arg(d)),
                                                                     "hex" if enc is UNDEF else s(enc)),
        "randomBytes": rand_bytes, "pseudoRandomBytes": rand_bytes, "randomUUID": uuid,
        "getRandomValues": fill, "randomFillSync": fill, "randomInt": rand_int,
        "randomFill": lambda arr=UNDEF, *a: (fill(arr), [env.guard(x, UNDEF, None, arr) for x in a
                                                          if isinstance(x, JSFunction)], UNDEF)[2],
        "timingSafeEqual": timing_safe, "pbkdf2Sync": pbkdf2_sync,
        "getHashes": lambda *a: J.to_js(["md5", "sha1", "sha256", "sha384", "sha512"]),
        "getCiphers": lambda *a: JSArray([]), "getCurves": lambda *a: JSArray([]),
        "createCipheriv": _refuse("crypto.createCipheriv"), "createDecipheriv": _refuse("crypto.createDecipheriv"),
        "createSign": _refuse("crypto.createSign"), "createVerify": _refuse("crypto.createVerify"),
        "generateKeyPairSync": _refuse("crypto.generateKeyPairSync"),
        "createPublicKey": _refuse("crypto.createPublicKey"), "createPrivateKey": _refuse("crypto.createPrivateKey"),
        "scryptSync": _refuse("crypto.scryptSync"),
        "webcrypto": webcrypto, "subtle": subtle, "constants": J.obj(),
    })


# ---- os ----

def make_os(env):
    home = env.info.get("home", N.ROOT)

    def mem():
        try:
            import gc
            return gc.mem_alloc() + gc.mem_free(), gc.mem_free()
        except (ImportError, AttributeError):
            return 256 << 20, 128 << 20

    def cpus(*a):
        return J.to_js([{"model": "PyKernel x86_64", "speed": 2000,
                         "times": {"user": 0, "nice": 0, "sys": 0, "idle": 0, "irq": 0}}])
    return J.module({
        "platform": lambda *a: "win32", "type": lambda *a: "Windows_NT", "release": lambda *a: "10.0.19045",
        "version": lambda *a: "Windows 10 Pro (SnakeyOS)", "arch": lambda *a: "x64", "machine": lambda *a: "x86_64",
        "hostname": lambda *a: "snakeyos", "homedir": lambda *a: home,
        "tmpdir": lambda *a: env.info.get("temp", home + "/AppData/Local/Temp"),
        "endianness": lambda *a: "LE", "cpus": cpus, "availableParallelism": lambda *a: 1,
        "totalmem": lambda *a: mem()[0], "freemem": lambda *a: mem()[1],
        "uptime": lambda *a: N._diff(N._ticks(), 0) // 1000, "loadavg": lambda *a: J.to_js([0, 0, 0]),
        "networkInterfaces": lambda *a: J.obj(),
        "userInfo": lambda *a: J.to_js({"username": "usuario", "uid": -1, "gid": -1, "shell": None, "homedir": home}),
        "getPriority": lambda *a: 0, "setPriority": lambda *a: UNDEF,
        "EOL": "\r\n", "devNull": "\\\\.\\nul",
        "constants": J.to_js({"signals": {"SIGINT": 2, "SIGTERM": 15, "SIGKILL": 9}, "errno": {},
                              "priority": {}}),
    })


# ---- url ----

SPECIAL = {"http:": 80, "https:": 443, "ws:": 80, "wss:": 443, "ftp:": 21, "file:": None}
_SAFE_PATH = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~!$&'()*+,;=:@/%")
_SAFE_FORM = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._*")


def pct(text, safe=_SAFE_PATH):
    return "".join(chr(b) if b in safe else "%%%02X" % b for b in text.encode("utf-8"))


def unpct(text):
    from urllib.parse import unquote
    return unquote(text)


def form_encode(text):
    return "".join("+" if b == 32 else chr(b) if b in _SAFE_FORM else "%%%02X" % b for b in text.encode("utf-8"))


def form_decode(text):
    return unpct(text.replace("+", " "))


def _dots(path):
    out = []
    parts = path.split("/")
    for i, p in enumerate(parts[1:] if path.startswith("/") else parts):
        last = i == len(parts) - (2 if path.startswith("/") else 1)
        if p == "..":
            if out:
                out.pop()
            if last:
                out.append("")
        elif p == ".":
            if last:
                out.append("")
        else:
            out.append(p)
    return "/" + "/".join(out)


def parse_url(text, base=None):
    """A WHATWG-style split of an absolute or relative URL: a dict, or None when it is not valid."""
    t = text.strip().replace("\t", "").replace("\n", "")
    i = t.find(":")
    scheme = None
    if i > 0 and t[0].isalpha() and all(c.isalpha() or c.isdigit() or c in "+-." for c in t[:i]):
        scheme = t[:i].lower() + ":"
        rest = t[i + 1:]
    if scheme is None or (base is not None and scheme == base["protocol"] and scheme in SPECIAL and
                          not rest.startswith(("/", "\\"))):
        if base is None:
            return None
        if scheme is not None:
            t = rest
        return _relative(t, base)
    u = {"protocol": scheme, "username": "", "password": "", "hostname": "", "port": "", "pathname": "",
         "search": "", "hash": "", "slashes": False}
    if "#" in rest:
        rest, h = rest.split("#", 1)
        u["hash"] = "#" + h if h else ""
    if "?" in rest:
        rest, q = rest.split("?", 1)
        u["search"] = "?" + pct(q, _SAFE_PATH | set(b"?")) if q else ""
    special = scheme in SPECIAL
    if special:
        rest = rest.replace("\\", "/")
    if rest.startswith("//") or (special and scheme != "file:"):
        rest = rest.lstrip("/") if special else rest[2:]
        j = rest.find("/")
        auth, path = (rest, "") if j < 0 else (rest[:j], rest[j:])
        u["slashes"] = True
        if "@" in auth:
            cred, auth = auth.rsplit("@", 1)
            user, _, pw = cred.partition(":")
            u["username"], u["password"] = user, pw
        if auth.startswith("["):
            k = auth.find("]")
            host, port = auth[:k + 1], auth[k + 2:] if k + 1 < len(auth) and auth[k + 1] == ":" else ""
        else:
            host, _, port = auth.partition(":")
        if port and not port.isdigit():
            return None
        if special and scheme != "file:" and not host:
            return None
        u["hostname"] = host.lower()
        if port and SPECIAL.get(scheme) != int(port):
            u["port"] = str(int(port))
        u["pathname"] = _dots(pct(path)) if special else pct(path)
        if special and not u["pathname"]:
            u["pathname"] = "/"
    else:
        u["pathname"] = pct(rest, _SAFE_PATH | set(b" ")) if not special else _dots(pct(rest))
    return u


def _relative(t, base):
    u = dict(base)
    u["hash"] = ""
    if t.startswith("#"):
        u["hash"] = t if len(t) > 1 else ""
        return u
    h = ""
    if "#" in t:
        t, h = t.split("#", 1)
        h = "#" + h if h else ""
    q = None
    if "?" in t:
        t, q = t.split("?", 1)
    u["hash"] = h
    if base["protocol"] in SPECIAL:
        t = t.replace("\\", "/")
    if t.startswith("//"):
        return parse_url(base["protocol"] + t + ("?" + q if q is not None else "") + h)
    if not t:
        if q is not None:
            u["search"] = "?" + pct(q) if q else ""
        return u
    u["search"] = "?" + pct(q) if q else ""
    if t.startswith("/"):
        u["pathname"] = _dots(pct(t))
    else:
        d = base["pathname"].rsplit("/", 1)[0] if "/" in base["pathname"] else ""
        u["pathname"] = _dots(d + "/" + pct(t))
    return u


def url_host(u):
    return u["hostname"] + (":" + u["port"] if u["port"] else "")


def url_href(u):
    out = u["protocol"]
    if u["slashes"] or u["hostname"] or u["protocol"] in SPECIAL:
        out += "//"
        if u["username"] or u["password"]:
            out += u["username"] + (":" + u["password"] if u["password"] else "") + "@"
        out += url_host(u)
    return out + u["pathname"] + u["search"] + u["hash"]


def make_url(env):
    # URLSearchParams: x = {"pairs": [[k, v]...], "url": the URL object it belongs to or None}
    def sp_sync(this):
        o = this.x.get("url")
        if o is not None:
            q = sp_string(this)
            o.x["search"] = "?" + q if q else ""

    def sp_string(this):
        return "&".join(form_encode(k) + "=" + form_encode(v) for k, v in this.x["pairs"])

    def sp_parse(q):
        if q.startswith("?"):
            q = q[1:]
        out = []
        for part in q.split("&"):
            if not part:
                continue
            k, _, v = part.partition("=")
            out.append([form_decode(k), form_decode(v)])
        return out

    def sp_init(this, init=UNDEF, *a):
        this.x = {"pairs": [], "url": None}
        if type(init) is str:
            this.x["pairs"] = sp_parse(init)
        elif isinstance(init, JSArray):
            this.x["pairs"] = [[s(p.get("0")), s(p.get("1"))] for p in init.a]
        elif isinstance(init, JSObject) and init.cls == "URLSearchParams" or (isinstance(init, JSObject) and
                                                                             isinstance(init.x, dict) and
                                                                             "pairs" in init.x):
            this.x["pairs"] = [list(p) for p in init.x["pairs"]]
        elif isinstance(init, JSObject):
            it = init.get(rt.SYM_ITERATOR)
            if isinstance(it, JSFunction):
                arr = rt.spread(init)
                this.x["pairs"] = [[s(rt.getv(p, 0)), s(rt.getv(p, 1))] for p in arr]
            else:
                this.x["pairs"] = [[s(k), s(init.get(k))] for k in rt.own_enum_keys(init) if type(k) is str]
    SP, spp = J.klass("URLSearchParams", sp_init)

    def sp_get(this, k=UNDEF, *a):
        for kk, v in this.x["pairs"]:
            if kk == s(k):
                return v
        return None

    def sp_set(this, k=UNDEF, v=UNDEF, *a):
        k, v = s(k), s(v)
        pairs = this.x["pairs"]
        out, done = [], False
        for p in pairs:
            if p[0] == k:
                if not done:
                    out.append([k, v])
                    done = True
            else:
                out.append(p)
        if not done:
            out.append([k, v])
        this.x["pairs"] = out
        sp_sync(this)

    def sp_append(this, k=UNDEF, v=UNDEF, *a):
        this.x["pairs"].append([s(k), s(v)])
        sp_sync(this)

    def sp_delete(this, k=UNDEF, v=UNDEF, *a):
        this.x["pairs"] = [p for p in this.x["pairs"] if not (p[0] == s(k) and (v is UNDEF or p[1] == s(v)))]
        sp_sync(this)

    def sp_iter(kind):
        def f(this, *a):
            pairs = this.x["pairs"]
            items = [JSArray([k, v]) if kind == "entries" else (k if kind == "keys" else v) for k, v in pairs]
            return rt.callm(JSArray(items), "values")
        return f

    def sp_each(this, f=UNDEF, that=UNDEF, *a):
        for k, v in list(this.x["pairs"]):
            J.call(f, that, v, k, this)
    J.methods(spp, {"get": sp_get, "set": sp_set, "append": sp_append, "delete": sp_delete,
                    "has": lambda this, k=UNDEF, v=UNDEF, *a: any(p[0] == s(k) and (v is UNDEF or p[1] == s(v))
                                                                   for p in this.x["pairs"]),
                    "getAll": lambda this, k=UNDEF, *a: JSArray([v for kk, v in this.x["pairs"] if kk == s(k)]),
                    "toString": lambda this, *a: sp_string(this),
                    "sort": lambda this, *a: (this.x["pairs"].sort(key=lambda p: p[0]), sp_sync(this), UNDEF)[2],
                    "entries": sp_iter("entries"), "keys": sp_iter("keys"), "values": sp_iter("values"),
                    "forEach": sp_each})
    hidden(spp, rt.SYM_ITERATOR, spp.get("entries"))
    J.getter(spp, "size", lambda this: len(this.x["pairs"]))

    # URL: x = the dict from parse_url (plus "params": its URLSearchParams)
    def url_init(this, text=UNDEF, base=UNDEF, *a):
        b = None
        if base is not UNDEF:
            b = parse_url(s(base) if not (isinstance(base, JSObject) and isinstance(base.x, dict) and
                                          "protocol" in base.x) else url_href(base.x))
            if b is None:
                J.throw("TypeError", "Invalid base URL: " + s(base), code="ERR_INVALID_URL")
        t = url_href(text.x) if isinstance(text, JSObject) and isinstance(text.x, dict) and "protocol" in text.x \
            else s(text)
        u = parse_url(t, b)
        if u is None:
            J.throw("TypeError", "Invalid URL: " + t, code="ERR_INVALID_URL", input=t)
        this.x = u
    U, up = J.klass("URL", url_init)

    def params(this):
        p = this.x.get("params")
        if p is None:
            p = JSObject(spp)
            p.x = {"pairs": sp_parse(this.x["search"]), "url": this}
            this.x["params"] = p
        return p

    def set_search(this, v):
        q = s(v)
        if q.startswith("?"):
            q = q[1:]
        this.x["search"] = "?" + pct(q, _SAFE_PATH | set(b"?")) if q else ""
        p = this.x.get("params")
        if p is not None:
            p.x["pairs"] = sp_parse(this.x["search"])

    def set_href(this, v):
        u = parse_url(s(v))
        if u is None:
            J.throw("TypeError", "Invalid URL: " + s(v), code="ERR_INVALID_URL")
        u["params"] = this.x.get("params")
        this.x = u
        if u["params"] is not None:
            u["params"].x["pairs"] = sp_parse(u["search"])

    def set_field(name, fix=lambda v: v):
        def f(this, v):
            this.x[name] = fix(s(v))
        return f

    def origin(this):
        u = this.x
        if u["protocol"] in SPECIAL and u["protocol"] != "file:":
            return u["protocol"] + "//" + url_host(u)
        return "null"
    J.getter(up, "href", lambda this: url_href(this.x), set_href)
    J.getter(up, "protocol", lambda this: this.x["protocol"],
             set_field("protocol", lambda v: v.lower() if v.endswith(":") else v.lower() + ":"))
    J.getter(up, "host", lambda this: url_host(this.x),
             lambda this, v: this.x.update({"hostname": s(v).split(":")[0].lower(),
                                            "port": s(v).split(":")[1] if ":" in s(v) else ""}))
    J.getter(up, "hostname", lambda this: this.x["hostname"], set_field("hostname", lambda v: v.lower()))
    J.getter(up, "port", lambda this: this.x["port"], set_field("port"))
    J.getter(up, "pathname", lambda this: this.x["pathname"],
             set_field("pathname", lambda v: pct(v if v.startswith("/") else "/" + v)))
    J.getter(up, "search", lambda this: this.x["search"] if this.x["search"] != "?" else "", set_search)
    J.getter(up, "hash", lambda this: this.x["hash"],
             set_field("hash", lambda v: ("#" + v.lstrip("#")) if v.lstrip("#") else ""))
    J.getter(up, "username", lambda this: this.x["username"], set_field("username"))
    J.getter(up, "password", lambda this: this.x["password"], set_field("password"))
    J.getter(up, "origin", origin)
    J.getter(up, "searchParams", params)
    method(up, "toString", lambda this, *a: url_href(this.x))
    method(up, "toJSON", lambda this, *a: url_href(this.x))

    def can_parse(t=UNDEF, b=UNDEF, *a):
        bb = parse_url(s(b)) if b is not UNDEF else None
        return parse_url(s(t), bb) is not None
    hidden(U, "canParse", func(can_parse, "canParse", 1))
    hidden(U, "parse", func(lambda t=UNDEF, b=UNDEF, *a: rt.construct(U, [t] + ([b] if b is not UNDEF else []))
                            if can_parse(t, b) else None, "parse", 1))
    hidden(U, "createObjectURL", func(lambda *a: "blob:nodedata:" + "0", "createObjectURL"))
    hidden(U, "revokeObjectURL", func(lambda *a: UNDEF, "revokeObjectURL"))

    def file_to_path(v=UNDEF, *a):
        href = url_href(v.x) if isinstance(v, JSObject) and isinstance(v.x, dict) and "protocol" in v.x else s(v)
        if not href.startswith("file:"):
            J.throw("TypeError", "The URL must be of scheme file", code="ERR_INVALID_URL_SCHEME")
        return N.host_path(href)

    def path_to_file(p=UNDEF, *a):
        path = N.resolve(env.cwd, N.host_path(p))
        return rt.construct(U, ["file://" + pct(path)])

    def legacy_parse(t=UNDEF, qs=UNDEF, *a):
        text = s(t)
        u = parse_url(text)
        if u is None:
            u = parse_url(text, parse_url("http://x/"))
            rel = True
        else:
            rel = False
        o = J.new()
        query = u["search"][1:] if u["search"] else None
        for k, v in (("protocol", None if rel else u["protocol"]), ("slashes", None if rel else u["slashes"]),
                     ("auth", (u["username"] + (":" + u["password"] if u["password"] else "")) or None),
                     ("host", None if rel else url_host(u) or None), ("port", u["port"] or None),
                     ("hostname", None if rel else u["hostname"] or None), ("hash", u["hash"] or None),
                     ("search", u["search"] or None),
                     ("query", make_querystring(env).get("parse").info.code(None, UNDEF, query or "") if
                      rt.truthy(qs) else query),
                     ("pathname", u["pathname"]), ("path", u["pathname"] + u["search"]),
                     ("href", text if rel else url_href(u))):
            o.define(k, v)
        return o

    def legacy_format(o=UNDEF, *a):
        if isinstance(o, JSObject) and isinstance(o.x, dict) and "protocol" in o.x:
            return url_href(o.x)
        if type(o) is str:
            return o
        proto = s(opt(o, "protocol", ""))
        if proto and not proto.endswith(":"):
            proto += ":"
        host = opt(o, "host", UNDEF)
        if host is UNDEF or host is None:
            host = s(opt(o, "hostname", "")) + (":" + s(opt(o, "port")) if opt(o, "port", None) not in (None, UNDEF,
                                                                                                         "") else "")
        search = opt(o, "search", None)
        if search in (None, UNDEF):
            q = opt(o, "query", None)
            if isinstance(q, JSObject):
                search = "?" + s(make_querystring(env).get("stringify").info.code(None, UNDEF, q))
            else:
                search = ""
        out = proto + ("//" if host or opt(o, "slashes", False) is True or proto in SPECIAL else "") + s(host)
        return out + s(opt(o, "pathname", "")) + s(search) + s(opt(o, "hash", ""))

    def resolve_(a=UNDEF, b=UNDEF, *x):
        base = parse_url(s(a)) or parse_url(s(a), parse_url("http://x/"))
        u = parse_url(s(b), base)
        return url_href(u) if u else s(b)
    return J.module({"URL": U, "URLSearchParams": SP, "fileURLToPath": file_to_path, "pathToFileURL": path_to_file,
                     "parse": legacy_parse, "format": legacy_format, "resolve": resolve_,
                     "domainToASCII": lambda d=UNDEF, *a: s(d).lower(),
                     "domainToUnicode": lambda d=UNDEF, *a: s(d),
                     "urlToHttpOptions": lambda u=UNDEF, *a: J.obj(protocol=u.get("protocol"),
                                                                   hostname=u.get("hostname"), path=s(u.get(
                                                                       "pathname")) + s(u.get("search")),
                                                                   port=u.get("port"))})


def make_querystring(env):
    def parse(q=UNDEF, sep=UNDEF, eq=UNDEF, *a):
        o = J.new()
        sp = "&" if sep is UNDEF else s(sep)
        e = "=" if eq is UNDEF else s(eq)
        for part in ("" if q is UNDEF or q is None else s(q)).split(sp):
            if not part:
                continue
            k, _, v = part.partition(e)
            k, v = form_decode(k), form_decode(v)
            old = o.get(k)
            if old is UNDEF:
                o.define(k, v)
            elif isinstance(old, JSArray):
                old.a.append(v)
            else:
                o.define(k, JSArray([old, v]))
        return o

    def stringify(o=UNDEF, sep=UNDEF, eq=UNDEF, *a):
        sp = "&" if sep is UNDEF else s(sep)
        e = "=" if eq is UNDEF else s(eq)
        out = []
        if not isinstance(o, JSObject):
            return ""
        for k in rt.own_enum_keys(o):
            v = o.get(k)
            vals = v.a if isinstance(v, JSArray) else [v]
            for x in vals:
                out.append(form_encode(s(k)) + e + form_encode("" if x is UNDEF or x is None else s(x)))
        return sp.join(out)
    return J.module({"parse": parse, "decode": parse, "stringify": stringify, "encode": stringify,
                     "escape": lambda t=UNDEF, *a: form_encode(s(t)).replace("+", "%20"),
                     "unescape": lambda t=UNDEF, *a: unpct(s(t))})


# ---- child_process: other programs cannot be started ----

def make_child_process(env):
    def why(cmd):
        return ("child_process no esta disponible en SnakeyOS: una aplicacion Electron no puede lanzar otros "
                "programas (%s)" % cmd)

    def child(cmd, cb=None):
        c = new_emitter(env)
        c.define("pid", UNDEF)
        c.define("exitCode", None)
        c.define("killed", False)
        for name in ("stdout", "stderr"):
            c.define(name, new_readable(env))
        c.define("stdin", new_writable(env, lambda chunk: None, lambda: None))
        J.methods(c, {"kill": lambda this, *a: False, "ref": lambda this, *a: this,
                      "unref": lambda this, *a: this, "disconnect": lambda this, *a: UNDEF,
                      "send": lambda this, *a: False})
        err = J.error("Error", why(cmd), code="ENOENT", errno=-2, syscall="spawn " + cmd, path=cmd)

        def fail():
            if B.ee_count(c, "error"):
                ee_emit(c, "error", err)
            else:
                env.log("warn", why(cmd))
            if cb is not None:
                env.guard(cb, UNDEF, err, "", "")
        _later(env, fail)
        return c

    def first(cmd):
        return s(cmd) if cmd is not UNDEF else "?"

    def spawn(cmd=UNDEF, *a):
        return child(first(cmd))

    def exec_(cmd=UNDEF, *a):
        cb = [x for x in a if isinstance(x, JSFunction)]
        return child(first(cmd), cb[0] if cb else None)

    def sync(cmd=UNDEF, *a):
        J.throw("Error", why(first(cmd)), code="ENOENT", errno=-2, syscall="spawnSync " + first(cmd))
    return J.module({"spawn": spawn, "fork": spawn, "exec": exec_, "execFile": exec_,
                     "execSync": sync, "execFileSync": sync, "spawnSync": sync,
                     "ChildProcess": J.klass("ChildProcess", lambda this, *a: None, env.builtin("events").get(
                         "prototype"))[0]})


# ---- stream: a small, honest version (data flows at once; no back-pressure) ----

def _st(o):
    if not isinstance(o.x, dict):
        o.x = {"buf": [], "flowing": None, "ended": False, "end_emitted": False, "enc": None, "reading": False,
               "finished": False, "destroyed": False, "pending_read": False}
    return o.x


def _stream_protos(env):
    sp = getattr(env, "stream_protos", None)
    if sp is not None:
        return sp
    EE = env.builtin("events")
    eep = EE.get("prototype")

    def rinit(this, o=UNDEF, *a):
        B.ee_init(this)
        st = _st(this)
        for name, key in (("read", "_read"), ("write", "_write"), ("transform", "_transform"),
                          ("flush", "_flush"), ("final", "_final"), ("destroy", "_destroy")):
            f = opt(o, name, None)
            if isinstance(f, JSFunction):
                hidden(this, key, f)
        if rt.truthy(opt(o, "objectMode", False)) or rt.truthy(opt(o, "readableObjectMode", False)):
            st["object"] = True
        enc = opt(o, "encoding", None)
        if type(enc) is str:
            st["enc"] = enc
        this.define("readable", True)
        this.define("writable", True)
        this.define("destroyed", False)
    S, stp = J.klass("Stream", rinit, eep, EE, call_ok=True)
    R_, rp = J.klass("Readable", rinit, stp, S, call_ok=True)
    W, wp = J.klass("Writable", rinit, stp, S, call_ok=True)
    D, dp = J.klass("Duplex", rinit, rp, R_, call_ok=True)
    T, tp = J.klass("Transform", rinit, dp, D, call_ok=True)
    P, pp = J.klass("PassThrough", rinit, tp, T, call_ok=True)

    def maybe_read(this):
        st = _st(this)
        f = this.get("_read")
        if st["ended"] or st["reading"] or not isinstance(f, JSFunction) or f is rp.get("_read"):
            return
        st["reading"] = True

        def go():
            st["reading"] = False
            if not st["ended"] and not st["destroyed"]:
                env.guard(f, this, 16384)
        _later(env, go)

    def flush(this):
        st = _st(this)
        while st["buf"] and st["flowing"]:
            chunk = st["buf"].pop(0)
            ee_emit(this, "data", chunk)
        if st["ended"] and not st["buf"] and not st["end_emitted"] and st["flowing"] is not False:
            st["end_emitted"] = True
            this.put("readable", False)
            ee_emit(this, "end")
            if not this.get("writable") or this.get("_write") is UNDEF:
                ee_emit(this, "close")

    def push(this, chunk=UNDEF, enc=UNDEF, *a):
        st = _st(this)
        if chunk is None:
            st["ended"] = True
        elif chunk is not UNDEF:
            if st["enc"] and J.bytes_of(chunk) is not None:
                chunk = B.decode(J.bytes_of(chunk), st["enc"])
            elif type(chunk) is str and not st["enc"] and not st.get("object"):
                chunk = B.to_buffer(env, B.encode(chunk, "utf8" if enc is UNDEF else s(enc)))
            st["buf"].append(chunk)
        if st["flowing"] and not st["pending_read"]:
            st["pending_read"] = True

            def later():
                st["pending_read"] = False
                flush(this)
                if st["flowing"] and not st["ended"]:
                    maybe_read(this)
            _later(env, later)
        elif st["ended"] and not st["buf"] and st["flowing"] is None:
            pass
        return not st["ended"]

    def resume(this, *a):
        st = _st(this)
        st["flowing"] = True
        _later(env, lambda: (flush(this), maybe_read(this)))
        return this

    def on(this, t=UNDEF, f=UNDEF, *a):
        ee_on(this, t, f)
        st = _st(this)
        if t == "data" and st["flowing"] is not False:
            resume(this)
        if t == "end" and st["ended"] and not st["buf"] and st["flowing"] is None:
            st["flowing"] = True
            _later(env, lambda: flush(this))
        if t == "readable":
            _later(env, lambda: (maybe_read(this), ee_emit(this, "readable") if st["buf"] or st["ended"] else 0))
        return this

    def read(this, n=UNDEF, *a):
        st = _st(this)
        if not st["buf"]:
            if st["ended"] and not st["end_emitted"]:
                st["flowing"] = True
                _later(env, lambda: flush(this))
            maybe_read(this)
            return None
        items, st["buf"] = st["buf"], []
        if st.get("object"):
            st["buf"] = items[1:]
            return items[0]
        if all(type(x) is str for x in items):
            return "".join(items)
        return B.to_buffer(env, b"".join(J.bytes_of(x) or s(x).encode() for x in items))

    def pipe(this, dest=UNDEF, o=UNDEF, *a):
        def data(F, t, chunk=UNDEF, *x):
            rt.callm(dest, "write", chunk)
            return UNDEF

        def end(F, t, *x):
            if opt(o, "end", True) is not False:
                rt.callm(dest, "end")
            return UNDEF
        on(this, "data", native_fn(data, "", 1))
        ee_on(this, "end", native_fn(end, "", 0))
        if isinstance(dest, JSObject):
            ee_emit(dest, "pipe", this)
        return dest

    def destroy(this, err=UNDEF, *a):
        st = _st(this)
        if st["destroyed"]:
            return this
        st["destroyed"] = True
        this.put("destroyed", True)

        def go():
            if err is not UNDEF and err is not None:
                ee_emit(this, "error", err)
            ee_emit(this, "close")
        _later(env, go)
        return this

    def set_encoding(this, enc=UNDEF, *a):
        _st(this)["enc"] = s(enc)
        return this

    def async_iter(this, *a):
        # for await (const chunk of stream): collect then hand out (enough for small files and responses)
        st = _st(this)
        items = []
        waiting = []
        done = [False]

        def data(F, t, c=UNDEF, *x):
            items.append(c)
            wake()
            return UNDEF

        def end(F, t, *x):
            done[0] = True
            wake()
            return UNDEF

        def wake():
            while waiting and (items or done[0]):
                p = waiting.pop(0)
                if items:
                    J.resolve(p, J.obj(value=items.pop(0), done=False))
                else:
                    J.resolve(p, J.obj(value=UNDEF, done=True))
        on(this, "data", native_fn(data, "", 1))
        ee_on(this, "end", native_fn(end, "", 0))
        it = J.new()

        def nxt(t, *x):
            p = J.pending()
            waiting.append(p)
            wake()
            return p
        method(it, "next", nxt)
        method(it, "return", lambda t, *x: (destroy(this), J.resolved(J.obj(value=UNDEF, done=True)))[1])
        method(it, rt.SYM_ASYNC_ITERATOR, lambda t, *x: t)
        return it

    J.methods(rp, {"push": push, "unshift": lambda this, c=UNDEF, *a: _st(this)["buf"].insert(0, c),
                   "resume": resume, "pause": lambda this, *a: (_st(this).update({"flowing": False}), this)[1],
                   "isPaused": lambda this, *a: _st(this)["flowing"] is False, "on": on, "addListener": on,
                   "read": read, "pipe": pipe, "unpipe": lambda this, *a: this, "destroy": destroy,
                   "setEncoding": set_encoding, "_read": lambda this, *a: UNDEF,
                   "wrap": lambda this, *a: this})
    method(rp, rt.SYM_ASYNC_ITERATOR, async_iter)

    # writable side
    def write(this, chunk=UNDEF, enc=UNDEF, cb=UNDEF, *a):
        if isinstance(enc, JSFunction):
            cb, enc = enc, UNDEF
        st = _st(this)
        if st["finished"]:
            err = J.error("Error", "write after end", code="ERR_STREAM_WRITE_AFTER_END")
            _later(env, lambda: ee_emit(this, "error", err))
            return False
        py = st.get("pywrite")
        if py is not None:
            py(chunk)
            if isinstance(cb, JSFunction):
                _later(env, lambda: env.guard(cb, UNDEF, None))
            return True
        tf = this.get("_transform")
        wf = this.get("_write")

        def done(F, t, err=UNDEF, data=UNDEF, *x):
            if err is not UNDEF and err is not None:
                ee_emit(this, "error", err)
            elif data is not UNDEF and data is not None:
                push(this, data)
            if isinstance(cb, JSFunction):
                env.guard(cb, UNDEF, err if err is not UNDEF else None)
            return UNDEF
        if isinstance(tf, JSFunction) and tf is not tp.get("_transform"):
            J.call(tf, this, chunk, "buffer" if enc is UNDEF else enc, native_fn(done, "callback", 2))
        elif isinstance(tf, JSFunction):                    # PassThrough
            push(this, chunk)
            if isinstance(cb, JSFunction):
                _later(env, lambda: env.guard(cb, UNDEF, None))
        elif isinstance(wf, JSFunction):
            J.call(wf, this, chunk, "buffer" if enc is UNDEF else enc, native_fn(done, "callback", 1))
        return True

    def end(this, chunk=UNDEF, enc=UNDEF, cb=UNDEF, *a):
        if isinstance(chunk, JSFunction):
            cb, chunk = chunk, UNDEF
        if isinstance(enc, JSFunction):
            cb, enc = enc, UNDEF
        st = _st(this)
        if chunk is not UNDEF and chunk is not None:
            write(this, chunk, enc)
        if st["finished"]:
            return this
        st["finished"] = True
        this.put("writable", False)

        def finish(F=None, t=None, err=UNDEF, *x):
            py = st.get("pyfinal")
            if py is not None:
                try:
                    py()
                except rt.JSThrow as e:
                    ee_emit(this, "error", e.value)
                    return UNDEF
            if err is not UNDEF and err is not None:
                ee_emit(this, "error", err)
                return UNDEF
            ee_emit(this, "finish")
            if isinstance(cb, JSFunction):
                env.guard(cb, UNDEF)
            if isinstance(this.get("_transform"), JSFunction):
                push(this, None)
            else:
                ee_emit(this, "close")
            return UNDEF

        def go():
            fl = this.get("_flush")
            fin = this.get("_final")
            if isinstance(fl, JSFunction):
                def after(F, t, err=UNDEF, data=UNDEF, *x):
                    if data is not UNDEF and data is not None:
                        push(this, data)
                    return finish(None, None, err)
                J.call(fl, this, native_fn(after, "callback", 1))
            elif isinstance(fin, JSFunction):
                J.call(fin, this, native_fn(finish, "callback", 1))
            else:
                finish()
        _later(env, go)
        return this
    wtable = {"write": write, "end": end, "cork": lambda this, *a: UNDEF, "uncork": lambda this, *a: UNDEF,
              "setDefaultEncoding": lambda this, *a: this, "destroy": destroy}
    J.methods(wp, wtable)
    J.methods(dp, wtable)
    method(tp, "_transform", lambda this, *a: UNDEF)
    for proto in (wp, dp):
        J.getter(proto, "writableEnded", lambda this: _st(this)["finished"])
        J.getter(proto, "writableFinished", lambda this: _st(this)["finished"])
    J.getter(rp, "readableEnded", lambda this: _st(this)["end_emitted"])
    J.getter(rp, "readableLength", lambda this: len(_st(this)["buf"]))

    def from_(it=UNDEF, *a):
        r = JSObject(rp)
        rinit(r, J.obj(objectMode=True))
        if type(it) is str or J.bytes_of(it) is not None:
            items = [it]
        else:
            items = rt.spread(it)
        for x in items:
            push(r, x)
        push(r, None)
        return r
    hidden(R_, "from", func(from_, "from", 1))
    S.define("Readable", R_)
    S.define("Writable", W)
    S.define("Duplex", D)
    S.define("Transform", T)
    S.define("PassThrough", P)
    S.define("Stream", S)
    env.stream_protos = {"S": S, "R": R_, "W": W, "D": D, "T": T, "P": P, "rp": rp, "wp": wp, "push": push,
                         "rinit": rinit}
    return env.stream_protos


def make_stream(env):
    sp = _stream_protos(env)
    S = sp["S"]

    def finished(st=UNDEF, *a):
        cb = [x for x in a if isinstance(x, JSFunction)]
        fired = [False]

        def once(F, t, err=UNDEF, *x):
            if not fired[0] and cb:
                fired[0] = True
                env.guard(cb[0], UNDEF, err if isinstance(err, JSObject) else None)
            return UNDEF
        for ev in ("end", "finish", "error", "close"):
            ee_on(st, ev, native_fn(once, "", 1))
        return func(lambda *x: UNDEF)

    def pipeline(*items):
        items = list(items)
        cb = items.pop() if items and isinstance(items[-1], JSFunction) else None
        for a_, b_ in zip(items, items[1:]):
            rt.callm(a_, "pipe", b_)
        if cb is not None and items:
            finished(items[-1], cb)
        return items[-1] if items else UNDEF

    def p_pipeline(*items):
        p = J.pending()
        cb = native_fn(lambda F, t, e=UNDEF, *x: (J.reject(p, e) if isinstance(e, JSObject) else J.resolve(p, UNDEF),
                                                  UNDEF)[1], "", 1)
        pipeline(*(list(items) + [cb]))
        return p

    def p_finished(st=UNDEF, *a):
        p = J.pending()
        finished(st, native_fn(lambda F, t, e=UNDEF, *x: (J.reject(p, e) if isinstance(e, JSObject) else
                                                          J.resolve(p, UNDEF), UNDEF)[1], "", 1))
        return p
    S.define("pipeline", func(pipeline, "pipeline"))
    S.define("finished", func(finished, "finished"))
    S.define("promises", J.module({"pipeline": p_pipeline, "finished": p_finished}))
    S.define("addAbortSignal", func(lambda sig=UNDEF, st=UNDEF, *a: st, "addAbortSignal"))
    S.define("isReadable", func(lambda st=UNDEF, *a: rt.truthy(opt(st, "readable", False)), "isReadable"))
    return S


def new_readable(env):
    sp = _stream_protos(env)
    r = JSObject(sp["rp"])
    sp["rinit"](r)
    return r


def readable_push(r, chunk):
    env_push = r.get("push")
    J.call(env_push, r, chunk)


def new_writable(env, write, final):
    sp = _stream_protos(env)
    w = JSObject(sp["wp"])
    sp["rinit"](w)
    st = _st(w)
    st["pywrite"] = write
    st["pyfinal"] = final
    return w


# ---- the network: fetch() and http/https over the browser's fetch ----

def _do_fetch(url, method="GET", headers=None, body=None):
    """(status, final url, {header: value}, body bytes) or raises OSError."""
    from browser import page
    r = page.fetch(url, body, method, headers or {})
    if r.status == 0:
        raise OSError(r.error or "network error")
    return r.status, r.url, {"content-type": r.ctype}, r.body or b""


def make_fetch(env):
    def headers_obj(d):
        h = J.new()
        h.x = {k.lower(): v for k, v in d.items()}
        J.methods(h, {"get": lambda this, k=UNDEF, *a: this.x.get(s(k).lower()),
                      "has": lambda this, k=UNDEF, *a: s(k).lower() in this.x,
                      "set": lambda this, k=UNDEF, v=UNDEF, *a: this.x.__setitem__(s(k).lower(), s(v)),
                      "append": lambda this, k=UNDEF, v=UNDEF, *a: this.x.__setitem__(s(k).lower(), s(v)),
                      "delete": lambda this, k=UNDEF, *a: this.x.pop(s(k).lower(), None),
                      "forEach": lambda this, f=UNDEF, *a: [J.call(f, UNDEF, v, k, this) for k, v in this.x.items()],
                      "entries": lambda this, *a: rt.callm(JSArray([JSArray([k, v]) for k, v in this.x.items()]),
                                                           "values")})
        hidden(h, rt.SYM_ITERATOR, h.get("entries"))
        return h

    def body_bytes(b):
        if b is UNDEF or b is None:
            return None
        bb = J.bytes_of(b)
        return bb if bb is not None else s(b).encode("utf-8")

    def resp_init(this, body=UNDEF, init=UNDEF, *a):
        st = opt(init, "status", 200)
        hd = opt(init, "headers", None)
        d = {}
        if isinstance(hd, JSObject):
            if isinstance(hd.x, dict):
                d = dict(hd.x)
            else:
                d = {s(k).lower(): s(hd.get(k)) for k in rt.own_enum_keys(hd)}
        fill_response(this, int(rt.to_int(st)), "", d, body_bytes(body) or b"")
    Resp, rp = J.klass("Response", resp_init)

    def fill_response(o, status, url, hdrs, data):
        o.x = [data, False]
        o.define("status", status)
        o.define("ok", 200 <= status < 300)
        o.define("statusText", "OK" if status == 200 else "")
        o.define("url", url)
        o.define("redirected", False)
        o.define("type", "basic")
        o.define("headers", headers_obj(hdrs))
        o.define("body", None)
        return o

    def take(this):
        if this.x[1]:
            raise rt.JSThrow(J.error("TypeError", "Body is unusable: Body has already been read"))
        this.x[1] = True
        return this.x[0]

    def text(this, *a):
        try:
            return J.resolved(B.decode(take(this)))
        except rt.JSThrow as e:
            return J.rejected(e.value)

    def json_(this, *a):
        try:
            return J.resolved(J.json_value(B.decode(take(this))))
        except rt.JSThrow as e:
            return J.rejected(e.value)

    def array_buffer(this, *a):
        from js import builtins2
        try:
            return J.resolved(builtins2.new_buffer(bytearray(take(this))))
        except rt.JSThrow as e:
            return J.rejected(e.value)
    J.methods(rp, {"text": text, "json": json_, "arrayBuffer": array_buffer,
                   "bytes": lambda this, *a: J.resolved(J.u8(take(this))),
                   "clone": lambda this, *a: fill_response(JSObject(rp), this.get("status"), this.get("url"),
                                                           dict(this.get("headers").x), this.x[0]),
                   "blob": lambda this, *a: J.rejected(J.error("Error", "Blob no esta disponible en SnakeyOS"))})
    hidden(Resp, "json", func(lambda v=UNDEF, init=UNDEF, *a: fill_response(
        JSObject(rp), 200, "", {"content-type": "application/json"}, (J.json_text(v) or "").encode()), "json"))
    hidden(Resp, "error", func(lambda *a: fill_response(JSObject(rp), 0, "", {}, b""), "error"))

    def fetch(inp=UNDEF, init=UNDEF, *a):
        url = s(inp.get("url")) if isinstance(inp, JSObject) and type(inp.get("url")) is str and \
            not isinstance(inp.x, dict) else s(inp)
        method_ = s(opt(init, "method", "GET")).upper()
        hd = opt(init, "headers", None)
        hdrs = {}
        if isinstance(hd, JSObject):
            hdrs = dict(hd.x) if isinstance(hd.x, dict) else {s(k): s(hd.get(k)) for k in rt.own_enum_keys(hd)}
        body = body_bytes(opt(init, "body", None))
        p = J.pending()

        def go():
            u = url
            if u.startswith("/") or (len(u) > 2 and u[1] == ":"):
                u = "file://" + N.host_path(u)
            hook = getattr(env, "protocol_fetch", None)
            try:
                got = hook(u, method_, hdrs, body) if hook is not None else None
                if got is None:
                    got = _do_fetch(u, method_, hdrs, body)
                status, final, rh, data = got
                J.resolve(p, fill_response(JSObject(rp), status, final, rh, data))
            except OSError as e:
                J.reject(p, J.error("TypeError", "fetch failed", cause=J.error("Error", str(e))))
            except rt.JSThrow as e:
                J.reject(p, e.value)
        _later(env, go)
        return p
    env.Response = Resp
    return J.module({"fetch": fetch, "Response": Resp, "Headers": func(lambda o=UNDEF, *a: headers_obj(
        {} if not isinstance(o, JSObject) else {s(k): s(o.get(k)) for k in rt.own_enum_keys(o)}), "Headers")})


def make_http(env, scheme):
    sp = _stream_protos(env)
    STATUS = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found",
              304: "Not Modified", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
              500: "Internal Server Error"}

    def request(a1=UNDEF, a2=UNDEF, a3=UNDEF, *x):
        args = [a1, a2, a3]
        cb = next((v for v in args if isinstance(v, JSFunction)), None)
        url = None
        opts = None
        for v in args:
            if type(v) is str:
                url = v
            elif isinstance(v, JSObject) and isinstance(v.x, dict) and "protocol" in v.x:
                url = url_href(v.x)
            elif isinstance(v, JSObject) and not isinstance(v, JSFunction):
                opts = v
        if url is None:
            host = s(opt(opts, "hostname", opt(opts, "host", "localhost")))
            port = opt(opts, "port", None)
            proto = s(opt(opts, "protocol", scheme + ":"))
            url = "%s//%s%s%s" % (proto, host, ":" + s(port) if port not in (None, UNDEF) else "",
                                  s(opt(opts, "path", "/")))
        method_ = s(opt(opts, "method", "GET")).upper()
        hdrs = {}
        h = opt(opts, "headers", None)
        if isinstance(h, JSObject):
            hdrs = {s(k): s(h.get(k)) for k in rt.own_enum_keys(h)}
        body = []
        req = new_writable(env, lambda chunk: body.append(J.bytes_of(chunk) or s(chunk).encode()), lambda: send())
        J.methods(req, {"setHeader": lambda this, k=UNDEF, v=UNDEF, *a: hdrs.__setitem__(s(k), s(v)),
                        "getHeader": lambda this, k=UNDEF, *a: hdrs.get(s(k)),
                        "removeHeader": lambda this, k=UNDEF, *a: hdrs.pop(s(k), None),
                        "abort": lambda this, *a: UNDEF, "setTimeout": lambda this, *a: this,
                        "setNoDelay": lambda this, *a: UNDEF, "setSocketKeepAlive": lambda this, *a: UNDEF,
                        "flushHeaders": lambda this, *a: UNDEF})
        if cb is not None:
            ee_on(req, "response", cb)

        def send():
            try:
                status, final, rh, data = _do_fetch(url, method_, hdrs, b"".join(body) if body else None)
            except OSError as e:
                ee_emit(req, "error", J.error("Error", "getaddrinfo ENOTFOUND (%s)" % e, code="ENOTFOUND"))
                return
            res = new_readable(env)
            res.define("statusCode", status)
            res.define("statusMessage", STATUS.get(status, ""))
            res.define("headers", J.to_js(rh))
            res.define("url", final)
            res.define("httpVersion", "1.1")
            ee_emit(req, "response", res)
            readable_push(res, B.to_buffer(env, data))
            readable_push(res, None)
        return req

    def get(*a):
        r = request(*a)
        rt.callm(r, "end")
        return r

    def server(*a):
        sv = new_emitter(env)

        def listen(this, *x):
            err = J.error("Error", "listen EACCES: SnakeyOS no permite que una aplicacion Electron abra un "
                          "servidor de red", code="EACCES", syscall="listen")
            _later(env, lambda: ee_emit(this, "error", err))
            return this
        J.methods(sv, {"listen": listen, "close": lambda this, *x: this, "address": lambda this, *x: None,
                       "setTimeout": lambda this, *x: this, "unref": lambda this, *x: this})
        return sv
    ag = J.klass("Agent", lambda this, *a: None)[0]
    return J.module({"request": request, "get": get, "createServer": server, "Agent": ag,
                     "globalAgent": rt.construct(ag, []), "STATUS_CODES": J.to_js({str(k): v for k, v in STATUS.items()}),
                     "METHODS": J.to_js(["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]),
                     "Server": J.klass("Server", lambda this, *a: None)[0],
                     "IncomingMessage": sp["R"], "ClientRequest": sp["W"]})


# ---- small modules ----

def make_perf(env):
    def now(*a):
        return float(N._diff(N._ticks(), env.t0))
    perf = J.module({"now": now, "mark": lambda *a: J.obj(), "measure": lambda *a: J.obj(),
                     "getEntriesByName": lambda *a: JSArray([]), "getEntriesByType": lambda *a: JSArray([]),
                     "getEntries": lambda *a: JSArray([]), "clearMarks": lambda *a: UNDEF,
                     "clearMeasures": lambda *a: UNDEF, "timerify": lambda f=UNDEF, *a: f,
                     "eventLoopUtilization": lambda *a: J.obj(idle=0, active=0, utilization=0),
                     "toJSON": lambda *a: J.obj()})
    try:
        from js import builtins2
        origin = float(builtins2.now_ms()) - now()
    except Exception:
        origin = 0.0
    perf.define("timeOrigin", origin)
    PO = J.klass("PerformanceObserver", lambda this, *a: None)[0]
    method(PO.get("prototype"), "observe", lambda this, *a: UNDEF)
    method(PO.get("prototype"), "disconnect", lambda this, *a: UNDEF)
    return J.module({"performance": perf, "PerformanceObserver": PO,
                     "monitorEventLoopDelay": lambda *a: J.module({"enable": lambda *x: True,
                                                                   "disable": lambda *x: True})})


def make_assert(env):
    def fail(msg, actual=UNDEF, expected=UNDEF, op=""):
        if isinstance(msg, JSObject):
            raise rt.JSThrow(msg)
        raise rt.JSThrow(J.error("Error", s(msg) if msg is not UNDEF else "Assertion failed", code="ERR_ASSERTION",
                                 actual=actual, expected=expected, operator=op, name="AssertionError"))

    def ok(v=UNDEF, msg=UNDEF, *a):
        if not rt.truthy(v):
            fail(msg if msg is not UNDEF else "The expression evaluated to a falsy value", v, True, "==")

    def same(a, b):
        return rt.seq(a, b) or (J.json_text(a) == J.json_text(b) and isinstance(a, JSObject))

    def throws(f=UNDEF, *a):
        try:
            J.call(f, UNDEF)
        except rt.JSThrow:
            return UNDEF
        fail("Missing expected exception.")

    def rejects(p=UNDEF, *a):
        out = J.pending()
        v = J.call(p, UNDEF) if isinstance(p, JSFunction) else p
        J.when(v, lambda x: J.reject(out, J.error("Error", "Missing expected rejection.")),
               lambda e: J.resolve(out, UNDEF))
        return out
    A = func(ok, "assert", 2)
    table = {"ok": ok,
             "equal": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: None if rt.leq(a, b) else fail(m, a, b, "=="),
             "notEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: fail(m, a, b, "!=") if rt.leq(a, b) else None,
             "strictEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: None if rt.seq(a, b) else fail(
                 m if m is not UNDEF else "Expected values to be strictly equal:\n\n%s !== %s" % (
                     B.inspect(a, 1, None, False), B.inspect(b, 1, None, False)), a, b, "strictEqual"),
             "notStrictEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: fail(m, a, b, "!==") if rt.seq(a, b) else None,
             "deepEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: None if same(a, b) else fail(m, a, b, "deepEqual"),
             "deepStrictEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: None if same(a, b) else fail(
                 m, a, b, "deepStrictEqual"),
             "notDeepStrictEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: fail(m, a, b) if same(a, b) else None,
             "notDeepEqual": lambda a=UNDEF, b=UNDEF, m=UNDEF, *x: fail(m, a, b) if same(a, b) else None,
             "throws": throws, "doesNotThrow": lambda f=UNDEF, *a: J.call(f, UNDEF) and UNDEF,
             "rejects": rejects, "doesNotReject": lambda p=UNDEF, *a: J.resolved(),
             "fail": lambda m=UNDEF, *a: fail(m if m is not UNDEF else "Failed"),
             "ifError": lambda v=UNDEF, *a: None if v is UNDEF or v is None else fail(v),
             "match": lambda t=UNDEF, r=UNDEF, m=UNDEF, *a: None if rt.truthy(rt.callm(r, "test", t)) else fail(m)}
    for k in table:
        A.define(k, func(table[k], k))
    A.define("strict", A)
    A.define("AssertionError", J.klass("AssertionError", lambda this, o=UNDEF, *a: this.define(
        "message", opt(o, "message", "")), rt.ERROR_PROTO)[0])
    return A


def make_string_decoder(env):
    def init(this, enc=UNDEF, *a):
        this.x = ["utf8" if enc is UNDEF else s(enc).lower().replace("-", ""), b""]
        this.define("encoding", this.x[0])

    def write(this, b=UNDEF, *a):
        data = this.x[1] + (J.bytes_of(b) or s(b).encode())
        this.x[1] = b""
        if this.x[0] in ("utf8", ""):
            cut = len(data)
            for back in range(1, min(4, len(data)) + 1):     # an unfinished character waits for the next chunk
                c = data[-back]
                if c & 0xC0 == 0x80:
                    continue
                need = 2 if c & 0xE0 == 0xC0 else 3 if c & 0xF0 == 0xE0 else 4 if c & 0xF8 == 0xF0 else 1
                if need > back:
                    cut = len(data) - back
                break
            this.x[1] = data[cut:]
            data = data[:cut]
        return B.decode(data, this.x[0])

    def end(this, b=UNDEF, *a):
        out = write(this, b) if b is not UNDEF else ""
        rest, this.x[1] = this.x[1], b""
        return out + (B.decode(rest, this.x[0]) if rest else "")
    SD, p = J.klass("StringDecoder", init)
    J.methods(p, {"write": write, "end": end, "text": lambda this, b=UNDEF, *a: write(this, b)})
    return J.module({"StringDecoder": SD})


def make_readline(env):
    def iface(*a):
        r = new_emitter(env)
        J.methods(r, {"close": lambda this, *x: (ee_emit(this, "close"), UNDEF)[1],
                      "question": lambda this, *x: J.pending(), "setPrompt": lambda this, *x: UNDEF,
                      "prompt": lambda this, *x: UNDEF, "write": lambda this, *x: UNDEF,
                      "pause": lambda this, *x: this, "resume": lambda this, *x: this,
                      "getPrompt": lambda this, *x: "> "})
        return r
    return J.module({"createInterface": iface, "Interface": J.klass("Interface", lambda this, *a: None)[0],
                     "emitKeypressEvents": lambda *a: UNDEF, "clearLine": lambda *a: True,
                     "clearScreenDown": lambda *a: True, "cursorTo": lambda *a: True, "moveCursor": lambda *a: True})


def make_workers(env):
    def mc_init(this, *a):
        ports = []
        for _ in range(2):
            p = new_emitter(env)
            ports.append(p)
        for me, other in ((ports[0], ports[1]), (ports[1], ports[0])):
            def post(this, msg=UNDEF, *x, other=other):
                copy = J.json_value(J.json_text(msg))
                _later(env, lambda: ee_emit(other, "message", copy if other.get("onmessage") is UNDEF else
                                            J.obj(data=copy)))
                return UNDEF
            J.methods(me, {"postMessage": post, "start": lambda this, *x: UNDEF, "close": lambda this, *x: UNDEF,
                           "ref": lambda this, *x: this, "unref": lambda this, *x: this})
        this.define("port1", ports[0])
        this.define("port2", ports[1])
    return J.module({"isMainThread": True, "parentPort": None, "workerData": None, "threadId": 0,
                     "resourceLimits": J.obj(), "SHARE_ENV": sym("nodejs.worker_threads.SHARE_ENV"),
                     "Worker": _refuse_ctor("Worker (worker_threads)"),
                     "MessageChannel": J.klass("MessageChannel", mc_init)[0],
                     "BroadcastChannel": J.klass("BroadcastChannel", lambda this, *a: None)[0],
                     "markAsUntransferable": lambda *a: UNDEF, "receiveMessageOnPort": lambda *a: UNDEF,
                     "setEnvironmentData": lambda *a: UNDEF, "getEnvironmentData": lambda *a: UNDEF})


def make_vm(env):
    import js

    def run(code=UNDEF, o=UNDEF, *a):
        name = s(opt(o, "filename", "vm")) if not type(o) is str else o
        return js.run_script(s(code), name, True)

    def script_init(this, code=UNDEF, o=UNDEF, *a):
        this.x = (s(code), s(opt(o, "filename", "vm")) if type(o) is not str else o)
    Sc, sp = J.klass("Script", script_init)
    J.methods(sp, {"runInThisContext": lambda this, *a: js.run_script(this.x[0], this.x[1], True),
                   "runInContext": lambda this, *a: js.run_script(this.x[0], this.x[1], True),
                   "runInNewContext": lambda this, *a: js.run_script(this.x[0], this.x[1], True),
                   "createCachedData": lambda this, *a: B.to_buffer(env, b"")})

    def compile_fn(code=UNDEF, params=UNDEF, *a):
        ps = ", ".join(s(p) for p in params.a) if isinstance(params, JSArray) else ""
        return js.run_script("(function (%s) {\n%s\n})" % (ps, s(code)), "vm", True)
    return J.module({"runInThisContext": run, "runInContext": run, "runInNewContext": run, "Script": Sc,
                     "createContext": lambda o=UNDEF, *a: o if isinstance(o, JSObject) else J.new(),
                     "isContext": lambda *a: False, "compileFunction": compile_fn,
                     "constants": J.obj()})


def make_v8(env):
    return J.module({"getHeapStatistics": lambda *a: J.obj(total_heap_size=0, used_heap_size=0,
                                                           heap_size_limit=1 << 30, total_available_size=1 << 29),
                     "getHeapSpaceStatistics": lambda *a: JSArray([]), "setFlagsFromString": lambda *a: UNDEF,
                     "cachedDataVersionTag": lambda *a: 0, "writeHeapSnapshot": lambda *a: "",
                     "serialize": lambda v=UNDEF, *a: B.to_buffer(env, (J.json_text(v) or "null").encode()),
                     "deserialize": lambda b=UNDEF, *a: J.json_value((J.bytes_of(b) or b"null").decode()),
                     "isStringOneByteRepresentation": lambda v=UNDEF, *a: all(ord(c) < 256 for c in s(v))})


def make_async_hooks(env):
    def als_init(this, *a):
        this.x = [UNDEF]

    def run(this, store=UNDEF, f=UNDEF, *args):
        old = this.x[0]
        this.x[0] = store
        try:
            return J.call(f, UNDEF, *args)
        finally:
            this.x[0] = old
    ALS, ap = J.klass("AsyncLocalStorage", als_init)
    J.methods(ap, {"getStore": lambda this, *a: this.x[0], "run": run,
                   "exit": lambda this, f=UNDEF, *a: run(this, UNDEF, f, *a),
                   "enterWith": lambda this, v=UNDEF, *a: this.x.__setitem__(0, v),
                   "disable": lambda this, *a: this.x.__setitem__(0, UNDEF)})
    hidden(ALS, "bind", func(lambda f=UNDEF, *a: f, "bind"))
    hidden(ALS, "snapshot", func(lambda *a: func(lambda f=UNDEF, *x: J.call(f, UNDEF, *x)), "snapshot"))
    AR, arp = J.klass("AsyncResource", lambda this, *a: None)
    J.methods(arp, {"runInAsyncScope": lambda this, f=UNDEF, that=UNDEF, *a: J.call(f, that, *a),
                    "bind": lambda this, f=UNDEF, *a: f, "emitDestroy": lambda this, *a: this,
                    "asyncId": lambda this, *a: 1, "triggerAsyncId": lambda this, *a: 0})
    hidden(AR, "bind", func(lambda f=UNDEF, *a: f, "bind"))
    hook = J.module({"enable": lambda *a: UNDEF, "disable": lambda *a: UNDEF})
    return J.module({"AsyncLocalStorage": ALS, "AsyncResource": AR, "createHook": lambda *a: hook,
                     "executionAsyncId": lambda *a: 1, "triggerAsyncId": lambda *a: 0,
                     "executionAsyncResource": lambda *a: J.obj()})


def make_tty(env):
    return J.module({"isatty": lambda *a: False, "ReadStream": _stream_protos(env)["R"],
                     "WriteStream": _stream_protos(env)["W"]})


def make_zlib(env):
    names = ("gzip", "gunzip", "deflate", "inflate", "deflateRaw", "inflateRaw", "unzip", "brotliCompress",
             "brotliDecompress")
    t = {}
    for n in names:
        t[n + "Sync"] = _refuse("zlib." + n + "Sync")
        t[n] = _refuse("zlib." + n)
        t["create" + n[0].upper() + n[1:]] = _refuse("zlib.create" + n[0].upper() + n[1:])
    t["constants"] = J.obj(Z_NO_FLUSH=0, Z_SYNC_FLUSH=2, Z_FINISH=4, Z_BEST_COMPRESSION=9,
                           BROTLI_PARAM_QUALITY=1)
    t["crc32"] = lambda d=UNDEF, v=UNDEF, *a: _crc32(_bytes_arg(d), 0 if v is UNDEF else int(rt.to_int(v)))
    return J.module(t)


def _crc32(data, crc=0):
    crc ^= 0xFFFFFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xEDB88320 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def make_net(env):
    def socket(*a):
        so = new_readable(env)
        J.methods(so, {"connect": lambda this, *x: this, "write": lambda this, *x: False,
                       "end": lambda this, *x: this, "setTimeout": lambda this, *x: this,
                       "setNoDelay": lambda this, *x: this, "setKeepAlive": lambda this, *x: this,
                       "ref": lambda this, *x: this, "unref": lambda this, *x: this,
                       "address": lambda this, *x: J.obj()})
        err = J.error("Error", "connect ECONNREFUSED: SnakeyOS no da sockets de red a las aplicaciones Electron",
                      code="ECONNREFUSED", syscall="connect")
        _later(env, lambda: ee_emit(so, "error", err) if B.ee_count(so, "error") else env.log("warn", s(
            err.get("message"))))
        return so

    def is_ip(v=UNDEF, *a):
        t = s(v)
        parts = t.split(".")
        if len(parts) == 4 and all(p.isdigit() and int(p) < 256 for p in parts):
            return 4
        if ":" in t and all(c in "0123456789abcdefABCDEF:." for c in t):
            return 6
        return 0
    return J.module({"createConnection": socket, "connect": socket, "Socket": J.klass("Socket", lambda this,
                                                                                     *a: None)[0],
                     "createServer": lambda *a: make_http(env, "http").get("createServer").info.code(None, UNDEF),
                     "isIP": is_ip, "isIPv4": lambda v=UNDEF, *a: is_ip(v) == 4,
                     "isIPv6": lambda v=UNDEF, *a: is_ip(v) == 6, "Server": J.klass("Server", lambda this,
                                                                                     *a: None)[0],
                     "BlockList": J.klass("BlockList", lambda this, *a: None)[0]})


def make_dns(env):
    def resolve_host(host):
        try:
            import socket
            info = socket.getaddrinfo(host, 80)
            return info[0][-1][0]
        except Exception:
            return None

    def lookup(host=UNDEF, o=UNDEF, cb=UNDEF, *a):
        if isinstance(o, JSFunction):
            cb = o
        ip = resolve_host(s(host))
        if ip is None:
            err = J.error("Error", "getaddrinfo ENOTFOUND " + s(host), code="ENOTFOUND", hostname=s(host))
            _later(env, lambda: env.guard(cb, UNDEF, err))
        else:
            _later(env, lambda: env.guard(cb, UNDEF, None, ip, 4))
        return UNDEF

    def p_lookup(host=UNDEF, *a):
        ip = resolve_host(s(host))
        if ip is None:
            return J.rejected(J.error("Error", "getaddrinfo ENOTFOUND " + s(host), code="ENOTFOUND"))
        return J.resolved(J.obj(address=ip, family=4))
    return J.module({"lookup": lookup, "promises": J.module({"lookup": p_lookup,
                                                             "setDefaultResultOrder": lambda *a: UNDEF}),
                     "setDefaultResultOrder": lambda *a: UNDEF, "getServers": lambda *a: JSArray([]),
                     "resolve": lambda *a: [J.call(x, UNDEF, J.error("Error", "dns.resolve no disponible"))
                                            for x in a if isinstance(x, JSFunction)] and UNDEF})


def make_dgram(env):
    def create(*a):
        so = new_emitter(env)
        J.methods(so, {"bind": lambda this, *x: this, "send": lambda this, *x: UNDEF,
                       "close": lambda this, *x: UNDEF, "address": lambda this, *x: J.obj(),
                       "setBroadcast": lambda this, *x: UNDEF, "unref": lambda this, *x: this})
        return so
    return J.module({"createSocket": create})


def make_diag(env):
    def channel(name=UNDEF, *a):
        return J.module({"publish": lambda *x: UNDEF, "subscribe": lambda *x: UNDEF,
                         "unsubscribe": lambda *x: False, "hasSubscribers": False, "name": name,
                         "bindStore": lambda *x: UNDEF, "runStores": lambda d=UNDEF, f=UNDEF, *x: J.call(f, UNDEF)})
    return J.module({"channel": channel, "subscribe": lambda *a: UNDEF, "unsubscribe": lambda *a: False,
                     "hasSubscribers": lambda *a: False,
                     "tracingChannel": lambda *a: J.module({
                         "traceSync": lambda f=UNDEF, c=UNDEF, that=UNDEF, *x: J.call(f, that, *x),
                         "tracePromise": lambda f=UNDEF, c=UNDEF, that=UNDEF, *x: J.call(f, that, *x),
                         "subscribe": lambda *x: UNDEF, "hasSubscribers": False})})


def make_inspector(env):
    return J.module({"open": lambda *a: UNDEF, "close": lambda *a: UNDEF, "url": lambda *a: UNDEF,
                     "waitForDebugger": lambda *a: UNDEF, "console": env.builtin("console"),
                     "Session": J.klass("Session", lambda this, *a: None, env.builtin("events").get("prototype"))[0]})


def make_cluster(env):
    c = new_emitter(env)
    for k, v in (("isPrimary", True), ("isMaster", True), ("isWorker", False), ("workers", J.obj())):
        c.define(k, v)
    method(c, "fork", lambda this, *a: _refuse("cluster.fork")())
    method(c, "setupPrimary", lambda this, *a: UNDEF)
    return c


def make_http2(env):
    return J.module({"connect": _refuse("http2.connect"), "createServer": _refuse("http2.createServer"),
                     "createSecureServer": _refuse("http2.createSecureServer"), "constants": J.obj()})


def make_punycode(env):
    return J.module({"toASCII": lambda v=UNDEF, *a: s(v), "toUnicode": lambda v=UNDEF, *a: s(v),
                     "encode": lambda v=UNDEF, *a: s(v), "decode": lambda v=UNDEF, *a: s(v)})


def make_trace(env):
    return J.module({"createTracing": lambda *a: J.module({"enable": lambda *x: UNDEF, "disable": lambda *x: UNDEF}),
                     "getEnabledCategories": lambda *a: UNDEF})
