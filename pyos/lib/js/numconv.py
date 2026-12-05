# Numbers <-> decimal text, exactly as JavaScript wants them, with integer arithmetic.
#
# MicroPython's own float() and float formatting are not correctly rounded
# (float("2.3333333333333335") gives 2.333333333333333), so the engine does not use them for
# JavaScript numbers:
#
#   parse(text)          decimal text ("12.5e-3", no sign) -> the nearest double (ties to even)
#   shortest(v)          v > 0, finite -> (digits, n): the fewest digits that read back as v,
#                        v ~= 0.digits * 10**n (ECMAScript Number::toString)
#   scaled(v, f)         v >= 0 -> the integer nearest to v * 10**f (ties up: toFixed, toPrecision)
#   decompose(v)         v > 0 -> (m, e) with v == m * 2**e exactly
#
# A double is built from its bits (struct), never from a float operation that could round twice;
# the common cases (up to 15 digits, small exponents) take one exact float operation.
import struct

_P10 = [float(10 ** k) for k in range(23)]          # exact doubles
_HIDDEN = 1 << 52
_LOG10_2 = 0.30102999566398114
INF = float("inf")


def _bitlen_bin(x):
    return len(bin(x)) - 2


try:
    _bitlen = int.bit_length                        # CPython
except AttributeError:
    _bitlen = _bitlen_bin                           # MicroPython's int has no bit_length


def _from_bits(b):
    return struct.unpack("<d", struct.pack("<Q", b))[0]


def decompose(v):
    b = struct.unpack("<Q", struct.pack("<d", v))[0]
    e = (b >> 52) & 0x7FF
    f = b & (_HIDDEN - 1)
    if e:
        return f | _HIDDEN, e - 1075
    return f, -1074


def _make(m, e2, sticky):
    """The double nearest to (m + a bit if sticky) * 2**e2, m > 0 (ties to even)."""
    nb = _bitlen(m)
    top = nb + e2 - 1                   # the exponent of the leading bit
    if top > 1023:
        return INF
    low = top - 52                      # the weight of the last mantissa bit
    if low < -1074:
        low = -1074                     # subnormal
    sh = low - e2
    if sh > 0:
        q = m >> sh
        rem = m & ((1 << sh) - 1)
        half = 1 << (sh - 1)
        if rem > half or (rem == half and (sticky or (q & 1))):
            q += 1
            if q == 1 << 53:
                q >>= 1
                low += 1
                if low > 971:
                    return INF
    else:
        q = m << -sh
    if q == 0:
        return 0.0
    return _from_bits(((low + 1074) << 52) + q)


def from_int(n):
    """An integer -> the nearest double."""
    if n < 0:
        return -from_int(-n)
    if n < 9007199254740992:
        return float(n)
    return _make(n, 0, False)


def parse(text):
    """Unsigned decimal text: digits, an optional point and digits, an optional exponent."""
    k = text.find("e")
    if k < 0:
        k = text.find("E")
    if k >= 0:
        ex = int(text[k + 1:])
        text = text[:k]
    else:
        ex = 0
    p = text.find(".")
    if p >= 0:
        frac = text[p + 1:]
        digits = text[:p] + frac
        ex -= len(frac)
    else:
        digits = text
    digits = digits.lstrip("0")
    if not digits:
        return 0.0
    n = len(digits)
    if n > 1 and digits[-1] == "0":
        t = digits.rstrip("0")
        ex += n - len(t)
        digits = t
        n = len(t)
    if n <= 15 and -22 <= ex <= 22:
        x = float(int(digits))
        if ex >= 0:
            return x * _P10[ex]
        return x / _P10[-ex]
    if n + ex > 310:
        return INF
    if n + ex < -324:
        return 0.0
    if n > 800:                          # far past what can matter: keep 800 digits, the rest is sticky
        sticky_digits = digits[800:].strip("0") != ""
        ex += n - 800
        digits = digits[:800]
        if sticky_digits:
            digits += "1"
            ex -= 1
    m = int(digits)
    if ex >= 0:
        return _make(m * 10 ** ex, 0, False)
    d = 10 ** -ex
    s = _bitlen(d) - _bitlen(m) + 55
    if s < 0:
        s = 0
    q, r = divmod(m << s, d)
    return _make(q, -s, r != 0)


