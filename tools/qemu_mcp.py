"""MCP server for QEMU (stdio, newline-delimited JSON-RPC 2.0).

Lets an agent start the OS in QEMU, send keys, take screenshots and read the
serial log, so a change can be checked against a running machine.

    python tools/qemu_mcp.py

Register it in OpenCode as a local MCP server:
    command: python
    args:    ["tools/qemu_mcp.py"]

Everything here is Python: the QEMU process, the monitor socket, the serial
log and the PPM -> PNG conversion (zlib, no third-party packages).
"""

import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
PROTOCOL = "2024-11-05"

_state = {
    "proc": None,
    "iso": None,
    "monitor_port": None,
    "serial": None,
    "started": None,
}


# ------------------------------------------------------------------ helpers


def log(text):
    sys.stderr.write("[qemu-mcp] %s\n" % text)
    sys.stderr.flush()


def find_qemu():
    names = ("qemu-system-x86_64w.exe", "qemu-system-x86_64.exe", "qemu-system-x86_64")
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for base in (r"C:\Program Files\qemu", r"C:\Program Files (x86)\qemu"):
        for name in names:
            candidate = Path(base) / name
            if candidate.is_file():
                return str(candidate)
    return None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def monitor(command, wait=0.6):
    """Send one command to the QEMU monitor and return what it answered."""
    port = _state["monitor_port"]
    if port is None:
        raise RuntimeError("no VM is running")
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.settimeout(wait)
        try:
            s.recv(65536)  # the banner / previous prompt
        except socket.timeout:
            pass
        s.sendall((command + "\n").encode())
        chunks = []
        deadline = time.time() + wait
        while time.time() < deadline:
            try:
                data = s.recv(65536)
            except socket.timeout:
                break
            if not data:
                break
            chunks.append(data)
            if b"(qemu)" in data:
                break
    return b"".join(chunks).decode("utf-8", "replace")


