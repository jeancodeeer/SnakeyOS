"""Installer checks: disks with someone's data are left alone at start, the window
installs only after typing the word, and the disk then starts on its own.

    python tools/test_installer.py [folder for the pictures]

Needs grub-mkimage (tools/mkinstall.py) and, for the UEFI check, OVMF.
"""
import hashlib
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import mkinstall  # noqa: E402
import mkfs  # noqa: E402
import test as T  # noqa: E402

OVMF = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
SCENARIO = r'''
def check(name, ok, more=""):
    say(("PASS  " if ok else "FAIL  ") + name, "" if ok else more)
def page(name, secs=20):
    for _ in range(secs * 10):
        if app.page == name:
            r.wait(400)
            return True
        time.sleep_ms(100)
    return False
def pick(want):
    for k, (p, row) in enumerate(app.rows()):
        if (row is None) == (want is None) and (row is None or want(row)):
            b = app.row_rect(k); r.click_in(w, b.centerx, b.centery); r.wait(300)
            return True
    return False
'''
FINISH = r'''
check("it starts", app.page == "working", app.page + app.error)
on_ui(lambda: W.close(w)); check("the window stays while it works", w in W.windows)
shot(NAME + "-instalando")
check("installed", page("done", 200), app.page + " " + app.error)
app.restart_at = None
shot(NAME + "-listo")
'''
WHOLE = SCENARIO + r'''
NAME = "entero"
w = W.top(); app = w.app
check("the installer's own screen opens", app.page == "hello" and app.alone, app.page)
shot("inicio")
r.button(w, "Instalar ahora")
check("it finds the disk", page("disks") and len(app.plans) == 1, app.page + app.error)
pick(None); r.button(w, "Usar el disco entero"); r.wait(300); shot("disco-entero")
r.button(w, "Siguiente"); check("it shows what will happen", page("confirm"), app.page + app.error)
shot("confirmar")
if app.field:
    r.type("borrar", 30); r.button(w, "Instalar"); r.wait(600)
    check("another word does not start it", app.page == "confirm", app.page)
    r.type("BORRAR", 30)                       # the field is ready to be typed over
r.button(w, "Instalar"); r.wait(1500)
''' + FINISH
BESIDE = SCENARIO + r'''
NAME = "junto"
w = launch("installer"); app = w.app
check("it reads the partitions", page("disks") and [x.kind for x in app.plans[0].parts] == [7, 6], app.page + app.error)
plan = app.plans[0]
pick(lambda x: x.n == 2); r.button(w, "Eliminar"); r.wait(300)
check("deleting is only a plan", len(plan.parts) == 1 and app.sel is None)
r.button(w, "Actualizar"); page("disks"); r.wait(800); plan = app.plans[0]
check("and reading again forgets it", len(plan.parts) == 2)
pick(lambda x: not x.n); shot("particiones")
r.button(w, "Nueva…"); r.wait(500); r.type("300", 40); r.press("enter"); r.wait(500)
check("a new partition of 300 MB", app.sel and app.sel[1] and app.sel[1].count == 300 << 11, app.error)
shot("nueva")
r.button(w, "Siguiente"); check("nothing is lost: no word asked", page("confirm") and app.field is None, app.error)
shot("resumen")
r.button(w, "Instalar"); r.wait(1500)
''' + FINISH


def blank(path, mib=256):
    path.unlink(missing_ok=True)
    with open(path, "wb") as f:
        f.truncate(mib << 20)
    return path


def foreign(tmp):
    """A disk as ext4 leaves it: nothing in its first 1024 bytes, data after them."""
    d = blank(tmp / "ext4.img", 64)
    if subprocess.run(["which", "mkfs.ext4"], capture_output=True).returncode == 0:
        subprocess.run(["mkfs.ext4", "-q", "-F", str(d)], check=True)
    else:
        with open(d, "r+b") as f:
            f.seek(1024 + 56)
            f.write(b"\x53\xef")
    before = hashlib.sha256(d.read_bytes()).hexdigest()
    m = T.Machine(d)
    try:
        out = m.until(T.PROMPT, 90).decode(errors="replace")
    finally:
        m.close()
    T.check("a Linux disk with an empty first sector is not formatted at start",
            hashlib.sha256(d.read_bytes()).hexdigest() == before and "not FAT" in out, out[-600:])


WINDOWS = bytes.fromhex("31c08ed8be167cac84c07406baf803eeebf5f4ebfd90") + b"FAKE WINDOWS STARTED\r\n\0"


