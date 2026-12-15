"""Chế độ một phát duy nhất (docs/decisions.md #012; owner: "Chỉ một phát duy nhất")."""
import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import booking as booking_mod
from app import main
from app.booking import make_single_shot_attempt
from app.catalog import ApiError, Place
from app.config import SniperSettings, Target
from app.sniper import AttemptResult

DATE = "2030-01-02"
COURTS = {262: (1370, 1345, "VHSMC_CL05"), 131: (829, 652, "VHSMC_CL06")}   # MIK, Tonkin
BOOK_AT = 0.30


def target(areas=("MIK", "Tonkin")):
    return Target(utility_id=78, date=DATE, want_hours=["18:00"], area_names=list(areas))


class Server:
    """Server giả: ghi (mốc, lệnh). `full_after` = {classifyId: số lần xem sau đó thì báo KÍN}."""

    def __init__(self, full=(), full_after=None, ti_fail=None, not_open=0, book_code=None, quota=False,
                 slow_view=None):
        self.full, self.full_after = set(full), dict(full_after or {})
        self.slow_view = dict(slow_view or {})      # classifyId -> giây trễ của lệnh places
        self.gate: set[int] = set()                 # placeUtilityId đã qua ticket-info SAU lệnh xem cuối
        self.viewed = False
        self.ti_fail = dict(ti_fail or {})          # placeUtilityId -> số lần 1321 trước khi 200
        self.not_open, self.book_code, self.quota = not_open, book_code, quota
        self.views = {}
        self.calls: list[tuple[float, str]] = []
        self.t0 = time.monotonic()

    def clock(self):
        return time.monotonic() - self.t0

    def _rec(self, what):
        self.calls.append((self.clock(), what))

    def _gate(self):
        if self.quota:
            raise ApiError(400, 1102, "hết hạn mức")
        if self.not_open > 0:
            raise ApiError(400, 1059, "ngoài khung giờ")

    async def time_frames(self, utility_id, bdate):
        self._rec("booking-time")
        self._gate()
        return []

    async def places(self, utility_id, classify_id, tc, from_time):
        self._rec(f"places {classify_id}")
        await asyncio.sleep(self.slow_view.get(classify_id, 0))
        self.gate.clear()                           # A23: xem lại -> mất gate của book
        self.viewed = True
        if self.not_open > 0:
            self.not_open -= 1
        self._gate()
        n = self.views[classify_id] = self.views.get(classify_id, 0) + 1
        pid, puid, code = COURTS[classify_id]
        full = classify_id in self.full or n > self.full_after.get(classify_id, 99)
        return [Place(pid, puid, code, code, full)]

    async def ticket_info(self, bdate, puid, tc):
        self._rec(f"ticket-info {puid}")
        if self.ti_fail.get(puid, 0) > 0:
            self.ti_fail[puid] -= 1
            raise ApiError(400, 1321, "thao tác bất thường")
        if not self.viewed:
            raise ApiError(400, 1321, "chưa xem khung")
        self.gate.add(puid)

    async def book(self, opt):
        self._rec(f"book {opt.label[-4:]}")
        if opt.place_utility_id not in self.gate:
            return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
        if self.book_code:
            return AttemptResult(False, f"lỗi (code={self.book_code})", retryable=True, code=self.book_code)
        return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label}", transaction_id=99)

    def books(self):
        return [(t, w) for t, w in self.calls if w.startswith("book ")]


def shoot(server, tgt=None, attempts=1):
    async def go():
        fn = make_single_shot_attempt(server, server, tgt or target(), clock=server.clock, book_at_s=BOOK_AT)
        res = None
        for i in range(1, attempts + 1):
            res = await fn(i)
            if res.success or not res.retryable:
                break
        return res, fn
    with patch.object(booking_mod, "SINGLE_TI_RETRY_S", 0.02), patch.object(booking_mod, "SINGLE_TI_GRACE_S", 0.2):
        return asyncio.run(go())


