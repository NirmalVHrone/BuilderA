"""Background scheduler: runs periodic jobs (knowledge refresh, scheduled agent triggers) once a minute."""

import asyncio
import logging
from typing import Awaitable, Callable

log = logging.getLogger(__name__)

TICK_SECONDS = 60
_jobs: list[tuple[str, Callable[[], Awaitable[None]]]] = []


def register(name: str, job: Callable[[], Awaitable[None]]) -> None:
    _jobs.append((name, job))


async def _loop() -> None:
    while True:
        for name, job in list(_jobs):
            try:
                await job()
            except Exception:  # noqa: BLE001 - one failing job must not stop the others
                log.exception("Scheduled job %s failed", name)
        await asyncio.sleep(TICK_SECONDS)


def start() -> asyncio.Task:
    return asyncio.get_running_loop().create_task(_loop())
