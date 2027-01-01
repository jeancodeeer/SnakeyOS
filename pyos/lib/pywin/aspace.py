# The memory a Windows program can see.
#
# A guest runs in ring 3 on page tables of its own: the same identity mapping
# as the kernel's, all of it out of its reach, except the pages given to it
# here (its images, stacks, heap and thunks). Tables that need a change are
# copied first; the others are shared with the kernel.
#
# A program that cannot be moved (no relocations, the usual 0x400000) gets the
# physical RAM at its own address: the kernel is loaded at 32 MiB to leave the
# RAM below free for that.
import struct
import _kernel
from kernel import mm
from kernel.hw import peek64, poke64
from pywin import mem

P, W, U, HUGE = 1, 2, 4, 0x80
ADDR = 0x000FFFFFFFFFF000
PAGE = 4096
LOW_START, LOW_END = 0x200000, 0x2000000     # the window for fixed addresses
_low_used = []                                # [(start, end)] taken by running programs


def _usable(start, end):
    """Is [start, end) free RAM in the low window (and not holding boot data)?"""
    if start < LOW_START or end > LOW_END:
        return False
    info = _kernel.info()
    if start < info["initrd_end"] and end > info.get("initrd_start", info["initrd_end"]):
        return False
    for base, length, kind in mm.memory_map():
        if kind == 1 and base <= start and end <= base + length:
            return True
    return False


def claim_low(start, size):
    """Take the fixed range for a program. True if it is now ours."""
    end = start + ((size + PAGE - 1) & ~(PAGE - 1))
    if not _usable(start, end) or any(start < e and end > s for s, e in _low_used):
        return False
    _low_used.append((start, end))
    return True


def release_low(start):
    for r in _low_used:
        if r[0] == start:
            _low_used.remove(r)
            return


class AddressSpace:
    def __init__(self):
        self.tables = set()                  # the page tables that are ours
        self.regions = []                    # what mem.py may touch for this program
        self.root = self._copy(_kernel.cr(3) & ADDR)

    def _table(self, data):
        t = mm.alloc_frame()
        mem.raw_write(t, data)
        self.tables.add(t)
        return t

    def _copy(self, table):
        return self._table(mem.raw_read(table, PAGE))

    def _leaf_table(self, va):
        """Our own page table (4 KiB entries) that covers va."""
        table = self.root
        for shift in (39, 30, 21):
            slot = table + ((va >> shift) & 0x1FF) * 8
            entry = peek64(slot)
            child = entry & ADDR
            if not entry & P:
                child = self._table(bytes(PAGE))
            elif entry & HUGE:
                if shift != 21:
                    raise ValueError("unsupported page size at %#x" % va)
                base = entry & 0x000FFFFFFFE00000
                split = bytearray(PAGE)
                for i in range(512):
                    struct.pack_into("<Q", split, 8 * i, (base + i * PAGE) | P | W)
                child = self._table(split)
            elif child not in self.tables:
                child = self._copy(child)
            poke64(slot, child | P | W | U)
            table = child
        return table

    def map(self, va, size, pa=None, writable=True):
        """Let the program use [va, va+size); pa differs from va for images
        that were moved."""
        pa = va if pa is None else pa
        self.regions.append(mem.allow(va & ~4095, (size + (va & 4095) + PAGE - 1) & ~4095))
        flags = P | U | (W if writable else 0)
        for k in range((size + (va & 4095) + PAGE - 1) // PAGE):
            v = (va & ~4095) + k * PAGE
            poke64(self._leaf_table(v) + ((v >> 12) & 0x1FF) * 8, ((pa & ~4095) + k * PAGE) | flags)

    def free(self):
        for r in self.regions:
            mem.disallow(r)
        self.regions = []
        for t in self.tables:
            mm.free_frame(t)
        self.tables = set()
