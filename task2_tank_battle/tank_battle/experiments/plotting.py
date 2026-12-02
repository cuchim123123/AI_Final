"""Plots regenerated solely from the published experiment summaries."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .benchmark_runner import REQUIRED_VARIANTS, TACTICAL_ABLATION

COLORS = ("#994556", "#946200", "#185a86", "#007264", "#5f4d8b", "#65787a")
MARKERS = ("o", "s", "^", "D", "P", "X")
LINESTYLES = ("-", "--", "-.", ":", "-", "--")


def _save(figure, path: Path) -> Path:
    figure.tight_layout()
    figure.savefig(path, dpi=145)
    plt.close(figure)
    return path


def plot_search_benchmarks(summary: pd.DataFrame, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    aggregate = summary.groupby(["config_key", "depth"], as_index=False).agg(
        visits=("visited_calls", "mean"),
        time_ms=("time_median_ms", "mean"),
        reduction=("visit_reduction", "mean"),
    )
    files = []
    for metric, filename, label in (
        ("visits", "states_vs_depth.png", "Mean recursive calls"),
        ("time_ms", "time_vs_depth.png", "Mean of scenario medians (ms per decision)"),
        ("reduction", "pruning_ratio.png", "Mean reduction vs. matched Minimax (%)"),
    ):
        figure, axis = plt.subplots(figsize=(8.6, 4.7))
        for index, variant in enumerate(REQUIRED_VARIANTS):
            per_config = aggregate[aggregate["config_key"] == variant.key]
            if metric == "reduction" and not per_config["reduction"].any():
                continue
            y_values = per_config[metric] * 100 if metric == "reduction" else per_config[metric]
            axis.plot(
                per_config["depth"], y_values, label=variant.label,
                color=COLORS[index], marker=MARKERS[index], linestyle=LINESTYLES[index],
                linewidth=2, markersize=6, fillstyle="none",
            )
        if metric != "reduction":
            axis.set_yscale("log")
        axis.set(title=label, xlabel="Depth (plies)", ylabel=label)
        axis.set_xticks(sorted(summary["depth"].unique()))
        axis.grid(alpha=0.25)
        if axis.lines:
            axis.legend(fontsize=8)
        files.append(_save(figure, out_dir / filename))
    return files


def plot_ablation(summary: pd.DataFrame, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    depth = summary["depth"].max()
    deepest = summary[summary["depth"] == depth].groupby("config_key").agg(
        visits=("visited_calls", "mean"), time_ms=("time_median_ms", "mean"),
    )
    deepest = deepest.reindex(variant.key for variant in TACTICAL_ABLATION)
    names = [variant.label for variant in TACTICAL_ABLATION]
    y = np.arange(len(names))
    figure, (left, right) = plt.subplots(1, 2, figsize=(10.4, 4.1), sharey=True)
    left.barh(y, deepest["visits"], color=COLORS[:len(names)])
    right.barh(y, deepest["time_ms"], color=COLORS[:len(names)])
    left.set_yticks(y, names)
    left.invert_yaxis()
    left.set_xlabel("Mean recursive calls")
    right.set_xlabel("Mean of scenario medians (ms)")
    figure.suptitle(f"Tactical optimization ablation at depth {depth}")
    for axis in (left, right):
        axis.grid(axis="x", alpha=0.2)
        axis.set_axisbelow(True)
    return _save(figure, out_dir / "search_ablation.png")


def plot_tournament_summary(summary: pd.DataFrame, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summary.reset_index(drop=True)
    labels = [
        f"{row.display_name}\n{row.wins}W / {row.draws}D / {row.losses}L"
        for row in summary.itertuples()
    ]
    y = np.arange(len(labels))
    figure, (left, right) = plt.subplots(1, 2, figsize=(11, 1.95 + 0.57 * len(labels)), sharey=True)
    left.barh(y - 0.17, summary["win_rate_pct"], height=0.3, color=COLORS[2], label="Wins")
    left.barh(y + 0.17, summary["points_pct"], height=0.3, color=COLORS[3], label="Points")
    left.set_yticks(y, labels, fontsize=8)
    left.invert_yaxis()
    left.set_xlim(0, 100)
    left.set_xlabel("Percent (draw = 0.5 points)")
    left.legend(fontsize=8)
    right.scatter(summary["median_move_time_ms"], y, marker="o", color=COLORS[2], label="Median")
    right.scatter(summary["p95_move_time_ms"], y, marker="s", color=COLORS[3], label="95th percentile")
    right.set_xlabel("Measured decision latency (ms)")
    right.legend(fontsize=8)
    figure.suptitle("Side-swapped tournament")
    for axis in (left, right):
        axis.grid(axis="x", alpha=0.2)
        axis.set_axisbelow(True)
    return _save(figure, out_dir / "tournament_winrates.png")
