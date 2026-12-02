"""Match progression shared by the GUI, demo and tournament."""
from __future__ import annotations

from .core.rules import TransitionEngine
from .core.state import GameState, MatchOutcome
from .core.types import Action


class MatchSession:
    """Own the live board and expose its outcome to a match driver."""

    def __init__(self, state: GameState, max_turns: int | None = None) -> None:
        if max_turns is not None and max_turns < 1:
            raise ValueError("Match turn limit must be positive")
        self.state = state
        if max_turns is not None:
            self.state.max_turns = max_turns

    @property
    def outcome(self) -> MatchOutcome | None:
        return self.state.get_outcome()

    def step(self, action: Action, record_events: bool = False) -> GameState:
        TransitionEngine.apply_action_inplace(self.state, action, record_events)
        return self.state