class SingleShotTests(unittest.TestCase):
    def test_exactly_one_book_on_first_choice_at_book_time(self):
        s = Server()
        res, _ = shoot(s)
        self.assertTrue(res.success)
        self.assertFalse(res.retryable)
        self.assertEqual([w for _, w in s.books()], ["book CL05"])
        self.assertGreaterEqual(s.books()[0][0], BOOK_AT)
        names = [w for _, w in s.calls]
        self.assertIn("ticket-info 1345", names[:names.index("book CL05")])

    def test_first_choice_full_books_second(self):
        s = Server(full={262})
        res, _ = shoot(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])

    def test_no_view_between_ticket_info_and_book(self):
        # A23: mọi lệnh xem phải xong TRƯỚC ticket-info; sau ticket-info không xem lại.
        s = Server(slow_view={131: 0.1})            # Tonkin về chậm
        res, _ = shoot(s)
        self.assertTrue(res.success)
        names = [w for _, w in s.calls]
        first_ti = min(i for i, w in enumerate(names) if w.startswith("ticket-info"))
        self.assertFalse([w for w in names[first_ti:] if w.startswith(("places", "booking-time"))])
        self.assertEqual(len(s.books()), 1)

    def test_ticket_info_1321_retried_until_200(self):
        s = Server(ti_fail={1345: 2})
        res, _ = shoot(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL05"])

    def test_no_court_passes_ticket_info_no_book(self):
        s = Server(ti_fail={1345: 99, 652: 99})
        res, _ = shoot(s)
        self.assertFalse(res.success)
        self.assertFalse(res.retryable)
        self.assertEqual(s.books(), [])
        self.assertLessEqual(sum(w.startswith("ticket-info") for _, w in s.calls), 5)

    def test_930_is_final_no_second_book(self):
        s = Server(book_code=930)
        res, fn = shoot(s, attempts=3)
        self.assertFalse(res.success)
        self.assertFalse(res.retryable)
        again = asyncio.run(fn(2))
        self.assertEqual(again.code, 930)
        self.assertEqual(len(s.books()), 1)

    def test_401_on_book_is_not_reported_as_401(self):
        # _run_one bắn lại khi code=401; lệnh book đã gửi thì không được bắn lại.
        s = Server(book_code=401)
        res, _ = shoot(s)
        self.assertIsNone(res.code)
        self.assertEqual(len(s.books()), 1)

    def test_api_not_open_views_resent(self):
        s = Server(not_open=1)
        res, _ = shoot(s)
        self.assertTrue(res.success)
        self.assertEqual(len(s.books()), 1)
        self.assertLessEqual(sum(w.startswith("places") for _, w in s.calls), 3)

    def test_all_full_no_book(self):
        s = Server(full={262, 131})
        res, _ = shoot(s)
        self.assertFalse(res.success)
        self.assertIn("KÍN", res.message)
        self.assertEqual(s.books(), [])

    def test_quota_stops_before_book(self):
        s = Server(quota=True)
        res, _ = shoot(s)
        self.assertEqual(res.code, 1102)
        self.assertEqual(s.books(), [])

    def test_one_frame_only(self):
        # H4: chỉ xem khung giờ #1, không lệnh xem khung khác.
        s = Server()
        shoot(s, Target(utility_id=78, date=DATE, want_hours=["18:00", "16:00"], area_names=["MIK", "Tonkin"]))
        self.assertTrue(all(w in ("booking-time", "places 262", "places 131") or not w.startswith(("places", "booking"))
                            for _, w in s.calls))


class RunOneSingleShotTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_shot_failure_runs_no_late_wave(self):
        stored, late = [], []

        class FakeHttp:
            async def get(self, *a, **k):
                return SimpleNamespace(status_code=200)

        class FakeClient:
            async def __aenter__(self):
                return FakeHttp()

            async def __aexit__(self, *a):
                return False

        async def fake_run(*a, **k):
            return AttemptResult(False, "BOOK DUY NHẤT: hết chỗ (code=930)", retryable=False, code=930)

        async def ok(*a, **k):
            return True

        async def offset(*a, **k):
            return 0.0, 0.01

        async def fake_late(*a, **k):
            late.append(1)
            return AttemptResult(True, "x"), False

        from datetime import datetime, timedelta, timezone
        fire = datetime.now(timezone(timedelta(hours=7))) + timedelta(seconds=1)
        cfg = SimpleNamespace(sniper=SniperSettings(fire_at_iso=fire.isoformat()), booking_tokens="none",
                              device_id="x", transport="dart",
                              account=SimpleNamespace(phone="0900000000", get_password=lambda: "pw"))
        self.assertTrue(cfg.sniper.single_shot)
        with patch.object(main.client_mod, "make_client", lambda **k: FakeClient()), \
                patch.object(main, "Auth", lambda *a: SimpleNamespace(token=None)), \
                patch.object(main, "_ensure_logged_in", ok), \
                patch.object(main, "measure_offset_precise", offset), \
                patch.object(main, "Catalog", lambda http, auth: None), \
                patch.object(main, "Booking", lambda http, auth, tp: None), \
                patch.object(main, "run", fake_run), \
                patch.object(main, "late_retry", fake_late), \
                patch.object(main, "_store_result", lambda *a, **k: stored.append(a)):
            await main._run_one(cfg, target())
        self.assertEqual(stored[-1][0], "failed")
        self.assertEqual(late, [])


REFRESH_AT = 0.15


class RefreshServer(Server):
    """Thêm lỗi cho lệnh xem thứ n: `view_error` = {n: (status, code)} — lỗi trước khi server ghi nhận."""

    def __init__(self, view_error=None, **kw):
        super().__init__(**kw)
        self.view_error, self.n_views = dict(view_error or {}), 0

    async def places(self, utility_id, classify_id, tc, from_time):
        self.n_views += 1
        if self.n_views in self.view_error:
            self._rec(f"places {classify_id} LỖI")
            status, code = self.view_error[self.n_views]
            raise ApiError(status, code, "lỗi xem")
        return await super().places(utility_id, classify_id, tc, from_time)


def shoot_refresh(server, areas=("Tonkin", "MIK"), attempts=1):
    logs = []

    async def go():
        fn = make_single_shot_attempt(server, server, target(areas), clock=server.clock, log=logs.append,
                                      book_at_s=BOOK_AT, refresh_at_s=REFRESH_AT, check_after_book=True)
        res = None
        for i in range(1, attempts + 1):
            res = await fn(i)
            if res.success or not res.retryable:
                break
        return res
    with patch.object(booking_mod, "SINGLE_TI_RETRY_S", 0.02), patch.object(booking_mod, "SINGLE_TI_GRACE_S", 0.2):
        return asyncio.run(go()), logs


class RefreshTests(unittest.TestCase):
    """#013: xem lại khu ưu tiên ở T+refresh, kín thì sang khu kế; xem lại sau lệnh book."""

    def names(self, s):
        return [w for _, w in s.calls]

    def assert_ticket_after_last_view(self, s, puid):
        n = self.names(s)
        book = next(i for i, w in enumerate(n) if w.startswith("book "))
        last_view = max(i for i, w in enumerate(n[:book]) if w.startswith("places"))
        self.assertIn(f"ticket-info {puid}", n[last_view:book])

    def test_priority_free_refreshed_rechecked_booked_then_viewed(self):
        s = RefreshServer()
        res, logs = shoot_refresh(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])
        self.assertGreaterEqual(s.books()[0][0], BOOK_AT)
        n = self.names(s)
        self.assertEqual(n.count("places 131"), 3)          # T+0, xem lại, sau book
        self.assertNotIn("places 262", n)                   # Tonkin trống -> không tốn lệnh xem MIK
        refresh = [t for t, w in s.calls if w == "places 131"][1]
        self.assertGreaterEqual(refresh, REFRESH_AT)
        self.assert_ticket_after_last_view(s, 652)
        self.assertEqual(n[-1], "places 131")                # xem sau lệnh book

    def test_priority_taken_before_refresh_books_next_area(self):
        s = RefreshServer(full_after={131: 1})              # Tonkin trống lúc T+0, kín lúc xem lại
        res, logs = shoot_refresh(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL05"])
        self.assertEqual(sum(w.startswith("places") for w in self.names(s)), 3)
        self.assert_ticket_after_last_view(s, 1345)
        self.assertTrue(any("hết ngân sách xem" in m for m in logs))

    def test_priority_full_at_t0_uses_next_area_without_rechecking_full_one(self):
        s = RefreshServer(full={131})
        res, _ = shoot_refresh(s)
        self.assertEqual([w for _, w in s.books()], ["book CL05"])
        n = self.names(s)
        self.assertEqual(n.count("places 131"), 1)
        self.assertLessEqual(sum(w.startswith("places") for w in n), 3)
        self.assert_ticket_after_last_view(s, 1345)

    def test_all_full_no_book(self):
        s = RefreshServer(full={131, 262})
        res, _ = shoot_refresh(s)
        self.assertFalse(res.success)
        self.assertIn("KÍN", res.message)
        self.assertEqual(s.books(), [])

    def test_930_then_court_still_free_is_logged_as_spurious(self):
        s = RefreshServer(book_code=930)
        res, logs = shoot_refresh(s, attempts=3)
        self.assertEqual(res.code, 930)
        self.assertFalse(res.retryable)
        self.assertEqual(len(s.books()), 1)
        self.assertTrue(any("930 GIẢ" in m for m in logs))

    def test_930_then_court_full_is_logged_as_real(self):
        s = RefreshServer(book_code=930, full_after={131: 2})   # lần xem thứ 3 (sau book) thấy kín
        res, logs = shoot_refresh(s)
        self.assertEqual(res.code, 930)
        self.assertTrue(any("930 thật" in m for m in logs))

    def test_refresh_view_error_keeps_early_gate(self):
        s = RefreshServer(view_error={2: (500, 0)})
        res, logs = shoot_refresh(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])
        self.assertEqual(sum(w.startswith("ticket-info") for w in self.names(s)), 1)

    def test_401_at_refresh_stops_before_book(self):
        s = RefreshServer(view_error={2: (401, 0)})
        res, _ = shoot_refresh(s)
        self.assertEqual(res.code, 401)
        self.assertEqual(s.books(), [])

    def test_ticket_info_1321_after_refresh_retried(self):
        s = RefreshServer(ti_fail={652: 0})
        s.ti_fail = {}

        orig = s.ticket_info
        state = {"n": 0}

        async def flaky(bdate, puid, tc):
            state["n"] += 1
            if state["n"] == 2:                              # lần đầu sau lệnh xem lại bị 1321
                s._rec(f"ticket-info {puid}")
                raise ApiError(400, 1321, "thao tác bất thường")
            return await orig(bdate, puid, tc)
        s.ticket_info = flaky
        res, _ = shoot_refresh(s)
        self.assertTrue(res.success)
        self.assertEqual(len(s.books()), 1)
        self.assert_ticket_after_last_view(s, 652)


class RunOneWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_defaults_turn_on_refresh_and_check_after_book(self):
        seen = {}

        def fake_factory(*a, **k):
            seen.update(k)

            async def attempt(i):
                return AttemptResult(False, "x", retryable=False)
            return attempt

        class FakeHttp:
            async def get(self, *a, **k):
                return SimpleNamespace(status_code=200)

        class FakeClient:
            async def __aenter__(self):
                return FakeHttp()

            async def __aexit__(self, *a):
                return False

        async def fake_run(*a, **k):
            return AttemptResult(False, "x", retryable=False)

        async def ok(*a, **k):
            return True

        async def offset(*a, **k):
            return 0.0, 0.01

        from datetime import datetime, timedelta, timezone
        fire = datetime.now(timezone(timedelta(hours=7))) + timedelta(seconds=1)
        cfg = SimpleNamespace(sniper=SniperSettings(fire_at_iso=fire.isoformat()), booking_tokens="none",
                              device_id="x", transport="dart",
                              account=SimpleNamespace(phone="0900000000", get_password=lambda: "pw"))
        with patch.object(main.client_mod, "make_client", lambda **k: FakeClient()), \
                patch.object(main, "Auth", lambda *a: SimpleNamespace(token=None)), \
                patch.object(main, "_ensure_logged_in", ok), \
                patch.object(main, "measure_offset_precise", offset), \
                patch.object(main, "Catalog", lambda http, auth: None), \
                patch.object(main, "Booking", lambda http, auth, tp: None), \
                patch.object(main, "make_single_shot_attempt", fake_factory), \
                patch.object(main, "run", fake_run), \
                patch.object(main, "_store_result", lambda *a, **k: None):
            await main._run_one(cfg, target(("Tonkin", "MIK")))
        self.assertEqual(seen["book_at_s"], 13.0)
        self.assertEqual(seen["refresh_at_s"], 9.5)
        self.assertTrue(seen["check_after_book"])
        self.assertEqual(seen["watch_until_s"], 60.0)
        self.assertFalse(seen["poll_before"])


ALL_COURTS = {**COURTS, 129: (825, 648, "VHSMC_CL10"), 130: (827, 650, "VHSMC_CL08"), 306: (1453, 1503, "VHSMC_CL04")}


class WatchServer(RefreshServer):
    """Đủ 5 khu; `taken_at` = {classifyId: giây} — từ mốc đó khu báo KÍN (người khác đặt)."""

    def __init__(self, taken_at=None, **kw):
        super().__init__(**kw)
        self.taken_at = dict(taken_at or {})

    async def places(self, utility_id, classify_id, tc, from_time):
        self.n_views += 1
        if self.n_views in self.view_error:
            self._rec(f"places {classify_id} LỖI")
            status, code = self.view_error[self.n_views]
            raise ApiError(status, code, "lỗi xem")
        self._rec(f"places {classify_id}")
        self.gate.clear()
        self.viewed = True
        pid, puid, code = ALL_COURTS[classify_id]
        full = classify_id in self.full or self.clock() >= self.taken_at.get(classify_id, 1e9)
        return [Place(pid, puid, code, code, full)]


def shoot_watch(server, poll_before=False, watch_until=0.6):
    logs = []

    async def go():
        fn = make_single_shot_attempt(server, server, target(("Tonkin", "MIK")), clock=server.clock, log=logs.append,
                                      book_at_s=BOOK_AT, refresh_at_s=REFRESH_AT, check_after_book=True,
                                      watch_until_s=watch_until, poll_before=poll_before, poll_interval_s=0.02)
        return await fn(1)
    with patch.object(booking_mod, "SINGLE_TI_RETRY_S", 0.02), patch.object(booking_mod, "SINGLE_TI_GRACE_S", 0.2), \
            patch.object(booking_mod, "POLL_STOP_BEFORE_REFRESH_S", 0.06):
        return asyncio.run(go()), logs


class WatchTests(unittest.TestCase):
    """#014: theo dõi sân chỉ bằng lệnh xem — không bao giờ thêm lệnh book."""

    def test_watch_after_book_covers_all_areas_and_never_books_again(self):
        s = WatchServer(book_code=930, taken_at={262: 0.45})
        res, logs = shoot_watch(s)
        self.assertEqual(res.code, 930)
        self.assertEqual(len(s.books()), 1)
        t_book = s.books()[0][0]
        after = [w for t, w in s.calls if t > t_book]
        self.assertTrue(all(w.startswith("places") for w in after))
        self.assertEqual({w for w in after}, {f"places {c}" for c in ALL_COURTS})
        self.assertLessEqual(max(t for t, _ in s.calls), 0.6 + 0.1)
        text = "\n".join(logs)
        self.assertIn("930 GIẢ", text)                       # Tonkin vẫn trống ngay sau lệnh book
        self.assertRegex(text, r"CL05: trống lúc T\+0\.\d+s → KÍN lúc T\+0\.\d+s")
        self.assertIn("CL06: còn trống tới lần xem cuối", text)

    def test_watch_reports_real_930_when_court_taken_before_book(self):
        s = WatchServer(book_code=930, taken_at={131: 0.25})   # Tonkin bị lấy giữa lúc xem lại và lệnh book
        res, logs = shoot_watch(s)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])
        self.assertIn("930 thật", "\n".join(logs))

    def test_watch_error_stops_watching_keeps_result(self):
        s = WatchServer(view_error={5: (400, 1321)})          # lệnh xem thứ 5 (đang theo dõi) bị chặn
        res, logs = shoot_watch(s)
        self.assertTrue(res.success)
        self.assertEqual(len(s.books()), 1)
        self.assertIn("dừng theo dõi", "\n".join(logs))
        self.assertEqual(s.n_views, 5)

    def test_poll_before_views_other_areas_then_still_books_through_gate(self):
        s = WatchServer()
        res, logs = shoot_watch(s, poll_before=True, watch_until=0)
        self.assertTrue(res.success)                          # server giả: lệnh xem xoá gate (A23)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])
        t_book = s.books()[0][0]
        before = [(t, w) for t, w in s.calls if t < t_book]
        polled = [(t, w) for t, w in before if w.startswith("places") and w != "places 131"]
        self.assertTrue(polled)
        self.assertLess(max(t for t, _ in polled), REFRESH_AT)   # ngừng trước lúc xem lại
        names = [w for _, w in before]
        last_view = max(i for i, w in enumerate(names) if w.startswith("places"))
        self.assertEqual(names[last_view], "places 131")
        self.assertIn("ticket-info 652", names[last_view:])

    def test_poll_before_sees_fallback_area_taken_and_does_not_book_it(self):
        s = WatchServer(full={262}, taken_at={131: 0.12})     # MIK kín sẵn; Tonkin bị lấy trước lúc xem lại
        res, _ = shoot_watch(s, poll_before=True, watch_until=0)
        self.assertFalse(res.success)
        self.assertIn("KÍN", res.message)
        self.assertEqual(s.books(), [])


