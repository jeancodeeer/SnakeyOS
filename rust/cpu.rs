//! Raw CPU primitives (x86_64). All policy lives in Python (`/lib/kernel`).
use core::arch::asm;

macro_rules! port_io {
    ($in_fn:ident, $out_fn:ident, $t:ty, $reg:tt, $ins:literal, $outs:literal) => {
        #[no_mangle]
        pub unsafe extern "C" fn $in_fn(port: u16) -> $t {
            let v: $t;
            asm!($ins, in("dx") port, out($reg) v, options(nomem, nostack, preserves_flags));
            v
        }
        #[no_mangle]
        pub unsafe extern "C" fn $out_fn(port: u16, v: $t) {
            asm!($outs, in("dx") port, in($reg) v, options(nomem, nostack, preserves_flags));
        }
    };
}
port_io!(rk_inb, rk_outb, u8, "al", "in al, dx", "out dx, al");
port_io!(rk_inw, rk_outw, u16, "ax", "in ax, dx", "out dx, ax");
port_io!(rk_inl, rk_outl, u32, "eax", "in eax, dx", "out dx, eax");
pub use {rk_inb as inb, rk_outb as outb};

#[no_mangle]
pub unsafe extern "C" fn rk_insw(port: u16, buf: *mut u16, words: usize) {
    asm!("rep insw", in("dx") port, inout("rdi") buf => _, inout("rcx") words => _, options(nostack));
}
#[no_mangle]
pub unsafe extern "C" fn rk_outsw(port: u16, buf: *const u16, words: usize) {
    asm!("rep outsw", in("dx") port, inout("rsi") buf => _, inout("rcx") words => _, options(nostack, readonly));
}

#[no_mangle]
pub extern "C" fn rk_irq_save() -> u64 {
    let f: u64;
    unsafe { asm!("pushfq", "pop {}", "cli", out(reg) f) };
    f
}
#[no_mangle]
pub extern "C" fn rk_irq_restore(flags: u64) {
    if flags & 0x200 != 0 {
        unsafe { asm!("sti", options(nomem, nostack)) };
    }
}
#[no_mangle]
pub extern "C" fn rk_cli() { unsafe { asm!("cli", options(nomem, nostack)) }; }
#[no_mangle]
pub extern "C" fn rk_sti() { unsafe { asm!("sti", options(nomem, nostack)) }; }
#[no_mangle]
pub extern "C" fn rk_hlt() { unsafe { asm!("hlt", options(nomem, nostack)) }; }

#[no_mangle]
pub unsafe extern "C" fn rk_rdmsr(msr: u32) -> u64 {
    let (lo, hi): (u32, u32);
    asm!("rdmsr", in("ecx") msr, out("eax") lo, out("edx") hi, options(nomem, nostack));
    (hi as u64) << 32 | lo as u64
}
#[no_mangle]
pub unsafe extern "C" fn rk_wrmsr(msr: u32, v: u64) {
    asm!("wrmsr", in("ecx") msr, in("eax") v as u32, in("edx") (v >> 32) as u32, options(nomem, nostack));
}
#[no_mangle]
pub unsafe extern "C" fn rk_cpuid(leaf: u32, sub: u32, out: *mut u32) {
    let r = core::arch::x86_64::__cpuid_count(leaf, sub);
    *out = r.eax; *out.add(1) = r.ebx; *out.add(2) = r.ecx; *out.add(3) = r.edx;
}
#[no_mangle]
pub extern "C" fn rk_rdtsc() -> u64 {
    let (lo, hi): (u32, u32);
    unsafe { asm!("rdtsc", out("eax") lo, out("edx") hi, options(nomem, nostack)) };
    (hi as u64) << 32 | lo as u64
}

macro_rules! cr_rw {
    ($n:expr, $v:expr, $($r:literal => $cr:ident),+) => {
        match $n {
            $($r => asm!(concat!("mov {}, ", stringify!($cr)), out(reg) $v, options(nomem, nostack)),)+
            _ => asm!("mov {}, cr8", out(reg) $v, options(nomem, nostack)),
        }
    };
}
#[no_mangle]
pub unsafe extern "C" fn rk_read_cr(n: u32) -> u64 {
    let v: u64;
    cr_rw!(n, v, 0 => cr0, 2 => cr2, 3 => cr3, 4 => cr4);
    v
}
#[no_mangle]
pub unsafe extern "C" fn rk_write_cr(n: u32, v: u64) {
    match n {
        0 => asm!("mov cr0, {}", in(reg) v, options(nostack)),
        2 => asm!("mov cr2, {}", in(reg) v, options(nostack)),
        3 => asm!("mov cr3, {}", in(reg) v, options(nostack)),
        4 => asm!("mov cr4, {}", in(reg) v, options(nostack)),
        _ => asm!("mov cr8, {}", in(reg) v, options(nostack)),
    }
}
#[no_mangle]
pub unsafe extern "C" fn rk_invlpg(addr: u64) { asm!("invlpg [{}]", in(reg) addr, options(nostack)); }

#[no_mangle]
pub unsafe extern "C" fn rk_call(addr: u64, a: u64, b: u64, c: u64, d: u64, e: u64, f: u64) -> u64 {
    core::mem::transmute::<u64, extern "C" fn(u64, u64, u64, u64, u64, u64) -> u64>(addr)(a, b, c, d, e, f)
}

pub fn halt_forever() -> ! {
    loop { unsafe { asm!("cli", "hlt", options(nomem, nostack)) }; }
}
