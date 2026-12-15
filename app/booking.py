"""Gửi request đặt sân + tạo hàm `attempt` cho sniper.

Endpoint & body xác nhận qua mitmproxy — xem docs/api_notes.md mục 3.
Field `cs` tính đúng theo UtilityRepository.cs trong APK 1.6.0.
"""
from __future__ import annotations

import asyncio
import time

import httpx

from .auth import Auth
from .catalog import (
    ApiError, BookingOption, Catalog, KNOWN_CLASSIFY_IDS, KNOWN_PLACE_IDS, KNOWN_PLACE_UTILITY_IDS,
    QUOTA_EXCEEDED_CODE, TimeFrame, booking_date_ms, court_rank, is_hard_api_error, slot_frame_guess,
)
from .config import Target
from .checksum import booking_checksum
from .booking_tokens import BookingTokenError, BookingTokenProvider
from .sniper import AttemptResult

# Mã lỗi nghiệp vụ mà retry KHÔNG bao giờ giúp được — phải dừng phiên ngay để không phí
# ngân sách rate-limit (docs/api_notes.md):
#   1102 = căn hộ đã hết hạn mức 1 sân/ngày (lỗi cấp tài khoản, thử lại vô nghĩa).
ABNORMAL_CODE = 1321   # "thao tác bất thường" — book khi server chưa xử lý xong phễu
HARD_STOP_CODES = {QUOTA_EXCEEDED_CODE, ABNORMAL_CODE}
SOLD_OUT_CODE = 930    # "Tiện ích đã hết chỗ" — sân này đã có người lấy, thử sân khác
NOT_OPEN_CODE = 1059   # API chưa mở (bắn sớm vài chục ms) — thử lại ngay
# Rate-limit thật: 3 request / endpoint / 60s, bộ đếm riêng từng path (docs/api_notes.md 4c).
ENDPOINT_LIMIT = 3
# ticket-info: 5 lần trong ~60s không bị chặn (đo 2026-10-29, api_notes 4i) — cần dư cho các
# lần "đón đầu" bị 1321 trước khi phễu thường chạy.
TICKET_INFO_LIMIT = 5
# ticket-info "đón đầu": gửi theo các mốc này (giây kể từ lúc gửi booking-time + places), KHÔNG
# chờ chúng về, cho tới khi được 200 hoặc 2 lệnh xem đã về. Server chỉ cần đã XỬ LÝ xong 2 lệnh
# xem: gửi sau 250/400ms -> 200, đặt được; gửi cùng lúc -> 1321 nhưng không làm hỏng phiên
# (đo thật 2026-10-29, api_notes 4i). Lúc cao điểm 2 lệnh xem mất ~6,5s nên rải nhiều mốc.
EARLY_TICKET_SCHEDULE = (0.2, 2.0, 4.0)
# Book "nối đuôi": gửi book sau ticket-info chừng này giây, KHÔNG chờ ticket-info về (owner yêu cầu
# 2026-12-02). Đo thật lúc vắng (docs/decisions.md A16a/A16b, M1): ticket-info gửi SAU khi 2 lệnh xem
# đã về -> book qua 3/3; ticket-info đón đầu gửi khi 2 lệnh xem còn bay -> book 1321. Khớp cả 7 lần
# thử: book qua <=> phản hồi book về SAU phản hồi ticket-info. Lúc 08:30 nhiều khả năng 1321 -> mất 1
# lượt book; vì 1321 về trước ticket-info nên book lại lúc ticket-info về, không chậm hơn cách cũ.
BOOK_PIPELINE_DELAY = 0.1


class Booking:
    def __init__(self, client: httpx.AsyncClient, auth: Auth,
                 token_provider: BookingTokenProvider | None = None):
        self.client = client
        self.auth = auth
        self.token_provider = token_provider

    async def book(self, opt: BookingOption) -> AttemptResult:
        """Gửi 1 request đặt cho 1 lựa chọn cụ thể."""
        body = {
            "bookingRequests": [{
                "bookingDate": opt.booking_date_ms,
                "placeId": opt.place_id,
                "timeConstraintId": opt.time_constraint_id,
                "utilityId": opt.utility_id,
                "residentTicket": 1,
                "residentChildTicket": None,
                "guestTicket": None,
                "guestChildTicket": None,
            }],
            "paymentMethod": None,
            "vinClubPoint": None,
            "deviceType": "ANDROID",
        }
        body["cs"] = booking_checksum(body["bookingRequests"])
        headers = self.auth.auth_headers()
        if self.token_provider is not None:
            try:
                headers.update(await self.token_provider.get_headers())
            except BookingTokenError as exc:
                return AttemptResult(False, f"{opt.label}: {exc}", retryable=False)
        try:
            resp = await self.client.post(
                "/utility/v0/customer-utility/booking",
                headers=headers, json=body,
            )
        except httpx.RequestError:
            return AttemptResult(
                False, f"{opt.label}: mất kết nối khi đặt; chưa rõ kết quả, kiểm tra vé trong app trước khi thử lại",
                retryable=False, unknown=True,
            )
        return self._classify(resp, opt)

    def _classify(self, resp: httpx.Response, opt: BookingOption) -> AttemptResult:
        if resp.headers.get("cf-mitigated") == "challenge":
            return AttemptResult(False, f"{opt.label}: Cloudflare yêu cầu xác minh (HTTP {resp.status_code})", retryable=False)
        if resp.status_code in {403, 429}:
            return AttemptResult(False, f"{opt.label}: máy chủ chặn yêu cầu (HTTP {resp.status_code}), dừng phiên", retryable=False)
        try:
            j = resp.json()
        except Exception:
            return AttemptResult(False, f"{opt.label}: HTTP {resp.status_code} (không parse được)", retryable=True,
                                 unknown=True)

        # Thành công: có data.transactionId
        data = j.get("data")
        if resp.status_code == 200 and isinstance(data, dict) and data.get("transactionId"):
            return AttemptResult(
                True, f"ĐẶT ĐƯỢC {opt.label} · transactionId={data['transactionId']}",
                transaction_id=data["transactionId"],
            )

        code = j.get("code")
        if isinstance(code, str) and code.isdigit():
            code = int(code)
        msg = j.get("message") or ""
        # 401/token lỗi -> không retry được cho tới khi login lại
        if resp.status_code == 401:
            return AttemptResult(False, f"{opt.label}: token hết hạn (401)", retryable=False, code=401)
        # Lỗi cấp tài khoản (hết quota 1 sân/ngày...) -> retry vô nghĩa, dừng ngay để khỏi
        # đốt ngân sách rate-limit.
        if code in HARD_STOP_CODES:
            return AttemptResult(False, f"{opt.label}: {msg} (code={code}) — dừng, không thử lại", retryable=False, code=code)
        # Còn lại (slot bị chiếm / hết chỗ / lỗi input) -> thử lựa chọn khác
        return AttemptResult(False, f"{opt.label}: {msg} (code={code})", retryable=True, code=code)

    async def cancel(self, booking_id: int) -> AttemptResult:
        """Hủy 1 sân ĐÃ ĐẶT (theo bookingId, KHÔNG phải transactionId).

        Bắt chước app: GET chi tiết rồi POST hủy với body `{"id": bookingId}`. Endpoint tên
        `cancel-booking-with-otp` nhưng sân miễn phí (0đ) KHÔNG cần OTP — xác nhận 2026-10-27
        bằng capture app thật: body `{"id": <bookingId>}` -> `{"code":"200","message":"Huỷ
        tiện ích thành công"}`. Xem docs/api_notes.md."""
        h = self.auth.auth_headers()
        try:
            # app xem chi tiết trước khi hủy (giữ cho giống luồng thật)
            await self.client.get(f"/utility/v0/customer-utility/{booking_id}", headers=h)
            resp = await self.client.post(
                "/utility/v0/customer-utility/cancel-booking-with-otp",
                headers=h, json={"id": booking_id},
            )
        except httpx.RequestError:
            return AttemptResult(False, f"mất kết nối khi hủy #{booking_id}", retryable=False)
        try:
            j = resp.json()
        except Exception:
            return AttemptResult(False, f"hủy #{booking_id}: HTTP {resp.status_code} (không parse được)", retryable=False)
        msg = j.get("message") or ""
        if resp.status_code == 200 and (str(j.get("code")) == "200" or "thành công" in msg.lower()):
            return AttemptResult(True, msg or f"Đã hủy #{booking_id}", transaction_id=booking_id)
        return AttemptResult(
            False, f"hủy #{booking_id} lỗi: {msg} (code={j.get('code')}, HTTP {resp.status_code})",
            retryable=False,
        )


def make_attempt(booking: "Booking", options: list[BookingOption]):
    """Tạo hàm attempt cho sniper (options đã resolve sẵn): duyệt theo thứ tự ưu tiên."""

    async def attempt(_i: int) -> AttemptResult:
        last = AttemptResult(False, "không có lựa chọn nào để thử", retryable=True)
        for opt in options:
            last = await booking.book(opt)
            if last.success or not last.retryable:
                return last
        return last

    return attempt


