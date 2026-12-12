"""Electron apps on SnakeyOS's own engine (pyos/lib/electron), no Chromium, no Node.

A synthetic Electron app is built here in Python (an app.asar with package.json,
a main process that opens a BrowserWindow with a preload, a preload exposing an
API through contextBridge, a page that uses it and does IPC round trips, and a
node_modules package).  It runs on this PC (CPython + pygame, headless) and then
once inside SnakeyOS under QEMU.

    python tools/test_electron.py           # PC checks + the QEMU check
    python tools/test_electron.py --host    # PC checks only
"""
import os
import sys
import shutil
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pyos" / "lib"))
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402
from run import make_disk  # noqa: E402

check = T.check

PACKAGE = '{"name": "hola-electron", "productName": "Hola Electron", "version": "1.2.3", "main": "main.js"}'

MAIN_JS = r"""
const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const pad = require('leftpad');
let win = null;
ipcMain.handle('suma', (event, a, b) => a + b);
ipcMain.handle('falla', () => { throw new Error('mal'); });
ipcMain.handle('info', () => ({ platform: process.platform, version: app.getVersion(),
                                 pad: pad(7, 3), home: typeof os.homedir() }));
ipcMain.on('hola', (event, texto) => {
  const f = path.join(app.getPath('userData'), 'saludo.txt');
  fs.mkdirSync(path.dirname(f), { recursive: true });
  fs.writeFileSync(f, texto);
  event.sender.send('respuesta', 'recibido: ' + fs.readFileSync(f, 'utf8'));
});
ipcMain.on('sync', (event, x) => { event.returnValue = x * 2; });
app.whenReady().then(() => {
  win = new BrowserWindow({ width: 640, height: 400, title: 'Hola',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true } });
  win.loadFile('index.html');
  win.webContents.on('did-finish-load', () => { console.log('MAIN did-finish-load ' + win.getTitle()); });
});
app.on('window-all-closed', () => app.quit());
"""

PRELOAD_JS = r"""
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('api', {
  suma: (a, b) => ipcRenderer.invoke('suma', a, b),
  falla: () => ipcRenderer.invoke('falla'),
  info: () => ipcRenderer.invoke('info'),
  hola: (t) => ipcRenderer.send('hola', t),
  doble: (x) => ipcRenderer.sendSync('sync', x),
  alRecibir: (cb) => ipcRenderer.on('respuesta', (e, msg) => cb(msg)),
});
"""

INDEX_HTML = r"""<!doctype html><html><head><title>Ventana Hola</title></head>
<body><h1 id=t>Cargando</h1><p id=a></p><p id=b></p><p id=c></p><p id=d></p><p id=e></p>
<script>
document.getElementById('t').textContent = 'Hola desde Electron';
document.getElementById('e').textContent = 'require:' + typeof require + ' doble:' + window.api.doble(21);
window.api.alRecibir(m => { document.getElementById('c').textContent = m; });
window.api.suma(2, 3).then(r => { document.getElementById('a').textContent = 'suma=' + r; });
window.api.falla().catch(err => { document.getElementById('d').textContent = 'error:' + err.message; });
window.api.info().then(i => {
  document.getElementById('b').textContent = i.platform + ' ' + i.version + ' ' + i.pad + ' ' + i.home;
});
window.api.hola('buenas');
</script></body></html>"""

LEFTPAD_PKG = '{"name": "leftpad", "exports": {".": {"require": "./lib/pad.js", "default": "./nope.js"}}}'
LEFTPAD_JS = "module.exports = (n, w) => String(n).padStart(w, '0');\n"

EXPECT = ["Hola desde Electron", "suma=5", "win32 1.2.3 007 string", "recibido: buenas",
          "error:Error invoking remote method 'falla': Error: mal", "require:undefined doble:42"]


def app_files():
    return {"package.json": PACKAGE, "main.js": MAIN_JS, "preload.js": PRELOAD_JS, "index.html": INDEX_HTML,
            "node_modules/leftpad/package.json": LEFTPAD_PKG, "node_modules/leftpad/lib/pad.js": LEFTPAD_JS}


def app_asar():
    from electron import asar
    return asar.build({k: v.encode() for k, v in app_files().items()})