class SlowTicketServer(WatchServer):
    """`ti_delay` = {placeUtilityId: giây} — ticket-info về chậm (server nghẽn)."""

    def __init__(self, ti_delay=None, **kw):
        super().__init__(**kw)
        self.ti_delay = dict(ti_delay or {})

    async def ticket_info(self, bdate, puid, tc):
        self._rec(f"ticket-info {puid}")
        await asyncio.sleep(self.ti_delay.get(puid, 0))
        if self.ti_fail.get(puid, 0) > 0:
            self.ti_fail[puid] -= 1
            raise ApiError(400, 1321, "thao tác bất thường")
        if not self.viewed:
            raise ApiError(400, 1321, "chưa xem khung")
        self.gate.add(puid)


def shoot_now(server, deadline=0.6):
    logs = []

    async def go():
        fn = make_single_shot_attempt(server, server, target(("Tonkin", "MIK")), clock=server.clock, log=logs.append,
                                      book_at_s=0.0, refresh_at_s=None, check_after_book=True,
                                      gate_deadline_s=deadline)
        return await fn(1)
    with patch.object(booking_mod, "SINGLE_TI_RETRY_S", 0.02), patch.object(booking_mod, "SINGLE_TI_GRACE_S", 0.2):
        return asyncio.run(go()), logs


class BookNowTests(unittest.TestCase):
    """#015: mồi một lần, book NGAY khi sân ưu tiên có ticket-info 200; vẫn đúng 1 lệnh book."""

    def ti_done(self, s, puid):
        return next(t for t, w in s.calls if w == f"ticket-info {puid}")

    def test_books_priority_court_as_soon_as_its_ticket_info_returns(self):
        s = SlowTicketServer(ti_delay={652: 0.10, 1345: 0.02})   # MIK xong trước, Tonkin xong sau
        res, _ = shoot_now(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])   # chờ Tonkin, không nhảy sang MIK
        t_book = s.books()[0][0]
        self.assertGreaterEqual(t_book, self.ti_done(s, 652) + 0.10)
        self.assertLess(t_book, 0.10 + 0.08)                        # không chờ thêm vô cớ

    def test_priority_court_never_passes_falls_to_next_court(self):
        s = SlowTicketServer(ti_fail={652: 99})
        res, _ = shoot_now(s)
        self.assertEqual([w for _, w in s.books()], ["book CL05"])
        self.assertLessEqual(sum(w.startswith("ticket-info") for _, w in s.calls), 5)

    def test_ticket_info_slower_than_old_grace_still_books_before_deadline(self):
        s = SlowTicketServer(ti_delay={652: 0.35, 1345: 0.35})      # chậm hơn ân hạn cũ 0,2s
        res, _ = shoot_now(s, deadline=0.6)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"])

    def test_deadline_passed_no_book(self):
        s = SlowTicketServer(ti_delay={652: 0.5, 1345: 0.5})
        res, _ = shoot_now(s, deadline=0.2)
        self.assertFalse(res.success)
        self.assertIn("không sân nào qua được ticket-info", res.message)
        self.assertEqual(s.books(), [])

    def test_no_view_between_last_ticket_info_and_book(self):
        s = SlowTicketServer(ti_delay={652: 0.05})
        res, _ = shoot_now(s)
        self.assertTrue(res.success)
        n = [w for _, w in s.calls]
        book = next(i for i, w in enumerate(n) if w.startswith("book "))
        first_ti = min(i for i, w in enumerate(n) if w.startswith("ticket-info"))
        self.assertFalse([w for w in n[first_ti:book] if w.startswith(("places", "booking-time"))])
        self.assertEqual(n[:first_ti].count("places 131") + n[:first_ti].count("places 262"), 2)

    def test_930_is_final(self):
        s = SlowTicketServer(book_code=930)
        res, _ = shoot_now(s)
        self.assertEqual(res.code, 930)
        self.assertFalse(res.retryable)
        self.assertEqual(len(s.books()), 1)


class RetryServer(SlowTicketServer):
    """`book_codes` = mã trả về cho từng lệnh book đã QUA cổng, lần lượt (None = đặt được); hết danh sách
    thì đặt được. `book_delay` = giây trễ của lệnh book."""

    def __init__(self, book_codes=(), book_delay=0.0, ti_always_fail_after=None, **kw):
        super().__init__(**kw)
        self.book_codes, self.book_delay = list(book_codes), book_delay
        self.ti_always_fail_after = ti_always_fail_after     # từ lệnh ticket-info thứ n trở đi: lỗi
        self.n_ti = 0

    async def ticket_info(self, bdate, puid, tc):
        self.n_ti += 1
        if self.ti_always_fail_after is not None and self.n_ti > self.ti_always_fail_after:
            self._rec(f"ticket-info {puid}")
            raise ApiError(400, 1321, "thao tác bất thường")
        await super().ticket_info(bdate, puid, tc)

    async def book(self, opt):
        self._rec(f"book {opt.label[-4:]}")
        await asyncio.sleep(self.book_delay)
        if opt.place_utility_id not in self.gate:
            return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
        code = self.book_codes.pop(0) if self.book_codes else None
        if code == "lost":
            return AttemptResult(False, "mất kết nối khi đặt; chưa rõ kết quả", retryable=False, unknown=True)
        if code == "blocked":
            return AttemptResult(False, "máy chủ chặn yêu cầu (HTTP 403), dừng phiên", retryable=False)
        if code:
            return AttemptResult(False, f"lỗi (code={code})", retryable=True, code=code)
        return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label}", transaction_id=99)


