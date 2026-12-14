import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app import config, main
from app.auth import Token


class FakeHttp:
    def __init__(self, status):
        self.status = status

    async def get(self, *a, **k):
        class R:
            status_code = self.status
        return R()


class FakeAuth:
    def __init__(self):
        self.token = None
        self.logins = 0

    def auth_headers(self):
        return {}

    async def login(self):
        self.logins += 1
        self.token = Token(access="new", expires_at=time.time() + 86400)


class GuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.patches = [
            patch.object(config, 'CONFIG_PATH', root / 'config.json'),
            patch.object(main, 'LOG_FILE', os.devnull),
            patch.object(main, 'save_token', lambda t: None),
            patch.dict(main._saved_token, {"token": Token(access="old", expires_at=time.time() + 86400)}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    async def test_login_refused_while_armed(self):
        with patch.object(main, '_running', True):
            response = await main.api_login()
        self.assertEqual(response.status_code, 409)

    async def test_config_change_refused_while_armed(self):
        with patch.object(main, '_running', True):
            response = await main.save_config({"target": {"dates": []}})
        self.assertEqual(response.status_code, 409)

    async def test_browser_cannot_clear_server_armed_flag(self):
        cfg = config.AppConfig()
        cfg.sniper.armed = True
        cfg.save()
        await main.save_config({"sniper": {"armed": False, "open_time": "08:30"}})
        self.assertTrue(config.AppConfig.load().sniper.armed)

    async def test_token_rejected_by_server_triggers_fresh_login(self):
        auth = FakeAuth()
        ok = await main._ensure_logged_in(auth, FakeHttp(401), lambda m: None, time.time() + 60)
        self.assertTrue(ok)
        self.assertEqual((auth.logins, auth.token.access), (1, "new"))

    async def test_token_expiring_before_race_ends_is_replaced(self):
        main._saved_token["token"] = Token(access="old", expires_at=time.time() + 100)
        auth = FakeAuth()
        ok = await main._ensure_logged_in(auth, FakeHttp(200), lambda m: None, time.time() + 60,
                                          need_until=time.time() + 300)
        self.assertTrue(ok)
        self.assertEqual(auth.logins, 1)

    async def test_valid_token_is_reused_without_login(self):
        auth = FakeAuth()
        ok = await main._ensure_logged_in(auth, FakeHttp(200), lambda m: None, time.time() + 60,
                                          need_until=time.time() + 300)
        self.assertTrue(ok)
        self.assertEqual((auth.logins, auth.token.access), (0, "old"))


class LoginRetryWaitTests(unittest.TestCase):
    def test_near_fire_retries_every_3s(self):
        for n in (1, 5, 50):
            self.assertEqual(main._login_retry_wait(n, 599), 3.0)

    def test_far_from_fire_backs_off_to_cap(self):
        waits = [main._login_retry_wait(n, 11 * 3600) for n in range(1, 12)]
        self.assertEqual(waits[:5], [3.0, 6.0, 12.0, 24.0, 48.0])
        self.assertEqual(max(waits), main.LOGIN_RETRY_MAX_WAIT_S)

    def test_never_sleeps_into_last_10_minutes(self):
        self.assertEqual(main._login_retry_wait(20, 700), 100.0)
        self.assertEqual(main._login_retry_wait(20, 601), 3.0)

    def test_overnight_attempts_bounded(self):
        t, n = 11 * 3600.0, 0
        while t > 2:
            n += 1
            t -= main._login_retry_wait(n, t)
        self.assertLess(n, 400)          # trước đây ~13.000


class LoginRetryLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient_errors_wait_per_schedule_then_succeed(self):
        from app.auth import LoginError
        waits, logs = [], []

        class FlakyAuth(FakeAuth):
            async def login(self):
                self.logins += 1
                if self.logins < 4:
                    raise LoginError(400, 900, "503 Service Temporarily Unavailable")
                self.token = Token(access="new", expires_at=time.time() + 86400)

        async def fake_sleep(s):
            waits.append(s)
        auth = FlakyAuth()
        with patch.dict(main._saved_token, {"token": None}), patch.object(main.asyncio, "sleep", fake_sleep):
            ok = await main._ensure_logged_in(auth, FakeHttp(401), logs.append, time.time() + 3600)
        self.assertTrue(ok)
        self.assertEqual(sum("lỗi tạm thời" in m for m in logs), 3)
        self.assertEqual(waits, [3.0, 6.0, 12.0])


class SeqHttp:
    """user/me trả lần lượt các phản hồi (status, content-type); hết danh sách thì lặp cái cuối."""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), 0

    async def get(self, *a, **k):
        status, ctype = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1

        class R:
            status_code = status
            headers = {"content-type": ctype}
        return R()


CF = (403, "text/html; charset=UTF-8")


class EdgeBlockTests(unittest.IsolatedAsyncioTestCase):
    """7/12: Cloudflare trả 403 HTML -> code cũ bỏ token tốt, dội 59 lệnh đăng nhập, bỏ phiên."""

    async def run_check(self, http, until_fire=3600.0):
        logs, waits = [], []
        now = [time.time()]

        async def fake_sleep(s):
            waits.append(s)
            now[0] += s
        auth = FakeAuth()
        old = Token(access="old", expires_at=time.time() + 86400)
        with patch.dict(main._saved_token, {"token": old}), patch.object(main.asyncio, "sleep", fake_sleep), \
                patch.object(main.time, "time", lambda: now[0]):
            ok = await main._ensure_logged_in(auth, http, logs.append, now[0] + until_fire)
        return ok, auth, logs, waits

    async def test_cloudflare_403_keeps_token_no_login_and_rechecks(self):
        http = SeqHttp(CF, CF, (200, "application/json"))
        ok, auth, logs, waits = await self.run_check(http)
        self.assertTrue(ok)
        self.assertEqual((auth.logins, auth.token.access), (0, "old"))
        self.assertEqual(waits, [main.EDGE_BLOCK_RECHECK_S] * 2)

    async def test_blocked_until_fire_time_still_shoots_with_old_token(self):
        http = SeqHttp(CF)
        ok, auth, logs, waits = await self.run_check(http, until_fire=180.0)
        self.assertTrue(ok)
        self.assertEqual((auth.logins, auth.token.access), (0, "old"))
        self.assertLess(http.calls, 12)                  # 7/12: 59 lệnh trong 3 phút
        self.assertTrue(any("vẫn bắn" in m for m in logs))

    async def test_nginx_503_html_is_not_a_token_rejection(self):
        http = SeqHttp((503, "text/html"), (200, "application/json"))
        ok, auth, _, _ = await self.run_check(http)
        self.assertEqual((ok, auth.logins), (True, 0))

    async def test_app_401_json_still_logs_in(self):
        http = SeqHttp((401, "application/json"))
        ok, auth, _, _ = await self.run_check(http)
        self.assertEqual((ok, auth.logins, auth.token.access), (True, 1, "new"))

    async def test_block_then_401_logs_in(self):
        http = SeqHttp(CF, (401, "application/json"))
        ok, auth, _, _ = await self.run_check(http)
        self.assertEqual((ok, auth.logins), (True, 1))


if __name__ == '__main__':
    unittest.main()