DESKTOP_SCRIPT = r"""
from desktop import wm
from pywin import host
R = {'errors': []}
W = [0]
#---
def texts():
    from electron import runtime as RT
    o = []
    for r in RT.RUNNING:
        for h in list(r.windows.values()):
            p = h.wc.page
            if p is not None and p.doc is not None:
                o += [n.text_content().strip() for n in p.doc.iter() if n.tag in ('h1', 'p')]
    return o
def shown():
    for w in wm.wm.windows:
        if getattr(w, 'name', '') == 'electron' or 'Ventana Hola' in w.title:
            return w.title
def ready():
    t = texts()
    return shown() == 'Ventana Hola' and any('suma=5' in x for x in t) and any('recibido' in x for x in t)
def finish():
    R['win'] = shown()
    R['texts'] = texts()
    wm.wm.running = False
STEPS = [(lambda: True, lambda: host.start('/disk/Program Files/Hola Electron/Hola Electron.exe')),
         (ready, finish)]
def pump():
    W[0] += 500
    if STEPS and STEPS[0][0]():
        STEPS.pop(0)[1]()
    if wm.wm.running and W[0] < 600000:
        wm.SCRIPT.append((W[0], pump))
    elif wm.wm.running:
        R['stuck'] = len(STEPS)
        finish()
def boot():
    e = wm.wm.error
    def error(x):
        R['errors'].append(repr(x))
        e(x)
    wm.wm.error = error
    pump()
wm.SCRIPT = [(800, boot)]
"""


def page_texts(r):
    out = []
    for host in list(r.windows.values()):
        page = host.wc.page
        if page is None or page.doc is None:
            continue
        for n in page.doc.iter():
            if n.tag in ("h1", "p"):
                out.append(n.text_content().strip())
    return out


