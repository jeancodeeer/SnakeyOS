//! _kernel: the minimal Python interface to Rust primitives.
use crate::port::{self, root_list, set_root, R_EXC, R_IDLE, R_IRQ, R_LINE, R_STDOUT};
use crate::py::{self, args, int, new_uint, Obj, NONE};
use crate::{cpu, gfx, interrupts, sched};

#[inline(always)]
fn u(o: Obj) -> u64 { int(o) as u64 }

extern "C" {
    fn mp_obj_new_tuple(n: usize, items: *const Obj) -> Obj;
    fn mp_obj_new_list(n: usize, items: *const Obj) -> Obj;
    fn mp_obj_list_append(list: Obj, item: Obj) -> Obj;
    fn mp_obj_is_exception_type(o: Obj) -> bool;
    fn mp_obj_is_exception_instance(o: Obj) -> bool;
    fn mp_sched_schedule(f: Obj, arg: Obj) -> bool;
    fn gc_add(start: *mut u8, end: *mut u8);
}

#[inline(always)]
fn tuple(items: &[Obj]) -> Obj { unsafe { mp_obj_new_tuple(items.len(), items.as_ptr()) } }

// ---- port I/O & CPU ----
unsafe extern "C" fn inb(p: Obj) -> Obj { py::new_int(cpu::rk_inb(int(p) as u16) as i64) }
unsafe extern "C" fn inw(p: Obj) -> Obj { py::new_int(cpu::rk_inw(int(p) as u16) as i64) }
unsafe extern "C" fn inl(p: Obj) -> Obj { new_uint(cpu::rk_inl(int(p) as u16) as u64) }
unsafe extern "C" fn outb(p: Obj, v: Obj) -> Obj { cpu::rk_outb(int(p) as u16, int(v) as u8); NONE }
unsafe extern "C" fn outw(p: Obj, v: Obj) -> Obj { cpu::rk_outw(int(p) as u16, int(v) as u16); NONE }
unsafe extern "C" fn outl(p: Obj, v: Obj) -> Obj { cpu::rk_outl(int(p) as u16, u(v) as u32); NONE }
unsafe extern "C" fn insw(p: Obj, buf: Obj) -> Obj { let (b, n) = py::buffer(buf); cpu::rk_insw(int(p) as u16, b as *mut u16, n / 2); NONE }
unsafe extern "C" fn outsw(p: Obj, buf: Obj) -> Obj { let (b, n) = py::buffer(buf); cpu::rk_outsw(int(p) as u16, b as *const u16, n / 2); NONE }

unsafe extern "C" fn irq_disable() -> Obj { py::boolean(cpu::rk_irq_save() & 0x200 != 0) }
unsafe extern "C" fn irq_enable() -> Obj { cpu::rk_sti(); NONE }
unsafe extern "C" fn hlt() -> Obj { cpu::rk_hlt(); NONE }
unsafe extern "C" fn wait() -> Obj {
    port::gil_exit();
    cpu::rk_irq_save();
    sched::rk_thread_wait(0x200);
    port::gil_enter();
    NONE
}
unsafe extern "C" fn rdmsr(m: Obj) -> Obj { new_uint(cpu::rk_rdmsr(u(m) as u32)) }
unsafe extern "C" fn wrmsr(m: Obj, v: Obj) -> Obj { cpu::rk_wrmsr(u(m) as u32, u(v)); NONE }
unsafe extern "C" fn cpuid(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let mut r = [0u32; 4];
    cpu::rk_cpuid(u(a[0]) as u32, if n > 1 { u(a[1]) as u32 } else { 0 }, r.as_mut_ptr());
    tuple(&r.map(|v| new_uint(v as u64)))
}
unsafe extern "C" fn rdtsc() -> Obj { new_uint(cpu::rk_rdtsc()) }
unsafe extern "C" fn fat_time(v: Obj) -> Obj { port::FAT_TIME.store(u(v) as u32, core::sync::atomic::Ordering::Relaxed); NONE }
unsafe extern "C" fn cr(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let reg = int(a[0]) as u32;
    if !matches!(reg, 0 | 2 | 3 | 4 | 8) { py::value_error(b"no such control register\0"); }
    if n == 1 { return new_uint(cpu::rk_read_cr(reg)); }
    cpu::rk_write_cr(reg, u(a[1]));
    NONE
}
unsafe extern "C" fn invlpg(a: Obj) -> Obj { cpu::rk_invlpg(u(a)); NONE }
unsafe extern "C" fn call(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let mut v = [0u64; 6];
    for i in 1..n { v[i - 1] = u(a[i]); }
    new_uint(cpu::rk_call(u(a[0]), v[0], v[1], v[2], v[3], v[4], v[5]))
}

