# What the office apps share: toolbar buttons with drawn icons, the "there
# are unsaved changes" question and a safety copy of unsaved documents.
import pygame
from desktop import theme as T, ui
from office import files, fonts

RECOVERY = "/disk/.recuperar"


def sfx(name):
    try:
        from desktop import sounds
        sounds.play(name)
    except Exception:
        pass


def ask_unsaved(name, on_save, on_discard):
    """Cancel / don't save / save, before a document would be lost."""
    from desktop import wm
    from desktop.dialog import Dialog

    def done(value):
        if value == "discard":
            on_discard()
        elif value:
            on_save()
    wm.wm.dialog = Dialog(wm.wm, "Cambios sin guardar", "¿Guardar los cambios de «%s»?" % name, None,
                          (("Cancelar", False), ("No guardar", "discard"), ("Guardar", True)), done)
    wm.wm.dirty = True


def icon(surf, name, r, color):
    """The toolbar icons, drawn (the fonts have no symbols for them)."""
    line, rect = pygame.draw.line, pygame.draw.rect
    cx, cy = r.centerx, r.centery
    x, y = cx - 8, cy - 8
    if name == "new":
        rect(surf, color, (x + 3, y + 1, 11, 14), 1)
        line(surf, color, (x + 6, y + 8), (x + 10, y + 8), 2)
        line(surf, color, (x + 8, y + 6), (x + 8, y + 10), 2)
    elif name == "open":
        rect(surf, color, (x + 1, y + 5, 14, 9), 1)
        line(surf, color, (x + 1, y + 5), (x + 2, y + 2), 1)
        line(surf, color, (x + 2, y + 2), (x + 7, y + 2), 1)
        line(surf, color, (x + 7, y + 2), (x + 9, y + 5), 1)
    elif name == "save":
        rect(surf, color, (x + 1, y + 1, 14, 14), 1)
        rect(surf, color, (x + 4, y + 1, 8, 5))
        rect(surf, color, (x + 4, y + 9, 8, 6), 1)
    elif name in ("undo", "redo"):
        d = 1 if name == "undo" else -1
        line(surf, color, (cx - 6 * d, cy - 2), (cx + 3 * d, cy - 2), 2)
        line(surf, color, (cx + 3 * d, cy - 2), (cx + 6 * d, cy + 1), 2)
        line(surf, color, (cx + 6 * d, cy + 1), (cx + 3 * d, cy + 5), 2)
        line(surf, color, (cx + 3 * d, cy + 5), (cx - 2 * d, cy + 5), 2)
        pygame.draw.polygon(surf, color, [(cx - 8 * d, cy - 2), (cx - 3 * d, cy - 7), (cx - 3 * d, cy + 3)])
    elif name in ("left", "center", "right", "justify"):
        for k, w in enumerate((14, 8, 14, 8)):
            if name == "justify":
                w = 14
            px = x + 1 if name in ("left", "justify") else (cx - w // 2 if name == "center" else x + 15 - w)
            line(surf, color, (px, y + 3 + k * 3), (px + w - 1, y + 3 + k * 3), 1)
    elif name in ("bullets", "numbers"):
        for k in range(3):
            ly = y + 3 + k * 5
            if name == "bullets":
                rect(surf, color, (x + 1, ly - 1, 3, 3))
            else:
                line(surf, color, (x + 2, ly - 2), (x + 2, ly + 2), 1)
                line(surf, color, (x + 1, ly - 1 + (k > 0)), (x + 1 + k, ly - 2), 1)
            line(surf, color, (x + 6, ly), (x + 15, ly), 2)
    elif name in ("indent", "outdent"):
        for ly in (y + 2, y + 13):
            line(surf, color, (x + 1, ly), (x + 14, ly), 1)
        line(surf, color, (x + 8, y + 6), (x + 14, y + 6), 1)
        line(surf, color, (x + 8, y + 9), (x + 14, y + 9), 1)
        tip = [(x + 5, y + 7), (x + 1, y + 4), (x + 1, y + 11)] if name == "indent" else \
            [(x + 1, y + 7), (x + 5, y + 4), (x + 5, y + 11)]
        pygame.draw.polygon(surf, color, tip)
    elif name == "image":
        rect(surf, color, (x + 1, y + 2, 14, 12), 1)
        rect(surf, color, (x + 10, y + 5, 2, 2))
        pygame.draw.polygon(surf, color, [(x + 3, y + 12), (x + 7, y + 7), (x + 11, y + 12)])
    elif name == "table":
        rect(surf, color, (x + 1, y + 2, 15, 13), 1)
        rect(surf, color, (x + 1, y + 2, 15, 4))
        line(surf, color, (x + 1, y + 10), (x + 15, y + 10), 1)
        line(surf, color, (x + 8, y + 2), (x + 8, y + 14), 1)
    elif name == "break":
        rect(surf, color, (x + 3, y, 11, 5), 1)
        rect(surf, color, (x + 3, y + 11, 11, 5), 1)
        for k in range(4):
            line(surf, color, (x + k * 5, y + 8), (x + k * 5 + 2, y + 8), 1)
    elif name == "sum":
        pts = [(x + 13, y + 2), (x + 3, y + 2), (x + 9, y + 8), (x + 3, y + 14), (x + 13, y + 14)]
        pygame.draw.lines(surf, color, False, pts, 2)
    elif name == "find":
        pygame.draw.circle(surf, color, (x + 7, y + 7), 5, 2)
        line(surf, color, (x + 11, y + 11), (x + 14, y + 14), 3)


class ToolButton(ui.Widget):
    """label: text to show; or icon: a name for icon(); style "B" "I" "U" "S"."""

    def __init__(self, rect, on_click, label="", icon_name=None, active=None, hint="", swatch=None, style=None):
        ui.Widget.__init__(self, rect)
        self.on_click, self.label, self.icon_name, self.active = on_click, label, icon_name, active
        self.hint, self.swatch, self.style = hint, swatch, style
        self.hover = False

    def draw(self, surf):
        r = self.rect
        on = bool(self.active and self.active())
        fg = T.TEXT
        if on:
            ui.box(surf, r, T.ACCENT, None, 6)
            fg = T.ACCENT_TEXT
        elif self.hover:
            ui.box(surf, r, T.BUTTON_HI, T.FIELD_BORDER, 6)
        if self.icon_name:
            icon(surf, self.icon_name, r, fg)
        elif self.style:
            f = fonts.face("sans", self.style == "B", self.style == "I", 16)
            w = f.width(self.label)
            base = r.centery + 6
            fonts.draw(surf, self.label, r.centerx - w / 2, base, f, fg)
            if self.style == "U":
                pygame.draw.line(surf, fg, (r.centerx - 6, base + 2), (r.centerx + 5, base + 2), 1)
            elif self.style == "S":
                pygame.draw.line(surf, fg, (r.centerx - 8, base - 5), (r.centerx + 7, base - 5), 1)
        else:
            f = ui.font(13)
            ui.text(surf, self.label, r.centerx, r.y + (r.h - f.get_height()) // 2, fg, f, r.w - 4, center=True)
        if self.swatch:
            c = self.swatch()
            pygame.draw.rect(surf, c or T.FIELD, (r.x + 6, r.bottom - 6, r.w - 12, 4))
            if not c:
                pygame.draw.rect(surf, T.FIELD_BORDER, (r.x + 6, r.bottom - 6, r.w - 12, 4), 1)

    def event(self, ev, pos):
        if ev.type == pygame.MOUSEMOTION:
            h = ui.inside(self.rect, pos)
            if h != self.hover:
                self.hover = h
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and ui.inside(self.rect, pos):
            sfx("click")
            self.on_click()
            return True
        return False


# ---- the safety copy: what was not saved survives a power-off ----

_taken = set()


def recovery_slot(kind, ext):
    """(path for this window's safety copy, path of a copy nobody owns or None)."""
    found = None
    for n in range(1, 10):
        path = "%s/%s-%d.%s" % (RECOVERY, kind, n, ext)
        if path in _taken:
            continue
        if files.exists(path):
            found = found or path
        else:
            _taken.add(path)
            return path, found
    return "%s/%s-9.%s" % (RECOVERY, kind, ext), found


def release(path, remove=True):
    _taken.discard(path)
    if remove:
        try:
            import os
            os.remove(path)
        except OSError:
            pass
