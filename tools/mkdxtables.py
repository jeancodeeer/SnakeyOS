"""The method tables of the DirectX COM interfaces PyWin implements (their
order is Windows' ABI), read from Wine's public headers and written as Python
data to pyos/lib/pywin/dx_interfaces.py. Needs a Wine source tree:

    python tools/mkdxtables.py /path/to/wine
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WANT = {"d3d9.h": ("IDirect3D9", "IDirect3DDevice9", "IDirect3DSurface9"),
        "ddraw.h": ("IDirectDraw7", "IDirectDrawSurface7", "IDirectDrawClipper"),
        "dinput.h": ("IDirectInput8W", "IDirectInput8A", "IDirectInputDevice8W", "IDirectInputDevice8A"),
        "dsound.h": ("IDirectSound8", "IDirectSoundBuffer")}


def blocks(text):
    """{name: (base, [lines])} of every DECLARE_INTERFACE in a header."""
    out = {}
    for m in re.finditer(r"DECLARE_INTERFACE_(?:IID_)?\((\w+)\s*,\s*(\w+)[^)]*\)\s*\{(.*?)\n\};", text, re.S):
        out[m.group(1)] = (m.group(2), m.group(3))
    return out


def methods(body):
    out = []
    for m in re.finditer(r"STDMETHOD_?\((?:[^,()]+,\s*)?(\w+)\)\s*\((THIS_?)([^;]*?)\)\s*PURE;", body, re.S):
        name, this, rest = m.group(1), m.group(2), m.group(3)
        depth, n = 0, 1
        args = rest.strip()
        if this == "THIS_" and args:
            n += 1
            for c in args:
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                elif c == "," and depth == 0:
                    n += 1
        out.append((name, n))
    return out


def main():
    wine = Path(sys.argv[1]) / "include"
    tables = {}
    all_blocks = {}
    for header in WANT:
        all_blocks.update(blocks((wine / header).read_text(errors="replace")))
    for header, names in WANT.items():
        for name in names:
            base, body = all_blocks[name]
            ms = methods(body)
            if not ms or ms[0][0] != "QueryInterface":
                # the base's methods first (e.g. IDirectInputDevice8W extends IDirectInputDevice7W)
                chain = []
                b = base
                while b and b != "IUnknown" and b in all_blocks:
                    chain.insert(0, methods(all_blocks[b][1]))
                    b = all_blocks[b][0]
                ms = [m for part in chain for m in part] + ms
            tables[name] = ms
    lines = ["# The method tables of the DirectX COM interfaces: (name, arguments with `this`) in",
             "# Windows' order. Made by tools/mkdxtables.py from Wine's public headers.", "TABLES = {"]
    for name, ms in tables.items():
        lines.append("    %r: %r," % (name, ms))
    lines.append("}")
    (ROOT / "pyos" / "lib" / "pywin" / "dx_interfaces.py").write_text("\n".join(lines) + "\n")
    for name, ms in tables.items():
        print(name, len(ms))


if __name__ == "__main__":
    main()
