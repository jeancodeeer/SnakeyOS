# The screen of "Instalar SnakeyOS en este equipo" in the start menu: the installer
# alone, without dock, bar or desktop. Nothing else can be opened from here.
import pygame
from desktop import theme as T, ui, wm
from desktop.wm import WindowManager


class SetupManager(WindowManager):
    setup = True

    def draw(self):
        scr = self.screen
        scr.blit(self.wallpaper, (0, 0))
        win = self.top()
        if win is not None:
            win.x = (T.SCREEN[0] - win.w) // 2
            win.y = max(0, (T.SCREEN[1] - win.h) // 2 - T.TITLE_H)
            if win.dirty:
                try:
                    win.app.draw(win.surf)
                except Exception as e:
                    self.error(e)
                win.dirty = False
            self.draw_frame(scr, win, True)
            scr.blit(win.surf, win.client_origin())
            self.draw_corners(scr, win)
        if self.dialog:
            self.dialog.draw(scr)
        self.draw_toast(scr)
        pygame.display.flip()
        self.dirty = False

    def draw_windows(self, wins):
        return False

    def handle(self, ev):
        if hasattr(ev, "pos"):
            self.mouse = ev.pos
        if ev.type == pygame.QUIT:
            return
        if self.dialog:
            self.dialog.event(ev)
            self.dirty = True
        elif self.top() is not None:
            self.send(self.top(), ev)


def run():
    wm.START.append(("installer",))
    SetupManager().run()
