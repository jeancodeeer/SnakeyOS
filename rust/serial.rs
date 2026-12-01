//! COM1 (x86_64) / PL011 (ARM64), with 16-byte TX FIFO bursting and dmesg ring.
use core::fmt;

#[cfg(target_arch = "x86_64")]
mod port {
    use crate::cpu::{inb, outb};
    const COM1: u16 = 0x3F8;

    pub fn init() {
        unsafe {
            for (r, v) in [(1, 0x00), (3, 0x80), (0, 0x01), (1, 0x00), (3, 0x03), (2, 0xC7), (4, 0x0B)] {
                outb(COM1 + r, v);
            }
        }
    }

    #[inline]
    fn wait_thre() {
        unsafe {
            for _ in 0..1_000_000 {
                if inb(COM1 + 5) & 0x20 != 0 {
                    break;
                }
            }
        }
    }

    pub fn put(b: u8) {
        wait_thre();
        unsafe { outb(COM1, b) };
    }

    pub fn write(bytes: &[u8]) {
        for chunk in bytes.chunks(16) {
            wait_thre();
            for &b in chunk {
                unsafe { outb(COM1, b) };
            }
        }
    }

    pub fn rx() -> i32 {
        unsafe { if inb(COM1 + 5) & 1 != 0 { inb(COM1) as i32 } else { -1 } }
    }
}

#[cfg(target_arch = "aarch64")]
mod port {
    use core::ptr::{read_volatile as rd, write_volatile as wr};
    static mut BASE: u64 = 0;

    pub fn init(base: u64) { unsafe { BASE = base }; }

    pub fn put(b: u8) {
        unsafe {
            if BASE == 0 { return; }
            for _ in 0..1_000_000 {
                if rd((BASE + 0x18) as *const u32) & (1 << 5) == 0 { break; }
            }
            wr(BASE as *mut u32, b as u32);
        }
    }

    pub fn write(bytes: &[u8]) {
        for &b in bytes { put(b); }
    }

    pub fn rx() -> i32 {
        unsafe {
            if BASE == 0 || rd((BASE + 0x18) as *const u32) & (1 << 4) != 0 { -1 }
            else { (rd(BASE as *const u32) & 0xFF) as i32 }
        }
    }
}

pub use port::{init, put, write};

#[no_mangle]
pub extern "C" fn rk_serial_rx() -> i32 { port::rx() }

pub struct Serial;

pub const KLOG_LEN: usize = 8192;
static mut KLOG: [u8; KLOG_LEN] = [0; KLOG_LEN];
static mut KLOG_POS: usize = 0;

pub unsafe fn klog_len() -> usize { KLOG_POS.min(KLOG_LEN) }

pub unsafe fn klog_copy(out: *mut u8, n: usize) {
    let flags = crate::cpu::rk_irq_save();
    let total = KLOG_POS;
    let n = n.min(total).min(KLOG_LEN);
    let start = (total - n) & (KLOG_LEN - 1);
    let first = (KLOG_LEN - start).min(n);
    let src = (*core::ptr::addr_of!(KLOG)).as_ptr();
    core::ptr::copy_nonoverlapping(src.add(start), out, first);
    if n > first {
        core::ptr::copy_nonoverlapping(src, out.add(first), n - first);
    }
    crate::cpu::rk_irq_restore(flags);
}

impl fmt::Write for Serial {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        for b in s.bytes() {
            if b == b'\n' { put(b'\r'); }
            put(b);
            unsafe {
                (*core::ptr::addr_of_mut!(KLOG))[KLOG_POS & (KLOG_LEN - 1)] = b;
                KLOG_POS += 1;
            }
        }
        Ok(())
    }
}

#[macro_export]
macro_rules! klog {
    ($($arg:tt)*) => {{
        use core::fmt::Write;
        let _ = writeln!($crate::serial::Serial, $($arg)*);
    }};
}
