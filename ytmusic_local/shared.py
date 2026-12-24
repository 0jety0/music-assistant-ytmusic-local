"""One read shared by the callers that ask for the same thing at about the same time.

Opening an album asks Music Assistant for its details, then for its songs: YouTube Music
answers both at once, so the second question reuses the first answer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any


class SharedReads:
    def __init__(self, seconds: float) -> None:
        self._seconds = seconds  # a result is reused that long
        self._reads: dict[str, asyncio.Task[Any]] = {}

    async def get[T](self, key: str, read: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """Return the result of read(), or of the read under way or just done for that key."""
        task = self._reads.get(key)
        if task is None:
            task = asyncio.create_task(read())
            self._reads[key] = task
            task.add_done_callback(lambda done: self._forget_later(key, done))
        # shield: a caller that gives up does not cancel the others' read
        return await asyncio.shield(task)

    def _forget_later(self, key: str, task: asyncio.Task[Any]) -> None:
        if task.cancelled() or task.exception():  # a failure is not reused
            self._reads.pop(key, None)
        else:
            asyncio.get_running_loop().call_later(self._seconds, self._reads.pop, key, None)
