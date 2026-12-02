"""Run a console match or Task 2's reproducible experiments."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path

from tank_battle.agents.plugin_loader import PluginLoader
from tank_battle.core.maps import MAPS
from tank_battle.core.state import GameState
from tank_battle.factory import FOUR_REQUIRED_CONFIGS, build_agent
from tank_battle.match import MatchSession

TASK_DIR = Path(__file__).resolve().parent
EXTERNAL_DIR = TASK_DIR / "external_agents"
RESULTS_DIR = TASK_DIR / "results"


def render_ascii_board(state: GameState) -> str:
    """Render the board, drawing tanks and bases above projectiles."""
    board = [[" ." for _ in range(state.width)] for _ in range(state.height)]
    for (row, col), hp in state.walls.items():
        board[row][col] = f"W{hp}"
    for bullet in state.bullets:
        board[bullet.row][bullet.col] = " *"
    for player, base in state.bases.items():
        board[base.row][base.col] = f"B{player}" if base.is_alive else "XX"
    for player, tank in state.tanks.items():
        board[tank.row][tank.col] = f"T{player}" if tank.is_alive else "!!"
    lines = ["   " + " ".join(f"{col:2d}" for col in range(state.width))]
    lines.extend(f"{row:2d} " + " ".join(cells) for row, cells in enumerate(board))
    return "\n".join(lines)


def cmd_demo(args: argparse.Namespace) -> None:
    match = MatchSession(MAPS[args.map](), max_turns=args.max_turns)
    agents = {
        slot: build_agent(spec, depth=args.depth, external_dir=str(EXTERNAL_DIR))
        for slot, spec in ((1, args.p1), (2, args.p2))
    }
    for agent in agents.values():
        agent.reset()
    print(f"{args.map}: P1 {agents[1].name} vs P2 {agents[2].name}")
    while match.outcome is None:
        player = match.state.current_player
        agent = agents[player]
        action = agent.get_action(match.state.clone())
        match.step(action)
        state = match.state
        if args.verbose or state.turn % 5 == 0 or match.outcome is not None:
            metrics = agent.last_metrics
            timing = f" ({metrics.elapsed_s * 1000:.1f} ms)" if metrics else ""
            print(f"Ply {state.turn:3d} | P{player} {action.value}{timing}")
    outcome = match.outcome
    result = f"P{outcome.winner} wins" if outcome.winner else "Draw"
    print(render_ascii_board(match.state))
    print(f"{result} after {match.state.turn} plies ({outcome.reason}).")


def cmd_benchmark(args: argparse.Namespace) -> None:
    from tank_battle.experiments.benchmark_runner import TACTICAL_ABLATION, SearchBenchmark
    from tank_battle.experiments.metadata import write_manifest
    from tank_battle.experiments.plotting import plot_ablation, plot_search_benchmarks

    out = args.out.resolve()
    runner = SearchBenchmark(args.scenarios, args.depths, args.trials, args.seed)
    summary = runner.run(out / "search_benchmark.csv", out / "search_benchmark_trials.csv")
    plot_search_benchmarks(summary, out)
    ablation = SearchBenchmark(
        args.scenarios, args.depths, args.trials, args.seed, variants=TACTICAL_ABLATION
    )
    ablation_summary = ablation.run(out / "search_ablation.csv", out / "search_ablation_trials.csv")
    plot_ablation(ablation_summary, out)
    write_manifest(out / "benchmark_manifest.json", {
        "experiment": "fixed-depth factorial comparison and tactical ablation",
        "scenarios": list(runner.scenarios),
        "depths": list(runner.depths),
        "trials": runner.trials,
        "warmups_per_cell": 1,
        "variant_order_seed": runner.seed,
        "max_turns": None,
        "history_policy": None,
        "time_scope": "search invocation, excluding root clone and engine construction",
        "variants": [asdict(variant) for variant in runner.variants],
        "ablation_variants": [asdict(variant) for variant in ablation.variants],
    })
    print(f"Saved {len(summary)} comparison rows and {len(ablation_summary)} ablation rows to {out}.")


def cmd_tournament(args: argparse.Namespace) -> None:
    from tank_battle.experiments.metadata import write_manifest
    from tank_battle.experiments.plotting import plot_tournament_summary
    from tank_battle.experiments.tournament import TournamentRunner

    out = args.out.resolve()
    specs = list(FOUR_REQUIRED_CONFIGS)
    if args.include_optimized:
        specs.append("heuristic_alphabeta_optimized")
    if args.include_plugins:
        specs.extend(sorted(PluginLoader.discover_directory(str(EXTERNAL_DIR))))
    runner = TournamentRunner(specs, args.depth, args.maps, args.max_turns, str(EXTERNAL_DIR))
    matches, summary = runner.run_round_robin(
        out / "tournament_matches.csv", out / "tournament_summary.csv", out / "tournament_turns.csv"
    )
    plot_tournament_summary(summary, out)
    write_manifest(out / "tournament_manifest.json", {
        "experiment": "one game per ordered pair per map",
        "maps": list(runner.map_keys),
        "agent_specs": list(runner.agent_specs),
        "depth": runner.depth,
        "max_turns": runner.max_turns,
        "at_turn_limit": "draw if every tank and base remains operational",
        "time_scope": "snapshot clone and controller decision, excluding transition and rendering",
    })
    print(summary[["display_name", "wins", "draws", "losses", "win_rate_pct", "points_pct"]].to_string(index=False))
    print(f"Saved outcomes for {len(matches)} matches and per-turn records to {out}.")


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    from tank_battle.experiments.scenarios import BENCHMARK_SCENARIOS

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser("demo", help="Play a match in the terminal")
    demo.add_argument("--p1", default="heuristic_alphabeta_optimized", help="Player 1 controller")
    demo.add_argument("--p2", default="alphabeta", help="Player 2 controller")
    demo.add_argument("--map", default="skirmish", choices=MAPS)
    demo.add_argument("--depth", type=positive_int, default=3)
    demo.add_argument("--max-turns", type=positive_int, help="Optional draw cutoff in plies")
    demo.add_argument("--verbose", action="store_true")
    demo.set_defaults(func=cmd_demo)

    bench = commands.add_parser("benchmark", help="Run the four-way comparison and tactical ablation")
    bench.add_argument("--scenarios", nargs="+", choices=BENCHMARK_SCENARIOS, default=list(BENCHMARK_SCENARIOS))
    bench.add_argument("--depths", nargs="+", type=positive_int, default=[1, 2, 3, 4])
    bench.add_argument("--trials", type=positive_int, default=7)
    bench.add_argument("--seed", type=int, default=7307, help="Seed for interleaved configuration order")
    bench.add_argument("--out", type=Path, default=RESULTS_DIR, help="Output directory")
    bench.set_defaults(func=cmd_benchmark)

    tournament = commands.add_parser("tournament", help="Run a seat-swapped round robin")
    tournament.add_argument("--depth", type=positive_int, default=3)
    tournament.add_argument("--maps", nargs="+", choices=MAPS, default=["skirmish", "standard", "fortress"])
    tournament.add_argument("--max-turns", type=positive_int, default=100, help="Shared draw cutoff in plies")
    tournament.add_argument("--include-plugins", action="store_true", help="Add discovered trusted student plugins")
    tournament.add_argument("--include-optimized", action="store_true", help="Add the tuned Alpha-Beta preset")
    tournament.add_argument("--out", type=Path, default=RESULTS_DIR, help="Output directory")
    tournament.set_defaults(func=cmd_tournament)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
