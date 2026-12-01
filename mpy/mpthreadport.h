// Thread port for PyKernel: mutexes are spin-and-yield locks on top of the
// Rust scheduler (rust/sched.rs).
typedef struct _mp_thread_mutex_t {
    volatile int locked;
    volatile int waiters;
} mp_thread_mutex_t;

extern struct _mp_state_thread_t *mpk_tls;
static inline struct _mp_state_thread_t *_mpk_tls_get(void) {
    return mpk_tls;
}
#define mp_thread_get_state() _mpk_tls_get()
