# _gfx: fast pixel operations for pygame (Python memoryview/viper + _kernel SIMD primitives).
import _kernel
import micropython
from kernel import arch
import struct
from array import array

_cross = array("I", [0] * 1024)
_POLY_BIAS = 0x10000000


def _check(buf, w, h):
    if w < 0 or h < 0 or w * h * 4 > len(buf):
        raise ValueError("buffer too small for surface")


def fill(buf, w, h, x, y, rw, rh, c):
    _check(buf, w, h)
    x1 = x + rw
    if x1 > w:
        x1 = w
    y1 = y + rh
    if y1 > h:
        y1 = h
    if x < 0:
        x = 0
    if y < 0:
        y = 0
    cw = x1 - x
    ch = y1 - y
    if cw <= 0 or ch <= 0:
        return
    if cw == w:
        _kernel.gfx_fill(buf, y * w, cw * ch, c)
    else:
        for row in range(y, y + ch):
            _kernel.gfx_fill(buf, row * w + x, cw, c)


def present(fb, pitch, src, sw, sh, x, y, rw, rh):
    _check(src, sw, sh)
    if x < 0:
        rw += x
        x = 0
    if y < 0:
        rh += y
        y = 0
    if x + rw > sw:
        rw = sw - x
    if y + rh > sh:
        rh = sh - y
    if rw <= 0 or rh <= 0 or (y + rh - 1) * pitch + (x + rw) * 4 > len(fb):
        return
    f_mv = memoryview(fb)
    s_mv = memoryview(src)
    spitch = sw * 4
    if x == 0 and rw == sw and pitch == spitch:
        a = y * pitch
        b = (y + rh) * pitch
        f_mv[a:b] = s_mv[a:b]
    else:
        rb = rw * 4
        xb = x * 4
        for j in range(y, y + rh):
            doff = j * pitch + xb
            soff = j * spitch + xb
            f_mv[doff:doff + rb] = s_mv[soff:soff + rb]


def blit(dbuf, dw, dh, dx, dy, sbuf, sw, sh, sx, sy, cw, ch, flags, key, alpha):
    _check(dbuf, dw, dh)
    _check(sbuf, sw, sh)
    flags &= 7                  # DST_ALPHA is only understood by the kernel
    key &= 0xFFFFFF
    alpha &= 0xFF
    if sx < 0:
        cw += sx
        dx -= sx
        sx = 0
    if sy < 0:
        ch += sy
        dy -= sy
        sy = 0
    if sx + cw > sw:
        cw = sw - sx
    if sy + ch > sh:
        ch = sh - sy
    if dx < 0:
        cw += dx
        sx -= dx
        dx = 0
    if dy < 0:
        ch += dy
        sy -= dy
        dy = 0
    if dx + cw > dw:
        cw = dw - dx
    if dy + ch > dh:
        ch = dh - dy
    if cw <= 0 or ch <= 0:
        return
    if flags == 0:
        dmv = memoryview(dbuf)
        smv = memoryview(sbuf)
        if cw == dw and cw == sw:
            do = dy * dw * 4
            so = sy * sw * 4
            n = cw * ch * 4
            dmv[do:do + n] = smv[so:so + n]
        else:
            rb = cw * 4
            dpitch = dw * 4
            spitch = sw * 4
            dxb = dx * 4
            sxb = sx * 4
            for j in range(ch):
                do = (dy + j) * dpitch + dxb
                so = (sy + j) * spitch + sxb
                dmv[do:do + rb] = smv[so:so + rb]
    else:
        _kernel.gfx_blend(dbuf, dw, dx, dy, sbuf, sw, sx, sy, cw, ch, flags, key, alpha)


