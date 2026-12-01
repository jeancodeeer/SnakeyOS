# ChaCha20-Poly1305 (RFC 8439): fast x86_64 @micropython.viper + ARM64 fallback.
import struct
import micropython
from array import array
from kernel import arch as _arch

_SIGMA = (0x61707865, 0x3320646e, 0x79622d32, 0x6b206574)
_ZERO32 = bytes(32)


@micropython.viper
def _chacha_blocks(out32: ptr32, data32: ptr32, out8: ptr8, data8: ptr8,
                   st: ptr32, length: int):
    """Encrypt/decrypt `length` bytes using ChaCha20 with unrolled quarter-rounds."""
    s0 = int(st[0]);  s1 = int(st[1]);  s2 = int(st[2]);  s3 = int(st[3])
    s4 = int(st[4]);  s5 = int(st[5]);  s6 = int(st[6]);  s7 = int(st[7])
    s8 = int(st[8]);  s9 = int(st[9]);  s10 = int(st[10]); s11 = int(st[11])
    ctr = int(st[12]); s13 = int(st[13]); s14 = int(st[14]); s15 = int(st[15])
    m = 0xFFFFFFFF
    off = 0
    while off < length:
        x0 = s0;  x1 = s1;  x2 = s2;  x3 = s3
        x4 = s4;  x5 = s5;  x6 = s6;  x7 = s7
        x8 = s8;  x9 = s9;  x10 = s10; x11 = s11
        x12 = ctr; x13 = s13; x14 = s14; x15 = s15
        for _ in range(10):
            # col 0
            x0 = (x0 + x4) & m; x12 ^= x0; x12 = ((x12 << 16) | (x12 >> 16)) & m
            x8 = (x8 + x12) & m; x4 ^= x8; x4 = ((x4 << 12) | (x4 >> 20)) & m
            x0 = (x0 + x4) & m; x12 ^= x0; x12 = ((x12 << 8) | (x12 >> 24)) & m
            x8 = (x8 + x12) & m; x4 ^= x8; x4 = ((x4 << 7) | (x4 >> 25)) & m
            # col 1
            x1 = (x1 + x5) & m; x13 ^= x1; x13 = ((x13 << 16) | (x13 >> 16)) & m
            x9 = (x9 + x13) & m; x5 ^= x9; x5 = ((x5 << 12) | (x5 >> 20)) & m
            x1 = (x1 + x5) & m; x13 ^= x1; x13 = ((x13 << 8) | (x13 >> 24)) & m
            x9 = (x9 + x13) & m; x5 ^= x9; x5 = ((x5 << 7) | (x5 >> 25)) & m
            # col 2
            x2 = (x2 + x6) & m; x14 ^= x2; x14 = ((x14 << 16) | (x14 >> 16)) & m
            x10 = (x10 + x14) & m; x6 ^= x10; x6 = ((x6 << 12) | (x6 >> 20)) & m
            x2 = (x2 + x6) & m; x14 ^= x2; x14 = ((x14 << 8) | (x14 >> 24)) & m
            x10 = (x10 + x14) & m; x6 ^= x10; x6 = ((x6 << 7) | (x6 >> 25)) & m
            # col 3
            x3 = (x3 + x7) & m; x15 ^= x3; x15 = ((x15 << 16) | (x15 >> 16)) & m
            x11 = (x11 + x15) & m; x7 ^= x11; x7 = ((x7 << 12) | (x7 >> 20)) & m
            x3 = (x3 + x7) & m; x15 ^= x3; x15 = ((x15 << 8) | (x15 >> 24)) & m
            x11 = (x11 + x15) & m; x7 ^= x11; x7 = ((x7 << 7) | (x7 >> 25)) & m
            # diag 0
            x0 = (x0 + x5) & m; x15 ^= x0; x15 = ((x15 << 16) | (x15 >> 16)) & m
            x10 = (x10 + x15) & m; x5 ^= x10; x5 = ((x5 << 12) | (x5 >> 20)) & m
            x0 = (x0 + x5) & m; x15 ^= x0; x15 = ((x15 << 8) | (x15 >> 24)) & m
            x10 = (x10 + x15) & m; x5 ^= x10; x5 = ((x5 << 7) | (x5 >> 25)) & m
            # diag 1
            x1 = (x1 + x6) & m; x12 ^= x1; x12 = ((x12 << 16) | (x12 >> 16)) & m
            x11 = (x11 + x12) & m; x6 ^= x11; x6 = ((x6 << 12) | (x6 >> 20)) & m
            x1 = (x1 + x6) & m; x12 ^= x1; x12 = ((x12 << 8) | (x12 >> 24)) & m
            x11 = (x11 + x12) & m; x6 ^= x11; x6 = ((x6 << 7) | (x6 >> 25)) & m
            # diag 2
            x2 = (x2 + x7) & m; x13 ^= x2; x13 = ((x13 << 16) | (x13 >> 16)) & m
            x8 = (x8 + x13) & m; x7 ^= x8; x7 = ((x7 << 12) | (x7 >> 20)) & m
            x2 = (x2 + x7) & m; x13 ^= x2; x13 = ((x13 << 8) | (x13 >> 24)) & m
            x8 = (x8 + x13) & m; x7 ^= x8; x7 = ((x7 << 7) | (x7 >> 25)) & m
            # diag 3
            x3 = (x3 + x4) & m; x14 ^= x3; x14 = ((x14 << 16) | (x14 >> 16)) & m
            x9 = (x9 + x14) & m; x4 ^= x9; x4 = ((x4 << 12) | (x4 >> 20)) & m
            x3 = (x3 + x4) & m; x14 ^= x3; x14 = ((x14 << 8) | (x14 >> 24)) & m
            x9 = (x9 + x14) & m; x4 ^= x9; x4 = ((x4 << 7) | (x4 >> 25)) & m

        k0 = (x0 + s0) & m;   k1 = (x1 + s1) & m;   k2 = (x2 + s2) & m;   k3 = (x3 + s3) & m
        k4 = (x4 + s4) & m;   k5 = (x5 + s5) & m;   k6 = (x6 + s6) & m;   k7 = (x7 + s7) & m
        k8 = (x8 + s8) & m;   k9 = (x9 + s9) & m;   k10 = (x10 + s10) & m; k11 = (x11 + s11) & m
        k12 = (x12 + ctr) & m; k13 = (x13 + s13) & m; k14 = (x14 + s14) & m; k15 = (x15 + s15) & m

        if off + 64 <= length:
            w = off >> 2
            out32[w] = int(data32[w]) ^ k0;       out32[w + 1] = int(data32[w + 1]) ^ k1
            out32[w + 2] = int(data32[w + 2]) ^ k2; out32[w + 3] = int(data32[w + 3]) ^ k3
            out32[w + 4] = int(data32[w + 4]) ^ k4; out32[w + 5] = int(data32[w + 5]) ^ k5
            out32[w + 6] = int(data32[w + 6]) ^ k6; out32[w + 7] = int(data32[w + 7]) ^ k7
            out32[w + 8] = int(data32[w + 8]) ^ k8; out32[w + 9] = int(data32[w + 9]) ^ k9
            out32[w + 10] = int(data32[w + 10]) ^ k10; out32[w + 11] = int(data32[w + 11]) ^ k11
            out32[w + 12] = int(data32[w + 12]) ^ k12; out32[w + 13] = int(data32[w + 13]) ^ k13
            out32[w + 14] = int(data32[w + 14]) ^ k14; out32[w + 15] = int(data32[w + 15]) ^ k15
        else:
            st[0] = k0; st[1] = k1; st[2] = k2; st[3] = k3
            st[4] = k4; st[5] = k5; st[6] = k6; st[7] = k7
            st[8] = k8; st[9] = k9; st[10] = k10; st[11] = k11
            st[12] = k12; st[13] = k13; st[14] = k14; st[15] = k15
            kb = ptr8(st)
            rem = length - off
            for i in range(rem):
                out8[off + i] = data8[off + i] ^ kb[i]
        ctr = (ctr + 1) & m
        off += 64


