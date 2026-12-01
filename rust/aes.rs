//! _aes: AES-GCM (hardware AES-NI + 4-way Karatsuba PCLMULQDQ when available, else compact 4-bit SW).
use crate::py::{self, args, bytes, Obj};

const SBOX: [u8; 256] = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
];

const LAST4: [u64; 16] = [
    0x0000, 0x1c20, 0x3840, 0x2460, 0x7080, 0x6ca0, 0x48c0, 0x54e0,
    0xe100, 0xfd20, 0xd940, 0xc560, 0x9180, 0x8da0, 0xa9c0, 0xb5e0,
];

const TE: [[u32; 256]; 4] = {
    let (mut te, mut i) = ([[0u32; 256]; 4], 0);
    while i < 256 {
        let s = SBOX[i];
        let s2 = (s << 1) ^ if s & 0x80 != 0 { 0x1b } else { 0 };
        let t = (s2 as u32) << 24 | (s as u32) << 16 | (s as u32) << 8 | (s2 ^ s) as u32;
        te[0][i] = t; te[1][i] = t.rotate_right(8); te[2][i] = t.rotate_right(16); te[3][i] = t.rotate_right(24);
        i += 1;
    }
    te
};

#[inline(always)] fn get32(p: &[u8]) -> u32 { u32::from_be_bytes([p[0], p[1], p[2], p[3]]) }
#[inline(always)] fn get64be(p: &[u8]) -> u64 { u64::from_be_bytes(p[..8].try_into().unwrap()) }
#[inline(always)] fn sub_w(t: u32) -> u32 {
    let b = t.to_be_bytes();
    u32::from_be_bytes([SBOX[b[0] as usize], SBOX[b[1] as usize], SBOX[b[2] as usize], SBOX[b[3] as usize]])
}

struct Key { rk: [u32; 60], rounds: usize }

impl Key {
    fn new(key: &[u8]) -> Self {
        const RCON: [u8; 10] = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36];
        let (nk, rounds, mut rk) = (key.len() / 4, key.len() / 4 + 6, [0u32; 60]);
        for i in 0..nk { rk[i] = get32(&key[4 * i..]); }
        for i in nk..4 * (rounds + 1) {
            let mut t = rk[i - 1];
            if i % nk == 0 { t = sub_w(t.rotate_left(8)) ^ (RCON[i / nk - 1] as u32) << 24; }
            else if nk > 6 && i % nk == 4 { t = sub_w(t); }
            rk[i] = rk[i - nk] ^ t;
        }
        Self { rk, rounds }
    }

    fn encrypt(&self, input: &[u8; 16]) -> [u8; 16] {
        let rk = &self.rk;
        let (mut s0, mut s1, mut s2, mut s3) = (
            get32(&input[0..]) ^ rk[0], get32(&input[4..]) ^ rk[1],
            get32(&input[8..]) ^ rk[2], get32(&input[12..]) ^ rk[3],
        );
        macro_rules! b { ($v:expr, $s:expr) => { (($v >> $s) & 0xff) as usize }; }
        for r in 1..self.rounds {
            let k = &rk[4 * r..4 * r + 4];
            let t0 = TE[0][b!(s0, 24)] ^ TE[1][b!(s1, 16)] ^ TE[2][b!(s2, 8)] ^ TE[3][b!(s3, 0)] ^ k[0];
            let t1 = TE[0][b!(s1, 24)] ^ TE[1][b!(s2, 16)] ^ TE[2][b!(s3, 8)] ^ TE[3][b!(s0, 0)] ^ k[1];
            let t2 = TE[0][b!(s2, 24)] ^ TE[1][b!(s3, 16)] ^ TE[2][b!(s0, 8)] ^ TE[3][b!(s1, 0)] ^ k[2];
            let t3 = TE[0][b!(s3, 24)] ^ TE[1][b!(s0, 16)] ^ TE[2][b!(s1, 8)] ^ TE[3][b!(s2, 0)] ^ k[3];
            s0 = t0; s1 = t1; s2 = t2; s3 = t3;
        }
        let k = &rk[4 * self.rounds..4 * self.rounds + 4];
        let mut out = [0u8; 16];
        out[0..4].copy_from_slice(&(u32::from_be_bytes([SBOX[b!(s0, 24)], SBOX[b!(s1, 16)], SBOX[b!(s2, 8)], SBOX[b!(s3, 0)]]) ^ k[0]).to_be_bytes());
        out[4..8].copy_from_slice(&(u32::from_be_bytes([SBOX[b!(s1, 24)], SBOX[b!(s2, 16)], SBOX[b!(s3, 8)], SBOX[b!(s0, 0)]]) ^ k[1]).to_be_bytes());
        out[8..12].copy_from_slice(&(u32::from_be_bytes([SBOX[b!(s2, 24)], SBOX[b!(s3, 16)], SBOX[b!(s0, 8)], SBOX[b!(s1, 0)]]) ^ k[2]).to_be_bytes());
        out[12..16].copy_from_slice(&(u32::from_be_bytes([SBOX[b!(s3, 24)], SBOX[b!(s0, 16)], SBOX[b!(s1, 8)], SBOX[b!(s2, 0)]]) ^ k[3]).to_be_bytes());
        out
    }
}

