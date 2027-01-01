//! O(1) bitmask round-robin thread scheduler.
use crate::cpu;
use core::arch::{asm, global_asm};

pub const MAX_THREADS: usize = 32;

#[derive(Clone, Copy)]
struct Thread {
    sp: u64,
    top: u64,
    tls: u64,
    ticks: u64,
    switches: u64,
    #[cfg_attr(not(target_arch = "x86_64"), allow(dead_code))]
    guest: u64,
}

const EMPTY: Thread = Thread { sp: 0, top: 0, tls: 0, ticks: 0, switches: 0, guest: 0 };
static mut THREADS: [Thread; MAX_THREADS] = [EMPTY; MAX_THREADS];
static mut CURRENT: usize = 0;
static mut LIVE_MASK: u32 = 1;
static mut RUNNABLE_MASK: u32 = 1;
static mut WAITING_MASK: u32 = 0;
#[no_mangle]
pub static mut mpk_threads_active: u8 = 0;
static mut PREEMPT_VECTOR: u32 = u32::MAX;
static mut SLICE: u32 = 0;
static mut SLICE_LEFT: u32 = 0;

extern "C" {
    static mut mpk_tls: u64;
    fn rk_switch_stacks(save_sp: *mut u64, load_sp: u64);
    fn thread_trampoline();
}

#[cfg(target_arch = "x86_64")]
global_asm!(
    r#"
.section .text.sched, "ax"
.code64
.global rk_switch_stacks
rk_switch_stacks:
    pushq %rbp
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    pushq %r15
    movq %rsp, (%rdi)
    movq %rsi, %rsp
    popq %r15
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    popq %rbp
    ret

.global thread_trampoline
thread_trampoline:
    sti
    movq %r12, %rdi
    callq *%r13
    call rk_thread_exit
    ud2
"#,
    options(att_syntax)
);