def make_resolve_book_attempt(
    catalog: "Catalog", booking: "Booking", target: "Target", log=None, book_budget: int = 3,
    pipeline: bool = True,
):
    """Attempt cho API mở theo giờ (8:30): xem sân rồi đặt, theo đúng phễu của app.

    TỐC ĐỘ (quan trọng lúc 08:30 cao điểm): mỗi round-trip có thể mất vài giây khi máy chủ
    nghẽn, nên KHÔNG BAO GIỜ gọi lại một bước đã có kết quả:

    - `booking-time` gọi ĐÚNG 1 lần mỗi phiên; kết quả (mọi khung giờ) giữ lại cho các sân
      dự phòng. Chỉ gọi lại khi lần trước lỗi (vd 1059 do bắn sớm vài chục ms).
    - Nhóm đầu (giờ #1 × khu đầu, cả hai có ID cố định): `places` gọi SONG SONG với
      `booking-time` (ticket-info chỉ cần cả hai đã xong, thứ tự giữa chúng không quan trọng —
      đặt thật thành công 2026-10-29, api_notes 4h). booking-time về mà khung giờ/ID lệch
      dự đoán -> bỏ kết quả places đó, đi tuần tự như thường.
    - ticket-info "đón đầu" cho sân đầu của nhóm đầu (ID cố định), theo EARLY_TICKET_SCHEDULE,
      chồng lên thời gian chờ 2 lệnh xem; 200 -> book ngay. Bị 1321 hết các mốc -> đi phễu
      thường. 2 lệnh xem về trước -> phễu thường ngay, nhưng sân trống trùng sân đoán thì chờ
      lệnh đón đầu đang bay chứ không gửi lệnh mới (lúc nghẽn lệnh mới xếp hàng thêm 1,4–3,3s).
    - Duyệt lần lượt nhóm (giờ × khu) theo ưu tiên; mỗi nhóm = 1 lệnh `places`
      (classifies bỏ qua khi khu có trong KNOWN_CLASSIFY_IDS). Có mã sân ưu tiên thì bỏ luôn
      khu không có sân nào khớp, khỏi tốn lệnh places.
    - Khung giờ đã "xem" (places thành công hoặc ticket-info 200) -> các khu còn lại của khung
      đó KHÔNG xem places nữa: dựng sân từ ID cố định rồi ticket-info -> book luôn. Gate của
      server nhớ theo khung giờ, không theo khu (api_notes 4k). Đánh đổi: không biết trước sân
      nào còn trống, sân đã kín tốn 1 lượt book (930).
    - Mỗi sân: `ticket-info` (phễu bắt buộc) rồi `book` "nối đuôi" sau BOOK_PIPELINE_DELAY, không
      chờ ticket-info về (`pipeline=True`; chỉ qua khi server xong ticket-info trước — xem
      BOOK_PIPELINE_DELAY). Book nối đuôi bị 1321 -> tắt nối đuôi cả phiên, chờ ticket-info 200
      rồi book lại (mất 1 lượt book). ticket-info lỗi -> không book. Bị 930 "hết chỗ" -> bỏ HẲN sân đó, sang sân/nhóm
      kế ngay trong cùng phát (2026-10-29: phát 2 xem lại đúng sân đã mất, phí ~3s).
    - Đếm riêng từng endpoint, không vượt giới hạn/60s (`book` theo `book_budget`).
    - POST đặt mà kết quả không rõ (5xx/không đọc được) rồi phát sau gặp 1102 (hết hạn mức) ->
      báo "có thể đã đặt được", không báo thua.
    - `log`: callback (msg) -> None ghi timing từng bước để chẩn đoán độ trễ.
    """
    limits = {"booking-time": ENDPOINT_LIMIT, "classifies": ENDPOINT_LIMIT, "places": ENDPOINT_LIMIT,
              "ticket-info": TICKET_INFO_LIMIT, "book": book_budget}
    area_lc = [a.lower() for a in (target.area_names or [])]
    known_areas = bool(area_lc) and all(a in KNOWN_CLASSIFY_IDS for a in area_lc)
    if target.court_codes and known_areas:
        # Khu không có sân nào khớp mã sân ưu tiên -> khỏi xem (mỗi lệnh places ~vài giây lúc 08:30).
        area_lc = [a for a in area_lc
                   if any(court_rank(code, target.court_codes) is not None for _, code in KNOWN_PLACE_IDS[a])] \
            or area_lc
    state: dict = {
        "frames": None,    # khung giờ từ booking-time, giữ suốt phiên
        "groups": [],      # (khung giờ, classifyId | None) chưa xem places, theo thứ tự ưu tiên
        "options": [],     # sân còn trống của nhóm đang thử; sân đầu = sân sắp đặt
        "calls": dict.fromkeys(limits, 0),
        "views": None,     # task booking-time ∥ places đang chạy nền trong lúc ticket-info đón đầu
        "early_tried": False,
        "early_ticket": None,  # ((placeId, timeConstraintId), task) ticket-info đón đầu còn đang bay
        "pipeline": pipeline,  # book nối đuôi ticket-info; tắt sau lần đầu server trả 1321 cho kiểu này
        "t0": None,        # lúc gọi attempt đầu tiên (≈ T-0) — log mốc T+ms cho từng bước
        "tried": set(),    # (placeId, timeConstraintId) đã bị 930 — không thử lại
        "viewed": set(),   # timeConstraintId server đã ghi nhận "đã xem" (gate ticket-info qua được)
        "covered": set(),  # (timeConstraintId, classifyId) đã dựng sân từ ID cố định, khỏi xem places
        "unsure": False,   # đã có 1 POST đặt không rõ kết quả
    }

    area_by_classify = {KNOWN_CLASSIFY_IDS[a]: a for a in area_lc} if known_areas else {}

    class _OutOfBudget(Exception):
        pass

    def _log(msg: str) -> None:
        if log:
            t = f"  (T+{(time.perf_counter() - state['t0']) * 1000:.0f}ms)" if state["t0"] else ""
            log(msg + t)

    def _spend(endpoint: str) -> None:
        if state["calls"][endpoint] >= limits[endpoint]:
            raise _OutOfBudget(endpoint)
        state["calls"][endpoint] += 1

    def _blind_options(fr: TimeFrame, areas: list[str]) -> list[BookingOption]:
        """Sân của `areas` trong khung `fr` dựng từ ID cố định, bỏ sân đã 930. Đánh dấu các
        khu này đã xử lý để khỏi gọi places cho chúng nữa."""
        out = []
        for a in areas:
            courts = list(KNOWN_PLACE_IDS.get(a, []))
            if not courts or any(code not in KNOWN_PLACE_UTILITY_IDS for _, code in courts):
                continue        # thiếu ID -> để places xem như thường
            if target.court_codes:
                courts = [pc for pc in courts if court_rank(pc[1], target.court_codes) is not None]
                courts.sort(key=lambda pc: court_rank(pc[1], target.court_codes))
            state["covered"].add((fr.time_constraint_id, KNOWN_CLASSIFY_IDS[a]))
            out += [BookingOption(booking_date_ms(target.date), place_id, fr.time_constraint_id,
                                  target.utility_id, f"{fr.label} · {code}",
                                  place_utility_id=KNOWN_PLACE_UTILITY_IDS[code])
                    for place_id, code in courts if (place_id, fr.time_constraint_id) not in state["tried"]]
        return out

    async def _next_group_options() -> list[BookingOption] | None:
        """Sân trống của nhóm (giờ × khu) kế tiếp theo ưu tiên. None = đã hết nhóm để thử."""
        if state["frames"] is None:
            # Nhóm đầu đoán trước được (giờ #1 + mọi khu đều có ID cố định) -> places song song.
            guess = slot_frame_guess(target.date, target.want_hours[0]) \
                if known_areas and target.date and target.want_hours else None
            parallel = guess is not None
            _spend("booking-time")
            if parallel:
                _spend("places")
            t0 = time.perf_counter()
            frames_call = catalog.wanted_frames(target.utility_id, target.date, target.want_hours or None)
            if parallel:
                frames, early = await asyncio.gather(
                    frames_call,
                    catalog.frame_options(target.utility_id, target.date, guess,
                                          KNOWN_CLASSIFY_IDS[area_lc[0]], target.court_codes or None),
                    return_exceptions=True,
                )
                if isinstance(frames, BaseException):
                    raise frames
            else:
                frames, early = await frames_call, None
            state["frames"] = frames
            state["groups"] = [(fr, None) for fr in frames]
            _log(f"    ↳ booking-time{' ∥ places' if parallel else ''} {(time.perf_counter()-t0)*1000:.0f}ms: "
                 f"{len(frames)} khung giờ còn chỗ")
            if parallel:
                first = frames[0] if frames else None
                matched = first is not None and (first.time_constraint_id, first.from_time) == \
                    (guess.time_constraint_id, guess.from_time)
                if isinstance(early, BaseException):
                    _log(f"    ↳ places song song lỗi: {early!r} — xem lại tuần tự")
                elif not matched:
                    _log("    ↳ khung #1 đã đầy hoặc ID lệch dự đoán — bỏ kết quả places song song")
                else:
                    # Nhóm (khung #1, khu đầu) đã xem xong: bỏ khỏi hàng chờ, các khu còn lại giữ nguyên.
                    state["viewed"].add(first.time_constraint_id)
                    state["groups"][0:1] = [(first, KNOWN_CLASSIFY_IDS[a]) for a in area_lc[1:]]
                    _log(f"    ↳ places {first.label} (song song): {len(early)} sân trống thật"
                         f"{' · ' + ', '.join(o.label for o in early) if early else ''}")
                    if early:
                        return early
        while state["groups"]:
            fr, classify_id = state["groups"][0]
            try:
                if classify_id is None:
                    if known_areas:
                        ids = [KNOWN_CLASSIFY_IDS[a] for a in area_lc]
                    else:
                        _spend("classifies")
                        ids = await catalog.classify_ids_for(target.utility_id, fr, target.area_names or None)
                    state["groups"][0:1] = [(fr, i) for i in ids]
                    continue
                if (fr.time_constraint_id, classify_id) in state["covered"]:
                    state["groups"].pop(0)      # đã thử bằng ID cố định
                    continue
                area = area_by_classify.get(classify_id)
                if area and fr.time_constraint_id in state["viewed"]:
                    state["groups"].pop(0)
                    opts = _blind_options(fr, [area])
                    _log(f"    ↳ {fr.label} khu {area}: khung đã xem -> thử thẳng "
                         f"{', '.join(o.label for o in opts) or 'không còn sân'} (bỏ places)")
                    if opts:
                        return opts
                    continue
                _spend("places")
                t0 = time.perf_counter()
                opts = await catalog.frame_options(target.utility_id, target.date, fr, classify_id,
                                                   target.court_codes or None)
            except ApiError as e:
                if is_hard_api_error(e):
                    raise          # giữ nhóm lại: lỗi cấp phiên, phát sau thử lại từ đây
                state["groups"].pop(0)
                _log(f"    ↳ bỏ qua {fr.label}: {e.message} (code={e.code})")
                continue
            state["groups"].pop(0)
            state["viewed"].add(fr.time_constraint_id)
            _log(f"    ↳ places {fr.label} {(time.perf_counter()-t0)*1000:.0f}ms: "
                 f"{len(opts)} sân trống thật{' · ' + ', '.join(o.label for o in opts) if opts else ''}")
            if opts:
                return opts
        return None

    async def _ticket_info(opt: BookingOption, label: str) -> bool:
        """ticket-info cho slot — call "bằng chứng đã xem slot" server bắt buộc trước book
        (thiếu -> 1321, api_notes 4·0). total-point app có gọi nhưng server không bắt buộc."""
        _spend("ticket-info")
        t0 = time.perf_counter()
        try:
            await catalog.ticket_info(opt.booking_date_ms, opt.place_utility_id, opt.time_constraint_id)
        except ApiError as e:
            _log(f"    ↳ ticket-info{label} {opt.label} {(time.perf_counter()-t0)*1000:.0f}ms: "
                 f"{e.message} (code={e.code})")
            if e.status == 401:
                raise
            return False
        _log(f"    ↳ ticket-info{label} {opt.label} {(time.perf_counter()-t0)*1000:.0f}ms")
        state["viewed"].add(opt.time_constraint_id)
        return True

    async def _pipelined(opt: BookingOption, ticket: asyncio.Task,
                         views: asyncio.Task | None = None) -> AttemptResult | None:
        """Book nối đuôi lệnh ticket-info `ticket` (đã gửi): sau BOOK_PIPELINE_DELAY nó chưa về
        thì gửi book luôn, không chờ. Book bị 1321 -> tắt nối đuôi cho cả phiên, chờ ticket-info:
        200 thì book lại ngay. None = ticket-info không qua (hoặc 2 lệnh xem `views` đã lỗi: khỏi
        book, phễu thường xử lý lỗi đó — vd 1059 bắn sớm thì thử lại sau 0,3s)."""
        def _drop(t: asyncio.Task) -> None:     # bỏ rơi task, không cảnh báo lỗi chưa đọc
            t.add_done_callback(lambda t: t.cancelled() or t.exception())

        def _failed(t: asyncio.Task | None) -> bool:
            return t is not None and t.done() and (t.cancelled() or t.exception() is not None)

        done, _ = await asyncio.wait({ticket}, timeout=BOOK_PIPELINE_DELAY)
        if done:
            return await _book(opt) if ticket.result() else None
        if _failed(views):
            _drop(ticket)
            return None
        last = await _book(opt, " nối đuôi")
        if last.code == NOT_OPEN_CODE:
            # Bắn sớm: book đã tốn 1 lượt -> phát sau không nối đuôi nữa, giữ lượt cho sân thật.
            state["pipeline"] = False
            _drop(ticket)
            raise ApiError(400, NOT_OPEN_CODE, "API chưa mở")    # -> attempt: thử lại sau 0,3s
        if last.code != ABNORMAL_CODE:
            if not ticket.done():
                _drop(ticket)
            return last
        state["pipeline"] = False
        _log("    ↳ book nối đuôi bị 1321 (server xét book trước khi xong ticket-info) -> tắt nối "
             "đuôi, chờ ticket-info rồi book lại")
        if views is not None and not views.done():
            await asyncio.wait({ticket, views}, return_when=asyncio.FIRST_COMPLETED)
        if not ticket.done() and _failed(views):
            # 2 lệnh xem lỗi trước khi ticket-info về (vd 1059) -> khỏi chờ ticket-info.
            _drop(ticket)
            return None
        return await _book(opt) if await ticket else None

    async def _ticket_and_book(opt: BookingOption) -> AttemptResult | None:
        """ticket-info rồi book cho `opt`. Lệnh đón đầu cho ĐÚNG sân này còn đang bay -> dùng nó,
        không gửi lệnh mới: lúc nghẽn lệnh gửi sau phải xếp hàng (30/10 lệnh đón đầu về 200 ở
        T+1,5s, lệnh gửi lại về ở T+4,8s — reviews/2026-12-02). None = ticket-info không qua."""
        pending, state["early_ticket"] = state["early_ticket"], None
        if pending is not None and pending[0] == (opt.place_id, opt.time_constraint_id):
            # (chỉ xảy ra khi đã tắt nối đuôi: lúc bật, lệnh đón đầu luôn đi kèm book)
            _log(f"    ↳ dùng ticket-info đón đầu đang bay cho {opt.label} (không gửi lệnh mới)")
            try:
                if await pending[1]:
                    return await _book(opt)
            except httpx.RequestError:
                pass
            # lệnh đón đầu lỗi / mất kết nối -> gửi lệnh mới như thường
        ticket = asyncio.create_task(_ticket_info(opt, ""))
        if state["pipeline"]:
            return await _pipelined(opt, ticket)
        return await _book(opt) if await ticket else None

    async def _book(opt: BookingOption, how: str = "") -> AttemptResult:
        _spend("book")
        t0 = time.perf_counter()
        last = await booking.book(opt)
        if last.code == QUOTA_EXCEEDED_CODE and state["unsure"]:
            last = AttemptResult(
                False, "HẾT HẠN MỨC ngay sau một lệnh đặt không rõ kết quả — RẤT CÓ THỂ ĐÃ ĐẶT ĐƯỢC "
                       "ở phát trước, kiểm tra vé trong app Vinhomes", retryable=False, code=last.code)
        elif not last.success and last.code is None and last.retryable:
            state["unsure"] = True      # 5xx/không đọc được: server có thể đã ghi nhận
        _log(f"    ↳ book{how} {opt.label} [{state['calls']['book']}/{book_budget}] "
             f"({(time.perf_counter()-t0)*1000:.0f}ms): {last.message}")
        return last

    def _early_option() -> BookingOption | None:
        """Sân đầu tiên của nhóm đầu, dựng hoàn toàn từ ID cố định (không cần places)."""
        guess = slot_frame_guess(target.date, target.want_hours[0]) \
            if known_areas and target.date and target.want_hours else None
        courts = list(KNOWN_PLACE_IDS.get(area_lc[0], [])) if guess else []
        if target.court_codes:
            courts = [pc for pc in courts if court_rank(pc[1], target.court_codes) is not None]
            courts.sort(key=lambda pc: court_rank(pc[1], target.court_codes))
        if not courts or courts[0][1] not in KNOWN_PLACE_UTILITY_IDS:
            return None
        place_id, code = courts[0]
        return BookingOption(booking_date_ms(target.date), place_id, guess.time_constraint_id,
                             target.utility_id, f"{guess.label} · {code}",
                             place_utility_id=KNOWN_PLACE_UTILITY_IDS[code])

    async def _early_book() -> AttemptResult | None:
        """booking-time ∥ places chạy nền; ticket-info đón đầu theo EARLY_TICKET_SCHEDULE rồi
        book ngay khi được 200. Trả kết quả book nếu xong việc, None = đi phễu thường."""
        state["early_tried"] = True
        opt = _early_option()
        if opt is None:
            return None
        views = asyncio.create_task(_next_group_options())
        views.add_done_callback(lambda t: t.cancelled() or t.exception())   # không cảnh báo lỗi bỏ rơi
        state["views"] = views
        start = time.perf_counter()
        for at in EARLY_TICKET_SCHEDULE:
            wait = at - (time.perf_counter() - start)
            if wait > 0:
                await asyncio.wait({views}, timeout=wait)
            if views.done() or state["calls"]["ticket-info"] >= limits["ticket-info"] - 1:
                return None     # 2 lệnh xem đã về -> phễu thường ngay; chừa 1 ticket-info cho nó
            ticket = asyncio.create_task(_ticket_info(opt, " đón đầu"))
            if state["pipeline"]:
                last = await _pipelined(opt, ticket, views)     # book đi cùng -> khỏi chờ 2 lệnh xem
                if last is None:
                    continue        # ticket-info đón đầu không qua -> mốc kế / phễu thường
            else:
                await asyncio.wait({ticket, views}, return_when=asyncio.FIRST_COMPLETED)
                if not ticket.done():
                    # 2 lệnh xem về trước -> phễu thường ngay, nhưng GIỮ lệnh đón đầu: sân trống
                    # trùng sân đoán thì phễu thường dùng nó thay vì gửi lệnh mới (_ticket_and_book).
                    ticket.add_done_callback(lambda t: t.cancelled() or t.exception())
                    state["early_ticket"] = ((opt.place_id, opt.time_constraint_id), ticket)
                    return None
                if not ticket.result():
                    continue
                last = await _book(opt)
            if last.code == SOLD_OUT_CODE:
                state["tried"].add((opt.place_id, opt.time_constraint_id))
                if views.done() and not views.cancelled() and views.exception() is None:
                    # 2 lệnh xem đã về: dùng kết quả thật, KHÔNG nhảy mù vào sân places vừa báo kín
                    # (14:44 ngày 2/12: nhảy mù CL09 đã kín, hết lượt book trước sân trống CL07).
                    _log("    ↳ sân này đã có người lấy -> dùng kết quả xem sân vừa về")
                    return None
                # ticket-info đón đầu đã gửi = server sắp ghi nhận khung này -> thử ngay các sân khác
                # cùng khung bằng ID cố định, không chờ 2 lệnh xem về (lúc nghẽn: vài giây).
                blind = _blind_options(slot_frame_guess(target.date, target.want_hours[0]), area_lc)
                if blind:
                    state["options"] = blind
                    _log(f"    ↳ sân này đã có người lấy -> thử ngay cùng khung: "
                         f"{', '.join(o.label for o in blind)}")
                else:
                    _log("    ↳ sân này đã có người lấy -> chờ kết quả xem sân để sang lựa chọn kế")
                return None
            return last
        return None

    async def attempt(_i: int) -> AttemptResult:
        if state["t0"] is None:
            state["t0"] = time.perf_counter()
        try:
            if state["frames"] is None and not state["early_tried"] and not state["options"]:
                early = await _early_book()
                if early is not None:
                    return early
            while True:
                if not state["options"]:
                    if state["views"] is not None:
                        task, state["views"] = state["views"], None
                        opts = await task
                    else:
                        opts = await _next_group_options()
                    if opts:
                        opts = [o for o in opts if (o.place_id, o.time_constraint_id) not in state["tried"]]
                        if not opts:
                            continue       # nhóm này chỉ còn sân đã mất -> nhóm kế
                    if opts is None:
                        return AttemptResult(
                            False, "hết sân trống khớp tiêu chí (đã thử mọi giờ/khu đã chọn)",
                            retryable=False,
                        )
                    state["options"] = opts
                opt = state["options"][0]
                if not opt.place_utility_id:
                    _log("    ↳ ⚠️ thiếu placeUtilityId — không gọi được ticket-info, RỦI RO 1321")
                    last = await _book(opt)
                else:
                    last = await _ticket_and_book(opt)
                    if last is None:
                        # ticket-info không qua -> không book (chắc chắn 1321) -> thử lại sau.
                        return AttemptResult(False, f"ticket-info {opt.label} chưa qua — thử lại",
                                             retryable=True, retry_after=0.3)
                if last.success or not last.retryable:
                    return last
                if last.code == SOLD_OUT_CODE:
                    state["tried"].add((opt.place_id, opt.time_constraint_id))
                    state["options"].pop(0)
                    _log("    ↳ sân này đã có người lấy -> sang lựa chọn kế, không xem lại sân vừa mất")
                    continue
                return last     # lỗi tạm: giữ sân này, sniper thử lại sau burst_interval
        except _OutOfBudget as exc:
            endpoint = exc.args[0]
            _log(f"    ↳ đã dùng hết {limits[endpoint]} lệnh {endpoint}/60s (rate-limit) — dừng.")
            return AttemptResult(
                False, f"hết ngân sách {endpoint} ({limits[endpoint]}/60s), dừng để né rate-limit",
                retryable=False,
            )
        except ApiError as e:
            if e.status == 401:
                return AttemptResult(False, "token bị hủy/hết hạn (401) — cần đăng nhập lại",
                                     retryable=False, code=401)
            if e.code == NOT_OPEN_CODE:
                state["views"] = None
                state["early_ticket"] = None
                state["early_tried"] = False    # phát sau (lúc API đã mở) vẫn được đón đầu
                return AttemptResult(False, "API chưa mở (code=1059), thử lại ngay", retryable=True,
                                     code=e.code, retry_after=0.3)
            return AttemptResult(
                False, f"resolve lỗi: {e.message} (code={e.code})",
                retryable=e.code not in HARD_STOP_CODES, code=e.code,
            )

    return attempt


