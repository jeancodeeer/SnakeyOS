# Pure Python + PyGame synthesized macOS-inspired Liquid Glass UI sound effects.
# Generates compact 22050 Hz 16-bit mono PCM buffers lazily on first play,
# never interrupting active audio (Music/Videos) unless priority=True.
#
# The tones are made in fixed point by viper functions (a sine table, a phase
# accumulator, an envelope multiplied down sample by sample): the start-up
# chord takes a few tens of ms instead of ~0.8 s with math.sin/math.exp per
# sample, and differs from the floating-point version by a sample value or two
# out of 31000. On ARM64 (no native emitter) the same functions run as plain
# Python, so every value they keep is masked.
import math
import micropython
import time
from array import array

RATE = 22050
_cache = {}
_last_at = {}
_SINE = []                 # one sine cycle, 1024 steps + 1, as +-32767


def enabled():
    try:
        from pyos import settings
        return settings.get("sonidos_sistema") is not False
    except Exception:
        return True


def _sine():
    if not _SINE:
        _SINE.append(array("i", [int(round(32767 * math.sin(2 * math.pi * k / 1024))) for k in range(1025)]))
    return _SINE[0]


@micropython.viper
def _tone_into(mix: ptr32, o: int, n: int, att: int, step: int, amp: int, k: int, inc: int, dinc: int,
               h2: int, sine: ptr32):
    """Add a tone of n samples at mix[o:]. att: attack samples, step: 2**30 / att;
    amp: peak in 1/256 of an output step; k: the per-sample decay factor
    (2**30 = 1.0); inc, dinc: the phase step and how it changes each sample
    (cycles * 2**48); h2: second harmonic (2**15 = 1.0). sine: _sine()."""
    mask = 0xFFFFFFFFFFFF
    phase = 0
    env = 1 << 30
    i = 0
    while i < n:
        phase = (phase + inc) & mask
        inc += dinc
        idx = phase >> 38
        frac = (phase >> 22) & 0xFFFF
        a = int(sine[idx])
        a = ((a + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        b = int(sine[idx + 1])
        b = ((b + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        s = a + (((b - a) * frac) >> 16)
        p2 = (phase << 1) & mask
        idx = p2 >> 38
        frac = (p2 >> 22) & 0xFFFF
        a = int(sine[idx])
        a = ((a + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        b = int(sine[idx + 1])
        b = ((b + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        s += (h2 * (a + (((b - a) * frac) >> 16))) >> 15
        lvl = (amp * env) >> 30
        if i < att:
            lvl = (lvl * (i * step)) >> 30
        v = int(mix[o + i])
        v = ((v + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        v += (lvl * s) >> 15
        mix[o + i] = v
        env = (env * k) >> 30
        i += 1


@micropython.viper
def _to_pcm16(mix: ptr32, n: int, out: ptr8):
    """Mixed samples (1/256 of an output step) -> 16-bit little-endian, +-31000."""
    i = 0
    while i < n:
        v = int(mix[i])
        v = ((v + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        if v < 0:
            v = 0 - ((0 - v) >> 8)
        else:
            v = v >> 8
        if v > 31000:
            v = 31000
        elif v < -31000:
            v = -31000
        out[2 * i] = v & 0xFF
        out[2 * i + 1] = (v >> 8) & 0xFF
        i += 1


def _tone(freq, secs, vol=0.28, decay=5.0, f_end=None, h2=0.22, attack=0.004):
    """A tone, as the parameters _tone_into takes (it is made by _render)."""
    n = max(1, int(RATE * secs))
    att = max(1, int(RATE * attack))
    f_end = freq if f_end is None else f_end
    scale = float(1 << 48) / RATE
    return ("tone", n, att, (1 << 30) // att, int(vol * 31000 * 256), int(math.exp(-decay / n) * (1 << 30)),
            int(freq * scale), int((f_end - freq) / n * scale), int(h2 * 32768))


def _noise_rustle(secs=0.11, vol=0.16):
    n = max(1, int(RATE * secs))
    out = [0.0] * n
    seed = 2463534242
    prev = 0.0
    for i in range(n):
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        rnd = ((seed >> 16) / 32768.0) - 1.0
        hp = rnd - prev * 0.72
        prev = rnd
        t = i / n
        env = math.sin(math.pi * min(1.0, t * 5.0)) * math.exp(-4.0 * t)
        out[i] = vol * env * hp
    return ("samples", n, out)


def _mix(*parts):
    """parts: (start seconds, sound) -> a list of (start sample, sound)."""
    return [(int(start * RATE), p) for start, p in parts]


def _length(part):
    return part[1]


def _render(parts):
    """A sound (_tone, _noise_rustle or _mix) -> 16-bit PCM bytes."""
    if parts and isinstance(parts[0], str):
        parts = [(0, parts)]
    length = max(o + _length(p) for o, p in parts)
    mix = array("i", [0] * length)
    for o, p in parts:
        if p[0] == "tone":
            _tone_into(mix, o, p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[8], _sine())
        else:
            for i, v in enumerate(p[2]):
                mix[o + i] += int(v * 31000 * 256)
    out = bytearray(2 * length)
    _to_pcm16(mix, length, out)
    return bytes(out)


def _build_samples(name):
    if name == "startup":
        return _mix(
            (0.00, _tone(523.25, 0.72, 0.18, 3.2, h2=0.18, attack=0.018)),
            (0.06, _tone(659.25, 0.68, 0.16, 3.4, h2=0.15, attack=0.018)),
            (0.12, _tone(783.99, 0.64, 0.16, 3.6, h2=0.12, attack=0.018)),
            (0.19, _tone(987.77, 0.58, 0.13, 3.8, h2=0.10, attack=0.020)),
            (0.26, _tone(1174.66, 0.54, 0.11, 4.0, h2=0.08, attack=0.022)),
        )
    if name == "click":
        return _tone(1350.0, 0.022, 0.18, 9.0, f_end=720.0, h2=0.12, attack=0.001)
    if name == "menu":
        return _tone(1120.0, 0.016, 0.14, 10.0, f_end=880.0, h2=0.08, attack=0.001)
    if name == "focus":
        return _tone(640.0, 0.022, 0.11, 8.5, f_end=740.0, h2=0.10, attack=0.002)
    if name == "open":
        return _mix(
            (0.00, _tone(523.25, 0.075, 0.16, 6.0, f_end=659.25, h2=0.20, attack=0.003)),
            (0.03, _tone(783.99, 0.090, 0.14, 5.5, h2=0.12, attack=0.004)),
        )
    if name == "close":
        return _mix(
            (0.00, _tone(560.0, 0.075, 0.15, 6.5, f_end=360.0, h2=0.12, attack=0.003)),
            (0.02, _tone(340.0, 0.075, 0.10, 7.0, f_end=250.0, h2=0.08, attack=0.004)),
        )
    if name == "minimize":
        return _tone(720.0, 0.11, 0.15, 5.5, f_end=310.0, h2=0.14, attack=0.004)
    if name == "maximize":
        return _tone(360.0, 0.10, 0.15, 5.5, f_end=690.0, h2=0.14, attack=0.004)
    if name == "notify":
        return _mix(
            (0.00, _tone(880.0, 0.14, 0.20, 6.0, h2=0.18, attack=0.003)),
            (0.08, _tone(1318.51, 0.20, 0.20, 5.0, h2=0.14, attack=0.003)),
        )
    if name == "error":
        return _mix(
            (0.00, _tone(245.0, 0.10, 0.24, 6.5, f_end=210.0, h2=0.28, attack=0.003)),
            (0.09, _tone(190.0, 0.14, 0.22, 5.5, f_end=155.0, h2=0.25, attack=0.003)),
        )
    if name == "trash":
        return _noise_rustle(0.11, 0.18)
    if name == "screenshot":
        return _mix(
            (0.00, _tone(1600.0, 0.018, 0.20, 12.0, f_end=900.0, h2=0.25, attack=0.001)),
            (0.032, _tone(1250.0, 0.022, 0.18, 11.0, f_end=680.0, h2=0.20, attack=0.001)),
        )
    if name == "point":
        return _mix(
            (0.00, _tone(660.0, 0.06, 0.18, 6.5, h2=0.15, attack=0.002)),
            (0.04, _tone(990.0, 0.09, 0.18, 5.5, h2=0.12, attack=0.002)),
        )
    if name == "gameover":
        return _mix(
            (0.00, _tone(440.0, 0.11, 0.20, 5.0, h2=0.18, attack=0.004)),
            (0.09, _tone(349.23, 0.11, 0.19, 5.0, h2=0.18, attack=0.004)),
            (0.18, _tone(261.63, 0.18, 0.20, 4.2, h2=0.18, attack=0.004)),
        )
    if name == "card":
        return _tone(950.0, 0.020, 0.14, 11.0, f_end=520.0, h2=0.10, attack=0.001)
    return _tone(880.0, 0.03, 0.15, 8.0)


NAMES = (
    "startup", "click", "menu", "focus", "open", "close",
    "minimize", "maximize", "notify", "error", "trash",
    "screenshot", "point", "gameover", "card",
)


def pcm(name):
    """Return raw 22050 Hz 16-bit mono PCM bytes for a named UI sound."""
    data = _cache.get(name)
    if data is None:
        if len(_cache) > 24:
            _cache.clear()
        data = _render(_build_samples(name))
        _cache[name] = data
    return data


def clear_cache():
    _cache.clear()
    _last_at.clear()


def play(name, priority=False):
    """Play a synthesized UI sound effect without blocking or cutting off music/video."""
    if not enabled():
        return False
    try:
        from kernel import sound
        if sound.card is None:
            # No sound card (the desktop looked for one at start-up): nothing to
            # synthesize, and pygame.mixer would probe the PCI bus again on every call.
            return False
    except ImportError:
        sound = None
    now = time.ticks_ms()
    prev = _last_at.get(name, 0)
    if prev and time.ticks_diff(now, prev) < 35:
        return False
    _last_at[name] = now
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        if not priority and pygame.mixer.get_busy():
            return False
        raw = pcm(name)
        if sound is not None:
            sound.play(raw, RATE, 1, 16)
            return True
        snd = pygame.mixer.Sound(buffer=raw)
        snd.play()
        return True
    except Exception:
        return False
