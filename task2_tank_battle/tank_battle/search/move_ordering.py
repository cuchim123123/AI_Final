"""Cheap interior move ordering for Alpha-Beta."""
from __future__ import annotations

from collections.abc import Sequence

from ..core.state import GameState
from ..core.types import Action, BULLET_SPEED
from .geometry import distance, ray_cells


class MoveOrderer:
    """Prioritize forced hits and evasion without changing the legal actions."""

    @staticmethod
    def order_actions(
        state: GameState, actions: Sequence[Action], tt_best_action: Action | None = None
    ) -> list[Action]:
        player = state.current_player
        tank = state.tanks[player]
        enemy = state.tanks[3 - player]
        base = state.bases[3 - player]
        own_base = state.bases[player]
        targets = {target.pos: target.hp for target in (enemy, base)}
        danger = set()
        for bullet in state.bullets:
            for cell in ray_cells(state, bullet.pos, bullet.direction, BULLET_SPEED):
                if cell in state.walls or cell in (base.pos, own_base.pos, enemy.pos):
                    break
                danger.add(cell)

        shot_score = -20.0
        for step, cell in enumerate(
            ray_cells(state, tank.pos, tank.direction, 2 * BULLET_SPEED), start=1
        ):
            if cell in targets:
                shot_score = (120.0 if step <= BULLET_SPEED else 45.0)
                if step <= BULLET_SPEED and targets[cell] == 1:
                    shot_score += 500.0
                break
            if cell == own_base.pos:
                shot_score = -150.0
                break
            if cell in state.walls:
                shot_score = 34.0 if distance(cell, base.pos) <= 2 else -5.0
                break

        current_distance = distance(tank.pos, base.pos)

        def priority(action: Action) -> float:
            if action == tt_best_action:
                return 1_000.0
            if action == Action.FIRE:
                return shot_score
            if action.direction is None:
                return -35.0
            row_step, col_step = action.direction.delta
            target = (tank.row + row_step, tank.col + col_step)
            if state.is_cell_blocked(*target):
                return -25.0
            evasive_bonus = 160.0 if tank.pos in danger and target not in danger else 0.0
            danger_penalty = 80.0 if target in danger else 0.0
            return 18.0 * (current_distance - distance(target, base.pos)) + evasive_bonus - danger_penalty

        return sorted(actions, key=priority, reverse=True)
