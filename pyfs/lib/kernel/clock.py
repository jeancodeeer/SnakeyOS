# The date files get when they are written. FAT stores it as one number; the
# file system (C) asks Rust for it, and this task keeps it up to date.
# It is UTC, like the clock chip, so time.localtime(os.stat(f)[8]) is right.
import _kernel


def update():
    import time
    y, mo, d, h, mi, s = time.gmtime()[:6]
    _kernel.fat_time((max(1980, y) - 1980) << 25 | mo << 21 | d << 16 | h << 11 | mi << 5 | s >> 1)


def _task():
    while True:
        update()
        yield 1000


def start():
    if not hasattr(_kernel, "fat_time"):       # a kernel older than this file (after an update)
        return
    from kernel import sched
    update()
    sched.spawn(_task, name="file dates")
