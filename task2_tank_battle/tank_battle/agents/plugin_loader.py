"""Load trusted student controllers through a defensive board snapshot."""
from __future__ import annotations

import importlib.util
import inspect
import logging
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Callable
from uuid import uuid4

from ..core.state import GameState
from ..core.types import Action, SearchMetrics
from .base import BaseAgent

logger = logging.getLogger(__name__)
_DECISION_METHODS = ("get_action", "choose_action")
_STRING_TO_ACTION = {
    **{action.value: action for action in Action},
    "UP": Action.MOVE_UP,
    "DOWN": Action.MOVE_DOWN,
    "LEFT": Action.MOVE_LEFT,
    "RIGHT": Action.MOVE_RIGHT,
    "SHOOT": Action.FIRE,
    "WAIT": Action.STAY,
    "NONE": Action.STAY,
}


def normalize_action(raw: Any) -> Action:
    """Convert a game action, string or compatible enum into a game action."""
    if isinstance(raw, Action):
        return raw
    for candidate in (raw, getattr(raw, "name", None), getattr(raw, "value", None)):
        if isinstance(candidate, str):
            action = _STRING_TO_ACTION.get(candidate.strip().upper())
            if action is not None:
                return action
    raise ValueError(f"Invalid action returned by external agent: {raw!r}")


class TrustedAgentAdapter(BaseAgent):
    """Normalize actions from trusted in-process code, using an independent snapshot."""

    def __init__(
        self,
        name: str,
        callable_fn: Callable[[Any], Any],
        pass_dict: bool = False,
        fallback_action: Action = Action.STAY,
    ) -> None:
        super().__init__(name=name)
        self._callable = callable_fn
        self._pass_dict = pass_dict
        self._fallback = fallback_action

    def get_action(self, state: GameState) -> Action:
        start = time.perf_counter()
        snapshot = state.to_dict() if self._pass_dict else state.clone()
        extra: dict[str, Any] = {"external": True}
        try:
            action = normalize_action(self._callable(snapshot))
        except (Exception, SystemExit) as error:
            action = self._fallback
            extra["agent_error"] = f"{type(error).__name__}: {error}"
            logger.warning("%s used %s after a decision error: %s", self.name, action.value, extra["agent_error"])
        self.last_metrics = SearchMetrics(
            algorithm=self.name,
            chosen_action=action,
            score=0.0,
            depth_reached=0,
            nodes_explored=0,
            time_s=time.perf_counter() - start,
            extra=extra,
        )
        return action


# Keep existing imports working for student submissions that used the old name.
SandboxedAgentAdapter = TrustedAgentAdapter


def _decision_method(entry: Any) -> Callable[[Any], Any] | None:
    for name in _DECISION_METHODS:
        method = getattr(entry, name, None)
        if callable(method):
            return method
    return None


class PluginLoader:
    """Discover Python files and instantiate their supported controller entries."""

    @classmethod
    def load_from_file(cls, filepath: str, custom_name: str | None = None) -> BaseAgent:
        path = Path(filepath).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"External agent file not found: {path}")

        module = cls._load_module(path)
        name = custom_name or getattr(module, "AGENT_NAME", path.stem)
        factory = getattr(module, "create_agent", None)
        if callable(factory):
            entry = factory()
            decision = _decision_method(entry)
            if decision is None:
                raise ValueError(f"{path.name}: create_agent() must return an object with get_action or choose_action")
        else:
            entry = module
            decision = _decision_method(entry)
            if decision is None:
                for _, candidate in inspect.getmembers(module, inspect.isclass):
                    if candidate.__module__ == module.__name__ and not inspect.isabstract(candidate):
                        if _decision_method(candidate) is not None:
                            entry = candidate()
                            decision = _decision_method(entry)
                            break

        if decision is None:
            raise ValueError(f"{path.name}: define get_action(state), choose_action(state), or a controller class")
        return TrustedAgentAdapter(
            name=f"Plugin:{custom_name or getattr(entry, 'name', name)}",
            callable_fn=decision,
            pass_dict=bool(getattr(module, "USE_DICT_STATE", False)),
        )

    @staticmethod
    def _load_module(path: Path) -> ModuleType:
        module_name = f"tank_battle_external_{uuid4().hex}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load Python plugin {path}")
        module = importlib.util.module_from_spec(spec)
        source = spec.loader.get_source(module_name)
        if source is None:
            raise ImportError(f"Python source is unavailable for {path}")
        # Some class decorators consult sys.modules during initialization.
        sys.modules[module_name] = module
        try:
            exec(compile(source, str(path), "exec"), module.__dict__)
        finally:
            sys.modules.pop(module_name, None)
        return module

    @classmethod
    def discover_directory(cls, directory: str) -> dict[str, str]:
        root = Path(directory)
        if not root.is_dir():
            return {}
        return {
            f"plugin:{path.stem}": str(path)
            for path in sorted(root.glob("*.py"))
            if not path.name.startswith("_") and path.is_file()
        }
