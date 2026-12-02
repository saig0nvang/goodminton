import asyncio
import json
import unittest

import httpx

from app.auth import Auth, Token
from app.booking import Booking, make_resolve_book_attempt
from app.sniper import AttemptResult
from app.catalog import ApiError, BookingOption, TimeFrame, court_rank, slot_frame_guess
from app.checksum import booking_checksum
from app.config import Target


class ChecksumTests(unittest.TestCase):
    def test_independent_successful_app_capture(self):
        request = {
            "bookingDate": 1783565451641, "placeId": 829,
            "timeConstraintId": 589, "utilityId": 78,
            "residentTicket": 1, "residentChildTicket": None,
            "guestTicket": None, "guestChildTicket": None,
        }
        self.assertEqual(
            booking_checksum([request]),
            "229dcac0e6253e643cf2f1fb6ed3fa7d0da90871373c18aa5eb35c4cd6d2f3ab",
        )

    def test_sum_across_requests_and_null_default(self):
        self.assertEqual(
            booking_checksum([{"utilityId": 10, "placeId": None}, {"placeId": 20}]),
            booking_checksum([{"bookingDate": 30}]),
        )
        self.assertEqual(booking_checksum(None), booking_checksum([]))
        with self.assertRaises(ValueError):
            booking_checksum([{"placeId": "829"}])


class OneCourtCatalog:
    """Catalog giả: 1 khung giờ, 1 khu đã biết, trả sẵn `options` cho places."""
    options: list = []

    async def wanted_frames(self, *a):
        return [TimeFrame(586, 0, 0, False)]

    async def classify_ids_for(self, *a):
        return [131]

    async def frame_options(self, *a):
        return list(self.options)


class FallbackCatalog:
    """Catalog giả ghi lại từng lệnh: 2 khung giờ (18:00 rồi 16:00), mỗi khung 1 sân Tonkin."""

    def __init__(self, not_open_times: int = 0):
        self.calls: list[str] = []
        self.not_open_times = not_open_times
        self.viewed: set[str] = set()     # như server: ticket-info chỉ qua khi đã xử lý cả 2 lệnh xem

    async def wanted_frames(self, *a):
        self.calls.append("booking-time")
        if self.not_open_times:
            self.not_open_times -= 1
            raise ApiError(400, 1059, "chưa mở")
        self.viewed.add("booking-time")
        return [slot_frame_guess("2030-01-02", "18:00"), slot_frame_guess("2030-01-02", "16:00")]

    async def classify_ids_for(self, *a):
        return [131]    # Tonkin đã biết -> Catalog thật không gọi API classifies

    async def frame_options(self, utility_id, date, frame, classify_id, codes):
        self.calls.append(f"places {frame.time_constraint_id}")
        self.viewed.add("places")
        label = "18:00 · CL06" if frame.time_constraint_id == 591 else "16:00 · CL06"
        return [BookingOption(1000, 829, frame.time_constraint_id, 78, label, place_utility_id=652)]

    async def ticket_info(self, bdate, place_utility_id, tc):
        self.calls.append(f"ticket-info {tc}")
        if self.viewed != {"booking-time", "places"}:
            raise ApiError(400, 1321, "thao tác bất thường")


class SoldOutFirstBooking:
    def __init__(self, calls):
        self.calls = calls

    async def book(self, opt):
        self.calls.append(f"book {opt.time_constraint_id}")
        if opt.time_constraint_id == 591:
            return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)
        return AttemptResult(True, "ok", transaction_id=1)


TONKIN_18_16 = Target(utility_id=78, date="2030-01-02", want_hours=["18:00", "16:00"], area_names=["Tonkin"])


class AttemptFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_sold_out_court_falls_back_without_viewing_it_again(self):
        catalog = FallbackCatalog()
        attempt = make_resolve_book_attempt(catalog, SoldOutFirstBooking(catalog.calls), TONKIN_18_16)
        result = await attempt(1)
        self.assertTrue(result.success)
        # booking-time đúng 1 lần; sân 18:00 mất -> sang thẳng 16:00, không xem lại 18:00.
        self.assertEqual(catalog.calls, [
            "booking-time", "places 591", "ticket-info 591", "book 591",
            "places 590", "ticket-info 590", "book 590",
        ])

    async def test_parallel_places_discarded_when_ids_changed(self):
        catalog = FallbackCatalog()
        real = slot_frame_guess("2030-01-02", "18:00")
        moved = TimeFrame(999, real.from_time, real.to_time, False)   # Vinhomes đổi timeConstraintId

        async def frames(*a):
            catalog.calls.append("booking-time")
            return [moved]
        catalog.wanted_frames = frames      # không đánh dấu "đã xem" -> ticket-info đón đầu bị 1321
        real_ticket_info = catalog.ticket_info

        async def ticket_info(bdate, puid, tc):
            catalog.viewed.add("booking-time")
            if tc == 591:
                catalog.calls.append("ticket-info 591")
                raise ApiError(400, 1321, "ID cũ")
            await real_ticket_info(bdate, puid, tc)
        catalog.ticket_info = ticket_info

        class Ok:
            async def book(self, opt):
                return AttemptResult(True, "ok", transaction_id=1)

        result = await make_resolve_book_attempt(catalog, Ok(), TONKIN_18_16)(1)
        self.assertTrue(result.success)
        # places song song (ID đoán 591) bị bỏ, tác vụ nền xem luôn bằng ID thật 999 và về trước
        # mốc đón đầu -> không gửi ticket-info với ID cũ, đi phễu thường với ID thật.
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "places 999", "ticket-info 999"])

    async def test_early_ticket_info_books_without_waiting_for_views_result(self):
        catalog = FallbackCatalog()
        booked = []

        class Ok:
            async def book(self, opt):
                booked.append(opt.label)
                return AttemptResult(True, "ok", transaction_id=1)

        result = await make_resolve_book_attempt(catalog, Ok(), TONKIN_18_16)(1)
        self.assertTrue(result.success)
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "ticket-info 591"])
        self.assertEqual(len(booked), 1)

    async def test_early_ticket_info_rejected_falls_back_to_normal_funnel(self):
        catalog = FallbackCatalog()
        viewed_on_time = catalog.viewed

        async def slow_frames(*a):           # server chưa xử lý xong booking-time khi ticket-info tới
            catalog.calls.append("booking-time")
            await asyncio.sleep(0.4)
            viewed_on_time.add("booking-time")
            return [slot_frame_guess("2030-01-02", "18:00")]
        catalog.wanted_frames = slow_frames

        class Ok:
            async def book(self, opt):
                catalog.calls.append(f"book {opt.time_constraint_id}")
                return AttemptResult(True, "ok", transaction_id=1)

        result = await make_resolve_book_attempt(catalog, Ok(), TONKIN_18_16)(1)
        self.assertTrue(result.success)
        self.assertEqual(catalog.calls, [
            "booking-time", "places 591", "ticket-info 591",   # đón đầu bị 1321
            "ticket-info 591", "book 591",                     # xem xong -> phễu thường, cùng sân
        ])

    async def test_not_open_yet_retries_quickly_then_books(self):
        catalog = FallbackCatalog(not_open_times=1)
        attempt = make_resolve_book_attempt(catalog, SoldOutFirstBooking(catalog.calls), TONKIN_18_16)
        first = await attempt(1)
        self.assertTrue(first.retryable)
        self.assertEqual((first.code, first.retry_after), (1059, 0.3))
        self.assertTrue((await attempt(2)).success)
        self.assertEqual(catalog.calls.count("booking-time"), 2)

    async def test_all_choices_sold_out_stops_instead_of_retrying(self):
        catalog = FallbackCatalog()

        class AlwaysSoldOut:
            async def book(self, opt):
                return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)

        attempt = make_resolve_book_attempt(catalog, AlwaysSoldOut(), TONKIN_18_16)
        result = await attempt(1)
        self.assertFalse(result.retryable)
        self.assertIn("hết sân trống", result.message)
        self.assertEqual(catalog.calls.count("booking-time"), 1)

    async def test_endpoint_budget_stops_before_fourth_call(self):
        catalog = FallbackCatalog(not_open_times=5)
        attempt = make_resolve_book_attempt(catalog, None, TONKIN_18_16)
        for i in range(3):
            self.assertTrue((await attempt(i + 1)).retryable)
        result = await attempt(4)
        self.assertFalse(result.retryable)
        self.assertIn("booking-time", result.message)
        self.assertEqual(catalog.calls.count("booking-time"), 3)


