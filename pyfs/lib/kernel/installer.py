# Installing SnakeyOS on a PC's own disk, so it starts without the CD or USB stick.
#
#   installer.available()        does this copy carry what an installation needs?
#   installer.plans()            [Plan]: one per disk, with what is on it now
#   plan.delete(part)  plan.create(gap, mib)  plan.format(part)  plan.whole()
#   plan.install(part, step)     does it all: until then NOTHING on the disk changes
#
# A partition for SnakeyOS is FAT and holds the system (/boot) and the person's
# files: it is what SnakeyOS mounts at /disk.
#
#   sector 0          GRUB's first stage and the partition table (MBR)
#   sectors 1-2047    GRUB itself (coreN.img, N: the partition it reads)
#   the partition     /boot/kernel.bin, /boot/pyfs.img, /boot/grub/grub.cfg and
#                     /EFI/BOOT/BOOTX64.EFI for machines without the old BIOS
#
# The order matters: the files are written and read back to compare them, and only
# then come the boot code and the table. Other partitions are never written to, and
# Windows gets its entry in the start menu. Disks with a GPT table, or with no table
# this can read, can only be used whole.
import os
import struct
import _kernel
import uctypes
import vfs
import crypto
from kernel import disktool

SOURCE = "/share/install/"
NEEDS = ("boot.img", "core1.img", "core2.img", "core3.img", "core4.img", "kernel.bin")
ALIGN = 2048                            # partitions start at whole MiB
SECTOR = 512
MIN_MIB = 128
MAX_SECTORS = 0xFFFFFFFF                # what an MBR can say
AT = "/instalar"                        # where the new partition is mounted meanwhile
CHUNK = 64 * 1024
FAT, NTFS = 0x0C, 0x07
EXTENDED = (0x05, 0x0F, 0x85)
GRUB_CFG = """set timeout=%d
set timeout_style=%s
set default=0
menuentry "SnakeyOS" {
    multiboot /boot/kernel.bin
    module /boot/pyfs.img
    boot
}
%smenuentry "SnakeyOS (consola de texto)" {
    multiboot /boot/kernel.bin console
    module /boot/pyfs.img
    boot
}
"""
WINDOWS = """if [ "$grub_platform" = pc ]; then
menuentry "Windows (partición %d)" {
    set root=(hd0,msdos%d)
    chainloader +1
    boot
}
fi
"""


def available():
    from kernel.arch import ARM
    if ARM:
        return False                    # the ARM64 loader is another one; not supported yet
    try:
        for name in NEEDS:
            os.stat(SOURCE + name)
    except OSError:
        return False
    return True


def size_text(sectors):
    mib = sectors >> 11
    return "%d MB" % mib if mib < 10240 else "%d GB" % (mib >> 10)


class Part:
    """A partition (n is its place in the table, 1 to 4) or, with n = 0, free space."""

    def __init__(self, n, kind, start, count, new=False):
        self.n, self.kind, self.start, self.count = n, kind, start, count
        self.new = new                  # not on the disk yet
        self.erase = new                # will be formatted

    def name(self):
        if not self.n:
            return "Espacio sin asignar"
        if self.new:
            return "Partición %d: nueva" % self.n
        what = {NTFS: "Windows o datos (NTFS)", 0xEE: "GPT", 0xEF: "Arranque EFI"}.get(self.kind) or \
            ("Extendida" if self.kind in EXTENDED else disktool.FAT_TYPES.get(self.kind, "tipo %#x" % self.kind))
        return "Partición %d: %s%s" % (self.n, what, ", se formateará" if self.erase else "")


def _gpt_parts(disk):
    """The partitions of a GPT disk, only to show what is there."""
    head = disktool.read_sector(disk, 1)
    if head[:8] != b"EFI PART":
        return []
    first, = struct.unpack_from("<Q", head, 72)
    total, size = struct.unpack_from("<II", head, 80)
    if size != 128:
        return []
    raw = bytearray(32 * SECTOR)
    disk.readblocks(first, raw)
    out = []
    for i in range(min(total, 128)):
        e = raw[i * 128:i * 128 + 128]
        if any(e[:16]):
            a, b = struct.unpack_from("<QQ", e, 32)
            out.append(Part(i + 1, NTFS if e[:4] == b"\xa2\xa0\xd0\xeb" else 0xEF if e[:4] == b"\x28\x73\x2a\xc1"
                            else 0x83, a, b - a + 1))
    return out


