"""Debug aid: which kernel function contains an address?
    python tools/sym.py 0x101a92
Prints the nearest symbol at or below the address (nm -n) and the disassembly around it (objdump)."""
import subprocess, sys

ELF = "target/x86_64-unknown-none/release/pykernel"


def nearest_symbol(addr, elf=ELF):
    out = subprocess.run(["nm", "-n", elf], capture_output=True, text=True, check=True).stdout
    last = ""
    for line in out.splitlines():
        parts = line.split()
        if not parts:
            continue
        try:
            a = int(parts[0], 16)
        except ValueError:          # undefined symbols ("U name") have no address
            continue
        if a <= addr:
            last = line
    return last


def main(argv):
    if not argv:
        sys.exit(__doc__)
    addr = int(argv[0], 0)
    print(nearest_symbol(addr))
    dis = subprocess.run(["objdump", "-d", "--start-address=%d" % (addr - 48),
                          "--stop-address=%d" % (addr + 16), ELF],
                         capture_output=True, text=True).stdout
    print("\n".join(dis.splitlines()[-16:]))


if __name__ == "__main__":
    main(sys.argv[1:])
