"""Regression tests for fixed-horizon decisions, tactical scores, and metrics."""
from __future__ import annotations

from itertools import product
import math

import pytest

from tank_battle.core import Action, Base, Bullet, Direction, GameState, MapBuilder, Tank, TransitionEngine
from tank_battle.factory import build_agent, build_search_engine
from tank_battle.search import BasicEvaluator, StateEvaluator, TacticalHeuristicEvaluator
from tank_battle.search.minimax import AdversarialSearchEngine
from tank_battle.search.transposition import BoundFlag


def reference_value(state, depth, evaluator):
    """Exhaustive recurrence independent of the optimized search implementation."""
    if state.is_terminal() or depth == 0:
        return evaluator.evaluate(state)
    select = max if state.current_player == 1 else min
    return select(
        reference_value(TransitionEngine.apply_action(state, action), depth - 1, evaluator)
        for action in Action
    )


def reference_decision(state, depth, evaluator):
    select = max if state.current_player == 1 else min
    choices = [
        (action, reference_value(TransitionEngine.apply_action(state, action), depth - 1, evaluator))
        for action in Action
    ]
    return select(choices, key=lambda choice: choice[1])


@pytest.mark.parametrize(
    "full_width,pruned", [("minimax", "alphabeta"), ("heuristic_minimax", "heuristic_alphabeta")]
)
@pytest.mark.parametrize("depth", [1, 2, 3])
@pytest.mark.parametrize("plies", [0, 1])
def test_matched_configs_agree_with_independent_search(full_width, pruned, depth, plies):
    state = MapBuilder.open_skirmish()
    if plies:
        state = TransitionEngine.apply_action(state, Action.MOVE_UP)
    before = state.to_dict()
    evaluator = build_search_engine(full_width).evaluator
    action, score = reference_decision(state, depth, evaluator)
    full = build_search_engine(full_width, depth=depth).search(state)

    for ordering, cache, iterative in product((False, True), repeat=3):
        engine = build_search_engine(
            pruned, depth=depth, use_move_ordering=ordering,
            use_transposition_table=cache, use_iterative_deepening=iterative,
        )
        result = engine.search(state)
        assert (result.chosen_action, result.score) == (action, score)
        if not iterative:
            assert result.nodes_explored <= full.nodes_explored
    assert state.to_dict() == before


def test_audit_replay_uses_only_matching_fixed_horizon_values():
    state = MapBuilder.endgame_duel()
    for command in (
        Action.MOVE_UP, Action.STAY, Action.MOVE_UP, Action.MOVE_UP,
        Action.MOVE_UP, Action.MOVE_RIGHT, Action.STAY, Action.STAY,
    ):
        state = TransitionEngine.apply_action(state, command)

    engine = build_search_engine("heuristic_alphabeta_optimized", depth=4)
    result = engine.search(state)
    expected = reference_decision(state, 4, engine.evaluator)
    assert (result.chosen_action, result.score) == expected
    assert result.tt_hits > 0

    # A valid value for a deeper horizon must be invisible at a shallower one.
    engine.tt.clear()
    engine.tt.store((state.state_key(), 3), BoundFlag.EXACT, -9999.0, Action.STAY)
    assert engine._minimax(state, 1, -math.inf, math.inf) == reference_value(state, 1, engine.evaluator)


def test_same_board_at_different_turns_is_a_distinct_cache_position():
    state = MapBuilder.standard_arena()
    state.max_turns = 3
    later = TransitionEngine.apply_action(TransitionEngine.apply_action(state, Action.STAY), Action.STAY)
    assert state.state_key() != later.state_key()
    engine = build_search_engine("heuristic_alphabeta_optimized", depth=4, use_iterative_deepening=True)
    for root in (state, later):
        result = engine.search(root)
        assert (result.chosen_action, result.score) == reference_decision(root, 4, engine.evaluator)


def test_terminal_and_invalid_depth_roots():
    state = TransitionEngine.apply_action(MapBuilder.endgame_duel(), Action.FIRE)
    engine = build_search_engine("heuristic_alphabeta_optimized", depth=4)
    metrics = engine.search(state)
    assert (metrics.chosen_action, metrics.depth_reached, metrics.nodes_explored) == (Action.STAY, 0, 0)
    assert metrics.score == engine.evaluator.evaluate(state)
    for depth in (0, -1):
        with pytest.raises(ValueError, match="at least one"):
            build_search_engine("minimax", depth=depth)


