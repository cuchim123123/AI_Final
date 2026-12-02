"""Run at most one controller operation without blocking the PyGame loop."""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from threading import Thread
from typing import TypeVar

Result = TypeVar("Result")


class ControllerWorker:
    """A running thread can finish independently after its result is discarded."""

    def __init__(self) -> None:
        self._job: Future | None = None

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
