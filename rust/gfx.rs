//! Pixel primitives for pyfs/lib/_gfx.py: clipping, blending, smooth scaling,
//! blurring, smooth-edged shapes and text. Surfaces are 32-bit 0xAARRGGBB pixels,
//! one after another. Every function checks its buffers and clips, so that Python
//! can hand its arguments straight through (_gfx.fill *is* rect() below).
use crate::py::{self, args, int, Obj, NONE};

extern "C" {
    fn m_malloc(n: usize) -> *mut u8;
    fn m_free(p: *mut u8);
}

/// Bits of a blit's `flags` (pygame/surface.py uses the same numbers).
const KEY: isize = 1;                                       // skip pixels of the colour key
const SRC_ALPHA: isize = 2;                                 // the source has per-pixel alpha
const SURF_ALPHA: isize = 4;                                // ...or one alpha for all of it
const DST_ALPHA: isize = 8;                                 // the destination is transparent too

struct Surf { px: *mut u32, w: isize, h: isize }

/// Three arguments (buffer, width, height), checked: w * h pixels fit in the buffer.
fn surf(a: &[Obj]) -> Surf {
    let ((p, len), w, h) = (py::buffer(a[0]), int(a[1]), int(a[2]));
    if w < 0 || h < 0 || (w as usize).saturating_mul(h as usize).saturating_mul(4) > len {
        py::value_error(b"buffer too small for surface\0");
    }
    Surf { px: p as *mut u32, w, h }
}

#[inline(always)]
fn div255(v: u32) -> u32 { let v = v + 128; (v + (v >> 8)) >> 8 }

#[inline(always)]
unsafe fn fill_row(p: *mut u32, n: usize, c: u32) {
    #[cfg(target_arch = "x86_64")]
    if n >= 64 {
        core::arch::asm!("rep stosd", inout("rdi") p => _, inout("rcx") n => _, in("eax") c, options(nostack));
        return;
    }
    core::slice::from_raw_parts_mut(p, n).fill(c);
}

#[inline(always)]
unsafe fn copy_row(d: *mut u32, s: *const u32, n: usize) {
    #[cfg(target_arch = "x86_64")]
    if (d as usize) <= s as usize || (d as usize) >= s as usize + n * 4 {
        core::arch::asm!("rep movsd", inout("rdi") d => _, inout("rsi") s => _, inout("rcx") n => _, options(nostack));
        return;
    }
    core::ptr::copy(s, d, n);
}

// ---- rectangles and copies ----

/// rect(buf, w, h, x, y, rw, rh, colour)
pub unsafe extern "C" fn rect(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let s = surf(a);
    let (x, y, rw, rh, c) = (int(a[3]), int(a[4]), int(a[5]), int(a[6]), int(a[7]) as u32);
    let (x0, y0) = (x.max(0), y.max(0));
    let (x1, y1) = (x.saturating_add(rw).min(s.w), y.saturating_add(rh).min(s.h));
    if x1 <= x0 || y1 <= y0 { return NONE; }
    if x1 - x0 == s.w {
        fill_row(s.px.offset(y0 * s.w), ((y1 - y0) * s.w) as usize, c);
        return NONE;
    }
    for j in y0..y1 { fill_row(s.px.offset(j * s.w + x0), (x1 - x0) as usize, c); }
    NONE
}

/// present(fb, pitch, src, sw, sh, x, y, rw, rh): copy that part of a surface to
/// the same place of the screen, whose rows are `pitch` bytes apart.
pub unsafe extern "C" fn present(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let ((fb, len), pitch, s) = (py::buffer(a[0]), int(a[1]), surf(&a[2..]));
    let (x, y, rw, rh) = (int(a[5]), int(a[6]), int(a[7]), int(a[8]));
    let (x0, y0) = (x.max(0), y.max(0));
    let (x1, y1) = (x.saturating_add(rw).min(s.w), y.saturating_add(rh).min(s.h));
    if x1 <= x0 || y1 <= y0 || pitch < x1 * 4 || ((y1 - 1) * pitch + x1 * 4) as usize > len { return NONE; }
    for j in y0..y1 {
        copy_row(fb.offset(j * pitch + x0 * 4) as *mut u32, s.px.offset(j * s.w + x0), (x1 - x0) as usize);
    }
    NONE
}

