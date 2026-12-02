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

    def click(self, pos: tuple[int, int]) -> None:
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
            text = self._fit(self.bold_font, labels[button.key], TEXT_WHITE, button.rect.width - 12)
            surface.blit(text, text.get_rect(center=button.rect.center))

        self._text(surface, self.bold_font, status, (x, 294), HP_WARN, width)
        self._telemetry(surface, state, 1, metrics[1], pygame.Rect(x, 318, width, 132), P1_PRIMARY)
        self._telemetry(surface, state, 2, metrics[2], pygame.Rect(x, 458, width, 132), P2_PRIMARY)
        log_rect = pygame.Rect(x, 598, width, 116)
        self._card(surface, log_rect, CARD_BORDER)
        self._text(surface, self.bold_font, "Recent turns", (x + 8, 603), TEXT_MUTED, width - 16)
        for index, line in enumerate(action_log[-5:]):
            self._text(surface, self.body_font, line, (x + 8, 622 + index * 17), TEXT_WHITE, width - 16)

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
