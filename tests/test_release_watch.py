"""Canh sân nhả sau phát 08:30 (docs/decisions.md #017, A31): sân vừa có người hủy còn hiện KÍN nhưng book được."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import main
from app.booking import watch_released
from app.catalog import ApiError
from app.config import SniperSettings, Target
from app.sniper import AttemptResult

from test_single_shot import COURTS, DATE, Server, target

PUID_AREA = {puid: cid for cid, (_, puid, _) in COURTS.items()}


class ReleaseServer(Server):
    """Mọi sân hiện KÍN. `released` = {classifyId: mốc giây (đồng hồ giả) có người hủy}; từ mốc đó book được
    dù `places` vẫn báo KÍN."""

    def __init__(self, released=None, book_stop=None, view_error=None, **kw):
        super().__init__(full=set(COURTS), **kw)
        self.released = dict(released or {})
        self.book_stop, self.view_error = book_stop, view_error
        self.t = 0.0
        self.tickets = []

    def clock(self):
        return self.t

    async def sleep(self, d):
        self.t += d

    async def places(self, utility_id, classify_id, tc, from_time):
        if self.view_error:
            self._rec(f"places {classify_id}")
            raise self.view_error
        return await super().places(utility_id, classify_id, tc, from_time)

    async def book(self, opt):
        self._rec(f"book {opt.label[-4:]}")
        if self.book_stop:
            return self.book_stop
        if opt.place_utility_id not in self.gate:
            return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=False, code=1321)
        if self.t < self.released.get(PUID_AREA[opt.place_utility_id], 1e9):
            return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)
        self.tickets.append(opt.label[-4:])
        return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label}", transaction_id=55)


def watch(server, until=300.0, period=30.0, areas=("Tonkin", "MIK"), tgt=None):
    logs = []
    res = asyncio.run(watch_released(server, server, tgt or target(areas), until, period, log=logs.append,
                                     now=server.clock, sleep=server.sleep))
    return res, logs


ROUND = ["places 131", "places 262", "ticket-info 652", "book CL06", "ticket-info 1345", "book CL05"]


class WatchReleasedTests(unittest.TestCase):
    def seq(self, s):
        return [w for _, w in s.calls]

    def test_takes_a_released_court_that_is_still_shown_full(self):
        s = ReleaseServer(released={131: 65.0})
        res, logs = watch(s)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL06"])
        self.assertEqual(self.seq(s), ROUND * 3 + ROUND[:4])          # vòng ở giây 0, 30, 60 đều 930; giây 90 trúng
        self.assertTrue(any("GIỮ VÉ" in m and "hiện KÍN" in m for m in logs))

    def test_every_view_goes_before_every_ticket_info(self):
        s = ReleaseServer()
        watch(s, until=30.0)
        self.assertEqual(self.seq(s), ROUND)                           # xem cả hai khu trước rồi mới ticket-info

    def test_priority_court_first_and_only_one_ticket(self):
        s = ReleaseServer(released={131: 0.0, 262: 0.0})
        res, _ = watch(s)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL06"])
        self.assertNotIn("book CL05", self.seq(s))

    def test_takes_second_court_when_only_it_is_released(self):
        s = ReleaseServer(released={262: 0.0})
        res, _ = watch(s)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL05"])

    def test_stops_at_the_time_limit(self):
        s = ReleaseServer()
        res, _ = watch(s, until=120.0)
        self.assertFalse(res.success)
        self.assertIn("hết giờ sau 4 vòng", res.message)
        self.assertEqual(len(s.books()), 8)

    def test_quiet_rounds_are_not_logged_every_time(self):
        s = ReleaseServer()
        _, logs = watch(s, until=30.0 * 45)
        self.assertEqual(len([m for m in logs if "canh sân nhả vòng" in m]), 3)   # vòng 1, 21, 41

    def test_401_is_returned_to_the_caller(self):
        s = ReleaseServer(view_error=ApiError(401, None, "hết hạn"))
        res, _ = watch(s)
        self.assertEqual((res.success, res.code), (False, 401))
        self.assertEqual(len(s.calls), 1)
        s = ReleaseServer(book_stop=AttemptResult(False, "token hết hạn (401)", retryable=False, code=401))
        res, _ = watch(s)
        self.assertEqual(res.code, 401)
        self.assertEqual(len(s.books()), 1)

    def test_quota_code_stops(self):
        s = ReleaseServer(book_stop=AttemptResult(False, "hết hạn mức (code=1102)", retryable=False, code=1102))
        res, _ = watch(s)
        self.assertEqual(res.code, 1102)
        self.assertEqual(len(s.books()), 1)

    def test_blocked_stops_at_once(self):
        s = ReleaseServer(book_stop=AttemptResult(False, "máy chủ chặn yêu cầu (HTTP 403), dừng phiên", retryable=False))
        res, _ = watch(s)
        self.assertFalse(res.success)
        self.assertIn("chặn", res.message)
        self.assertEqual(len(s.books()), 1)
        s = ReleaseServer(view_error=ApiError(403, None, "Forbidden"))
        res, _ = watch(s)
        self.assertIn("chặn", res.message)
        self.assertEqual(len(s.calls), 1)

    def test_ten_error_rounds_in_a_row_stop(self):
        s = ReleaseServer(ti_fail={652: 999})
        res, _ = watch(s, until=3600.0)
        self.assertFalse(res.success)
        self.assertIn("lỗi 10 vòng liền", res.message)
        self.assertEqual(s.books(), [])

    def test_unknown_book_result_counts_as_an_error_round_not_a_stop(self):
        s = ReleaseServer(book_stop=AttemptResult(False, "mất kết nối khi đặt", retryable=False, unknown=True))
        res, _ = watch(s, until=3600.0)
        self.assertIn("lỗi 10 vòng liền", res.message)
        self.assertEqual(len(s.books()), 10)

    def test_needs_known_areas_and_hours(self):
        s = ReleaseServer()
        res, _ = watch(s, tgt=Target(utility_id=78, date=DATE, want_hours=["18:00"], area_names=[]))
        self.assertFalse(res.success)
        res, _ = watch(s, tgt=Target(utility_id=78, date=DATE, want_hours=["18:00"], area_names=["Khu Lạ"]))
        self.assertFalse(res.success)
        self.assertEqual(s.calls, [])


class ReleaseWatchWiringTests(unittest.IsolatedAsyncioTestCase):
    def cfg(self, until="23:59"):
        return SimpleNamespace(sniper=SniperSettings(release_watch_until=until))

    def test_off_by_default(self):
        self.assertEqual(SniperSettings().release_watch_until, "")
        self.assertFalse(main._release_watch_wanted(self.cfg(""), AttemptResult(False, "hết chỗ", code=930)))

    def test_wanted_only_after_an_ordinary_miss(self):
        want = main._release_watch_wanted
        self.assertTrue(want(self.cfg(), AttemptResult(False, "hết chỗ (code=930)", code=930)))
        self.assertFalse(want(self.cfg(), AttemptResult(True, "ĐẶT ĐƯỢC")))
        self.assertFalse(want(self.cfg(), AttemptResult(False, "401", code=401)))
        self.assertFalse(want(self.cfg(), AttemptResult(False, "1102", code=1102)))
        self.assertFalse(want(self.cfg(), AttemptResult(False, "máy chủ chặn yêu cầu (HTTP 403)", retryable=False)))
        self.assertFalse(want(self.cfg("00:00"), AttemptResult(False, "hết chỗ", code=930)))     # đã quá giờ
        self.assertFalse(want(self.cfg("17h29"), AttemptResult(False, "hết chỗ", code=930)))     # sai định dạng

    def test_until_is_today_in_vietnam_time(self):
        e = main._release_until_epoch("17:29", now=1_800_000_000)
        d = main.datetime.fromtimestamp(e, tz=main.VN_TZ)
        self.assertEqual((d.hour, d.minute), (17, 29))
        self.assertEqual(d.date(), main.datetime.fromtimestamp(1_800_000_000, tz=main.VN_TZ).date())

    async def run_watch(self, results, login_ok=True):
        results, stored, logs, slept, logins = list(results), [], [], [], []

        async def fake_watch(catalog, booking, tgt, until, period, log=None):
            return results.pop(0)

        async def fake_sleep(d):
            slept.append(d)

        async def fake_login(auth, http, log, fire_epoch, need_until=0.0):
            logins.append(1)
            return login_ok
        auth = SimpleNamespace(token="cũ")
        with patch.object(main, "watch_released", fake_watch), patch.object(main.asyncio, "sleep", fake_sleep), \
                patch.object(main, "_ensure_logged_in", fake_login), \
                patch.object(main, "_store_result", lambda *a: stored.append(a)), \
                patch.object(main, "_release_until_epoch", lambda s: main.time.time() + 7200):
            r = await main._release_watch(self.cfg(), target(), None, None, auth, None, logs.append,
                                          AttemptResult(False, "phát 08:30: hết chỗ", code=930))
        return r, stored, logs, slept, logins, auth

    async def test_win_is_stored_as_success(self):
        r, stored, _, _, _, _ = await self.run_watch([AttemptResult(True, "ĐẶT ĐƯỢC X", transaction_id=7)])
        self.assertTrue(r.success)
        self.assertEqual((stored[-1][0], stored[-1][3]), ("success", 7))

    async def test_401_waits_ten_minutes_then_logs_in_again(self):
        r, stored, logs, slept, logins, auth = await self.run_watch(
            [AttemptResult(False, "401", retryable=False, code=401), AttemptResult(True, "ĐẶT ĐƯỢC X", transaction_id=7)])
        self.assertTrue(r.success)
        self.assertEqual((slept, len(logins), auth.token), ([600.0], 1, None))

    async def test_relogin_failure_ends_the_watch(self):
        r, stored, logs, _, logins, _ = await self.run_watch(
            [AttemptResult(False, "401", retryable=False, code=401)], login_ok=False)
        self.assertFalse(r.success)
        self.assertEqual(stored[-1][0], "failed")
        self.assertIn("phát 08:30: hết chỗ", stored[-1][1])

    async def test_relogins_are_capped(self):
        r, _, _, slept, logins, _ = await self.run_watch(
            [AttemptResult(False, "401", retryable=False, code=401)] * 20)
        self.assertFalse(r.success)
        self.assertEqual(len(logins), main.RELEASE_RELOGIN_MAX)

    async def test_time_up_is_stored_as_failed_with_the_first_result(self):
        r, stored, logs, slept, _, _ = await self.run_watch(
            [AttemptResult(False, "canh sân nhả: hết giờ sau 900 vòng, không có sân nào nhả", retryable=False)])
        self.assertEqual((stored[-1][0], slept), ("failed", []))
        self.assertIn("hết giờ", stored[-1][1])


if __name__ == "__main__":
    unittest.main()