def host_checks():
    import traceback
    if not hasattr(sys, "print_exception"):                 # MicroPython's, used by the browser
        sys.print_exception = lambda e, f=None: traceback.print_exception(e)
    import gc
    if not hasattr(gc, "mem_free"):                          # MicroPython's heap figures
        gc.mem_free, gc.mem_alloc = (lambda: 1 << 30), (lambda: 1 << 20)
    import pygame
    pygame.init()
    pygame.display.set_mode((10, 10))

    class _Font(pygame.font.Font):
        pass

    pygame.font.SysFont = lambda name, size, bold=False, italic=False: _Font(None, size)
    from electron import asar, node as N
    import electron
    tmp = Path(tempfile.mkdtemp())
    try:
        N.ROOT = str(tmp)
        prog = tmp / "Program Files" / "Hola Electron"
        (prog / "resources").mkdir(parents=True)
        (prog / "Hola Electron.exe").write_bytes(b"MZ")
        (prog / "resources" / "app.asar").write_bytes(app_asar())
        a = asar.Archive(str(prog / "resources" / "app.asar"))
        check("asar: header and files read back",
              a.read("node_modules/leftpad/lib/pad.js") == LEFTPAD_JS.encode() and
              "main.js" in a.listdir(""), a.listdir(""))
        found = electron.find_app(str(prog / "Hola Electron.exe"))
        check("an installed Electron program is found from its .exe", found and found.endswith("app.asar"), found)

        r = electron.run(str(prog / "Hola Electron.exe"), 30000,
                         until=lambda r: all(any(e in t for t in page_texts(r)) for e in EXPECT))
        texts = page_texts(r)
        ok = all(any(e in t for t in texts) for e in EXPECT)
        check("main process + BrowserWindow + preload/contextBridge + IPC (invoke, send, sendSync, errors)",
              ok, (texts, r.log[-12:]))
        title = [h.title for h in r.windows.values()]
        check("window title follows the page", title == ["Ventana Hola"], title)
        saved = tmp / "AppData" / "Hola Electron" / "saludo.txt"
        check("fs writes go to the user-data folder", saved.exists() and saved.read_text() == "buenas", saved)
        check("main console reaches the log", any("MAIN did-finish-load" in str(x) for x in r.log), r.log[-8:])
        r.quit()

        # an app that only loads a website: the window opens and the URL is requested
        site = tmp / "web"
        site.mkdir()
        (site / "package.json").write_text('{"name": "web", "main": "m.js", "devDependencies": {"electron": "1"}}')
        (site / "m.js").write_text("const {app, BrowserWindow} = require('electron');\n"
                                   "app.on('ready', () => { const w = new BrowserWindow({show: false});\n"
                                   "  w.loadURL('http://127.0.0.1:9/');\n"
                                   "  w.webContents.on('did-fail-load', (e, code, desc, url) => "
                                   "console.log('FAIL ' + code + ' ' + url)); });\n")
        r = electron.run(str(site), 20000, until=lambda r: any("FAIL" in str(x) for x in r.log))
        urls = [h.wc.url for h in r.windows.values()]
        check("website-wrapper app: window created and the URL requested",
              urls == ["http://127.0.0.1:9/"] and any("FAIL" in str(x) for x in r.log), (urls, r.log[-6:]))
        r.quit()

        # an ES-module main ("type": "module"): import/export are rewritten to CommonJS
        esm = tmp / "esm"
        esm.mkdir()
        (esm / "package.json").write_text('{"name": "esm", "type": "module", "main": "m.js", '
                                          '"devDependencies": {"electron": "1"}}')
        (esm / "util.js").write_text("export const doble = (x) => x * 2;\nexport default 'def';\n")
        (esm / "m.js").write_text("import { app } from 'electron';\nimport path from 'node:path';\n"
                                  "import d, { doble } from './util.js';\n"
                                  "console.log('ESM ' + d + ' ' + doble(4) + ' ' + path.basename(import.meta.url));\n"
                                  "app.whenReady().then(() => console.log('ESM ready'));\n")
        r = electron.run(str(esm), 10000, until=lambda r: any("ESM ready" in str(x) for x in r.log))
        check("ES-module main process", any("ESM def 8 m.js" in str(x) for x in r.log) and
              any("ESM ready" in str(x) for x in r.log), r.log[-6:])
        r.quit()

        # a JavaScript error in main is reported, not swallowed
        bad = tmp / "bad"
        bad.mkdir()
        (bad / "package.json").write_text('{"name": "bad", "main": "m.js", "dependencies": {"electron": "1"}}')
        (bad / "m.js").write_text("require('./no-existe');\n")
        from electron.runtime import Runtime, AppError
        try:
            Runtime(str(bad)).start()
            msg = "no error"
        except AppError as e:
            msg = str(e)
        check("a missing module in main gives a clear error", "no-existe" in msg, msg)
        (bad / "m.js").write_text("require('./x.node');\n")
        (bad / "x.node").write_bytes(b"MZ")
        try:
            Runtime(str(bad)).start()
            msg = "no error"
        except AppError as e:
            msg = str(e)
        check("native .node modules are refused clearly", "nativo" in msg or "ERR_DLOPEN" in msg, msg)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def qemu_check():
    import binascii
    data = binascii.hexlify(app_asar()).decode()
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "--fs"], check=True, capture_output=True)
    m = T.Machine(make_disk(ROOT / "build" / "test-disk.img"))
    try:
        m.until(T.PROMPT, 90)
        m.cmd("import os, binascii", 20)
        m.cmd("for d in ('/disk/Program Files', '/disk/Program Files/Hola Electron', "
              "'/disk/Program Files/Hola Electron/resources'):\n    try:\n        os.mkdir(d)\n"
              "    except OSError:\n        pass\n", 20)
        m.cmd("f = open('/disk/Program Files/Hola Electron/resources/app.asar', 'wb')", 20)
        for k in range(0, len(data), 300):
            m.cmd("f.write(binascii.unhexlify(%r))" % data[k:k + 300], 20)
        m.cmd("f.close(); open('/disk/Program Files/Hola Electron/Hola Electron.exe', 'wb').write(b'MZ')", 20)
        helper = ("import electron\nE = %r\ndef T(r):\n    o = []\n    for h in list(r.windows.values()):\n"
                  "        p = h.wc.page\n        if p is not None and p.doc is not None:\n"
                  "            o += [n.text_content().strip() for n in p.doc.iter() if n.tag in ('h1', 'p')]\n"
                  "    return o\n" % EXPECT)
        m.cmd("f = open('/disk/electron_test.py', 'w')", 20)
        for k in range(0, len(helper), 300):
            m.cmd("f.write(%r)" % helper[k:k + 300], 20)
        m.cmd("f.close(); exec(open('/disk/electron_test.py').read())", 60)
        out = m.cmd("r = electron.run('/disk/Program Files/Hola Electron/Hola Electron.exe', 300000, "
                    "until=lambda r: all(any(e in t for t in T(r)) for e in E)); print('TEXTS', T(r))", 600)
        check("SnakeyOS: the Electron app runs (main, preload, IPC, DOM)",
              all(e in out for e in EXPECT), out[-3000:])
        out = m.cmd("print([h.title for h in r.windows.values()], open("
                    "'/disk/AppData/Hola Electron/saludo.txt').read())", 30)
        check("SnakeyOS: window title and user-data file", "Ventana Hola" in out and "buenas" in out, out)
        m.cmd("r.quit()", 30)
        # the real path: the desktop launches the installed program (pywin.host.start) and shows its window
        for line in DESKTOP_SCRIPT.strip().split("\n#---\n"):
            m.cmd("exec(%r)" % line, 30)
        m.send(b"desktop\r")
        m.until(T.PROMPT, 900)
        m.cmd("", 10)
        out = m.cmd("R", 20)
        check("SnakeyOS desktop: the program opens in a window titled by its page, with its DOM",
              "'win': 'Ventana Hola'" in out and "suma=5" in out and "recibido: buenas" in out
              and "'errors': []" in out, out)
    except TimeoutError as e:
        check("no timeout", False, str(e)[-1500:])
    finally:
        m.close()


def main():
    host_checks()
    if "--host" not in sys.argv:
        qemu_check()
    print("\n%d/%d Electron checks passed" % (sum(T.CHECKS), len(T.CHECKS)))
    sys.exit(0 if all(T.CHECKS) else 1)


if __name__ == "__main__":
    main()