def ppm_to_png(ppm_path, png_path):
    """P6 PPM -> PNG, with zlib only."""
    data = Path(ppm_path).read_bytes()
    idx = 0

    def token():
        nonlocal idx
        while idx < len(data) and data[idx : idx + 1].isspace():
            idx += 1
        if data[idx : idx + 1] == b"#":
            while idx < len(data) and data[idx : idx + 1] not in (b"\n", b""):
                idx += 1
            return token()
        start = idx
        while idx < len(data) and not data[idx : idx + 1].isspace():
            idx += 1
        return data[start:idx]

    magic = token()
    if magic != b"P6":
        raise ValueError("expected a P6 PPM, got %r" % magic)
    width, height, maxval = int(token()), int(token()), int(token())
    idx += 1  # the single whitespace after maxval
    pixels = data[idx : idx + width * height * 3]

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # PNG filter: none
        raw += pixels[y * stride : (y + 1) * stride]

    def chunk(kind, body):
        payload = kind + body
        return (
            struct.pack(">I", len(body))
            + payload
            + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += chunk(b"IEND", b"")
    Path(png_path).write_bytes(png)
    return width, height


# ------------------------------------------------------------------- tools


def vm_start(iso=None, memory=512, display=True, accel="auto"):
    if _state["proc"] is not None and _state["proc"].poll() is None:
        return (
            "ya hay una VM corriendo (PID %d); usa vm_stop primero" % _state["proc"].pid
        )
    qemu = find_qemu()
    if not qemu:
        raise RuntimeError(
            "qemu-system-x86_64 not found (install QEMU or add it to PATH)"
        )
    image = Path(iso) if iso else ROOT / "build" / "snakeyos.iso"
    if not image.is_file():
        raise RuntimeError("%s does not exist: run python tools/iso.py" % image)

    BUILD.mkdir(parents=True, exist_ok=True)
    serial = BUILD / "qemu-mcp-serial.log"
    serial.write_bytes(b"")
    port = free_port()

    cmd = [
        qemu,
        "-m",
        str(memory),
        "-cdrom",
        str(image),
        "-boot",
        "d",
        "-monitor",
        "tcp:127.0.0.1:%d,server=on,wait=off" % port,
        "-serial",
        "file:" + str(serial),
        "-nic",
        "user,model=virtio-net-pci",
    ]
    if display:
        cmd += ["-name", "SnakeyOS (MCP)"]
    else:
        cmd += ["-display", "none"]
    if accel == "auto":
        cmd += ["-accel", "whpx,kernel-irqchip=off", "-accel", "tcg"]
    elif accel != "tcg":
        cmd += ["-accel", accel, "-accel", "tcg"]
    else:
        cmd += ["-accel", "tcg"]

    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _state.update(
        proc=proc,
        iso=str(image),
        monitor_port=port,
        serial=str(serial),
        started=time.time(),
    )
    log("VM started pid=%d iso=%s" % (proc.pid, image.name))
    return "VM arrancada: PID %d, %s, %d MiB, monitor 127.0.0.1:%d" % (
        proc.pid,
        image.name,
        memory,
        port,
    )


def vm_stop():
    proc = _state["proc"]
    if proc is None:
        return "no hay VM"
    if proc.poll() is None:
        try:
            monitor("quit", 0.4)
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    _state.update(proc=None, monitor_port=None, started=None)
    return "VM detenida"


def vm_status():
    proc = _state["proc"]
    if proc is None:
        return "sin VM"
    code = proc.poll()
    if code is not None:
        return "la VM terminó (código %s)" % code
    uptime = int(time.time() - (_state["started"] or time.time()))
    return "corriendo: PID %d, %ds, %s" % (proc.pid, uptime, Path(_state["iso"]).name)


def vm_screendump(path=None):
    if _state["proc"] is None or _state["proc"].poll() is not None:
        return "no hay VM corriendo"
    BUILD.mkdir(parents=True, exist_ok=True)
    ppm = BUILD / "screen.ppm"
    png = Path(path) if path else BUILD / "screen.png"
    if ppm.exists():
        ppm.unlink()
    monitor('screendump "%s"' % str(ppm).replace("\\", "/"), 1.5)
    for _ in range(40):  # QEMU writes it a moment later
        if ppm.is_file() and ppm.stat().st_size > 0:
            break
        time.sleep(0.1)
    if not ppm.is_file():
        return "QEMU no escribió la captura (¿display activo?)"
    width, height = ppm_to_png(ppm, png)
    ppm.unlink()
    return "captura %dx%d -> %s" % (width, height, png)


def vm_sendkey(keys):
    if _state["proc"] is None or _state["proc"].poll() is not None:
        return "no hay VM corriendo"
    out = monitor("sendkey " + keys, 0.4)
    return "sendkey %s: %s" % (keys, out.strip() or "ok")


def vm_serial(tail=40):
    if not _state["serial"]:
        return "sin VM"
    path = Path(_state["serial"])
    if not path.is_file():
        return "sin log serie"
    lines = path.read_bytes().decode("utf-8", "replace").splitlines()
    return "\n".join(lines[-int(tail) :]) or "(vacío)"


def vm_wait(seconds=5):
    seconds = min(float(seconds), 120.0)
    time.sleep(seconds)
    return vm_status()


TOOLS = [
    {
        "name": "vm_start",
        "description": "Arranca el OS en QEMU (por defecto build/snakeyos.iso).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "iso": {"type": "string", "description": "ruta de la ISO"},
                "memory": {
                    "type": "integer",
                    "description": "MiB de RAM",
                    "default": 512,
                },
                "display": {
                    "type": "boolean",
                    "description": "ventana visible",
                    "default": True,
                },
                "accel": {
                    "type": "string",
                    "description": "auto | whpx | tcg",
                    "default": "auto",
                },
            },
        },
    },
    {
        "name": "vm_stop",
        "description": "Apaga la VM.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "vm_status",
        "description": "Dice si la VM corre y desde cuándo.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "vm_screendump",
        "description": "Captura la pantalla de la VM a PNG (por defecto build/screen.png).",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "PNG de salida"}},
        },
    },
    {
        "name": "vm_sendkey",
        "description": "Envía teclas al monitor de QEMU (p. ej. 'ret', 'ctrl-alt-f2').",
        "inputSchema": {
            "type": "object",
            "properties": {"keys": {"type": "string"}},
            "required": ["keys"],
        },
    },
    {
        "name": "vm_serial",
        "description": "Últimas líneas del puerto serie de la VM.",
        "inputSchema": {
            "type": "object",
            "properties": {"tail": {"type": "integer", "default": 40}},
        },
    },
    {
        "name": "vm_wait",
        "description": "Espera N segundos y devuelve el estado (para dar tiempo a arrancar).",
        "inputSchema": {
            "type": "object",
            "properties": {"seconds": {"type": "number", "default": 5}},
        },
    },
]

HANDLERS = {
    "vm_start": vm_start,
    "vm_stop": vm_stop,
    "vm_status": vm_status,
    "vm_screendump": vm_screendump,
    "vm_sendkey": vm_sendkey,
    "vm_serial": vm_serial,
    "vm_wait": vm_wait,
}


# ----------------------------------------------------------------- protocol


def reply(msg_id, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle(request):
    method = request.get("method")
    msg_id = request.get("id")

    if method == "initialize":
        reply(
            msg_id,
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "qemu", "version": "1.0"},
            },
        )
    elif method in ("notifications/initialized", "initialized"):
        pass  # notification: no answer
    elif method == "ping":
        reply(msg_id, {})
    elif method == "tools/list":
        reply(msg_id, {"tools": TOOLS})
    elif method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if fn is None:
            reply(msg_id, error={"code": -32601, "message": "unknown tool: %s" % name})
            return
        try:
            text = fn(**args)
            reply(
                msg_id,
                {"content": [{"type": "text", "text": str(text)}], "isError": False},
            )
        except Exception as e:  # a tool failing is not a protocol error
            reply(
                msg_id,
                {
                    "content": [
                        {"type": "text", "text": "%s: %s" % (type(e).__name__, e)}
                    ],
                    "isError": True,
                },
            )
    elif msg_id is not None:
        reply(msg_id, error={"code": -32601, "message": "unknown method: %s" % method})


def main():
    log("ready (%s)" % (find_qemu() or "QEMU NOT FOUND"))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError as e:
            log("bad JSON: %s" % e)
            continue
        try:
            handle(request)
        except Exception as e:  # never let one request kill the server
            log("handler error: %s" % e)
            if request.get("id") is not None:
                reply(request.get("id"), error={"code": -32603, "message": str(e)})


if __name__ == "__main__":
    main()
