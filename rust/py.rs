//! Minimal bindings to the MicroPython VM (no C glue needed).
#![allow(dead_code)]

pub type Obj = usize;
pub type Qstr = usize;

#[repr(C)]
pub struct BufInfo {
    pub buf: *mut u8,
    pub len: usize,
    pub typecode: i32,
}

extern "C" {
    static mp_type_fun_builtin_var: u8;
    static mp_type_fun_builtin_0: u8;
    static mp_type_fun_builtin_1: u8;
    static mp_type_fun_builtin_2: u8;
    static mp_type_fun_builtin_3: u8;
    static mp_type_OSError: u8;

    fn qstr_from_strn(s: *const u8, len: usize) -> Qstr;
    fn mp_obj_new_module(name: Qstr) -> Obj;
    fn mp_store_attr(base: Obj, attr: Qstr, val: Obj);
    fn mp_get_buffer(o: Obj, info: *mut BufInfo, flags: usize) -> bool;
    fn mp_obj_get_int_truncated(o: Obj) -> isize;
    fn mp_obj_new_int_from_ll(v: i64) -> Obj;
    fn mp_obj_new_int_from_ull(v: u64) -> Obj;
    fn mp_obj_new_bytes(data: *const u8, len: usize) -> Obj;
    fn mp_obj_is_true(o: Obj) -> bool;
    fn vstr_init_len(v: *mut Vstr, len: usize);
    fn vstr_clear(v: *mut Vstr);
    fn mp_obj_new_bytes_from_vstr(v: *mut Vstr) -> Obj;
    fn mp_raise_ValueError(msg: *const u8) -> !;
    fn mp_raise_TypeError(msg: *const u8) -> !;
    fn mp_raise_msg(ty: *const u8, msg: *const u8) -> !;
    fn mp_obj_get_array(o: Obj, len: *mut usize, items: *mut *const Obj);
    fn mp_sched_lock();
    fn mp_sched_unlock();
}

pub type VarFn = unsafe extern "C" fn(usize, *const Obj) -> Obj;
pub type Fn0 = unsafe extern "C" fn() -> Obj;
pub type Fn1 = unsafe extern "C" fn(Obj) -> Obj;
pub type Fn2 = unsafe extern "C" fn(Obj, Obj) -> Obj;
pub type Fn3 = unsafe extern "C" fn(Obj, Obj, Obj) -> Obj;

#[repr(C)]
pub struct FunVar {
    ty: *const u8,
    sig: usize,
    fun: VarFn,
}
unsafe impl Sync for FunVar {}

#[repr(C)]
pub struct FunFixed<F> {
    ty: *const u8,
    fun: F,
}
unsafe impl<F> Sync for FunFixed<F> {}

pub struct Fun;
impl Fun {
    pub const fn var(min: u32, max: u32, f: VarFn) -> FunVar {
        FunVar { ty: core::ptr::addr_of!(mp_type_fun_builtin_var), sig: ((min << 17) | (max << 1)) as usize, fun: f }
    }
    pub const fn f0(f: Fn0) -> FunFixed<Fn0> { FunFixed { ty: core::ptr::addr_of!(mp_type_fun_builtin_0), fun: f } }
    pub const fn f1(f: Fn1) -> FunFixed<Fn1> { FunFixed { ty: core::ptr::addr_of!(mp_type_fun_builtin_1), fun: f } }
    pub const fn f2(f: Fn2) -> FunFixed<Fn2> { FunFixed { ty: core::ptr::addr_of!(mp_type_fun_builtin_2), fun: f } }
    pub const fn f3(f: Fn3) -> FunFixed<Fn3> { FunFixed { ty: core::ptr::addr_of!(mp_type_fun_builtin_3), fun: f } }
}

#[macro_export]
macro_rules! py_entry {
    (f0($f:path)) => {{ static F: $crate::py::FunFixed<$crate::py::Fn0> = $crate::py::Fun::f0($f); $crate::py::fun(&F) }};
    (f1($f:path)) => {{ static F: $crate::py::FunFixed<$crate::py::Fn1> = $crate::py::Fun::f1($f); $crate::py::fun(&F) }};
    (f2($f:path)) => {{ static F: $crate::py::FunFixed<$crate::py::Fn2> = $crate::py::Fun::f2($f); $crate::py::fun(&F) }};
    (f3($f:path)) => {{ static F: $crate::py::FunFixed<$crate::py::Fn3> = $crate::py::Fun::f3($f); $crate::py::fun(&F) }};
    (var($min:expr, $max:expr, $f:path)) => {{ static F: $crate::py::FunVar = $crate::py::Fun::var($min, $max, $f); $crate::py::fun(&F) }};
    (obj($e:expr)) => { $e };
}

#[macro_export]
macro_rules! py_mod {
    ($name:expr, $(($k:expr, $kind:ident($($arg:tt)+))),* $(,)?) => {{
        let m = $crate::py::module($name);
        $( $crate::py::set(m, $k, $crate::py_entry!($kind($($arg)+))); )*
        m
    }};
}

