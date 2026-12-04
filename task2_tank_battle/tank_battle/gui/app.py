"""PyGame input and rendering coordinator for Tank Battle."""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, replace
from time import perf_counter

import pygame

from ..agents.base import BaseAgent
from ..agents.plugin_loader import PluginLoader, normalize_action
from ..core.maps import MAPS
from ..core.state import GameState
from ..core.types import Action, SearchMetrics
from ..factory import SEARCH_CONFIGS, build_agent
from ..match import MatchSession
from .animation import TurnAnimation
from .renderer import ArenaRenderer, BG_COLOR
from .sidebar import Sidebar
from .worker import ControllerWorker

_SPEEDS = (("1× (3 t/s)", 330), ("2× (6 t/s)", 165), ("4× (12 t/s)", 80), ("Max", 15))
_HUMAN_KEYS = {
    pygame.K_w: Action.MOVE_UP, pygame.K_UP: Action.MOVE_UP,
    pygame.K_s: Action.MOVE_DOWN, pygame.K_DOWN: Action.MOVE_DOWN,
    pygame.K_a: Action.MOVE_LEFT, pygame.K_LEFT: Action.MOVE_LEFT,
    pygame.K_d: Action.MOVE_RIGHT, pygame.K_RIGHT: Action.MOVE_RIGHT,
    pygame.K_f: Action.FIRE, pygame.K_RETURN: Action.FIRE,
    pygame.K_q: Action.STAY,
}
Agents = dict[int, BaseAgent | None]
Decision = tuple[Action, SearchMetrics | None]


@dataclass(frozen=True)
class MatchSetup:
    p1: str
    p2: str
    map_key: str
    depth: int

    @property
    def includes_plugin(self) -> bool:
        return any(spec.startswith("plugin:") or spec.endswith(".py") for spec in (self.p1, self.p2))


