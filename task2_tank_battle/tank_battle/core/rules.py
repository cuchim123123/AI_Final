"""Shared deterministic transition function for play and search."""
from __future__ import annotations

from .entities import Base, Bullet
from .state import GameState
from .types import Action, BULLET_SPEED, DAMAGE_PER_HIT


class TransitionEngine:
    """A cycle applies one player's command, then advances every projectile."""

    ALL_ACTIONS = tuple(Action)

    @classmethod
    def get_legal_actions(cls, state: GameState) -> list[Action]:
        return [] if state.is_terminal() else list(cls.ALL_ACTIONS)

    @classmethod
    def apply_action(cls, state: GameState, action: Action, record_events: bool = False) -> GameState:
        """Return a successor without altering the parent."""
        successor = state.clone()
        cls.apply_action_inplace(successor, action, record_events)
        return successor

    @classmethod
    def apply_action_inplace(cls, state: GameState, action: Action, record_events: bool = False) -> None:
        if not isinstance(action, Action):
            raise ValueError(f"Expected a Tank Battle action, got {action!r}")
        if state.is_terminal():
            return

        state.events.clear()
        player = state.current_player
        tank = state.tanks[player]
        direction = action.direction
        if direction is not None:
            tank.direction = direction
            dr, dc = direction.delta
            row, col = tank.row + dr, tank.col + dc
            if not state.is_cell_blocked(row, col):
                tank.row, tank.col = row, col
        elif action is Action.FIRE:
            state.bullets.append(Bullet(player, tank.row, tank.col, tank.direction))

        cls._advance_bullets(state, record_events)
        state.turn += 1
        state.current_player = 3 - player

    @staticmethod
    def _advance_bullets(state: GameState, record_events: bool) -> None:
        """Resolve all impacts in a microstep before starting the next one."""
        for _ in range(BULLET_SPEED):
            if not state.bullets:
                break

            survivors: list[Bullet] = []
            destroyed_walls: set[tuple[int, int]] = set()
            for bullet in state.bullets:
                dr, dc = bullet.direction.delta
                bullet.row += dr
                bullet.col += dc
                pos = bullet.pos
                if not state.in_bounds(*pos):
                    if record_events:
                        state.events.append({"type": "out_of_bounds", "pos": pos})
                    continue

                if pos in state.walls:
                    hp = state.walls[pos]
                    state.walls[pos] = max(0, hp - DAMAGE_PER_HIT)
                    destroyed = hp > 0 and state.walls[pos] == 0
                    if destroyed:
                        destroyed_walls.add(pos)
                    if record_events:
                        state.events.append({"type": "hit_wall", "pos": pos, "destroyed": destroyed})
                    continue

                # A target destroyed earlier in this microstep still absorbs shots
                # that arrive at the same instant. Every microstep starts live.
                entity = state.entity_at(pos, include_destroyed=True)
                if entity is None:
                    survivors.append(bullet)
                    continue

                entity.hp = max(0, entity.hp - DAMAGE_PER_HIT)
                if record_events:
                    state.events.append({
                        "type": "hit_base" if isinstance(entity, Base) else "hit_tank",
                        "player_id": entity.player_id,
                        "pos": pos,
                        "hp": entity.hp,
                    })

            for pos in destroyed_walls:
                del state.walls[pos]
            state.bullets = survivors
            if state.is_terminal():
                break
