"""Headless smoke & integration tests for the Requirement 3 PyGame GUI."""
from __future__ import annotations

import os

import pygame
import pytest

from tank_battle.core.types import Action
from tank_battle.gui.app import TankBattleApp


@pytest.fixture(autouse=True)
def headless_pygame(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    yield
    pygame.quit()


def test_pygame_gui_initializes_and_renders_ai_vs_ai():
    ext_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "external_agents")
    app = TankBattleApp(
        external_dir=ext_dir,
        initial_p1="heuristic_alphabeta",
        initial_p2="alphabeta",
        initial_map="skirmish",
        initial_depth=2,
    )
    app.render_frame()
    assert app.state.turn == 0

    # Step 2 turns (Player 1 then Player 2)
    app.step_once()
    assert app.state.turn == 1
    assert app.last_metrics[1] is not None

    app.step_once()
    assert app.state.turn == 2
    assert app.last_metrics[2] is not None
    app.render_frame()


def test_pygame_gui_human_and_plugin_integration():
    ext_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "external_agents")
    app = TankBattleApp(
        external_dir=ext_dir,
        initial_p1="human",
        initial_p2="plugin:sample_student_agent",
        initial_map="endgame",
        initial_depth=2,
    )
    assert app.is_human_turn() is True

    # Human executes MOVE_LEFT on Turn 1
    app.step_once(human_action=Action.MOVE_LEFT)
    assert app.state.turn == 1
    assert app.is_human_turn() is False

    # External student plugin executes Turn 2
    app.step_once()
    assert app.state.turn == 2
    app.render_frame()


def test_event_loop_processes_reset_while_a_plugin_decision_is_pending(tmp_path, monkeypatch):
    from threading import Event
    from time import monotonic

    from tank_battle.agents.plugin_loader import TrustedAgentAdapter
    from tank_battle.gui import app as app_module

    (tmp_path / "slow.py").write_text("def get_action(state): return 'STAY'\n", encoding="utf-8")
    started, release = Event(), Event()

    def slow_decision(state):
        started.set()
        release.wait(3)
        return Action.MOVE_RIGHT

    real_build = app_module.build_agent

    def build_test_agent(spec, **kwargs):
        if spec == "plugin:slow":
            return TrustedAgentAdapter("Slow", slow_decision)
        return real_build(spec, **kwargs)

    monkeypatch.setattr(app_module, "build_agent", build_test_agent)
    app = TankBattleApp(str(tmp_path), "plugin:slow", "human", "skirmish", 2)
    previous_session = app.session
    original_position = app.state.tanks[1].pos
    original_render = app.render_frame
    phases = []
    deadline = monotonic() + 2

    def render_and_drive_events():
        original_render()
        assert monotonic() < deadline, "The event loop did not handle and discard the pending turn"
        if not phases and started.is_set():
            assert app.state.turn == 0 and app.worker.busy and not release.is_set()
            phases.append("reset queued")
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
        elif phases == ["reset queued"] and app.session is not previous_session:
            assert app.worker.busy
            phases.append("reset rendered before decision")
            release.set()
        elif len(phases) == 2 and not app.worker.busy and app._requested_setup is None:
            assert app.state.turn == 0 and app.state.tanks[1].pos == original_position
            phases.append("stale decision discarded")
            pygame.event.post(pygame.event.Event(pygame.QUIT))

    monkeypatch.setattr(app, "render_frame", render_and_drive_events)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n))
    try:
        app.run()
    finally:
        release.set()
    assert phases == ["reset queued", "reset rendered before decision", "stale decision discarded"]


def test_unloadable_plugin_keeps_last_valid_match(tmp_path):
    (tmp_path / "broken.py").write_text("def invalid syntax", encoding="utf-8")
    app = TankBattleApp(str(tmp_path), "plugin:broken", "alphabeta", "skirmish", 1)
    assert app.setup.p1 != "plugin:broken"
    assert any("SyntaxError" in message for message in app.action_log)
    app.step_once()
    assert app.state.turn == 1


