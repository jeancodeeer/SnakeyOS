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
# archives
from desktop import archives as A
z = "/disk/_t/z"
os.mkdir(z); os.mkdir(z + "/in"); os.mkdir(z + "/in/dir"); os.mkdir(z + "/out")
put(z + "/in/dir/big.bin", big); put(z + "/in/dir/a.txt", b"hola")
for nm in ("p.zip", "p.tar"):
    j = A.create_job([z + "/in/dir"], z + "/" + nm).run()
    k = A.extract_job(z + "/" + nm, z + "/out").run()
    got = k.made[0] if k.made else ""
    check(nm + " round trip", not j.errors and not k.errors and get(got + "/dir/big.bin") == big and get(got + "/dir/a.txt") == b"hola", (j.errors, k.errors))
import binascii, struct
put(z + "/gz.txt.gz", binascii.a2b_base64("H4sIAAAAAAAC/8vIz0nkAgB4rdvRBQAAAA=="))
k = A.extract_job(z + "/gz.txt.gz", z + "/out").run()
check(".gz", get(z + "/out/gz.txt") == b"hola\n", (k.errors, os.listdir(z + "/out")))
data = get(z + "/p.zip")
before = sorted(os.listdir(z + "/out"))
put(z + "/bad.zip", data[:200] + b"XXXX" + data[204:])
k = A.extract_job(z + "/bad.zip", z + "/out").run()
check("a damaged zip leaves nothing", k.errors and sorted(os.listdir(z + "/out")) == before, (k.errors, os.listdir(z + "/out")))
put(z + "/evil.zip", data.replace(b"dir/a.txt", b"../../a.x"))
k = A.extract_job(z + "/evil.zip", z + "/out").run()
check("a zip cannot write outside", k.errors and not F.exists("/disk/_t/a.x") and sorted(os.listdir(z + "/out")) == before, k.errors)
wipe("/disk/_t"); wipe("/_t")
say("TOTAL %d/%d" % (n[0], n[0] + n[1]))
'''

UI = r'''
import os
from desktop import fileops as F, places as P, clipboard
from desktop.apps import files as FM
n=[0,0]
def check(name, ok, extra=""):
    n[0 if ok else 1]+=1
    say(("ok   " if ok else "FAIL ")+name+("" if ok else "  "+str(extra)))
def put(p, data):
    with open(p,"wb") as f: f.write(data)
def get(p):
    try:
        with open(p,"rb") as f: return f.read()
    except OSError: return None
def idle(ms=900):
    time.sleep_ms(ms)
    while F.RUNNING: time.sleep_ms(100)
    time.sleep_ms(500)
P.ensure()
D="/disk/Documentos/Demo"
os.mkdir(D); os.mkdir(D+"/Proyectos"); os.mkdir(D+"/Proyectos/viejo")
for nm, data in (("Informe trimestral de ventas.docx", b"x"*3000), ("notas.txt", b"hola"), ("lista.csv", b"a,b\n1,2\n"), ("saludo.py", b"print(1)\n")):
    put(D+"/"+nm, data)
for nm in ("montanas.jpg","snakeyos.jpg","estrella.png"):
    put(D+"/"+nm, get("/share/images/"+nm))
put(D+"/Proyectos/viejo/secreto-notas.md", b"z")
put(D+"/.oculto", b"z")
w = launch("files", D)
app = w.app
idle(3500)
for i in range(40):
    if len([v for v in FM._thumbs.values() if v])>=3: break
    time.sleep_ms(250)
def names(): return [e.name for e in app.entries]
def center(name, win=None):
    a = (win or w).app
    i = [e.name for e in a.entries].index(name)
    c = a.cell(i)
    return r.at(win or w, c.centerx, c.centery)