/// blit(dst, dw, dh, dx, dy, src, sw, sh, sx, sy, cw, ch, flags, key, alpha)
pub unsafe extern "C" fn blit(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let (d, s) = (surf(a), surf(&a[5..]));
    let (mut dx, mut dy, mut sx, mut sy) = (int(a[3]), int(a[4]), int(a[8]), int(a[9]));
    let (mut cw, mut ch, flags) = (int(a[10]), int(a[11]), int(a[12]));
    let (key, alpha) = (int(a[13]) as u32 & 0xFF_FFFF, int(a[14]) as u32 & 0xFF);
    if sx < 0 { cw += sx; dx -= sx; sx = 0; }
    if sy < 0 { ch += sy; dy -= sy; sy = 0; }
    if dx < 0 { cw += dx; sx -= dx; dx = 0; }
    if dy < 0 { ch += dy; sy -= dy; dy = 0; }
    cw = cw.min(s.w - sx).min(d.w - dx);
    ch = ch.min(s.h - sy).min(d.h - dy);
    if cw <= 0 || ch <= 0 { return NONE; }
    let w = cw as usize;
    let op = flags & (KEY | SRC_ALPHA | SURF_ALPHA);
    let up = d.px == s.px && dy > sy;                       // onto itself, downwards: from the last row
    for j in 0..ch {
        let j = if up { ch - 1 - j } else { j };
        let dp = d.px.offset((dy + j) * d.w + dx);
        let sp = s.px.offset((sy + j) * s.w + sx) as *const u32;
        if op == 0 {
            copy_row(dp, sp, w);
        } else if op == KEY {
            for k in 0..w {
                let p = *sp.add(k);
                let old = *dp.add(k);
                *dp.add(k) = if p & 0xFF_FFFF != key { p | 0xFF00_0000 } else { old };
            }
        } else if op & KEY != 0 {
            for k in 0..w {
                let p = *sp.add(k);
                if p & 0xFF_FFFF == key { continue; }
                let mut al = if op & SRC_ALPHA != 0 { p >> 24 } else { 255 };
                if op & SURF_ALPHA != 0 { al = div255(al * alpha); }
                *dp.add(k) = over(*dp.add(k), p, al, flags & DST_ALPHA != 0);
            }
        } else if flags & DST_ALPHA != 0 {
            for k in 0..w {
                let p = *sp.add(k);
                let mut al = if op & SRC_ALPHA != 0 { p >> 24 } else { 255 };
                if op & SURF_ALPHA != 0 { al = div255(al * alpha); }
                if al != 0 { *dp.add(k) = over(*dp.add(k), p, al, true); }
            }
        } else {
            blend_row(dp, sp, w, if op & SURF_ALPHA != 0 { alpha } else { 255 }, op & SRC_ALPHA == 0);
        }
    }
    NONE
}

/// `p` with alpha `al` over `d`. With `da`, d's own alpha counts ("source over").
#[inline(always)]
fn over(d: u32, p: u32, al: u32, da: bool) -> u32 {
    if al == 255 { return p | 0xFF00_0000; }
    if al == 0 { return d; }
    let a_d = d >> 24;
    if !da || a_d == 255 {
        let mix = |sh: u32| div255(((p >> sh) & 255) * al + ((d >> sh) & 255) * (255 - al)) << sh;
        return (d & 0xFF00_0000) | mix(16) | mix(8) | mix(0);
    }
    let w_d = a_d * (255 - al);                             // how much of d stays, * 255
    let out = al * 255 + w_d;                               // the new alpha, * 255
    let mix = |sh: u32| ((((p >> sh) & 255) * al * 255 + ((d >> sh) & 255) * w_d + out / 2) / out).min(255) << sh;
    (div255(out) << 24) | mix(16) | mix(8) | mix(0)
}