def shoot_retry(server, max_books=5, until=1.0, watch_until=0.0, gap=0.02, fast=0, fast_until=0.0, min_cycle=0.0,
                burst=0.0, check=0.3, drain=0.3):
    logs = []

    async def go():
        fn = make_single_shot_attempt(server, server, target(("Tonkin", "MIK")), clock=server.clock, log=logs.append,
                                      book_at_s=0.0, refresh_at_s=None, check_after_book=True,
                                      gate_deadline_s=0.6, watch_until_s=watch_until, poll_interval_s=0.02,
                                      max_books=max_books, retry_until_s=until, fast_rebooks=fast,
                                      fast_until_s=fast_until, burst_rate=burst)
        return await fn(1)
    with patch.object(booking_mod, "SINGLE_TI_RETRY_S", 0.02), patch.object(booking_mod, "SINGLE_TI_GRACE_S", 0.2), \
            patch.object(booking_mod, "SINGLE_RETRY_GAP_S", gap), \
            patch.object(booking_mod, "SINGLE_FAST_MIN_CYCLE_S", min_cycle), \
            patch.object(booking_mod, "SINGLE_BURST_CHECK_S", check), \
            patch.object(booking_mod, "SINGLE_BURST_DRAIN_S", drain), \
            patch.object(booking_mod, "SINGLE_RETRY_OTHER_WAIT_S", 0.05):
        return asyncio.run(go()), logs