class Plan:
    """A disk and the changes wanted on it."""

    def __init__(self, disk, number=0):
        self.disk, self.number = disk, number
        self.reset()

    def reset(self):
        """Forget the changes and read the disk again."""
        from kernel import ata
        disk = self.disk
        self.sectors = min(disk.sectors, MAX_SECTORS)
        self.label = getattr(disk, "model", None) or \
            {"ATADisk": "Disco IDE", "AHCIDisk": "Disco SATA", "NVMe": "Disco NVMe",
             "VirtioBlk": "Disco virtual"}.get(disk.__class__.__name__, "Disco")
        first = disktool.read_sector(disk, 0)
        self.old = [Part(*p) for p in disktool.partitions(disk)]
        self.erased, self.all = [], False
        if any(p.kind == 0xEE for p in self.old):
            self.scheme, self.old = "GPT", _gpt_parts(disk)
        elif self.old:
            self.scheme = "MBR"
        elif first[0x36:0x39] == b"FAT" or first[0x52:0x55] == b"FAT":
            self.scheme = "sin particiones, con archivos"
        elif ata.blank(disk):
            self.scheme = "vacío"
        else:
            self.scheme = "datos de otro sistema"
        self.parts = list(self.old)
        if self.scheme == "vacío":
            self.all = True                        # nothing to lose: free to arrange

    def title(self):
        return "Disco %d: %s, %s (%s)" % (self.number, self.label, size_text(self.sectors),
                                          "se usará entero" if self.all and self.scheme != "vacío" else self.scheme)

    def editable(self):
        return self.all or self.scheme == "MBR"

    def rows(self):
        """Partitions and free spaces, in order."""
        if not self.editable():
            return list(self.parts)
        out, at = [], ALIGN
        for p in sorted(self.parts, key=lambda p: p.start):
            if p.start - at >= ALIGN:
                out.append(Part(0, 0, at, p.start - at))
            out.append(p)
            at = max(at, (p.start + p.count + ALIGN - 1) // ALIGN * ALIGN)
        if self.sectors - at >= ALIGN:
            out.append(Part(0, 0, at, (self.sectors - at) // ALIGN * ALIGN))
        return out

    # ---- changes, only here in memory ----
    def delete(self, part):
        if not self.editable():
            raise ValueError("Este disco solo se puede usar entero")
        self.parts.remove(part)
        if not part.new:
            self.erased.append(part)

    def create(self, gap, mib=None):
        if not self.editable():
            raise ValueError("Este disco solo se puede usar entero")
        used = [p.n for p in self.parts]
        free = [n for n in (1, 2, 3, 4) if n not in used]
        if not free:
            raise ValueError("Este disco ya tiene 4 particiones: elimina una")
        count = gap.count if mib is None else min(gap.count, mib << 11)
        if count < ALIGN:
            raise ValueError("Tamaño no válido")
        part = Part(free[0], FAT, gap.start, count, new=True)
        self.parts.append(part)
        return part

    def format(self, part):
        if part.kind in EXTENDED:
            raise ValueError("Una partición extendida contiene otras: no se puede formatear")
        part.erase = True

    def whole(self):
        """Use all of the disk: everything on it goes."""
        self.erased = [p for p in self.old]
        self.parts, self.all = [], True
        return self.create(self.rows()[0])

    def loses(self):
        """Is there anything on the disk that these changes destroy?"""
        return bool(self.erased) or any(p.erase and not p.new for p in self.parts) or \
            (self.all and self.scheme != "vacío")

    def problem(self, part):
        """Why SnakeyOS cannot go on this row, or None."""
        if not self.editable():
            return "Con una tabla %s, usa el disco entero" % self.scheme if self.scheme == "GPT" else \
                "Este disco no tiene particiones: usa el disco entero"
        if part.kind in EXTENDED:
            return "No se puede instalar en una partición extendida"
        if part.count >> 11 < MIN_MIB:
            return "Demasiado pequeña: hacen falta %d MB" % MIN_MIB
        if min([p.start for p in self.parts] + [ALIGN]) < ALIGN:
            return "La primera partición empieza demasiado pronto y no deja sitio para el arranque"
        if not part.n and len(self.parts) >= 4:
            return "Este disco ya tiene 4 particiones: elimina una"
        return None

    def summary(self, part):
        """What will happen, one line each."""
        out = []
        if self.all and self.scheme != "vacío":
            out.append("Se borrará TODO el disco %d" % self.number)
        else:
            out += ["Se eliminará la partición %d (%s)" % (p.n, size_text(p.count)) for p in self.erased]
        for p in self.parts:
            if p is part:
                continue
            out.append("%s la partición %d (%s)" % ("Se creará" if p.new else "Se formateará" if p.erase else
                                                    "No se toca", p.n, size_text(p.count)))
        out.append("SnakeyOS irá en la partición %d (%s)%s" % (
            part.n, size_text(part.count), "" if part.new else ", que se formateará"))
        return out


def plans():
    return [Plan(d, i) for i, d in enumerate(disktool.disks())]


def release():
    """Let go of the disk mounted at /disk: it may be the one to erase."""
    from kernel import ata
    if ata.fs is not None:
        ata.sync_all()
        try:
            os.chdir("/")
            vfs.umount("/disk")
        except OSError:
            pass
        ata.fs = ata.disk = None
        for folder in ("/disk", "/disk/etc"):       # the programs still expect one: in memory from now on
            try:
                os.mkdir(folder)
            except OSError:
                pass


def _system_image():
    """The boot archive this system started from, still whole in memory."""
    info = _kernel.info()
    return memoryview(uctypes.bytearray_at(info["initrd_start"], info["initrd_end"] - info["initrd_start"]))


def _put(path, data, tick):
    with open(path, "wb") as f:
        for i in range(0, len(data), CHUNK):
            f.write(data[i:i + CHUNK])
            tick(min(CHUNK, len(data) - i))


def _same(path, data, tick):
    buf = bytearray(CHUNK)
    mv = memoryview(buf)
    with open(path, "rb") as f:
        for i in range(0, len(data), CHUNK):
            n = min(CHUNK, len(data) - i)
            if f.readinto(mv[:n]) != n or mv[:n] != data[i:i + n]:
                raise OSError("lo escrito en el disco no coincide (%s)" % path)
            tick(n)


def _boot_menu(plan, part):
    others = "".join(WINDOWS % (p.n, p.n) for p in plan.parts if p.kind == NTFS and not p.erase)
    return GRUB_CFG % (10 if others else 3, "menu" if others else "hidden", others)


def install(plan, part, settings=None, step=lambda share, text: None):
    """Make the plan's changes and install on `part`. step(0..1, text) is called as it
    goes. settings: the new system's first /disk/etc/pyos.json. Raises OSError or
    ValueError; the boot code and the table are then still the old ones (or, when
    the whole disk was to be used, empty)."""
    if not available():
        raise OSError("esta copia de SnakeyOS no trae los archivos de instalación")
    if plan.problem(part):
        raise ValueError(plan.problem(part))
    if part not in plan.parts:
        raise ValueError("esa partición ya no está en el plan")
    disk = plan.disk
    step(0, "Preparando el disco")
    release()

    def read(name):
        with open(SOURCE + name, "rb") as f:
            return f.read()

    stage1, core = read("boot.img"), read("core%d.img" % part.n)
    core += bytes(-len(core) % SECTOR)
    if len(stage1) != SECTOR or len(core) > (ALIGN - 1) * SECTOR:
        raise ValueError("archivos de arranque dañados")
    before = bytes(disktool.read_sector(disk, 0))
    files = [("boot/kernel.bin", memoryview(read("kernel.bin"))), ("boot/pyfs.img", _system_image()),
             ("boot/grub/grub.cfg", memoryview(_boot_menu(plan, part).encode())),
             ("EFI/BOOT/BOOTX64.EFI", memoryview(read("BOOTX64.EFI")))]
    if not plan.all:
        files.append(("boot/mbr.old", memoryview(before)))      # the sector this replaces
    if settings:
        import json
        files.append(("etc/pyos.json", memoryview(json.dumps(settings).encode())))
    total = 2 * sum(len(d) for _, d in files)

    if plan.all:
        # nothing of the old system: its table (and GPT's copy at the end) and boot code
        zero = bytes(64 * SECTOR)
        for n in range(0, ALIGN, 64):
            disk.writeblocks(n, zero)
        disk.writeblocks(disk.sectors - 64, zero)
        disk.ioctl(3, 0)
    step(0.02, "Dando formato")
    for p in plan.parts:
        if p.erase or p is part:
            vfs.VfsFat.mkfs(disktool.Partition(disk, p.start, p.count))
    vfs.mount(vfs.VfsFat(disktool.Partition(disk, part.start, part.count)), AT)
    done = [0]
    try:
        def tick(text):
            def add(n):
                done[0] += n
                step(0.05 + 0.9 * done[0] / total, text)
            return add

        for folder in ("boot", "boot/grub", "EFI", "EFI/BOOT", "etc"):
            os.mkdir(AT + "/" + folder)
        for name, data in files:
            _put(AT + "/" + name, data, tick("Copiando el sistema"))
        disk.ioctl(3, 0)
        for name, data in files:
            _same(AT + "/" + name, data, tick("Comprobando lo copiado"))
    finally:
        vfs.umount(AT)
    disk.ioctl(3, 0)

    # everything is there and right: now the disk may start it
    step(0.96, "Escribiendo el arranque")
    disk.writeblocks(1, core)
    mbr = bytearray(stage1)
    mbr[440:446] = (crypto.random_bytes(4) + b"\0\0") if plan.all else before[440:446]     # the disk's own number:
    table = bytearray(64)                                                            # Windows looks for it
    for p in plan.parts:
        i = 16 * (p.n - 1)
        if p.new or p is part or p.erase or plan.all:
            table[i:i + 16] = struct.pack("<B3sB3sII", 0x80 if p is part else 0, b"\xfe\xff\xff", FAT,
                                          b"\xfe\xff\xff", p.start, p.count)
        else:
            table[i:i + 16] = before[446 + i:462 + i]
            table[i] = 0                                         # one active partition: ours
    mbr[446:510] = table
    mbr[510:512] = b"\x55\xaa"
    disk.writeblocks(0, mbr)
    disk.ioctl(3, 0)
    back = bytearray(len(core))
    disk.readblocks(1, back)
    if back != core or disktool.read_sector(disk, 0) != mbr:
        raise OSError("el arranque no se escribió bien")
    step(1, "Instalado")