/// A row with alpha onto an opaque one. `solid`: the source's own alpha does not count.
#[cfg(target_arch = "x86_64")]
unsafe fn blend_row(dp: *mut u32, sp: *const u32, n: usize, alpha: u32, solid: bool) {
    use core::arch::x86_64::*;
    if alpha == 0 { return; }
    let (zero, c255, c128) = (_mm_setzero_si128(), _mm_set1_epi16(255), _mm_set1_epi16(128));
    let sa = _mm_set1_epi16(alpha as i16);
    let a_mask = _mm_set1_epi32(0xFF00_0000u32 as i32);
    let mut k = 0;
    while k + 4 <= n {
        let mut s = _mm_loadu_si128(sp.add(k) as *const __m128i);
        if solid { s = _mm_or_si128(s, a_mask); }
        let sa8 = _mm_and_si128(s, a_mask);
        let dq = dp.add(k) as *mut __m128i;
        if alpha == 255 {
            if _mm_movemask_epi8(_mm_cmpeq_epi32(sa8, zero)) == 0xFFFF { k += 4; continue; }
            if _mm_movemask_epi8(_mm_cmpeq_epi32(sa8, a_mask)) == 0xFFFF { _mm_storeu_si128(dq, s); k += 4; continue; }
        }
        let d = _mm_loadu_si128(dq);
        let half = |s16: __m128i, d16: __m128i| {
            let mut al = _mm_shufflehi_epi16(_mm_shufflelo_epi16(s16, 0xFF), 0xFF);
            if alpha != 255 {
                let t = _mm_add_epi16(_mm_mullo_epi16(al, sa), c128);
                al = _mm_srli_epi16(_mm_add_epi16(t, _mm_srli_epi16(t, 8)), 8);
            }
            let sum = _mm_add_epi16(_mm_mullo_epi16(s16, al), _mm_mullo_epi16(d16, _mm_sub_epi16(c255, al)));
            let sum = _mm_add_epi16(sum, c128);
            _mm_srli_epi16(_mm_add_epi16(sum, _mm_srli_epi16(sum, 8)), 8)
        };
        let lo = half(_mm_unpacklo_epi8(s, zero), _mm_unpacklo_epi8(d, zero));
        let hi = half(_mm_unpackhi_epi8(s, zero), _mm_unpackhi_epi8(d, zero));
        let out = _mm_packus_epi16(lo, hi);
        _mm_storeu_si128(dq, _mm_or_si128(_mm_andnot_si128(a_mask, out), _mm_and_si128(d, a_mask)));
        k += 4;
    }
    blend_tail(dp, sp, k, n, alpha, solid);
}

#[cfg(not(target_arch = "x86_64"))]
unsafe fn blend_row(dp: *mut u32, sp: *const u32, n: usize, alpha: u32, solid: bool) {
    blend_tail(dp, sp, 0, n, alpha, solid);
}

unsafe fn blend_tail(dp: *mut u32, sp: *const u32, from: usize, n: usize, alpha: u32, solid: bool) {
    for k in from..n {
        let p = *sp.add(k);
        let al = if solid { 255 } else { p >> 24 };
        *dp.add(k) = over(*dp.add(k), p, div255(al * alpha), false);
    }
}

// ---- smooth shapes ----

#[inline(always)]
fn sqrt(v: f32) -> f32 {
    let r: f32;
    #[cfg(target_arch = "x86_64")]
    unsafe { core::arch::asm!("sqrtss {}, {}", out(xmm_reg) r, in(xmm_reg) v, options(pure, nomem, nostack)) };
    #[cfg(target_arch = "aarch64")]
    unsafe { core::arch::asm!("fsqrt {:s}, {:s}", out(vreg) r, in(vreg) v, options(pure, nomem, nostack)) };
    r
}

