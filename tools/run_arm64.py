"""Boot the ARM64 ISO in QEMU (virt machine, UEFI firmware AAVMF):
    python tools/run_arm64.py [build/snakeyos-arm64.iso] [extra qemu options]
Needs: qemu-system-arm qemu-efi-aarch64 (Debian/Ubuntu package names).
GIC and CPU in the environment pick the interrupt controller (default 2) and the CPU (default cortex-a72)."""
import os, shutil, sys

AAVMF = "/usr/share/AAVMF"


def main(argv):
    iso = argv[0] if argv else "build/snakeyos-arm64.iso"
    extra = argv[1:]
    vars_fd = "build/aavmf_vars.fd"
    if not os.path.isfile(vars_fd):
        try:
            shutil.copyfile(os.path.join(AAVMF, "AAVMF_VARS.fd"), vars_fd)
        except OSError as e:        # QEMU then says what is missing, as before
            print("run_arm64:", e, file=sys.stderr)
    cmd = ["qemu-system-aarch64",
           "-M", "virt,gic-version=" + os.environ.get("GIC", "2"),
           "-cpu", os.environ.get("CPU", "cortex-a72"), "-m", "1024",
           "-drive", "if=pflash,format=raw,readonly=on,file=" + os.path.join(AAVMF, "AAVMF_CODE.fd"),
           "-drive", "if=pflash,format=raw,file=" + vars_fd,
           "-device", "ramfb", "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
           "-drive", "file=%s,media=cdrom,if=none,id=cd,readonly=on" % iso,
           "-device", "virtio-scsi-pci", "-device", "scsi-cd,drive=cd",
           "-nic", "user,model=virtio-net-pci"] + extra
    sys.stdout.flush()
    os.execvp(cmd[0], cmd)          # like the shell's exec: QEMU replaces this process


if __name__ == "__main__":
    main(sys.argv[1:])