class RetryTests(unittest.TestCase):
    """#016 (owner 14/12: "đồng ý, tool làm như tôi"): 930 mà sân còn trống -> xem lại -> ticket-info -> book lại."""

    def seq(self, s):
        return [w for _, w in s.calls]

    def test_930_court_still_free_rebooks_same_court_until_accepted(self):
        s = RetryServer(book_codes=[930, 930])
        res, logs = shoot_retry(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06"] * 3)
        self.assertEqual(res.transaction_id, 99)

    def test_every_rebook_is_preceded_by_view_then_ticket_info(self):
        s = RetryServer(book_codes=[930, 930])
        shoot_retry(s)
        n = self.seq(s)
        books = [i for i, w in enumerate(n) if w.startswith("book ")]
        for a, b in zip(books, books[1:]):
            between = n[a + 1:b]
            self.assertIn("places 131", between)
            self.assertEqual(between[-1], "ticket-info 652")           # ticket-info là lệnh cuối trước book (A23)
            self.assertLess(between.index("places 131"), len(between) - 1)

    def test_court_taken_after_930_moves_to_next_court(self):
        s = RetryServer(book_codes=[930], taken_at={131: 0.03}, book_delay=0.05)   # Tonkin bị lấy lúc lệnh book đang bay
        res, _ = shoot_retry(s)
        self.assertTrue(res.success)
        self.assertEqual([w for _, w in s.books()], ["book CL06", "book CL05"])

    def test_all_selected_courts_full_stops_with_930(self):
        s = RetryServer(book_codes=[930] * 9, taken_at={131: 0.03, 262: 0.03}, book_delay=0.05)
        res, logs = shoot_retry(s)
        self.assertFalse(res.success)
        self.assertEqual(res.code, 930)
        self.assertFalse(res.retryable)
        self.assertEqual(len(s.books()), 1)
        self.assertTrue(any("KÍN" in m and "dừng" in m for m in logs))

    def test_stops_at_max_books(self):
        s = RetryServer(book_codes=[930] * 20)
        res, _ = shoot_retry(s, max_books=4)
        self.assertFalse(res.success)
        self.assertEqual(len(s.books()), 4)
        self.assertEqual(res.code, 930)
        self.assertIn("4", res.message)

    def test_stops_at_time_limit(self):
        s = RetryServer(book_codes=[930] * 200, book_delay=0.05)
        res, _ = shoot_retry(s, max_books=100, until=0.3)
        self.assertFalse(res.success)
        self.assertGreaterEqual(len(s.books()), 2)
        self.assertLess(s.books()[-1][0], 0.3)                          # không gửi lệnh book nào sau hạn
        self.assertLess(len(s.books()), 12)

    def test_min_gap_between_books(self):
        s = RetryServer(book_codes=[930, 930])
        shoot_retry(s, gap=0.08)
        t = [x for x, _ in s.books()]
        self.assertGreaterEqual(t[1] - t[0], 0.08)
        self.assertGreaterEqual(t[2] - t[1], 0.08)

    def test_max_books_one_keeps_single_shot(self):
        s = RetryServer(book_codes=[930])
        res, _ = shoot_retry(s, max_books=1)
        self.assertEqual(len(s.books()), 1)
        self.assertEqual(res.code, 930)

    def test_quota_or_401_after_first_book_stops(self):
        for status, code in ((400, 1102), (401, None)):
            s = RetryServer(book_codes=[930] * 5, view_error={3: (status, code)})   # lệnh xem thứ 3 = xem lại
            res, _ = shoot_retry(s)
            self.assertFalse(res.success)
            self.assertEqual(len(s.books()), 1)
            self.assertFalse(res.retryable)

    def test_quota_at_ticket_info_on_retry_stops_and_keeps_book_result(self):
        s = RetryServer(book_codes=[930] * 5)
        orig = s.ticket_info

        async def ti(bdate, puid, tc):
            if s.n_ti >= 2:
                s.n_ti += 1
                raise ApiError(400, 1102, "hết hạn mức")
            await orig(bdate, puid, tc)
        s.ticket_info = ti
        res, logs = shoot_retry(s)
        self.assertEqual((res.success, res.code, len(s.books())), (False, 930, 1))
        self.assertIn("1102", res.message)
        self.assertTrue(any("Mốc sân" in m for m in logs))

    def test_view_error_on_retry_still_ticket_infos_and_rebooks(self):
        s = RetryServer(book_codes=[930], view_error={3: (500, None)})
        res, _ = shoot_retry(s)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual(n[b[1] - 1], "ticket-info 652")

    def test_ticket_info_keeps_failing_on_retry_stops_after_three(self):
        s = RetryServer(book_codes=[930] * 5, ti_always_fail_after=2)
        res, logs = shoot_retry(s)
        self.assertFalse(res.success)
        self.assertEqual(len(s.books()), 1)
        self.assertEqual(s.n_ti, 2 + 3)
        self.assertEqual(res.code, 930)

    def test_two_1321_books_in_a_row_stop(self):
        s = RetryServer(book_codes=[1321, 1321, 1321, 1321])
        res, _ = shoot_retry(s)
        self.assertFalse(res.success)
        self.assertEqual(len(s.books()), 2)

    def test_non_retryable_book_error_stops(self):
        s = RetryServer(book_codes=[1102])
        res, _ = shoot_retry(s)
        self.assertEqual(len(s.books()), 1)
        self.assertEqual(res.code, 1102)

    def test_lost_connection_on_book_court_still_free_rebooks(self):
        s = RetryServer(book_codes=["lost"])
        res, _ = shoot_retry(s)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual(n[b[1] - 2:b[1]], ["places 131", "ticket-info 652"])

    def test_lost_connection_then_all_full_says_check_the_app(self):
        s = RetryServer(book_codes=["lost"], taken_at={131: 0.03, 262: 0.03}, book_delay=0.05)
        res, _ = shoot_retry(s)
        self.assertFalse(res.success)
        self.assertEqual(len(s.books()), 1)
        self.assertIn("kiểm tra vé trong app", res.message)

    def test_blocked_book_stops(self):
        s = RetryServer(book_codes=["blocked", 930])
        res, _ = shoot_retry(s)
        self.assertEqual((res.success, len(s.books())), (False, 1))
        self.assertIn("chặn", res.message)

    def test_strange_code_waits_then_rebooks(self):
        s = RetryServer(book_codes=[1060])
        res, logs = shoot_retry(s)
        self.assertTrue(res.success)
        t = [x for x, _ in s.books()]
        self.assertGreaterEqual(t[1] - t[0], 0.05)
        self.assertTrue(any("mã lỗi lạ" in m for m in logs))

    def test_three_strange_codes_in_a_row_stop(self):
        s = RetryServer(book_codes=[1060] * 9)
        res, _ = shoot_retry(s, max_books=9)
        self.assertEqual((res.success, len(s.books()), res.code), (False, 3, 1060))

    def test_strange_code_between_930s_does_not_accumulate(self):
        s = RetryServer(book_codes=[1060, 930, 1060, 930, 1060])
        res, _ = shoot_retry(s, max_books=9)
        self.assertTrue(res.success)
        self.assertEqual(len(s.books()), 6)

    def test_ticket_info_failure_does_not_double_count_1321_book(self):
        s = RetryServer(book_codes=[1321, 930], ti_fail={652: 1})
        s.ti_fail = {}
        orig, state = s.ticket_info, {"n": 0}

        async def ti(bdate, puid, tc):
            state["n"] += 1
            if state["n"] == 3:                      # ticket-info đầu tiên của phần bấm lại hỏng 1 lần
                s._rec(f"ticket-info {puid}")
                raise ApiError(400, 1321, "thao tác bất thường")
            await orig(bdate, puid, tc)
        s.ticket_info = ti
        res, _ = shoot_retry(s)
        self.assertTrue(res.success)                 # 1 lệnh book 1321 + 1 ticket-info hỏng ≠ "2 lệnh book 1321"
        self.assertEqual(len(s.books()), 3)

    def test_fast_rebooks_reuse_gate_then_do_a_view_cycle(self):
        s = RetryServer(book_codes=[930] * 5)
        res, _ = shoot_retry(s, max_books=9, fast=2)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual(len(b), 6)
        self.assertEqual((b[1] - b[0], b[2] - b[1]), (1, 1))          # 2 lệnh book lại ngay, không xem
        self.assertEqual(n[b[2] + 1:b[3]], ["places 131", "ticket-info 652"])   # rồi một vòng đủ
        self.assertEqual((b[4] - b[3], b[5] - b[4]), (1, 1))

    def test_fast_rebook_1321_falls_back_to_view_cycle(self):
        s = RetryServer(book_codes=[930])
        orig, state = s.book, {"n": 0}

        async def book(opt):
            state["n"] += 1
            if state["n"] == 2:
                s._rec(f"book {opt.label[-4:]}")
                return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
            return await orig(opt)
        s.book = book
        res, _ = shoot_retry(s, max_books=9, fast=2)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual(n[b[1] + 1:b[2]], ["places 131", "ticket-info 652"])

    def test_fast_rebook_1321_turns_fast_mode_off_for_the_session(self):
        s = RetryServer(book_codes=[930] * 6)
        orig, state = s.book, {"n": 0}

        async def book(opt):
            state["n"] += 1
            if state["n"] == 2:
                s._rec(f"book {opt.label[-4:]}")
                return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
            return await orig(opt)
        s.book = book
        res, logs = shoot_retry(s, max_books=9, fast=2)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        for a, c in zip(b[1:], b[2:]):                # sau lệnh 1321: mọi lệnh book đều qua một vòng đủ
            self.assertEqual(n[a + 1:c], ["places 131", "ticket-info 652"])
        self.assertTrue(any("book lại ngay bị 1321" in m for m in logs))

    def test_fast_rebooks_respect_min_gap(self):
        s = RetryServer(book_codes=[930, 930])
        shoot_retry(s, fast=2, gap=0.08)
        t = [x for x, _ in s.books()]
        self.assertGreaterEqual(min(t[1] - t[0], t[2] - t[1]), 0.08)

    def test_fast_until_keeps_rebooking_without_view_during_the_early_window(self):
        # Đoạn nghẽn đầu phiên: một vòng xem -> ticket-info mất nhiều giây, nên trước T+fast_until chỉ book lại.
        s = RetryServer(book_codes=[930] * 7)
        res, _ = shoot_retry(s, max_books=20, fast=2, gap=0.05, fast_until=0.3)
        self.assertTrue(res.success)
        n, b = self.seq(s), [i for i, (_, w) in enumerate(s.calls) if w.startswith("book ")]
        t = [x for x, w in s.calls if w.startswith("book ")]
        early = [k for k in range(1, len(b)) if t[k - 1] < 0.25]       # lệnh trước đó còn nằm sâu trong cửa sổ
        self.assertGreater(len(early), 2)                            # nhiều hơn `fast` = 2 lệnh liền
        for k in early:
            self.assertEqual(b[k] - b[k - 1], 1)                     # không lệnh xem/ticket-info nào ở giữa

    def test_first_book_after_the_early_window_goes_through_a_view_cycle(self):
        s = RetryServer(book_codes=[930] * 12)
        shoot_retry(s, max_books=20, until=2.0, fast=2, gap=0.05, fast_until=0.3)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        t = [x for x, w in s.calls if w.startswith("book ")]
        k = next(k for k in range(1, len(b)) if b[k] - b[k - 1] > 1)   # lệnh book đầu tiên có xem lại trước nó
        self.assertEqual(n[b[k - 1] + 1:b[k]], ["places 131", "ticket-info 652"])
        self.assertGreaterEqual(t[k - 1], 0.3 - 0.06)                # chỉ xảy ra khi cửa sổ đã hết
        self.assertEqual((b[k + 1] - b[k], b[k + 2] - b[k + 1]), (1, 1))   # sau đó về nhịp thường: 2 lệnh lại ngay
        self.assertEqual(n[b[k + 2] + 1:b[k + 3]], ["places 131", "ticket-info 652"])

    def test_fast_until_1321_still_turns_fast_mode_off(self):
        s = RetryServer(book_codes=[930] * 4)
        orig, state = s.book, {"n": 0}

        async def book(opt):
            state["n"] += 1
            if state["n"] == 3:
                s._rec(f"book {opt.label[-4:]}")
                return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
            return await orig(opt)
        s.book = book
        res, logs = shoot_retry(s, max_books=20, fast=2, gap=0.02, fast_until=5.0)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        for a, c in zip(b[2:], b[3:]):                # sau lệnh 1321: mọi lệnh book đều qua một vòng đủ, dù còn trong cửa sổ
            self.assertEqual(n[a + 1:c], ["places 131", "ticket-info 652"])

    def test_fast_until_needs_fast_rebooks_enabled(self):
        s = RetryServer(book_codes=[930, 930])
        shoot_retry(s, fast=0, fast_until=5.0)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        for a, c in zip(b, b[1:]):
            self.assertEqual(n[a + 1:c], ["places 131", "ticket-info 652"])

    def test_fast_rebooks_skipped_when_the_view_cycle_is_quick(self):
        # Hết nghẽn: vòng đủ ~1s -> đi vòng đủ cho mọi lệnh (lệnh nào cũng có ticket-info mới), khỏi book lại ngay.
        s = RetryServer(book_codes=[930] * 4)
        res, _ = shoot_retry(s, max_books=9, fast=2, min_cycle=0.5)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual((b[1] - b[0], b[2] - b[1]), (1, 1))         # chưa đo vòng nào -> coi là chậm -> book lại ngay
        for a, c in zip(b[2:], b[3:]):                               # đã đo được vòng nhanh -> luôn vòng đủ
            self.assertEqual(n[a + 1:c], ["places 131", "ticket-info 652"])

    def test_fast_rebooks_kept_when_the_view_cycle_is_slow(self):
        s = RetryServer(book_codes=[930] * 5, ti_delay={652: 0.12})
        res, _ = shoot_retry(s, max_books=9, until=3.0, fast=2, min_cycle=0.1)
        self.assertTrue(res.success)
        n = self.seq(s)
        b = [i for i, w in enumerate(n) if w.startswith("book ")]
        self.assertEqual(n[b[2] + 1:b[3]], ["places 131", "ticket-info 652"])
        self.assertEqual((b[4] - b[3], b[5] - b[4]), (1, 1))         # vòng vừa rồi chậm -> lại book lại ngay

    def test_watch_runs_after_final_book_and_never_books(self):
        s = RetryServer(book_codes=[930])
        res, logs = shoot_retry(s, watch_until=0.5)
        self.assertTrue(res.success)
        n = self.seq(s)
        last_book = max(i for i, w in enumerate(n) if w.startswith("book "))
        after = n[last_book + 1:]
        self.assertTrue(after and all(w.startswith("places") for w in after))
        self.assertEqual({w for w in after}, {f"places {c}" for c in ALL_COURTS})


PUID_AREA = {puid: cid for cid, (_, puid, _) in COURTS.items()}


class BurstServer(RetryServer):
    """Sân còn trống nhưng trước `accept_at` mọi lệnh book đều 930 (kiểu 08:30); lệnh đầu tiên GỬI sau mốc đó
    vào sân còn trống thì được nhận và sân thành KÍN. `drop_gate_at` = mốc server tự làm mất quyền book."""

    def __init__(self, accept_at=1e9, drop_gate_at=None, block_at=None, **kw):
        super().__init__(**kw)
        self.accept_at, self.drop_gate_at, self.block_at = accept_at, drop_gate_at, block_at
        self.tickets = []

    async def book(self, opt):
        sent = self.clock()
        self._rec(f"book {opt.label[-4:]}")
        if self.drop_gate_at is not None and sent >= self.drop_gate_at:
            self.gate.clear()
            self.drop_gate_at = None
        gated = opt.place_utility_id in self.gate
        await asyncio.sleep(self.book_delay)
        if self.block_at is not None and sent >= self.block_at:
            return AttemptResult(False, "máy chủ chặn yêu cầu (HTTP 403), dừng phiên", retryable=False)
        if not gated:
            return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=True, code=1321)
        area = PUID_AREA[opt.place_utility_id]
        taken = area in self.full or self.clock() >= self.taken_at.get(area, 1e9)
        if self.tickets:
            return AttemptResult(False, "hết hạn mức (code=1102)", retryable=False, code=1102)
        if taken or sent < self.accept_at:
            return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)
        self.tickets.append(opt.label[-4:])
        self.full.add(area)
        return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label}", transaction_id=77)