async def late_retry(catalog: "Catalog", booking: "Booking", target: "Target",
                     log=None) -> tuple[AttemptResult, bool]:
    """Một đợt thử muộn (~60s sau phát T+0, docs/decisions.md #010): xem lại TỪ ĐẦU rồi đi phễu
    tuần tự booking-time -> places -> ticket-info 200 -> book. Không nối đuôi, không đón đầu, không
    nhớ sân đã 930 ở phát T+0. Đúng chuỗi đã đặt được 18:00 Tonkin lúc T+75s ngày 3/12 (L1).

    Mỗi khung: places mọi khu rồi ticket-info/book ngay trong khung đó, xong mới sang khung kế (H4:
    gate có thể chỉ nhớ khung xem gần nhất). Tôn trọng 3 lệnh/60s mỗi endpoint trong đợt.

    Trả (kết quả, còn_hy_vọng). còn_hy_vọng = places báo có sân trống mà đợt này không đặt được
    (930/1321/ticket-info lỗi) — chỉ khi đó mới đáng thử thêm một đợt."""
    def _log(msg: str) -> None:
        if log:
            log(msg)

    calls = {"booking-time": 0, "places": 0, "ticket-info": 0, "book": 0}
    limits = {"booking-time": ENDPOINT_LIMIT, "places": ENDPOINT_LIMIT,
              "ticket-info": TICKET_INFO_LIMIT, "book": ENDPOINT_LIMIT}

    def _can(endpoint: str) -> bool:
        if calls[endpoint] >= limits[endpoint]:
            _log(f"    ↳ đợt muộn: đã {limits[endpoint]} lệnh {endpoint} — dừng để né rate-limit")
            return False
        calls[endpoint] += 1
        return True

    def _api_stop(e: ApiError) -> AttemptResult | None:
        if e.status == 401:
            return AttemptResult(False, "token bị hủy/hết hạn (401) ở đợt thử muộn", retryable=False, code=401)
        if e.code == QUOTA_EXCEEDED_CODE:
            return AttemptResult(False, "hết hạn mức ngày này (1102) — RẤT CÓ THỂ ĐÃ ĐẶT ĐƯỢC, kiểm tra vé "
                                        "trong app Vinhomes", retryable=False, code=e.code)
        return None

    area_lc = [a.lower() for a in (target.area_names or [])]
    known_areas = bool(area_lc) and all(a in KNOWN_CLASSIFY_IDS for a in area_lc)
    if target.court_codes and known_areas:
        area_lc = [a for a in area_lc
                   if any(court_rank(code, target.court_codes) is not None for _, code in KNOWN_PLACE_IDS[a])] \
            or area_lc
    hope = False
    t0 = time.perf_counter()

    def _ms() -> str:
        return f"{(time.perf_counter() - t0) * 1000:.0f}ms"

    try:
        _can("booking-time")
        frames = await catalog.wanted_frames(target.utility_id, target.date, target.want_hours or None)
        _log(f"    ↳ đợt muộn · booking-time ({_ms()}): khung còn chỗ "
             f"{[f.label for f in frames] or 'không có'}")
        for fr in frames:
            if known_areas:
                ids = [KNOWN_CLASSIFY_IDS[a] for a in area_lc]
            else:
                ids = await catalog.classify_ids_for(target.utility_id, fr, target.area_names or None)
            ids = [i for i in ids if _can("places")]
            if not ids:
                break
            views = await asyncio.gather(*(catalog.frame_options(target.utility_id, target.date, fr, i,
                                                                 target.court_codes or None) for i in ids),
                                         return_exceptions=True)
            opts: list[BookingOption] = []
            for v in views:
                if isinstance(v, ApiError):
                    stop = _api_stop(v)
                    if stop:
                        return stop, False
                    _log(f"    ↳ đợt muộn · places {fr.label} lỗi: {v.message} (code={v.code})")
                elif isinstance(v, BaseException):
                    _log(f"    ↳ đợt muộn · places {fr.label} lỗi: {v!r}")
                else:
                    opts += v
            _log(f"    ↳ đợt muộn · places {fr.label} ({_ms()}): "
                 f"{', '.join(o.label for o in opts) if opts else 'không còn sân trống'}")
            for opt in opts:
                hope = True
                if not opt.place_utility_id or not _can("ticket-info"):
                    continue
                try:
                    await catalog.ticket_info(opt.booking_date_ms, opt.place_utility_id, opt.time_constraint_id)
                except ApiError as e:
                    stop = _api_stop(e)
                    if stop:
                        return stop, False
                    _log(f"    ↳ đợt muộn · ticket-info {opt.label} ({_ms()}): {e.message} (code={e.code})")
                    continue
                _log(f"    ↳ đợt muộn · ticket-info {opt.label} ({_ms()}): 200")
                if not _can("book"):
                    return AttemptResult(False, "đợt muộn: hết lượt book/60s", retryable=False), hope
                last = await booking.book(opt)
                _log(f"    ↳ đợt muộn · book {opt.label} ({_ms()}): {last.message}")
                if last.success or last.code in (401, QUOTA_EXCEEDED_CODE):
                    return last, False
        return AttemptResult(False, "đợt muộn: không đặt được (xem nhật ký)", retryable=False), hope
    except ApiError as e:
        stop = _api_stop(e)
        if stop:
            return stop, False
        _log(f"    ↳ đợt muộn lỗi: {e.message} (code={e.code})")
        return AttemptResult(False, f"đợt muộn lỗi: {e.message} (code={e.code})", retryable=False), hope
    except httpx.HTTPError as e:
        _log(f"    ↳ đợt muộn mất kết nối: {e!r}")
        return AttemptResult(False, f"đợt muộn mất kết nối: {e!r}", retryable=False), hope