def test_controller_dropdown_scroll_and_confirm(tmp_path):
    for i in range(15):
        (tmp_path / f"agent{i:02d}.py").write_text("def get_action(state): return 'STAY'")
    app = TankBattleApp(str(tmp_path), initial_depth=5)
    ui = app.sidebar
    for player in ("p1", "p2"):
        ui.click(ui.fields[player].rect.center)
        assert [spec for spec, _ in ui.options] == app.controller_specs
        ui.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=-100))
        app.render_frame()
        ui.click((ui.menu.centerx, ui.menu.bottom - 10))
        assert getattr(app.setup, player) == "plugin:agent14"
    app.step_once()
    assert app.last_metrics[1].chosen_action is Action.STAY


def test_depth_requires_confirmation_and_consumes_game_keys(tmp_path):
    app = TankBattleApp(str(tmp_path), initial_p1="human")
    ui = app.sidebar
    ui.click(ui.fields["depth"].rect.center)
    for invalid in ("", "0", "-2", "2.5", "r"):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DELETE))
        if invalid:
            pygame.event.post(pygame.event.Event(pygame.TEXTINPUT, text=invalid))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert app._process_events()
        assert ui.invalid and app.state.turn == 0 and app.setup.depth == 3
    ui.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="12"))
    assert app.setup.depth == 3
    ui.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_KP_ENTER))
    assert app.setup.depth == app.agents[2].engine.max_depth == 12
    assert app.state.turn == 0
    ui.click(ui.fields["depth"].rect.center)
    ui.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    ui.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert app.setup.depth == 12


def test_animation_uses_actual_endpoints_and_delays_only_visible_damage(tmp_path):
    from tank_battle.core.entities import Bullet
    from tank_battle.core.types import Direction

    app = TankBattleApp(str(tmp_path), initial_p1="human", initial_map="endgame")
    # End the game on microstep two, interrupting a different projectile.
    app.state.tanks[2].row = 2
    app.state.bullets.append(Bullet(2, 5, 0, Direction.RIGHT))
    app.step_once(Action.FIRE)
    anim = app.animation
    survivor, shot = anim.flights
    assert survivor.end == (5, 2) and not survivor.removed
    assert shot.fired and shot.end == (2, 3) and anim.impacts == [shot]
    assert app.state.get_winner() == 1
    snapshot = app.state.to_dict()
    for t in (0, 0.45, 0.9):
        anim.progress = t
        app.arena_renderer.draw(app.screen, app.state, anim)
        assert anim.board(app.state).tanks[2].hp == int(t < anim.arrival(shot))
        assert app.state.to_dict() == snapshot
    app.reset_match()
    assert app.animation is None


def test_movement_clock_pause_and_speed(tmp_path, monkeypatch):
    from math import pi
    from tank_battle.gui.animation import tank_pose

    now = 0
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now)
    app = TankBattleApp(str(tmp_path), initial_p1="human")
    app.toggle_pause()
    app.step_once(Action.MOVE_LEFT)
    anim = app.animation
    pose = tank_pose(anim.before.tanks[1], app.state.tanks[1], 0.5)
    assert pose == pytest.approx((9, 2.5, -3 * pi / 4))
    now = 55
    app.toggle_pause()
    now += 500
    app.render_frame()
    assert anim.progress == pytest.approx(1 / 3)
    app._cycle_speed()
    app.toggle_pause()
    now += anim.duration
    app.render_frame()
    assert app.animation is None


def test_reset_releases_deep_builtin_search(tmp_path):
    app = TankBattleApp(str(tmp_path), initial_p1="minimax", initial_depth=12)
    app.request_step()
    decision = app._decision
    app.render_frame()
    app.reset_match()
    decision.result(timeout=2)
    app._poll_controller()
    assert app.state.turn == 0 and not app.worker.busy
    app._change_setting(depth=1)
    app.request_step()
    app._decision.result(timeout=2)
    app._poll_controller()
    assert app.state.turn == 1 and app.last_metrics[1].depth_reached == 1
