# Users, groups and passwords.
#
# Accounts live in /disk/etc/passwd (so they survive power-off), one per
# line:  name:uid:gid:home:salt$hash:full name
# Passwords are stored as PBKDF2-HMAC-SHA256 hashes, never in clear text.
import hashlib
import binascii
import os

PASSWD = "/disk/etc/passwd"
ITERATIONS = 4000
OLD_ITERATIONS = 2000
_accounts = None
current_uid = 0

try:
    PermissionError
except NameError:                                 # MicroPython has no PermissionError of its own
    class PermissionError(OSError):
        pass


def _pbkdf2(password, salt, iterations=ITERATIONS):
    import crypto
    key = password.encode()
    u = crypto.hmac("sha256", key, salt + b"\x00\x00\x00\x01")
    out = bytearray(u)
    for _ in range(iterations - 1):
        u = crypto.hmac("sha256", key, u)
        for i in range(32):
            out[i] ^= u[i]
    return bytes(out)


def hash_password(password):
    """"iterations$salt$digest"; hashes made before this format are "salt$digest"."""
    from crypto import random_bytes
    salt = random_bytes(16)
    return "%d$%s$%s" % (ITERATIONS, binascii.hexlify(salt).decode(),
                         binascii.hexlify(_pbkdf2(password, salt)).decode())


def _same(a, b):
    """Compare without stopping at the first difference (no timing clue)."""
    diff = len(a) ^ len(b)
    for x, y in zip(a, b):
        diff |= ord(x) ^ ord(y)
    return diff == 0


def check_password(password, stored):
    if not stored:
        return True                               # account without a password
    parts = stored.split("$")
    try:
        iterations = int(parts[0]) if len(parts) == 3 else OLD_ITERATIONS
        salt, digest = parts[-2], parts[-1]
        made = binascii.hexlify(_pbkdf2(password, binascii.unhexlify(salt), iterations)).decode()
    except (ValueError, IndexError):
        return False                              # a damaged entry lets nobody in
    return _same(made, digest)


def accounts():
    global _accounts
    if _accounts is None:
        _accounts = {"root": {"uid": 0, "gid": 0, "home": "/", "hash": "", "gecos": "administrator"}}
        try:
            try:
                os.stat(PASSWD)
                path = PASSWD
            except OSError:
                path = PASSWD + ".tmp"             # cut off between remove and rename
            with open(path) as f:
                for line in f:
                    parts = line.rstrip("\n").split(":")
                    if len(parts) >= 6:
                        _accounts[parts[0]] = {"uid": int(parts[1]), "gid": int(parts[2]), "home": parts[3],
                                               "hash": parts[4], "gecos": parts[5]}
        except OSError:
            pass
    return _accounts


def save():
    try:
        os.mkdir("/disk/etc")
    except OSError:
        pass
    text = "".join("%s:%d:%d:%s:%s:%s\n" % (name, a["uid"], a["gid"], a["home"], a["hash"], a["gecos"])
                   for name, a in accounts().items())
    with open(PASSWD + ".tmp", "w") as f:     # never leave half a password file behind
        f.write(text)
    try:
        os.rename(PASSWD + ".tmp", PASSWD)
    except OSError:
        os.remove(PASSWD)
        os.rename(PASSWD + ".tmp", PASSWD)


def name_of(uid):
    for name, a in accounts().items():
        if a["uid"] == uid:
            return name
    return str(uid)


def useradd(name, password="", gecos=""):
    acc = accounts()
    if not name or name[0] in ".-" or len(name) > 32 or \
            not all(c.isalpha() or c.isdigit() or c in "._-" for c in name):
        raise ValueError("nombre no válido: usa letras, números, punto, guion y _")
    if ":" in gecos or "\n" in gecos:
        raise ValueError("el nombre completo no puede llevar : ni saltos de línea")
    if name in acc:
        raise ValueError("ya existe la cuenta " + name)
    uid = max(a["uid"] for a in acc.values()) + 1
    uid = max(uid, 1000)
    home = "/disk/home/" + name
    for d in ("/disk/home", home):
        try:
            os.mkdir(d)
        except OSError:
            pass
    acc[name] = {"uid": uid, "gid": uid, "home": home, "hash": hash_password(password) if password else "",
                 "gecos": gecos}
    save()
    return uid


def userdel(name):
    if name == "root":
        raise ValueError("root cannot be removed")
    accounts().pop(name)
    save()


def passwd(name, password):
    accounts()[name]["hash"] = hash_password(password) if password else ""
    save()


def authenticate(name, password):
    a = accounts().get(name)
    return a is not None and check_password(password, a["hash"])


def login(name, password):
    """Become `name` for this console: sets $USER, $HOME and the uid."""
    global current_uid
    if not authenticate(name, password):
        raise PermissionError("login incorrect")
    a = accounts()[name]
    current_uid = a["uid"]
    from kernel import proc
    p = proc.current()
    p.uid = a["uid"]
    p.env.update(USER=name, HOME=a["home"])
    return a


def whoami():
    from kernel import proc
    return name_of(proc.current().uid)


def is_root():
    from kernel import proc
    return proc.current().uid == 0


def require_root():
    if not is_root():
        raise PermissionError("you need to be root (su('root'))")


def is_admin(name=None):
    """root, or an account marked "administrador" (the first one SnakeyOS creates is)."""
    name = name or whoami()
    a = accounts().get(name)
    return name == "root" or (a is not None and "administrador" in a["gecos"])


def require_admin():
    if not is_admin():
        raise PermissionError("hace falta una cuenta de administrador")
