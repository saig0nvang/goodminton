"""Đợt thử muộn sau phát T+0 (docs/decisions.md #010)."""
import asyncio
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app import main
from app.booking import late_retry
from app.catalog import ApiError, BookingOption, booking_date_ms, slot_frame_guess
from app.config import SniperSettings, Target
from app.sniper import AttemptResult

DATE = "2030-01-02"
COURTS = {131: (829, "VHSMC_CL06", 652), 262: (1370, "VHSMC_CL05", 1345),
          129: (825, "VHSMC_CL10", 648), 130: (827, "VHSMC_CL08", 650), 306: (1453, "VHSMC_CL04", 1453)}


def target(hours=("18:00",), areas=("MIK", "Tonkin")):
    return Target(utility_id=78, date=DATE, want_hours=list(hours), area_names=list(areas))


class LateCatalog:
    """Server giả lúc ~T+65s: ghi lại từng lệnh. `free` = {(giờ, classifyId)} còn trống."""

    def __init__(self, free=(), places_error=None, ticket_errors=None, classify_ids=None):
        self.free = set(free)
        self.places_error = places_error
        self.ticket_errors = ticket_errors or {}
        self.classify_ids = classify_ids
        self.calls: list[str] = []

    async def wanted_frames(self, utility_id, date, want_hours=None):
        self.calls.append("booking-time")
        return [slot_frame_guess(date, h) for h in (want_hours or ["18:00"])]

    async def classify_ids_for(self, utility_id, frame, area_names=None):
        return list(self.classify_ids or [])

    async def frame_options(self, utility_id, date, frame, classify_id, court_codes=None):
        hour = frame.label[:5]
        self.calls.append(f"places {hour} {classify_id}")
        if self.places_error:
            raise ApiError(400, self.places_error, "lỗi")
        if (hour, classify_id) not in self.free:
            return []
        place_id, code, puid = COURTS[classify_id]
        return [BookingOption(booking_date_ms(date), place_id, frame.time_constraint_id, utility_id,
                              f"{frame.label} · {code}", place_utility_id=puid)]

    async def ticket_info(self, bdate, puid, tc):
        self.calls.append(f"ticket-info {puid}")
        if puid in self.ticket_errors:
            raise ApiError(400, self.ticket_errors[puid], "thao tác bất thường")


class LateBooking:
    def __init__(self, catalog, sold_out=()):
        self.catalog, self.sold_out = catalog, set(sold_out)

    async def book(self, opt):
        self.catalog.calls.append(f"book {opt.label[-4:]}")
        if opt.label[-4:] in self.sold_out:
            return AttemptResult(False, f"{opt.label}: hết chỗ (code=930)", retryable=True, code=930)
        return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label}", transaction_id=1)


def run_late(cat, bk, tgt):
    return asyncio.run(late_retry(cat, bk, tgt))


class LateRetryTests(unittest.TestCase):
    def test_books_court_that_fresh_views_show_free(self):
        cat = LateCatalog(free={("18:00", 131)})
        res, hope = run_late(cat, LateBooking(cat), target())
        self.assertTrue(res.success)
        self.assertEqual(cat.calls, ["booking-time", "places 18:00 262", "places 18:00 131",
                                     "ticket-info 652", "book CL06"])

    def test_all_full_sends_no_ticket_or_book_and_no_more_waves(self):
        cat = LateCatalog(free=())
        res, hope = run_late(cat, LateBooking(cat), target())
        self.assertFalse(res.success)
        self.assertFalse(hope)
        self.assertFalse([c for c in cat.calls if c.startswith("book ")])
        self.assertNotIn("ticket-info", " ".join(cat.calls))

    def test_places_1102_means_maybe_booked_and_stops(self):
        cat = LateCatalog(places_error=1102)
        res, hope = run_late(cat, LateBooking(cat), target())
        self.assertEqual(res.code, 1102)
        self.assertFalse(hope)
        self.assertIn("RẤT CÓ THỂ ĐÃ ĐẶT ĐƯỢC", res.message)
        self.assertFalse([c for c in cat.calls if c.startswith("book ")])

    def test_retries_court_lost_at_t0_and_moves_on_after_930(self):
        # Không nhớ sân đã 930 ở phát T+0: CL05 được thử lại; 930 -> sang CL06 cùng khung.
        cat = LateCatalog(free={("18:00", 262), ("18:00", 131)})
        res, _ = run_late(cat, LateBooking(cat, sold_out={"CL05"}), target())
        self.assertTrue(res.success)
        self.assertEqual(cat.calls[-4:], ["ticket-info 1345", "book CL05", "ticket-info 652", "book CL06"])

    def test_free_but_930_keeps_hope_for_next_wave(self):
        cat = LateCatalog(free={("18:00", 131)})
        res, hope = run_late(cat, LateBooking(cat, sold_out={"CL06"}), target())
        self.assertFalse(res.success)
        self.assertTrue(hope)

    def test_ticket_info_1321_skips_book_but_keeps_hope(self):
        cat = LateCatalog(free={("18:00", 131)}, ticket_errors={652: 1321})
        res, hope = run_late(cat, LateBooking(cat), target())
        self.assertFalse(res.success)
        self.assertTrue(hope)
        self.assertNotIn("book CL06", cat.calls)

    def test_books_inside_one_frame_before_viewing_the_next(self):
        # H4: gate có thể chỉ nhớ khung xem gần nhất -> xong 18:00 rồi mới xem 16:00.
        cat = LateCatalog(free={("18:00", 131), ("16:00", 131)})
        res, _ = run_late(cat, LateBooking(cat, sold_out={"CL06"}), target(hours=("18:00", "16:00"), areas=("Tonkin",)))
        self.assertEqual(cat.calls, ["booking-time", "places 18:00 131", "ticket-info 652", "book CL06",
                                     "places 16:00 131", "ticket-info 652", "book CL06"])

    def test_places_capped_at_three_per_wave(self):
        cat = LateCatalog(free=(), classify_ids=[131, 129, 130, 306, 262])
        run_late(cat, LateBooking(cat), target(areas=()))
        self.assertEqual(sum(c.startswith("places") for c in cat.calls), 3)


