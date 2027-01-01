"""What SnakeyOS needs to install itself on a disk (pyfs/lib/kernel/installer.py):
GRUB's two BIOS stages and its UEFI program, made with grub-mkimage.

    python tools/mkinstall.py        # -> build/install/{boot.img,core1..4.img,BOOTX64.EFI}

tools/build.py and tools/iso.py run it. tools/mkfs.py adds the files, and
kernel.bin, to the boot archive as /share/install. Without GRUB on this
computer there is no installer in the image, and everything else works.
"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRUB = Path("/usr/lib/grub")
COMMON = ["part_msdos", "fat", "normal", "configfile", "multiboot", "boot", "test", "chain"]


def make(out: Path = ROOT / "build" / "install") -> bool:
    tool = shutil.which("grub-mkimage")
    if not tool or not (GRUB / "i386-pc" / "boot.img").is_file():
        print("no grub-mkimage here: the image will not have the installer")
        return False
    out.mkdir(parents=True, exist_ok=True)
    # "(,msdosN)": partition N of the disk the PC started from, whatever the disk's number
    for n in range(1, 5):
        subprocess.run([tool, "-O", "i386-pc", "-p", "(,msdos%d)/boot/grub" % n, "-o", str(out / ("core%d.img" % n)),
                        "biosdisk", "vbe", "vga"] + COMMON, check=True)
    (out / "core.img").unlink(missing_ok=True)
    shutil.copy(GRUB / "i386-pc" / "boot.img", out / "boot.img")
    if (GRUB / "x86_64-efi").is_dir():
        subprocess.run([tool, "-O", "x86_64-efi", "-p", "/boot/grub", "-o", str(out / "BOOTX64.EFI"),
                        "efi_gop", "efi_uga", "all_video"] + COMMON, check=True)
    return True


if __name__ == "__main__":
    make()