def shared(tmp):
    """An MBR disk with a 'Windows' (a boot sector that says so on the serial port), a
    FAT partition with data, and free space."""
    d = blank(tmp / "junto.img", 640)
    parts = [(0x80, 0x07, 2048, 100 << 11), (0, 0x06, 2048 + (100 << 11), 64 << 11)]
    with open(d, "r+b") as f:
        f.seek(440)
        f.write(b"WDSK\0\0")
        for i, (flag, kind, start, count) in enumerate(parts):
            f.seek(446 + 16 * i)
            f.write(struct.pack("<B3sB3sII", flag, b"\xfe\xff\xff", kind, b"\xfe\xff\xff", start, count))
        f.seek(510)
        f.write(b"\x55\xaa")
        f.seek(2048 * 512)
        f.write(WINDOWS + bytes(510 - len(WINDOWS)) + b"\x55\xaa" + os.urandom(3 << 20))
        f.seek(parts[1][2] * 512)
        f.write(b"\xeb\x3c\x90OTHERDSK" + os.urandom(2 << 20))
    return d, parts


def area(disk, start, count):
    with open(disk, "rb") as f:
        f.seek(start * 512)
        return hashlib.sha256(f.read(count * 512)).hexdigest()


def starts(disk, name, extra=(), secs=100, want=("sobre PyKernel", "mounted at /disk"), keys=()):
    log, mon = disk.with_suffix(".log"), disk.with_suffix(".mon")
    p = subprocess.Popen(["qemu-system-x86_64", "-m", "1024", "-display", "none", "-serial", "file:%s" % log,
                          "-monitor", "unix:%s,server,nowait" % mon,
                          "-no-reboot", "-drive", "file=%s,format=raw,if=ide" % disk] + list(extra))
    end, out = time.time() + secs, ""
    try:
        if keys:
            time.sleep(5)
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(str(mon))
                for k in keys:
                    s.sendall(b"sendkey %s\n" % k.encode())
                    time.sleep(0.5)
        while time.time() < end and not all(x in out for x in want):
            time.sleep(1)
            out = log.read_text(errors="replace") if log.exists() else ""
    finally:
        p.kill()
        p.wait()
    T.check(name, all(x in out for x in want), out[-500:])


def use(tmp, shots, name, code, disk, extra=()):
    """Run a scenario in SnakeyOS with this disk, and count its checks."""
    f = tmp / (name + ".py")
    f.write_text(code, encoding="utf-8")
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "shot.py"), str(shots), str(f), "--disk", str(disk),
                          "--set", "bienvenida=false", "--timeout", "330"] + list(extra), capture_output=True, text=True)
    lines = [ln.strip().lstrip("| ") for ln in run.stdout.splitlines()]
    seen = [ln for ln in lines if ln.startswith(("PASS", "FAIL"))]
    for ln in seen:
        T.check(name + ": " + ln[6:], ln.startswith("PASS"))
    T.check(name + ": it got to the end", any("installed" in ln for ln in seen), run.stdout[-1500:])


def main():
    if not mkinstall.make(ROOT / "build" / "install"):
        print("SKIP: no GRUB here")
        return
    mkfs.pack(ROOT / "pyfs", ROOT / "build" / "pyfs.img")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        shots = Path(sys.argv[1]) if len(sys.argv) > 1 else tmp / "shots"
        foreign(tmp)
        both, parts = shared(tmp)
        before = [area(both, s, n) for _, _, s, n in parts]
        use(tmp, shots, "beside", BESIDE, both)
        T.check("beside: the other partitions are untouched", [area(both, s, n) for _, _, s, n in parts] == before)
        mbr = both.read_bytes()[:512]
        T.check("beside: their places in the table and the disk's number too", mbr[440:444] == b"WDSK" and all(
            mbr[450 + 16 * i] == k and struct.unpack_from("<II", mbr, 454 + 16 * i) == (s, n)
            for i, (_, k, s, n) in enumerate(parts)))
        disk = blank(tmp / "pc.img")
        use(tmp, shots, "whole", WHOLE, disk, ("--setup",))
        again, copy = tmp / "junto2.img", tmp / "pc-uefi.img"
        again.write_bytes(both.read_bytes())
        copy.write_bytes(disk.read_bytes())
        starts(disk, "whole: the disk starts SnakeyOS on its own (BIOS)")
        if OVMF.is_file():
            starts(copy, "whole: the disk starts SnakeyOS on its own (UEFI)",
                   ("-drive", "if=pflash,format=raw,readonly=on,file=%s" % OVMF))
        starts(both, "beside: SnakeyOS starts by itself and finds its partition")
        starts(again, "beside: the start menu starts the other system", want=("FAKE WINDOWS STARTED",), secs=30,
               keys=("down", "ret"))
    print("\n%d/%d installer checks passed" % (sum(T.CHECKS), len(T.CHECKS)))
    sys.exit(0 if all(T.CHECKS) else 1)


if __name__ == "__main__":
    main()
