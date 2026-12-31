"""Data safety and behaviour of Archivos, checked inside SnakeyOS (boots QEMU once).

    python tools/test_files.py [out_dir]
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SAFETY = r'''
import os
from desktop import fileops as F, places as P
n = [0, 0]
def check(name, ok, extra=""):
    n[0 if ok else 1] += 1
    say(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
def put(p, data):
    with open(p, "wb") as f:
        f.write(data)
def get(p):
    try:
        with open(p, "rb") as f:
            return f.read()
    except OSError:
        return None
def parts(d):
    return [x for x in os.listdir(d) if x.startswith(".~")]
def wipe(p):
    if F.exists(p):
        P.remove(p)
def job(*a, **k):
    return F.Job(*a, **k).run()

P.ensure()
for base in ("/disk/_t", "/_t"):
    wipe(base)
    os.mkdir(base)
a, b = "/disk/_t/a", "/disk/_t/b"
os.mkdir(a); os.mkdir(b); os.mkdir(a + "/sub")
big = bytes(range(256)) * 1024
put(a + "/uno.txt", b"uno"); put(a + "/grande.bin", big); put(a + "/sub/dos.txt", b"dos")

j = job("copy", [a + "/uno.txt", a + "/grande.bin", a + "/sub"], b)
check("copy files and folders", not j.errors and get(b + "/grande.bin") == big and get(b + "/sub/dos.txt") == b"dos", j.errors)
check("copy reports the bytes", j.done == j.total == len(big) + 6, (j.done, j.total))
j = job("copy", [a + "/uno.txt"], a)
check("paste in the same folder makes 'uno (copia).txt'", get(a + "/uno (copia).txt") == b"uno", os.listdir(a))

# the disk fills up half way
real = open
class Full:
    def __init__(self, f):
        self.f, self.n = f, 0
    def __enter__(self):
        return self
    def __exit__(self, *x):
        self.f.close()
    def write(self, d):
        self.n += len(d)
        if self.n > 100000:
            raise OSError(28)
        return self.f.write(d)
F.open = lambda p, m="r": Full(real(p, m)) if "w" in m else real(p, m)
put(b + "/grande.bin", b"viejo")
j = job("copy", [a + "/grande.bin"], b, policy="replace")
check("full disk on replace keeps the old file", get(b + "/grande.bin") == b"viejo" and not parts(b), (j.errors, os.listdir(b)))
check("full disk is explained", j.errors and "espacio" in j.errors[0][1], j.errors)
os.mkdir("/disk/_t/c")
j = job("copy", [a + "/grande.bin"], "/disk/_t/c")
check("full disk leaves no half file", os.listdir("/disk/_t/c") == [], os.listdir("/disk/_t/c"))
os.mkdir(a + "/tree"); put(a + "/tree/1", big)
j = job("move", [a + "/tree"], "/_t")
check("full disk on a move to another disk keeps the original", get(a + "/tree/1") == big and os.listdir("/_t") == [], (j.errors, os.listdir("/_t")))
del F.open

# cancel half way
class Stop(F.Job):
    def advance(self, k=0, files=0):
        F.Job.advance(self, k, files)
        if self.done > 60000:
            self.cancel = True
j = Stop("copy", [a + "/grande.bin"], "/disk/_t/c").run()
check("cancel leaves nothing", j.cancel and os.listdir("/disk/_t/c") == [], os.listdir("/disk/_t/c"))
j = Stop("move", [a + "/tree"], "/_t").run()
check("cancel of a move keeps the original", get(a + "/tree/1") == big and os.listdir("/_t") == [])

# conflicts
put(b + "/uno.txt", b"distinto")
j = job("copy", [a + "/uno.txt"], b, policy="skip")
check("skip leaves the destination", get(b + "/uno.txt") == b"distinto" and j.skipped == 1)
j = job("copy", [a + "/uno.txt"], b, policy="keep")
check("keep both", get(b + "/uno.txt") == b"distinto" and b"uno" in [get(b + "/" + x) for x in os.listdir(b) if x.startswith("uno ")], os.listdir(b))
F.UNDO.clear()
j = job("copy", [a + "/uno.txt"], b, policy="replace")
inbin = [x for x in P.trash_items() if get(P.join(P.trash(), x)) == b"distinto"]
check("replace puts the old one in the trash", get(b + "/uno.txt") == b"uno" and inbin, (j.errors, P.trash_items()))
F.undo_job().run()
check("undo of replace brings the old one back", get(b + "/uno.txt") == b"distinto", get(b + "/uno.txt"))
put(a + "/sub/tres.txt", b"tres")
j = job("copy", [a + "/sub"], b, policy="merge")
check("merge folders", get(b + "/sub/tres.txt") == b"tres" and get(b + "/sub/dos.txt") == b"dos", j.errors)
j = job("copy", [a], a + "/sub")
check("a folder cannot go inside itself", j.errors and not F.exists(a + "/sub/a"), j.errors)
j = job("move", [a], a + "/sub")
check("nor be moved inside itself", j.errors and get(a + "/uno.txt") == b"uno")

# moves, trash, restore, undo
F.UNDO.clear()
j = job("move", [a + "/uno.txt"], "/_t")
check("move to another disk", get("/_t/uno.txt") == b"uno" and not F.exists(a + "/uno.txt"), j.errors)
F.undo_job().run()
check("undo move", get(a + "/uno.txt") == b"uno" and not F.exists("/_t/uno.txt"))
j = job("trash", [a + "/uno.txt", a + "/sub"])
check("trash", not F.exists(a + "/uno.txt") and not F.exists(a + "/sub") and not j.errors, j.errors)
F.undo_job().run()
check("undo trash", get(a + "/uno.txt") == b"uno" and get(a + "/sub/dos.txt") == b"dos")
job("trash", [a + "/uno.txt"])
put(a + "/uno.txt", b"nuevo")
name = [x for x in P.trash_items() if get(P.join(P.trash(), x)) == b"uno"][0]
job("restore", [P.join(P.trash(), name)])
check("restore never overwrites", get(a + "/uno.txt") == b"nuevo" and b"uno" in [get(a + "/" + x) for x in os.listdir(a) if x.startswith("uno")], os.listdir(a))
put("/_t/ram.txt", b"ram")
job("trash", ["/_t/ram.txt"])
check("trash from another disk", not F.exists("/_t/ram.txt") and [x for x in P.trash_items() if x.startswith("ram")])
j = job("trash", [P.desktop()])
check("system folders are protected", j.errors and F.exists(P.desktop()))
P.empty_trash()
check("empty trash", P.trash_items() == [])
check("rename never overwrites", P.rename(a, "uno (copia).txt", "uno.txt") != "uno.txt" and get(a + "/uno.txt") == b"nuevo", os.listdir(a))
wipe("/disk/_t"); wipe("/_t")
say("TOTAL %d/%d" % (n[0], n[0] + n[1]))
'''

UI = ""


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="files-test-"))
    out.mkdir(parents=True, exist_ok=True)
    bad = False
    for name, code in (("safety", SAFETY), ("ui", UI)):
        if not code:
            continue
        script = out / (name + ".py")
        script.write_text(code)
        p = subprocess.run([sys.executable, str(ROOT / "tools" / "shot.py"), str(out / name), str(script)],
                           capture_output=True, text=True)
        print(p.stdout + p.stderr)
        bad = bad or p.returncode != 0 or "FAIL" in p.stdout or "TOTAL" not in p.stdout
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