@micropython.viper
def _poly1305_v(key32: ptr32, aad: ptr8, aad_len: int, ct: ptr8, ct_len: int, tag32: ptr32):
    """RFC 8439 Poly1305 in radix-2^26 (5 limbs); ct_len < 0 runs raw Poly1305 on aad."""
    k0 = int(key32[0]) & 0x0FFFFFFF
    k1 = int(key32[1]) & 0x0FFFFFFC
    k2 = int(key32[2]) & 0x0FFFFFFC
    k3 = int(key32[3]) & 0x0FFFFFFC
    r0 = k0 & 0x3FFFFFF
    r1 = ((k0 >> 26) | (k1 << 6)) & 0x3FFFFFF
    r2 = ((k1 >> 20) | (k2 << 12)) & 0x3FFFFFF
    r3 = ((k2 >> 14) | (k3 << 18)) & 0x3FFFFFF
    r4 = (k3 >> 8) & 0x3FFFFFF
    s1 = r1 * 5
    s2 = r2 * 5
    s3 = r3 * 5
    s4 = r4 * 5
    h0 = 0; h1 = 0; h2 = 0; h3 = 0; h4 = 0
    is_aead = 1 if ct_len >= 0 else 0

    for phase in range(3):
        if phase == 0:
            buf = aad; blen = aad_len
        elif phase == 1:
            if is_aead == 0:
                break
            buf = ct; blen = ct_len
        else:
            blen = 16
        off = 0
        while off < blen:
            if phase == 2:
                m0 = aad_len & 0xFFFFFFFF; m1 = (aad_len >> 32) & 0xFFFFFFFF
                m2 = ct_len & 0xFFFFFFFF;  m3 = (ct_len >> 32) & 0xFFFFFFFF
                hibit = 1 << 24
            else:
                rem = blen - off
                if rem >= 16:
                    w = off >> 2
                    m32 = ptr32(buf)
                    m0 = int(m32[w]); m1 = int(m32[w + 1]); m2 = int(m32[w + 2]); m3 = int(m32[w + 3])
                    hibit = 1 << 24
                else:
                    m0 = 0; m1 = 0; m2 = 0; m3 = 0
                    limit = rem if is_aead != 0 else rem + 1
                    for j in range(limit):
                        b = 1 if (is_aead == 0 and j == rem) else int(buf[off + j])
                        sh = (j & 3) << 3
                        if j < 4:
                            m0 |= b << sh
                        elif j < 8:
                            m1 |= b << sh
                        elif j < 12:
                            m2 |= b << sh
                        else:
                            m3 |= b << sh
                    hibit = (1 << 24) if is_aead != 0 else 0
            h0 += m0 & 0x3FFFFFF
            h1 += ((m0 >> 26) | (m1 << 6)) & 0x3FFFFFF
            h2 += ((m1 >> 20) | (m2 << 12)) & 0x3FFFFFF
            h3 += ((m2 >> 14) | (m3 << 18)) & 0x3FFFFFF
            h4 += (m3 >> 8) | hibit

            d0 = h0 * r0 + h1 * s4 + h2 * s3 + h3 * s2 + h4 * s1
            d1 = h0 * r1 + h1 * r0 + h2 * s4 + h3 * s3 + h4 * s2
            d2 = h0 * r2 + h1 * r1 + h2 * r0 + h3 * s4 + h4 * s3
            d3 = h0 * r3 + h1 * r2 + h2 * r1 + h3 * r0 + h4 * s4
            d4 = h0 * r4 + h1 * r3 + h2 * r2 + h3 * r1 + h4 * r0

            c = d0 >> 26; h0 = d0 & 0x3FFFFFF; d1 += c
            c = d1 >> 26; h1 = d1 & 0x3FFFFFF; d2 += c
            c = d2 >> 26; h2 = d2 & 0x3FFFFFF; d3 += c
            c = d3 >> 26; h3 = d3 & 0x3FFFFFF; d4 += c
            c = d4 >> 26; h4 = d4 & 0x3FFFFFF; h0 += c * 5
            c = h0 >> 26; h0 &= 0x3FFFFFF; h1 += c
            off += 16

    c = h1 >> 26; h1 &= 0x3FFFFFF
    h2 += c; c = h2 >> 26; h2 &= 0x3FFFFFF
    h3 += c; c = h3 >> 26; h3 &= 0x3FFFFFF
    h4 += c; c = h4 >> 26; h4 &= 0x3FFFFFF
    h0 += c * 5; c = h0 >> 26; h0 &= 0x3FFFFFF
    h1 += c

    g0 = h0 + 5; c = g0 >> 26; g0 &= 0x3FFFFFF
    g1 = h1 + c; c = g1 >> 26; g1 &= 0x3FFFFFF
    g2 = h2 + c; c = g2 >> 26; g2 &= 0x3FFFFFF
    g3 = h3 + c; c = g3 >> 26; g3 &= 0x3FFFFFF
    g4 = h4 + c - (1 << 26)
    if g4 >= 0:
        h0 = g0; h1 = g1; h2 = g2; h3 = g3; h4 = g4

    f0 = (h0 | (h1 << 26)) & 0xFFFFFFFF
    f1 = ((h1 >> 6) | (h2 << 20)) & 0xFFFFFFFF
    f2 = ((h2 >> 12) | (h3 << 14)) & 0xFFFFFFFF
    f3 = ((h3 >> 18) | (h4 << 8)) & 0xFFFFFFFF

    f0 += int(key32[4]);                   tag32[0] = f0 & 0xFFFFFFFF
    f1 += int(key32[5]) + (f0 >> 32);      tag32[1] = f1 & 0xFFFFFFFF
    f2 += int(key32[6]) + (f1 >> 32);      tag32[2] = f2 & 0xFFFFFFFF
    f3 += int(key32[7]) + (f2 >> 32);      tag32[3] = f3 & 0xFFFFFFFF


