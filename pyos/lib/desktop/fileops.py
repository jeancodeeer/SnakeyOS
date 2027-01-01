# File operations that never lose data: copy, move, trash, restore, delete.
#
#   fileops.start(fileops.Job("copy", ["/disk/a.txt"], "/usb"))   in the background, with a window
#   fileops.Job("copy", [...], folder).run()                      here and now (tests, small things)
#   fileops.undo()                                                takes back the last operation
#
# The rules every operation keeps:
#   - A copy is written under a temporary name (.~N.parcial) and gets its real
#     name only when it is complete and its size has been checked. A folder is
#     copied whole under a temporary name too. On an error, a full disk or
#     Cancel, the half copy is deleted.
#   - Something that is moved to another disk is deleted only after its copy is
#     complete and in place.
#   - Something that is replaced is set aside first and goes to the trash after.
import os
import time
import _thread
from desktop import places
from desktop.places import join, basename, parent, is_dir, mount_of

CHUNK = 65536
TEMP = ".~%d.parcial"

QUESTION_WAIT = 60


class Cancelled(Exception):
    pass


class OpError(Exception):
    """A problem explained in Spanish, for people."""


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def explain(e):
    """An error in words people understand."""
    if isinstance(e, OpError) or isinstance(e, ValueError):
        return str(e)
    if isinstance(e, MemoryError):
        return "No queda memoria."
    code = e.args[0] if isinstance(e, OSError) and e.args else None
    words = {28: "No queda espacio en el disco.", 2: "Ya no existe.", 13: "Está protegido o en uso.",
             17: "Ya existe algo con ese nombre.", 22: "El nombre no es válido en este disco.",
             30: "El disco es de solo lectura.", 5: "Error al leer o escribir en el disco.",
             1: "No está permitido.", 19: "El disco no está conectado.", 16: "El disco está ocupado."}
    return words.get(code) or "Error: %s" % (e if str(e) else repr(e))


def same(a, b):
    """The same path? (names on a FAT disk do not tell a from A)"""
    a, b = a.rstrip("/") or "/", b.rstrip("/") or "/"
    return a == b or (a.lower() == b.lower() and mount_of(a) != "/" and mount_of(b) != "/")


def inside(path, folder):
    """Is path that folder, or something in it?"""
    folder = folder.rstrip("/")
    return same(path, folder or "/") or (path.lower() if mount_of(path) != "/" else path).startswith(
        (folder.lower() if mount_of(folder or "/") != "/" else folder) + "/")


def temp_path(folder):
    n = 1
    while exists(join(folder, TEMP % n)):
        n += 1
    return join(folder, TEMP % n)


def entries(folder):
    """[(name, is folder, size)] of a folder; one trip to the disk."""
    out = []
    for e in os.ilistdir(folder):
        name, d = e[0], e[1] & 0x4000 != 0
        size = e[3] if len(e) > 3 else -1
        if size < 0:
            size = 0 if d else os.stat(join(folder, name))[6]
        out.append((name, d, 0 if d else size))
    return out