class SaferFunnelTests(unittest.IsolatedAsyncioTestCase):
    async def test_never_books_when_ticket_info_fails(self):
        class Catalog(OneCourtCatalog):
            options = [BookingOption(1000, 829, 586, 78, "08:00 · CL06", place_utility_id=652)]
            async def ticket_info(self, *a):
                raise ApiError(502, None, "bad gateway")

        class NoBook:
            async def book(self, opt):
                raise AssertionError("book khi ticket-info lỗi -> chắc chắn 1321")

        result = await make_resolve_book_attempt(Catalog(), NoBook(), Target(utility_id=78, want_hours=["08:00"]))(1)
        self.assertTrue(result.retryable)
        self.assertEqual(result.retry_after, 0.3)

    async def test_quota_after_unclear_post_reports_probably_booked(self):
        class Catalog(OneCourtCatalog):
            options = [BookingOption(1000, 829, 586, 78, "08:00 · CL06", place_utility_id=652)]
            async def ticket_info(self, *a):
                pass

        class Flaky:
            calls = 0
            async def book(self, opt):
                Flaky.calls += 1
                if Flaky.calls == 1:
                    return AttemptResult(False, "HTTP 502 (không parse được)", retryable=True)
                return AttemptResult(False, "hết hạn mức (code=1102)", retryable=False, code=1102)

        attempt = make_resolve_book_attempt(Catalog(), Flaky(), Target(utility_id=78, want_hours=["08:00"]))
        self.assertTrue((await attempt(1)).retryable)
        second = await attempt(2)
        self.assertIn("RẤT CÓ THỂ ĐÃ ĐẶT", second.message)

    def test_court_codes_match_case_and_shorthand(self):
        self.assertEqual(court_rank("VHSMC_CL06", ["cl06"]), 0)
        self.assertEqual(court_rank("VHSMC_CL06", ["VHSMC_CL09", "vhsmc_cl06"]), 1)
        self.assertIsNone(court_rank("VHSMC_CL06", ["CL0"]))

    async def test_second_early_ticket_info_books_while_views_still_pending(self):
        catalog = FallbackCatalog()
        sent_book_at = []

        async def slow_frames(*a):            # server xử lý xong ở ~1s, phản hồi về mình ở ~5s
            catalog.calls.append("booking-time")
            await asyncio.sleep(1.0)
            catalog.viewed.add("booking-time")
            await asyncio.sleep(4.0)
            return [slot_frame_guess("2030-01-02", "18:00")]
        catalog.wanted_frames = slow_frames
        t0 = asyncio.get_running_loop().time()

        class Ok:
            async def book(self, opt):
                sent_book_at.append(asyncio.get_running_loop().time() - t0)
                return AttemptResult(True, "ok", transaction_id=1)

        result = await make_resolve_book_attempt(catalog, Ok(), TONKIN_18_16)(1)
        self.assertTrue(result.success)
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "ticket-info 591", "ticket-info 591"])
        self.assertLess(sent_book_at[0], 3.0)     # đặt ở mốc 2s, không chờ booking-time về (5s)