/// Write colour `c` on a pixel that the shape covers by cov/255. It replaces what
/// is there, alpha included, as pygame.draw does; only the edge pixels are mixed.
#[inline(always)]
unsafe fn plot(p: *mut u32, c: u32, cov: u32, da: bool) {
    if cov >= 255 { *p = c; return; }
    if cov == 0 { return; }
    let d = *p;
    if !da {
        let mix = |sh: u32| div255(((c >> sh) & 255) * cov + ((d >> sh) & 255) * (255 - cov)) << sh;
        *p = 0xFF00_0000 | mix(16) | mix(8) | mix(0);
        return;
    }
    let (wc, wd) = ((c >> 24) * cov, (d >> 24) * (255 - cov));
    let out = wc + wd;
    if out == 0 { return; }
    let mix = |sh: u32| ((((c >> sh) & 255) * wc + ((d >> sh) & 255) * wd + out / 2) / out).min(255) << sh;
    *p = (div255(out) << 24) | mix(16) | mix(8) | mix(0);
}

/// How much (0..=255) an ellipse with these radii covers the pixel whose middle is
/// at (x, y) from its centre: the distance to the edge, to first order.
#[inline(always)]
fn cover(x: f32, y: f32, rx: f32, ry: f32) -> u32 {
    if rx <= 0.0 || ry <= 0.0 { return 0; }
    let dist = if rx == ry {
        rx - sqrt(x * x + y * y)
    } else {
        let (u, v) = (x / rx, y / ry);
        let (k0, k1) = (sqrt(u * u + v * v), sqrt(u * u / (rx * rx) + v * v / (ry * ry)));
        if k1 == 0.0 { return 255; }
        k0 * (1.0 - k0) / k1
    };
    ((dist + 0.5) * 255.0).clamp(0.0, 255.0) as u32
}

/// round(buf, w, h, x, y, rw, rh, rx, ry, width, colour, flags): a rectangle with
/// elliptic corners and smooth edges; rx = rw / 2 makes an ellipse. The radii are
/// in half pixels. width 0 fills it, otherwise it is the outline's thickness.
pub unsafe extern "C" fn round(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let s = surf(a);
    let (x, y, rw, rh) = (int(a[3]), int(a[4]), int(a[5]), int(a[6]));
    let (rx2, ry2) = (int(a[7]).clamp(0, rw.max(0)), int(a[8]).clamp(0, rh.max(0)));
    let (mut width, c, da) = (int(a[9]), int(a[10]) as u32, int(a[11]) & DST_ALPHA != 0);
    if rw <= 0 || rh <= 0 || rw > 1 << 20 || rh > 1 << 20 { return NONE; }
    let c = if da { c } else { c | 0xFF00_0000 };
    if width <= 0 || width * 2 >= rw.min(rh) { width = 0; }
    let (rx, ry) = (rx2 as f32 * 0.5, ry2 as f32 * 0.5);
    let (irx, iry) = (rx - width as f32, ry - width as f32);
    let cols = (rx2 + 1) / 2;                               // width of a corner, in whole pixels
    let rows = (ry2 + 1) / 2;
    let span = |j: isize, x0: isize, x1: isize| {           // a solid piece of row j
        let (x0, x1) = (x0.max(0), x1.min(s.w));
        if x1 > x0 { unsafe { fill_row(s.px.offset(j * s.w + x0), (x1 - x0) as usize, c) } }
    };
    for j in y.max(0)..(y + rh).min(s.h) {
        let row = j - y;
        let near = row.min(rh - 1 - row);                   // rows to the nearest horizontal edge
        if near >= rows {
            if width == 0 { span(j, x, x + rw); }
            else { span(j, x, x + width); span(j, x + rw - width, x + rw); }
            continue;
        }
        let dy = ry - (near as f32 + 0.5);
        let mut i = 0;
        while i < cols {
            let dx = rx - (i as f32 + 0.5);
            let outer = cover(dx, dy, rx, ry);
            if outer == 255 && width == 0 { break; }        // solid from here to the middle
            // outside the inner corner's box the inner shape is a straight edge
            let inner = if width == 0 || i < width || near < width { 0 }
                else if irx <= 0.0 || iry <= 0.0 { 255 }
                else { cover(dx, dy, irx, iry) };
            if inner == 255 { break; }                      // the hole
            let cov = outer.min(255 - inner);
            if cov != 0 {
                for px in [x + i, x + rw - 1 - i] {
                    if px >= 0 && px < s.w && (rw - 1 - i != i || px == x + i) { plot(s.px.offset(j * s.w + px), c, cov, da); }
                    if rw - 1 - i == i { break; }
                }
            }
            i += 1;
        }
        if width == 0 || near < width { span(j, x + i, x + rw - i); }
        else if i < width { span(j, x + i, x + width); span(j, x + rw - width, x + rw - i); }
    }
    NONE
}