def measure(paths, cluster=1, check=None):
    """(bytes, files) of everything under these paths (bytes as they take up on the disk)."""
    total = count = 0

    def add(size):
        return ((size + cluster - 1) // cluster) * cluster
    for p in paths:
        if check:
            check()
        if is_dir(p):
            total += cluster if cluster > 1 else 0
            for name, d, size in entries(p):
                if d:
                    t, c = measure([join(p, name)], cluster, check)
                    total += t
                    count += c
                else:
                    total += add(size)
                    count += 1
        else:
            total += add(os.stat(p)[6])
            count += 1
    return total, count


def _discard(path):
    try:
        if exists(path):
            places.remove(path)
    except OSError:
        pass


_lock = _thread.allocate_lock()                # one at a time: names in the trash, the undo list
UNDO = []                                      # [(what it was, [step...])], the last one last
RUNNING = []                                   # jobs going on now


class Job:
    """One operation. kind: copy, move, trash, delete, restore, or a function(job) with its title."""
    TITLES = {"copy": "Copiando", "move": "Moviendo", "trash": "Enviando a la papelera",
              "delete": "Borrando", "restore": "Restaurando", "undo": "Deshaciendo"}
    DONE = {"copy": "Copiar", "move": "Mover", "trash": "Enviar a la papelera", "restore": "Restaurar"}

    def __init__(self, kind, paths, dest=None, policy=None, work=None, title=None, on_done=None):
        self.kind, self.paths, self.dest = kind, [p.rstrip("/") or "/" for p in paths], dest
        self.policy = policy                   # what to do with every conflict, or None to ask
        self.work = work
        self.title = title or self.TITLES.get(kind, "Trabajando")
        self.on_done = on_done
        self.total = self.done = 0             # bytes
        self.count = self.count_done = 0       # files
        self.current = ""
        self.errors = []                       # [(path, words)]
        self.skipped = 0
        self.cancel = False
        self.finished = False
        self.question = None                   # {"src", "dst", "dir"}: waiting for an answer
        self.answer = None
        self.made = []                         # what appeared: to select it in the window
        self.steps = []                        # how to undo it
        self.t0 = time.ticks_ms()
        self.window = None
        self.background = False
        self.changed = set()                   # folders whose contents changed

    # ---- called by the work ----
    def check(self):
        if self.cancel:
            raise Cancelled()
        if self.background and self.window is None and time.ticks_diff(time.ticks_ms(), self.t0) > 600:
            show(self)

    def advance(self, n=0, files=0):
        self.done += n
        self.count_done += files

    def ask(self, src, dst, d):
        """What to do with a name that is taken: skip, keep (both), replace, merge."""
        if self.policy:
            return self.policy if self.policy != "merge" or d else "replace"
        if not self.background:
            return "skip"
        self.answer = None
        self.question = {"src": src, "dst": dst, "dir": d}
        show(self)
        while self.answer is None and not self.cancel:
            time.sleep_ms(QUESTION_WAIT)
        self.question = None
        self.t0 = time.ticks_ms()
        if self.cancel:
            raise Cancelled()
        what, always = self.answer
        if always:
            self.policy = what
        return what if what != "merge" or d else "replace"

    # ---- running ----
    def run(self):
        try:
            if self.work:
                self.work(self)
            else:
                getattr(self, "_" + self.kind)()
        except Cancelled:
            self.cancel = True
        except (OSError, OpError, ValueError, MemoryError) as e:
            self.errors.append((self.current or (self.paths[0] if self.paths else ""), explain(e)))
        finally:
            if self.steps and self.kind in self.DONE:
                UNDO.append((self.DONE[self.kind], self.steps))
                if len(UNDO) > 30:
                    UNDO.pop(0)
            self.finished = True
        return self

    def _each(self, fn):
        """fn for every path; an error in one does not stop the others, a full disk does."""
        for p in self.paths:
            self.check()
            self.current = p
            try:
                fn(p)
            except Cancelled:
                raise
            except (OSError, OpError, ValueError) as e:
                self.errors.append((p, explain(e)))
                if isinstance(e, OSError) and e.args and e.args[0] in (28, 5, 19):
                    break

    def _room(self, paths, folder):
        """Stop before starting when it will not fit."""
        sp = None
        try:
            st = os.statvfs(folder)
            sp = st[3] * (st[1] or st[0])
        except (OSError, AttributeError):
            pass
        need, files = measure(paths, st[0] if sp is not None else 1, self.check)
        self.total, self.count = measure(paths, 1, self.check)[0], files
        if sp is not None and need > sp:
            raise OpError("No cabe: hacen falta %s y en «%s» quedan %s libres." % (
                size_text(need), places.label(mount_of(folder)), size_text(sp)))

    def _copy(self):
        self._room(self.paths, self.dest)
        self._each(lambda p: transfer(p, self.dest, False, self))

    def _move(self):
        here = mount_of(self.dest)
        far = [p for p in self.paths if mount_of(p) != here]
        if far:
            self._room(far, self.dest)
        else:
            self.count = len(self.paths)
        self._each(lambda p: transfer(p, self.dest, True, self))

    def _trash(self):
        far = [p for p in self.paths if mount_of(p) != mount_of(places.trash())]
        if far:
            self._room(far, places.trash())
        self.count = len(self.paths)

        def one(p):
            name = trash_one(p, self)
            if name:
                self.steps.append(("trashed", name))
            self.changed.add(parent(p))
            self.changed.add(places.trash())
            self.advance(0, 1)
        self._each(one)

    def _delete(self):
        self.count = measure(self.paths, 1, self.check)[1]

        def one(p):
            if places.protected(p):
                raise OpError("El sistema necesita esa carpeta: no se puede borrar.")
            self.changed.add(parent(p))
            self._remove(p)
        self._each(one)
        if any(inside(p, places.trash()) for p in self.paths):
            forget_trash([basename(p) for p in self.paths if not exists(p)])

    def _remove(self, p):
        self.check()
        if is_dir(p):
            for n in os.listdir(p):
                self._remove(join(p, n))
            os.rmdir(p)
        else:
            os.remove(p)
            self.advance(0, 1)

    def _restore(self):
        self.count = len(self.paths)

        def one(p):
            to = restore_one(basename(p), self)
            self.made.append(to)
            self.steps.append(("created", to))
            self.changed.add(parent(to))
            self.changed.add(places.trash())
            self.advance(0, 1)
        self._each(one)


# ---- one file, one folder, one item ----

class _Quiet:
    """A job nobody watches."""
    policy = None

    def check(self):
        pass

    def advance(self, n=0, files=0):
        pass


QUIET = _Quiet()


def _pour(src, dst, job):
    """The bytes of src into the new file dst; checks that they are all there."""
    size = 0
    with open(src, "rb") as a:
        with open(dst, "wb") as b:
            buf = bytearray(CHUNK)
            view = memoryview(buf)
            while True:
                job.check()
                n = a.readinto(buf)
                if not n:
                    break
                if b.write(view[:n]) != n:
                    raise OSError(28)
                size += n
                job.advance(n)
    if os.stat(dst)[6] != size:
        raise OSError(5)
    job.advance(0, 1)


def _pour_tree(src, dst, job):
    os.mkdir(dst)
    for name, d, _ in entries(src):
        if d:
            _pour_tree(join(src, name), join(dst, name), job)
        else:
            job.current = join(src, name)
            _pour(join(src, name), join(dst, name), job)


def copy_to(src, dst, job=QUIET):
    """Copy src (a file or a folder) to the path dst, which must be free. All or nothing."""
    d = is_dir(src)
    if d and inside(dst, src):
        raise OpError("No se puede copiar una carpeta dentro de sí misma.")
    why = places.check_name(basename(dst))
    if why:
        raise OpError(why)
    tmp = temp_path(parent(dst))
    try:
        (_pour_tree if d else _pour)(src, tmp, job)
        if exists(dst):                        # somebody took the name meanwhile
            raise OSError(17)
        os.rename(tmp, dst)
    except BaseException:
        _discard(tmp)
        raise


def move_to(src, dst, job=QUIET):
    """Move src to the path dst, which must be free: at once on the same disk;
    on another one, a complete copy first and only then goes the original."""
    if inside(dst, src) and not same(dst, src):
        raise OpError("No se puede mover una carpeta dentro de sí misma.")
    if not same(dst, src) and exists(dst):
        raise OSError(17)
    if mount_of(src) == mount_of(dst):
        os.rename(src, dst)
        job.advance(0, 1)
    else:
        copy_to(src, dst, job)
        places.remove(src)


def transfer(src, folder, move, job, name=None):
    """Copy or move src into folder; a taken name is asked about (job.ask)."""
    if not exists(src):
        raise OSError(2)
    if move and places.protected(src):
        raise OpError("El sistema necesita esa carpeta: no se puede mover.")
    d = is_dir(src)
    if d and inside(folder, src):
        raise OpError("No se puede %s una carpeta dentro de sí misma." % ("mover" if move else "copiar"))
    dst = join(folder, name or basename(src))
    job.current = src
    replaced = None
    if same(src, dst):
        if move:
            return dst                         # it is already there
        dst = join(folder, copy_name(folder, basename(src)))
    elif exists(dst):
        both = d and is_dir(dst)
        what = job.ask(src, dst, both)
        if what == "skip":
            job.skipped += 1
            return None
        if what == "merge" and both:
            for n in os.listdir(src):
                job.check()
                transfer(join(src, n), dst, move, job)
            if move and not os.listdir(src):
                os.rmdir(src)
                job.steps.append(("folder", src))
                job.changed.add(parent(src))
            job.changed.add(dst)
            return dst
        if what == "replace":
            if inside(src, dst):
                raise OpError("El destino contiene el original: no se puede reemplazar.")
            if places.protected(dst):
                raise OpError("El sistema necesita «%s»: no se puede reemplazar." % basename(dst))
            replaced = dst
        else:
            dst = join(folder, places.unique(folder, basename(src)))
    if replaced is None:
        (move_to if move else copy_to)(src, dst, job)
    else:
        _replace(src, dst, move, job)
    job.steps.append(("moved", src, dst) if move else ("created", dst))
    job.made.append(dst)
    job.changed.add(folder)
    if move:
        job.changed.add(parent(src))
    return dst


def _replace(src, dst, move, job):
    """Put src where dst is. The new one is complete before the old one is touched."""
    folder = parent(dst)
    near = move and mount_of(src) == mount_of(dst)
    ready = src
    if not near:
        ready = temp_path(folder)
        try:
            (_pour_tree if is_dir(src) else _pour)(src, ready, job)
        except BaseException:
            _discard(ready)
            raise
    aside = temp_path(folder)
    try:
        os.rename(dst, aside)
        try:
            os.rename(ready, dst)
        except BaseException:
            os.rename(aside, dst)              # as it was
            raise
    except BaseException:
        if not near:
            _discard(ready)
        raise
    # the old one goes to the trash under its own name
    try:
        job.steps.append(("trashed", trash_one(aside, QUIET, origin=dst)))
        job.changed.add(places.trash())
    except (OSError, OpError):
        # no room in the trash: it stays next to the new one, never lost
        keep = join(folder, places.unique(folder, basename(dst)))
        os.rename(aside, keep)
        job.errors.append((dst, "Lo anterior no cabe en la papelera: queda como «%s»." % basename(keep)))
    if move and not near:
        places.remove(src)


def copy_name(folder, name):
    """'nota (copia).txt', 'nota (copia 2).txt'..."""
    i = name.rfind(".")
    stem, ext = (name[:i], name[i:]) if i > 0 and not is_dir(join(folder, name)) else (name, "")
    n = 1
    while True:
        c = "%s (copia%s)%s" % (stem, "" if n == 1 else " %d" % n, ext)
        if not exists(join(folder, c)):
            return c
        n += 1


def copy_one(src, folder):
    """Copy without asking anything; a taken name becomes 'name 2'. Returns the name."""
    name = places.unique(folder, basename(src))
    copy_to(src, join(folder, name))
    return name


# ---- the trash ----

def trash_one(path, job=QUIET, origin=None):
    """Move something to the trash and note where it was. Returns its name there."""
    path = path.rstrip("/")
    t = places.trash()
    if places.protected(path) or inside(t, path):
        raise OpError("El sistema necesita «%s»: no se puede borrar." % places.label(path))
    if inside(path, t):
        raise OpError("Ya está en la papelera.")
    if not exists(path):
        raise OSError(2)
    if not exists(t):
        os.mkdir(t)
    if origin is None:
        origin = path
    with _lock:
        name = places.unique(t, basename(origin))
        info = places.trash_info()
        info[name] = [origin, time.time()]
        for n in list(info):                   # forget what is no longer there
            if n != name and not exists(join(t, n)):
                del info[n]
        places.save_trash_info(info)           # first the note: a crash cannot leave it without one
        move_to(path, join(t, name), job)
    return name


def restore_one(name, job=QUIET):
    """Take something out of the trash, to where it was. Returns its path now."""
    t = places.trash()
    with _lock:
        info = places.trash_info()
        origin = info.get(name, [None])[0] or join(places.desktop(), name)
        folder = parent(origin)
        make_dirs(folder)
        to = join(folder, places.unique(folder, basename(origin)))
        move_to(join(t, name), to, job)
        if name in info:
            del info[name]
            places.save_trash_info(info)
    return to


def forget_trash(names):
    with _lock:
        info = places.trash_info()
        if any(n in info for n in names):
            for n in names:
                info.pop(n, None)
            places.save_trash_info(info)


def make_dirs(folder):
    if is_dir(folder):
        return
    if exists(folder):
        raise OSError(17)
    make_dirs(parent(folder))
    os.mkdir(folder)


# ---- undo ----

def note(what, steps):
    """Remember something done outside a Job (a rename, a new folder) so it can be undone."""
    UNDO.append((what, steps))
    if len(UNDO) > 30:
        UNDO.pop(0)


def undo_label():
    return UNDO[-1][0] if UNDO else None


def undo_job():
    """A Job that takes back the last operation (None if there is nothing to undo)."""
    if not UNDO:
        return None
    what, steps = UNDO.pop()

    def work(job):
        for i in range(len(steps) - 1, -1, -1):
            st = steps[i]
            job.current = st[1]
            try:
                _undo_step(st, job)
            except (OSError, OpError) as e:
                job.errors.append((st[1], explain(e)))
    j = Job("undo", [], work=work, title="Deshaciendo: " + what)
    j.what = what
    return j


def _undo_step(st, job):
    if st[0] == "created":                     # to the trash, not deleted: it may have been edited since
        if exists(st[1]):
            trash_one(st[1], job)
            job.changed.add(parent(st[1]))
            job.changed.add(places.trash())
    elif st[0] == "moved":
        src, dst = st[1], st[2]
        make_dirs(parent(src))
        if exists(src) and not same(src, dst):
            src = join(parent(src), places.unique(parent(src), basename(src)))
        move_to(dst, src, job)
        job.made.append(src)
        job.changed.add(parent(src))
        job.changed.add(parent(dst))
    elif st[0] == "trashed":
        to = restore_one(st[1], job)
        job.made.append(to)
        job.changed.add(parent(to))
        job.changed.add(places.trash())
    elif st[0] == "folder":
        make_dirs(st[1])
        job.changed.add(parent(st[1]))


# ---- in the background, on the desktop ----

def size_text(n):
    """'1,4 MB', as it is written in Spanish."""
    if n < 1024:
        return "%d B" % n
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return ("%.1f %s" % (n, unit)).replace(".", ",") if n < 100 else "%d %s" % (n, unit)


def _wm():
    from desktop import wm
    return wm.wm


def show(job):
    """Open the window with the progress (or the question) of a job."""
    if job.window is not None:
        return
    job.window = True

    def op():
        from desktop.fileui import JobWindow
        if not job.finished or job.errors:
            job.window = _wm().open(JobWindow, job, name="files")
    _wm().later(op)


def refresh(folders, made=(), job=None):
    """Tell every window that shows these folders to look again."""
    w = _wm()
    if w is None:
        return
    for win in w.windows:
        fn = getattr(win.app, "folder_changed", None)
        if fn:
            fn(folders, made, job)
    if places.desktop() in folders or places.trash() in folders:
        w.icons.reload()


def start(job):
    """Run a job in a thread of its own; its window appears if it takes a while."""
    job.background = True
    RUNNING.append(job)

    def body():
        try:
            job.run()
        finally:
            job.finished = True
            if job in RUNNING:
                RUNNING.remove(job)
            _wm().later(finish)

    def finish():
        refresh(job.changed, job.made, job)
        if job.errors:
            if job.window is None:
                show(job)
        if job.on_done:
            job.on_done(job)
    _thread.start_new_thread(body, ())
    return job