class PeakCatalog(FallbackCatalog):
    """Độ trễ thật lúc 08:30 ngày 30/10 (log VPS): server xử lý 2 lệnh xem ngay nhưng phản hồi về
    sau 1,17s; ticket-info đón đầu (gửi T+0,2s) mất 1,29s; lệnh ticket-info gửi sau mất 3,59s.
    Mặc định server ghi nhận ticket-info lúc trả lời (M1 trong docs/decisions.md: khớp cả 7 lần
    đo thật 2/12 — book chỉ qua khi phản hồi book về SAU phản hồi ticket-info)."""

    def __init__(self, early_ok: bool = True, ticket_server_delay: float | None = None):
        super().__init__()
        self.early_ok = early_ok
        self.ticket_latency = [1.289, 3.594]
        self.ticket_server_delay = ticket_server_delay    # lúc server XỬ LÝ xong ticket-info
        self.ticketed: set[int] = set()                   # khung server đã ghi nhận ticket-info

    async def wanted_frames(self, *a):
        self.calls.append("booking-time")
        self.viewed.add("booking-time")
        await asyncio.sleep(1.174)
        return [slot_frame_guess("2030-01-02", "18:00")]

    async def frame_options(self, utility_id, date, frame, classify_id, codes):
        opts = await super().frame_options(utility_id, date, frame, classify_id, codes)
        await asyncio.sleep(1.174)
        return opts

    async def ticket_info(self, bdate, place_utility_id, tc):
        first = not any(c.startswith("ticket-info") for c in self.calls)
        self.calls.append(f"ticket-info {tc}")
        latency = self.ticket_latency.pop(0)
        processed = latency if self.ticket_server_delay is None else self.ticket_server_delay
        await asyncio.sleep(processed)
        rejected = first and not self.early_ok
        if not rejected:
            self.ticketed.add(tc)
        await asyncio.sleep(latency - processed)
        if rejected:
            raise ApiError(400, 1321, "thao tác bất thường")


class GateBooking:
    """book như server: 1321 nếu lúc xử lý book chưa có ticket-info cho khung đó."""

    def __init__(self, catalog, t0, codes=()):
        self.catalog, self.t0, self.sent, self.codes = catalog, t0, [], list(codes)

    async def book(self, opt):
        self.sent.append(asyncio.get_running_loop().time() - self.t0)
        self.catalog.calls.append(f"book {opt.time_constraint_id}")
        if self.codes:
            code = self.codes.pop(0)
            return AttemptResult(False, f"code={code}", retryable=code != 1321, code=code)
        if opt.time_constraint_id not in self.catalog.ticketed:
            return AttemptResult(False, "thao tác bất thường (code=1321)", retryable=False, code=1321)
        return AttemptResult(True, "ok", transaction_id=1)


class PeakEarlyTicketTests(unittest.IsolatedAsyncioTestCase):
    async def run_peak(self, catalog, pipeline=True):
        bk = GateBooking(catalog, asyncio.get_running_loop().time())
        result = await make_resolve_book_attempt(catalog, bk, TONKIN_18_16, pipeline=pipeline)(1)
        self.assertTrue(result.success)
        return bk.sent

    async def test_pipelined_book_1321_rebooks_as_soon_as_early_ticket_returns(self):
        catalog = PeakCatalog()                  # như 14:45 ngày 2/12: book về trước ticket-info -> 1321
        sent = await self.run_peak(catalog)
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "ticket-info 591", "book 591", "book 591"])
        self.assertLess(sent[0], 0.5)            # T+0,2 ticket-info, +0,1 book nối đuôi
        self.assertLess(sent[1], 1.6)            # book lại ngay khi ticket-info về (T+1,49): không chậm hơn

    async def test_pipelined_book_passes_when_server_finished_ticket_first(self):
        catalog = PeakCatalog(ticket_server_delay=0.0)   # như 14:32: ticket-info xong trước khi xét book
        sent = await self.run_peak(catalog)
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "ticket-info 591", "book 591"])
        self.assertLess(sent[0], 0.5)

    async def test_pipelined_book_and_early_ticket_both_rejected_then_normal_funnel(self):
        catalog = PeakCatalog(early_ok=False)
        await self.run_peak(catalog)
        self.assertEqual(catalog.calls, [
            "booking-time", "places 591", "ticket-info 591", "book 591",   # cả hai 1321 -> tắt nối đuôi
            "ticket-info 591", "book 591",                                 # phễu thường, chờ rồi mới book
        ])

    async def test_views_back_first_still_books_on_inflight_early_ticket(self):
        catalog = PeakCatalog()
        sent = await self.run_peak(catalog, pipeline=False)
        self.assertLess(sent[0], 1.6)            # trước bản sửa: 4,77s (gửi lại ticket-info, chờ 3,59s)
        self.assertEqual(catalog.calls, ["booking-time", "places 591", "ticket-info 591", "book 591"])

    async def test_inflight_early_ticket_rejected_then_sends_a_new_one(self):
        catalog = PeakCatalog(early_ok=False)
        await self.run_peak(catalog, pipeline=False)
        self.assertEqual(catalog.calls, [
            "booking-time", "places 591", "ticket-info 591",   # đón đầu: 1321 sau 1,29s
            "ticket-info 591", "book 591",                     # lúc đó mới gửi lệnh mới
        ])