/// line(buf, w, h, x0, y0, x1, y1, colour, width, flags): a line with smooth edges.
pub unsafe extern "C" fn line(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let s = surf(a);
    let (x0, y0, x1, y1) = (int(a[3]), int(a[4]), int(a[5]), int(a[6]));
    let (c, width, da) = (int(a[7]) as u32, int(a[8]).max(1), int(a[9]) & DST_ALPHA != 0);
    let c = if da { c } else { c | 0xFF00_0000 };
    let steep = (y1 - y0).abs() > (x1 - x0).abs();
    // (u, v): along the line's long axis, across it
    let (mut u0, mut v0, mut u1, mut v1) = if steep { (y0, x0, y1, x1) } else { (x0, y0, x1, y1) };
    if u0 > u1 { core::mem::swap(&mut u0, &mut u1); core::mem::swap(&mut v0, &mut v1); }
    let (ulen, vlen) = if steep { (s.h, s.w) } else { (s.w, s.h) };
    let (ustep, vstep) = if steep { (s.w, 1) } else { (1, s.w) };
    let first = v0 - (width - 1) / 2;                       // of a straight line `width` thick
    if v0 == v1 {
        for v in first.max(0)..(first + width).min(vlen) {
            for u in u0.max(0)..(u1 + 1).min(ulen) { *s.px.offset(u * ustep + v * vstep) = c; }
        }
        return NONE;
    }
    let slope = (v1 - v0) as f32 / (u1 - u0) as f32;
    let cos = 1.0 / sqrt(1.0 + slope * slope);
    let (half, mid) = (width as f32 * 0.5, first as f32 + (width - 1) as f32 * 0.5);
    let reach = (half + 0.5) / cos;
    for u in u0.max(0)..(u1 + 1).min(ulen) {
        let centre = mid + slope * (u - u0) as f32;
        let (lo, hi) = (floor(centre - reach), floor(centre + reach) + 1);
        for v in lo.max(0)..(hi + 1).min(vlen) {
            let off = v as f32 - centre;
            let dist = half - (if off < 0.0 { -off } else { off }) * cos;
            plot(s.px.offset(u * ustep + v * vstep), c, ((dist + 0.5) * 255.0).clamp(0.0, 255.0) as u32, da);
        }
    }
    NONE
}

#[inline(always)]
fn floor(v: f32) -> isize { let i = v as isize; if (i as f32) > v { i - 1 } else { i } }

// ---- text ----

