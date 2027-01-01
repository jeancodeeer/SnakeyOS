//! IDT and interrupt dispatcher: counts IRQs, drains device FIFOs, queues Python handlers.
use crate::{cpu, klog};
use core::sync::atomic::{AtomicBool, AtomicU64, AtomicU8, AtomicUsize, Ordering::Relaxed};

#[repr(C)]
pub struct Frame {
    pub r15: u64, pub r14: u64, pub r13: u64, pub r12: u64,
    pub r11: u64, pub r10: u64, pub r9: u64, pub r8: u64,
    pub rdi: u64, pub rsi: u64, pub rbp: u64, pub rbx: u64,
    pub rdx: u64, pub rcx: u64, pub rax: u64,
    pub vector: u64, pub err: u64,
    pub rip: u64, pub cs: u64, pub rflags: u64, pub rsp: u64, pub ss: u64,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Gate { off_lo: u16, sel: u16, ist: u8, attr: u8, off_mid: u16, off_hi: u32, zero: u32 }

#[repr(C, packed)]
struct Idtr { limit: u16, base: u64 }

static mut IDT: [Gate; 256] = [Gate { off_lo: 0, sel: 0, ist: 0, attr: 0, off_mid: 0, off_hi: 0, zero: 0 }; 256];
static COUNT: [AtomicU64; 256] = [const { AtomicU64::new(0) }; 256];
static ARMED: [AtomicBool; 256] = [const { AtomicBool::new(false) }; 256];
static PENDING: [AtomicBool; 256] = [const { AtomicBool::new(false) }; 256];
static DROPPED: AtomicU64 = AtomicU64::new(0);
pub static IN_VM: AtomicBool = AtomicBool::new(false);
static FAULT: [AtomicU64; 4] = [const { AtomicU64::new(0) }; 4];

extern "C" {
    static isr_stub_table: [u64; 256];
    fn fault_trampoline();
    fn mpk_schedule_irq(vector: u32) -> bool;
    fn mpk_raise_fault(vector: u64, err: u64, rip: u64, cr2: u64) -> !;
}

pub fn init() {
    unsafe {
        let idt = &mut *core::ptr::addr_of_mut!(IDT);
        for (v, gate) in idt.iter_mut().enumerate() {
            let h = isr_stub_table[v];
            *gate = Gate {
                off_lo: h as u16, sel: 0x08, ist: if matches!(v, 2 | 8 | 18) { 2 } else { 1 },
                // a guest (ring 3) may raise int3 and the PyWin call vector only
                attr: if v == 3 || v == crate::guest::VECTOR_CALL { 0xEE } else { 0x8E },
                off_mid: (h >> 16) as u16, off_hi: (h >> 32) as u32, zero: 0,
            };
        }
        let idtr = Idtr { limit: 256 * 16 - 1, base: idt.as_ptr() as u64 };
        core::arch::asm!("lidt [{}]", in(reg) &idtr as *const Idtr, options(readonly, nostack));
    }
}

pub fn idt_addr() -> u64 { core::ptr::addr_of!(IDT) as u64 }

pub fn reset() {
    for v in 0..256 {
        ARMED[v].store(false, Relaxed);
        PENDING[v].store(false, Relaxed);
        FIFO_SLOT[v].store(0xFF, Relaxed);
    }
}

// ---- byte FIFOs: O(1) vector->slot map, power-of-2 ring ----
const FIFOS: usize = 4;
const FIFO_LEN: usize = 1024;
const FIFO_MASK: usize = FIFO_LEN - 1;
static FIFO_SLOT: [AtomicU8; 256] = [const { AtomicU8::new(0xFF) }; 256];
static mut FIFO_CFG: [(u16, u8, u8, u16); FIFOS] = [(0, 0, 0, 0); FIFOS];
static mut FIFO_BUF: [[u8; FIFO_LEN]; FIFOS] = [[0; FIFO_LEN]; FIFOS];
static FIFO_HEAD: [AtomicUsize; FIFOS] = [const { AtomicUsize::new(0) }; FIFOS];
static FIFO_TAIL: [AtomicUsize; FIFOS] = [const { AtomicUsize::new(0) }; FIFOS];
static FIFO_LOST: AtomicU64 = AtomicU64::new(0);

#[inline]
fn fifo_drain(s: usize) {
    let (status, mask, value, data) = unsafe { (*core::ptr::addr_of!(FIFO_CFG))[s] };
    let mut h = FIFO_HEAD[s].load(Relaxed);
    let t = FIFO_TAIL[s].load(Relaxed);
    let buf = unsafe { &mut (*core::ptr::addr_of_mut!(FIFO_BUF))[s] };
    for _ in 0..64 {
        if unsafe { cpu::inb(status) } & mask != value {
            break;
        }
        let b = unsafe { cpu::inb(data) };
        let next = (h + 1) & FIFO_MASK;
        if next == t {
            FIFO_LOST.fetch_add(1, Relaxed);
        } else {
            buf[h] = b;
            h = next;
        }
    }
    FIFO_HEAD[s].store(h, Relaxed);
}

pub fn rk_irq_fifo(vector: u32, status: u16, mask: u8, value: u8, data: u16) -> bool {
    let v = vector as usize & 0xFF;
    let flags = cpu::rk_irq_save();
    let cur = FIFO_SLOT[v].load(Relaxed) as usize;
    let slot = if cur < FIFOS {
        Some(cur)
    } else {
        (0..FIFOS).find(|&s| FIFO_SLOT.iter().all(|a| a.load(Relaxed) as usize != s))
    };
    let ok = match slot {
        Some(s) => {
            FIFO_SLOT[v].store(0xFF, Relaxed);
            if mask != 0 {
                unsafe { (*core::ptr::addr_of_mut!(FIFO_CFG))[s] = (status, mask, value, data) };
                FIFO_TAIL[s].store(FIFO_HEAD[s].load(Relaxed), Relaxed);
                FIFO_SLOT[v].store(s as u8, Relaxed);
            }
            true
        }
        None => mask == 0,
    };
    cpu::rk_irq_restore(flags);
    ok
}

pub fn rk_irq_fifo_read(vector: u32, out: *mut u8, cap: usize) -> usize {
    let s = FIFO_SLOT[vector as usize & 0xFF].load(Relaxed) as usize;
    if s >= FIFOS {
        return 0;
    }
    let h = FIFO_HEAD[s].load(Relaxed);
    let t = FIFO_TAIL[s].load(Relaxed);
    let n = ((h.wrapping_sub(t)) & FIFO_MASK).min(cap);
    if n == 0 {
        return 0;
    }
    let buf = unsafe { (*core::ptr::addr_of!(FIFO_BUF))[s].as_ptr() };
    let first = (FIFO_LEN - t).min(n);
    unsafe {
        core::ptr::copy_nonoverlapping(buf.add(t), out, first);
        if n > first {
            core::ptr::copy_nonoverlapping(buf, out.add(first), n - first);
        }
    }
    FIFO_TAIL[s].store((t + n) & FIFO_MASK, Relaxed);
    n
}

pub fn rk_irq_fifo_lost() -> u64 { FIFO_LOST.load(Relaxed) }

#[no_mangle]
extern "C" fn rust_isr(f: &mut Frame) {
    let v = f.vector as usize & 0xFF;
    COUNT[v].fetch_add(1, Relaxed);
    let user = f.cs & 3 == 3;
    if user && (v == crate::guest::VECTOR_CALL || (v < 32 && !matches!(v, 2 | 8 | 18))) {
        let cr2 = unsafe { cpu::rk_read_cr(2) };
        return unsafe { crate::guest::trap(f, cr2) };
    }
    if v < 32 && !matches!(v, 1 | 2 | 3) {
        return fault(f);
    }
    let slot = FIFO_SLOT[v].load(Relaxed) as usize;
    if slot < FIFOS {
        fifo_drain(slot);
    }
    if ARMED[v].load(Relaxed) && !PENDING[v].swap(true, Relaxed) {
        if !unsafe { mpk_schedule_irq(v as u32) } {
            PENDING[v].store(false, Relaxed);
            DROPPED.fetch_add(1, Relaxed);
        }
    }
    if v >= 32 {
        unsafe { crate::sched::on_interrupt(v as u32) };
    }
    if user {
        unsafe { crate::guest::resume(f) };
    }
}

fn fault(f: &mut Frame) {
    let cr2 = unsafe { cpu::rk_read_cr(2) };
    if !IN_VM.load(Relaxed) || matches!(f.vector, 8 | 18) || f.rip == fault_trampoline as *const () as u64 {
        klog!("\n*** CPU exception {} err={:#x} rip={:#x} cr2={:#x}", f.vector, f.err, f.rip, cr2);
        klog!("    rsp={:#x} rax={:#x} rbx={:#x} rcx={:#x} rdx={:#x} -- halted", f.rsp, f.rax, f.rbx, f.rcx, f.rdx);
        cpu::halt_forever();
    }
    FAULT[0].store(f.vector, Relaxed);
    FAULT[1].store(f.err, Relaxed);
    FAULT[2].store(f.rip, Relaxed);
    FAULT[3].store(cr2, Relaxed);
    f.rip = fault_trampoline as *const () as u64;
}

#[no_mangle]
extern "C" fn rust_fault_raise() -> ! {
    unsafe { mpk_raise_fault(FAULT[0].load(Relaxed), FAULT[1].load(Relaxed), FAULT[2].load(Relaxed), FAULT[3].load(Relaxed)) }
}

pub fn rk_irq_arm(vector: u32, on: bool) { ARMED[vector as usize & 0xFF].store(on, Relaxed); }
pub fn rk_irq_ack(vector: u32) { PENDING[vector as usize & 0xFF].store(false, Relaxed); }
pub fn rk_irq_count(vector: u32) -> u64 { COUNT[vector as usize & 0xFF].load(Relaxed) }
pub fn rk_irq_dropped() -> u64 { DROPPED.load(Relaxed) }
