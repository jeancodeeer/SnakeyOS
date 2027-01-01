# What a song says about itself: title, artist, album, track number and cover,
# from ID3v2 / ID3v1 (MP3) and the iTunes atoms (M4A). Only the tags are read.
#
#   t = tags.read("/disk/Musica/a.mp3")   -> {"title": .., "artist": .., "album": ..,
#                                              "track": 3, "cover": b"..."}  (only what it has)
import struct

MAX = 2 << 20               # a bigger tag (a huge cover) is left alone


def read(path):
    try:
        with open(path, "rb") as f:
            low = path.lower()
            if low.endswith(".mp3"):
                return _id3(f)
            if low.endswith((".m4a", ".mp4")):
                return _mp4(f)
    except (OSError, ValueError, IndexError, MemoryError):
        pass
    return {}


def _latin(b):
    return "".join([chr(c) for c in b])


def _utf16(b, big):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        big, b = b[:2] == b"\xfe\xff", b[2:]
    out, high = [], 0
    for i in range(0, len(b) - 1, 2):
        c = (b[i] << 8 | b[i + 1]) if big else (b[i + 1] << 8 | b[i])
        if 0xD800 <= c < 0xDC00:
            high = c
            continue
        if 0xDC00 <= c < 0xE000:
            c = 0x10000 + ((high - 0xD800) << 10) + (c - 0xDC00)
        out.append(chr(c))
    return "".join(out)


def _text(b):
    """An ID3 text frame: a byte that says the encoding, then the text."""
    enc, b = b[0], bytes(b[1:])
    if enc in (1, 2):
        s = _utf16(b, enc == 2)
    else:
        if enc == 3:
            try:
                s = b.decode("utf-8")
            except UnicodeError:
                s = _latin(b)
        else:
            s = _latin(b)
    return s.split("\0")[0].strip()


def _number(s):
    try:
        return int(s.split("/")[0])
    except ValueError:
        return 0


def _syncsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _id3(f):
    out = {}
    head = f.read(10)
    if head[:3] == b"ID3" and 2 <= head[3] <= 4:
        ver, size = head[3], _syncsafe(head[6:10])
        data = f.read(min(size, MAX))
        names = ({b"TT2": "title", b"TP1": "artist", b"TAL": "album", b"TRK": "track", b"PIC": "cover"}
                 if ver == 2 else
                 {b"TIT2": "title", b"TPE1": "artist", b"TALB": "album", b"TRCK": "track", b"APIC": "cover"})
        i = 0
        if ver > 2 and head[5] & 0x40 and len(data) > 4:              # an extended header first
            i = _syncsafe(data) if ver == 4 else struct.unpack_from(">I", data)[0] + 4
        hl = 6 if ver == 2 else 10
        while i + hl <= len(data) and data[i]:
            if ver == 2:
                fid, n = data[i:i + 3], (data[i + 3] << 16) | (data[i + 4] << 8) | data[i + 5]
            else:
                fid = data[i:i + 4]
                n = _syncsafe(data[i + 4:i + 8]) if ver == 4 else struct.unpack_from(">I", data, i + 4)[0]
            body = data[i + hl:i + hl + n]
            i += hl + n
            key = names.get(bytes(fid))
            if not key or len(body) < 2:
                continue
            if key == "cover":
                pic = _picture(body)
                if pic:
                    out[key] = pic
            else:
                s = _text(body)
                if s:
                    out[key] = _number(s) if key == "track" else s
    if "title" not in out:                                            # the old tag at the end
        try:
            f.seek(-128, 2)
            v1 = f.read(128)
        except OSError:
            return out
        if v1[:3] == b"TAG":
            for key, a, b in (("title", 3, 33), ("artist", 33, 63), ("album", 63, 93)):
                s = _latin(v1[a:b]).split("\0")[0].strip()
                if s and key not in out:
                    out[key] = s
            if v1[125] == 0 and v1[126]:
                out["track"] = v1[126]
    return out


def _picture(b):
    """APIC / PIC: the image starts where a JPEG or PNG signature does."""
    head = bytes(b[:300])
    for mark in (b"\xff\xd8\xff", b"\x89PNG"):
        i = head.find(mark)
        if i >= 0:
            return bytes(b[i:])
    return None


def _boxes(d, start, end):
    i = start
    while i + 8 <= end:
        n = struct.unpack_from(">I", d, i)[0]
        if n < 8 or i + n > end:
            return
        yield bytes(d[i + 4:i + 8]), i + 8, i + n
        i += n


def _mp4(f):
    pos = 0
    while True:                                  # find "moov" without reading the sound
        f.seek(pos)
        head = f.read(8)
        if len(head) < 8:
            return {}
        n, kind = struct.unpack(">I4s", head)
        if kind == b"moov":
            break
        if n == 1:
            n = struct.unpack(">II", f.read(8))
            n = (n[0] << 32) | n[1]
        if n < 8:
            return {}
        pos += n
    if n > MAX * 2:
        return {}
    f.seek(pos + 8)
    d = f.read(n - 8)
    span = (0, len(d))
    for name, skip in ((b"udta", 0), (b"meta", 4), (b"ilst", 0)):
        for kind, s, e in _boxes(d, span[0], span[1]):
            if kind == name:
                span = (s + skip, e)
                break
        else:
            return {}
    names = {b"\xa9nam": "title", b"\xa9ART": "artist", b"\xa9alb": "album", b"trkn": "track", b"covr": "cover"}
    out = {}
    for kind, s, e in _boxes(d, span[0], span[1]):
        key = names.get(kind)
        for inner, a, b in _boxes(d, s, e):
            if inner != b"data" or not key:
                continue
            body = bytes(d[a + 8:b])
            if key == "cover":
                out[key] = body
            elif key == "track":
                out[key] = body[3] if len(body) > 3 else 0
            else:
                out[key] = body.decode("utf-8").strip()
    return out