/// glyphs(buf, w, h, x, y, atlas, atlas_w, list, rgb): the glyphs of a text one after
/// another, from an image of 8-bit coverage. Each is (gx, gy, gw, gh, left, top, advance).
/// Where two touch the higher coverage wins. Returns the x where the next one goes.
pub unsafe extern "C" fn glyphs(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let s = surf(a);
    let (mut x, y, atlas, aw) = (int(a[3]), int(a[4]), py::bytes(a[5]), int(a[6]));
    let rgb = int(a[8]) as u32 & 0xFF_FFFF;
    for &g in py::items(a[7]) {
        let g = py::items(g);
        if g.len() < 7 { py::value_error(b"bad glyph\0"); }
        let (gx, gy, gw, gh) = (int(g[0]), int(g[1]), int(g[2]), int(g[3]));
        let (px, py_) = (x + int(g[4]), y + int(g[5]));
        x += int(g[6]);
        if gw <= 0 || gh <= 0 { continue; }
        if gx < 0 || gy < 0 || gx + gw > aw || ((gy + gh - 1) * aw + gx + gw) as usize > atlas.len() {
            py::value_error(b"glyph outside the atlas\0");
        }
        let (i0, i1) = ((-px).max(0), gw.min(s.w - px));
        for j in (-py_).max(0)..gh.min(s.h - py_) {
            let src = atlas.as_ptr().offset((gy + j) * aw + gx);
            let dst = s.px.offset((py_ + j) * s.w + px);
            for i in i0..i1 {
                let cov = *src.offset(i) as u32;
                if cov > *dst.offset(i) >> 24 { *dst.offset(i) = cov << 24 | rgb; }
            }
        }
    }
    py::new_int(x as i64)
}

// ---- box blur ----

/// blur(buf, w, h, x, y, rw, rh, radius, passes): blur a part of a surface in place.
/// Each pass averages (2 * radius + 1) pixels each way, at a cost that does not
/// depend on the radius; 3 passes look like a Gaussian blur. Outside the part counts
/// as its edge pixels. The four channels are averaged alike, alpha too.
pub unsafe extern "C" fn blur(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let s = surf(a);
    let (x, y, rw, rh) = (int(a[3]), int(a[4]), int(a[5]), int(a[6]));
    let (radius, passes) = (int(a[7]).min(255), int(a[8]).min(16));
    let (x0, y0) = (x.max(0), y.max(0));
    let (x1, y1) = (x.saturating_add(rw).min(s.w), y.saturating_add(rh).min(s.h));
    if x1 <= x0 || y1 <= y0 || radius <= 0 || passes <= 0 { return NONE; }
    let (w, h, r) = ((x1 - x0) as usize, (y1 - y0) as usize, radius as usize);
    let stride = s.w as usize;
    let base = s.px.offset(y0 * s.w + x0);
    // Working memory: a copy of one row, a ring of the r + 1 original rows above, sums per column.
    let ring_rows = r + 1;
    let size = (w + ring_rows * w + w * 4) * 4;
    let mem = m_malloc(size) as *mut u32;
    let (tmp, ring, sums) = (mem, mem.add(w), mem.add(w + ring_rows * w));
    let count = (2 * r + 1) as u32;
    let mul = (1u32 << 24) / count;
    let half = count / 2;
    for _ in 0..passes {
        for j in 0..h { blur_row(base.add(j * stride), tmp, w, r, mul, half); }
        blur_columns(base, stride, w, h, r, ring, ring_rows, core::slice::from_raw_parts_mut(sums, w * 4), mul, half);
    }
    m_free(mem as *mut u8);
    NONE
}

#[inline(always)]
fn unpack(p: u32) -> [u32; 4] { [p & 255, (p >> 8) & 255, (p >> 16) & 255, p >> 24] }

#[inline(always)]
fn mean(s: &[u32], mul: u32, half: u32) -> u32 {
    let m = |v: u32| ((v + half) * mul + 0xFFFF) >> 24;
    m(s[0]) | m(s[1]) << 8 | m(s[2]) << 16 | m(s[3]) << 24
}

unsafe fn blur_row(row: *mut u32, tmp: *mut u32, w: usize, r: usize, mul: u32, half: u32) {
    core::ptr::copy_nonoverlapping(row, tmp, w);
    let (first, last) = (unpack(*tmp), unpack(*tmp.add(w - 1)));
    let at = |i: usize| if i < w { unpack(*tmp.add(i)) } else { last };
    let mut s = [0u32; 4];
    for c in 0..4 { s[c] = first[c] * (r as u32 + 1); }
    for i in 1..=r { let p = at(i); for c in 0..4 { s[c] += p[c]; } }
    for i in 0..w {
        *row.add(i) = mean(&s, mul, half);
        let (add, sub) = (at(i + r + 1), if i >= r { unpack(*tmp.add(i - r)) } else { first });
        for c in 0..4 { s[c] = s[c] + add[c] - sub[c]; }
    }
}

