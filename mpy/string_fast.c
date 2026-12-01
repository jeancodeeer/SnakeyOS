// Fast freestanding string & memory primitives for PyKernel (x86_64 + aarch64).
#include <stdint.h>
#include <stddef.h>

#if defined(__GNUC__) && !defined(__clang__)
#define NO_LOOP_DIST __attribute__((optimize("no-tree-loop-distribute-patterns")))
#else
#define NO_LOOP_DIST
#endif

NO_LOOP_DIST void *memcpy(void *dst, const void *src, size_t n) {
    if (dst == src || n == 0) {
        return dst;
    }
#if defined(__x86_64__)
    void *ret = dst;
    if (n >= 64) {
        size_t q = n >> 3;
        size_t r = n & 7;
        __asm__ volatile(
            "rep movsq\n\t"
            "mov %2, %%rcx\n\t"
            "rep movsb"
            : "+D"(dst), "+S"(src), "+r"(r), "+c"(q)
            :
            : "memory"
        );
        return ret;
    }
    uint8_t *d = dst;
    const uint8_t *s = src;
    while (n >= 8) {
        *(uint64_t *)d = *(const uint64_t *)s;
        d += 8;
        s += 8;
        n -= 8;
    }
    if (n & 4) {
        *(uint32_t *)d = *(const uint32_t *)s;
        d += 4;
        s += 4;
    }
    if (n & 2) {
        *(uint16_t *)d = *(const uint16_t *)s;
        d += 2;
        s += 2;
    }
    if (n & 1) {
        *d = *s;
    }
    return ret;
#else
    uint8_t *d = dst;
    const uint8_t *s = src;
    if (!(((uintptr_t)d | (uintptr_t)s) & 7)) {
        while (n >= 8) {
            *(uint64_t *)d = *(const uint64_t *)s;
            d += 8;
            s += 8;
            n -= 8;
        }
    }
    while (n--) {
        *d++ = *s++;
    }
    return dst;
#endif
}

void *__memcpy_chk(void *dest, const void *src, size_t len, size_t slen) {
    if (len > slen) {
        return NULL;
    }
    return memcpy(dest, src, len);
}

NO_LOOP_DIST void *memmove(void *dest, const void *src, size_t n) {
    if (dest == src || n == 0) {
        return dest;
    }
    if ((uintptr_t)src < (uintptr_t)dest && (uintptr_t)dest < (uintptr_t)src + n) {
        uint8_t *d = (uint8_t *)dest + n;
        const uint8_t *s = (const uint8_t *)src + n;
#if defined(__x86_64__)
        while (n >= 8) {
            d -= 8;
            s -= 8;
            *(uint64_t *)d = *(const uint64_t *)s;
            n -= 8;
        }
#endif
        while (n--) {
            *--d = *--s;
        }
        return dest;
    }
    return memcpy(dest, src, n);
}

NO_LOOP_DIST void *memset(void *s, int c, size_t n) {
#if defined(__x86_64__)
    void *ret = s;
    uint64_t v = (uint8_t)c * 0x0101010101010101ULL;
    if (n >= 64) {
        size_t q = n >> 3;
        size_t r = n & 7;
        __asm__ volatile(
            "rep stosq\n\t"
            "mov %2, %%rcx\n\t"
            "rep stosb"
            : "+D"(s), "+c"(q)
            : "r"(r), "a"(v)
            : "memory"
        );
        return ret;
    }
    uint8_t *p = s;
    while (n >= 8) {
        *(uint64_t *)p = v;
        p += 8;
        n -= 8;
    }
    if (n & 4) {
        *(uint32_t *)p = (uint32_t)v;
        p += 4;
    }
    if (n & 2) {
        *(uint16_t *)p = (uint16_t)v;
        p += 2;
    }
    if (n & 1) {
        *p = (uint8_t)v;
    }
    return ret;
#else
    uint8_t *p = s;
    if (!((uintptr_t)p & 7) && n >= 8) {
        uint64_t v = (uint8_t)c * 0x0101010101010101ULL;
        while (n >= 8) {
            *(uint64_t *)p = v;
            p += 8;
            n -= 8;
        }
    }
    while (n--) {
        *p++ = (uint8_t)c;
    }
    return s;
#endif
}

int memcmp(const void *s1, const void *s2, size_t n) {
    const uint8_t *a = s1;
    const uint8_t *b = s2;
#if defined(__x86_64__)
    while (n >= 8) {
        if (*(const uint64_t *)a != *(const uint64_t *)b) {
            break;
        }
        a += 8;
        b += 8;
        n -= 8;
    }
#endif
    while (n--) {
        if (*a != *b) {
            return *a < *b ? -1 : 1;
        }
        a++;
        b++;
    }
    return 0;
}

void *memchr(const void *s, int c, size_t n) {
    const unsigned char *p = s;
    unsigned char uc = (unsigned char)c;
    while (n--) {
        if (*p == uc) {
            return (void *)p;
        }
        p++;
    }
    return NULL;
}

size_t strlen(const char *str) {
    const char *s = str;
    while (*s) {
        s++;
    }
    return (size_t)(s - str);
}

int strcmp(const char *s1, const char *s2) {
    while (*s1 && *s1 == *s2) {
        s1++;
        s2++;
    }
    return (unsigned char)*s1 - (unsigned char)*s2;
}

int strncmp(const char *s1, const char *s2, size_t n) {
    while (n && *s1 && *s1 == *s2) {
        s1++;
        s2++;
        n--;
    }
    return n ? (unsigned char)*s1 - (unsigned char)*s2 : 0;
}

char *strcpy(char *dest, const char *src) {
    char *d = dest;
    while ((*d++ = *src++) != '\0') {}
    return dest;
}

char *strncpy(char *s1, const char *s2, size_t n) {
    char *dst = s1;
    while (n > 0) {
        n--;
        if ((*dst++ = *s2++) == '\0') {
            memset(dst, '\0', n);
            break;
        }
    }
    return s1;
}

char *stpcpy(char *dest, const char *src) {
    while ((*dest = *src) != '\0') {
        dest++;
        src++;
    }
    return dest;
}

char *strcat(char *dest, const char *src) {
    char *d = dest;
    while (*d) {
        d++;
    }
    while ((*d++ = *src++) != '\0') {}
    return dest;
}

char *strchr(const char *s, int c) {
    char ch = (char)c;
    while (*s != '\0' && *s != ch) {
        s++;
    }
    return *s == ch ? (char *)s : NULL;
}

char *strstr(const char *haystack, const char *needle) {
    if (*needle == '\0') {
        return (char *)haystack;
    }
    size_t nlen = strlen(needle);
    for (; (haystack = strchr(haystack, *needle)) != NULL; haystack++) {
        if (strncmp(haystack, needle, nlen) == 0) {
            return (char *)haystack;
        }
    }
    return NULL;
}

size_t strspn(const char *s, const char *accept) {
    const char *ss = s;
    while (*s && strchr(accept, *s) != NULL) {
        s++;
    }
    return (size_t)(s - ss);
}

size_t strcspn(const char *s, const char *reject) {
    const char *ss = s;
    while (*s && strchr(reject, *s) == NULL) {
        s++;
    }
    return (size_t)(s - ss);
}

double sqrt(double x) {
    double r;
#if defined(__x86_64__)
    __asm__("sqrtsd %1, %0" : "=x"(r) : "x"(x));
#elif defined(__aarch64__)
    __asm__("fsqrt %d0, %d1" : "=w"(r) : "w"(x));
#endif
    return r;
}
