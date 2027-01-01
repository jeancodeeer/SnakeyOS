"""Video and sound playback (media/: the decoders in Python) in QEMU.

Makes a short MP4 (H.264 Baseline + AAC) and an MP3 with ffmpeg, puts them
on a FAT disk, boots PyKernel and plays them.

    python tools/test_media.py
"""
import ast
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test as T  # noqa: E402

check = T.check


def make_files(folder):
    """prueba.mp4 (320x240, 3 s, 25 fps) and tono.mp3 (3 s), on a 32 MiB FAT disk image."""
    mp4, mp3, disk = folder / "prueba.mp4", folder / "tono.mp3", folder / "media.img"
    run = lambda *a: subprocess.run(["ffmpeg", "-loglevel", "error", "-y"] + list(a), check=True)
    run("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=3", "-f", "lavfi", "-i",
        "sine=frequency=440:duration=3", "-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p",
        "-g", "25", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(mp4))
    run("-f", "lavfi", "-i", "sine=frequency=660:duration=3", "-c:a", "libmp3lame", "-b:a", "128k", str(mp3))
    with open(disk, "wb") as f:
        f.truncate(32 << 20)
    subprocess.run(["mkfs.fat", "-F", "16", str(disk)], check=True, capture_output=True)
    for p in (mp4, mp3):
        subprocess.run(["mcopy", "-i", str(disk), str(p), "::/" + p.name], check=True)
    return disk


def value(m, expr, timeout=60):
    """Run expr in the kernel's Python and read back its repr."""
    out = m.cmd("print('<<' + repr(%s) + '>>')" % expr, timeout)
    text = T.strip_ansi(out) if hasattr(T, "strip_ansi") else out
    start = text.rfind("<<")
    end = text.rfind(">>")
    return ast.literal_eval(text[start + 2:end]) if 0 <= start < end else text


def calculator():
    """The calculator's mathematics, on the host."""
    sys.path.insert(0, str(ROOT / "pyos" / "lib" / "media"))
    import calcengine as E

    def ev(s, **k):
        try:
            return E.fmt(E.evaluate(s, **k))
        except E.CalcError:
            return "error"
    cases = [("2+3×4", "14"), ("0.1+0.2", "0.3"), ("-2^2", "-4"), ("2^3^2", "512"), ("(2+3)×4", "20"),
             ("200+10%", "220"), ("200×10%", "20"), ("5!", "120"), ("sin(180)", "0"), ("raíz(16)", "4"),
             ("2pi", "6.28318530718"), ("1÷3×3", "1"), ("1.5e-7×2", "3e-7"), ("3(4+1)", "15")]
    bad = [(s, ev(s)) for s, w in cases if ev(s) != w]
    check("calculator: precedence, percent, functions, rounding", not bad, bad)
    bad = [s for s in ("1÷0", "raíz(-1)", "ln(0)", "tan(90)", "2+", "9^9^9", "171!", "1..2") if ev(s) != "error"]
    check("calculator: impossible sums say so", not bad, bad)
    check("calculator: programmer mode on 64 bits", E.evaluate("FF AND 0F", base=16) == 15
          and E.evaluate("1<<63", base=10) == -(1 << 63) and E.evaluate("-7÷2", base=10) == -3
          and E.in_base(E.evaluate("NOT 0", base=16), 16) == "F" * 16)
    check("calculator: unit conversion", E.fmt(E.convert(100, 2, 0, 1)) == "212"
          and E.fmt(E.convert(1, 0, 4, 1)) == "1.609344")


def song_tags():
    """ID3 and MP4 tags, on the host (files written here byte by byte)."""
    sys.path.insert(0, str(ROOT / "pyos" / "lib" / "media"))
    import struct
    import tags

    def frame(name, text):
        body = b"\x01" + text.encode("utf-16")
        return name + struct.pack(">I", len(body)) + b"\0\0" + body

    def box(name, body):
        return struct.pack(">I", len(body) + 8) + name + body

    def item(name, value):
        return box(name, box(b"data", b"\0\0\0\1\0\0\0\0" + value.encode()))
    frames = frame(b"TIT2", "Canción") + frame(b"TPE1", "Peña") + frame(b"TRCK", "3/9")
    size = bytes((len(frames) >> s) & 127 for s in (21, 14, 7, 0))
    ilst = item(b"\xa9nam", "Río") + item(b"\xa9ART", "Ana")
    m4a = box(b"ftyp", b"M4A ") + box(b"moov", box(b"udta", box(b"meta", b"\0\0\0\0" + box(b"ilst", ilst))))
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "a.mp3", Path(tmp) / "b.m4a"
        a.write_bytes(b"ID3\x03\0\0" + size + frames + bytes(200))
        b.write_bytes(m4a)
        got = tags.read(str(a)), tags.read(str(b))
    check("tags: ID3v2", got[0] == {"title": "Canción", "artist": "Peña", "track": 3}, got[0])
    check("tags: MP4", got[1] == {"title": "Río", "artist": "Ana"}, got[1])


