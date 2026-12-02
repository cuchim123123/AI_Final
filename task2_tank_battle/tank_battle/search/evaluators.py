"""Zero-sum cutoff evaluation from Player 1's perspective."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Mapping

from ..core.entities import Base, Tank
from ..core.state import GameState
from ..core.types import BULLET_SPEED, Direction
from .geometry import direction_to, distance, ray_cells

TERMINAL_UTILITY = 10_000.0
STATIC_LIMIT = 5_000.0
Coord = tuple[int, int]
Occupants = Mapping[Coord, Tank | Base]


class StateEvaluator(ABC):
    """A common evaluation strategy with terminal wins above all static scores."""

    @staticmethod
    def terminal_utility(state: GameState) -> float:
        winner = state.get_winner()
        if winner not in (1, 2):
            return 0.0
        # Recorded turns are unbounded in destruction-only play.
        magnitude = 9_000.0 + (TERMINAL_UTILITY - 9_000.0) / (1 + state.turn)
        return magnitude if winner == 1 else -magnitude

    @abstractmethod
    def evaluate(self, state: GameState) -> float:
        """Return terminal utility or a bounded estimate for a live position."""


class BasicEvaluator(StateEvaluator):
    """Use only exact terminal utility and a neutral score at live cutoffs."""

    name = "basic"

    def evaluate(self, state: GameState) -> float:
        if state.is_terminal():
            return self.terminal_utility(state)

        return 0.0


class TacticalHeuristicEvaluator(StateEvaluator):
    """Score material, firing lanes, and pressure from in-flight shots."""

    name = "heuristic"
    TANK_HP = 240.0
    BASE_HP = 220.0
    TANK_DANGER = 145.0
    DODGE_PRESSURE = 38.0
    BASE_DANGER = 130.0
    LETHAL_PRESSURE = 630.0

    def evaluate(self, state: GameState) -> float:
        if state.is_terminal():
            return self.terminal_utility(state)

        t1, t2 = state.tanks[1], state.tanks[2]
        b1, b2 = state.bases[1], state.bases[2]
        occupants = {entity.pos: entity for entity in (t1, t2, b1, b2)}
        score = self.TANK_HP * (t1.hp - t2.hp) + self.BASE_HP * (b1.hp - b2.hp)
        score += self._offense(state, occupants, t1, t2, b2)
        score -= self._offense(state, occupants, t2, t1, b1)
        score += self._projectile_pressure(state, occupants)
        return max(-STATIC_LIMIT, min(STATIC_LIMIT, score))

    @classmethod
    def _offense(
        cls, state: GameState, occupants: Occupants, attacker: Tank, enemy: Tank, base: Base
    ) -> float:
        row_offset = abs(attacker.row - base.row)
        col_offset = abs(attacker.col - base.col)
        score = -9.0 * (row_offset + col_offset) - 11.0 * min(row_offset, col_offset)
        score += cls._lane_value(state, occupants, attacker, base, lane_weight=48.0)
        score += cls._lane_value(state, occupants, attacker, enemy, lane_weight=20.0)
        return score

    @classmethod
    def _lane_value(
        cls, state: GameState, occupants: Occupants, attacker: Tank, target: Tank | Base,
        lane_weight: float,
    ) -> float:
        direction = direction_to(attacker.pos, target.pos)
        if direction is None:
            return 0.0
        steps = distance(attacker.pos, target.pos)
        ready = attacker.direction == direction
        wall_hp = 0
        for cell in ray_cells(state, attacker.pos, direction, steps - 1):
            if cell in occupants:
                return 0.0
            wall_hp += state.walls.get(cell, 0)

        lane = lane_weight * (1.8 if ready else 1.0)
        lane /= 1.0 + 0.10 * steps + 0.60 * wall_hp
        if ready and wall_hp == 0 and steps <= BULLET_SPEED and state.current_player == attacker.player_id:
            lane += 60.0 + (cls.LETHAL_PRESSURE if target.hp == 1 else 0.0)
        return lane

    @classmethod
    def _projectile_pressure(cls, state: GameState, occupants: Occupants) -> float:
        if not state.bullets:
            return 0.0

        active = state.tanks[state.current_player]
        immediate_tank_hits: Counter[Coord] = Counter()
        immediate_base_hits: Counter[Coord] = Counter()
        incoming: Counter[Coord] = Counter()
        pressure = 0.0

        for bullet in state.bullets:
            # Trace past the active tank for its dodge map. Other occupied
            # cells and bricks stop this forecast. Score only the first impact
            # on the unchanged board, since the active tank might also stay.
            impacted = False
            for step, cell in enumerate(
                ray_cells(state, bullet.pos, bullet.direction, 2 * BULLET_SPEED), start=1
            ):
                urgent = step <= BULLET_SPEED
                occupant = occupants.get(cell)
                if cell in state.walls:
                    if not impacted:
                        pressure += cls._breach_value(state, bullet.owner_id, cell, urgent)
                    break
                if urgent:
                    incoming[cell] += 1
                if occupant is None:
                    continue
                if not impacted:
                    if urgent:
                        counter = immediate_tank_hits if isinstance(occupant, Tank) else immediate_base_hits
                        counter[cell] += 1
                    else:
                        weight = cls.BASE_DANGER if isinstance(occupant, Base) else cls.DODGE_PRESSURE
                        pressure += cls._damage_pressure(occupant, weight, False)
                    impacted = True
                if occupant is not active or not urgent:
                    break

        for cell, hits in immediate_base_hits.items():
            base = occupants[cell]
            pressure += cls._impact_value(base, hits, cls.BASE_DANGER)

        for cell, hits in immediate_tank_hits.items():
            tank = occupants[cell]
            unavoidable = hits
            if tank is active:
                for direction in Direction:
                    row_step, col_step = direction.delta
                    target = (tank.row + row_step, tank.col + col_step)
                    if not state.is_cell_blocked(*target):
                        unavoidable = min(unavoidable, incoming[target])
                pressure += cls._damage_pressure(tank, cls.DODGE_PRESSURE * (hits - unavoidable), True)
            if unavoidable:
                pressure += cls._impact_value(tank, unavoidable, cls.TANK_DANGER)
        return pressure

    @classmethod
    def _impact_value(cls, target: Base | Tank, hits: int, weight: float) -> float:
        amount = weight * min(hits, target.hp)
        if hits >= target.hp:
            amount += cls.LETHAL_PRESSURE
        return cls._damage_pressure(target, amount, True)

    @staticmethod
    def _breach_value(state: GameState, player: int, cell: Coord, urgent: bool) -> float:
        own_base = state.bases[player]
        enemy_base = state.bases[3 - player]
        if distance(cell, own_base.pos) <= 2:
            value = -12.0
        elif distance(cell, enemy_base.pos) <= 2:
            value = 20.0
        else:
            value = 3.0
        return value * (1.0 if urgent else 0.5) * (1 if player == 1 else -1)

    @staticmethod
    def _damage_pressure(target: Base | Tank, amount: float, urgent: bool) -> float:
        return amount * (1.0 if urgent else 0.5) * (1 if target.player_id == 2 else -1)
