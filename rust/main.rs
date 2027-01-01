//! PyKernel: the minimal Rust layer (CPU bring-up, IDT, context switch, MicroPython launch).
#![no_std]
#![no_main]
#![allow(unknown_lints)]
#![allow(x86_softfloat_sse)]

#[cfg(target_arch = "x86_64")] mod boot;
#[cfg(target_arch = "x86_64")] mod cpu;
#[cfg(target_arch = "x86_64")] mod interrupts;
#[cfg(target_arch = "aarch64")] #[path = "arm64/boot.rs"] mod boot;
#[cfg(target_arch = "aarch64")] #[path = "arm64/cpu.rs"] mod cpu;
#[cfg(target_arch = "aarch64")] #[path = "arm64/interrupts.rs"] mod interrupts;
mod aes;
mod gfx;
#[cfg(target_arch = "x86_64")]
mod guest;
mod kmod;
mod port;
mod py;
mod sched;
mod serial;

use core::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};

extern "C" {
    static __load_start: u8;
    static __kernel_end: u8;
    static boot_stack: u8;
    static boot_stack_top: u8;
    fn mp_init();
    fn mp_deinit();
    fn gc_init(start: *mut u8, end: *mut u8);
}

const INFO_LEN: usize = 32;
static INFO: [AtomicU64; INFO_LEN] = [const { AtomicU64::new(0) }; INFO_LEN];

#[allow(non_snake_case, dead_code)]
pub mod I {
    pub const KSTART: usize = 0;  pub const KEND: usize = 1;
    pub const HEAP_START: usize = 2; pub const HEAP_END: usize = 3;
    pub const MBI: usize = 4;     pub const INITRD_START: usize = 5;
    pub const INITRD_END: usize = 6; pub const STACK_BASE: usize = 7;
    pub const STACK_TOP: usize = 8;  pub const IDT: usize = 9;
    pub const BOOTS: usize = 10;  pub const POOL_START: usize = 11;
    pub const POOL_END: usize = 12;  pub const ARCH: usize = 13;
    pub const FB_ADDR: usize = 14;   pub const FB_WIDTH: usize = 15;
    pub const FB_HEIGHT: usize = 16; pub const FB_PITCH: usize = 17;
    pub const FB_FORMAT: usize = 18; pub const RSDP: usize = 19;
    pub const EPOCH: usize = 20;  pub const ECAM: usize = 21;
    pub const PIO: usize = 22;    pub const PSCI: usize = 23;
    pub const TIMER_HZ: usize = 24;  pub const MMAP: usize = 25;
    pub const MMAP_SIZE: usize = 26; pub const MMAP_DESC: usize = 27;
    pub const TIMER_IRQ: usize = 28;
}

pub fn info_set(i: usize, v: u64) { INFO[i].store(v, Relaxed); }
pub fn rk_info(i: u32) -> u64 { INFO.get(i as usize).map_or(0, |v| v.load(Relaxed)) }

// ---- stdin ring buffer (power of 2) ----
const QLEN: usize = 4096;
static mut QUEUE: [u8; QLEN] = [0; QLEN];
static QHEAD: AtomicUsize = AtomicUsize::new(0);
static QTAIL: AtomicUsize = AtomicUsize::new(0);

#[inline]
pub fn rk_stdin_push(c: u8) {
    let h = QHEAD.load(Relaxed);
    let next = (h + 1) & (QLEN - 1);
    if next != QTAIL.load(Relaxed) {
        unsafe { (*core::ptr::addr_of_mut!(QUEUE))[h] = c };
        QHEAD.store(next, Relaxed);
    }
}
#[inline]
pub fn rk_stdin_pop() -> i32 {
    let t = QTAIL.load(Relaxed);
    if t == QHEAD.load(Relaxed) { return -1; }
    let c = unsafe { (*core::ptr::addr_of!(QUEUE))[t] };
    QTAIL.store((t + 1) & (QLEN - 1), Relaxed);
    c as i32
}
#[inline]
pub fn rk_stdin_empty() -> bool { QTAIL.load(Relaxed) == QHEAD.load(Relaxed) }

// ---- multiboot & memory planning ----
#[cfg(target_arch = "x86_64")]
unsafe fn rd32(a: u64) -> u32 { core::ptr::read_unaligned(a as *const u32) }
#[cfg(target_arch = "x86_64")]
unsafe fn rd64(a: u64) -> u64 { core::ptr::read_unaligned(a as *const u64) }

#[cfg(target_arch = "x86_64")]
const MAPPED: u64 = 64 << 30;
const HEAP_FIRST: u64 = 48 << 20;
const KEEP_FREE: u64 = 192 << 20;

#[cfg(target_arch = "x86_64")]
unsafe fn scan_multiboot(magic: u32, mbi: u64) {
    let mut floor = core::ptr::addr_of!(__kernel_end) as u64;
    if magic != 0x2BADB002 {
        set_heap(floor, 64 << 20);
        return;
    }
    info_set(I::MBI, mbi);
    let flags = rd32(mbi);
    if flags & (1 << 3) != 0 && rd32(mbi + 20) > 0 {
        let mods = rd32(mbi + 24) as u64;
        info_set(I::INITRD_START, rd32(mods) as u64);
        info_set(I::INITRD_END, rd32(mods + 4) as u64);
        for i in 0..rd32(mbi + 20) as u64 {
            floor = floor.max(rd32(mods + i * 16 + 4) as u64);
        }
    }
    let (mut regions, mut n, mut total) = ([(0u64, 0u64); 32], 0usize, 0u64);
    if flags & (1 << 6) != 0 {
        let (mut p, end) = (rd32(mbi + 48) as u64, rd32(mbi + 48) as u64 + rd32(mbi + 44) as u64);
        while p < end && n < 32 {
            if rd32(p + 20) == 1 {
                let s = rd64(p + 4).max(floor);
                let e = (rd64(p + 4) + rd64(p + 12)).min(MAPPED);
                if e > s { regions[n] = (s, e); n += 1; total += e - s; }
            }
            p += rd32(p) as u64 + 4;
        }
    } else if flags & 1 != 0 {
        regions[0] = (floor, (1 << 20) + ((rd32(mbi + 8) as u64) << 10));
        n = 1; total = regions[0].1 - regions[0].0;
    }
    if n == 0 { set_heap(floor, 64 << 20); return; }
    plan_memory(&mut regions, n, total);
}

