import asyncio
import json
import unittest
from unittest.mock import Mock, patch

from app import main
from app.config import Account, AppConfig, Target


class SessionControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_before_task_starts_clears_running_state(self):
        cfg = AppConfig(account=Account("test", "stored"), target=Target(want_hours=["08:00"]))
        cfg.save = Mock()

        async def wait_for_start(config):
            await asyncio.Event().wait()

        with patch.object(main.AppConfig, "load", return_value=cfg), \
                patch.object(main, "_run_session", wait_for_start):
            main._running = False
            main._task = None
            started = await main.start()
            self.assertTrue(json.loads(started.body)["ok"])
            self.assertTrue(main._running)
            stopped = await main.stop()
            self.assertTrue(json.loads(stopped.body)["ok"])
            self.assertFalse(main._running)
            self.assertIsNone(main._task)
            self.assertFalse(cfg.sniper.armed)