// ---- interrupts ----
unsafe extern "C" fn irq_handler(vec: Obj, f: Obj) -> Obj {
    let v = int(vec) as usize;
    if v > 255 { py::value_error(b"vector out of range\0"); }
    let handlers = root_list(R_IRQ);
    let old = handlers[v];
    interrupts::rk_irq_arm(v as u32, false);
    handlers[v] = f;
    interrupts::rk_irq_ack(v as u32);
    interrupts::rk_irq_arm(v as u32, f != NONE);
    old
}
unsafe extern "C" fn irq_count(v: Obj) -> Obj { new_uint(interrupts::rk_irq_count(int(v) as u32)) }
unsafe extern "C" fn irq_dropped() -> Obj { new_uint(interrupts::rk_irq_dropped()) }
unsafe extern "C" fn irq_fifo(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    if !interrupts::rk_irq_fifo(int(a[0]) as u32, int(a[1]) as u16, int(a[2]) as u8, int(a[3]) as u8, int(a[4]) as u16) {
        py::os_error(b"no free irq fifo\0");
    }
    NONE
}
unsafe extern "C" fn irq_read(v: Obj) -> Obj {
    let mut buf = [0u8; 256];
    let n = interrupts::rk_irq_fifo_read(int(v) as u32, buf.as_mut_ptr(), buf.len());
    py::new_bytes(&buf[..n])
}
unsafe extern "C" fn irq_lost() -> Obj { new_uint(interrupts::rk_irq_fifo_lost()) }

unsafe extern "C" fn dispatch(vec: Obj) -> Obj {
    let v = (int(vec) & 0xFF) as usize;
    interrupts::rk_irq_ack(v as u32);
    let f = root_list(R_IRQ)[v];
    if f != NONE && f != 0 {
        if let Err(exc) = port::irq_dispatch(f, vec) { port::raise(exc); }
    }
    NONE
}
static DISPATCH: py::FunFixed<py::Fn1> = py::Fun::f1(dispatch);

#[no_mangle]
pub extern "C" fn mpk_schedule_irq(vector: u32) -> bool {
    unsafe { mp_sched_schedule(py::fun(&DISPATCH), py::new_int(vector as i64)) }
}

// ---- threads ----
unsafe extern "C" fn preempt(v: Obj, ticks: Obj) -> Obj { sched::rk_preempt(int(v) as u32, int(ticks) as u32); NONE }
unsafe extern "C" fn threads() -> Obj {
    let list = mp_obj_new_list(0, core::ptr::null());
    for i in 0..sched::MAX_THREADS as u32 {
        let mut v = [0u64; 3];
        if sched::rk_thread_info(i, v.as_mut_ptr()) {
            mp_obj_list_append(list, tuple(&[py::new_int(i as i64), py::new_int(v[0] as i64), new_uint(v[1]), new_uint(v[2])]));
        }
    }
    list
}
unsafe extern "C" fn thread_raise(id: Obj, exc: Obj) -> Obj {
    let e = if mp_obj_is_exception_type(exc) { port::call0(exc) }     // calls it: user subclasses too
        else if mp_obj_is_exception_instance(exc) { exc }
        else { py::type_error(b"exceptions must derive from BaseException\0"); };
    if !port::async_raise(int(id) as usize, e) { py::value_error(b"no such thread\0"); }
    NONE
}
unsafe extern "C" fn thread_mask(on: Obj) -> Obj { port::thread_mask(py::truthy(on)); NONE }

