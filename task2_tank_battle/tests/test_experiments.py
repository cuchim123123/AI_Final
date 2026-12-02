"""Checks on the measured comparisons and match scoring contracts."""
from __future__ import annotations

import pytest

from tank_battle.core import Action, MapBuilder, TransitionEngine
from tank_battle.experiments.benchmark_runner import TACTICAL_ABLATION, SearchBenchmark
from tank_battle.experiments.scenarios import BENCHMARK_SCENARIOS
from tank_battle.experiments.tournament import TournamentRunner
from tank_battle.factory import build_search_engine


def test_factorial_benchmark_uses_matched_search_settings(tmp_path):
    runner = SearchBenchmark(["endgame", "skirmish_reply"], [1, 3], trials=2, seed=5)
    summary = runner.run(tmp_path / "summary.csv", tmp_path / "trials.csv")
    assert len(summary) == 16
    assert len(runner.run_trials()) == 32
    assert set(summary["root_player"]) == {1, 2}
    assert set(zip(summary["use_alpha_beta"], summary["use_heuristic"])) == {
        (False, False), (True, False), (False, True), (True, True)
    }
    assert not summary["use_move_ordering"].any()
    assert not summary["use_transposition_table"].any()
    assert (summary["completed_depth"] == summary["depth"]).all()
    assert len((tmp_path / "trials.csv").read_text().splitlines()) == 33
    for _, group in summary.groupby(["scenario", "depth", "use_heuristic"]):
        assert group["chosen_action"].nunique() == 1
        assert group["score"].nunique() == 1


def test_tactical_ablation_matches_its_full_width_reference():
    summary = SearchBenchmark(
        ["duel_replay"], [4], trials=1, variants=TACTICAL_ABLATION
    ).run()
    assert len(summary) == 5
    assert summary["chosen_action"].nunique() == 1
    assert summary["score"].nunique() == 1
    assert not summary.loc[~summary["use_transposition_table"], "tt_lookup_hits"].any()


def test_tactical_leaf_evaluation_steers_into_two_ply_safe_set():
    state = BENCHMARK_SCENARIOS["delayed_dodge"].builder()
    safe = set()
    for action in Action:
        child = TransitionEngine.apply_action(state, action)
        if child.is_terminal():
            continue
        if all(
            TransitionEngine.apply_action(child, reply).get_winner() != 2
            for reply in Action
        ):
            safe.add(action)
    assert safe == {Action.MOVE_LEFT, Action.MOVE_RIGHT}
    shallow = build_search_engine("heuristic_minimax", depth=1).search(state)
    assert shallow.chosen_action in safe


def test_tournament_turn_limit_visible_to_agent_and_reported_draw(tmp_path, monkeypatch):
    starting_state = MapBuilder.open_skirmish()
    starting_state.tanks[2].hp -= 1
    from tank_battle.experiments import tournament

    monkeypatch.setitem(tournament.MAPS, "test_unequal_health", starting_state.clone)
    (tmp_path / "observer.py").write_text(
        'def get_action(state):\n'
        '    if state.max_turns != 1:\n'
        '        raise RuntimeError("Unexpected horizon")\n'
        '    return "MOVE_LEFT"\n',
        encoding="utf-8",
    )
    runner = TournamentRunner(
        ("minimax", "plugin:observer"),
        depth=1,
        map_keys=("test_unequal_health",),
        max_turns=1,
        external_dir=str(tmp_path),
    )
    path = tmp_path / "turns.csv"
    matches, summary = runner.run_round_robin(output_turns_csv=path)
    assert len(matches) == 2
    assert list(matches["winner"]) == [0, 0]
    assert list(matches["stop_reason"]) == ["turn_limit", "turn_limit"]
    assert (summary["win_rate_pct"] == 0).all()
    assert (summary["points_pct"] == 50).all()
    assert (summary["turn_limit_draws"] == 2).all()
    assert "plugin:observer,MOVE_LEFT" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("depth,trials", [(0, 3), (2, 0), (-1, 2)])
def test_invalid_benchmark_conditions_rejected(depth, trials):
    with pytest.raises(ValueError):
        SearchBenchmark(["dodge"], [depth], trials=trials)