def shortest(v):
    """v > 0 and finite -> (digits, n): the shortest digits that read back as v, v ~ 0.digits * 10**n."""
    f, e = decompose(v)
    even = not (f & 1)
    if e >= 0:
        be = 1 << e
        if f != _HIDDEN:
            r, s, mp, mm = f * be * 2, 2, be, be
        else:
            r, s, mp, mm = f * be * 4, 4, be * 2, be
    else:
        if e == -1074 or f != _HIDDEN:
            r, s, mp, mm = f * 2, 1 << (1 - e), 1, 1
        else:
            r, s, mp, mm = f * 4, 1 << (2 - e), 2, 1
    k = int((_bitlen(f) + e - 1) * _LOG10_2 + 1 - 1e-10)
    if k >= 0:
        s *= 10 ** k
    else:
        t = 10 ** -k
        r *= t
        mp *= t
        mm *= t
    # fix the estimate: r + mp must stay below s (at or below for an even mantissa)
    while (r + mp >= s) if even else (r + mp > s):
        s *= 10
        k += 1
    while ((r + mp) * 10 < s) if even else ((r + mp) * 10 <= s):
        r *= 10
        mp *= 10
        mm *= 10
        k -= 1
    out = []
    while True:
        r *= 10
        mp *= 10
        mm *= 10
        d, r = divmod(r, s)
        lo = (r <= mm) if even else (r < mm)
        hi = (r + mp >= s) if even else (r + mp > s)
        if lo or hi:
            if hi and (not lo or 2 * r > s or (2 * r == s and d & 1)):
                d += 1
            out.append(d)
            break
        out.append(d)
    return "".join([str(d) for d in out]), k


def scaled(v, f):
    """v >= 0 -> the integer nearest to v * 10**f (a tie goes up)."""
    if v == 0:
        return 0
    m, e = decompose(v)
    num = m
    den = 1
    if f >= 0:
        num *= 10 ** f
    else:
        den = 10 ** -f
    if e >= 0:
        num <<= e
    else:
        den <<= -e
    q, r = divmod(num, den)
    if 2 * r >= den:
        q += 1
    return q


def digits_at(v, p):
    """v > 0 -> (digits, e): p significant digits of v (a tie goes up), v ~ d.ddd * 10**e."""
    m, e2 = decompose(v)
    e = int((_bitlen(m) + e2 - 1) * _LOG10_2)
    while True:
        n = scaled(v, p - 1 - e)
        if n >= 10 ** p:
            e += 1
        elif n < 10 ** (p - 1):
            e -= 1
        else:
            return str(n), e


def decimal(s):
    """A whole string as a JavaScript decimal literal ([+-] digits [. digits] [e [+-] digits]):
    the number (an int when exact and safe, -0.0 for minus zero), or None when it is not one."""
    n = len(s)
    i = 0
    neg = False
    if n and s[0] in "+-":
        neg = s[0] == "-"
        i = 1
    j = i
    while j < n and "0" <= s[j] <= "9":
        j += 1
    nd = j - i
    simple = True
    if j < n and s[j] == ".":
        simple = False
        j += 1
        k = j
        while j < n and "0" <= s[j] <= "9":
            j += 1
        nd += j - k
    if nd == 0:
        return None
    if j < n and s[j] in "eE":
        simple = False
        j += 1
        if j < n and s[j] in "+-":
            j += 1
        k = j
        while j < n and "0" <= s[j] <= "9":
            j += 1
        if j == k:
            return None
    if j != n:
        return None
    if simple:
        v = int(s[i:])
        if v <= 9007199254740991:
            if v == 0 and neg:
                return -0.0
            return -v if neg else v
        v = from_int(v)
    else:
        v = parse(s[i:])
        if v == 0:
            return -0.0 if neg else 0
        if v < 9007199254740992.0 and v == int(v):
            v = int(v)
    return -v if neg else v
