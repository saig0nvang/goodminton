import asyncio
import time
import unittest

from app.config import SniperSettings
from app.sniper import AttemptResult, run


class SniperTests(unittest.IsolatedAsyncioTestCase):
    async def test_immediate_booking_after_opening_still_attempts(self):
        calls = []

        async def attempt(index):
            calls.append(index)
            return AttemptResult(True, "booked")

        result = await run(
            time.time() - 3600, 0, attempt,
            SniperSettings(burst_window_ms=1000), lambda line: None,
        )
        self.assertTrue(result.success)
        self.assertEqual(calls, [1])

    async def test_slow_prewarm_never_delays_the_shot(self):
        fired = []

        async def slow_prewarm():
            await asyncio.sleep(10)

        async def attempt(index):
            fired.append(time.time())
            return AttemptResult(True, "booked")

        fire_at = time.time() + 2.5
        await run(fire_at, 0, attempt, SniperSettings(), lambda line: None, prewarm=slow_prewarm)
        self.assertLess(fired[0] - fire_at, 0.1)

    async def test_hard_stop_never_sends_second_attempt(self):
        calls = []

        async def attempt(index):
            calls.append(index)
            return AttemptResult(False, "blocked", retryable=False)

        result = await run(time.time(), 0, attempt, SniperSettings(), lambda line: None)
        self.assertFalse(result.success)
        self.assertEqual(calls, [1])