# Một phát book duy nhất (docs/decisions.md #012, owner: "Chỉ một phát duy nhất").
RELEASE_ERRS_MAX = 10        # canh sân nhả: chừng này vòng lỗi liền -> dừng
RELEASE_LOG_EVERY = 20       # vòng không có gì đổi thì chừng này vòng mới ghi một dòng


async def watch_released(catalog: "Catalog", booking: "Booking", target: "Target", until_epoch: float,
                         period_s: float = 30.0, log=None, now=time.time, sleep=asyncio.sleep) -> AttemptResult:
    """Canh sân nhả sau phát 08:30 (docs/decisions.md #017, A31). Sân có người hủy còn hiện KÍN trong `places`
    chừng 2 phút nhưng book qua API thì được ngay -> mỗi `period_s` giây, với từng khung giờ đã chọn: xem
    mọi khu đã chọn, rồi từng sân theo thứ tự ưu tiên: ticket-info -> book MÙ, kể cả khi sân hiện KÍN.
    930 = chưa ai nhả. Mọi lệnh xem đi trước mọi ticket-info (xem làm mất quyền book, A23).

    Dừng: đặt được (giữ vé); 401 (phiên bị đá — nơi gọi quyết định đăng nhập lại); 1102; máy chủ chặn
    (403/429); `RELEASE_ERRS_MAX` vòng lỗi liền; hết giờ `until_epoch`. Chỉ chạy khi khu và khung giờ có ID cố định."""
    def _log(msg: str) -> None:
        if log:
            log(msg)

    areas = [a.lower() for a in (target.area_names or [])]
    frames = [(h, slot_frame_guess(target.date, h)) for h in (target.want_hours or [])]
    if not areas or any(a not in KNOWN_CLASSIFY_IDS for a in areas) or not frames or any(f is None for _, f in frames):
        return AttemptResult(False, "canh sân nhả: cần chọn khu và khung giờ đã biết ID", retryable=False)
    bdate = booking_date_ms(target.date)
    n = errs = 0
    last = None
    while now() < until_epoch:
        t0 = now()
        n += 1
        seen: dict[str, str] = {}
        out: dict[str, object] = {}
        try:
            for hour, fr in frames:
                courts = []
                for a in areas:
                    ps = await catalog.places(target.utility_id, KNOWN_CLASSIFY_IDS[a], fr.time_constraint_id,
                                              fr.from_time)
                    if target.court_codes:
                        ps = sorted((p for p in ps if court_rank(p.code, target.court_codes) is not None),
                                    key=lambda p: court_rank(p.code, target.court_codes))
                    for p in ps:
                        seen[f"{hour} {p.code[-4:]}"] = "KÍN" if p.is_full else "trống"
                    courts += ps
                for p in courts:
                    key = f"{hour} {p.code[-4:]}"
                    opt = BookingOption(booking_date_ms=bdate, place_id=p.place_id,
                                        time_constraint_id=fr.time_constraint_id, utility_id=target.utility_id,
                                        label=f"{fr.label} · {p.code or p.name}", place_utility_id=p.place_utility_id)
                    await catalog.ticket_info(bdate, p.place_utility_id, fr.time_constraint_id)
                    r = await booking.book(opt)
                    out[key] = "OK" if r.success else (r.code if r.code is not None else "?")
                    if r.success:
                        _log(f"🎉 Canh sân nhả vòng {n}: {r.message} (lúc xem sân hiện {seen.get(key)}) — GIỮ VÉ")
                        return r
                    if r.code in (401, QUOTA_EXCEEDED_CODE):
                        _log(f"🛑 Canh sân nhả vòng {n}: {r.message}")
                        return r
                    if r.code is None and not r.unknown:      # máy chủ chặn (403/429/Cloudflare)
                        _log(f"🛑 Canh sân nhả vòng {n}: {r.message}")
                        return AttemptResult(False, r.message, retryable=False)
                    if r.code != SOLD_OUT_CODE:
                        raise ApiError(200, r.code, r.message)   # 1321, mã lạ, không rõ kết quả: tính một vòng lỗi
            errs = 0
            cur = (tuple(sorted(seen.items())), tuple(sorted((k, str(v)) for k, v in out.items())))
            if cur != last or n % RELEASE_LOG_EVERY == 1:
                _log(f"   canh sân nhả vòng {n}: xem {seen} · book {out}")
                last = cur
        except ApiError as e:
            if e.status == 401:
                _log(f"🛑 Canh sân nhả vòng {n}: token bị hủy (401)")
                return AttemptResult(False, "token bị hủy/hết hạn (401) khi canh sân nhả", retryable=False, code=401)
            if e.code == QUOTA_EXCEEDED_CODE:
                _log(f"🛑 Canh sân nhả vòng {n}: hết hạn mức (1102)")
                return AttemptResult(False, "hết hạn mức ngày này (1102) — đã có vé, kiểm tra trong app Vinhomes",
                                     retryable=False, code=e.code)
            if e.status in (403, 429):
                _log(f"🛑 Canh sân nhả vòng {n}: máy chủ chặn (HTTP {e.status})")
                return AttemptResult(False, f"máy chủ chặn yêu cầu (HTTP {e.status}) khi canh sân nhả", retryable=False)
            errs += 1
            _log(f"   canh sân nhả vòng {n}: lỗi {e.message} (code={e.code}) · book {out}")
        except httpx.HTTPError as e:
            errs += 1
            _log(f"   canh sân nhả vòng {n}: mất kết nối {e!r}")
        if errs >= RELEASE_ERRS_MAX:
            return AttemptResult(False, f"canh sân nhả: lỗi {errs} vòng liền, dừng", retryable=False)
        await sleep(max(1.0, period_s - (now() - t0)))
    return AttemptResult(False, f"canh sân nhả: hết giờ sau {n} vòng, không có sân nào nhả", retryable=False)