class EarlyNotOpenPipelineTests(unittest.IsolatedAsyncioTestCase):
    """Bắn sớm (API chưa mở): 2 lệnh xem trả 1059 sau 0,5s, ticket-info đón đầu chậm 1,29s."""

    def catalog(self):
        catalog = PeakCatalog(early_ok=False)

        async def not_open(*a):
            catalog.calls.append("booking-time")
            await asyncio.sleep(0.5)
            raise ApiError(400, 1059, "chưa mở")
        catalog.wanted_frames = not_open
        return catalog

    async def test_views_1059_does_not_wait_for_early_ticket(self):
        catalog = self.catalog()
        t0 = asyncio.get_running_loop().time()
        result = await make_resolve_book_attempt(catalog, GateBooking(catalog, t0), TONKIN_18_16)(1)
        self.assertEqual((result.code, result.retry_after), (1059, 0.3))
        # về khi 2 lệnh xem lỗi xong (places 1,17s), không chờ ticket-info đón đầu (T+1,49s)
        self.assertLess(asyncio.get_running_loop().time() - t0, 1.4)

    async def test_pipelined_book_1059_retries_fast_and_stops_pipelining(self):
        catalog = self.catalog()
        logs = []
        t0 = asyncio.get_running_loop().time()
        attempt = make_resolve_book_attempt(catalog, GateBooking(catalog, t0, codes=[1059]), TONKIN_18_16,
                                            log=logs.append)
        result = await attempt(1)
        self.assertEqual((result.code, result.retry_after), (1059, 0.3))
        self.assertLess(asyncio.get_running_loop().time() - t0, 0.8)
        catalog.wanted_frames = FallbackCatalog.wanted_frames.__get__(catalog)   # API đã mở
        catalog.ticket_latency = [0.3]
        catalog.early_ok = True
        self.assertTrue((await attempt(2)).success)
        self.assertEqual(sum("↳ book nối đuôi" in m for m in logs), 1)    # chỉ phát bắn sớm


class MultiAreaCatalog:
    """Catalog giả nhiều khu, như server: gate ticket-info nhớ theo KHUNG GIỜ (api_notes 4k)."""

    def __init__(self, views_delay: float = 0.0):
        self.calls: list[str] = []
        self.views_delay = views_delay     # server xử lý ngay, phản hồi về mình sau views_delay
        self.viewed: set = set()

    async def wanted_frames(self, *a):
        self.calls.append("booking-time")
        self.viewed.add("booking-time")
        await asyncio.sleep(self.views_delay)
        return [slot_frame_guess("2030-01-02", "18:00")]

    async def classify_ids_for(self, *a):
        raise AssertionError("khu đã biết -> không gọi classifies")

    async def frame_options(self, utility_id, date, frame, classify_id, codes):
        self.calls.append(f"places {classify_id}")
        self.viewed.add(frame.time_constraint_id)
        await asyncio.sleep(self.views_delay)
        return [BookingOption(1000, 829, frame.time_constraint_id, 78, "18:00 · VHSMC_CL06",
                              place_utility_id=652)] if classify_id == 131 else []

    async def ticket_info(self, bdate, place_utility_id, tc):
        self.calls.append(f"ticket-info {place_utility_id}")
        if not {"booking-time", tc} <= self.viewed:
            raise ApiError(400, 1321, "thao tác bất thường")


class TakenCourts:
    def __init__(self, calls, taken):
        self.calls, self.taken = calls, taken

    async def book(self, opt):
        code = opt.label.split(" · ")[-1]
        self.calls.append(f"book {code}")
        if code in self.taken:
            return AttemptResult(False, "hết chỗ (code=930)", retryable=True, code=930)
        return AttemptResult(True, "ok", transaction_id=1)


TONKIN_S1_18 = Target(utility_id=78, date="2030-01-02", want_hours=["18:00"], area_names=["Tonkin", "S1"])