@arch.pixels("wiiiiiiii")
@micropython.viper
def _line(dp: ptr32, w: int, h: int, x0: int, y0: int, x1: int, y1: int, c: int, width: int):
    adx = x1 - x0
    if adx < 0:
        adx = -adx
    ady = y1 - y0
    if ady < 0:
        ady = -ady
    steep = ady > adx
    if width < 1:
        width = 1
    half = (width - 1) >> 1
    for k in range(width):
        off = k - half
        if steep:
            px0 = x0 + off
            py0 = y0
            px1 = x1 + off
            py1 = y1
        else:
            px0 = x0
            py0 = y0 + off
            px1 = x1
            py1 = y1 + off
        dx = px1 - px0
        if dx < 0:
            dx = -dx
            sx = -1
        else:
            sx = 1
        dy = py1 - py0
        if dy < 0:
            dy = -dy
            sy = -1
        else:
            sy = 1
        dy = -dy
        err = dx + dy
        for _ in range(100000):
            if 0 <= px0 < w and 0 <= py0 < h:
                dp[py0 * w + px0] = c
            if px0 == px1 and py0 == py1:
                break
            e2 = err << 1
            if e2 >= dy:
                err += dy
                px0 += sx
            if e2 <= dx:
                err += dx
                py0 += sy


def line(buf, w, h, x0, y0, x1, y1, c, width=1):
    _check(buf, w, h)
    _line(buf, w, h, x0, y0, x1, y1, c, width)


