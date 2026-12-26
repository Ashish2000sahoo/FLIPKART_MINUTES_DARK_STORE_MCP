# client/async_runner.py — Persistent background event loop for Streamlit
from __future__ import annotations

import asyncio
import threading
from typing import Any, Coroutine, TypeVar

T = TypeVar("T")


class AsyncLoopRunner:
    """Executes all async calls on one persistent event loop so httpx/MCP pools never break."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()
        self._thread = threading.Thread(
            target=self._worker,
            name="streamlit-async-loop",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait()

    def _worker(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        loop.call_soon(self._ready.set)
        loop.run_forever()

    def run(self, coro: Coroutine[Any, Any, T]) -> T:
        assert self._loop is not None
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result()