struct Ghash([(u64, u64); 16]);

impl Ghash {
    fn new(h: &[u8; 16]) -> Self {
        let mut t = [(0u64, 0u64); 16];
        let (mut vh, mut vl) = (get64be(&h[0..]), get64be(&h[8..]));
        t[8] = (vh, vl);
        let mut i = 4;
        while i > 0 {
            let r = (vl & 1) * 0xe100_0000;
            vl = (vh << 63) | (vl >> 1);
            vh = (vh >> 1) ^ (r << 32);
            t[i] = (vh, vl);
            i >>= 1;
        }
        let mut i = 2;
        while i <= 8 {
            for j in 1..i { t[i + j] = (t[i].0 ^ t[j].0, t[i].1 ^ t[j].1); }
            i *= 2;
        }
        Self(t)
    }

    #[inline]
    fn mult(&self, xh: u64, xl: u64) -> (u64, u64) {
        let (mut zh, mut zl) = self.0[(xl & 0xf) as usize];
        for (mut t, n) in [(xl >> 4, 15), (xh, 16)] {
            for _ in 0..n {
                let (hh, hl) = self.0[(t & 0xf) as usize];
                let rem = (zl & 0xf) as usize;
                zl = ((zh << 60) | (zl >> 4)) ^ hl;
                zh = (zh >> 4) ^ (LAST4[rem] << 48) ^ hh;
                t >>= 4;
            }
        }
        (zh, zl)
    }

    fn update(&self, yh: &mut u64, yl: &mut u64, data: &[u8]) {
        for chunk in data.chunks(16) {
            let mut b = [0u8; 16];
            b[..chunk.len()].copy_from_slice(chunk);
            *yh ^= get64be(&b[0..]);
            *yl ^= get64be(&b[8..]);
            (*yh, *yl) = self.mult(*yh, *yl);
        }
    }
}

fn gcm_sw(key: &[u8], nonce: &[u8], aad: &[u8], input: &[u8], out: &mut [u8], encrypting: bool) -> [u8; 16] {
    let k = Key::new(key);
    let g = Ghash::new(&k.encrypt(&[0; 16]));
    let mut j0 = [0u8; 16];
    j0[..12].copy_from_slice(nonce);
    j0[15] = 1;
    let (mut ctr, mut cnt, mut yh, mut yl) = (j0, 1u32, 0u64, 0u64);
    g.update(&mut yh, &mut yl, aad);
    let full = input.len() & !15;
    for off in (0..full).step_by(16) {
        cnt = cnt.wrapping_add(1);
        ctr[12..16].copy_from_slice(&cnt.to_be_bytes());
        let ks = k.encrypt(&ctr);
        let (src, dst) = (&input[off..off + 16], &mut out[off..off + 16]);
        let a0 = u64::from_ne_bytes(src[0..8].try_into().unwrap()) ^ u64::from_ne_bytes(ks[0..8].try_into().unwrap());
        let a1 = u64::from_ne_bytes(src[8..16].try_into().unwrap()) ^ u64::from_ne_bytes(ks[8..16].try_into().unwrap());
        dst[0..8].copy_from_slice(&a0.to_ne_bytes());
        dst[8..16].copy_from_slice(&a1.to_ne_bytes());
        let c = if encrypting { dst } else { src };
        yh ^= get64be(&c[0..]);
        yl ^= get64be(&c[8..]);
        (yh, yl) = g.mult(yh, yl);
    }
    if full < input.len() {
        cnt = cnt.wrapping_add(1);
        ctr[12..16].copy_from_slice(&cnt.to_be_bytes());
        let ks = k.encrypt(&ctr);
        let mut blk = [0u8; 16];
        for i in 0..input.len() - full {
            out[full + i] = input[full + i] ^ ks[i];
            blk[i] = if encrypting { out[full + i] } else { input[full + i] };
        }
        yh ^= get64be(&blk[0..]);
        yl ^= get64be(&blk[8..]);
        (yh, yl) = g.mult(yh, yl);
    }
    (yh, yl) = g.mult(yh ^ (aad.len() as u64 * 8), yl ^ (input.len() as u64 * 8));
    let ks = k.encrypt(&j0);
    let mut tag = [0u8; 16];
    tag[0..8].copy_from_slice(&(yh ^ get64be(&ks[0..])).to_be_bytes());
    tag[8..16].copy_from_slice(&(yl ^ get64be(&ks[8..])).to_be_bytes());
    tag
}