@arch.pixels("wiiiiiiii")
@micropython.viper
def _ellipse(dp: ptr32, w: int, h: int, bx: int, by: int, ew: int, eh: int, c: int, width: int):
    eh2 = eh * eh
    iew = ew - (width << 1)
    ieh = eh - (width << 1)
    ieh2 = ieh * ieh
    cx_fp = (bx << 10) + (ew << 9)
    eh_d2 = eh << 1
    ieh_d2 = ieh << 1
    half_h = (eh + 1) >> 1
    for j in range(half_h):
        y0 = by + j
        y1 = by + eh - 1 - j
        in0 = 0 <= y0 < h
        in1 = y1 != y0 and 0 <= y1 < h
        if not in0 and not in1:
            continue
        dy2 = (j << 1) + 1 - eh
        d2 = eh2 - dy2 * dy2
        if d2 <= 0:
            res = 0
        else:
            n = d2 << 20
            res = eh << 10
            while True:
                nxt = (res + n // res) >> 1
                if nxt >= res:
                    break
                res = nxt
        hw_fp = (ew * res) // eh_d2
        l = (cx_fp - hw_fp + 512) >> 10
        r = (cx_fp + hw_fp - 512) >> 10
        if r < l:
            continue
        if width <= 0 or iew <= 0 or ieh <= 0 or dy2 * dy2 >= ieh2:
            if l < 0:
                l = 0
            if r >= w:
                r = w - 1
            lim = r - 2
            if in0:
                ro = y0 * w
                x = l
                while x < lim:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r:
                    dp[ro + x] = c
                    x += 1
            if in1:
                ro = y1 * w
                x = l
                while x < lim:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r:
                    dp[ro + x] = c
                    x += 1
        else:
            id2 = ieh2 - dy2 * dy2
            if id2 <= 0:
                ires = 0
            else:
                in_ = id2 << 20
                ires = ieh << 10
                while True:
                    inxt = (ires + in_ // ires) >> 1
                    if inxt >= ires:
                        break
                    ires = inxt
            ihw_fp = (iew * ires) // ieh_d2
            il = (cx_fp - ihw_fp + 512) >> 10
            ir = (cx_fp + ihw_fp - 512) >> 10
            l0 = l if l >= 0 else 0
            r0 = (il - 1) if (il - 1) < w else (w - 1)
            l1 = (ir + 1) if (ir + 1) >= 0 else 0
            r1 = r if r < w else (w - 1)
            lim0 = r0 - 2
            lim1 = r1 - 2
            if in0:
                ro = y0 * w
                x = l0
                while x < lim0:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r0:
                    dp[ro + x] = c
                    x += 1
                x = l1
                while x < lim1:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r1:
                    dp[ro + x] = c
                    x += 1
            if in1:
                ro = y1 * w
                x = l0
                while x < lim0:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r0:
                    dp[ro + x] = c
                    x += 1
                x = l1
                while x < lim1:
                    dp[ro + x] = c; dp[ro + x + 1] = c; dp[ro + x + 2] = c; dp[ro + x + 3] = c
                    x += 4
                while x <= r1:
                    dp[ro + x] = c
                    x += 1


def ellipse(buf, w, h, bx, by, ew, eh, c, width):
    _check(buf, w, h)
    if ew <= 0 or eh <= 0:
        return
    _ellipse(buf, w, h, bx, by, ew, eh, c, width)


@arch.pixels("wiiwwiiiiw")
@micropython.viper
def _polygon(dp: ptr32, w: int, h: int, xs: ptr32, ys: ptr32, count: int,
             ymin: int, ymax: int, c: int, cross: ptr32):
    y0_b = ymin if ymin >= 0 else 0
    y1_b = ymax if ymax < h else (h - 1)
    bias = 0x10000000
    for y in range(y0_b, y1_b + 1):
        yb = y + bias
        k = 0
        for p in range(count):
            q = p + 1
            if q == count:
                q = 0
            yp = int(ys[p])
            yq = int(ys[q])
            if yp == yq:
                continue
            if (yb >= yp and yb < yq) or (yb >= yq and yb < yp):
                xp = int(xs[p])
                xq = int(xs[q])
                cross[k] = xp + (yb - yp) * (xq - xp) // (yq - yp)
                k += 1
        # insertion sort
        for i in range(1, k):
            v = int(cross[i])
            j = i - 1
            while j >= 0 and int(cross[j]) > v:
                cross[j + 1] = cross[j]
                j -= 1
            cross[j + 1] = v
        row_off = y * w
        for i in range(0, k - 1, 2):
            l = int(cross[i]) - bias
            r = int(cross[i + 1]) - bias
            if l > r:
                t = l
                l = r
                r = t
            if l < 0:
                l = 0
            if r >= w:
                r = w - 1
            for x in range(l, r + 1):
                dp[row_off + x] = c


def polygon(buf, w, h, pts, c):
    _check(buf, w, h)
    count = len(pts)
    if count < 3 or count > 1024:
        return
    xs = array("I", [0] * count)
    ys = array("I", [0] * count)
    ymin = 0x7FFFFFFF
    ymax = -0x80000000
    for k, pt in enumerate(pts):
        if len(pt) != 2:
            raise ValueError("points must be (x, y) pairs")
        x, y = int(pt[0]), int(pt[1])
        xs[k] = x + _POLY_BIAS
        ys[k] = y + _POLY_BIAS
        if y < ymin:
            ymin = y
        if y > ymax:
            ymax = y
    _polygon(buf, w, h, xs, ys, count, ymin, ymax, c, _cross)


def scale(sbuf, sw, sh, dbuf, dw, dh):
    _check(sbuf, sw, sh)
    _check(dbuf, dw, dh)
    _kernel.gfx_scale(sbuf, sw, sh, dbuf, dw, dh)


@arch.pixels("wwiii")
@micropython.viper
def _flip_x(sp: ptr32, dp: ptr32, w: int, h: int, fy: int):
    for y in range(h):
        sy = (h - 1 - y) if fy != 0 else y
        s_row = sy * w
        d_row = y * w
        for x in range(w):
            dp[d_row + x] = sp[s_row + (w - 1 - x)]


def flip(sbuf, w, h, dbuf, fx, fy):
    _check(sbuf, w, h)
    _check(dbuf, w, h)
    if fx:
        _flip_x(sbuf, dbuf, w, h, 1 if fy else 0)
    elif fy:
        smv = memoryview(sbuf)
        dmv = memoryview(dbuf)
        pitch = w * 4
        for y in range(h):
            so = (h - 1 - y) * pitch
            do = y * pitch
            dmv[do:do + pitch] = smv[so:so + pitch]
    else:
        memoryview(dbuf)[:w * h * 4] = memoryview(sbuf)[:w * h * 4]


def rotate(sbuf, sw, sh, dbuf, dw, dh, ca, sa, fillc):
    _check(sbuf, sw, sh)
    _check(dbuf, dw, dh)
    _kernel.gfx_rotate(sbuf, sw, sh, dbuf, dw, dh, ca, sa, fillc)


@arch.pixels("wiiiibbiiiii")
@micropython.viper
def _text(dp: ptr32, w: int, h: int, x0: int, y0: int,
          font: ptr8, chars: ptr8, nchars: int, fg: int, sx: int, sy: int, bg: int):
    for k in range(nchars):
        ch = int(chars[k])
        g = ch * 16
        cx = x0 + k * 8 * sx
        for r in range(16 * sy):
            py_ = y0 + r
            if py_ < 0 or py_ >= h:
                continue
            bits = int(font[g + r // sy])
            row_off = py_ * w
            for c in range(8 * sx):
                px = cx + c
                if px < 0 or px >= w:
                    continue
                if (bits & (0x80 >> (c // sx))) != 0:
                    dp[row_off + px] = fg
                elif bg >= 0:
                    dp[row_off + px] = bg


def text(buf, w, h, x0, y0, font, chars, fg, sx, sy, bg):
    _check(buf, w, h)
    if len(font) < 256 * 16:
        raise ValueError("font must be 4096 bytes")
    _text(buf, w, h, x0, y0, font, chars, len(chars), fg, sx, sy, bg)


def get_at(buf, w, h, x, y):
    _check(buf, w, h)
    if x < 0 or x >= w or y < 0 or y >= h:
        raise IndexError("pixel index out of range")
    return struct.unpack_from("<I", buf, (y * w + x) * 4)[0]


def set_at(buf, w, h, x, y, c):
    _check(buf, w, h)
    if 0 <= x < w and 0 <= y < h:
        struct.pack_into("<I", buf, (y * w + x) * 4, c & 0xFFFFFFFF)


# -- box blur and smooth scaling in pure Python (old kernels: updates carry no kernel) --
@micropython.viper
def _box(sp: ptr8, dp: ptr8, start: int, step: int, n: int, r: int):
    # one line of n pixels, `step` bytes apart: average of 2r+1 around each
    k = 2 * r + 1
    for c in range(4):
        base = start + c
        total = int(sp[base]) * (r + 1)
        for i in range(1, r + 1):
            total += int(sp[base + (i if i < n else n - 1) * step])
        for i in range(n):
            dp[base + i * step] = total // k
            a = i + r + 1
            b = i - r
            total += int(sp[base + (a if a < n else n - 1) * step]) - int(sp[base + (b if b > 0 else 0) * step])


def py_blur(buf, w, h, x, y, rw, rh, radius, passes):
    """Box blur, in place, of the part (x, y, rw, rh) of a surface; 3 passes look
    Gaussian. Outside the part counts as its edge pixels; alpha is averaged too."""
    _check(buf, w, h)
    x1, y1 = min(w, x + rw), min(h, y + rh)
    x, y = max(0, x), max(0, y)
    if x1 <= x or y1 <= y or radius <= 0:
        return
    radius = min(radius, 254)
    tmp = bytearray(buf)
    for _ in range(max(1, min(passes, 8))):
        for j in range(y, y1):
            _box(buf, tmp, (j * w + x) * 4, 4, x1 - x, radius)
        for i in range(x, x1):
            _box(tmp, buf, (y * w + i) * 4, w * 4, y1 - y, radius)


blur = py_blur


def smooth(sbuf, sw, sh, dbuf, dw, dh, flags=0):
    scale(sbuf, sw, sh, dbuf, dw, dh)


# -- the kernel's versions (rust/gfx.rs), where this kernel has them --
KERNEL = hasattr(_kernel, "gfx_rect")
DST_ALPHA = 8
round_rect = glyphs = None
if KERNEL:
    fill = _kernel.gfx_rect             # same arguments, clipped in Rust
    present = _kernel.gfx_present
    blit = _kernel.gfx_blit
    blur = _kernel.gfx_blur
    smooth = _kernel.gfx_smooth
    round_rect = _kernel.gfx_round      # (buf,w,h, x,y,rw,rh, rx*2,ry*2, width, colour, flags)
    glyphs = _kernel.gfx_glyphs         # (buf,w,h, x,y, atlas, atlas_w, list, rgb) -> next x

    def line(buf, w, h, x0, y0, x1, y1, c, width=1, flags=0):
        _kernel.gfx_line(buf, w, h, x0, y0, x1, y1, c, width, flags)