def settings(**kw):
    return SniperSettings(**{"late_waves": 2, "late_retry_after_s": 0.0, **kw})


class LateWavesTests(unittest.IsolatedAsyncioTestCase):
    async def run_waves(self, outcomes, **kw):
        seen = []

        async def fake_late(catalog, booking, tgt, log=None):
            seen.append(1)
            return outcomes[len(seen) - 1]

        first = AttemptResult(False, "hết sân trống khớp tiêu chí", retryable=False)
        with patch.object(main, "late_retry", fake_late):
            res = await main._late_waves(None, None, target(), settings(**kw), lambda m: None, first)
        return res, len(seen)

    async def test_first_wave_books(self):
        res, n = await self.run_waves([(AttemptResult(True, "ĐẶT ĐƯỢC", transaction_id=7), False)])
        self.assertTrue(res.success)
        self.assertEqual(n, 1)

    async def test_second_wave_only_when_first_saw_a_free_court(self):
        fail = AttemptResult(False, "930", retryable=False, code=930)
        _, n = await self.run_waves([(fail, True), (fail, True)])
        self.assertEqual(n, 2)
        _, n = await self.run_waves([(fail, False), (fail, True)])
        self.assertEqual(n, 1)

    async def test_quota_stops_waves(self):
        res, n = await self.run_waves([(AttemptResult(False, "1102", retryable=False, code=1102), True),
                                       (AttemptResult(True, "x"), False)])
        self.assertEqual((res.code, n), (1102, 1))

    async def test_disabled(self):
        res, n = await self.run_waves([], late_waves=0)
        self.assertEqual((res.message, n), ("hết sân trống khớp tiêu chí", 0))


class RunOneLateWaveTests(unittest.IsolatedAsyncioTestCase):
    """Chạy khô `_run_one` với server giả: phát T+0 thua hết, đợt muộn ~T+65s đặt được."""

    async def run_one(self, first: AttemptResult, cat: LateCatalog):
        stored = []

        class FakeHttp:
            async def get(self, *a, **k):
                return SimpleNamespace(status_code=200)

        class FakeClient:
            async def __aenter__(self):
                return FakeHttp()

            async def __aexit__(self, *a):
                return False

        async def fake_run(*a, **k):
            return first

        async def ok(*a, **k):
            return True

        async def offset(*a, **k):
            return 0.0, 0.01

        fire = datetime.now(timezone(timedelta(hours=7))) + timedelta(seconds=1)
        cfg = SimpleNamespace(
            # Đợt muộn chỉ có ở đường cũ (single_shot=False) từ #012.
            sniper=settings(fire_at_iso=fire.isoformat(), late_waves=2, single_shot=False),
            booking_tokens="none", device_id="x", transport="dart",
            account=SimpleNamespace(phone="0900000000", get_password=lambda: "pw"))
        with patch.object(main.client_mod, "make_client", lambda **k: FakeClient()), \
                patch.object(main, "Auth", lambda *a: SimpleNamespace(token=None)), \
                patch.object(main, "_ensure_logged_in", ok), \
                patch.object(main, "measure_offset_precise", offset), \
                patch.object(main, "Catalog", lambda http, auth: cat), \
                patch.object(main, "Booking", lambda http, auth, tp: LateBooking(cat)), \
                patch.object(main, "run", fake_run), \
                patch.object(main, "_store_result", lambda *a, **k: stored.append(a)):
            await main._run_one(cfg, target())
        return stored[-1], cat.calls

    async def test_t0_lost_then_late_wave_books(self):
        cat = LateCatalog(free={("18:00", 131)})
        (state, msg, *_), calls = await self.run_one(
            AttemptResult(False, "hết sân trống khớp tiêu chí", retryable=False), cat)
        self.assertEqual(state, "success")
        self.assertEqual(calls[-2:], ["ticket-info 652", "book CL06"])

    async def test_no_late_wave_after_quota(self):
        cat = LateCatalog(free={("18:00", 131)})
        (state, *_), calls = await self.run_one(AttemptResult(False, "1102", retryable=False, code=1102), cat)
        self.assertEqual(state, "failed")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
