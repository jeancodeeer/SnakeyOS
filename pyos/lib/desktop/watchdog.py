# An app stuck in a loop must not freeze the desktop. The desktop runs app code
# inside `with watchdog.watch(window):`; a thread of its own checks the clock and
# raises Hang in the desktop's thread when that code has not returned for LIMIT
# seconds. The window is then closed. (A loop inside a native/viper function is
# only stopped when it returns.)
import time
import _thread
import _kernel

LIMIT = 12          # seconds; slow but honest work (a big document) stays below


class Hang(BaseException):      # not an Exception: apps' own handlers let it pass
    pass


class _Watch:
    def __init__(self):
        self.win = None
        self.since = 0
        self.ui = None          # the desktop's thread
        self.wm = None
        self.alive = False

    def __call__(self, win):
        self.win, self.since = win, time.ticks_ms()
        return self

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        win, self.win = self.win, None
        if kind is not Hang:
            return False
        self.wm.drop(win)
        return True

    def pause(self):
        """Full-screen programs take as long as they like."""
        self.win = None

    def start(self, wm):
        self.wm, self.ui, self.alive = wm, _thread.get_ident(), True
        _thread.start_new_thread(self._run, ())

    def stop(self):
        self.alive = False
        self.win = None

    def _run(self):
        while self.alive:
            time.sleep_ms(500)
            if self.win is not None and time.ticks_diff(time.ticks_ms(), self.since) > LIMIT * 1000:
                self.since = time.ticks_ms()
                _kernel.thread_raise(self.ui, Hang)


watch = _Watch()