#[cfg(target_arch = "x86_64")]
mod hw {
    use core::arch::x86_64::*;
    use core::sync::atomic::{AtomicU8, Ordering::Relaxed};

    pub fn available() -> bool {
        static CACHED: AtomicU8 = AtomicU8::new(0);
        let v = CACHED.load(Relaxed);
        if v != 0 { return v == 2; }
        let mask = (1 << 25) | (1 << 1) | (1 << 9) | (1 << 19); // AES + PCLMUL + SSSE3 + SSE4.1
        let ok = (__cpuid_count(1, 0).ecx & mask) == mask;
        CACHED.store(if ok { 2 } else { 1 }, Relaxed);
        ok
    }

    #[target_feature(enable = "aes,pclmulqdq,ssse3,sse4.1")]
    unsafe fn expand(key: &[u8]) -> ([__m128i; 15], usize) {
        let mut rk = [_mm_setzero_si128(); 15];
        macro_rules! step {
            ($base:expr, $prev:expr, $rc:expr, $imm:expr) => {{
                let t = _mm_shuffle_epi32(_mm_aeskeygenassist_si128($prev, $rc), $imm);
                let mut k = $base;
                k = _mm_xor_si128(k, _mm_slli_si128(k, 4));
                k = _mm_xor_si128(k, _mm_slli_si128(k, 4));
                _mm_xor_si128(_mm_xor_si128(k, _mm_slli_si128(k, 4)), t)
            }};
        }
        macro_rules! k128 { ($($i:expr => $rc:expr),+) => { $( rk[$i] = step!(rk[$i - 1], rk[$i - 1], $rc, 0xFF); )+ }; }
        macro_rules! k256 { ($($i:expr => $rc:expr),+) => { $( rk[$i] = step!(rk[$i - 2], rk[$i - 1], $rc, 0xFF); if $i < 14 { rk[$i + 1] = step!(rk[$i - 1], rk[$i], 0, 0xAA); } )+ }; }
        rk[0] = _mm_loadu_si128(key.as_ptr() as *const __m128i);
        if key.len() == 16 {
            k128!(1 => 0x01, 2 => 0x02, 3 => 0x04, 4 => 0x08, 5 => 0x10, 6 => 0x20, 7 => 0x40, 8 => 0x80, 9 => 0x1b, 10 => 0x36);
            return (rk, 10);
        }
        rk[1] = _mm_loadu_si128(key.as_ptr().add(16) as *const __m128i);
        k256!(2 => 0x01, 4 => 0x02, 6 => 0x04, 8 => 0x08, 10 => 0x10, 12 => 0x20, 14 => 0x40);
        (rk, 14)
    }

    #[target_feature(enable = "aes")]
    #[inline]
    unsafe fn aes_enc(rk: &[__m128i; 15], rounds: usize, mut b: __m128i) -> __m128i {
        b = _mm_xor_si128(b, rk[0]);
        for r in 1..rounds { b = _mm_aesenc_si128(b, rk[r]); }
        _mm_aesenclast_si128(b, rk[rounds])
    }

    #[target_feature(enable = "pclmulqdq,sse2")]
    #[inline]
    unsafe fn greduce(lo: __m128i, mid: __m128i, hi: __m128i) -> __m128i {
        let t3 = _mm_xor_si128(lo, _mm_slli_si128(mid, 8));
        let t6 = _mm_xor_si128(hi, _mm_srli_si128(mid, 8));
        let (t7, t8) = (_mm_srli_epi32(t3, 31), _mm_srli_epi32(t6, 31));
        let a = _mm_xor_si128(_mm_slli_epi32(t3, 1), _mm_slli_si128(t7, 4));
        let b = _mm_xor_si128(_mm_slli_epi32(t6, 1), _mm_xor_si128(_mm_slli_si128(t8, 4), _mm_srli_si128(t7, 12)));
        let r = _mm_xor_si128(_mm_slli_epi32(a, 31), _mm_xor_si128(_mm_slli_epi32(a, 30), _mm_slli_epi32(a, 25)));
        let a = _mm_xor_si128(a, _mm_slli_si128(r, 12));
        let q = _mm_xor_si128(_mm_srli_epi32(a, 1), _mm_xor_si128(_mm_srli_epi32(a, 2), _mm_srli_epi32(a, 7)));
        _mm_xor_si128(b, _mm_xor_si128(a, _mm_xor_si128(q, _mm_srli_si128(r, 4))))
    }

