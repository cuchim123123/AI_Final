"""Named, deterministic search fixtures shared by every comparison."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..core.entities import Base, Bullet, Tank
from ..core.maps import MapBuilder
from ..core.rules import TransitionEngine
from ..core.state import GameState
from ..core.types import Action, Direction


@dataclass(frozen=True)
class BenchmarkScenario:
    key: str
    title: str
    description: str
    builder: Callable[[], GameState]


def _duel_replay() -> GameState:
    state = MapBuilder.endgame_duel()
    for action in (
        Action.MOVE_UP, Action.STAY, Action.MOVE_UP, Action.MOVE_UP,
        Action.MOVE_UP, Action.MOVE_RIGHT, Action.STAY, Action.STAY,
    ):
        state = TransitionEngine.apply_action(state, action)
    return state


def _skirmish_reply() -> GameState:
    state = MapBuilder.open_skirmish()
    for action in (Action.MOVE_RIGHT, Action.MOVE_DOWN, Action.FIRE):
        state = TransitionEngine.apply_action(state, action)
    return state


def _delayed_dodge() -> GameState:
    return GameState(
        width=7,
        height=7,
        tanks={1: Tank(1, 5, 3, Direction.UP, hp=1), 2: Tank(2, 1, 1, Direction.DOWN)},
        bases={1: Base(1, 6, 6), 2: Base(2, 0, 3)},
        walls={},
        bullets=[Bullet(2, 1, 3, Direction.DOWN)],
    )


BENCHMARK_SCENARIOS = {
    "endgame": BenchmarkScenario(
        "endgame", "Endgame duel", "P1 can destroy the opposing 1-HP tank this action.",
        MapBuilder.endgame_duel,
    ),
    "dodge": BenchmarkScenario(
        "dodge", "Immediate evasion", "An incoming projectile can destroy P1 on this action.",
        MapBuilder.bullet_dodge_scenario,
    ),
    "delayed_dodge": BenchmarkScenario(
        "delayed_dodge", "Delayed evasion",
        "P1 must escape an incoming shot before it crosses the danger cell on the opponent's action.",
        _delayed_dodge,
    ),
    "duel_replay": BenchmarkScenario(
        "duel_replay", "Replayed duel position",
        "Reachable position from the cache-depth counterexample in the original audit.",
        _duel_replay,
    ),
    "skirmish": BenchmarkScenario(
        "skirmish", "Open skirmish", "Opening position with light cover.",
        MapBuilder.open_skirmish,
    ),
    "skirmish_reply": BenchmarkScenario(
        "skirmish_reply", "Skirmish reply", "P2 plays at ply three after a scripted opening.",
        _skirmish_reply,
    ),
    "standard": BenchmarkScenario(
        "standard", "Standard arena", "Opening position with base shields and midfield cover.",
        MapBuilder.standard_arena,
    ),
}
