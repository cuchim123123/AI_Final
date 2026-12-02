"""Fixed-horizon Minimax and Alpha-Beta with optional search optimizations."""
from __future__ import annotations

import math
import time

from ..core.rules import TransitionEngine
from ..core.state import GameState
from ..core.types import Action, SearchMetrics
from .evaluators import StateEvaluator
from .move_ordering import MoveOrderer
from .transposition import BoundFlag, TranspositionTable


class SearchTimeout(Exception):
    """The decision's time budget expired before its current depth completed."""


class AdversarialSearchEngine:
    """Explore the same game tree with a configurable cutoff evaluator and pruning."""

    def __init__(
        self,
        name: str,
        evaluator: StateEvaluator,
        max_depth: int = 3,
        use_alpha_beta: bool = True,
        use_move_ordering: bool = False,
        use_transposition_table: bool = False,
        use_iterative_deepening: bool = False,
        time_limit_s: float | None = None,
    ) -> None:
        if max_depth < 1:
            raise ValueError("Search depth must be at least one ply")
        if time_limit_s is not None and (not math.isfinite(time_limit_s) or time_limit_s < 0):
            raise ValueError("Search time limit must be finite and nonnegative")
        self.name = name
        self.evaluator = evaluator
        self.max_depth = max_depth
        self.use_alpha_beta = use_alpha_beta
        self.use_move_ordering = use_move_ordering
        self.use_transposition_table = use_transposition_table
        self.use_iterative_deepening = use_iterative_deepening
        self.time_limit_s = time_limit_s
        self.tt = TranspositionTable()
        self._nodes_explored = 0
        self._nodes_pruned = 0
        self._tt_value_hits = 0
        self._deadline: float | None = None

    def search(self, state: GameState) -> SearchMetrics:
        """Return the best move at the last completed depth and its telemetry."""
        started_at = time.perf_counter()
        self._nodes_explored = 0
        self._nodes_pruned = 0
        self._tt_value_hits = 0
        self.tt.clear()
        self._deadline = (
            started_at + self.time_limit_s if self.time_limit_s is not None else None
        )
        action = Action.STAY
        completed_depth = 0
        timed_out = False
        score = 0.0

        if not state.is_terminal():
            depths = (
                range(1, self.max_depth + 1)
                if self.use_iterative_deepening
                else (self.max_depth,)
            )
            for depth in depths:
                try:
                    self._check_deadline()
                    score, action = self._search_root(state, depth)
                    completed_depth = depth
                except SearchTimeout:
                    timed_out = True
                    break

        if completed_depth == 0:
            score = self.evaluator.evaluate(state)

        return SearchMetrics(
            algorithm=self.name,
            chosen_action=action,
            score=score,
            depth_reached=completed_depth,
            nodes_explored=self._nodes_explored,
            nodes_pruned=self._nodes_pruned,
            tt_hits=self.tt.hits,
            time_s=time.perf_counter() - started_at,
            extra={"tt_value_hits": self._tt_value_hits, "timed_out": timed_out},
        )

    def _check_deadline(self) -> None:
        if self._deadline is not None and time.perf_counter() >= self._deadline:
            raise SearchTimeout()

    def _search_root(self, state: GameState, depth: int) -> tuple[float, Action]:
        best_action = Action.STAY
        alpha, beta = -math.inf, math.inf
        maximizing = state.current_player == 1
        best_score = -math.inf if maximizing else math.inf

        # Keeping the common action order here resolves ties identically for
        # both players and all presets, even when a sibling returns only a bound.
        for action in TransitionEngine.ALL_ACTIONS:
            self._check_deadline()
            child = TransitionEngine.apply_action(state, action)
            value = self._minimax(child, depth - 1, alpha, beta)
            if (maximizing and value > best_score) or (not maximizing and value < best_score):
                best_score, best_action = value, action
            if self.use_alpha_beta:
                if maximizing:
                    alpha = best_score
                else:
                    beta = best_score
        self._check_deadline()
        return best_score, best_action

    def _minimax(self, state: GameState, depth: int, alpha: float, beta: float) -> float:
        self._nodes_explored += 1
        if self._deadline is not None and self._nodes_explored % 16 == 0:
            self._check_deadline()

        if depth == 0 or state.is_terminal():
            return self.evaluator.evaluate(state)

        key = None
        tt_move = None
        if self.use_alpha_beta and self.use_transposition_table:
            key = (state.state_key(), depth)
            entry = self.tt.lookup(key)
            if entry is not None:
                tt_move = entry.best_action
                if (
                    entry.flag == BoundFlag.EXACT
                    or (entry.flag == BoundFlag.LOWERBOUND and entry.value >= beta)
                    or (entry.flag == BoundFlag.UPPERBOUND and entry.value <= alpha)
                ):
                    self._tt_value_hits += 1
                    return entry.value

        alpha_in, beta_in = alpha, beta
        actions = TransitionEngine.ALL_ACTIONS
        if self.use_move_ordering:
            actions = MoveOrderer.order_actions(state, actions, tt_move)

        maximizing = state.current_player == 1
        best_action = actions[0]
        best_score = -math.inf if maximizing else math.inf
        for index, action in enumerate(actions):
            child = TransitionEngine.apply_action(state, action)
            value = self._minimax(child, depth - 1, alpha, beta)
            if (maximizing and value > best_score) or (not maximizing and value < best_score):
                best_score, best_action = value, action
            if self.use_alpha_beta:
                if maximizing:
                    alpha = max(alpha, best_score)
                else:
                    beta = min(beta, best_score)
                if alpha >= beta:
                    self._nodes_pruned += len(actions) - index - 1
                    break

        if key is not None:
            if best_score <= alpha_in:
                flag = BoundFlag.UPPERBOUND
            elif best_score >= beta_in:
                flag = BoundFlag.LOWERBOUND
            else:
                flag = BoundFlag.EXACT
            self.tt.store(key, flag, best_score, best_action)

        return best_score
