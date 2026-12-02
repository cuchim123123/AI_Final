"""Cache for values and bounds at an exact state and remaining search depth."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from ..core.types import Action


class BoundFlag(IntEnum):
    EXACT = 0
    LOWERBOUND = 1
    UPPERBOUND = 2


@dataclass(frozen=True)
class TTEntry:
    flag: BoundFlag
    value: float
    best_action: Action


class TranspositionTable:
    """Bounded, per-decision table indexed by (state key, remaining depth)."""

    def __init__(self, max_size: int = 100_000) -> None:
        self.max_size = max_size
        self._table: dict[tuple, TTEntry] = {}
        self.hits = 0

    def clear(self) -> None:
        self._table.clear()
        self.hits = 0

    def lookup(self, key: tuple) -> TTEntry | None:
        entry = self._table.get(key)
        if entry is not None:
            self.hits += 1
        return entry

    def store(self, key: tuple, flag: BoundFlag, value: float, action: Action) -> None:
        existing = self._table.get(key)
        if existing is not None and existing.flag == BoundFlag.EXACT:
            return
        if existing is None and len(self._table) >= self.max_size:
            return
        self._table[key] = TTEntry(flag, value, action)
