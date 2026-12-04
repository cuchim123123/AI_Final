"""Presentation of a completed turn. No animation frame advances the game."""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, pi

from ..core.entities import Bullet, Tank
from ..core.state import GameState
from ..core.types import Action, DAMAGE_PER_HIT


def tank_pose(start: Tank, end: Tank, progress: float) -> tuple[float, float, float]:
    t = progress * progress * (3 - 2 * progress)
    angle = atan2(*start.direction.delta)
    rotation = (atan2(*end.direction.delta) - angle + pi) % (2 * pi) - pi
    return (
        start.row + (end.row - start.row) * t,
        start.col + (end.col - start.col) * t,
        angle + rotation * t,
    )


@dataclass(frozen=True)
class Flight:
    start: Bullet
    end: tuple[int, int]
    steps: int
    removed: bool
    fired: bool


class TurnAnimation:
    def __init__(
        self, before: GameState, after: GameState, advanced: list[Bullet], action: Action,
        now: int, duration: int,
    ) -> None:
        self.before = before
        self.progress = 0.0
        self.tick = now
        self.duration = duration
        self.paused = False
        self.flights: list[Flight] = []
        # The in-place step appends fresh shots to the original list, moves
        # each object to its actual endpoint, then replaces the survivor list.
        survivors = {id(b) for b in after.bullets}
        for i, shot in enumerate(advanced):
            fired = i == len(before.bullets)
            if fired:
                tank = before.tanks[before.current_player]
                start = Bullet(tank.player_id, tank.row, tank.col, tank.direction)
            else:
                start = before.bullets[i]
            steps = abs(shot.row - start.row) + abs(shot.col - start.col)
            self.flights.append(Flight(start, shot.pos, steps, id(shot) not in survivors, fired))

        self.move_end = 0.4 if self.flights and action.direction else 1.0
        self.flight_start = self.move_end if action.direction else 0.0
        self.max_steps = max((f.steps for f in self.flights), default=0)
        self.impacts = sorted(
            (f for f in self.flights if f.removed and after.in_bounds(*f.end)),
            key=lambda f: f.steps,
        )
        self.flight_end = 0.78 if self.impacts else 1.0

    def advance(self, now: int) -> None:
        if not self.paused:
            self.progress = min(1.0, self.progress + (now - self.tick) / self.duration)
        self.tick = now

    def arrival(self, flight: Flight) -> float:
        return self.flight_start + (self.flight_end - self.flight_start) * flight.steps / self.max_steps

    def board(self, after: GameState) -> GameState:
        """Show pre-impact HP until each recorded hit arrives on screen."""
        if not self.impacts or self.progress >= self.flight_end:
            return after
        view = after.clone()
        view.walls = self.before.walls.copy()
        for side in view.tanks:
            view.tanks[side].hp = self.before.tanks[side].hp
            view.bases[side].hp = self.before.bases[side].hp
        events = (e for e in after.events if e["type"].startswith("hit_"))
        for flight, event in zip(self.impacts, events):
            if self.progress < self.arrival(flight):
                break
            pos = event["pos"]
            if event["type"] == "hit_wall":
                if event["destroyed"]:
                    view.walls.pop(pos, None)
                elif pos in view.walls:
                    view.walls[pos] -= DAMAGE_PER_HIT
            else:
                entities = view.tanks if event["type"] == "hit_tank" else view.bases
                entities[event["player_id"]].hp = event["hp"]
        return view