def chacha20(key, counter, nonce, data):
    if _arch.ARM:
        return _chacha20_arm(key, counter, nonce, data)
    state = array("I", _SIGMA + struct.unpack("<8I", key) + (counter,) + struct.unpack("<3I", nonce))
    if not isinstance(data, (bytes, bytearray)):
        data = bytes(data)
    out = bytearray(len(data))
    _chacha_blocks(out, data, out, data, state, len(data))
    return bytes(out)


def _chacha20_arm(key, counter, nonce, data):
    state = list(_SIGMA + struct.unpack("<8I", key) + (counter,) + struct.unpack("<3I", nonce))
    out = bytearray(len(data))
    qr = ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
          (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14))
    for off in range(0, len(data), 64):
        x = state[:]
        for _ in range(10):
            for a, b, c, d in qr:
                x[a] = (x[a] + x[b]) & 0xFFFFFFFF; x[d] ^= x[a]; x[d] = ((x[d] << 16) | (x[d] >> 16)) & 0xFFFFFFFF
                x[c] = (x[c] + x[d]) & 0xFFFFFFFF; x[b] ^= x[c]; x[b] = ((x[b] << 12) | (x[b] >> 20)) & 0xFFFFFFFF
                x[a] = (x[a] + x[b]) & 0xFFFFFFFF; x[d] ^= x[a]; x[d] = ((x[d] << 8) | (x[d] >> 24)) & 0xFFFFFFFF
                x[c] = (x[c] + x[d]) & 0xFFFFFFFF; x[b] ^= x[c]; x[b] = ((x[b] << 7) | (x[b] >> 25)) & 0xFFFFFFFF
        ks = struct.pack("<16I", *(((x[i] + state[i]) & 0xFFFFFFFF) for i in range(16)))
        n = min(64, len(data) - off)
        for i in range(n):
            out[off + i] = data[off + i] ^ ks[i]
        state[12] = (state[12] + 1) & 0xFFFFFFFF
    return bytes(out)