def game_2048():
    """How 2048's rows slide, on the host (no screen needed)."""
    source = (ROOT / "pyos" / "apps" / "dosmil.py").read_text(encoding="utf-8")
    ns = {}
    exec(source[source.index("def slide"):source.index("class App")], ns)
    slide, move = ns["slide"], ns["move"]
    check("2048: equal tiles join once", slide([2, 2, 2, 2]) == ([4, 4, 0, 0], 8)
          and slide([4, 0, 4, 8]) == ([8, 8, 0, 0], 8))
    board = [2, 0, 0, 0, 2, 0, 0, 0] + [0] * 8
    check("2048: moving down and right", move(board, 3)[0][12] == 4 and move(board, 1)[0][3] == 2)


def main():
    calculator()
    game_2048()
    song_tags()
    if not shutil.which("ffmpeg") or not shutil.which("mcopy"):
        print("needs ffmpeg and mtools")
        return False
    with tempfile.TemporaryDirectory() as tmp:
        disk = make_files(Path(tmp))
        m = T.Machine(disk)
        try:
            m.until(T.PROMPT, 90)
            m.cmd("import media; from media import mp4, player, h264, aac, mp3", 30)
            info = value(m, "(lambda v: (v.video.codec, v.video.width, v.video.height, v.audio.codec, "
                            "v.audio.rate, round(v.duration, 1), v.video.count()))(mp4.open_file('/disk/prueba.mp4'))")
            check("MP4: H.264 and AAC tracks, size, length, frames", info == ("avc1", 320, 240, "mp4a", 44100, 3.0, 75)
                  or (isinstance(info, tuple) and info[:4] == ("avc1", 320, 240, "mp4a") and abs(info[5] - 3) < 0.2))
            m.cmd("mv = mp4.open_file('/disk/prueba.mp4'); d = h264.H264(); d.decode(mv.video.headers)", 30)
            pics = value(m, "sum(d.decode(mv.video.read(i)) for i in range(10))", 600)
            check("H.264: ten frames give ten pictures", pics == 10)
            check("H.264: picture size", value(m, "d.crop()[2:]") == (320, 240))
            m.cmd("import pygame; s = pygame.Surface((320, 240)); d.draw(s._buf, 320, 240, 0, 0, 320, 240)", 30)
            check("H.264: the picture is drawn (not black)", value(m, "max(s._buf[i] for i in range(0, 76800 * 4, 997))") > 40)
            m.cmd("a = aac.AAC(mv.audio.config); pcm = b''.join(a.decode(mv.audio.read(i)) for i in range(20))", 300)
            check("AAC: sound comes out, 44.1 kHz", value(m, "(len(pcm) > 40000, a.format()[0])") == (True, 44100))
            m.cmd("mp = mp3.MP3(); out = mp.decode(open('/disk/tono.mp3', 'rb').read(16384))", 300)
            check("MP3: sound comes out, 44.1 kHz", value(m, "(len(out[0]) > 1000, out[1] > 0, mp.format()[0])")
                  == (True, True, 44100))
            # real time: play for two seconds with the sound card's clock
            code = ("from kernel import sound, timer\nimport time\nsound.init()\np = player.Player('/disk/prueba.mp4')\n"
                    "p.play()\nt0 = timer.ms()\nwhile timer.ms() - t0 < 2000:\n    p.update()\n    time.sleep_ms(10)\n")
            m.cmd("exec(%r)" % code, 60)
            got = value(m, "(round(p.clock(), 1), p.vi, p.playing)")
            check("player: about two seconds played, pictures in step", isinstance(got, tuple)
                  and 1.4 <= got[0] <= 2.6 and abs(got[1] - got[0] * 25) <= 15 and got[2], got)
            m.cmd("p.pause(); p.seek(2.5)", 60)
            got = value(m, "(round(p.clock(), 1), p.vi)")
            check("player: jumping to 2.5 s", got == (2.5, 62), got)
            m.cmd("p.close(); q = player.Player('/disk/tono.mp3')", 30)
            check("player: MP3 length", abs(value(m, "q.duration") - 3.0) < 0.3)
        finally:
            m.close()
    print("%d/%d passed" % (sum(T.CHECKS), len(T.CHECKS)))
    return all(T.CHECKS)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
