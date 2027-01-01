//! Guest programs (PyWin's Windows .exe) run in ring 3, on their own page
//! tables: 64-bit code, or 32-bit code in a compatibility segment.
//!
//! Python fills a context block and calls `run`; it returns when the program
//! traps (`int 0x90`, how PyWin's thunks call Windows), faults, or its kill
//! flag is set. Meanwhile it is an ordinary preemptible thread: an interrupt
//! saves its registers on the *host* stack of that thread (never on the
//! program's, whose stack pointer the program controls).
use crate::{cpu, interrupts::Frame, port, sched};
use core::arch::{asm, global_asm};

pub const KILLED: u64 = 0xFFFF;
pub const VECTOR_CALL: usize = 0x90;

// the context block, in 64-bit words (registers 0..16 in CPU numbering)
const RSP: usize = 4;
const RIP: usize = 16;
const RFLAGS: usize = 17;
const MODE32: usize = 18;
const CR3: usize = 19;
const FS_BASE: usize = 20;
const GS_BASE: usize = 21;
const KILL: usize = 22;
const ERR: usize = 24;
const CR2: usize = 25;
const HOST_RSP: usize = 26;
const CS: usize = 27;
const FX: usize = 64; // byte 512: the FXSAVE area (16-byte aligned)

const USER_CS32: u64 = 0x2B;
const USER_DATA: u64 = 0x33;
const USER_CS64: u64 = 0x3B;

#[no_mangle]
static mut guest_kstack: u64 = 0;
static mut CURRENT: *mut u64 = core::ptr::null_mut();
static mut KERNEL_CR3: u64 = 0;

extern "C" {
    fn guest_enter(ctx: *mut u64);
    fn guest_return();
}

global_asm!(
    r#"
.section .text.guest, "ax"
.code64
.global guest_enter
guest_enter:
    pushq %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    pushq %r15
    pushfq
    movq %rsp, 208(%rdi)            /* HOST_RSP */
    leaq -128(%rsp), %rax
    andq $-16, %rax
    movq %rax, guest_kstack(%rip)   /* interrupts from the guest land below here */
    fxrstor64 512(%rdi)
    pushq $0x33                     /* %ss */
    pushq 32(%rdi)                  /* %rsp */
    pushq 136(%rdi)                 /* %rflags */
    pushq 216(%rdi)                 /* %cs */
    pushq 128(%rdi)                 /* %rip */
    movq 0(%rdi), %rax
    movq 8(%rdi), %rcx
    movq 16(%rdi), %rdx
    movq 24(%rdi), %rbx
    movq 40(%rdi), %rbp
    movq 48(%rdi), %rsi
    movq 64(%rdi), %r8
    movq 72(%rdi), %r9
    movq 80(%rdi), %r10
    movq 88(%rdi), %r11
    movq 96(%rdi), %r12
    movq 104(%rdi), %r13
    movq 112(%rdi), %r14
    movq 120(%rdi), %r15
    movq 56(%rdi), %rdi
    iretq

.global guest_return
guest_return:
    fninit
    pushq $0x1F80
    ldmxcsr (%rsp)
    addq $8, %rsp
    popfq
    popq %r15
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    popq %rbp
    ret
"#,
    options(att_syntax)
);

/// The segment registers, segment bases and page tables of the running guest.
unsafe fn load_state(c: *mut u64) {
    // FS and GS first: loading a selector resets its base
    asm!("mov ds, {0:x}", "mov es, {0:x}", "mov fs, {0:x}", "mov gs, {0:x}", in(reg) USER_DATA, options(nostack));
    cpu::rk_wrmsr(0xC000_0100, *c.add(FS_BASE));
    cpu::rk_wrmsr(0xC000_0101, *c.add(GS_BASE));
    if cpu::rk_read_cr(3) != *c.add(CR3) {
        cpu::rk_write_cr(3, *c.add(CR3));
    }
}