_P1305 = (1 << 130) - 5


def poly1305(key, msg):
    if _arch.ARM:
        r = int.from_bytes(key[:16], "little") & 0x0ffffffc0ffffffc0ffffffc0fffffff
        s = int.from_bytes(key[16:32], "little")
        acc = 0
        msg = bytes(msg)
        for i in range(0, len(msg), 16):
            acc = (acc + int.from_bytes(msg[i:i + 16] + b"\x01", "little")) * r % _P1305
        return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")
    if not isinstance(msg, (bytes, bytearray)):
        msg = bytes(msg)
    tag = bytearray(16)
    _poly1305_v(key[:32] if isinstance(key, (bytes, bytearray)) else bytes(key[:32]),
                msg, len(msg), _ZERO32, -1, tag)
    return bytes(tag)


def _mac_data(aad, ct):
    p1 = (-len(aad)) & 15
    p2 = (-len(ct)) & 15
    out = bytearray(len(aad) + p1 + len(ct) + p2 + 16)
    mv = memoryview(out)
    la, lc = len(aad), len(ct)
    mv[:la] = aad
    off = la + p1
    mv[off:off + lc] = ct
    struct.pack_into("<QQ", out, off + lc + p2, la, lc)
    return out


def _poly1305_aead(otk, aad, ct):
    if _arch.ARM:
        return poly1305(otk, _mac_data(aad, ct))
    if not isinstance(aad, (bytes, bytearray)):
        aad = bytes(aad)
    if not isinstance(ct, (bytes, bytearray)):
        ct = bytes(ct)
    tag = bytearray(16)
    _poly1305_v(otk, aad, len(aad), ct, len(ct), tag)
    return bytes(tag)


def seal(key, nonce, plaintext, aad=b""):
    otk = chacha20(key, 0, nonce, _ZERO32)
    ct = chacha20(key, 1, nonce, plaintext)
    return ct + _poly1305_aead(otk, aad, ct)


def open_(key, nonce, sealed, aad=b""):
    ct, tag = sealed[:-16], sealed[-16:]
    otk = chacha20(key, 0, nonce, _ZERO32)
    if _poly1305_aead(otk, aad, ct) != tag:
        raise ValueError("bad record MAC")
    return chacha20(key, 1, nonce, ct)
