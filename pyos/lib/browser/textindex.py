# The words of a laid out page as one string, to find in it and to select and
# copy it: every character knows which run of text (and where) it is.
from browser import layout


class TextIndex:
    def __init__(self, lay):
        self.items = [it for it in lay.items if it.kind == "text" and it.data] if lay else []
        parts, self.starts, n, last = [], [], 0, None
        for it in self.items:
            if last is not None:
                if it.y >= last.y + last.h + 6:
                    sep = "\n"
                elif it.y >= last.y + last.h - 3 or it.x - (last.x + last.w) > 2:
                    sep = "" if last.data.endswith(" ") or it.data.startswith(" ") else " "
                else:
                    sep = ""
                parts.append(sep)
                n += len(sep)
            self.starts.append(n)
            parts.append(it.data)
            n += len(it.data)
            last = it
        self.text = "".join(parts)
        self.low = self.text.lower()

    def find(self, query, limit=500):
        """[(start, end)] of every match."""
        q, out, i = query.lower(), [], 0
        while q and len(out) < limit:
            i = self.low.find(q, i)
            if i < 0:
                break
            out.append((i, i + len(q)))
            i += len(q)
        return out

    def _width(self, it, n):
        f = (it.extra[0] if it.extra else None) or layout.ui_font()
        return f.size(it.data[:n])[0] if n else 0

    def _first(self, pos):
        """The index of the last run that starts at or before pos."""
        lo, hi = 0, len(self.starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def spans(self, start, end):
        """(item, x0, x1) on the page for the characters start..end."""
        if not self.items or end <= start:
            return
        for k in range(self._first(start), len(self.items)):
            s, it = self.starts[k], self.items[k]
            if s >= end:
                break
            a, b = max(0, start - s), min(len(it.data), end - s)
            if b > a:
                yield it, it.x + self._width(it, a), it.x + min(it.w, self._width(it, b))

    def position(self, x, y):
        """The character nearest to a point of the page."""
        best, dist = None, 1 << 30
        for k, it in enumerate(self.items):
            dy = 0 if it.y <= y < it.y + it.h else min(abs(y - it.y), abs(y - it.y - it.h + 1))
            dx = 0 if it.x <= x < it.x + it.w else min(abs(x - it.x), abs(x - it.x - it.w))
            d = dy * 10000 + dx
            if d < dist:
                best, dist = k, d
                if not d:
                    break
        if best is None:
            return 0
        it, x = self.items[best], x - self.items[best].x
        lo, hi = 0, len(it.data)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if (self._width(it, mid - 1) + self._width(it, mid)) / 2 <= x:
                lo = mid
            else:
                hi = mid - 1
        return self.starts[best] + lo

    def word(self, pos):
        a = b = max(0, min(pos, len(self.text)))
        while a > 0 and (self.text[a - 1].isalpha() or self.text[a - 1].isdigit()):
            a -= 1
        while b < len(self.text) and (self.text[b].isalpha() or self.text[b].isdigit()):
            b += 1
        return a, b