#[inline(always)]
pub fn fun<T>(f: &'static T) -> Obj { f as *const T as Obj }

#[inline(always)]
pub fn qstr(name: &str) -> Qstr { unsafe { qstr_from_strn(name.as_ptr(), name.len()) } }

pub fn module(name: &str) -> Obj { unsafe { mp_obj_new_module(qstr(name)) } }
pub fn set(obj: Obj, name: &str, value: Obj) { unsafe { mp_store_attr(obj, qstr(name), value) } }

// Immediate objects (object representation A): MP_OBJ_NEW_IMMEDIATE_OBJ(n) = n << 3 | 6
pub const NONE: Obj = 6;
pub const FALSE: Obj = (1 << 3) | 6;
pub const TRUE: Obj = (3 << 3) | 6;

#[inline(always)]
pub fn boolean(b: bool) -> Obj { if b { TRUE } else { FALSE } }
#[inline(always)]
pub fn truthy(o: Obj) -> bool { unsafe { mp_obj_is_true(o) } }
#[inline(always)]
pub fn int(o: Obj) -> isize {
    if o & 1 == 1 { (o as isize) >> 1 } else { unsafe { mp_obj_get_int_truncated(o) } }
}
#[inline(always)]
pub fn new_int(v: i64) -> Obj {
    if (-(1i64 << 61)..(1i64 << 61)).contains(&v) { ((v << 1) | 1) as Obj } else { unsafe { mp_obj_new_int_from_ll(v) } }
}
#[inline(always)]
pub fn new_uint(v: u64) -> Obj {
    if v < (1u64 << 61) { ((v << 1) | 1) as Obj } else { unsafe { mp_obj_new_int_from_ull(v) } }
}

#[repr(C)]
pub struct Vstr { alloc: usize, len: usize, buf: *mut u8, fixed_buf: bool }

pub fn new_bytes_with(len: usize, fill: impl FnOnce(&mut [u8])) -> Obj {
    unsafe {
        let mut v = Vstr { alloc: 0, len: 0, buf: core::ptr::null_mut(), fixed_buf: false };
        vstr_init_len(&mut v, len);
        fill(core::slice::from_raw_parts_mut(v.buf, len));
        mp_obj_new_bytes_from_vstr(&mut v)
    }
}

pub fn new_bytes_or_none(len: usize, fill: impl FnOnce(&mut [u8]) -> bool) -> Obj {
    unsafe {
        let mut v = Vstr { alloc: 0, len: 0, buf: core::ptr::null_mut(), fixed_buf: false };
        vstr_init_len(&mut v, len);
        if !fill(core::slice::from_raw_parts_mut(v.buf, len)) {
            vstr_clear(&mut v);
            return NONE;
        }
        mp_obj_new_bytes_from_vstr(&mut v)
    }
}

#[inline(always)]
pub fn bytes<'a>(o: Obj) -> &'a [u8] {
    let (p, n) = buffer(o);
    if n == 0 { &[] } else { unsafe { core::slice::from_raw_parts(p, n) } }
}
#[inline(always)]
pub fn new_bytes(data: &[u8]) -> Obj { unsafe { mp_obj_new_bytes(data.as_ptr(), data.len()) } }

#[inline(always)]
pub fn buffer(o: Obj) -> (*mut u8, usize) {
    let mut info = BufInfo { buf: core::ptr::null_mut(), len: 0, typecode: 0 };
    unsafe { mp_get_buffer(o, &mut info, 1 | 4) };
    (info.buf, info.len)
}

pub fn value_error(msg: &'static [u8]) -> ! { unsafe { mp_raise_ValueError(msg.as_ptr()) } }
pub fn type_error(msg: &'static [u8]) -> ! { unsafe { mp_raise_TypeError(msg.as_ptr()) } }
pub fn os_error(msg: &'static [u8]) -> ! { unsafe { mp_raise_msg(core::ptr::addr_of!(mp_type_OSError), msg.as_ptr()) } }

pub fn items<'a>(o: Obj) -> &'a [Obj] {
    let (mut n, mut p) = (0usize, core::ptr::null::<Obj>());
    unsafe {
        mp_obj_get_array(o, &mut n, &mut p);
        if n == 0 { &[] } else { core::slice::from_raw_parts(p, n) }
    }
}

pub fn items_mut<'a>(o: Obj) -> &'a mut [Obj] {
    let s = items(o);
    unsafe { core::slice::from_raw_parts_mut(s.as_ptr() as *mut Obj, s.len()) }
}

pub fn sched_lock() { unsafe { mp_sched_lock() } }
pub fn sched_unlock() { unsafe { mp_sched_unlock() } }

#[inline(always)]
pub fn args<'a>(n: usize, a: *const Obj) -> &'a [Obj] { unsafe { core::slice::from_raw_parts(a, n) } }
