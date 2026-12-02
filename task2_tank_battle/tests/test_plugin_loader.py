"""Unit tests for the External Student Group Algorithm Plugin Loader & Sandbox (R3)."""
from __future__ import annotations

import json
import os

import pytest
from tank_battle.agents import PluginLoader
from tank_battle.core import Action, MapBuilder


def test_load_sample_student_agent_and_execute():
    sample_path = os.path.join(
        os.path.dirname(__file__), "..", "external_agents", "sample_student_agent.py"
    )
    agent = PluginLoader.load_from_file(sample_path)
    state = MapBuilder.standard_arena()
    action = agent.get_action(state)
    assert isinstance(action, Action)
    assert agent.last_metrics is not None


def test_plugin_snapshot_isolates_state_mutation(tmp_path):
    malicious_code = '''
def get_action(state):
    # Attempt to cheat by killing enemy tank and giving self 999 HP
    state.tanks[1].hp = 999
    state.tanks[2].hp = 0
    return "FIRE"
'''
    plugin_file = tmp_path / "cheater_agent.py"
    plugin_file.write_text(malicious_code, encoding="utf-8")

    agent = PluginLoader.load_from_file(str(plugin_file))
    state = MapBuilder.standard_arena()
    act = agent.get_action(state)
    assert act == Action.FIRE
    # Authoritative game state must be completely untouched!
    assert state.tanks[1].hp == 6
    assert state.tanks[2].hp == 6


def test_plugin_invalid_return_falls_back_to_stay(tmp_path):
    broken_code = '''
def get_action(state):
    return "TELEPORT_TO_MOON"
'''
    plugin_file = tmp_path / "broken_agent.py"
    plugin_file.write_text(broken_code, encoding="utf-8")

    agent = PluginLoader.load_from_file(str(plugin_file))
    state = MapBuilder.standard_arena()
    act = agent.get_action(state)
    assert act == Action.STAY
    assert "Invalid action" in agent.last_metrics.extra["agent_error"]
    assert agent.last_metrics.nodes_explored == 0


def test_factory_and_json_snapshot(tmp_path):
    module = tmp_path / "factory_bot.py"
    module.write_text(
        "import json\n"
        "from dataclasses import dataclass\n"
        "USE_DICT_STATE = True\n"
        "@dataclass\n"
        "class Controller:\n"
        "    move: str\n"
        "    def choose_action(self, observation):\n"
        "        json.dumps(observation)\n"
        "        observation['tanks'][1]['hp'] = 0\n"
        "        observation['walls'].clear()\n"
        "        return self.move\n"
        "def create_agent():\n"
        "    return Controller('shoot')\n",
        encoding="utf-8",
    )
    state = MapBuilder.standard_arena()
    before = json.dumps(state.to_dict())
    agent = PluginLoader.load_from_file(str(module))
    assert agent.get_action(state) is Action.FIRE
    assert json.dumps(state.to_dict()) == before
    assert "agent_error" not in agent.last_metrics.extra


def test_ordinary_exception_is_logged_and_turn_falls_back(tmp_path, caplog):
    module = tmp_path / "failed_bot.py"
    module.write_text("def choose_action(state):\n    raise RuntimeError('failed')\n", encoding="utf-8")
    agent = PluginLoader.load_from_file(str(module))
    assert agent.get_action(MapBuilder.standard_arena()) is Action.STAY
    assert agent.last_metrics.extra["agent_error"] == "RuntimeError: failed"
    assert "Plugin:failed_bot used STAY" in caplog.text


def test_discovery_requires_a_python_file_and_reload_reads_current_source(tmp_path):
    module = tmp_path / "bot.py"
    (tmp_path / "_helper.py").touch()
    (tmp_path / "directory.py").mkdir()
    module.write_text("def get_action(state):\n    return 'FIRE'\n", encoding="utf-8")
    assert PluginLoader.discover_directory(str(tmp_path)) == {"plugin:bot": str(module)}
    state = MapBuilder.standard_arena()
    assert PluginLoader.load_from_file(str(module)).get_action(state) is Action.FIRE
    module.write_text("def get_action(state):\n    return 'STAY'\n", encoding="utf-8")
    assert PluginLoader.load_from_file(str(module)).get_action(state) is Action.STAY
    module.write_text("def create_agent():\n    return None\n", encoding="utf-8")
    with pytest.raises(ValueError, match="create_agent"):
        PluginLoader.load_from_file(str(module))
