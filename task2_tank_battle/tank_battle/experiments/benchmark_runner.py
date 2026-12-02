"""Controlled fixed-depth search comparisons and an independent optimization ablation."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

from ..factory import FOUR_REQUIRED_CONFIGS, build_search_engine
from .scenarios import BENCHMARK_SCENARIOS


@dataclass(frozen=True)
class BenchmarkVariant:
    """A configuration with its independent optimizations spelled out."""

    key: str
    config_key: str
    label: str
    ordering: bool = False
    cache: bool = False


REQUIRED_VARIANTS = tuple(
    BenchmarkVariant(key, key, config.display_name)
    for key, config in FOUR_REQUIRED_CONFIGS.items()
)
TACTICAL_ABLATION = (
    BenchmarkVariant("tactical_full", "heuristic_minimax", "Heuristic Minimax"),
    BenchmarkVariant("ab_only", "heuristic_alphabeta", "Alpha-Beta only"),
    BenchmarkVariant("ab_order", "heuristic_alphabeta", "Alpha-Beta + ordering", ordering=True),
    BenchmarkVariant("ab_cache", "heuristic_alphabeta", "Alpha-Beta + cache", cache=True),
    BenchmarkVariant(
        "ab_both", "heuristic_alphabeta", "Alpha-Beta + both", ordering=True, cache=True
    ),
)


class SearchBenchmark:
    """Compare searches on identical states, with a fresh engine for every decision."""

    def __init__(
        self,
        scenarios: Sequence[str] = tuple(BENCHMARK_SCENARIOS),
        depths: Sequence[int] = (1, 2, 3, 4),
        trials: int = 7,
        seed: int = 7307,
        variants: Sequence[BenchmarkVariant] = REQUIRED_VARIANTS,
    ) -> None:
        if not scenarios or set(scenarios) - BENCHMARK_SCENARIOS.keys():
            raise ValueError("Select at least one known benchmark scenario")
        if not depths or min(depths) < 1 or trials < 1:
            raise ValueError("Depths and trial count must be positive")
        self.scenarios = tuple(dict.fromkeys(scenarios))
        self.depths = tuple(dict.fromkeys(depths))
        self.trials = trials
        self.seed = seed
        self.variants = tuple(variants)

    def run_trials(self) -> pd.DataFrame:
        """Warm each cell once, then interleave measured trials with seeded order."""
        rng = random.Random(self.seed)
        rows = []
        for scenario_key in self.scenarios:
            scenario = BENCHMARK_SCENARIOS[scenario_key]
            root = scenario.builder()
            if root.is_terminal():
                raise ValueError(f"Benchmark scenario must start live: {scenario_key}")
            for depth in self.depths:
                for trial in range(self.trials + 1):
                    order = list(self.variants)
                    rng.shuffle(order)
                    for order_index, variant in enumerate(order, start=1):
                        config = FOUR_REQUIRED_CONFIGS[variant.config_key]
                        engine = build_search_engine(
                            variant.config_key,
                            depth=depth,
                            use_move_ordering=variant.ordering,
                            use_transposition_table=variant.cache,
                            use_iterative_deepening=False,
                        )
                        metrics = engine.search(root.clone())
                        if trial == 0:
                            continue
                        if metrics.depth_reached != depth or metrics.extra.get("timed_out"):
                            raise RuntimeError(f"Incomplete search: {scenario_key}, {variant.key}, depth {depth}")
                        rows.append({
                            "scenario": scenario_key,
                            "scenario_title": scenario.title,
                            "root_player": root.current_player,
                            "root_turn": root.turn,
                            "config_key": variant.key,
                            "config_name": variant.label,
                            "use_alpha_beta": config.use_alpha_beta,
                            "use_heuristic": config.use_heuristic,
                            "use_move_ordering": variant.ordering,
                            "use_transposition_table": variant.cache,
                            "depth": depth,
                            "completed_depth": metrics.depth_reached,
                            "trial": trial,
                            "trial_order": order_index,
                            "time_ms": metrics.elapsed_s * 1000,
                            "visited_calls": metrics.nodes_explored,
                            "skipped_siblings": metrics.nodes_pruned,
                            "tt_lookup_hits": metrics.tt_hits,
                            "tt_value_hits": metrics.extra.get("tt_value_hits", 0),
                            "chosen_action": metrics.chosen_action.value,
                            "score": metrics.score,
                        })
        return pd.DataFrame(rows)

    @staticmethod
    def summarize(trials: pd.DataFrame) -> pd.DataFrame:
        """Check deterministic outputs and exact-search equivalence before aggregation."""
        rows = []
        for _, group in trials.groupby(["scenario", "depth", "config_key"], sort=False):
            first = group.iloc[0].to_dict()
            times = group["time_ms"]
            for field in (
                "visited_calls", "skipped_siblings", "tt_lookup_hits", "tt_value_hits",
                "chosen_action", "score", "completed_depth",
            ):
                if group[field].nunique() != 1:
                    raise RuntimeError(f"Inconsistent repeated benchmark result for {field}: {first}")
            for field in ("trial", "trial_order", "time_ms"):
                first.pop(field)
            first.update(
                trials=len(times),
                time_mean_ms=times.mean(),
                time_std_ms=times.std(ddof=0),
                time_median_ms=times.median(),
                time_p95_ms=times.quantile(0.95),
                time_max_ms=times.max(),
            )
            rows.append(first)

        for row in rows:
            baseline = next(item for item in rows if (
                item["scenario"] == row["scenario"]
                and item["depth"] == row["depth"]
                and item["use_heuristic"] == row["use_heuristic"]
                and not item["use_alpha_beta"]
            ))
            if (
                not math.isclose(row["score"], baseline["score"], rel_tol=0, abs_tol=1e-9)
                or row["chosen_action"] != baseline["chosen_action"]
            ):
                raise RuntimeError(
                    f"Search differs from its full-width reference on {row['scenario']} "
                    f"at depth {row['depth']}: {row['config_key']}"
                )
            visits = baseline["visited_calls"]
            row["visit_reduction"] = 1 - row["visited_calls"] / visits if visits else 0.0
        return pd.DataFrame(rows).sort_values(["scenario", "depth", "config_key"]).reset_index(drop=True)

    def run(
        self, output_csv: Path | str | None = None, output_trials_csv: Path | str | None = None
    ) -> pd.DataFrame:
        trials = self.run_trials()
        summary = self.summarize(trials)
        for filename, frame in ((output_csv, summary), (output_trials_csv, trials)):
            if filename is not None:
                path = Path(filename)
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_csv(path, index=False)
        return summary