SINGLE_TI_RETRY_S = 1.0     # ticket-info bị 1321 -> gửi lại sau chừng này giây (trong ngân sách 5/60s)
SINGLE_TI_GRACE_S = 5.0     # tới giờ book mà ticket-info sân trống còn đang bay -> chờ thêm tối đa
POLL_TIMEOUT_S = 3.0                # một lệnh xem theo dõi chờ tối đa
POLL_STOP_BEFORE_REFRESH_S = 3.5    # ngừng theo dõi trước lúc xem lại chừng này giây
# Bấm lại (#016, owner 14/12: "đồng ý, tool làm như tôi"): 930 mà sân còn trống -> xem -> ticket-info -> book.
SINGLE_RETRY_GAP_S = 1.0            # hai lệnh book cách nhau ít nhất chừng này giây
SINGLE_RETRY_TI_FAILS = 3           # ticket-info lỗi liên tiếp chừng này lần khi bấm lại -> dừng
SINGLE_RETRY_OTHER_WAIT_S = 5.0     # lệnh book bị mã lỗi lạ (vd giới hạn "60s") -> chờ rồi bấm lại
SINGLE_RETRY_OTHER_MAX = 3          # mã lỗi lạ liên tiếp chừng này lần -> dừng
SINGLE_BURST_CHECK_S = 5.0          # bấm dồn (#017), ngoài cửa sổ đầu: chừng này giây xem lại sân một lần
SINGLE_BURST_DRAIN_S = 3.0          # thôi bắn rồi vẫn chờ các lệnh book đang bay chừng này giây
SINGLE_BURST_ABNORMAL = 5           # chừng này lệnh 1321 liền (gửi SAU ticket-info gần nhất) -> ticket-info lại
SINGLE_BURST_REGATES = 3            # ticket-info lại chừng này lần mà vẫn 1321 -> dừng
SINGLE_FAST_MIN_CYCLE_S = 1.5       # vòng xem -> ticket-info nhanh hơn mức này thì khỏi book lại ngay (ngoài cửa sổ đầu)
RETRY_BOOK_CODES = (SOLD_OUT_CODE, ABNORMAL_CODE)


