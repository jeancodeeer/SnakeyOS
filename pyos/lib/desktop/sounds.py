# Pure Python + PyGame synthesized macOS-inspired Liquid Glass UI sound effects.
# Generates compact 22050 Hz 16-bit mono PCM buffers lazily on first play,
# never interrupting active audio (Music/Videos) unless priority=True.
import math
import struct
import time

RATE = 22050
_cache = {}
_last_at = {}


def enabled():
    try:
        from pyos import settings
        return settings.get("sonidos_sistema") is not False
    except Exception:
        return True


def _env_samples(length, attack=0.005, decay=5.0):
    n = max(1, length)
    att = max(1, int(RATE * attack))
    out = []
    for i in range(n):
        a = (i / att) if i < att else 1.0
        d = math.exp(-decay * i / n)
        out.append(a * d)
    return out


def _tone(freq, secs, vol=0.28, decay=5.0, f_end=None, h2=0.22, attack=0.004):
    n = max(1, int(RATE * secs))
    att = max(1, int(RATE * attack))
    out = [0.0] * n
    phase = 0.0
    two_pi = 2.0 * math.pi
    for i in range(n):
        t = i / n
        f = freq if f_end is None else (freq + (f_end - freq) * t)
        phase += two_pi * f / RATE
        env = (i / att if i < att else 1.0) * math.exp(-decay * t)
        s = math.sin(phase) + h2 * math.sin(phase * 2.0)
        out[i] = vol * env * s
    return out


def _mix(*parts):
    length = max(int(s * RATE) + len(p) for s, p in parts)
    out = [0.0] * length
    for start, p in parts:
        o = int(start * RATE)
        for i, v in enumerate(p):
            out[o + i] += v
    return out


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
    return out


def _pack(samples):
    buf = bytearray(len(samples) * 2)
    o = 0
    for v in samples:
        if v > 1.0:
            v = 1.0
        elif v < -1.0:
            v = -1.0
        struct.pack_into("<h", buf, o, int(v * 31000))
        o += 2
    return bytes(buf)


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
        data = _pack(_build_samples(name))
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