    #[target_feature(enable = "pclmulqdq,sse2")]
    #[inline]
    unsafe fn gmul(a: __m128i, b: __m128i) -> __m128i {
        let lo = _mm_clmulepi64_si128(a, b, 0x00);
        let hi = _mm_clmulepi64_si128(a, b, 0x11);
        let ax = _mm_xor_si128(a, _mm_unpackhi_epi64(a, a));
        let bx = _mm_xor_si128(b, _mm_unpackhi_epi64(b, b));
        let t = _mm_clmulepi64_si128(ax, bx, 0x00);
        greduce(lo, _mm_xor_si128(t, _mm_xor_si128(lo, hi)), hi)
    }

    #[target_feature(enable = "aes,pclmulqdq,ssse3,sse4.1")]
    pub unsafe fn encrypt_block(key: &[u8], block: &[u8]) -> [u8; 16] {
        let (rk, rounds) = expand(key);
        let mut out = [0u8; 16];
        _mm_storeu_si128(out.as_mut_ptr() as *mut __m128i, aes_enc(&rk, rounds, _mm_loadu_si128(block.as_ptr() as *const __m128i)));
        out
    }

    #[target_feature(enable = "aes,pclmulqdq,ssse3,sse4.1")]
    pub unsafe fn gcm(key: &[u8], nonce: &[u8], aad: &[u8], input: &[u8], out: &mut [u8], encrypting: bool) -> [u8; 16] {
        let bswap = _mm_set_epi8(0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15);
        let (rk, rounds) = expand(key);
        let h1 = _mm_shuffle_epi8(aes_enc(&rk, rounds, _mm_setzero_si128()), bswap);
        let h2 = gmul(h1, h1);
        let hs = [gmul(h2, h2), gmul(h2, h1), h2, h1];
        let mut hx = [_mm_setzero_si128(); 4];
        for k in 0..4 { hx[k] = _mm_xor_si128(hs[k], _mm_unpackhi_epi64(hs[k], hs[k])); }
        let mut j0 = [0u8; 16];
        j0[..12].copy_from_slice(nonce); j0[15] = 1;
        let j0_v = _mm_loadu_si128(j0.as_ptr() as *const __m128i);
        let (mut ctr_be, one, mut y) = (_mm_shuffle_epi8(j0_v, bswap), _mm_set_epi32(0, 0, 0, 1), _mm_setzero_si128());

        for chunk in aad.chunks(16) {
            let mut b = [0u8; 16];
            let p = if chunk.len() == 16 { chunk.as_ptr() } else { b[..chunk.len()].copy_from_slice(chunk); b.as_ptr() };
            y = gmul(_mm_xor_si128(y, _mm_shuffle_epi8(_mm_loadu_si128(p as *const __m128i), bswap)), h1);
        }

        let mut off = 0;
        while off + 64 <= input.len() {
            let mut c = [_mm_setzero_si128(); 4];
            for k in 0..4 {
                ctr_be = _mm_add_epi32(ctr_be, one);
                c[k] = _mm_xor_si128(_mm_shuffle_epi8(ctr_be, bswap), rk[0]);
            }
            for r in 1..rounds { for k in 0..4 { c[k] = _mm_aesenc_si128(c[k], rk[r]); } }
            let (mut lo, mut hi, mut t) = (_mm_setzero_si128(), _mm_setzero_si128(), _mm_setzero_si128());
            for k in 0..4 {
                let ks = _mm_aesenclast_si128(c[k], rk[rounds]);
                let inp = _mm_loadu_si128(input.as_ptr().add(off + k * 16) as *const __m128i);
                let outv = _mm_xor_si128(inp, ks);
                _mm_storeu_si128(out.as_mut_ptr().add(off + k * 16) as *mut __m128i, outv);
                let mut d = _mm_shuffle_epi8(if encrypting { outv } else { inp }, bswap);
                if k == 0 { d = _mm_xor_si128(d, y); }
                let dx = _mm_xor_si128(d, _mm_unpackhi_epi64(d, d));
                lo = _mm_xor_si128(lo, _mm_clmulepi64_si128(d, hs[k], 0x00));
                hi = _mm_xor_si128(hi, _mm_clmulepi64_si128(d, hs[k], 0x11));
                t = _mm_xor_si128(t, _mm_clmulepi64_si128(dx, hx[k], 0x00));
            }
            y = greduce(lo, _mm_xor_si128(t, _mm_xor_si128(lo, hi)), hi);
            off += 64;
        }
        while off < input.len() {
            ctr_be = _mm_add_epi32(ctr_be, one);
            let ks = aes_enc(&rk, rounds, _mm_shuffle_epi8(ctr_be, bswap));
            let rem = input.len() - off;
            if rem >= 16 {
                let inp = _mm_loadu_si128(input.as_ptr().add(off) as *const __m128i);
                let outv = _mm_xor_si128(inp, ks);
                _mm_storeu_si128(out.as_mut_ptr().add(off) as *mut __m128i, outv);
                y = gmul(_mm_xor_si128(y, _mm_shuffle_epi8(if encrypting { outv } else { inp }, bswap)), h1);
                off += 16;
            } else {
                let (mut ks_b, mut blk) = ([0u8; 16], [0u8; 16]);
                _mm_storeu_si128(ks_b.as_mut_ptr() as *mut __m128i, ks);
                for i in 0..rem {
                    out[off + i] = input[off + i] ^ ks_b[i];
                    blk[i] = if encrypting { out[off + i] } else { input[off + i] };
                }
                y = gmul(_mm_xor_si128(y, _mm_shuffle_epi8(_mm_loadu_si128(blk.as_ptr() as *const __m128i), bswap)), h1);
                break;
            }
        }
        let lens = _mm_set_epi64x((aad.len() as i64) * 8, (input.len() as i64) * 8);
        let mut tag = [0u8; 16];
        _mm_storeu_si128(tag.as_mut_ptr() as *mut __m128i, _mm_xor_si128(_mm_shuffle_epi8(gmul(_mm_xor_si128(y, lens), h1), bswap), aes_enc(&rk, rounds, j0_v)));
        tag
    }
}

