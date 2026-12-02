"""Seat-swapped tournaments evaluated under the shared game rules."""
from __future__ import annotations

from itertools import permutations
from pathlib import Path
from statistics import mean
from time import perf_counter
from typing import Sequence

import pandas as pd

from ..agents.minimax_agent import SearchAgent
from ..core.maps import MAPS
from ..factory import FOUR_REQUIRED_CONFIGS, SEARCH_CONFIGS, build_agent
from ..match import MatchSession


class TournamentRunner:
    """Play both seat assignments for each controller pair and map."""

    def __init__(
        self,
        agent_specs: Sequence[str] = tuple(FOUR_REQUIRED_CONFIGS),
        depth: int = 3,
        map_keys: Sequence[str] = ("skirmish", "standard", "fortress"),
        max_turns: int = 100,
        external_dir: str = "external_agents",
    ) -> None:
        if len(set(agent_specs)) < 2 or len(set(agent_specs)) != len(agent_specs):
            raise ValueError("Select at least two distinct controller specifications")
        if depth < 1 or max_turns < 1:
            raise ValueError("Depth and turn limit must be positive")
        if not map_keys or set(map_keys) - MAPS.keys():
            raise ValueError("Select at least one known tournament map")
        self.agent_specs = tuple(agent_specs)
        self.depth = depth
        self.map_keys = tuple(dict.fromkeys(map_keys))
        self.max_turns = max_turns
        self.external_dir = external_dir

    def _play(self, spec_p1: str, spec_p2: str, map_key: str, match_id: int):
        match = MatchSession(MAPS[map_key](), max_turns=self.max_turns)
        agents = {
            side: build_agent(spec, depth=self.depth, external_dir=self.external_dir)
            for side, spec in ((1, spec_p1), (2, spec_p2))
        }
        for agent in agents.values():
            agent.reset()

        moves = []
        while match.outcome is None:
            state = match.state
            side = state.current_player
            agent = agents[side]
            started = perf_counter()
            action = agent.get_action(state.clone())
            decision_ms = (perf_counter() - started) * 1000
            metrics = agent.last_metrics
            search = metrics if isinstance(agent, SearchAgent) else None
            moves.append({
                "match_id": match_id,
                "ply": state.turn + 1,
                "side": side,
                "agent_spec": spec_p1 if side == 1 else spec_p2,
                "action": action.value,
                "decision_ms": decision_ms,
                "visited_calls": search.nodes_explored if search else None,
                "completed_depth": search.depth_reached if search else None,
                "score": search.score if search else None,
                "fallback": bool(metrics and metrics.extra.get("agent_error")),
            })
            match.step(action)

        state = match.state
        record = {
            "match_id": match_id,
            "map": map_key,
            "p1_spec": spec_p1,
            "p2_spec": spec_p2,
            "depth": self.depth,
            "max_turns": self.max_turns,
            "winner": match.outcome.winner,
            "stop_reason": match.outcome.reason,
            "turns": state.turn,
        }
        for side in agents:
            record[f"p{side}_tank_hp"] = state.tanks[side].hp
            record[f"p{side}_base_hp"] = state.bases[side].hp
        return record, moves

    def play_match(self, spec_p1: str, spec_p2: str, map_key: str) -> dict:
        """Return the shared game outcome for a single match."""
        return self._play(spec_p1, spec_p2, map_key, 1)[0]

    def run_round_robin(
        self,
        output_matches_csv: Path | str | None = None,
        output_summary_csv: Path | str | None = None,
        output_turns_csv: Path | str | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        matches = []
        moves = []
        for map_key in self.map_keys:
            for spec_p1, spec_p2 in permutations(self.agent_specs, 2):
                record, match_moves = self._play(spec_p1, spec_p2, map_key, len(matches) + 1)
                matches.append(record)
                moves.extend(match_moves)

        match_frame = pd.DataFrame(matches)
        move_frame = pd.DataFrame(moves)
        summary = summarize_tournament(matches, move_frame, self.agent_specs)
        for filename, frame in (
            (output_matches_csv, match_frame),
            (output_summary_csv, summary),
            (output_turns_csv, move_frame),
        ):
            if filename is not None:
                path = Path(filename)
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_csv(path, index=False)
        return match_frame, summary


def summarize_tournament(
    matches: list[dict], moves: pd.DataFrame, agent_specs: Sequence[str]
) -> pd.DataFrame:
    """Pool raw decisions by agent and keep administrative draws identifiable."""
    rows = []
    for spec in agent_specs:
        played = []
        for match in matches:
            for side, opponent in ((1, 2), (2, 1)):
                if match[f"p{side}_spec"] == spec:
                    own_hp = match[f"p{side}_tank_hp"] + match[f"p{side}_base_hp"]
                    their_hp = match[f"p{opponent}_tank_hp"] + match[f"p{opponent}_base_hp"]
                    played.append((match["winner"], side, match["stop_reason"], own_hp - their_hp))

        games = len(played)
        wins = sum(winner == side for winner, side, _, _ in played)
        draws = sum(winner == 0 for winner, _, _, _ in played)
        decisions = moves[moves["agent_spec"] == spec]
        search_nodes = decisions["visited_calls"].dropna()
        decision_times = decisions["decision_ms"]
        rows.append({
            "agent_spec": spec,
            "display_name": SEARCH_CONFIGS[spec].display_name if spec in SEARCH_CONFIGS else spec,
            "games": games,
            "wins": wins,
            "draws": draws,
            "losses": games - wins - draws,
            "turn_limit_draws": sum(reason == "turn_limit" for _, _, reason, _ in played),
            "mutual_destruction_draws": sum(reason == "mutual_destruction" for _, _, reason, _ in played),
            "win_rate_pct": 100 * wins / games,
            "points_pct": 100 * (wins + 0.5 * draws) / games,
            "mean_hp_difference": mean(diff for _, _, _, diff in played),
            "decisions": len(decisions),
            "fallbacks": decisions["fallback"].sum(),
            "mean_move_time_ms": decision_times.mean(),
            "median_move_time_ms": decision_times.median(),
            "p95_move_time_ms": decision_times.quantile(0.95),
            "mean_visited_calls": search_nodes.mean(),
        })
    return pd.DataFrame(rows).sort_values(
        ["points_pct", "agent_spec"], ascending=[False, True]
    ).reset_index(drop=True)
