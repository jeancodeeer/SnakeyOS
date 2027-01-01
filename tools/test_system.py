"""System tools checks inside PyKernel: passwords, crash-safe settings,
snapshots and the resolution trial left by a power cut.

    python tools/test_system.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402
from run import make_disk  # noqa: E402

GUEST = r'''
import os
from kernel import users
from pyos import config, snapshots as S
def ok(name, value):
    print("@@%s %s@@" % ("PASS" if value else "FAIL", name))
h = users.hash_password("abc")
ok("password: salted hash with rounds", h.split("$")[0] == "4000" and h != users.hash_password("abc"))
ok("password: right and wrong", users.check_password("abc", h) and not users.check_password("abd", h))
ok("password: old format still works", users.check_password("abc", "00$" + __import__("binascii").hexlify(users._pbkdf2("abc", b"\x00", 2000)).decode()))
ok("password: damaged entry refused", not users.check_password("abc", "zz$zz"))
try:
    users.useradd("a:b")
    ok("account names are checked", False)
except ValueError:
    ok("account names are checked", True)
config.set("x", 1)
config.set("x", 2)
with open(config.PATH, "w") as f:
    f.write("{broken")
with open(config.PATH + ".tmp", "w") as f:
    f.write('{"x": 3}')
config._values = None
ok("settings: a cut-off save is recovered", config.get("x") == 3)
config.set("x", 4)
for d in ("/disk/Documentos",):
    try:
        os.mkdir(d)
    except OSError:
        pass
def put(text):
    with open("/disk/Documentos/a.txt", "w") as f:
        f.write(text)
def read():
    with open("/disk/Documentos/a.txt") as f:
        return f.read()
put("uno")
m = S.create("prueba")
ok("snapshot: created and listed", [s["id"] for s in S.listing()] == [m["id"]])
put("dos")
config.set("x", 5)
S.restore(m["id"])
ok("snapshot: file restored", read() == "uno")
ok("snapshot: settings restored", config.get("x") == 4)
ok("snapshot: safety copy made", len(S.listing()) == 2)
os.mkdir("/disk/.instantaneas/cortada")
ok("snapshot: an unfinished one is not offered", len(S.listing()) == 2)
for s in S.listing():
    S.delete(s["id"])
ok("snapshot: deleted", S.listing() == [])
from desktop import apps
for name in ("settings", "sysmon", "snapshots", "welcome"):
    ok("app loads: " + name, apps.load(name) is not None)
'''


def main():
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "--fs"], check=True, capture_output=True)
    m = T.Machine(make_disk(ROOT / "build" / "system-disk.img", fresh=True))
    try:
        m.until(T.PROMPT, 90)
        m.cmd("f = open('/tmp_t.py', 'w'); n = f.write(%r); f.close()" % GUEST, 60)
        out = m.cmd("exec(open('/tmp_t.py').read())", 300)
        import re
        found = re.findall(r"@@(PASS|FAIL) (.*?)@@", out)
        for state, name in found:
            T.check(name, state == "PASS", out[-800:])
        T.check("all checks ran", len(found) == 16, out[-1500:])
    finally:
        m.close()
    print("%d/%d" % (sum(T.CHECKS), len(T.CHECKS)))
    return all(T.CHECKS)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
