"""Use SnakeyOS from a script and photograph it: boot it in QEMU, run a scenario
inside the desktop with the robot, and save a PNG each time it calls shot().

    python tools/shot.py out_dir scenario.py [--res 1280x800] [--set tema=oscuro] [--disk path.img]
    python tools/shot.py out_dir -c "W.launch('files'); r.wait(2000); shot('files')"

The scenario is Python that runs INSIDE SnakeyOS, in a thread of its own, with:
    r           the robot (pyos/robot.py): r.click(x, y), r.type("hola"), r.combo("ctrl", "s")...
    W           the window manager (W.windows, W.top(), W.launch only through on_ui)
    launch(name, *args)   opens an app on the desktop's own thread, returns its window
    on_ui(fn)   runs fn on the desktop's thread and returns its result
    shot(name)  photographs the screen into out_dir/name.png
    say(...)    prints a line on this terminal
Errors of the desktop and of the scenario are printed; the exit code is 1 if there were any.
"""
import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import mkfs  # noqa: E402
import test as T  # noqa: E402
from run import host_path, make_disk  # noqa: E402

GUEST = '''
import time, _thread, sys, io, _kernel
from desktop import wm
from pyos.robot import Robot
r = Robot(2.0)
def say(*a):
    _kernel.serial_write((" ".join(str(x) for x in a) + "\\n").encode())
def shot(name, settle=700):
    time.sleep_ms(settle)
    end = time.ticks_add(time.ticks_ms(), 6000)       # what was asked for is on the screen
    while wm.wm.dirty and time.ticks_diff(end, time.ticks_ms()) > 0:
        time.sleep_ms(50)
    say("@@SHOT " + name + "@@")
    time.sleep_ms(1800)
def on_ui(fn, timeout=30000):
    box = []
    def work():
        try:
            box.append(fn())
        except Exception as e:
            box.append(None)
            wm.wm.error(e)
    wm.wm.later(work)
    end = time.ticks_add(time.ticks_ms(), timeout)
    while not box and time.ticks_diff(end, time.ticks_ms()) > 0:
        time.sleep_ms(30)
    return box[0] if box else None
def launch(name, *args):
    w = on_ui(lambda: wm.wm.launch(name, *args))
    time.sleep_ms(600)
    return w
def _run():
    while not getattr(wm.wm, "running", False):
        time.sleep_ms(100)
    while getattr(wm.wm, "dirty", True):             # the wallpaper is still being decoded
        time.sleep_ms(100)
    time.sleep_ms(1500)
    g = {"r": r, "W": wm.wm, "wm": wm, "launch": launch, "on_ui": on_ui, "shot": shot, "say": say, "time": time}
    try:
        with open("/tmp_scenario.py") as f:
            exec(compile(f.read(), "scenario", "exec"), g)
    except BaseException as e:
        b = io.StringIO()
        sys.print_exception(e, b)
        say("@@FAIL " + b.getvalue().replace("\\n", " | ") + "@@")
    say("@@END@@")
    wm.wm.running = False
_thread.start_new_thread(_run, ())
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("scenario", nargs="?")
    ap.add_argument("-c", dest="code")
    ap.add_argument("--res", default="1280x800")
    ap.add_argument("--set", action="append", default=[], help="a setting before the desktop starts: tema=oscuro")
    ap.add_argument("--disk", help="keep and reuse this disk image (default: a blank one)")
    ap.add_argument("--setup", action="store_true", help="the installer's own screen instead of the desktop")
    ap.add_argument("--timeout", type=float, default=300)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    code = a.code or Path(a.scenario).read_text(encoding="utf-8")

    tmp = Path(tempfile.mkdtemp(prefix="snakey-"))
    extra = tmp / "extra"                          # the scenario travels in the boot archive
    extra.mkdir()
    (extra / "tmp_scenario.py").write_text(code, encoding="utf-8")
    (extra / "tmp_guest.py").write_text(GUEST, encoding="utf-8")
    fs = ROOT / "build" / "pyfs.img"
    import os
    before = os.environ.get("PYOS_EXTRA", "")
    os.environ["PYOS_EXTRA"] = str(extra) + (os.pathsep + before if before else "")
    mkfs.pack(ROOT / "pyfs", fs)

    disk = Path(a.disk) if a.disk else tmp / "disk.img"
    m = T.Machine(make_disk(disk))
    bad, shots = [], 0
    try:
        m.until(T.PROMPT, 120)
        settings = [("resolucion", a.res)] + [tuple(s.split("=", 1)) for s in a.set]
        for k, v in settings:
            value = {"true": True, "false": False}.get(v, int(v) if v.isdigit() else v)
            m.cmd("from pyos import config; config.set(%r, %r)" % (k, value), 30)
        m.cmd("exec(open('/tmp_guest.py').read())", 30)
        m.send(b"from desktop import setup; setup.run()\r" if a.setup else b"desktop\r")
        end, buf = time.time() + a.timeout, ""
        while "@@END@@" not in buf:
            try:
                buf += m.until(b"\n", max(1, end - time.time())).decode(errors="replace")
            except TimeoutError:
                bad.append("timeout")
                break
            hit = re.search(r"@@SHOT (.+?)@@", buf)
            if hit:
                ppm = tmp / "s.ppm"
                m.monitor("screendump " + host_path(ppm), pause=0.2)
                T.ppm_to_png(ppm, out / (hit.group(1) + ".png"))
                shots += 1
                print("shot", out / (hit.group(1) + ".png"), flush=True)
                buf = buf[hit.end():]
                continue
            line = buf.rstrip("\n").splitlines()[-1] if buf.strip() else ""
            if "@@FAIL" in line:
                bad.append(line)
            if line.strip():
                print("  |", line, flush=True)
            buf = "" if "@@END@@" not in buf else buf
        if "timeout" not in bad:
            m.until(T.PROMPT, 60)
            time.sleep(1)
            m.cmd("", 20)
            log = m.cmd("[l for l in log.lines() if 'desktop:' in l]", 30)
            if "[]" not in log:
                bad.append(log)
    finally:
        m.close()
        if before:
            os.environ["PYOS_EXTRA"] = before
        else:
            os.environ.pop("PYOS_EXTRA", None)
        mkfs.pack(ROOT / "pyfs", fs)               # leave the boot archive without the scenario
    for b in bad:
        print("ERROR", b)
    print("%d shots, %d errors" % (shots, len(bad)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
