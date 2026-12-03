# A bounded cache that keeps what is in use.
#
# The desktop's caches used to be cleared all at once when they filled up.
# When one frame needs more entries than the limit (the launcher's glass
# panels plus the dock, top bar and widgets, say) every frame then rebuilt
# everything. Here entries live in two generations: when the new one is full
# it becomes the old one, and whatever is used again moves back to the new
# one. What a frame keeps using survives; what nobody asked for is dropped
# one generation later. O(1) per call, no ordering of dicts needed (dicts
# are not ordered in MicroPython).
#
#   c = Cache(40)                       at most 40 entries per generation
#   c = Cache(1 << 20, Cache.pixels)    at most 1M pixels of Surfaces per generation
#   v = c.get(key)                      None when missing
#   c.put(key, value)                   returns value


class Cache:
    def __init__(self, limit, cost=None):
        self.limit = limit
        self.cost = cost
        self.new, self.old = {}, {}
        self.used = 0

    @staticmethod
    def pixels(surf):
        try:
            w, h = surf.get_size()
            return w * h
        except Exception:
            return 1

    def get(self, key):
        v = self.new.get(key)
        if v is None:
            v = self.old.pop(key, None)
            if v is not None:
                self.put(key, v)
        return v

    def put(self, key, value):
        c = self.cost(value) if self.cost else 1
        if self.used + c > self.limit and self.new:
            self.old = self.new
            self.new = {}
            self.used = 0
        if key in self.new:
            self.used -= self.cost(self.new[key]) if self.cost else 1
        self.new[key] = value
        self.used += c
        return value

    def clear(self):
        self.new, self.old = {}, {}
        self.used = 0

    def __len__(self):
        return len(self.new) + len(self.old)

    def __contains__(self, key):
        return key in self.new or key in self.old
