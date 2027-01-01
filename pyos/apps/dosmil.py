# pyos-app
# name: 2048
# icon: dosmil
# mode: window
#
# Slide the tiles with the arrows (or WASD, or by dragging); two equal tiles
# that meet become one. The game and the best score are kept on the disk.
import random
import pygame
from desktop import theme as T, ui
from desktop.wm import App as Base
from media import kit

COLORS = {2: (238, 228, 218), 4: (237, 224, 200), 8: (242, 177, 121), 16: (245, 149, 99), 32: (246, 124, 95),
          64: (246, 94, 59), 128: (237, 207, 114), 256: (237, 204, 97), 512: (237, 200, 80),
          1024: (237, 197, 63), 2048: (237, 194, 46)}
BOARD = (187, 173, 160)
EMPTY = (205, 193, 180)


def slide(row):
    """One row pushed to the left: (new row, points)."""
    tiles = [v for v in row if v]
    out, points, i = [], 0, 0
    while i < len(tiles):
        if i + 1 < len(tiles) and tiles[i] == tiles[i + 1]:
            out.append(tiles[i] * 2)
            points += tiles[i] * 2
            i += 2
        else:
            out.append(tiles[i])
            i += 1
    return out + [0] * (4 - len(out)), points


def lines(d):
    """The cells of the four rows as seen when moving d: 0 left, 1 right, 2 up, 3 down."""
    for a in range(4):
        cells = [a * 4 + b for b in range(4)] if d < 2 else [b * 4 + a for b in range(4)]
        if d in (1, 3):
            cells.reverse()
        yield cells


def move(board, d):
    """(new board, points); the board is the same when nothing could slide."""
    new, points = list(board), 0
    for cells in lines(d):
        row, p = slide([board[c] for c in cells])
        points += p
        for c, v in zip(cells, row):
            new[c] = v
    return new, points


class App(Base):
    title = "2048"
    size = (400, 500)

    def __init__(self, win):
        Base.__init__(self, win)
        self.before = None              # the position one move ago
        self.start = None               # where a drag began
        saved = kit.best("2048.game", None)
        if saved and len(saved.get("board", ())) == 16:
            self.board, self.score, self.won = saved["board"], saved["score"], saved.get("won", False)
            self.over = not self.can_move()
        else:
            self.new_game()
        self.layout()

    def layout(self):
        w = self.win.w
        self.form = ui.Form()
        self.form.add(kit.Btn((12, 62, (w - 30) // 2, 30), label="Nueva partida", primary=True,
                              on_click=self.restart))
        self.form.add(kit.Btn((18 + (w - 30) // 2, 62, (w - 30) // 2, 30), label="Deshacer",
                              on_click=self.undo, enabled=lambda: self.before is not None))
        side = max(160, min(w - 24, self.win.h - 136))
        self.area = pygame.Rect((w - side) // 2, 104, side, side)

    def resized(self, w, h):
        self.layout()

    def new_game(self):
        self.board, self.score, self.won, self.over, self.before = [0] * 16, 0, False, False, None
        self.spawn()
        self.spawn()

    def restart(self):
        self.new_game()
        self.save()
        self.redraw()

    def spawn(self):
        free = [i for i in range(16) if not self.board[i]]
        if free:
            self.board[random.choice(free)] = 4 if random.random() < 0.1 else 2

    def can_move(self):
        return any(move(self.board, d)[0] != self.board for d in range(4))

    def play(self, d):
        if self.over:
            return
        new, points = move(self.board, d)
        if new == self.board:
            return
        self.before = (self.board, self.score)
        self.board, self.score = new, self.score + points
        self.spawn()
        kit.record("2048", self.score)
        if not self.won and max(self.board) >= 2048:
            self.won = True
            ui.toast("¡Has llegado a 2048! Puedes seguir jugando")
            kit.sfx("notify")
        elif points:
            kit.sfx("point")
        self.over = not self.can_move()
        if self.over:
            kit.sfx("gameover")
        self.redraw()

    def undo(self):
        if self.before:
            self.board, self.score = self.before
            self.before, self.over = None, False
            self.redraw()

    def save(self):
        kit.keep("2048.game", {"board": self.board, "score": self.score, "won": self.won})

    def close(self):
        self.save()
        return True

    def event(self, ev, pos):
        if ev.type == pygame.KEYDOWN:
            keys = {pygame.K_LEFT: 0, pygame.K_a: 0, pygame.K_RIGHT: 1, pygame.K_d: 1,
                    pygame.K_UP: 2, pygame.K_w: 2, pygame.K_DOWN: 3, pygame.K_s: 3}
            if ev.key == pygame.K_z and ui.ctrl(ev):
                self.undo()
            elif ev.key in keys:
                self.play(keys[ev.key])
            elif ev.key == pygame.K_n or ev.key == pygame.K_F2:
                self.restart()
            else:
                return False
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and pos and self.area.collidepoint(pos):
            self.start = pos
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.start and pos:
            dx, dy = pos[0] - self.start[0], pos[1] - self.start[1]
            self.start = None
            if max(abs(dx), abs(dy)) > 25:
                self.play((1 if dx > 0 else 0) if abs(dx) > abs(dy) else (3 if dy > 0 else 2))
            return True
        return self.form.event(ev, pos)

    def draw(self, surf):
        surf.fill(T.WIN_BG)
        w = surf.get_width()
        for i, (name, value) in enumerate((("PUNTOS", self.score), ("RÉCORD", kit.best("2048", 0)))):
            r = (12 + i * ((w - 30) // 2 + 6), 8, (w - 30) // 2, 46)
            ui.box(surf, r, T.BUTTON, T.FIELD_BORDER, 10)
            ui.text(surf, name, r[0] + r[2] // 2, 12, T.MUTED, ui.font(11, True), center=True)
            ui.text(surf, str(value), r[0] + r[2] // 2, 28, T.TEXT, ui.font(18, True), center=True)
        self.form.draw(surf)
        a = self.area
        ui.box(surf, a, BOARD, None, 10)
        cell = (a.w - 10) // 4
        for i, v in enumerate(self.board):
            r = (a.x + 8 + (i % 4) * cell, a.y + 8 + (i // 4) * cell, cell - 6, cell - 6)
            ui.box(surf, r, COLORS.get(v, (60, 58, 50)) if v else EMPTY, None, 8)
            if v:
                f = ui.font(32 if v < 1000 else 24, True)
                ui.text(surf, str(v), r[0] + r[2] // 2, r[1] + (r[3] - f.get_height()) // 2,
                        (119, 110, 101) if v < 8 else (255, 255, 255), f, center=True)
        if self.over:
            r = pygame.Rect(a.x + 30, a.centery - 40, a.w - 60, 80)
            ui.box(surf, r, T.WIN_BG, T.FIELD_BORDER, 12)
            ui.text(surf, "Fin de la partida", r.centerx, r.y + 16, T.TEXT, ui.font(18, True), center=True)
            ui.text(surf, "Pulsa N para jugar otra vez", r.centerx, r.y + 48, T.MUTED, ui.font(13), center=True)
        ui.text(surf, "Flechas o arrastrar", w // 2, a.bottom + 8, T.MUTED, ui.font(11), center=True)