// ---- console & boot info ----
unsafe extern "C" fn stdout_hook(f: Obj) -> Obj { set_root(R_STDOUT, f) }
unsafe extern "C" fn idle_hook(f: Obj) -> Obj { set_root(R_IDLE, f) }
unsafe extern "C" fn exc_hook(f: Obj) -> Obj { set_root(R_EXC, f) }
unsafe extern "C" fn line_editor(f: Obj) -> Obj { set_root(R_LINE, f) }
unsafe extern "C" fn stdin_pending() -> Obj { py::boolean(!crate::rk_stdin_empty()) }
unsafe extern "C" fn stdin_push(o: Obj) -> Obj {
    if o & 1 == 1 { port::mpk_feed((int(o) & 0xFF) as i32); }
    else { for &b in py::bytes(o) { port::mpk_feed(b as i32); } }
    NONE
}
unsafe extern "C" fn serial_write(o: Obj) -> Obj { crate::serial::write(py::bytes(o)); NONE }
unsafe extern "C" fn klog() -> Obj {
    let n = crate::serial::klog_len();
    py::new_bytes_with(n, |out| crate::serial::klog_copy(out.as_mut_ptr(), n))
}
unsafe extern "C" fn raw_info() -> Obj {
    let v: [Obj; 29] = core::array::from_fn(|i| new_uint(crate::rk_info(i as u32)));
    tuple(&v)
}

// ---- split-heap reserve pool ----
const POOL_SLOTS: usize = 64;
static mut FREE: [(usize, usize); POOL_SLOTS] = [(0, 0); POOL_SLOTS];
static mut USED: [(usize, usize); POOL_SLOTS] = [(0, 0); POOL_SLOTS];
static mut N_FREE: isize = -1;
static mut N_USED: usize = 0;

unsafe fn pool_init() {
    if N_FREE >= 0 { return; }
    N_FREE = 0;
    let (s, e) = (crate::rk_info(11) as usize, crate::rk_info(12) as usize);
    if e > s { FREE[0] = (s, e - s); N_FREE = 1; }
}

#[no_mangle]
pub unsafe extern "C" fn mpk_heap_alloc(size: usize) -> *mut u8 {
    pool_init();
    let size = (size + 4095) & !4095;
    if N_USED >= POOL_SLOTS { return core::ptr::null_mut(); }
    for i in 0..N_FREE as usize {
        if FREE[i].1 >= size {
            let p = FREE[i].0;
            FREE[i].0 += size; FREE[i].1 -= size;
            USED[N_USED] = (p, size); N_USED += 1;
            return p as *mut u8;
        }
    }
    core::ptr::null_mut()
}

