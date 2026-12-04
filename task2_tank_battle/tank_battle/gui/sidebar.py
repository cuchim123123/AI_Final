"""Sidebar layout, input targets and read-only match telemetry."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pygame

from ..core.state import GameState
from ..core.types import BASE_INITIAL_HP, SearchMetrics, TANK_INITIAL_HP
from .renderer import HP_WARN, P1_PRIMARY, P2_PRIMARY, TEXT_WHITE

PANEL_BG = (30, 41, 59)
CARD_BG = (15, 23, 42)
CARD_BORDER = (51, 65, 85)
BTN_HOVER = (71, 85, 105)
BTN_ACTIVE = (14, 165, 233)
TEXT_MUTED = (148, 163, 184)


@dataclass
class Button:
    key: str
    rect: pygame.Rect
    on_click: Callable[[], None]
    accent: tuple[int, int, int] = CARD_BORDER


class Sidebar:
    ROW_HEIGHT = 30
    VISIBLE_ROWS = 12

    def __init__(self, rect: pygame.Rect, commands: dict[str, Callable[[], None]]) -> None:
        self.rect = rect
        self.title_font = pygame.font.SysFont(("Segoe UI", "Helvetica"), 18, bold=True)
        self.section_font = pygame.font.SysFont(("Segoe UI", "Helvetica"), 14, bold=True)
        self.body_font = pygame.font.SysFont(("Consolas", "Menlo"), 13)
        self.bold_font = pygame.font.SysFont(("Consolas", "Menlo"), 13, bold=True)

        x = rect.x + 14
        width = rect.width - 28
        half = (width - 10) // 2
        right = x + half + 10
        layout = (
            ("p1", pygame.Rect(x, 60, width, 30), P1_PRIMARY),
            ("p2", pygame.Rect(x, 112, width, 30), P2_PRIMARY),
            ("depth", pygame.Rect(x, 154, half, 28), CARD_BORDER),
            ("map", pygame.Rect(right, 154, half, 28), CARD_BORDER),
            ("pause", pygame.Rect(x, 190, half, 32), BTN_ACTIVE),
            ("step", pygame.Rect(right, 190, half, 32), CARD_BORDER),
            ("reset", pygame.Rect(x, 228, half, 28), CARD_BORDER),
            ("speed", pygame.Rect(right, 228, half, 28), CARD_BORDER),
            ("plugins", pygame.Rect(x, 262, width, 26), CARD_BORDER),
        )
        self.buttons = [Button(key, bounds, commands[key], accent) for key, bounds, accent in layout]
        self.fields = {button.key: button for button in self.buttons}
        self.focus: str | None = None

    def open_choices(self, player: str, options: dict[str, str], selected: str, apply: Callable[[str], None]) -> None:
        self.focus = player
        self.options = list(options.items())
        self.selected = selected
        self.index = list(options).index(selected) if selected in options else 0
        self.offset = max(0, self.index - self.VISIBLE_ROWS + 1)
        self.apply_choice = apply
        rect = self.fields[player].rect
        height = self.ROW_HEIGHT * min(self.VISIBLE_ROWS, len(options))
        self.menu = pygame.Rect(rect.left, rect.bottom + 2, rect.width, height)

    def edit_depth(self, depth: int, apply: Callable[[int], None]) -> None:
        self.focus = "depth"
        self.draft = str(depth)
        self.select_all = True
        self.cursor = len(self.draft)
        self.apply_depth = apply
        self.invalid = False

    def _confirm_depth(self) -> None:
        try:
            depth = int(self.draft) if self.draft.isascii() and self.draft.isdecimal() else 0
        except ValueError:
            depth = 0
        if depth < 1:
            self.invalid = self.select_all = True
        else:
            self.focus = None
            self.apply_depth(depth)

    def _depth_key(self, event: pygame.event.Event) -> None:
        key = event.key
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._confirm_depth()
            return
        if key == pygame.K_a and getattr(event, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self.select_all = True
            return
        if key in (pygame.K_HOME, pygame.K_LEFT, pygame.K_END, pygame.K_RIGHT):
            if key == pygame.K_HOME or self.select_all and key == pygame.K_LEFT:
                self.cursor = 0
            elif key == pygame.K_END or self.select_all and key == pygame.K_RIGHT:
                self.cursor = len(self.draft)
            else:
                self.cursor = max(0, min(len(self.draft), self.cursor + (1 if key == pygame.K_RIGHT else -1)))
            self.select_all = False
            return
        if key in (pygame.K_BACKSPACE, pygame.K_DELETE):
            self._replace_depth("", key)

    def _replace_depth(self, insert: str, key: int | None = None) -> None:
        left = right = self.cursor
        if self.select_all:
            left, right = 0, len(self.draft)
        elif key == pygame.K_BACKSPACE:
            left = max(0, left - 1)
        elif key == pygame.K_DELETE:
            right += 1
        self.draft = self.draft[:left] + insert + self.draft[right:]
        self.cursor = left + len(insert)
        self.select_all = False
        self.invalid = bool(self.draft) and not (self.draft.isascii() and self.draft.isdecimal())

    def handle_event(self, event: pygame.event.Event) -> bool:
        if not self.focus:
            return False
        if self.focus == "depth" and event.type == pygame.TEXTINPUT:
            if event.text.isprintable():
                self._replace_depth(event.text)
            return True
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.focus = None
            elif self.focus == "depth":
                self._depth_key(event)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._choose(self.index)
            elif event.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_HOME, pygame.K_END):
                last = len(self.options) - 1
                self.index = {pygame.K_UP: max(0, self.index - 1), pygame.K_DOWN: min(last, self.index + 1),
                              pygame.K_HOME: 0, pygame.K_END: last}[event.key]
                self.offset = max(self.index - self.VISIBLE_ROWS + 1, min(self.index, self.offset))
            return True
        if self.focus != "depth":
            if event.type == pygame.MOUSEWHEEL:
                self.offset = max(0, min(len(self.options) - self.VISIBLE_ROWS, self.offset - event.y))
                self.index = max(self.offset, min(self.index, self.offset + self.VISIBLE_ROWS - 1))
                return True
            if event.type == pygame.MOUSEMOTION and self.menu.collidepoint(event.pos):
                self.index = self.offset + (event.pos[1] - self.menu.top) // self.ROW_HEIGHT
        return False

    def _choose(self, index: int) -> None:
        self.focus = None
        self.apply_choice(self.options[index][0])

    def click(self, pos: tuple[int, int]) -> None:
        if self.focus in ("p1", "p2"):
            if self.menu.collidepoint(pos):
                self._choose(self.offset + (pos[1] - self.menu.top) // self.ROW_HEIGHT)
                return
            previous = self.focus
            self.focus = None
            if self.fields[previous].rect.collidepoint(pos):
                return
        elif self.focus == "depth":
            if self.fields["depth"].rect.collidepoint(pos):
                if pos[0] >= self.fields["depth"].rect.right - 28:
                    self._confirm_depth()
                else:
                    self.select_all = True
                return
            self.focus = None
        for button in self.buttons:
            if button.rect.collidepoint(pos):
                button.on_click()
                return

    def draw(
        self,
        surface: pygame.Surface,
        state: GameState,
        labels: dict[str, str],
        status: str,
        metrics: dict[int, SearchMetrics | None],
        action_log: list[str],
        running: bool,
    ) -> None:
        pygame.draw.rect(surface, PANEL_BG, self.rect, border_radius=10)
        pygame.draw.rect(surface, CARD_BORDER, self.rect, 2, border_radius=10)
        x = self.rect.x + 14
        width = self.rect.width - 28
        self._text(surface, self.title_font, "Tank Battle", (x, 24), TEXT_WHITE, width)
        self._text(surface, self.section_font, "Player 1 (MAX)", (x, 42), P1_PRIMARY, width)
        self._text(surface, self.section_font, "Player 2 (MIN)", (x, 94), P2_PRIMARY, width)

        mouse = pygame.mouse.get_pos()
        for button in self.buttons:
            color = BTN_ACTIVE if button.key == "pause" and running else CARD_BORDER
            if button.rect.collidepoint(mouse):
                color = BTN_HOVER
            pygame.draw.rect(surface, color, button.rect, border_radius=6)
            pygame.draw.rect(surface, button.accent, button.rect, 2, border_radius=6)
            rect = button.rect
            if button.key in ("p1", "p2"):
                self._text(surface, self.bold_font, labels[button.key], (rect.x + 12, rect.y + 7),
                           TEXT_WHITE, rect.width - 42)
                cx, cy = rect.right - 17, rect.centery
                dy = -3 if button.key == self.focus else 3
                pygame.draw.lines(surface, button.accent, False, [(cx-5, cy-dy), (cx, cy+dy), (cx+5, cy-dy)], 2)
            elif button.key == "depth":
                self._draw_depth(surface, rect, labels["depth"])
            else:
                text = self._fit(self.bold_font, labels[button.key], TEXT_WHITE, rect.width - 12)
                surface.blit(text, text.get_rect(center=rect.center))

        if self.focus == "depth":
            status = "Enter a positive whole number" if self.invalid else "Enter applies depth and resets match • Esc cancels"
        self._text(surface, self.bold_font, status, (x, 294), HP_WARN, width)
        self._telemetry(surface, state, 1, metrics[1], pygame.Rect(x, 318, width, 132), P1_PRIMARY)
        self._telemetry(surface, state, 2, metrics[2], pygame.Rect(x, 458, width, 132), P2_PRIMARY)
        log_rect = pygame.Rect(x, 598, width, 116)
        self._card(surface, log_rect, CARD_BORDER)
        self._text(surface, self.bold_font, "Recent turns", (x + 8, 603), TEXT_MUTED, width - 16)
        for index, line in enumerate(action_log[-5:]):
            self._text(surface, self.body_font, line, (x + 8, 622 + index * 17), TEXT_WHITE, width - 16)
        if self.focus in ("p1", "p2"):
            self._draw_choices(surface)

    def _draw_depth(self, surface: pygame.Surface, rect: pygame.Rect, current: str) -> None:
        editing = self.focus == "depth"
        border = (P2_PRIMARY if self.invalid else P1_PRIMARY) if editing else BTN_HOVER
        pygame.draw.rect(surface, CARD_BG, rect, border_radius=6)
        pygame.draw.rect(surface, border, rect, 2, border_radius=6)
        self._text(surface, self.bold_font, "Depth (ply)", (rect.x + 9, rect.y + 6), TEXT_MUTED, 86)
        field = pygame.Rect(rect.x + 97, rect.y + 4, rect.width - 104, rect.height - 8)
        if editing:
            field.width -= 25
            x, y = rect.right - 15, rect.centery
            pygame.draw.lines(surface, border, False, [(x-6, y), (x-2, y+4), (x+6, y-5)], 2)
        value = self.draft if editing else current
        if editing and self.select_all:
            pygame.draw.rect(surface, (3, 105, 161), field, border_radius=3)
        if editing and not self.select_all:
            start = max(0, self.cursor - 7)
            offset = self.bold_font.size(value[start:self.cursor])[0]
            value = value[start:start + 8]
            if pygame.time.get_ticks() % 1000 < 600:
                pygame.draw.line(surface, TEXT_WHITE, (field.x + 3 + offset, field.y + 2),
                                 (field.x + 3 + offset, field.bottom - 2))
        self._text(surface, self.bold_font, value[:16], (field.x + 3, rect.y + 6), TEXT_WHITE, field.width - 4)

    def _draw_choices(self, surface: pygame.Surface) -> None:
        box = self.menu
        accent = self.fields[self.focus].accent
        pygame.draw.rect(surface, CARD_BG, box, border_radius=6)
        for i, (spec, label) in enumerate(self.options[self.offset:self.offset + self.VISIBLE_ROWS]):
            y = box.y + self.ROW_HEIGHT * i
            if self.offset + i == self.index:
                pygame.draw.rect(surface, CARD_BORDER, (box.x + 2, y + 1, box.width - 4, self.ROW_HEIGHT - 2), border_radius=4)
            if spec == self.selected:
                pygame.draw.circle(surface, accent, (box.x + 14, y + 15), 4)
            self._text(surface, self.bold_font, label, (box.x + 27, y + 7), TEXT_WHITE, box.width - 42)
        if len(self.options) > self.VISIBLE_ROWS:
            height = max(12, box.height * self.VISIBLE_ROWS // len(self.options))
            y = box.top + (box.height - height) * self.offset // (len(self.options) - self.VISIBLE_ROWS)
            pygame.draw.rect(surface, TEXT_MUTED, (box.right - 8, y, 4, height), border_radius=2)
        pygame.draw.rect(surface, accent, box, 1, border_radius=6)

    def _telemetry(
        self, surface: pygame.Surface, state: GameState, player: int,
        metrics: SearchMetrics | None, rect: pygame.Rect, color: tuple[int, int, int],
    ) -> None:
        self._card(surface, rect, color)
        tank, base = state.tanks[player], state.bases[player]
        hp = f"Player {player}   Tank {tank.hp}/{TANK_INITIAL_HP}   Base {base.hp}/{BASE_INITIAL_HP}"
        self._text(surface, self.section_font, hp, (rect.x + 10, rect.y + 6), color, rect.width - 20)
        if metrics is None:
            lines = ["Waiting for first action"]
        else:
            lines = [f"{metrics.chosen_action.value}   {metrics.time_s * 1000:.2f} ms"]
            if metrics.extra.get("agent_error"):
                lines.append(str(metrics.extra["agent_error"]))
            if metrics.depth_reached > 0 or metrics.extra.get("timed_out"):
                lines.extend((
                    f"Value {metrics.score:+.1f}   Depth {metrics.depth_reached} ply",
                    f"Visits {metrics.nodes_explored}   Siblings skipped {metrics.nodes_pruned}",
                    f"Cache lookups hit {metrics.tt_hits}   Facing {tank.direction.name}",
                ))
        for index, line in enumerate(lines):
            self._text(
                surface, self.body_font, line, (rect.x + 10, rect.y + 30 + index * 21),
                TEXT_WHITE, rect.width - 20,
            )

    @staticmethod
    def _card(surface: pygame.Surface, rect: pygame.Rect, border: tuple[int, int, int]) -> None:
        pygame.draw.rect(surface, CARD_BG, rect, border_radius=8)
        pygame.draw.rect(surface, border, rect, 1, border_radius=8)

    @staticmethod
    def _fit(font: pygame.font.Font, text: str, color: tuple[int, int, int], width: int) -> pygame.Surface:
        if font.size(text)[0] > width:
            while text and font.size(text + "…")[0] > width:
                text = text[:-1]
            text += "…"
        return font.render(text, True, color)

    def _text(
        self, surface: pygame.Surface, font: pygame.font.Font, text: str,
        pos: tuple[int, int], color: tuple[int, int, int], width: int,
    ) -> None:
        surface.blit(self._fit(font, text, color, width), pos)
