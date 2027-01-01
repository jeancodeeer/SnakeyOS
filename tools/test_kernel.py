"""Kernel-side promises, checked on the running system (in QEMU): the pixel
primitives and their Python fallback, an app stuck in a loop, safe saving on a
full disk, and what a power cut leaves behind.

    python tools/test_kernel.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402
from run import make_disk  # noqa: E402

check = T.check


STUCK = '''
import time
from desktop import watchdog
from desktop.wm import App
watchdog.LIMIT = 4
class Stuck(App):
    title = "Atascada"
    size = (300, 200)
    def draw(self, s):
        s.fill((255, 255, 255))
    def tick(self, now):
        while True:
            pass
launch('calc')
on_ui(lambda: W.open(Stuck), 3000)
time.sleep_ms(10000)
say("RESULT", [w.title for w in W.windows], on_ui(lambda: 1, 5000))
'''


def desktop_checks(work):
    (work / "stuck.py").write_text(STUCK)
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "shot.py"), str(work), str(work / "stuck.py")],
                         capture_output=True, text=True, timeout=600).stdout
    check("an app stuck in a loop is closed and the desktop goes on",
          "RESULT ['Calculadora'] 1" in out, out[-1500:])


def main():
    desktop_checks(Path(tempfile.mkdtemp(prefix="snakey-w-")))
    disk = Path(tempfile.mkdtemp(prefix="snakey-k-")) / "disk.img"
    m = T.Machine(make_disk(disk, fresh=True))
    try:
        m.until(T.PROMPT, 120)

        def run(line, timeout=60):
            return m.cmd(line, timeout)

        run("import _gfx, _kernel")
        check("the kernel has the pixel primitives", "True" in run("_gfx.KERNEL"))
        run("def dot():\n a = bytearray(9*9*4); a[160:164] = b'\\xff\\xff\\xff\\xff'; return a\n")
        for name in ("blur", "py_blur"):
            said = run("a = dot(); _gfx.%s(a, 9, 9, 0, 0, 9, 9, 1, 1)" % name)
            out = run("print('mid', a[160], a[124], a[0])")
            check("%s spreads a dot to its neighbours only" % name, "mid 28 28 0" in out, said + out)

        # safe saving: a full disk leaves the old file whole
        run("import safeio")
        run("safeio.write('/disk/keep', 'old contents')")
        run("def fill():\n try:\n  with open('/disk/big', 'wb') as f:\n   while True: f.write(bytearray(65536))\n"
            " except OSError as e: print('full', e)\n")
        out = run("fill()", 600)
        check("the disk fills up with an error, not a hang", "full" in out, out)
        out = run("try:\n safeio.write('/disk/keep', 'x' * 100000)\nexcept OSError:\n print('refused')\n")
        check("saving on a full disk is refused", "refused" in out, out)
        out = run("print(open('/disk/keep').read())")
        check("... and the old contents are still there", "old contents" in out, out)
        run("import os; os.remove('/disk/big')")

        # a power cut in the middle of saves
        m.send(b"i = 0\r")
        m.until(T.PROMPT, 30)
        run("def churn():\n i = 0\n while True:\n  i += 1; safeio.write('/disk/keep', 'v%06d;' % i * 200)\n"
            "  if i == 5: print('GO' + 'ING')\n")
        m.send(b"churn()\r")
        m.until(b"GOING", 120)
    finally:
        m.proc.kill()                    # the power cut
        m.proc.wait()

    m = T.Machine(disk)
    try:
        boot = m.until(T.PROMPT, 120).decode(errors="replace")
        check("after the cut: the disk says it was not closed", "not closed properly" in boot, boot[-600:])
        m.cmd("import safeio; safeio.recover('/disk/keep')")
        out = m.cmd("s = open('/disk/keep').read(); print('whole', len(s), s == s[:8] * 200 or s == 'old contents')")
        check("after the cut: the file is one complete version", "True" in out, out)
        m.send(b"poweroff()\r")
        m.proc.wait(60)
        check("poweroff() turns the machine off", m.proc.poll() is not None)
    finally:
        m.proc.kill()

    m = T.Machine(disk)
    try:
        boot = m.until(T.PROMPT, 120).decode(errors="replace")
        check("after a proper power off: no warning", "not closed properly" not in boot)
    finally:
        m.proc.kill()
    print("\n%d/%d kernel checks passed" % (sum(T.CHECKS), len(T.CHECKS)))
    return 0 if all(T.CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