class SameFrameJumpTests(unittest.IsolatedAsyncioTestCase):
    async def test_early_sold_out_jumps_to_other_area_without_waiting_for_views(self):
        catalog = MultiAreaCatalog(views_delay=5.0)     # lúc nghẽn: 2 lệnh xem về rất chậm
        t0 = asyncio.get_running_loop().time()
        attempt = make_resolve_book_attempt(catalog, TakenCourts(catalog.calls, {"VHSMC_CL06"}), TONKIN_S1_18)
        result = await attempt(1)
        self.assertTrue(result.success)
        self.assertEqual(catalog.calls, [
            "booking-time", "places 131", "ticket-info 652", "book VHSMC_CL06",
            "ticket-info 648", "book VHSMC_CL10",              # S1 cùng khung: không xem places 129
        ])
        self.assertLess(asyncio.get_running_loop().time() - t0, 1.0)

    async def test_viewed_frame_skips_places_for_next_area(self):
        catalog = MultiAreaCatalog()                    # vắng: 2 lệnh xem về trước mốc đón đầu
        attempt = make_resolve_book_attempt(
            catalog, TakenCourts(catalog.calls, {"VHSMC_CL06", "VHSMC_CL10"}), TONKIN_S1_18)
        result = await attempt(1)
        self.assertTrue(result.success)
        self.assertEqual(catalog.calls, [
            "booking-time", "places 131", "ticket-info 652", "book VHSMC_CL06",
            "ticket-info 648", "book VHSMC_CL10", "ticket-info 649", "book VHSMC_CL09",
        ])

    async def test_early_sold_out_after_views_back_uses_views_not_blind_list(self):
        # 14:44 ngày 2/12: places vừa báo S1 kín thì book đón đầu CL10 về 930 -> phải theo kết quả
        # xem (Tonkin), không nhảy mù CL09 (S1, đã kín) làm cháy lượt book.
        catalog = MultiAreaCatalog(views_delay=0.35)
        calls = catalog.calls

        class SlowTaken(TakenCourts):
            async def book(self, opt):
                result = await super().book(opt)
                await asyncio.sleep(0.3)        # book đón đầu (gửi T+0,2) về T+0,5, sau 2 lệnh xem
                return result

        target = Target(utility_id=78, date="2030-01-02", want_hours=["18:00"], area_names=["S1", "Tonkin"])
        result = await make_resolve_book_attempt(
            catalog, SlowTaken(calls, {"VHSMC_CL10", "VHSMC_CL09"}), target)(1)
        self.assertTrue(result.success)
        self.assertEqual(calls, [
            "booking-time", "places 129", "ticket-info 648", "book VHSMC_CL10",
            "ticket-info 652", "book VHSMC_CL06",
        ])

    async def test_book_budget_still_caps_blind_tries(self):
        catalog = MultiAreaCatalog()
        taken = {"VHSMC_CL06", "VHSMC_CL10", "VHSMC_CL09"}
        result = await make_resolve_book_attempt(catalog, TakenCourts(catalog.calls, taken), TONKIN_S1_18)(1)
        self.assertFalse(result.success)
        self.assertFalse(result.retryable)
        self.assertEqual(sum(c.startswith("book ") for c in catalog.calls), 3)
        self.assertNotIn("places 129", catalog.calls)


