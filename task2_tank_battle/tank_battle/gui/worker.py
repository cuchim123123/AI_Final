"""Run at most one controller operation without blocking the PyGame loop."""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import CancelledError, Future
from threading import Event, Thread
from typing import TypeVar

from ..agents.base import BaseAgent
from ..agents.minimax_agent import SearchAgent
from ..core.state import GameState
from ..search.evaluators import StateEvaluator

Result = TypeVar("Result")


class _InterruptibleEvaluation(StateEvaluator):
    """Yield an abandoned GUI search at a leaf. Live scores pass through verbatim."""

    def __init__(self, original: StateEvaluator, discarded: Event) -> None:
        self.original = original
        self.discarded = discarded

    def evaluate(self, state: GameState) -> float:
        if self.discarded.is_set():
            raise CancelledError()
        return self.original.evaluate(state)


class ControllerWorker:
    """A running thread can finish independently after its result is discarded."""

    def __init__(self) -> None:
        self._job: Future | None = None
        self._discarded = Event()

    def discard_decision(self) -> None:
        self._discarded.set()

    def decide(self, agent: BaseAgent, operation: Callable[[], Result]) -> Future[Result]:
        if not isinstance(agent, SearchAgent):
            return self.submit(operation)
        discarded = self._discarded = Event()

        def search() -> Result:
            engine = agent.engine
            original = engine.evaluator
            engine.evaluator = _InterruptibleEvaluation(original, discarded)
            try:
                return operation()
            finally:
                engine.evaluator = original

        return self.submit(search)

    @property
    def busy(self) -> bool:
        return self._job is not None and not self._job.done()

    def submit(self, operation: Callable[[], Result]) -> Future[Result]:
        if self.busy:
            raise RuntimeError("A controller operation is already running")
        job: Future[Result] = Future()
        self._job = job

        def run() -> None:
            try:
                result = operation()
            except (Exception, SystemExit, KeyboardInterrupt) as error:
                job.set_exception(error)
            else:
                job.set_result(result)

        # Closing the window must not wait for a trusted plugin to return.
        Thread(target=run, name="tank-controller", daemon=True).start()
        return job