def make_single_shot_attempt(catalog: "Catalog", booking: "Booking", target: "Target", clock, log=None,
                             book_at_s: float = 13.0, refresh_at_s: float | None = None,
                             check_after_book: bool = False, watch_until_s: float = 0.0,
                             poll_before: bool = False, poll_interval_s: float = 1.0,
                             gate_deadline_s: float | None = None,
                             max_books: int = 1, retry_until_s: float = 0.0, fast_rebooks: int = 0,
                             fast_until_s: float = 0.0, burst_rate: float = 0.0):
    """Attempt cho `sniper.run`: đi phễu từ T+0, lệnh book đầu ở T+`book_at_s`; `max_books` = 1 thì
    chỉ gửi ĐÚNG 1 lệnh book (#012–#015), > 1 thì bấm lại như owner bấm tay (#016, xem cuối).

    Vì sao: lúc 08:30 mọi lệnh book của tool trong ~12s đầu đều 930, trong đó nhiều lần là 930 giả
    (sân vẫn trống, đặt được sau đó — A12, P-10h ngày 3/12). Owner chỉ muốn một phát, nên phát đó
    bắn sau cửa sổ giả.

    Luật phễu (đo thật 3/12): gate của book theo TỪNG sân (A13 bác), còn ≥90s (A20), và MẤT khi có
    lệnh xem (places) sau ticket-info (A23) -> ticket-info phải là lệnh cuối trước book. Ngân sách
    60s: places 3, ticket-info 5, booking-time 3.

    `clock()` = số giây kể từ T-0 theo giờ server.
    Không xem lại (`refresh_at_s` = None, #012):
      1. T+0: booking-time ∥ places mọi khu đã chọn; 1059 -> gửi lại phần thiếu.
      2. Mọi lệnh xem đã về: ticket-info cho từng sân trống (song song); lỗi -> gửi lại sau 1s.
    Có xem lại (#013, owner 4/12 chọn (b)):
      1. T+0: booking-time ∥ places khu ưu tiên #1 (khu đó kín hết -> xem khu kế), 1 ticket-info đón
         đầu sân trống đầu tiên (chỉ dùng nếu lệnh xem lại lỗi).
      2. T+`refresh_at_s`: xem lại khu của sân ưu tiên; kín -> xem khu kế (bỏ khu đã thấy kín); rồi
         ticket-info sân trống đầu tiên (gửi lại sau 1s nếu lỗi).
    Chung:
      3. T+`book_at_s`: book sân ưu tiên cao nhất vừa trống vừa đã qua ticket-info sau lệnh xem cuối.
         Không có -> không book. Sau lệnh book: dừng hẳn, kể cả 930/1321 (không thử lại).
      4. `check_after_book` (#013 (a)): còn ngân sách places thì xem lại khu của sân vừa book và ghi
         log sân trống/kín — 930 mà sân vẫn trống = 930 giả. Chỉ để đo, không đổi kết quả.
      5. Theo dõi (#014, chỉ đo — không thêm lệnh book): `poll_before` xem các khu KHÁC khu ưu tiên
         mỗi `poll_interval_s` giây từ sau bước 1 tới trước lúc xem lại 3,5s; `watch_until_s` > 0 thì
         sau lệnh book xem mọi khu tới T+`watch_until_s`. Cuối cùng log mốc từng sân chuyển KÍN =
         lúc server thật sự nhận lệnh book của người khác. Lỗi xem -> dừng theo dõi.
      Chờ ticket-info (#015): tới mốc book mà sân ưu tiên cao nhất còn trống chưa có ticket-info 200
      thì CHỜ đúng sân đó (không nhảy sang sân sau chỉ vì sân sau xong trước); sân đó hết lượt thì
      sang sân kế. Hạn chót T+`gate_deadline_s` (mặc định mốc book + 5s). `book_at_s=0` = book ngay
      khi có ticket-info 200.
      Bấm lại (#016, owner 14/12 "đồng ý, tool làm như tôi"; `max_books` > 1 và `retry_until_s` > 0):
      lệnh book bị 930/1321 -> xem lại theo thứ tự ưu tiên (bỏ khu đã thấy kín) -> ticket-info sân
      trống đầu tiên -> book lại, các lệnh book cách nhau ≥ SINGLE_RETRY_GAP_S. Dừng khi đặt được, mọi
      sân đã chọn KÍN, đủ `max_books` lệnh, quá T+`retry_until_s`, 401/1102, máy chủ chặn (403/429/
      Cloudflare), 2 lệnh book 1321 liền nhau, 3 lệnh book liền bị mã lỗi lạ, hoặc ticket-info lỗi 3
      lần liền. Lệnh book mất kết nối / thân lạ (chưa rõ kết quả) -> vẫn xem lại rồi bấm tiếp: sân còn
      trống nghĩa là lệnh đó không được nhận (A24), và hạn mức 1 vé/ngày chặn đặt trùng. Mã lỗi lạ ->
      chờ SINGLE_RETRY_OTHER_WAIT_S rồi bấm lại. Lệnh xem/ticket-info của phần bấm lại không tính vào
      ngân sách 3/5 lệnh của phát đầu (places không bị chặn — A4, đo cả 08:30).
      `fast_rebooks` = n > 0 (mặc định TẮT): sau một lệnh 930, book lại NGAY cùng sân tối đa n lần bằng
      quyền book đang có (A20: quyền không mất sau 930 — mới đo lúc vắng), không xem lại, rồi mới đi
      một vòng xem -> ticket-info -> book. `fast_until_s` > 0 (cần `fast_rebooks` > 0): trước mốc đó chỉ
      book lại ngay, không giới hạn số lần và không xem lại — đoạn nghẽn đầu phiên một vòng xem ->
      ticket-info mất 5–8s (5/12), đúng khoảng T+11…18 mà owner hay đặt được bằng tay; lệnh book đầu tiên
      sau mốc đi một vòng đủ rồi về nhịp thường. Ngoài cửa sổ đó chỉ book lại ngay khi vòng xem ->
      ticket-info vừa rồi mất hơn SINGLE_FAST_MIN_CYCLE_S (vòng nhanh thì đi vòng đủ: không thưa hơn mà
      lệnh nào cũng có ticket-info mới). Lệnh book lại ngay bị 1321 thì tắt hết cho tới cuối phiên.
      Bấm dồn (#017, `burst_rate` = lệnh book/giây > 0; thay cho hai kiểu trên): sau lệnh book đầu bị từ
      chối, bắn `burst_rate` lệnh book/giây vào CÙNG một sân bằng quyền book đang có, không chờ lệnh
      trước về (A30: gửi chồng không bị chặn, không 1321 — đo lúc vắng; cùng một sân nên không thể ra
      hai vé). Không xem lại trước T+`fast_until_s`; sau đó cứ SINGLE_BURST_CHECK_S giây ngừng bắn, xem
      lại theo thứ tự ưu tiên -> ticket-info sân trống đầu tiên -> bắn tiếp (lệnh xem làm mất quyền
      book — A23/A29). Dừng: đặt được, mọi sân đã chọn kín, đủ `max_books`, quá T+`retry_until_s`,
      401/1102, máy chủ chặn, mã lạ lặp lại, 1321 lặp lại sau khi đã ticket-info lại."""
    def _log(msg: str) -> None:
        if log:
            log(msg)

    limits = {"booking-time": ENDPOINT_LIMIT, "places": ENDPOINT_LIMIT, "ticket-info": TICKET_INFO_LIMIT, "book": 1}
    calls = {k: 0 for k in limits}
    hour = (target.want_hours or ["18:00"])[0]
    frame = slot_frame_guess(target.date, hour)
    areas = [a.lower() for a in (target.area_names or [])]
    courts: list[tuple[str, int, str]] = []          # (khu, placeId, mã sân) theo thứ tự ưu tiên
    for a in areas:
        for place_id, code in KNOWN_PLACE_IDS.get(a, []):
            if not target.court_codes or court_rank(code, target.court_codes) is not None:
                courts.append((a, place_id, code))
    if target.court_codes:
        courts.sort(key=lambda c: (court_rank(c[2], target.court_codes), areas.index(c[0])))
    area_order = list(dict.fromkeys(c[0] for c in courts))
    refresh = refresh_at_s is not None and 0 < refresh_at_s < book_at_s
    deadline_s = gate_deadline_s if gate_deadline_s is not None else book_at_s + SINGLE_TI_GRACE_S
    retry = max_books > 1 and retry_until_s > 0
    state = {"free": {}, "gate": {}, "viewed": set(), "booked": None}

    def _t() -> str:
        return f"T+{clock():.2f}s"

    def _can(endpoint: str) -> bool:
        if calls[endpoint] >= limits[endpoint]:
            return False
        calls[endpoint] += 1
        return True

    def _opt(place_id: int, code: str) -> BookingOption:
        return BookingOption(booking_date_ms(target.date), place_id, frame.time_constraint_id, target.utility_id,
                             f"{frame.label} · {code}", place_utility_id=KNOWN_PLACE_UTILITY_IDS.get(code, 0))

    def _stop(e: ApiError) -> AttemptResult | None:
        if e.status == 401:
            return AttemptResult(False, "token bị hủy/hết hạn (401) trước lệnh book", retryable=False, code=401)
        if e.code == QUOTA_EXCEEDED_CODE:
            return AttemptResult(False, "hết hạn mức hôm nay (1102) — đã có vé tạo hôm nay?", retryable=False,
                                 code=e.code)
        return None

    def _area_courts(area: str) -> list[tuple[int, str]]:
        return [(pid, code) for a, pid, code in courts if a == area]

    def _first_free() -> tuple[int, str] | None:
        return next(((pid, code) for _, pid, code in courts if state["free"].get(code)), None)

    async def _view(area: str, why: str = "") -> None:
        calls["places"] += 1
        t = _t()
        ps = await catalog.places(target.utility_id, KNOWN_CLASSIFY_IDS[area], frame.time_constraint_id,
                                  frame.from_time)
        state["viewed"].add(area)
        state["gate"].clear()                        # A23: lệnh xem làm mất gate của book
        _note(ps, float(t[2:-1]))
        for p in ps:
            state["free"][p.code] = not p.is_full
        seen = ", ".join(p.code + "=" + ("KÍN" if p.is_full else "trống") for p in ps)
        _log(f"    ↳ [{t}→{_t()}] places{why} {frame.label} {area}: {seen or 'không có sân'}")

    timeline: dict[str, list[tuple[float, float, bool]]] = {}   # mã sân -> [(gửi, về, kín)]

    def _note(ps, sent: float) -> None:
        for p in ps:
            timeline.setdefault(p.code, []).append((sent, clock(), p.is_full))

    async def _peek(area: str) -> None:
        """Một lệnh xem chỉ để theo dõi (ngoài ngân sách của phát bắn)."""
        sent = clock()
        ps = await asyncio.wait_for(
            catalog.places(target.utility_id, KNOWN_CLASSIFY_IDS[area], frame.time_constraint_id, frame.from_time),
            timeout=POLL_TIMEOUT_S)
        _note(ps, sent)
        state["gate"].clear()                        # A23: coi mọi lệnh xem đều làm mất gate
        if area in area_order:
            state["viewed"].add(area)
            for p in ps:
                state["free"][p.code] = not p.is_full
        seen = ", ".join(p.code[-4:] + "=" + ("KÍN" if p.is_full else "trống") for p in ps)
        _log(f"    ↳ [T+{sent:.2f}s→{_t()}] 👁 {area}: {seen or 'không có sân'}")

    async def _poll(cycle: list[str], until_s: float) -> None:
        i = 0
        while cycle and clock() < until_s:
            tick = clock()
            try:
                await _peek(cycle[i % len(cycle)])
            except Exception as e:                    # noqa: BLE001 — chỉ đo; lỗi là dừng theo dõi
                _log(f"    ↳ [{_t()}] 👁 dừng theo dõi: {e!r}")
                return
            i += 1
            await asyncio.sleep(max(0.0, poll_interval_s - (clock() - tick)))

    def _timeline_summary() -> None:
        if not timeline:
            return
        _log(f"    🔎 Mốc sân {frame.label} chuyển KÍN (gửi lệnh xem lúc T+…):")
        for code in sorted(timeline):
            obs = sorted(timeline[code])
            first_full = next((o for o in obs if o[2]), None)
            last_free = max((o for o in obs if not o[2] and (first_full is None or o[0] < first_full[0])),
                            default=None)
            if first_full is None:
                _log(f"       {code[-4:]}: còn trống tới lần xem cuối T+{obs[-1][0]:.1f}s ({len(obs)} lần xem)")
            elif last_free is None:
                _log(f"       {code[-4:]}: đã KÍN từ lần xem đầu T+{first_full[0]:.1f}s")
            else:
                _log(f"       {code[-4:]}: trống lúc T+{last_free[0]:.1f}s → KÍN lúc T+{first_full[0]:.1f}s")

    async def _bt() -> None:
        t = _t()
        await catalog.time_frames(target.utility_id, booking_date_ms(target.date))
        state["bt_ok"] = True
        _log(f"    ↳ [{t}→{_t()}] booking-time: 200")

    async def _ticket(place_id: int, code: str, why: str = "", budget: bool = True) -> bool:
        opt = _opt(place_id, code)
        if not opt.place_utility_id or (budget and not _can("ticket-info")):
            return False
        t = _t()
        try:
            await catalog.ticket_info(opt.booking_date_ms, opt.place_utility_id, opt.time_constraint_id)
        except ApiError as e:
            if _stop(e):
                raise
            _log(f"    ↳ [{t}→{_t()}] ticket-info{why} {code}: {e.message} (code={e.code})")
            return False
        _log(f"    ↳ [{t}→{_t()}] ticket-info{why} {code}: 200")
        state["gate"][code] = True
        return True

    async def _gate_loop(place_id: int, code: str) -> None:
        while not state["gate"].get(code) and clock() < deadline_s:
            if await _ticket(place_id, code) or calls["ticket-info"] >= limits["ticket-info"]:
                return
            await asyncio.sleep(SINGLE_TI_RETRY_S)

    def _choice():
        return next(((pid, code) for _, pid, code in courts
                     if state["free"].get(code) and state["gate"].get(code)), None)

    async def _first_views() -> AttemptResult | None:
        """Bước 1: booking-time ∥ places. 1059 (bắn sớm vài chục ms) -> gửi lại phần còn thiếu sau
        0,3s trong ngân sách. Trả AttemptResult nếu phải dừng."""
        want_areas = area_order if not refresh else area_order[:1]
        while True:
            jobs = []
            if not state.get("bt_ok") and _can("booking-time"):
                jobs.append(_bt())
            jobs += [_view(a) for a in want_areas
                     if a not in state["viewed"] and calls["places"] < limits["places"]]
            res = await asyncio.gather(*jobs, return_exceptions=True)
            errs = [r for r in res if isinstance(r, ApiError)]
            for e in errs:
                stop = _stop(e)
                if stop:
                    return stop
            for r in res:
                if isinstance(r, BaseException) and not isinstance(r, ApiError):
                    _log(f"    ↳ [{_t()}] lệnh xem lỗi: {r!r}")
            missing = [a for a in want_areas if a not in state["viewed"]]
            if state.get("bt_ok") and not missing:
                break
            can_retry = (not state.get("bt_ok") and calls["booking-time"] < limits["booking-time"]) or \
                (missing and calls["places"] < limits["places"])
            if any(e.code == NOT_OPEN_CODE for e in errs) and can_retry:
                _log(f"    ↳ [{_t()}] API chưa mở (1059) -> gửi lại phần còn thiếu sau 0,3s")
                await asyncio.sleep(0.3)
                continue
            if state["viewed"]:
                _log(f"    ↳ [{_t()}] thiếu {missing or 'booking-time'} — đi tiếp với phần đã xem")
                break
            msg = errs[0].message if errs else "không xem được sân"
            return AttemptResult(False, f"không xem được sân: {msg}", retryable=False)
        # Chế độ xem lại: khu #1 kín hết -> xem các khu kế (tuần tự) tới khi thấy sân trống.
        for a in area_order:
            if _first_free() is not None or calls["places"] >= limits["places"]:
                break
            if a not in state["viewed"]:
                await _view(a)
        return None

    async def _refresh() -> AttemptResult | None:
        """Bước 2 (#013 b): xem lại khu của sân ưu tiên còn trống; kín -> khu kế. Lỗi xem -> giữ gate cũ."""
        _log(f"    ↳ [{_t()}] xem lại trước giờ book")
        for a in area_order:
            known = [code for _, code in _area_courts(a)]
            if a in state["viewed"] and not any(state["free"].get(c) for c in known):
                continue                              # khu đã thấy kín: không tốn lệnh xem
            if calls["places"] >= limits["places"]:
                _log(f"    ↳ [{_t()}] hết ngân sách xem (3/60s) — dùng kết quả xem cũ")
                return None
            try:
                await _view(a, " xem lại")
            except ApiError as e:
                stop = _stop(e)
                if stop:
                    return stop
                _log(f"    ↳ [{_t()}] xem lại {a} lỗi: {e.message} (code={e.code}) — dùng kết quả xem cũ")
                return None
            except httpx.HTTPError as e:
                _log(f"    ↳ [{_t()}] xem lại {a} mất kết nối: {e!r} — dùng kết quả xem cũ")
                return None
            if any(state["free"].get(c) for c in known):
                return None
        return None

    async def _check_after(code: str, res: AttemptResult) -> None:
        """Bước 4 (#013 a): xem lại khu của sân vừa book — chỉ để đo, lỗi gì cũng bỏ qua."""
        area = next((a for a, _, c in courts if c == code), None)
        if area is None or calls["places"] >= limits["places"]:
            _log(f"    ↳ [{_t()}] không xem lại sau book: hết ngân sách xem (3/60s)")
            return
        try:
            await asyncio.wait_for(_view(area, " sau book"), timeout=5.0)
        except Exception as e:                        # noqa: BLE001 — bước đo, không được làm hỏng kết quả
            _log(f"    ↳ [{_t()}] xem lại sau book lỗi: {e!r}")
            return
        if res.success:
            return
        if res.code == SOLD_OUT_CODE:
            verdict = ("930 GIẢ: sân vẫn trống ngay sau lệnh book" if state["free"].get(code)
                       else "930 thật: sân đã kín ngay sau lệnh book")
            _log(f"    ↳ 🔎 {verdict}")

    async def _look(area: str) -> None:
        """Một lệnh xem của phần bấm lại (ngoài ngân sách phát đầu). Lỗi thường / quá giờ -> giữ kết quả
        xem cũ; 401/1102 -> ném ApiError để dừng."""
        sent = clock()
        state["gate"].clear()                        # A23: lệnh xem đã gửi đi thì coi như mất gate
        try:
            ps = await asyncio.wait_for(
                catalog.places(target.utility_id, KNOWN_CLASSIFY_IDS[area], frame.time_constraint_id,
                               frame.from_time), timeout=POLL_TIMEOUT_S)
        except ApiError as e:
            if _stop(e):
                raise
            _log(f"    ↳ [T+{sent:.2f}s→{_t()}] xem lại {area} lỗi: {e.message} (code={e.code}) — dùng kết quả cũ")
            return
        except (httpx.HTTPError, asyncio.TimeoutError) as e:
            _log(f"    ↳ [T+{sent:.2f}s→{_t()}] xem lại {area} không về: {e!r} — dùng kết quả cũ")
            return
        _note(ps, sent)
        state["viewed"].add(area)
        for p in ps:
            state["free"][p.code] = not p.is_full
        seen = ", ".join(p.code + "=" + ("KÍN" if p.is_full else "trống") for p in ps)
        _log(f"    ↳ [T+{sent:.2f}s→{_t()}] places xem lại {frame.label} {area}: {seen or 'không có sân'}")

    async def _look_again(booked: str):
        """Sau một lệnh book hỏng: xem lại theo thứ tự ưu tiên, bỏ khu đã thấy kín hết. Trả sân trống
        đầu tiên, None nếu mọi sân đã chọn kín, AttemptResult nếu phải dừng (401/1102)."""
        try:
            for a in area_order:
                known = [c for _, c in _area_courts(a)]
                if a in state["viewed"] and not any(state["free"].get(c) for c in known):
                    continue
                await _look(a)
                if state["free"].get(booked) and any(c == booked for c in known):
                    _log(f"    ↳ 🔎 {booked} vẫn trống sau lệnh book hỏng -> bấm lại")
                if any(state["free"].get(c) for c in known):
                    break
        except ApiError as e:
            return _stop(e) or AttemptResult(False, f"lỗi: {e.message} (code={e.code})", retryable=False,
                                             code=e.code)
        return _first_free()

    async def _burst(pid: int, code: str, first: AttemptResult, n_books: int):
        """#017. Trả (kết quả cuối, số lệnh book, lý do dừng, sân cuối, đã xem lại chưa, có lệnh chưa rõ kết quả)."""
        q: asyncio.Queue = asyncio.Queue()
        flying: set = set()
        st = {"win": None, "why": "", "unknown": False, "abnormal": 0, "strange": 0, "last": first,
              "gate_at": clock(), "n930": 0, "out": 0}

        async def fire(k: int, pid_: int, code_: str) -> None:
            t0 = clock()
            try:
                r = await booking.book(_opt(pid_, code_))
            except Exception as e:  # noqa: BLE001 — một lệnh hỏng không được làm sập cả loạt
                r = AttemptResult(False, f"lỗi khi gửi lệnh book: {e!r}", retryable=False, unknown=True)
            q.put_nowait((k, code_, t0, clock(), r))

        def handle(item) -> None:
            k, c, t0, t1, r = item
            st["out"] -= 1
            if r.success:
                _log(f"    ↳ [T+{t0:.2f}s→T+{t1:.2f}s] BOOK lần {k} {c}: {r.message}")
                st["win"] = st["win"] or (r, c)
                return
            st["last"] = r
            st["unknown"] = st["unknown"] or r.unknown
            if r.code == SOLD_OUT_CODE:
                st["n930"] += 1
                st["abnormal"] = st["strange"] = 0
                _log(f"    ↳ [T+{t0:.2f}s→T+{t1:.2f}s] BOOK lần {k} {c}: 930")
                return
            _log(f"    ↳ [T+{t0:.2f}s→T+{t1:.2f}s] BOOK lần {k} {c}: {r.message}")
            if r.code == ABNORMAL_CODE:
                if t0 >= st["gate_at"]:               # gửi sau ticket-info gần nhất mà vẫn 1321
                    st["abnormal"] += 1
            elif r.code == 401:
                st["why"] = st["why"] or "token bị hủy (401)"
            elif r.code == QUOTA_EXCEEDED_CODE:
                st["why"] = st["why"] or "hết hạn mức hôm nay (1102)"
            elif r.code is None and not r.unknown:
                st["why"] = st["why"] or "máy chủ chặn lệnh book"
            elif r.code is not None:
                st["strange"] += 1

        period = 1.0 / burst_rate
        next_fire = clock()
        next_check = max(fast_until_s, clock() + SINGLE_BURST_CHECK_S)
        ti_fails = regates = pauses = 0
        viewed = False
        _log(f"    ↳ [{_t()}] BẤM DỒN {burst_rate:g} lệnh book/giây vào {code}"
             + (f", không xem lại trước T+{fast_until_s:.0f}s" if clock() < fast_until_s else ""))
        while True:
            while not q.empty():
                handle(q.get_nowait())
            if st["win"] or st["why"]:
                break
            now = clock()
            if n_books >= max_books:
                st["why"] = f"đã gửi đủ {max_books} lệnh book"
                break
            if now >= retry_until_s:
                st["why"] = f"quá hạn bấm lại T+{retry_until_s:.0f}s"
                break
            if st["strange"] >= SINGLE_RETRY_OTHER_MAX:
                pauses += 1
                if pauses > SINGLE_RETRY_OTHER_MAX:
                    st["why"] = f"mã lỗi lạ lặp lại (code={st['last'].code})"
                    break
                _log(f"    ↳ [{_t()}] {st['strange']} lệnh book liền bị mã lỗi lạ code={st['last'].code} -> "
                     f"ngừng {SINGLE_RETRY_OTHER_WAIT_S:.0f}s rồi bắn tiếp")
                await asyncio.sleep(SINGLE_RETRY_OTHER_WAIT_S)
                st["strange"], next_fire = 0, clock()
                continue
            regate = st["abnormal"] >= SINGLE_BURST_ABNORMAL
            if regate or now >= next_check:
                if regate and now < next_check:
                    regates += 1
                    if regates > SINGLE_BURST_REGATES:
                        st["why"] = f"lệnh book vẫn 1321 sau {SINGLE_BURST_REGATES} lần ticket-info lại"
                        break
                    _log(f"    ↳ [{_t()}] {st['abnormal']} lệnh book liền bị 1321 -> ticket-info lại {code}")
                    nxt = (pid, code)
                else:
                    nxt = await _look_again(code)
                    viewed = True
                    if isinstance(nxt, AttemptResult):
                        st["why"] = nxt.message
                        break
                    if nxt is None:
                        st["why"] = "mọi sân đã chọn đều KÍN"
                        _log(f"    ↳ [{_t()}] mọi sân đã chọn đều KÍN -> dừng bấm dồn")
                        break
                try:
                    gated = await _ticket(*nxt, " bấm dồn", budget=False)
                except ApiError as e:
                    stop = _stop(e)
                    st["why"] = stop.message if stop else f"ticket-info lỗi (code={e.code})"
                    break
                if not gated:
                    ti_fails += 1
                    if ti_fails >= SINGLE_RETRY_TI_FAILS:
                        st["why"] = f"ticket-info lỗi {ti_fails} lần liền khi bấm dồn"
                        break
                    await asyncio.sleep(SINGLE_TI_RETRY_S)
                    continue
                ti_fails, st["abnormal"] = 0, 0
                if nxt[1] != code:
                    _log(f"    ↳ [{_t()}] chuyển sang bấm dồn {nxt[1]}")
                    regates = 0
                pid, code = nxt
                st["gate_at"] = clock()
                next_check = max(fast_until_s, clock() + SINGLE_BURST_CHECK_S)
                next_fire = clock()
                continue
            if now < next_fire:
                try:
                    handle(await asyncio.wait_for(q.get(), timeout=next_fire - now))
                except asyncio.TimeoutError:
                    pass
                continue
            n_books += 1
            st["out"] += 1
            task = asyncio.ensure_future(fire(n_books, pid, code))
            flying.add(task)
            task.add_done_callback(flying.discard)
            next_fire = max(next_fire + period, clock() - period)
        # Lệnh đang bay có thể là lệnh được nhận: chờ chúng về rồi mới kết luận.
        deadline = clock() + SINGLE_BURST_DRAIN_S
        while not st["win"] and st["out"] > 0 and clock() < deadline:
            try:
                handle(await asyncio.wait_for(q.get(), timeout=max(0.01, deadline - clock())))
            except asyncio.TimeoutError:
                break
        while not q.empty():
            handle(q.get_nowait())
        if st["out"] > 0 and not st["win"]:
            st["unknown"] = True                      # còn lệnh chưa về sau hạn chờ
            _log(f"    ↳ [{_t()}] còn {st['out']} lệnh book chưa về sau {SINGLE_BURST_DRAIN_S:.0f}s")
        for task in list(flying):
            task.cancel()
        _log(f"    ↳ [{_t()}] bấm dồn: {n_books} lệnh book, {st['n930']} lệnh 930")
        if st["win"]:
            r, c = st["win"]
            return r, n_books, "", c, viewed, st["unknown"]
        return st["last"], n_books, st["why"] or "không rõ", code, viewed, st["unknown"]

    async def _watch(code: str, res: AttemptResult, verdict: bool = True) -> None:
        """Sau lệnh book: xem mọi khu tới T+watch_until_s (khu vừa book và khu đã chọn dày hơn)."""
        booked_area = next((a for a, _, c in courts if c == code), area_order[0])
        mine = [booked_area] + [a for a in area_order if a != booked_area]
        rest = [a for a in KNOWN_CLASSIFY_IDS if a not in mine]
        cycle = [a for r in rest for a in mine + [r]] or mine
        n0 = len(timeline.get(code, []))
        await _poll(cycle[:1], clock() + 0.01)       # lần xem đầu: đúng khu vừa book
        obs = timeline.get(code, [])[n0:]
        if verdict and obs and not res.success and res.code == SOLD_OUT_CODE:
            _log("    ↳ 🔎 " + ("930 thật: sân đã kín ngay sau lệnh book" if obs[0][2]
                               else "930 GIẢ: sân vẫn trống ngay sau lệnh book"))
        if obs:
            await _poll(cycle[1:] + cycle[:1], watch_until_s)

    async def attempt(_i: int) -> AttemptResult:
        if state["booked"] is not None:
            return state["booked"]
        gates: dict = {}
        early = poller = None
        try:
            stop = await _first_views()
            if stop:
                return stop

            if not refresh:
                # 2. Mọi lệnh xem đã về: ticket-info cho từng sân trống; từ đây KHÔNG xem lại (A23).
                gates = {code: asyncio.ensure_future(_gate_loop(pid, code))
                         for _, pid, code in courts if state["free"].get(code)}
            else:
                first = _first_free()
                if first:
                    early = asyncio.ensure_future(_ticket(*first, " đón đầu"))
                if poll_before:
                    # Xem các khu khác; dừng sớm 3,5s để không lệnh xem nào về sau ticket-info cuối (A23).
                    others = [a for a in KNOWN_CLASSIFY_IDS if a != area_order[0]]
                    poller = asyncio.ensure_future(_poll(others, refresh_at_s - POLL_STOP_BEFORE_REFRESH_S))
                await asyncio.sleep(max(0.0, refresh_at_s - clock()))
                if poller is not None and not poller.done():
                    await asyncio.wait([poller], timeout=1.0)
                    poller.cancel()
                if early is not None and not early.done():
                    await asyncio.wait([early], timeout=2.0)
                    early.cancel()
                if early is not None and early.done() and not early.cancelled() and \
                        isinstance(early.exception(), ApiError):
                    stop = _stop(early.exception())
                    if stop:
                        return stop
                stop = await _refresh()
                if stop:
                    return stop
                first = _first_free()
                if first and not state["gate"].get(first[1]):
                    gates = {first[1]: asyncio.ensure_future(_gate_loop(*first))}

            # 3. Đúng 1 lệnh book.
            await asyncio.sleep(max(0.0, book_at_s - clock()))
            choice, said = None, False
            for _, pid, code in courts:                # theo thứ tự ưu tiên
                if not state["free"].get(code):
                    continue
                g = gates.get(code)
                if not state["gate"].get(code) and g is not None and not g.done():
                    if not said:
                        _log(f"    ↳ [{_t()}] chờ ticket-info {code} (hạn chót T+{deadline_s:.1f}s)")
                        said = True
                    await asyncio.wait([g], timeout=max(0.0, deadline_s - clock()))
                if state["gate"].get(code):
                    choice = (pid, code)
                    break
            for g in gates.values():
                g.cancel()
            for g in gates.values():
                if g.done() and not g.cancelled() and isinstance(g.exception(), ApiError):
                    stop = _stop(g.exception())
                    if stop:
                        return stop
            if choice is None:
                free = [c for _, _, c in courts if state["free"].get(c)]
                why = "không sân nào qua được ticket-info" if free else "mọi sân đã chọn đều KÍN"
                state["booked"] = AttemptResult(False, f"không book: {why}", retryable=False)
                _timeline_summary()
                return state["booked"]
            pid, code = choice
            _can("book")
            n_books, why_stop, viewed_after = 1, "", False
            t = _t()
            sent = clock()
            res = await booking.book(_opt(pid, code))
            _log(f"    ↳ [{t}→{_t()}] {'BOOK lần 1' if retry else 'BOOK DUY NHẤT'} {frame.label} · {code}: "
                 f"{res.message}")
            # #016: bấm lại như owner bấm tay — xem lại -> ticket-info -> book, tới khi được / sân kín.
            cnt = {"abnormal": 0, "other": 0}

            def _judge(r: AttemptResult) -> str:
                """Gọi đúng 1 lần cho mỗi lệnh book hỏng: lý do phải dừng, "" = bấm lại được."""
                strange = r.code is not None and r.code not in RETRY_BOOK_CODES
                cnt["abnormal"] = cnt["abnormal"] + 1 if r.code == ABNORMAL_CODE else 0
                cnt["other"] = cnt["other"] + 1 if strange else 0
                if r.code == 401:
                    return "token bị hủy (401)"
                if r.code == QUOTA_EXCEEDED_CODE:
                    return "hết hạn mức hôm nay (1102)"
                if r.code is None and not r.unknown:
                    return "máy chủ chặn lệnh book"
                if cnt["abnormal"] >= 2:
                    return "2 lệnh book 1321 liền nhau"
                if cnt["other"] >= SINGLE_RETRY_OTHER_MAX:
                    return f"{cnt['other']} lệnh book liền bị mã lỗi lạ (code={r.code})"
                return ""

            ti_fails, fast_left, had_unknown = 0, fast_rebooks, res.unknown
            fast_n, was_fast = fast_rebooks, False    # fast_n về 0 nếu lệnh book lại ngay bị 1321
            cycle_s = float("inf")                    # thời gian vòng xem -> ticket-info gần nhất (chưa đo = coi là chậm)
            if retry and not res.success:
                why_stop = _judge(res)
            pause = cnt["other"] > 0
            if burst_rate > 0 and retry and not res.success and not why_stop:
                res, n_books, why_stop, code, viewed_after, unk = await _burst(pid, code, res, n_books)
                had_unknown = had_unknown or unk
            while retry and not res.success and not why_stop:
                if n_books >= max_books:
                    why_stop = f"đã gửi đủ {max_books} lệnh book"
                    break
                if clock() >= retry_until_s:
                    why_stop = f"quá hạn bấm lại T+{retry_until_s:.0f}s"
                    break
                if pause:
                    _log(f"    ↳ [{_t()}] mã lỗi lạ code={res.code} -> chờ {SINGLE_RETRY_OTHER_WAIT_S:.0f}s rồi bấm lại")
                    await asyncio.sleep(SINGLE_RETRY_OTHER_WAIT_S)
                    pause = False
                if was_fast and res.code == ABNORMAL_CODE and fast_n:
                    fast_n = 0                        # lúc đông quyền book không sống qua 930 -> thôi book lại ngay
                    _log(f"    ↳ [{_t()}] lệnh book lại ngay bị 1321 -> từ giờ luôn xem lại + ticket-info trước mỗi lệnh book")
                in_window = clock() < fast_until_s    # đoạn nghẽn đầu phiên: một vòng xem -> ticket-info mất nhiều giây
                # Ngoài cửa sổ đầu chỉ book lại ngay khi vòng đủ vừa rồi CHẬM: vòng đủ nhanh (~1s lúc hết nghẽn)
                # thì book lại ngay không dày hơn mà mất lượt ticket-info mới (review 14/12, H3).
                slow = cycle_s > SINGLE_FAST_MIN_CYCLE_S
                was_fast = res.code == SOLD_OUT_CODE and fast_n > 0 and bool(state["gate"].get(code)) and \
                    (in_window or (fast_left > 0 and slow))
                if was_fast:
                    # A20: quyền book còn sau 930 -> book lại ngay, không xem. Trong cửa sổ đầu không đếm
                    # lượt; hết cửa sổ thì lệnh kế đi một vòng đủ ngay (đã lâu chưa xem lại sân).
                    fast_left = 0 if in_window else fast_left - 1
                    nxt = (pid, code)
                else:
                    fast_left = fast_n
                    t_cycle = clock()
                    nxt = await _look_again(code)
                    viewed_after = True
                    if isinstance(nxt, AttemptResult):
                        why_stop = nxt.message
                        break
                    if nxt is None:
                        why_stop = "mọi sân đã chọn đều KÍN"
                        _log(f"    ↳ [{_t()}] mọi sân đã chọn đều KÍN -> dừng bấm lại")
                        break
                    try:
                        gated = await _ticket(*nxt, " bấm lại", budget=False)
                    except ApiError as e:             # 401/1102 giữa lúc bấm lại: dừng, giữ kết quả book
                        why_stop = _stop(e).message
                        break
                    if not gated:
                        ti_fails += 1
                        if ti_fails >= SINGLE_RETRY_TI_FAILS:
                            why_stop = f"ticket-info lỗi {ti_fails} lần liền khi bấm lại"
                            break
                        await asyncio.sleep(SINGLE_TI_RETRY_S)
                        continue
                    ti_fails = 0
                    cycle_s = clock() - t_cycle
                    if fast_n:
                        _log(f"    ↳ [{_t()}] vòng xem + ticket-info mất {cycle_s:.1f}s")
                await asyncio.sleep(max(0.0, sent + SINGLE_RETRY_GAP_S - clock()))
                if clock() >= retry_until_s:
                    why_stop = f"quá hạn bấm lại T+{retry_until_s:.0f}s"
                    break
                pid, code = nxt
                n_books += 1
                t = _t()
                sent = clock()
                res = await booking.book(_opt(pid, code))
                _log(f"    ↳ [{t}→{_t()}] BOOK lần {n_books} {frame.label} · {code}: {res.message}")
                had_unknown = had_unknown or res.unknown
                if not res.success:
                    why_stop = _judge(res)
                    pause = cnt["other"] > 0
            if retry and had_unknown and not res.success:
                why_stop += " — có lệnh book CHƯA RÕ KẾT QUẢ, kiểm tra vé trong app"
            if why_stop:
                _log(f"    ↳ [{_t()}] dừng bấm lại sau {n_books} lệnh book: {why_stop}")
            code_ = res.code if res.code != 401 else None       # 401 ở lệnh book: không bắn lại
            msg = res.message if res.success or not retry else \
                f"{res.message} — đã gửi {n_books} lệnh book, dừng vì {why_stop or 'lỗi không bấm lại được'}"
            state["booked"] = AttemptResult(res.success, msg, retryable=False, code=code_,
                                            transaction_id=res.transaction_id)
            if watch_until_s > clock():
                await _watch(code, res, verdict=not viewed_after)
            elif check_after_book and not viewed_after:
                await _check_after(code, res)
            _timeline_summary()
            return state["booked"]
        except ApiError as e:
            stop = _stop(e)
            if stop:
                return stop
            return AttemptResult(False, f"lỗi: {e.message} (code={e.code})", retryable=False, code=e.code)
        except httpx.HTTPError as e:
            return AttemptResult(False, f"mất kết nối: {e!r}", retryable=False)
        finally:
            for g in gates.values():
                g.cancel()
            for task in (early, poller):
                if task is not None:
                    task.cancel()

    return attempt