#[allow(clippy::too_many_arguments)]
unsafe fn blur_columns(base: *mut u32, stride: usize, w: usize, h: usize, r: usize, ring: *mut u32,
                       ring_rows: usize, sums: &mut [u32], mul: u32, half: u32) {
    let add = |sums: &mut [u32], row: *const u32, times: u32| {
        for (k, s) in sums.chunks_exact_mut(4).enumerate() {
            let p = unpack(*row.add(k));
            for c in 0..4 { s[c] += p[c] * times; }
        }
    };
    sums.fill(0);
    add(sums, base, r as u32 + 1);                          // the first row also stands for those above it
    for j in 1..=r { add(sums, base.add(j.min(h - 1) * stride), 1); }
    for j in 0..h {
        let row = base.add(j * stride);
        // rows below j are still as they were; the ring keeps the originals of j - r ..= j
        let next = base.add((j + r + 1).min(h - 1) * stride) as *const u32;
        core::ptr::copy_nonoverlapping(row, ring.add((j % ring_rows) * w), w);
        let old = ring.add((j.saturating_sub(r) % ring_rows) * w) as *const u32;
        for (k, s) in sums.chunks_exact_mut(4).enumerate() {
            let (n, o) = (unpack(*next.add(k)), unpack(*old.add(k)));
            *row.add(k) = mean(s, mul, half);
            for c in 0..4 { s[c] = s[c] + n[c] - o[c]; }
        }
    }
}

// ---- smooth scaling ----

const ONE: u32 = 1 << 14;                                   // the weights of a pixel add up to this

#[derive(Clone, Copy)]
struct Span { first: u32, count: u32, at: u32 }             // source pixels first.., weights from `at`

/// Which source pixels make each destination pixel along one axis: all those it
/// covers when shrinking, the two nearest when growing.
unsafe fn spans(src: usize, dst: usize, out: *mut Span, weights: *mut u16) {
    let mut at = 0usize;
    for i in 0..dst {
        let (first, count);
        if dst < src {
            // [lo, hi) in source pixels, times dst
            let (lo, hi) = (i * src, (i + 1) * src);
            first = lo / dst;
            count = hi.div_ceil(dst) - first;
            let mut left = ONE;
            for k in 0..count {
                let part = ((first + k + 1) * dst).min(hi) - ((first + k) * dst).max(lo);
                let v = if k == count - 1 { left } else { ((part as u64 * ONE as u64 / src as u64) as u32).min(left) };
                *weights.add(at + k) = v as u16;
                left -= v;
            }
        } else {
            // the middle of the pixel in the source, in 1/ONE of a pixel
            let mid = (((2 * i + 1) * src) as u64 * ONE as u64 / (2 * dst) as u64) as i64 - ONE as i64 / 2;
            let mid = mid.clamp(0, (src as i64 - 1) * ONE as i64) as usize;
            first = mid / ONE as usize;
            let frac = (mid % ONE as usize) as u32;
            count = if frac == 0 { 1 } else { 2 };
            *weights.add(at) = (ONE - frac) as u16;
            if count == 2 { *weights.add(at + 1) = frac as u16; }
        }
        *out.add(i) = Span { first: first as u32, count: count as u32, at: at as u32 };
        at += count;
    }
}

