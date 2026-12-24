"""One read shared by the callers that ask for the same thing at about the same time."""

from __future__ import annotations

import asyncio

import pytest

from ytmusic_local.shared import SharedReads


class Reader:
    def __init__(self, failures: int = 0) -> None:
        self.reads = 0
        self.failures = failures

    async def read(self) -> str:
        self.reads += 1
        await asyncio.sleep(0.01)
        if self.reads <= self.failures:
            raise ConnectionError
        return "album"


def test_callers_asking_the_same_thing_share_one_read() -> None:
    reader = Reader()

    async def open_album() -> list[str]:
        shared = SharedReads(seconds=60)
        together = await asyncio.gather(*(shared.get("a", reader.read) for _ in range(2)))
        return [*together, await shared.get("a", reader.read)]

    assert asyncio.run(open_album()) == ["album"] * 3
    assert reader.reads == 1


def test_a_result_is_read_again_once_too_old() -> None:
    reader = Reader()

    async def open_twice() -> None:
        shared = SharedReads(seconds=0.02)
        await shared.get("a", reader.read)
        await asyncio.sleep(0.05)
        await shared.get("a", reader.read)

    asyncio.run(open_twice())

    assert reader.reads == 2


def test_a_failure_is_not_kept() -> None:
    reader = Reader(failures=1)

    async def retry() -> str:
        shared = SharedReads(seconds=60)
        with pytest.raises(ConnectionError):
            await shared.get("a", reader.read)
        return await shared.get("a", reader.read)

    assert asyncio.run(retry()) == "album"