#[no_mangle]
pub unsafe extern "C" fn mpk_heap_free(ptr: *mut u8) {
    let p = ptr as usize;
    for i in 0..N_USED {
        if USED[i].0 == p {
            let len = USED[i].1;
            N_USED -= 1; USED[i] = USED[N_USED];
            for k in 0..N_FREE as usize {
                if FREE[k].0 + FREE[k].1 == p { FREE[k].1 += len; return; }
                if p + len == FREE[k].0 { FREE[k] = (p, FREE[k].1 + len); return; }
            }
            if (N_FREE as usize) < POOL_SLOTS { FREE[N_FREE as usize] = (p, len); N_FREE += 1; }
            return;
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn gc_get_max_new_split() -> usize {
    pool_init();
    (0..N_FREE as usize).map(|i| FREE[i].1).max().unwrap_or(0)
}

unsafe extern "C" fn heap_pool() -> Obj {
    pool_init();
    let free: usize = (0..N_FREE as usize).map(|i| FREE[i].1).sum();
    tuple(&[new_uint(crate::rk_info(12) - crate::rk_info(11)), new_uint(free as u64)])
}
unsafe extern "C" fn heap_add(addr: Obj, size: Obj) -> Obj {
    let a = u(addr) as usize;
    gc_add(a as *mut u8, (a + u(size) as usize) as *mut u8);
    NONE
}

// ---- compact SSE2/scalar pixel primitives (used by pyfs/lib/_gfx.py) ----
#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "sse2")]
unsafe fn blend_row_sse2(dp: *mut u32, sp: *const u32, cw: usize, surf_alpha: i32) {
    use core::arch::x86_64::*;
    let (zero, c255, c1, c128) = (_mm_setzero_si128(), _mm_set1_epi16(255), _mm_set1_epi16(1), _mm_set1_epi16(128));
    let sa = _mm_set1_epi16(surf_alpha as i16);
    let (rgb_mask, a_mask) = (_mm_set1_epi32(0x00FF_FFFFu32 as i32), _mm_set1_epi32(0xFF00_0000u32 as i32));
    let mut k = 0;
    while k + 2 <= cw {
        let (s2, d2) = (_mm_loadl_epi64(sp.add(k) as *const __m128i), _mm_loadl_epi64(dp.add(k) as *const __m128i));
        let (s16, d16) = (_mm_unpacklo_epi8(s2, zero), _mm_unpacklo_epi8(d2, zero));
        let mut a16 = _mm_shufflehi_epi16(_mm_shufflelo_epi16(s16, 0xFF), 0xFF);
        if surf_alpha >= 0 {
            let t = _mm_mullo_epi16(a16, sa);
            a16 = _mm_srli_epi16(_mm_add_epi16(t, _mm_add_epi16(_mm_srli_epi16(t, 8), c1)), 8);
        }
        let sum = _mm_add_epi16(_mm_mullo_epi16(s16, a16), _mm_mullo_epi16(d16, _mm_sub_epi16(c255, a16)));
        let out8 = _mm_packus_epi16(_mm_srli_epi16(_mm_add_epi16(sum, _mm_add_epi16(_mm_srli_epi16(sum, 8), c128)), 8), zero);
        _mm_storel_epi64(dp.add(k) as *mut __m128i, _mm_or_si128(_mm_and_si128(out8, rgb_mask), _mm_and_si128(d2, a_mask)));
        k += 2;
    }
    while k < cw {
        let p = *sp.add(k);
        let al = if surf_alpha >= 0 { (p >> 24) * (surf_alpha as u32) / 255 } else { p >> 24 };
        if al == 255 { *dp.add(k) = p; }
        else if al != 0 {
            let (d, na) = (*dp.add(k), 255 - al);
            *dp.add(k) = (d & 0xFF00_0000) | (((p & 0xFF00FF) * al + (d & 0xFF00FF) * na) >> 8 & 0xFF00FF)
                | (((p & 0x00FF00) * al + (d & 0x00FF00) * na) >> 8 & 0x00FF00);
        }
        k += 1;
    }
}

unsafe extern "C" fn gfx_fill(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let ((p, blen), off, count, c) = (py::buffer(a[0]), int(a[1]), int(a[2]), u(a[3]) as u32);
    if off < 0 || count < 0 || (off as usize).saturating_add(count as usize).saturating_mul(4) > blen {
        py::value_error(b"buffer too small\0");
    }
    let (off, count) = (off as usize, count as usize);
    let dp = (p as *mut u32).add(off);
    #[cfg(target_arch = "x86_64")]
    if count >= 2 {
        let c64 = (c as u64) | ((c as u64) << 32);
        core::arch::asm!("rep stosq", inout("rdi") dp as *mut u64 => _, inout("rcx") count >> 1 => _, in("rax") c64, options(nostack));
        if count & 1 != 0 { *dp.add(count - 1) = c; }
        return NONE;
    }
    core::slice::from_raw_parts_mut(dp, count).fill(c);
    NONE
}

unsafe extern "C" fn gfx_blend(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let ((db, dlen), dw, dx, dy) = (py::buffer(a[0]), int(a[1]), int(a[2]), int(a[3]));
    let ((sb, slen), sw, sx, sy) = (py::buffer(a[4]), int(a[5]), int(a[6]), int(a[7]));
    let (cw, ch, flags, key, alpha) = (int(a[8]), int(a[9]), int(a[10]), (u(a[11]) as u32) & 0xFFFFFF, (u(a[12]) as u32) & 0xFF);
    if cw <= 0 || ch <= 0 { return NONE; }
    if dw <= 0 || sw <= 0 || dx < 0 || dy < 0 || sx < 0 || sy < 0 || dx + cw > dw || sx + cw > sw
        || ((dy + ch - 1) as usize * dw as usize + (dx + cw) as usize).saturating_mul(4) > dlen
        || ((sy + ch - 1) as usize * sw as usize + (sx + cw) as usize).saturating_mul(4) > slen {
        py::value_error(b"buffer too small\0");
    }
    let (dpx, spx) = (db as *mut u32, sb as *const u32);
    for j in 0..ch as usize {
        let dp = dpx.add((dy as usize + j) * dw as usize + dx as usize);
        let sp = spx.add((sy as usize + j) * sw as usize + sx as usize);
        #[cfg(target_arch = "x86_64")]
        if flags == 2 || flags == 6 {
            blend_row_sse2(dp, sp, cw as usize, if flags == 6 { alpha as i32 } else { -1 });
            continue;
        }
        if flags == 1 {
            for k in 0..cw as usize { let p = *sp.add(k); if (p & 0xFFFFFF) != key { *dp.add(k) = p | 0xFF00_0000; } }
            continue;
        }
        for k in 0..cw as usize {
            let p = *sp.add(k);
            if flags & 1 != 0 && (p & 0xFFFFFF) == key { continue; }
            let mut al = if flags & 2 != 0 { p >> 24 } else { 255 };
            if flags & 4 != 0 { al = al * alpha / 255; }
            if al == 255 { *dp.add(k) = p | 0xFF00_0000; }
            else if al != 0 {
                let (d, na) = (*dp.add(k), 255 - al);
                *dp.add(k) = (d & 0xFF00_0000) | (((p & 0xFF00FF) * al + (d & 0xFF00FF) * na) >> 8 & 0xFF00FF)
                    | (((p & 0x00FF00) * al + (d & 0x00FF00) * na) >> 8 & 0x00FF00);
            }
        }
    }
    NONE
}

unsafe extern "C" fn gfx_scale(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let ((sb, slen), sw, sh) = (py::buffer(a[0]), int(a[1]), int(a[2]));
    let ((db, dlen), dw, dh) = (py::buffer(a[3]), int(a[4]), int(a[5]));
    if sw < 0 || sh < 0 || dw < 0 || dh < 0
        || (sw as usize).saturating_mul(sh as usize).saturating_mul(4) > slen
        || (dw as usize).saturating_mul(dh as usize).saturating_mul(4) > dlen {
        py::value_error(b"buffer too small\0");
    }
    if sw == 0 || sh == 0 || dw == 0 || dh == 0 { return NONE; }
    let (spx, dpx, sx_step, sy_step) = (sb as *const u32, db as *mut u32, ((sw as usize) << 16) / dw as usize, ((sh as usize) << 16) / dh as usize);
    let mut fy = 0usize;
    for y in 0..dh as usize {
        let srow = spx.add((fy >> 16) * sw as usize);
        let drow = dpx.add(y * dw as usize);
        let (mut fx, mut x) = (0usize, 0usize);
        while x + 4 <= dw as usize {
            *drow.add(x) = *srow.add(fx >> 16); fx += sx_step;
            *drow.add(x + 1) = *srow.add(fx >> 16); fx += sx_step;
            *drow.add(x + 2) = *srow.add(fx >> 16); fx += sx_step;
            *drow.add(x + 3) = *srow.add(fx >> 16); fx += sx_step;
            x += 4;
        }
        while x < dw as usize { *drow.add(x) = *srow.add(fx >> 16); fx += sx_step; x += 1; }
        fy += sy_step;
    }
    NONE
}

unsafe extern "C" fn gfx_rotate(n: usize, a: *const Obj) -> Obj {
    let a = args(n, a);
    let ((sb, slen), sw, sh) = (py::buffer(a[0]), int(a[1]) as i64, int(a[2]) as i64);
    let ((db, dlen), dw, dh) = (py::buffer(a[3]), int(a[4]) as i64, int(a[5]) as i64);
    let (ca, sa, fillc) = (int(a[6]) as i64, int(a[7]) as i64, u(a[8]) as u32);
    if sw < 0 || sh < 0 || dw < 0 || dh < 0
        || (sw as usize).saturating_mul(sh as usize).saturating_mul(4) > slen
        || (dw as usize).saturating_mul(dh as usize).saturating_mul(4) > dlen {
        py::value_error(b"buffer too small\0");
    }
    let (spx, dpx, scx, scy, rx0) = (sb as *const u32, db as *mut u32, sw * 32768, sh * 32768, 1 - dw);
    for y in 0..dh {
        let ry = 2 * y + 1 - dh;
        let (mut ux, mut uy) = (((rx0 * ca - ry * sa) >> 1) + scx, ((rx0 * sa + ry * ca) >> 1) + scy);
        let drow = dpx.add((y * dw) as usize);
        for x in 0..dw as usize {
            let (ix, iy) = (ux >> 16, uy >> 16);
            *drow.add(x) = if (ix as usize) < (sw as usize) && (iy as usize) < (sh as usize) { *spx.add((iy * sw + ix) as usize) } else { fillc };
            ux += ca; uy += sa;
        }
    }
    NONE
}

unsafe extern "C" fn guest_run(ctx: Obj) -> Obj {
    #[cfg(target_arch = "x86_64")]
    return new_uint(crate::guest::run(u(ctx) as *mut u64));
    #[cfg(not(target_arch = "x86_64"))]
    { let _ = ctx; NONE }
}

pub fn register() {
    let m = crate::py_mod!("_kernel",
        ("inb", f1(inb)), ("inw", f1(inw)), ("inl", f1(inl)), ("outb", f2(outb)), ("outw", f2(outw)),
        ("outl", f2(outl)), ("insw", f2(insw)), ("outsw", f2(outsw)),
        ("irq_disable", f0(irq_disable)), ("irq_enable", f0(irq_enable)), ("hlt", f0(hlt)), ("wait", f0(wait)),
        ("rdmsr", f1(rdmsr)), ("wrmsr", f2(wrmsr)), ("cpuid", var(1, 2, cpuid)), ("rdtsc", f0(rdtsc)), ("fat_time", f1(fat_time)),
        ("cr", var(1, 2, cr)), ("invlpg", f1(invlpg)), ("call", var(1, 7, call)),
        ("guest_run", f1(guest_run)),
        ("irq_handler", f2(irq_handler)), ("irq_count", f1(irq_count)), ("irq_dropped", f0(irq_dropped)),
        ("irq_fifo", var(5, 5, irq_fifo)), ("irq_read", f1(irq_read)), ("irq_lost", f0(irq_lost)),
        ("preempt", f2(preempt)), ("threads", f0(threads)), ("thread_raise", f2(thread_raise)),
        ("thread_mask", f1(thread_mask)),
        ("stdout_hook", f1(stdout_hook)), ("idle_hook", f1(idle_hook)), ("exc_hook", f1(exc_hook)),
        ("line_editor", f1(line_editor)),
        ("stdin_pending", f0(stdin_pending)), ("stdin_push", f1(stdin_push)), ("serial_write", f1(serial_write)),
        ("klog", f0(klog)), ("_info", f0(raw_info)), ("heap_pool", f0(heap_pool)), ("heap_add", f2(heap_add)),
        ("gfx_fill", var(4, 4, gfx_fill)), ("gfx_blend", var(13, 13, gfx_blend)),
        ("gfx_rect", var(8, 8, gfx::rect)), ("gfx_blit", var(15, 15, gfx::blit)), ("gfx_present", var(9, 9, gfx::present)),
        ("gfx_round", var(12, 12, gfx::round)), ("gfx_line", var(10, 10, gfx::line)), ("gfx_glyphs", var(9, 9, gfx::glyphs)),
        ("gfx_blur", var(9, 9, gfx::blur)), ("gfx_smooth", var(7, 7, gfx::smooth)),
        ("gfx_scale", var(6, 6, gfx_scale)), ("gfx_rotate", var(9, 9, gfx_rotate)),
        ("repl", f1(port::repl_set)), ("repl_exec", var(1, 2, port::repl_exec)), ("repl_continue", f1(port::repl_continue)),
    );
    port::make_roots(m);
}
