"""Tank Battle board, outcome queries and detached snapshots."""
from __future__ import annotations

from dataclasses import dataclass

from .entities import Base, Bullet, Tank

Coord = tuple[int, int]


@dataclass(frozen=True)
class MatchOutcome:
    winner: int
    reason: str


class GameState:
    """Board state at a decision point, with an optional experimental ply limit."""

    def __init__(
        self,
        width: int,
        height: int,
        tanks: dict[int, Tank],
        bases: dict[int, Base],
        walls: dict[Coord, int],
        bullets: list[Bullet] | None = None,
        current_player: int = 1,
        turn: int = 0,
        max_turns: int | None = None,
    ) -> None:
        self.width = width
        self.height = height
        self.tanks = tanks
        self.bases = bases
        self.walls = walls
        self.bullets = bullets if bullets is not None else []
        self.current_player = current_player
        self.turn = turn
        self.max_turns = max_turns
        self.events: list[dict] = []

    def clone(self) -> GameState:
        """Copy mutable board data. Collision events describe a single transition."""
        return GameState(
            width=self.width,
            height=self.height,
            tanks={pid: tank.clone() for pid, tank in self.tanks.items()},
            bases={pid: base.clone() for pid, base in self.bases.items()},
            walls=dict(self.walls),
            bullets=[bullet.clone() for bullet in self.bullets],
            current_player=self.current_player,
            turn=self.turn,
            max_turns=self.max_turns,
        )

    def in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.height and 0 <= col < self.width

    def entity_at(self, pos: Coord, *, include_destroyed: bool = False) -> Tank | Base | None:
        """Return the occupying tank or base on a valid board."""
        for base in self.bases.values():
            if base.pos == pos and (include_destroyed or base.is_alive):
                return base
        for tank in self.tanks.values():
            if tank.pos == pos and (include_destroyed or tank.is_alive):
                return tank
        return None

    def is_cell_blocked(self, row: int, col: int) -> bool:
        pos = (row, col)
        return not self.in_bounds(row, col) or pos in self.walls or self.entity_at(pos) is not None

    def count_active_bullets(self, player_id: int) -> int:
        return sum(bullet.owner_id == player_id for bullet in self.bullets)

    def can_fire(self, player_id: int) -> bool:
        """An operational tank in a live match can fire regardless of active shots."""
        return self.tanks[player_id].is_alive and not self.is_terminal()

    def is_terminal(self) -> bool:
        return (
            not self.tanks[1].is_alive or not self.bases[1].is_alive
            or not self.tanks[2].is_alive or not self.bases[2].is_alive
            or (self.max_turns is not None and self.turn >= self.max_turns)
        )

    def get_outcome(self) -> MatchOutcome | None:
        p1_alive = self.tanks[1].is_alive and self.bases[1].is_alive
        p2_alive = self.tanks[2].is_alive and self.bases[2].is_alive
        if not p1_alive and not p2_alive:
            return MatchOutcome(0, "mutual_destruction")
        if not p2_alive:
            return MatchOutcome(1, "destruction")
        if not p1_alive:
            return MatchOutcome(2, "destruction")
        if self.max_turns is not None and self.turn >= self.max_turns:
            return MatchOutcome(0, "turn_limit")
        return None

    def get_winner(self) -> int | None:
        """Return 1 or 2 for a win, 0 for a draw or None while play continues."""
        outcome = self.get_outcome()
        return outcome.winner if outcome is not None else None

    def state_key(self) -> tuple:
        """Include all board and timing inputs that can affect search values."""
        t1, t2 = self.tanks[1], self.tanks[2]
        b1, b2 = self.bases[1], self.bases[2]
        return (
            self.width, self.height, self.current_player, self.turn, self.max_turns,
            (t1.row, t1.col, t1.direction.value, t1.hp),
            (t2.row, t2.col, t2.direction.value, t2.hp),
            (b1.row, b1.col, b1.hp),
            (b2.row, b2.col, b2.hp),
            tuple(sorted(self.walls.items())),
            tuple((b.owner_id, b.row, b.col, b.direction.value) for b in self.bullets),
        )

    def to_dict(self) -> dict:
        """Return a detached observation with JSON-compatible keys and values."""
        return {
            "width": self.width,
            "height": self.height,
            "current_player": self.current_player,
            "turn": self.turn,
            "max_turns": self.max_turns,
            "tanks": {pid: tank.to_dict() for pid, tank in self.tanks.items()},
            "bases": {pid: base.to_dict() for pid, base in self.bases.items()},
            "walls": {f"{row},{col}": hp for (row, col), hp in self.walls.items()},
            "bullets": [bullet.to_dict() for bullet in self.bullets],
        }