def click(name, **k): r.click(*center(name), **k)
def mod(code, down): r._hit(code, 0, down)
CTRL, SHIFT = 0x1D, 0x2A
check("folders first, hidden not shown", names()[0]=="Proyectos" and ".oculto" not in names(), names())
check("thumbnails made", len([v for v in FM._thumbs.values() if v])==3, len(FM._thumbs))
shot("grid")
click("lista.csv"); mod(CTRL,True); click("notas.txt"); mod(CTRL,False)
check("ctrl+click adds", [e.name for e in app.selected()]==["lista.csv","notas.txt"], [e.name for e in app.selected()])
time.sleep_ms(600)
click("estrella.png"); mod(SHIFT,True); click("montanas.jpg"); mod(SHIFT,False)
s=[e.name for e in app.selected()]
check("shift+click selects a range", s==names()[names().index("estrella.png"):names().index("montanas.jpg")+1], s)
# rubber band from empty space
a=app.area()
r.drag([r.at(w, a.right-30, a.bottom-10), r.at(w, a.x+20, a.y+20)], 500)
time.sleep_ms(500)
check("rubber band selects", len(app.selected())==len(app.entries), len(app.selected()))
r.press("esc"); time.sleep_ms(300)
# copy and paste in a subfolder
click("notas.txt"); r.combo("ctrl","c"); time.sleep_ms(500)
check("ctrl+c copies and the desktop lives", clipboard.get_files()[0]==[D+"/notas.txt"] and W.running, clipboard.get_files())
time.sleep_ms(500)
click("Proyectos", double=True); idle()
check("double click enters", app.path==D+"/Proyectos", app.path)
r.combo("ctrl","v"); idle()
check("copy and paste", get(D+"/Proyectos/notas.txt")==b"hola", os.listdir(D+"/Proyectos"))
r.combo("ctrl","z"); idle()
check("undo paste", get(D+"/Proyectos/notas.txt") is None)
r.combo("alt","left"); idle()
check("back", app.path==D, app.path)
# drag to a folder
x0,y0=center("lista.csv"); x1,y1=center("Proyectos")
r.drag([(x0,y0),(x1,y1)], 600); idle()
check("drag into a folder moves", get(D+"/Proyectos/lista.csv") is not None and get(D+"/lista.csv") is None, os.listdir(D))
r.combo("ctrl","z"); idle()
check("undo move", get(D+"/lista.csv") is not None)
# rename, new folder
click("notas.txt"); r.press("f2"); time.sleep_ms(600); r.type("apuntes"); 
for _ in range(1): pass
r.press("enter"); idle()
check("rename with F2", "apuntes.txt" in names() and "notas.txt" not in names(), names())
r.combo("ctrl","z"); idle()
check("undo rename", "notas.txt" in names(), names())
r.combo("ctrl","n"); time.sleep_ms(600); r.press("enter"); idle()
check("new folder", "Carpeta nueva" in names(), names())
# trash, restore
P.empty_trash()
click("notas.txt"); r.press("delete"); idle()
check("delete goes to the trash", "notas.txt" not in names() and "notas.txt" in P.trash_items(), P.trash_items())
r.click(*r.at(w, 70, app.side[6][1]+13)); idle()
check("trash in the side bar", app.path==P.trash(), app.path)
shot("trash")
click("notas.txt", button=3); time.sleep_ms(500)
shot("trashmenu")
m=W.menu
it=[(i,rc) for i,rc in m.rows() if i and i[0]=="Restaurar"][0]
r.click(it[1].centerx, it[1].centery); idle()
check("restore from the menu", get(D+"/notas.txt")==b"hola" and P.trash_items()==[], P.trash_items())
r.combo("alt","left"); idle()
# hidden, sort, view
r.combo("ctrl","h"); idle()
check("ctrl+h shows hidden", ".oculto" in names(), names())
r.combo("ctrl","h"); idle()
r.combo("ctrl","2"); idle()
check("ctrl+2 is the list view", app.view=="list")
x=[c for c in app.columns() if c[0]=="size"][0]
r.click(*r.at(w, x[2]+20, app.area().y-12)); time.sleep_ms(500)
files=[e.size for e in app.entries if not e.isdir]
check("sort by size", app.sort=="size" and files==sorted(files), files)
shot("list")
# search
r.combo("ctrl","f"); r.type("notas"); time.sleep_ms(500)
check("typing filters", names()==["notas.txt"], names())
r.press("enter"); idle(1500)
check("enter searches subfolders", "Proyectos/viejo/secreto-notas.md" in names(), names())
shot("search")
r.press("esc"); idle()
app.sort_by("name", False)
# tabs
r.combo("ctrl","t"); idle()
r.click(*r.at(w, 70, app.side[2][1]+13)); idle()
check("tabs keep their own folder", len(app.tabs)==2 and app.tabs[0].path==D and app.path==P.path("Documentos"), [t.path for t in app.tabs])
click("Demo", button=3); time.sleep_ms(500)
shot("menu")
r.press("esc"); time.sleep_ms(300)
r.combo("ctrl","w"); idle()
check("close tab", len(app.tabs)==1 and app.path==D, app.path)
# conflict dialog
put("/disk/Descargas/notas.txt", b"otro")
clipboard.set_files(["/disk/Descargas/notas.txt"])
r.combo("ctrl","v"); time.sleep_ms(1500)
jw=W.top()
check("a taken name asks", jw is not w and jw.app.state=="ask", getattr(jw.app,"state",None))
shot("conflict")
check("nothing is touched while it asks", get(D+"/notas.txt")==b"hola")
r.button(jw, "Conservar ambos"); idle()
check("keep both from the dialog", get(D+"/notas.txt")==b"hola" and len([x for x in names() if x.startswith("notas")])==2 and jw not in W.windows, names())
click("notas.txt"); r.combo("alt","enter"); time.sleep_ms(1500)
pw=W.top()
check("properties", pw.app.__class__.__name__=="PropsWindow" and pw.app.total==4, getattr(pw.app,"total",None))
shot("props")
r.close(pw)
# shift+delete asks first
time.sleep_ms(500)
click("saludo.py"); r.combo("shift","delete"); time.sleep_ms(700)
check("shift+delete confirms", W.dialog is not None and get(D+"/saludo.py") is not None)
r.press("esc"); idle()
check("cancel keeps it", get(D+"/saludo.py") is not None)
say("TOTAL %d/%d" % (n[0], n[0]+n[1]))
'''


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
