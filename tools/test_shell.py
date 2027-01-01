"""Shell checks: the application menu, Alt+Tab, workspaces, tiling, resizing, panels and
the dock's menu, used with the robot's mouse and keyboard.

    python tools/test_shell.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCENARIO = r'''
from pyos import settings
def check(name, ok):
    say(("OK   " if ok else "BAD  ") + name)
def kind():
    return W.shell.pop and W.shell.pop.kind
def menu_item(prefix):
    for it, rc in W.menu.rows():
        if it and it[0].startswith(prefix):
            r.click(rc.centerx, rc.centery)
            r.wait(600)
            return True

r.wait(2500)
r.press("super")
for _ in range(30):
    if kind() == "apps":
        break
    r.wait(200)
r.wait(600); check("Super opens the menu", kind() == "apps")
r.type("calc", 80); r.wait(300); r.press("enter")
for _ in range(50):                      # a busy machine draws the menu slowly
    if W.top():
        break
    r.wait(200)
r.wait(600)
check("search and Enter open an app", W.top() and W.top().name == "calc")
r.click(40, 12); r.wait(500); r.click(40, 12); r.wait(500); check("the logo opens and closes the menu", kind() is None)
r.press("super"); r.wait(500); r.type("tema", 80); r.wait(400)
check("search finds settings", any(x[0].startswith("ajustes:") for x in W.launcher.rows())); r.press("esc")
r.press("super"); r.wait(500); r.type("bienven", 80); r.wait(400)
check("search finds files", any("Bienvenida" in x[1] for x in W.launcher.rows())); r.press("esc"); r.wait(300)
w = launch("files")
r._hit(0x38, 0, True); r.press("tab"); r.wait(600); check("Alt+Tab shows previews", kind() == "switch")
r._hit(0x38, 0, False); r.wait(600); check("letting go of Alt switches", kind() is None and W.top().name == "calc")
W.shell.pop = None
on_ui(lambda: W.focus(w)); r.wait(600)
r.combo("super", "left"); r.wait(600); check("Super+Left takes half", (w.x, w.w) == (0, 512))
r.combo("super", "up"); r.wait(600); check("then Up takes a quarter", w.h < 400)
r.combo("super", "down"); r.combo("super", "right"); r.wait(600); check("and back", w.saved is None)
x0, w0, y = w.x, w.w, w.y + 200
r.drag([(x0 + w0, y), (x0 + w0 - 80, y)]); r.wait(500); check("the right edge resizes", w.w == w0 - 80)
r.move(w.x + w.w, y); r.wait(300); check("the pointer changes on an edge", W.shell.cursor != 0)
r.combo("ctrl", "alt", "shift", "right"); r.wait(1200); check("a window moves to area 2", W.ws == 1 and w.ws == 1)
r.combo("ctrl", "alt", "left"); r.wait(1200); check("back to area 1", W.ws == 0 and W.top() is not w)
r.combo("ctrl", "alt", "up"); r.wait(800); check("overview", kind() == "overview"); r.press("esc"); r.wait(400)
r.click(W._speaker_rect.centerx, 14); r.wait(600); check("quick settings", kind() == "quick")
sr, fn = W.shell.pop.sliders[-1]; r.click(sr.x + sr.w // 2, sr.centery); r.wait(500)
check("night light slider", 40 < settings.get("luz_nocturna") < 60); settings.set("luz_nocturna", 0)
r.click(W._clock_rect.centerx, 14); r.wait(600); check("calendar", kind() == "calendar"); r.press("esc")
on_ui(lambda: W.toast("prueba de aviso")); r.wait(300)
bell = [t for t in W.shell.tray if t[1] == "notes"][0][0]; r.click(bell.centerx, 14); r.wait(600)
check("notification history", kind() == "notes" and W.shell.center.notes[0].text == "prueba de aviso"); r.press("esc"); r.wait(300)
def dock(name, button):
    rc = dict(W.dock_rects()[1])[name]
    r.click(rc.centerx, rc.centery, button=button); r.wait(600)
dock("calc", 3); check("dock menu", bool(W.menu)); menu_item("Fijar"); check("pin to the dock", "calc" in W.shell.pins())
dock("calc", 3); menu_item("Cerrar"); check("close from the dock, pin stays", "calc" in W.dock_items() and not any(x.name == "calc" for x in W.windows))
on_ui(lambda: [W.close(x) for x in list(W.windows)])
launch("files"); r.wait(400)
r.click(W.top().x + W.top().w // 2, W.top().y + 14, button=3); r.wait(600)
check("title bar menu greys what does not apply", bool(W.menu) and [i for i in W.menu.items if i and i[0] == "Restaurar"][0][1] is None)
r.press("esc"); r.wait(300)
r.combo("super", "d"); r.wait(600); check("show desktop", W.top() is None)
r.combo("super", "d"); r.wait(600); check("and bring back", W.top() is not None)
r.combo("super", "f1"); r.wait(600); check("shortcut help", kind() == "help"); r.press("esc")
r.combo("alt", "f4"); r.wait(800); check("Alt+F4", not W.windows)
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        script = Path(d) / "shell_scenario.py"
        script.write_text(SCENARIO)
        run = subprocess.run([sys.executable, str(ROOT / "tools" / "shot.py"), d, str(script), "--res", "1024x768"],
                             capture_output=True, text=True, timeout=600)
    lines = [ln.strip().lstrip("| ").strip() for ln in run.stdout.splitlines()]
    results = [ln for ln in lines if ln.startswith(("OK ", "BAD "))]
    for ln in results:
        print(ln)
    passed = sum(1 for ln in results if ln.startswith("OK "))
    print("%d/%d shell checks passed" % (passed, len(results)))
    if run.returncode or passed != len(results) or len(results) < 27:
        print(run.stdout[-3000:], run.stderr[-2000:])
        sys.exit(1)


if __name__ == "__main__":
    main()
