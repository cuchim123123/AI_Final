# Task 2 — Adversarial Search Tank Battle

Turn-based Tank Battle with four controlled Minimax configurations, an optimized search preset, a PyGame arena and a Python plugin interface. The GUI, CLI, experiments and search share one transition function.

## Run Task 2

Use CPython 3.11. The Task 2 requirements pin the direct dependencies. The root requirements also install dependencies for the other assignments.

On macOS or another POSIX shell, from the repository root:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r task2_tank_battle/requirements.txt
python -m pytest task2_tank_battle/tests -q
python task2_tank_battle/gui_main.py
```

On Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r task2_tank_battle/requirements.txt
.\.venv\Scripts\python -m pytest task2_tank_battle/tests -q
.\.venv\Scripts\python task2_tank_battle\gui_main.py
```

The pinned Task 2 environment resolved to binary wheels for CPython 3.11 on Intel macOS 13. The published experiment evidence identifies the actual test host. Native Intel Ventura GUI operation requires a run on that target.

## Rules and controls

Each player has one tank and one base. In one cycle the active player issues one command, each projectile advances up to three cells with a collision check after each cell, then the other player acts. Tanks move up to one cardinal cell, fire in their current facing, or stay. A blocked movement attempt changes the facing in place. Each hit subtracts one HP from the first wall, tank or base encountered. Standard HP is 6 for tanks, 9 for bases and 3 for walls. The first destruction of a tank or base ends the game. Destruction on both sides in the same projectile microstep produces a draw.

In the GUI, use the two controller selectors for Human, Random, one of the four search presets, the optimized preset, or a discovered plugin. Change the depth, arena, and speed in the sidebar. Space starts or pauses automatic AI turns, N steps one AI turn, R resets, and P rescans external agents. Human input uses WASD or arrows to move, F or Enter to fire, and Q to stay. See the [formulation](docs/formulation.md) for the exact state and evaluator.

Open either controller dropdown and click an option, or use the arrow keys and Enter. Scroll to see additional plugins. Click **Depth (ply)**, type a positive integer and press Enter or click the checkmark to apply it. Escape or clicking outside the field cancels the edit. Changing a controller or depth starts a fresh match. Larger depths can take much longer to search. Reset or change the setup to discard a pending built-in search.

## External controllers

Place a trusted Python module in `external_agents/`, then press P and select it in either controller slot. The [plugin guide](external_agents/README_PLUGIN.md) specifies the supported class and function entries, snapshot fields, failure behavior and the sample plugin. Students can use the same snapshot and action protocol through the CLI. A copied board is provided on every decision. PyGame applies completed decisions only to the match and ply that requested them.

## Reproduce the experiments

Run these commands from the repository root.

```text
python task2_tank_battle/main.py benchmark --depths 1 2 3 4 --trials 7 --seed 7307
python task2_tank_battle/main.py tournament --depth 3 --maps skirmish standard fortress --max-turns 100
```

Use `--out` to write to a separate directory. The search benchmark compares exactly two factors, tactical cutoff and Alpha-Beta, on matched states and depths. A separate tactical ablation measures move ordering and caching. Search runs are warmed, then interleaved in seeded order. Individual trials are retained. Node counts refer to visited recursive calls. Count summaries and selected moves can be reproduced independently of wall-clock measurements.

The round robin alternates seats for every pair on each map. Every competitor sees the same board, rules, termination limit and initial position. A live board at the tournament limit draws. The scoreboard gives both wins per game and points per game, where a draw is worth half a point. Tournament outcomes measure these maps, controllers and depths. Decision times do not certify a display frame rate.

See [generated results](results/) for CSVs, plots, and run metadata.

## Published results

The Windows x64 run used CPython 3.11.9 on an AMD Ryzen 7 5800H. It contains 784 measured factorial trials, 980 measured ablation trials and 36 matches with 2,004 recorded decisions. The [benchmark manifest](results/benchmark_manifest.json) and [tournament manifest](results/tournament_manifest.json) record the settings, versions and source fingerprint.

At depth four across the seven positions, classic Alpha-Beta reduced total visited calls from **8,406 to 908** (89.2%). Tactical Alpha-Beta reduced calls from **8,406 to 1,857** (77.9%). Both pairs returned identical scores and moves for every matched benchmark case. The unweighted mean of the seven scenario medians was **34.22 ms** for full-width tactical search and **7.47 ms** for tactical Alpha-Beta. These are search-only timings from this host.

| Tactical depth-four configuration | Total visited calls | Mean of the scenario medians |
|---|---:|---:|
| Full-width Minimax | 8,406 | 34.21 ms |
| Alpha-Beta only | 1,857 | 7.50 ms |
| Alpha-Beta with ordering | 1,352 | 8.42 ms |
| Alpha-Beta with caching | 1,618 | 7.38 ms |
| Alpha-Beta with ordering and caching | 1,156 | 7.65 ms |

The separate ablation preserved fixed-depth decisions. The combined switches cut another **37.7%** of visits relative to Alpha-Beta alone. Their additional wall-clock cost and benefit vary by position. In this run the combination gave the lowest visit count but did not lower the mean decision time relative to tactical Alpha-Beta alone. See the [search comparison](results/search_benchmark.csv) and the [ablation](results/search_ablation.csv).

On the delayed-evasion position at depth one, the classic presets chose `MOVE_DOWN`, which leaves the tank vulnerable to a loss on the opponent's ply. The tactical presets chose `MOVE_LEFT`, a safe move against every immediate reply. At depth three on the three tournament maps, both tactical configurations won all 24 games against the classic configurations combined. Each tactical preset scored **13 wins, 4 draws and 1 loss** overall, giving a **72.22%** win rate and **83.33%** of available points. Of the 36 games, 26 ended by destruction and 10 by the shared 100-ply draw limit. Since matched Alpha-Beta and Minimax choose the same actions, their games against identical opponents are repeated policies. This run demonstrates gains on the tested positions and maps against the classic cutoff baseline. It provides no estimate of tournament strength against a broader set of opponents. See the [tournament records](results/tournament_matches.csv) and [standings](results/tournament_summary.csv).

## Implementation layout

- `tank_battle/core/` defines entities, board state, maps and the shared transition.
- `tank_battle/match.py` owns a live board and exposes its outcome to match drivers.
- `tank_battle/search/` implements search, evaluation, move ordering and caching.
- `tank_battle/agents/` and `factory.py` compose built-in and external strategies.
- `tank_battle/experiments/` schedules the benchmark and tournament and generates charts.
- `tank_battle/gui/` keeps input and rendering on the PyGame thread and coordinates worker decisions.
- `tests/` covers game rules, search exactness, tournament scoring, plugins and GUI behavior.