/// The scheduler is switching to a thread whose guest context is `guest`.
pub unsafe fn on_switch(guest: u64) {
    if KERNEL_CR3 != 0 && cpu::rk_read_cr(3) != KERNEL_CR3 {
        cpu::rk_write_cr(3, KERNEL_CR3);
    }
    CURRENT = guest as *mut u64;
    if !CURRENT.is_null() {
        guest_kstack = (*CURRENT.add(HOST_RSP) - 128) & !15;
    }
}

/// Run the program described by `ctx` until it needs us. Returns the trap
/// vector (0x90: a Windows call) or `KILLED`.
pub unsafe fn run(ctx: *mut u64) -> u64 {
    // never let a bad value reach iretq, which would fault in the kernel
    let mode32 = *ctx.add(MODE32) != 0;
    let limit: u64 = if mode32 { 0xFFFF_FFFF } else { 0x7FFF_FFFF_FFFF };
    if *ctx.add(RIP) > limit || *ctx.add(RSP) > limit {
        *ctx.add(ERR) = 0;
        *ctx.add(CR2) = *ctx.add(RIP);
        return 13;
    }
    // only the arithmetic, direction and ID flags are the program's; IF always
    *ctx.add(RFLAGS) = (*ctx.add(RFLAGS) & 0x20_0CD5) | 0x202;
    *ctx.add(CS) = if mode32 { USER_CS32 } else { USER_CS64 };
    let fx = ctx.add(FX) as *mut u16;
    if *fx == 0 {
        *fx = 0x037F;
        *(ctx.add(FX) as *mut u32).add(6) = 0x1F80;
    }
    *(ctx.add(FX) as *mut u32).add(6) &= 0xFFFF;
    if *ctx.add(KILL) != 0 {
        return KILLED;
    }
    port::gil_exit();
    let flags = cpu::rk_irq_save();
    KERNEL_CR3 = cpu::rk_read_cr(3);
    CURRENT = ctx;
    sched::set_guest(ctx as u64);
    load_state(ctx);
    let reason: u64;
    // guest_enter comes back through `leave`, with the reason in rax
    asm!("call {enter}", enter = sym guest_enter, in("rdi") ctx, lateout("rax") reason,
         clobber_abi("C"));
    sched::set_guest(0);
    CURRENT = core::ptr::null_mut();
    cpu::rk_irq_restore(flags);
    port::gil_enter();
    reason
}

/// Turn the interrupt frame into a return to `run`, keeping the guest's state.
unsafe fn leave(f: &mut Frame, c: *mut u64, reason: u64) {
    let regs = [f.rax, f.rcx, f.rdx, f.rbx, f.rsp, f.rbp, f.rsi, f.rdi,
                f.r8, f.r9, f.r10, f.r11, f.r12, f.r13, f.r14, f.r15];
    for (i, v) in regs.iter().enumerate() {
        *c.add(i) = *v;
    }
    *c.add(RIP) = f.rip;
    *c.add(RFLAGS) = f.rflags;
    // isr_common saved the guest's FPU/SSE state just below the frame
    let fx = ((f as *mut Frame as u64 - 512) & !15) as *const u8;
    core::ptr::copy_nonoverlapping(fx, c.add(FX) as *mut u8, 512);
    cpu::rk_write_cr(3, KERNEL_CR3);
    f.rax = reason;
    f.rip = guest_return as *const () as u64;
    f.cs = 0x08;
    f.ss = 0x10;
    f.rflags = 2;
    f.rsp = *c.add(HOST_RSP);
}

/// A trap or fault of the guest: hand it to Python.
pub unsafe fn trap(f: &mut Frame, cr2: u64) {
    let c = CURRENT;
    *c.add(ERR) = f.err;
    *c.add(CR2) = cr2;
    let v = f.vector;
    leave(f, c, v);
}

/// After an ordinary interrupt: back to the guest, unless it is being killed.
pub unsafe fn resume(f: &mut Frame) {
    let c = CURRENT;
    if core::ptr::read_volatile(c.add(KILL)) != 0 {
        leave(f, c, KILLED);
    } else {
        load_state(c);
    }
}
