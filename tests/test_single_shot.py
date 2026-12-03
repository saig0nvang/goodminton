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


if __name__ == "__main__":
    unittest.main()