pub fn plan_memory(regions: &mut [(u64, u64); 32], n: usize, total: u64) {
    let mut h = 0;
    for i in 0..n {
        let ((s, e), (hs, he)) = (regions[i], regions[h]);
        if s < (1 << 32) && (e - s > he - hs || hs >= (1 << 32)) { h = i; }
    }
    set_heap(regions[h].0, regions[h].1);
    regions[h].0 = INFO[I::HEAP_END].load(Relaxed);
    let r = (0..n).max_by_key(|&i| regions[i].1 - regions[i].0).unwrap_or(0);
    let (rs, re) = regions[r];
    let room = if re - rs > KEEP_FREE && rs < (1 << 32) { re - rs - KEEP_FREE } else { re - rs };
    let want = (total / 2).min(room) & !0xFFFFF;
    if want >= (16 << 20) {
        info_set(I::POOL_START, (re - want) & !0xFFF);
        info_set(I::POOL_END, re & !0xFFF);
    }
}

fn set_heap(region_start: u64, region_end: u64) {
    let start = (region_start + 0xFFF) & !0xFFF;
    let len = ((region_end - start) / 4).min(HEAP_FIRST) & !0xFFF;
    info_set(I::HEAP_START, start);
    info_set(I::HEAP_END, start + len);
}

unsafe fn find_init() -> Option<(*const u8, usize)> {
    let rd32 = |a: u64| core::ptr::read_unaligned(a as *const u32);
    let (start, end) = (INFO[I::INITRD_START].load(Relaxed), INFO[I::INITRD_END].load(Relaxed));
    if end < start + 8 || rd32(start) != u32::from_le_bytes(*b"PYFS") { return None; }
    let mut p = start + 8;
    for _ in 0..rd32(start + 4) {
        if p + 6 > end { break; }
        let nlen = core::ptr::read_unaligned(p as *const u16) as u64;
        let dlen = rd32(p + 2) as u64;
        let data = p + 6 + nlen;
        if data + dlen > end { break; }
        if core::slice::from_raw_parts((p + 6) as *const u8, nlen as usize) == b"init.py" {
            return Some((data as *const u8, dlen as usize));
        }
        p = data + dlen;
    }
    None
}

unsafe fn python_session() {
    let top = core::ptr::addr_of!(boot_stack_top);
    let len = top as usize - core::ptr::addr_of!(boot_stack) as usize;
    sched::reset(top as u64);
    port::mpk_cstack_init(top, len - 0x8000);
    gc_init(INFO[I::HEAP_START].load(Relaxed) as *mut u8, INFO[I::HEAP_END].load(Relaxed) as *mut u8);
    mp_init();
    port::after_mp_init();
    port::init();
    kmod::register();
    aes::register();
    interrupts::IN_VM.store(true, Relaxed);
    INFO[I::BOOTS].fetch_add(1, Relaxed);
    match find_init() {
        Some((src, l)) => { port::mpk_exec("init.py", src, l); }
        None => klog!("boot: no init.py"),
    }
    port::mpk_repl();
    cpu::rk_cli();
    sched::reset(top as u64);
    interrupts::reset();
    interrupts::IN_VM.store(false, Relaxed);
    while rk_stdin_pop() >= 0 {}
    mp_deinit();
}

pub unsafe fn run() -> ! {
    loop {
        python_session();
        klog!("\nPyKernel: soft reboot");
    }
}

#[cfg(target_arch = "x86_64")]
#[no_mangle]
pub unsafe extern "C" fn kmain(magic: u32, mbi: u32) -> ! {
    serial::init();
    klog!("\nPyKernel: rust layer up");
    interrupts::init();
    info_set(I::KSTART, core::ptr::addr_of!(__load_start) as u64);
    info_set(I::KEND, core::ptr::addr_of!(__kernel_end) as u64);
    info_set(I::STACK_BASE, core::ptr::addr_of!(boot_stack) as u64);
    info_set(I::STACK_TOP, core::ptr::addr_of!(boot_stack_top) as u64);
    info_set(I::IDT, interrupts::idt_addr());
    scan_multiboot(magic, mbi as u64);
    klog!("PyKernel: python heap {:#x}..{:#x}, starting VM", INFO[I::HEAP_START].load(Relaxed), INFO[I::HEAP_END].load(Relaxed));
    run()
}

pub extern "C" fn rk_fatal(code: u64) -> ! {
    klog!("\n*** PyKernel fatal: VM error {:#x} -- halted", code);
    cpu::halt_forever()
}

#[panic_handler]
fn panic(info: &core::panic::PanicInfo) -> ! {
    klog!("\n*** PyKernel rust panic: {}", info);
    cpu::halt_forever()
}