#[cfg(target_arch = "aarch64")]
global_asm!(
    r#"
.section .text.sched, "ax"
.global rk_switch_stacks
rk_switch_stacks:
    sub sp, sp, #160
    stp x19, x20, [sp, #0]
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    stp x29, x30, [sp, #80]
    stp d8, d9, [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    mov x2, sp
    str x2, [x0]
    mov sp, x1
    ldp x19, x20, [sp, #0]
    ldp x21, x22, [sp, #16]
    ldp x23, x24, [sp, #32]
    ldp x25, x26, [sp, #48]
    ldp x27, x28, [sp, #64]
    ldp x29, x30, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    add sp, sp, #160
    ret

.global thread_trampoline
thread_trampoline:
    msr daifclr, #2
    mov x0, x20
    blr x19
    bl rk_thread_exit
    brk #0
"#
);

#[inline(always)]
unsafe fn table() -> &'static mut [Thread; MAX_THREADS] { &mut *core::ptr::addr_of_mut!(THREADS) }

#[inline(always)]
unsafe fn pick_next() -> Option<usize> {
    let m = RUNNABLE_MASK & !(1u32 << CURRENT);
    if m == 0 {
        return None;
    }
    let rot = m.rotate_right(((CURRENT as u32) + 1) & 31);
    Some((CURRENT + 1 + rot.trailing_zeros() as usize) & 31)
}

unsafe fn switch_to(next: usize) {
    let t = table();
    let cur = CURRENT;
    if next == cur {
        return;
    }
    t[cur].tls = mpk_tls;
    mpk_tls = t[next].tls;
    t[next].switches += 1;
    CURRENT = next;
    SLICE_LEFT = SLICE;
    #[cfg(target_arch = "x86_64")]
    crate::guest::on_switch(t[next].guest);
    rk_switch_stacks(&mut t[cur].sp, t[next].sp);
    #[cfg(target_arch = "x86_64")]
    crate::guest::on_switch(t[cur].guest);
}

/// The guest context (guest.rs) the current thread is running, or 0.
#[cfg(target_arch = "x86_64")]
pub unsafe fn set_guest(ctx: u64) { table()[CURRENT].guest = ctx; }

pub unsafe fn reset(main_stack_top: u64) {
    let t = table();
    *t = [EMPTY; MAX_THREADS];
    t[0].top = main_stack_top;
    LIVE_MASK = 1;
    RUNNABLE_MASK = 1;
    WAITING_MASK = 0;
    mpk_threads_active = 0;
    CURRENT = 0;
    PREEMPT_VECTOR = u32::MAX;
    SLICE = 0;
}

#[inline]
pub unsafe fn on_interrupt(vector: u32) {
    if WAITING_MASK != 0 {
        RUNNABLE_MASK |= WAITING_MASK;
        WAITING_MASK = 0;
    }
    if vector != PREEMPT_VECTOR {
        return;
    }
    table()[CURRENT].ticks += 1;
    if SLICE == 0 {
        return;
    }
    SLICE_LEFT = SLICE_LEFT.saturating_sub(1);
    if SLICE_LEFT == 0 {
        match pick_next() {
            Some(next) => switch_to(next),
            None => SLICE_LEFT = SLICE,
        }
    }
}

pub unsafe fn rk_preempt(vector: u32, slice_ticks: u32) {
    let f = cpu::rk_irq_save();
    PREEMPT_VECTOR = vector;
    SLICE = slice_ticks;
    SLICE_LEFT = slice_ticks;
    cpu::rk_irq_restore(f);
}

pub unsafe fn rk_thread_create(entry: u64, arg: u64, stack: u64, size: u64) -> i32 {
    let f = cpu::rk_irq_save();
    let free = !LIVE_MASK;
    if free == 0 {
        cpu::rk_irq_restore(f);
        return -1;
    }
    let i = free.trailing_zeros() as usize;
    let top = (stack + size) & !15;
    #[cfg(target_arch = "x86_64")]
    let frame = {
        let frame = (top - 56) as *mut u64;
        for k in 0..6 { frame.add(k).write(0); }
        frame.add(2).write(entry);
        frame.add(3).write(arg);
        frame.add(6).write(thread_trampoline as *const () as u64);
        frame
    };
    #[cfg(target_arch = "aarch64")]
    let frame = {
        let frame = (top - 160) as *mut u64;
        for k in 0..20 { frame.add(k).write(0); }
        frame.write(entry);
        frame.add(1).write(arg);
        frame.add(11).write(thread_trampoline as *const () as u64);
        frame
    };
    table()[i] = Thread { sp: frame as u64, top, tls: 0, ticks: 0, switches: 0, guest: 0 };
    let bit = 1u32 << i;
    LIVE_MASK |= bit;
    RUNNABLE_MASK |= bit;
    mpk_threads_active = 1;
    cpu::rk_irq_restore(f);
    i as i32
}

#[inline(always)]
pub unsafe fn rk_thread_current() -> u32 { CURRENT as u32 }

pub unsafe fn rk_thread_yield() {
    let f = cpu::rk_irq_save();
    if let Some(next) = pick_next() {
        switch_to(next);
    }
    cpu::rk_irq_restore(f);
}

pub unsafe fn rk_thread_wait(flags: u64) {
    if flags & 0x200 == 0 {
        return;
    }
    let cur = CURRENT;
    let bit = 1u32 << cur;
    RUNNABLE_MASK &= !bit;
    WAITING_MASK |= bit;
    loop {
        if let Some(next) = pick_next() {
            switch_to(next);
            break;
        }
        idle();
        if RUNNABLE_MASK & bit != 0 {
            break;
        }
    }
    WAITING_MASK &= !bit;
    RUNNABLE_MASK |= bit;
    cpu::rk_sti();
}

#[no_mangle]
pub unsafe extern "C" fn rk_thread_exit() -> ! {
    cpu::rk_cli();
    let bit = 1u32 << CURRENT;
    LIVE_MASK &= !bit;
    RUNNABLE_MASK &= !bit;
    WAITING_MASK &= !bit;
    mpk_threads_active = (LIVE_MASK != 1) as u8;
    loop {
        if let Some(next) = pick_next() {
            switch_to(next);
        }
        idle();
    }
}

#[inline(always)]
unsafe fn idle() {
    #[cfg(target_arch = "x86_64")]
    asm!("sti", "hlt", "cli", options(nostack));
    #[cfg(target_arch = "aarch64")]
    asm!("wfi", "msr daifclr, #2", "isb", "msr daifset, #2", options(nostack));
}

pub unsafe fn rk_thread_stack(i: u32, sp: *mut u64, top: *mut u64) -> bool {
    let idx = i as usize;
    if idx >= MAX_THREADS || idx == CURRENT || (LIVE_MASK & (1u32 << idx)) == 0 {
        return false;
    }
    let th = table()[idx];
    *sp = th.sp;
    *top = th.top;
    true
}

pub unsafe fn rk_thread_tls(i: u32) -> u64 {
    let idx = i as usize;
    if idx >= MAX_THREADS || (LIVE_MASK & (1u32 << idx)) == 0 {
        return 0;
    }
    if idx == CURRENT { mpk_tls } else { table()[idx].tls }
}

pub unsafe fn rk_thread_info(i: u32, out: *mut u64) -> bool {
    let idx = i as usize;
    let bit = 1u32 << idx;
    if idx >= MAX_THREADS || (LIVE_MASK & bit) == 0 {
        return false;
    }
    let th = table()[idx];
    *out = if idx == CURRENT { 3 } else if WAITING_MASK & bit != 0 { 2 } else { 1 };
    *out.add(1) = th.ticks;
    *out.add(2) = th.switches;
    true
}