class BurstTests(unittest.TestCase):
    """#017: bấm dồn nhiều lệnh book/giây vào cùng một sân, không chờ lệnh trước về."""

    def seq(self, s):
        return [w for _, w in s.calls]

    def test_burst_wins_right_after_server_starts_accepting(self):
        s = BurstServer(accept_at=0.5, book_delay=0.05)
        res, logs = shoot_retry(s, max_books=500, until=3.0, burst=50, fast_until=5.0)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL06"])
        t = [x for x, _ in s.books()]
        won = min(x for x in t if x >= 0.5)
        self.assertLess(won - 0.5, 0.06)                              # lệnh trúng gửi ≤ ~3 nhịp sau khi server mở
        self.assertGreater(len([x for x in t if x < 0.5]), 12)       # trước đó bắn dày, chồng nhau (mỗi lệnh 0,05s)

    def test_burst_sends_no_view_before_the_early_window_ends(self):
        s = BurstServer(accept_at=0.4, book_delay=0.03)
        shoot_retry(s, max_books=500, until=3.0, burst=50, fast_until=5.0, check=0.05)
        n = self.seq(s)
        first = next(i for i, w in enumerate(n) if w.startswith("book "))
        self.assertTrue(all(w.startswith("book ") for w in n[first:] if not w.startswith("places")) and
                        not any(w == "places 131" for w in n[first:n.index("book CL06", first) + 15]))

    def test_burst_checks_court_periodically_then_keeps_firing(self):
        s = BurstServer(accept_at=0.9, book_delay=0.02)
        res, _ = shoot_retry(s, max_books=500, until=3.0, burst=40, check=0.2)
        self.assertTrue(res.success)
        n = self.seq(s)
        first = next(i for i, w in enumerate(n) if w.startswith("book "))
        checks = [i for i in range(first, len(n) - 1) if n[i] == "places 131" and n[i + 1] == "ticket-info 652"]
        self.assertGreaterEqual(len(checks), 3)                       # ~0,2s xem lại một lần, lệnh xem luôn kèm ticket-info
        self.assertTrue(n[checks[0] + 2].startswith("book "))

    def test_burst_moves_to_next_court_when_priority_court_is_taken(self):
        s = BurstServer(accept_at=0.6, book_delay=0.02, taken_at={131: 0.25})
        res, logs = shoot_retry(s, max_books=500, until=3.0, burst=40, check=0.15)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL05"])
        self.assertTrue(any("chuyển sang bấm dồn VHSMC_CL05" in m for m in logs))

    def test_burst_stops_when_all_courts_full(self):
        s = BurstServer(book_delay=0.02, taken_at={131: 0.2, 262: 0.2})
        res, _ = shoot_retry(s, max_books=500, until=3.0, burst=40, check=0.15)
        self.assertFalse(res.success)
        self.assertIn("mọi sân đã chọn đều KÍN", res.message)
        self.assertEqual(s.tickets, [])

    def test_burst_respects_max_books_and_time_limit(self):
        s = BurstServer(book_delay=0.02)
        res, _ = shoot_retry(s, max_books=30, until=3.0, burst=100, fast_until=5.0)
        self.assertEqual(len(s.books()), 30)
        self.assertIn("đã gửi đủ 30 lệnh book", res.message)
        s = BurstServer(book_delay=0.02)
        res, _ = shoot_retry(s, max_books=5000, until=0.4, burst=50, fast_until=5.0)
        self.assertIn("quá hạn bấm lại", res.message)
        self.assertLessEqual(max(x for x, _ in s.books()), 0.4 + 0.05)

    def test_burst_stops_at_once_when_server_blocks(self):
        s = BurstServer(book_delay=0.02, block_at=0.3)
        res, _ = shoot_retry(s, max_books=5000, until=3.0, burst=50, fast_until=5.0)
        self.assertFalse(res.success)
        self.assertIn("máy chủ chặn", res.message)
        self.assertLess(max(x for x, _ in s.books()), 0.3 + 0.1)      # chỉ còn các lệnh đã bắn trước khi biết bị chặn

    def test_burst_catches_a_win_that_returns_after_firing_stopped(self):
        s = BurstServer(accept_at=0.0, book_delay=0.25)               # lệnh được nhận về chậm hơn cả lúc hết trần
        s.book_codes = []
        orig = s.book

        async def book(opt):                                          # lệnh đầu (ngoài loạt bấm dồn) 930 ngay
            if not s.books():
                s._rec(f"book {opt.label[-4:]}")
                return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)
            return await orig(opt)
        s.book = book
        res, _ = shoot_retry(s, max_books=4, until=3.0, burst=100, fast_until=5.0, drain=1.0)
        self.assertTrue(res.success)
        self.assertEqual(s.tickets, ["CL06"])                          # các lệnh bay cùng lúc không ra vé thứ hai

    def test_burst_regates_without_view_after_repeated_1321(self):
        s = BurstServer(accept_at=0.8, book_delay=0.02, drop_gate_at=0.3)
        res, logs = shoot_retry(s, max_books=500, until=3.0, burst=40, fast_until=5.0)
        self.assertTrue(res.success)
        n = self.seq(s)
        first = next(i for i, w in enumerate(n) if w.startswith("book "))
        last = max(i for i, w in enumerate(n) if w.startswith("book "))
        self.assertEqual(n[first:last].count("ticket-info 652"), 1)    # đúng một lần ticket-info lại
        self.assertNotIn("places 131", n[first:last])                  # không cần xem lại trước khi bắn tiếp (A29)
        self.assertTrue(any("bị 1321 -> ticket-info lại" in m for m in logs))

    def test_burst_gives_up_when_1321_persists(self):
        s = BurstServer(book_delay=0.01)

        async def ticket_info(bdate, puid, tc):                        # ticket-info 200 nhưng không cấp quyền book
            s._rec(f"ticket-info {puid}")
        res0 = None
        orig_ti = s.ticket_info
        state = {"n": 0}

        async def ti(bdate, puid, tc):
            state["n"] += 1
            if state["n"] <= 2:                                        # 2 lệnh ticket-info đầu (MIK, Tonkin) bình thường
                return await orig_ti(bdate, puid, tc)
            return await ticket_info(bdate, puid, tc)
        s.ticket_info = ti
        s.drop_gate_at = 0.2
        res, _ = shoot_retry(s, max_books=5000, until=5.0, burst=100, fast_until=9.0)
        self.assertFalse(res.success)
        self.assertIn("vẫn 1321 sau 3 lần ticket-info lại", res.message)

    def test_burst_off_keeps_the_016_rhythm(self):
        s = RetryServer(book_codes=[930, 930])
        res, _ = shoot_retry(s, burst=0.0)
        self.assertTrue(res.success)
        self.assertEqual(len(s.books()), 3)


class RunOneBookNowWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_gate_deadline_from_config(self):
        seen = {}

        def fake_factory(*a, **k):
            seen.update(k)

            async def attempt(i):
                return AttemptResult(False, "x", retryable=False)
            return attempt

        class FakeHttp:
            async def get(self, *a, **k):
                return SimpleNamespace(status_code=200)

        class FakeClient:
            async def __aenter__(self):
                return FakeHttp()

            async def __aexit__(self, *a):
                return False

        async def fake_run(*a, **k):
            return AttemptResult(False, "x", retryable=False)

        async def ok(*a, **k):
            return True

        async def offset(*a, **k):
            return 0.0, 0.01

        from datetime import datetime, timedelta, timezone
        fire = datetime.now(timezone(timedelta(hours=7))) + timedelta(seconds=1)
        cfg = SimpleNamespace(sniper=SniperSettings(fire_at_iso=fire.isoformat(), single_book_at_s=0.0,
                                                    single_refresh_at_s=0.0, single_gate_deadline_s=20.0),
                              booking_tokens="none", device_id="x", transport="dart",
                              account=SimpleNamespace(phone="0900000000", get_password=lambda: "pw"))
        with patch.object(main.client_mod, "make_client", lambda **k: FakeClient()), \
                patch.object(main, "Auth", lambda *a: SimpleNamespace(token=None)), \
                patch.object(main, "_ensure_logged_in", ok), \
                patch.object(main, "measure_offset_precise", offset), \
                patch.object(main, "Catalog", lambda http, auth: None), \
                patch.object(main, "Booking", lambda http, auth, tp: None), \
                patch.object(main, "make_single_shot_attempt", fake_factory), \
                patch.object(main, "run", fake_run), \
                patch.object(main, "_store_result", lambda *a, **k: None):
            await main._run_one(cfg, target(("Tonkin", "MIK")))
        self.assertEqual(seen["book_at_s"], 0.0)
        self.assertIsNone(seen["refresh_at_s"])
        self.assertEqual(seen["gate_deadline_s"], 20.0)
        self.assertEqual((seen["max_books"], seen["retry_until_s"], seen["fast_rebooks"], seen["fast_until_s"],
                          seen["burst_rate"]), (120, 180.0, 0, 0.0, 0.0))   # #016; trần 30 hết ở ~T+45 (review 14/12) -> 120


if __name__ == "__main__":
    unittest.main()
