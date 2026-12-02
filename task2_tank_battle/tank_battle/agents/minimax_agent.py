"""Match controller backed by the same search policy used in benchmarks."""
from __future__ import annotations

from ..core.state import GameState
from ..core.types import Action
from ..search.minimax import AdversarialSearchEngine
from .base import BaseAgent


class SearchAgent(BaseAgent):
    """Evaluate the current board without carrying scores or history across turns."""

    def __init__(self, engine: AdversarialSearchEngine) -> None:
        super().__init__(name=engine.name)
        self.engine = engine

    def get_action(self, state: GameState) -> Action:
        self.last_metrics = self.engine.search(state)
        return self.last_metrics.chosen_action
