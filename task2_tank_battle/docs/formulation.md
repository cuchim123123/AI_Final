# Task 2 — Tank Battle formulation

## Game model

Tank Battle is a deterministic, two-player, perfect-information, zero-sum game. The game is specified by an initial state, the player to act, available actions, a transition function, terminal states and a utility. Player 1 maximizes the utility defined below. Player 2 minimizes it and has utility equal to its negative.

The state is `s = (W, H, T₁, T₂, B₁, B₂, M, L, p, t, h)`. `W` and `H` are the grid dimensions. A tank `Tᵢ` has a position, a cardinal facing and HP. A base `Bᵢ` has a position and HP. `M` maps each remaining brick cell to HP. `L` is a list of bullets, each with an owner, position and direction. `p` is the current player, `t` counts completed plies and `h` is an optional shared match limit. Standard play has no limit. Player 1 moves first on the supplied openings. Events used for rendering do not enter the game model.

| Entity | Starting HP | Damage per hit |
|---|---:|---:|
| Tank | 6 | 1 |
| Base | 9 | 1 |
| Brick wall | 3 | 1 |

Custom tactical scenarios start at specified midgame HP and projectile positions. The ordinary arenas start at full HP.

## Actions and transition

The assignment uses “game cycle” for the turn update. Here one cycle is one ply, which allows alternating MAX and MIN decisions. Two plies give one action to each player.

1. Apply one of `MOVE_UP`, `MOVE_DOWN`, `MOVE_LEFT`, `MOVE_RIGHT`, `FIRE`, or `STAY` to the current tank. Movement sets the facing and attempts one cell. A boundary, brick, live tank or live base blocks the attempted move and the new facing remains. FIRE starts a bullet at the tank's cell in its current direction. STAY leaves position and orientation unchanged.
2. Advance all bullets, including a fresh shot, one cell at a time for up to three microsteps. Remove shots that leave the board. A shot entering a brick, live tank or live base applies one damage and stops. This includes friendly entities. Bullets pass each other. All shots arriving in the same microstep encounter the blockers present at its start, so destroying a wall does not let another shot through it at that instant. Remove destroyed walls before the next microstep. Evaluate destruction after each microstep and skip further microsteps once a side loses its tank or base.
3. Count the completed ply and pass control to the other player. For example, on an empty ray a shot travels from row 8 to 5 during the firing ply and from 5 to 2 during the opponent's next ply.

The six commands are available at every live state. Collision uses destinations after the active tank's action. It resolves projectiles together at each microstep. If both sides lose an entity during the same microstep, the game draws. Destroying only one side's tank or base wins immediately for the other side.

Tournaments can set a common administrative horizon `h`. At `t ≥ h` with both sides still operational, the result is a draw independent of remaining HP. A destruction on the final allowed ply takes precedence. Search sees the same limit as both competitors.

## Utility and search

Let `m(t) = 9000 + 1000 / (1 + t)`, where `t` is the completed ply when play ends. The terminal utility for Player 1 is `U₁(s) = m(t)` for a Player 1 win, `−m(t)` for a Player 2 win and zero for a draw. `U₂(s) = −U₁(s)`. Within wins the search prefers earlier victory. Within unavoidable losses it prefers to survive longer. Every terminal win has a larger magnitude than any nonterminal estimate.

For `d` remaining plies the search uses this recurrence:

```text
V(s,d) = U₁(s)                          if s is terminal
       = cutoff(s)                      if d = 0 and s is live
       = maxₐ V(Result(s,a),d−1)         if Player 1 acts
       = minₐ V(Result(s,a),d−1)         if Player 2 acts
```

All four presets use the same legal tree. Plain Minimax explores it to the chosen depth or an earlier terminal state. Classic Minimax and classic Alpha-Beta use a neutral cutoff of zero on unresolved leaves. They therefore recognize wins and losses within the horizon but have no positional estimate beyond it. Heuristic Minimax and heuristic Alpha-Beta use the tactical estimate below. Alpha-Beta eliminates siblings whose value cannot improve the decision within the current search window. It preserves the fixed-depth value. At the root every search resolves equal values by action enumeration order: UP, DOWN, LEFT, RIGHT, FIRE, STAY.

| Configuration | Nonterminal cutoff | Alpha-Beta |
|---|---|---|
| `minimax` | 0 | Off |
| `alphabeta` | 0 | On |
| `heuristic_minimax` | Tactical | Off |
| `heuristic_alphabeta` | Tactical | On |

The separate optimized preset adds tactical ordering below the root and a transposition table. The table keys by complete board, turn, any cap and exact remaining depth. Exact entries can return their values. Lower bounds can cut off only when they reach beta, and upper bounds only when they reach alpha. Entries that cannot resolve the window can supply ordering hints. The table is cleared between decisions. The optimized preset uses the same evaluator and chooses the same fixed-depth action as heuristic Minimax under the common tie policy.

The optional time budget checks before root expansion, at bounded intervals inside the search and before accepting a completed result. Iterative deepening retains the last completed result. When no depth completes, the fallback is STAY and the root estimate. Benchmark decisions use complete fixed depths without a time budget.

## Tactical estimate

Let `D(x,y)` denote Manhattan distance. For a live position the search evaluates

```text
clip(240 × (T₁.hp − T₂.hp) + 220 × (B₁.hp − B₂.hp)
     + offense₁ − offense₂ + projectile_pressure, −5000, 5000)
```

Each side’s offense combines base approach `−9D(Tᵢ,Bⱼ) − 11 min(|Δr|, |Δc|)` and two cardinal lanes, one to the opposing base and one to the opposing tank. A non-aligned target or an intervening tank/base has lane value zero. Otherwise the lane value is `w × a / (1 + 0.10d + 0.60b)`, where `w = 48` for a base or `20` for a tank, `a = 1.8` when the tank is aimed at the target and 1 otherwise, `d` is distance, and `b` is intervening brick HP. An aimed, open target within three cells for the player to act adds 60, plus 630 if the target has 1 HP.

Projectile pressure traces at most six cells per bullet. On the current board, the first brick or occupied cell ends the hit forecast. Rays passing through the active tank also contribute to its legal-movement danger map because that tank can vacate the cell. For immediate impacts (cells 1–3), base damage is valued at 130 per applicable hit, unavoidable tank damage at 145, and avoidable tank pressure at 38. Projected lethal immediate damage to a base or an unavoidable tank adds 630. The dodge calculation compares staying with each vacant neighbor and uses the smallest projected incoming count. For cells 4–6 the first base or tank impact adds half of 130 or 38 respectively. Impacts on Player 2's entities contribute positively, and those on Player 1's negatively. A projected wall breach is valued for the shooter at −12 within distance two of its own base, +20 within distance two of the opposing base, or +3 elsewhere, with a half weight for cells 4–6. The hit forecasts approximate future positioning. Only the transition engine and recursive search resolve actual damage, moving blockers and early termination.

See the [controlled trials](../results/search_benchmark_trials.csv), the [results directory](../results/) and the [reproduction commands](../README.md) for measured performance. Node counts measure recursive calls, including repeated states and cache returns. Skipped siblings count direct children skipped at Alpha-Beta cutoffs. The percentage reduction compares calls with a matched unpruned evaluator at the same root and depth.