/// One source row scaled across, 16 bits per channel (premultiplied with `alpha`).
unsafe fn scale_row(src: *const u32, out: *mut u16, dw: usize, sp: *const Span, wt: *const u16, alpha: bool) {
    for x in 0..dw {
        let s = *sp.add(x);
        let (px, w) = (src.add(s.first as usize), wt.add(s.at as usize));
        #[cfg(target_arch = "x86_64")]
        if !alpha {
            use core::arch::x86_64::*;
            let zero = _mm_setzero_si128();
            let mut acc = _mm_set1_epi32(32);
            for k in 0..s.count as usize {
                let p = _mm_unpacklo_epi8(_mm_cvtsi32_si128(*px.add(k) as i32), zero);
                acc = _mm_add_epi32(acc, _mm_madd_epi16(_mm_unpacklo_epi16(p, zero), _mm_set1_epi32(*w.add(k) as i32)));
            }
            // 255 << 14 >> 7 = 32640, which fits a signed 16-bit number
            _mm_storel_epi64(out.add(x * 4) as *mut __m128i, _mm_packs_epi32(_mm_srli_epi32(acc, 7), zero));
            continue;
        }
        let mut acc = [0u32; 4];
        for k in 0..s.count as usize {
            let (p, w) = (unpack(*px.add(k)), *w.add(k) as u32);
            if alpha { for c in 0..3 { acc[c] += p[c] * p[3] * w; } acc[3] += p[3] * 255 * w; }
            else { for c in 0..4 { acc[c] += p[c] * w; } }
        }
        for c in 0..4 { *out.add(x * 4 + c) = (if alpha { acc[c] / 255 } else { acc[c] } >> 7) as u16; }
    }
}

/// smooth(src, sw, sh, dst, dw, dh, flags): scale without jagged edges: the average
/// of the covered pixels when shrinking, linear interpolation when growing.
pub unsafe extern "C" fn smooth(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let (s, d) = (surf(a), surf(&a[3..]));
    let alpha = int(a[6]) & DST_ALPHA != 0;
    let (sw, sh, dw, dh) = (s.w as usize, s.h as usize, d.w as usize, d.h as usize);
    if sw == 0 || sh == 0 || dw == 0 || dh == 0 { return NONE; }
    let words = |src: usize, dst: usize| if dst < src { src + 2 * dst } else { 2 * dst };
    let (nx, ny) = (words(sw, dw), words(sh, dh));
    let row = dw * 4;                                       // channels in a row
    let size = (dw + dh) * core::mem::size_of::<Span>() + row * 4 + (nx + ny + row * 2) * 2;
    let mem = m_malloc(size);
    let xs = mem as *mut Span;
    let ys = xs.add(dw);
    let acc = core::slice::from_raw_parts_mut(ys.add(dh) as *mut u32, row);
    let rows = acc.as_mut_ptr().add(row) as *mut u16;       // two scaled source rows, kept
    let (xw, yw) = (rows.add(row * 2), rows.add(row * 2 + nx));
    spans(sw, dw, xs, xw);
    spans(sh, dh, ys, yw);
    let mut have = [usize::MAX; 2];                         // which source rows they are
    for y in 0..dh {
        let span = *ys.add(y);
        acc.fill(0);
        for k in 0..span.count as usize {
            let j = span.first as usize + k;
            let slot = j & 1;
            let r = rows.add(slot * row);
            if have[slot] != j {
                scale_row(s.px.add(j * sw), r, dw, xs, xw, alpha);
                have[slot] = j;
            }
            let w = *yw.add(span.at as usize + k) as u32;
            let r = core::slice::from_raw_parts(r, row);
            for (t, &v) in acc.iter_mut().zip(r) { *t += v as u32 * w; }
        }
        // acc = channel << 7 << 14
        let out = core::slice::from_raw_parts_mut(d.px.add(y * dw), dw);
        for (p, t) in out.iter_mut().zip(acc.chunks_exact(4)) {
            let v = |c: usize| (t[c] + (1 << 20)) >> 21;
            *p = if !alpha || v(3) == 255 { v(0).min(255) | v(1).min(255) << 8 | v(2).min(255) << 16 | v(3) << 24 }
                else if v(3) == 0 { 0 }
                else {
                    let al = (t[3] >> 8).max(1);
                    let un = |c: usize| ((t[c] >> 8) * 255 / al).min(255);
                    un(0) | un(1) << 8 | un(2) << 16 | v(3) << 24
                };
        }
    }
    m_free(mem);
    NONE
}