class BookingTests(unittest.IsolatedAsyncioTestCase):
    async def test_post_contains_correct_checksum_and_recognizes_success(self):
        def respond(request):
            self.assertEqual(request.url.path, "/api/vhr/utility/v0/customer-utility/booking")
            body = json.loads(request.content)
            self.assertEqual(body["cs"], booking_checksum(body["bookingRequests"]))
            self.assertEqual(request.headers["x-vinhome-token"], "test-token")
            return httpx.Response(200, json={"data": {"transactionId": 123}})

        async with httpx.AsyncClient(
            base_url="https://example.test/api/vhr", transport=httpx.MockTransport(respond),
        ) as client:
            auth = Auth(client, "", "")
            auth.token = Token("test-token")
            result = await Booking(client, auth).book(BookingOption(1783565451641, 829, 589, 78, "test"))
            self.assertTrue(result.success)

    async def test_abnormal_request_does_not_retry(self):
        async with httpx.AsyncClient() as client:
            booking = Booking(client, Auth(client, "", ""))
            result = booking._classify(
                httpx.Response(400, json={"code": 1321, "message": "blocked"}),
                BookingOption(0, 829, 589, 78, "test"),
            )
            self.assertFalse(result.retryable)

    async def test_quota_during_resolve_stops_without_post(self):
        class Catalog:
            async def wanted_frames(self, *args):
                raise ApiError(400, 1102, "quota")

        attempt = make_resolve_book_attempt(Catalog(), None, Target())
        result = await attempt(1)
        self.assertFalse(result.retryable)

    async def test_lost_post_response_does_not_retry(self):
        def respond(request):
            raise httpx.ReadTimeout("lost response", request=request)

        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(respond),
        ) as client:
            auth = Auth(client, "", "")
            auth.token = Token("test-token")
            result = await Booking(client, auth).book(BookingOption(0, 826, 587, 78, "test"))
            self.assertFalse(result.success)
            self.assertFalse(result.retryable)

    async def test_cloudflare_challenge_is_a_hard_stop(self):
        async with httpx.AsyncClient() as client:
            result = Booking(client, Auth(client, "", ""))._classify(
                httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="<html>challenge</html>"),
                BookingOption(0, 826, 587, 78, "test"),
            )
            self.assertFalse(result.retryable)
            self.assertIn("Cloudflare", result.message)

    async def test_funnel_runs_before_post(self):
        """Phễu ticket-info + total-point PHẢI chạy trước POST booking (fix 1321)."""
        calls: list[str] = []

        class Catalog(OneCourtCatalog):
            options = [BookingOption(1000, 829, 586, 78, "08:00 · CL06", place_utility_id=649)]
            async def ticket_info(self, bdate, place_utility_id, tc):
                calls.append("ticket_info")
            async def total_point(self):
                calls.append("total_point")

        class Bk:
            async def book(self, opt):
                calls.append("book")
                return AttemptResult(True, "ok", transaction_id=123)

        attempt = make_resolve_book_attempt(
            Catalog(), Bk(), Target(utility_id=78, want_hours=["08:00"], area_names=["Tonkin"]))
        result = await attempt(1)
        self.assertTrue(result.success)
        # phễu = ticket-info, gọi TRƯỚC book (total-point đã bỏ vì server không bắt buộc).
        self.assertEqual(calls, ["ticket_info", "book"])

    async def test_funnel_skips_ticket_info_without_place_utility_id(self):
        """Thiếu place_utility_id: bỏ ticket-info, đi thẳng book (không chặn)."""
        calls: list[str] = []

        class Catalog(OneCourtCatalog):
            options = [BookingOption(1000, 829, 586, 78, "08:00 · CL06")]  # place_utility_id=0
            async def ticket_info(self, *a):
                calls.append("ticket_info")
            async def total_point(self):
                calls.append("total_point")

        class Bk:
            async def book(self, opt):
                calls.append("book")
                return AttemptResult(True, "ok", transaction_id=1)

        attempt = make_resolve_book_attempt(Catalog(), Bk(), Target(utility_id=78, want_hours=["08:00"]))
        await attempt(1)
        self.assertEqual(calls, ["book"])  # ticket_info bị bỏ (thiếu placeUtilityId); total-point không còn gọi

    async def test_cancel_posts_id_and_detects_success(self):
        """Hủy = POST cancel-booking-with-otp {"id": bookingId}; success khi code=200."""
        seen = {}

        def respond(request):
            if request.url.path.endswith("cancel-booking-with-otp"):
                seen["body"] = request.content.decode()
                return httpx.Response(200, json={"message": "Huỷ tiện ích thành công",
                                                 "code": "200", "data": "2467897"})
            return httpx.Response(200, json={"data": {}})  # GET chi tiết

        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(respond)) as client:
            auth = Auth(client, "", ""); auth.token = Token("t")
            res = await Booking(client, auth).cancel(2467897)
        self.assertTrue(res.success)
        self.assertEqual(json.loads(seen["body"]), {"id": 2467897})

if __name__ == "__main__":
    unittest.main()