fn gcm(key: &[u8], nonce: &[u8], aad: &[u8], input: &[u8], out: &mut [u8], encrypting: bool) -> [u8; 16] {
    #[cfg(target_arch = "x86_64")]
    if hw::available() { return unsafe { hw::gcm(key, nonce, aad, input, out, encrypting) }; }
    gcm_sw(key, nonce, aad, input, out, encrypting)
}

fn key_and_nonce(key: Obj, nonce: Obj) -> (&'static [u8], &'static [u8]) {
    let (k, n) = (bytes(key), bytes(nonce));
    if (k.len() != 16 && k.len() != 32) || n.len() != 12 { py::value_error(b"AES-GCM: key of 16 or 32 bytes, nonce of 12\0"); }
    (k, n)
}

unsafe extern "C" fn gcm_seal(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let (k, nonce) = key_and_nonce(a[0], a[1]);
    let (plain, aad) = (bytes(a[2]), bytes(a[3]));
    py::new_bytes_with(plain.len() + 16, |out| {
        let (body, tag) = out.split_at_mut(plain.len());
        tag.copy_from_slice(&gcm(k, nonce, aad, plain, body, true));
    })
}

unsafe extern "C" fn gcm_open(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let (k, nonce) = key_and_nonce(a[0], a[1]);
    let (sealed, aad) = (bytes(a[2]), bytes(a[3]));
    if sealed.len() < 16 { return py::NONE; }
    let (body, want) = sealed.split_at(sealed.len() - 16);
    py::new_bytes_or_none(body.len(), |out| {
        let tag = gcm(k, nonce, aad, body, out, false);
        let mut diff = 0u8;
        for i in 0..16 { diff |= tag[i] ^ want[i]; }
        diff == 0
    })
}

unsafe extern "C" fn encrypt_block(key: Obj, block: Obj) -> Obj {
    let (k, b) = (bytes(key), bytes(block));
    if (k.len() != 16 && k.len() != 32) || b.len() != 16 { py::value_error(b"AES: key of 16 or 32 bytes, block of 16\0"); }
    #[cfg(target_arch = "x86_64")]
    if hw::available() { return py::new_bytes(&hw::encrypt_block(k, b)); }
    py::new_bytes(&Key::new(k).encrypt(b.try_into().unwrap()))
}

pub fn register() {
    crate::py_mod!("_aes", ("gcm_seal", var(4, 4, gcm_seal)), ("gcm_open", var(4, 4, gcm_open)), ("encrypt_block", f2(encrypt_block)));
}