def test_immediate_timeout_returns_legal_finite_fallback():
    state = MapBuilder.standard_arena()
    result = build_search_engine("minimax", depth=4, time_limit_s=0).search(state)
    assert (result.chosen_action, result.depth_reached, result.nodes_explored) == (Action.STAY, 0, 0)
    assert result.score == BasicEvaluator().evaluate(state)
    assert result.extra["timed_out"]


def test_timeout_retains_the_last_completed_depth(monkeypatch):
    state = MapBuilder.standard_arena()
    engine = build_search_engine("minimax", depth=4, time_limit_s=1, use_iterative_deepening=True)
    one_ply = build_search_engine("minimax", depth=1).search(state)
    monkeypatch.setattr(
        "tank_battle.search.minimax.time.perf_counter",
        lambda: 2.0 if engine._nodes_explored > 6 else 0.0,
    )
    result = engine.search(state)
    assert (result.chosen_action, result.score) == (one_ply.chosen_action, one_ply.score)
    assert result.depth_reached == 1
    assert result.extra["timed_out"]


def test_search_agent_matches_benchmark_policy_after_repeated_decisions():
    state = MapBuilder.standard_arena()
    agent = build_agent("heuristic_alphabeta_optimized", depth=3)
    reference = build_search_engine("heuristic_minimax", depth=3).search(state)
    for _ in range(4):
        assert agent.get_action(state) == reference.chosen_action
        assert agent.last_metrics.score == reference.score


def test_terminal_only_minimax_finds_the_solved_one_ply_win():
    class OutcomeOnly(StateEvaluator):
        def evaluate(self, state):
            return self.terminal_utility(state)

    state = MapBuilder.endgame_duel()
    state.max_turns = 1
    engine = AdversarialSearchEngine("Solved one-ply fixture", OutcomeOnly(), max_depth=1, use_alpha_beta=False)
    metrics = engine.search(state)
    assert metrics.chosen_action == Action.FIRE
    assert metrics.score == 9500.0
    assert all(TransitionEngine.apply_action(state, action).is_terminal() for action in Action)


def test_win_and_loss_ordering_survives_a_long_match():
    state = MapBuilder.endgame_duel()
    early = TransitionEngine.apply_action(state, Action.FIRE)
    late = early.clone()
    late.turn = 100_000
    assert 5_000 < StateEvaluator.terminal_utility(late) < StateEvaluator.terminal_utility(early)
    state.tanks[1].hp = 0
    state.turn = late.turn
    assert StateEvaluator.terminal_utility(state) < -5_000


def test_tactical_leaf_dodges_a_lethal_threat_beyond_basic_horizon():
    state = GameState(
        width=8, height=8,
        tanks={1: Tank(1, 5, 3, Direction.UP, 1), 2: Tank(2, 0, 6, Direction.DOWN)},
        bases={1: Base(1, 7, 7), 2: Base(2, 0, 3)},
        walls={},
        bullets=[Bullet(2, 1, 3, Direction.DOWN)],
    )
    basic = build_search_engine("minimax", depth=1).search(state)
    tactical = build_search_engine("heuristic_minimax", depth=1).search(state)
    basic_successor = TransitionEngine.apply_action(state, basic.chosen_action)
    tactical_successor = TransitionEngine.apply_action(state, tactical.chosen_action)
    assert TransitionEngine.apply_action(basic_successor, Action.STAY).get_winner() == 2
    assert tactical.chosen_action in (Action.MOVE_LEFT, Action.MOVE_RIGHT)
    assert not TransitionEngine.apply_action(tactical_successor, Action.STAY).is_terminal()


def test_tactical_leaf_counts_a_base_as_the_first_blocker():
    state = MapBuilder.endgame_duel()
    state.bases[1].row, state.bases[1].col = (3, 3)
    evaluator = TacticalHeuristicEvaluator()
    score = evaluator.evaluate(state)
    state.bullets = [Bullet(1, 4, 3, Direction.UP)]
    assert evaluator.evaluate(state) < score


def test_tactical_evaluation_changes_sign_on_player_exchange():
    state = MapBuilder.bullet_dodge_scenario()
    swapped = state.clone()
    swapped.current_player = 3 - state.current_player
    swapped.tanks = {3 - pid: tank for pid, tank in swapped.tanks.items()}
    swapped.bases = {3 - pid: base for pid, base in swapped.bases.items()}
    for pid, entity in (*swapped.tanks.items(), *swapped.bases.items()):
        entity.player_id = pid
    for bullet in swapped.bullets:
        bullet.owner_id = 3 - bullet.owner_id

    for evaluator in (BasicEvaluator(), TacticalHeuristicEvaluator()):
        assert evaluator.evaluate(swapped) == -evaluator.evaluate(state)
