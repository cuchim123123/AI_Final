"""Regression tests for the rules shared by search, GUI and experiments."""
import json

import pytest

from tank_battle.core import Action, Base, Bullet, Direction, GameState, MapBuilder, Tank, TransitionEngine
from tank_battle.core.maps import MAPS
from tank_battle.match import MatchSession


def open_board() -> GameState:
    return GameState(
        15, 7,
        tanks={1: Tank(1, 3, 0, Direction.RIGHT), 2: Tank(2, 0, 14, Direction.LEFT)},
        bases={1: Base(1, 6, 0), 2: Base(2, 0, 0)},
        walls={},
    )


@pytest.mark.parametrize("action", [Action.MOVE_UP, Action.MOVE_DOWN, Action.MOVE_LEFT, Action.MOVE_RIGHT])
def test_movement_sets_facing_and_advances_only_the_acting_tank(action):
    state = open_board()
    state.tanks[1].col = 4
    dr, dc = action.direction.delta
    successor = TransitionEngine.apply_action(state, action)
    assert successor.tanks[1].pos == (3 + dr, 4 + dc)
    assert successor.tanks[1].direction is action.direction
    assert successor.tanks[2] == state.tanks[2]
    assert (successor.turn, successor.current_player) == (1, 2)
    assert state.tanks[1].pos == (3, 4)


def test_firing_again_keeps_the_first_projectile_and_advances_each_ply():
    state = open_board()
    match = MatchSession(state)
    match.step(Action.FIRE)
    assert [bullet.pos for bullet in state.bullets] == [(3, 3)]
    match.step(Action.STAY)
    assert [bullet.pos for bullet in state.bullets] == [(3, 6)]
    assert state.can_fire(1)
    match.step(Action.FIRE)
    assert [bullet.pos for bullet in state.bullets] == [(3, 9), (3, 3)]


def test_blocked_move_rotates_and_all_commands_remain_available():
    state = open_board()
    assert TransitionEngine.get_legal_actions(state) == list(Action)
    TransitionEngine.apply_action_inplace(state, Action.MOVE_LEFT)
    assert (state.tanks[1].pos, state.tanks[1].direction) == ((3, 0), Direction.LEFT)


@pytest.mark.parametrize("right_column", [5, 6])
def test_opposing_shots_do_not_cancel_in_same_cell_or_on_swap(right_column):
    state = open_board()
    state.bullets = [Bullet(1, 3, 4, Direction.RIGHT), Bullet(2, 3, right_column, Direction.LEFT)]
    successor = TransitionEngine.apply_action(state, Action.STAY, record_events=True)
    assert [bullet.pos for bullet in successor.bullets] == [(3, 7), (3, right_column - 3)]
    assert not successor.events


@pytest.mark.parametrize("hp", [1, 3])
def test_same_step_brick_hits_stop_both_shots_even_when_destroyed(hp):
    state = open_board()
    state.walls[(3, 5)] = hp
    state.bullets = [Bullet(1, 3, 4, Direction.RIGHT), Bullet(2, 3, 6, Direction.LEFT)]
    successor = TransitionEngine.apply_action(state, Action.STAY, record_events=True)
    assert not successor.bullets
    assert successor.walls.get((3, 5), 0) == max(0, hp - 2)
    assert [event["type"] for event in successor.events] == ["hit_wall", "hit_wall"]


def test_hit_own_base_and_destroyed_tank_result():
    state = open_board()
    state.tanks[1].direction = Direction.DOWN
    state.bases[1].hp = 1
    match = MatchSession(state)
    match.step(Action.FIRE, record_events=True)
    assert match.outcome.winner == 2
    assert match.outcome.reason == "destruction"
    assert not state.bullets
    assert state.events[0]["type"] == "hit_base"

    state = open_board()
    state.bullets = [Bullet(1, 3, 1, Direction.LEFT)]
    successor = TransitionEngine.apply_action(state, Action.STAY)
    assert successor.tanks[1].hp == 5
    assert not successor.bullets


@pytest.mark.parametrize(("second_start", "winner"), [(1, 0), (2, 2)])
def test_only_same_microstep_destroyed_bases_draw(second_start, winner):
    state = open_board()
    state.bases[1].hp = state.bases[2].hp = 1
    state.bullets = [Bullet(2, 5, 0, Direction.DOWN), Bullet(1, second_start, 0, Direction.UP)]
    match = MatchSession(state, max_turns=1)
    match.step(Action.STAY)
    assert match.outcome.winner == winner
    assert match.outcome.reason == ("mutual_destruction" if winner == 0 else "destruction")
    assert not TransitionEngine.get_legal_actions(state)
    original = state.state_key()
    match.step(Action.FIRE)
    assert state.state_key() == original


def test_limit_draws_with_unequal_hp_and_no_default_limit():
    state = open_board()
    state.turn = 200
    state.bases[2].hp -= 1
    assert not state.is_terminal()
    match = MatchSession(state, max_turns=201)
    assert match.outcome is None
    match.step(Action.STAY)
    assert (match.outcome.winner, match.outcome.reason) == (0, "turn_limit")


def test_state_keys_include_timing_geometry_and_isolate_search_and_json_snapshots():
    state = MapBuilder.standard_arena()
    unchanged = state.state_key()
    repeated = TransitionEngine.apply_action(TransitionEngine.apply_action(state, Action.STAY), Action.STAY)
    assert repeated.state_key() != unchanged
    for mutate in (
        lambda other: setattr(other, "max_turns", 1),
        lambda other: setattr(other, "height", 12),
        lambda other: setattr(other.bases[2], "col", 0),
    ):
        clone = state.clone()
        mutate(clone)
        assert clone.state_key() != unchanged
    snapshot = state.to_dict()
    json.dumps(snapshot)
    snapshot["walls"].clear()
    snapshot["tanks"][1]["hp"] = 1
    assert state.state_key() == unchanged


@pytest.mark.parametrize("builder", MAPS.values())
def test_shipped_map_entities_are_disjoint_and_in_bounds(builder):
    state = builder()
    positions = [item.pos for item in [*state.tanks.values(), *state.bases.values()]]
    positions.extend(state.walls)
    assert len(set(positions)) == len(positions)
    assert all(state.in_bounds(*pos) for pos in positions)
    assert MatchSession(state).outcome is None


def test_custom_map_builders_reject_invalid_dimensions():
    with pytest.raises(ValueError):
        MapBuilder.standard_arena(3, 3)
    with pytest.raises(ValueError):
        MapBuilder.open_skirmish(6, 5)
