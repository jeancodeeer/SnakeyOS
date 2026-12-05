"""The release steps the GitHub workflow runs (.github/workflows/release.yml), in Python.

    python tools/release.py deps          # GRUB, xorriso, QEMU, the ARM64 cross compiler (apt)
    python tools/release.py isos TAG      # build/*.iso -> SnakeyOSx86.iso, SnakeyOSARM64.iso + .sha256
    python tools/release.py boot-x86      # boot the PC ISO in QEMU: it must reach SnakeyOS
    python tools/release.py boot-arm64    # boot the ARM64 ISO (UEFI, virt): it must reach SnakeyOS
    python tools/release.py update TAG    # the signed update, when UPDATE_SIGNING_KEY is set

`isos` also writes TAG=<tag> to $GITHUB_ENV when it runs in GitHub Actions.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APT = ["grub-pc-bin", "grub-efi-amd64-bin", "grub-common", "xorriso", "mtools", "qemu-system-x86",
       "qemu-system-arm", "qemu-efi-aarch64", "gcc-aarch64-linux-gnu", "libc6-dev-arm64-cross"]
AAVMF = Path("/usr/share/AAVMF")


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def deps():
    run(["sudo", "apt-get", "update", "-qq"])
    run(["sudo", "apt-get", "install", "-y", "-qq", "--no-install-recommends"] + APT)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    # the same line sha256sum writes, so `sha256sum -c` checks it
    Path(str(path) + ".sha256").write_text("%s  %s\n" % (h.hexdigest(), Path(path).name))


def isos(tag):
    run([sys.executable, ROOT / "tools" / "iso.py"], cwd=ROOT)
    run([sys.executable, ROOT / "tools" / "iso.py", "--arch", "aarch64"], cwd=ROOT)
    env_file = os.environ.get("GITHUB_ENV")
    if env_file:
        with open(env_file, "a") as f:
            f.write("TAG=%s\n" % tag)
    for src, dst in (("snakeyos.iso", "SnakeyOSx86.iso"), ("snakeyos-arm64.iso", "SnakeyOSARM64.iso")):
        shutil.copy(ROOT / "build" / src, ROOT / dst)
        sha256_file(ROOT / dst)


def _boot(cmd, seconds, log, marker, tail=0):
    """Run QEMU for at most `seconds` with the serial port on `log`; the log must contain `marker`."""
    with open(ROOT / log, "wb") as out:
        try:
            subprocess.run([str(c) for c in cmd], stdout=out, stderr=subprocess.STDOUT, timeout=seconds, cwd=ROOT)
        except subprocess.TimeoutExpired:
            pass                               # it is still running SnakeyOS: that is the point
    data = (ROOT / log).read_bytes()
    if tail:
        sys.stdout.write(data[-tail:].decode("utf-8", "replace") + "\n")
    if marker not in data:
        sys.exit("%s: %r not found in the boot log" % (log, marker.decode()))
    print("%s: reached %r" % (log, marker.decode()))


def boot_x86():
    _boot(["qemu-system-x86_64", "-m", "512", "-cdrom", "SnakeyOSx86.iso", "-boot", "d", "-display", "none",
           "-serial", "stdio", "-no-reboot"], 120, "boot.log", b"SnakeyOS")


def boot_arm64():
    shutil.copy(AAVMF / "AAVMF_VARS.fd", ROOT / "vars.fd")
    _boot(["qemu-system-aarch64", "-M", "virt,gic-version=3", "-cpu", "max", "-m", "1024",
           "-drive", "if=pflash,format=raw,readonly=on,file=%s" % (AAVMF / "AAVMF_CODE.fd"),
           "-drive", "if=pflash,format=raw,file=vars.fd", "-device", "ramfb", "-device", "qemu-xhci",
           "-device", "usb-kbd", "-drive", "file=SnakeyOSARM64.iso,media=cdrom,if=none,id=cd,readonly=on",
           "-device", "virtio-scsi-pci", "-device", "scsi-cd,drive=cd", "-nic", "user,model=virtio-net-pci",
           "-display", "none", "-serial", "stdio", "-no-reboot"], 300, "boot-arm64.log", b"sobre PyKernel", tail=2000)


def update(tag):
    if not os.environ.get("UPDATE_SIGNING_KEY"):
        print("no UPDATE_SIGNING_KEY secret: the release has the ISO only")
        return
    run([sys.executable, "-m", "pip", "install", "-q", "cryptography"])
    version = tag[1:] if tag.startswith("v") else tag
    run([sys.executable, ROOT / "tools" / "make_update.py", "build", version, "--notes",
         "docs/releases/%s.md" % tag], cwd=ROOT)


def main(argv):
    steps = {"deps": deps, "isos": isos, "boot-x86": boot_x86, "boot-arm64": boot_arm64, "update": update}
    if not argv or argv[0] not in steps:
        sys.exit(__doc__)
    fn = steps[argv[0]]
    if fn in (isos, update):
        if len(argv) < 2:
            sys.exit("%s needs the tag (e.g. v1.4.1)" % argv[0])
        fn(argv[1])
    else:
        fn()


if __name__ == "__main__":
    main(sys.argv[1:])
