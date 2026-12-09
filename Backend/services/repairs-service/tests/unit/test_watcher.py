"""Boucle de surveillance (correspondance automatique) : survit aux pannes, s'arrête proprement, ne fait jamais autre chose qu'appeler rematch_waiting."""
import asyncio

import pytest

from app.core.watcher import auto_match_loop


class Fake:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def rematch_waiting(self):
        self.calls += 1
        out = self.outcomes.pop(0) if self.outcomes else 0
        if isinstance(out, Exception):
            raise out
        return out


async def run_for(fake, seconds, interval=0.01):
    stop = asyncio.Event()
    task = asyncio.create_task(auto_match_loop(fake, interval, stop))
    await asyncio.sleep(seconds)
    stop.set()
    await asyncio.wait_for(task, timeout=2)


def test_loop_keeps_running_after_an_error_and_stops_on_request():
    fake = Fake([RuntimeError("voisin indisponible"), 2, 0])
    asyncio.run(run_for(fake, 0.15))
    assert fake.calls >= 3                      # l'erreur du premier tour n'a pas tué la boucle


def test_loop_with_a_long_interval_stops_immediately_when_asked():
    fake = Fake([0])

    async def go():
        stop = asyncio.Event()
        task = asyncio.create_task(auto_match_loop(fake, 3600, stop))
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(task, timeout=1)    # n'attend pas 3600 s
    asyncio.run(go())
    assert fake.calls == 1


def test_default_interval_is_enabled_and_can_be_disabled():
    from app.core.config import Settings
    assert Settings().auto_match_interval_seconds == 30
    assert Settings(auto_match_interval_seconds=0).auto_match_interval_seconds == 0
