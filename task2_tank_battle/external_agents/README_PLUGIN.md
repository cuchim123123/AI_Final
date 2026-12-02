# External Tank Battle controllers

Place a trusted Python file in `task2_tank_battle/external_agents/`. Press **P** or **Rescan external agents** in the GUI, then cycle the P1 or P2 controller until the filename appears. Files named `_*.py` are skipped. Run a match against any built-in controller or a second plugin. The activity uses the same board rules in the GUI, demo and tournament.

From the repository root, a Python environment with Task 2 dependencies can launch a known controller directly:

```sh
python task2_tank_battle/gui_main.py --p1 human --p2 plugin:sample_student_agent
python task2_tank_battle/main.py demo --p1 heuristic_alphabeta --p2 plugin:sample_student_agent
```

The CLI demo also accepts an absolute `.py` path as a controller spec.

## Define a controller

The shortest contract is a module-level function:

```python
AGENT_NAME = "Student example"

def get_action(state):
    tank = state.tanks[state.current_player]
    return "FIRE" if tank.direction.name == "UP" else "MOVE_UP"
```

Use `get_action(state)` or `choose_action(state)`. The loader first checks for an explicit zero-argument `create_agent()` returning an object with a decision method, then for a module function, then for a locally declared, zero-argument class with a decision method. Prefer a factory when the file contains multiple controller classes or constructors require arguments. The loader creates fresh controller instances for new matches.

Return one of `MOVE_UP`, `MOVE_DOWN`, `MOVE_LEFT`, `MOVE_RIGHT`, `FIRE` or `STAY` as a string or `tank_battle.core.types.Action`. Case-insensitive aliases such as `UP`, `SHOOT` and `WAIT` are supported. An ordinary exception or invalid action uses `STAY` for that turn and reports the failure.

## Choose an observation

By default the argument is an independent `GameState` snapshot. The game advances only the authoritative board after action selection. Snapshots include both tanks, both bases, destructible walls, projectiles, the acting player, and timing information. Object observations expose helpers such as `in_bounds(row, col)` and `is_cell_blocked(row, col)`. An opponent acts after this controller’s one move and projectile updates.

Set `USE_DICT_STATE = True` at module level for a plain, JSON-serializable snapshot. Board size is `width` × `height`. Python keys in `tanks` and `bases` are integer player IDs. `walls` maps `"row,col"` to HP, and `bullets` is an ordered list of owner, row, column and direction records. `turn` counts individual actions. `max_turns` is either the match limit or `None` for a game that ends through destruction.

## Execution and failures

Plugins are Python code running with the host process’s permissions. Use files and dependencies you trust. Snapshot copying protects ordinary board data. The GUI runs imports, initialization and decisions in a single background worker, while PyGame input and drawing stay on the main thread. Pause holds a completed automatic decision and reset discards decisions from the previous match. After reset a new controller operation waits for the occupied worker to finish. There is no execution deadline. CLI and tournament calls wait synchronously for a selected controller.
