"""Read-only cardinal geometry shared by tactical scoring and move ordering."""
from __future__ import annotations

from collections.abc import Iterator

from ..core.state import GameState
from ..core.types import Direction


def ray_cells(
    state: GameState, origin: tuple[int, int], direction: Direction, limit: int
) -> Iterator[tuple[int, int]]:
    """Yield destinations one cell at a time, excluding the origin and board edge."""
    row, col = origin
    row_step, col_step = direction.delta
    for _ in range(limit):
        row += row_step
        col += col_step
        if not state.in_bounds(row, col):
            break
        yield row, col


def distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def direction_to(origin: tuple[int, int], target: tuple[int, int]) -> Direction | None:
    row_delta = target[0] - origin[0]
    col_delta = target[1] - origin[1]
    if row_delta and not col_delta:
        return Direction.DOWN if row_delta > 0 else Direction.UP
    if col_delta and not row_delta:
        return Direction.RIGHT if col_delta > 0 else Direction.LEFT
    return None