class TankBattleApp:
    """Keep input and rendering on the PyGame thread and wait for no agent decision."""

    def __init__(
        self,
        external_dir: str = "external_agents",
        initial_p1: str = "heuristic_alphabeta_optimized",
        initial_p2: str = "alphabeta",
        initial_map: str = "standard",
        initial_depth: int = 3,
        *,
        defer_plugin_load: bool = False,
    ) -> None:
        pygame.init()
        self.screen = pygame.display.set_mode((1180, 740))
        pygame.display.set_caption("Task 2 Tank Battle")
        self.clock = pygame.time.Clock()

        self.external_dir = external_dir
        self.controller_specs = self._discover()
        self.speed_idx = 1
        self.running_sim = False
        self.last_step_tick = pygame.time.get_ticks()
        self.worker = ControllerWorker()
        self._event_loop_active = False
        self._requested_setup: MatchSetup | None = None
        self._load_job: tuple[MatchSetup, Future[Agents]] | None = None
        self._decision: Future[Decision] | None = None
        self._manual_step = False

        starting_setup = MatchSetup(initial_p1, initial_p2, initial_map, initial_depth)
        if initial_map not in MAPS or type(initial_depth) is not int or initial_depth < 1:
            raise ValueError("Choose a known map and a positive integer search depth")
        self._start_match(replace(starting_setup, p1="heuristic_alphabeta", p2="alphabeta"))
        if defer_plugin_load and starting_setup.includes_plugin:
            self._requested_setup = starting_setup
        else:
            self._apply_setup(starting_setup)

        self.arena_renderer = ArenaRenderer(pygame.Rect(16, 16, 700, 708))
        self.sidebar = Sidebar(pygame.Rect(730, 16, 435, 708), {
            "p1": lambda: self._open_controller("p1"),
            "p2": lambda: self._open_controller("p2"),
            "depth": self._edit_depth,
            "map": self._cycle_map,
            "pause": self.toggle_pause,
            "step": self.request_step,
            "reset": self.reset_match,
            "speed": self._cycle_speed,
            "plugins": self.reload_plugins,
        })

    @property
    def state(self) -> GameState:
        return self.session.state

    def _discover(self) -> list[str]:
        return [*SEARCH_CONFIGS, "human", "random", *PluginLoader.discover_directory(self.external_dir)]

    def _load_agents(self, setup: MatchSetup) -> Agents:
        agents: Agents = {}
        for player, spec in enumerate((setup.p1, setup.p2), start=1):
            agent = None
            if spec != "human":
                try:
                    agent = build_agent(spec, depth=setup.depth, external_dir=self.external_dir)
                    agent.reset()
                except (Exception, SystemExit, KeyboardInterrupt) as error:
                    raise ValueError(f"P{player} {spec} could not load: {type(error).__name__}: {error}") from error
            agents[player] = agent
        return agents

    def _start_match(self, setup: MatchSetup, agents: Agents | None = None) -> None:
        self.agents = self._load_agents(setup) if agents is None else agents
        self.setup = setup
        self.session = MatchSession(MAPS[setup.map_key]())
        self.animation: TurnAnimation | None = None
        self.last_metrics: dict[int, SearchMetrics | None] = {1: None, 2: None}
        self.action_log = [f"Match ready on {setup.map_key} (depth {setup.depth})."]
        self.running_sim = False
        self._decision = None
        self._manual_step = False

    def _apply_setup(self, setup: MatchSetup) -> None:
        self.worker.discard_decision()
        self.running_sim = False
        self._decision = None
        self._manual_step = False
        self._requested_setup = None
        if self._event_loop_active and setup.includes_plugin:
            self._requested_setup = replace(setup)
            return
        try:
            self._start_match(setup)
        except ValueError as error:
            self.action_log.append(str(error))

    def reload_plugins(self, reset_match: bool = True) -> None:
        """Rescan the shared directory, preserving selections by controller key."""
        self.controller_specs = self._discover()
        self.sidebar.focus = None
        if reset_match:
            self.reset_match()

    def _change_setting(self, **changes) -> None:
        setup = self._requested_setup or self.setup
        updated = replace(setup, **changes)
        if updated != setup:
            self._apply_setup(updated)

    def _open_controller(self, player: str) -> None:
        setup = self._requested_setup or self.setup
        options = {spec: self._label(spec) for spec in self.controller_specs}
        selected = getattr(setup, player)
        options.setdefault(selected, self._label(selected))
        self.sidebar.open_choices(player, options, selected, lambda spec: self._change_setting(**{player: spec}))

    def _edit_depth(self) -> None:
        depth = (self._requested_setup or self.setup).depth
        self.sidebar.edit_depth(depth, lambda value: self._change_setting(depth=value))

    def _cycle_map(self) -> None:
        setup = self._requested_setup or self.setup
        maps = tuple(MAPS)
        self._apply_setup(replace(setup, map_key=maps[(maps.index(setup.map_key) + 1) % len(maps)]))

    def _cycle_speed(self) -> None:
        self.speed_idx = (self.speed_idx + 1) % len(_SPEEDS)
        if self.animation:
            self.animation.advance(pygame.time.get_ticks())
            self.animation.duration = self._animation_duration()

    def _animation_duration(self) -> int:
        # Allow two display frames at Max without holding up the next decision.
        return max(32, _SPEEDS[self.speed_idx][1])

    def toggle_pause(self) -> None:
        if self.session.outcome is None and self._requested_setup is None:
            self.running_sim = not self.running_sim
            self.last_step_tick = pygame.time.get_ticks()
            if self.animation:
                self.animation.advance(self.last_step_tick)
                self.animation.paused = not self.running_sim

    def reset_match(self) -> None:
        """Discard pending turns and start again with fresh controllers."""
        self.sidebar.focus = None
        self._start_match(self.setup, self.agents)
        self._apply_setup(self.setup)

    def is_human_turn(self) -> bool:
        return self.session.outcome is None and self.agents[self.state.current_player] is None

    @staticmethod
    def _decide(agent: BaseAgent, state: GameState) -> Decision:
        start = perf_counter()
        try:
            return normalize_action(agent.get_action(state)), agent.last_metrics
        except (Exception, SystemExit, KeyboardInterrupt) as error:
            return Action.STAY, SearchMetrics(
                algorithm=agent.name,
                chosen_action=Action.STAY,
                score=0.0,
                depth_reached=0,
                nodes_explored=0,
                time_s=perf_counter() - start,
                extra={"agent_error": f"{type(error).__name__}: {error}", "external": True},
            )

    def step_once(self, human_action: Action | None = None) -> None:
        """Step synchronously for tests and scripts. The interactive loop queues AI work."""
        if self.session.outcome or self._requested_setup is not None or self._decision is not None:
            return
        player = self.state.current_player
        agent = self.agents[player]
        if agent is not None:
            if not self.worker.busy:
                self._apply_decision(*self._decide(agent, self.state.clone()))
        elif human_action is not None:
            self._apply_decision(human_action, SearchMetrics(
                algorithm="Human",
                chosen_action=human_action,
                score=0.0,
                depth_reached=0,
                nodes_explored=0,
                extra={"human": True},
            ))

    def _apply_decision(self, action: Action, metrics: SearchMetrics | None) -> None:
        player = self.state.current_player
        before = self.state.clone()
        advanced = self.state.bullets
        self.session.step(action, record_events=True)
        self.last_metrics[player] = metrics
        elapsed = f" ({metrics.time_s * 1000:.1f} ms)" if metrics else ""
        self.action_log.append(f"T{self.state.turn:03d} P{player} {action.value}{elapsed}")
        if metrics is not None and metrics.extra.get("agent_error"):
            self.action_log.append(f"P{player} fallback — {metrics.extra['agent_error']}")
        outcome = self.session.outcome
        if outcome is not None:
            self.running_sim = False
            self.action_log.append(f"Player {outcome.winner} wins" if outcome.winner else "Draw")
        self.action_log = self.action_log[-6:]
        self.last_step_tick = pygame.time.get_ticks()
        self.animation = TurnAnimation(
            before, self.state, advanced, action, self.last_step_tick, self._animation_duration(),
        )

    def request_step(self) -> None:
        """Allow one AI turn, including while paused."""
        if not self.is_human_turn() and self.session.outcome is None:
            self._manual_step = True
            self._poll_controller()

    def _poll_controller(self) -> None:
        if self._load_job is not None and self._load_job[1].done():
            setup, job = self._load_job
            self._load_job = None
            if self._requested_setup is setup:
                self._requested_setup = None
                try:
                    self._start_match(setup, job.result())
                except ValueError as error:
                    self.action_log.append(str(error))

        if self._requested_setup is not None:
            if not self.worker.busy:
                setup = self._requested_setup
                self._load_job = setup, self.worker.submit(lambda: self._load_agents(setup))
            return

        agent = self.agents[self.state.current_player]
        if self.session.outcome or agent is None:
            return
        due = pygame.time.get_ticks() - self.last_step_tick >= _SPEEDS[self.speed_idx][1]
        may_step = self._manual_step or self.running_sim and due
        if self._decision is not None:
            if may_step and self._decision.done():
                decision = self._decision.result()
                self._decision = None
                self._manual_step = False
                self._apply_decision(*decision)
            return

        if not self.worker.busy and (self._manual_step or self.running_sim):
            snapshot = self.state.clone()
            self._decision = self.worker.decide(agent, lambda: self._decide(agent, snapshot))

    @staticmethod
    def _label(spec: str) -> str:
        if spec in SEARCH_CONFIGS:
            return SEARCH_CONFIGS[spec].display_name
        if spec in ("human", "random"):
            return spec.title()
        return spec

    def render_frame(self) -> None:
        self.screen.fill(BG_COLOR)
        if self.animation:
            self.animation.advance(pygame.time.get_ticks())
            if self.animation.progress >= 1:
                self.animation = None
        self.arena_renderer.draw(self.screen, self.state, self.animation)
        setup = self._requested_setup or self.setup
        labels = {
            "p1": f"P1   {self._label(setup.p1)}",
            "p2": f"P2   {self._label(setup.p2)}",
            "depth": str(setup.depth),
            "map": f"Map {setup.map_key}",
            "pause": "Pause [Space]" if self.running_sim else "Start / Resume [Space]",
            "step": "Step [N]",
            "reset": "Reset [R]",
            "speed": _SPEEDS[self.speed_idx][0],
            "plugins": "Rescan external agents [P]",
        }
        if self._requested_setup is not None:
            status = "Loading selected controllers…"
        elif self.is_human_turn():
            status = f"P{self.state.current_player}   WASD/Arrows move   F/Enter fire   Q stay"
        elif self._decision is not None and (not self._decision.done() or not self.running_sim):
            status = "Calculating…" if self.running_sim or self._manual_step else "Paused"
        elif self.worker.busy:
            status = "Waiting for previous controller…"
        else:
            status = f"Turn {self.state.turn}   Player {self.state.current_player}"
        self.sidebar.draw(self.screen, self.state, labels, status, self.last_metrics, self.action_log, self.running_sim)
        pygame.display.flip()

    def run(self) -> None:
        self._event_loop_active = True
        try:
            while self._process_events():
                self._poll_controller()
                self.render_frame()
                self.clock.tick(60)
        finally:
            self.worker.discard_decision()
            self._event_loop_active = False
            self._decision = None
            self._requested_setup = None
            self._load_job = None
            pygame.quit()

    def _process_events(self) -> bool:
        commands = {
            pygame.K_SPACE: self.toggle_pause,
            pygame.K_n: self.request_step,
            pygame.K_r: self.reset_match,
            pygame.K_p: self.reload_plugins,
        }
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if self.sidebar.handle_event(event):
                continue
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.sidebar.click(event.pos)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False
                if event.key in commands:
                    commands[event.key]()
                elif event.key in _HUMAN_KEYS and self.is_human_turn():
                    self.step_once(_HUMAN_KEYS[event.key])
        return True
