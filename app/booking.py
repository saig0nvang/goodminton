"""Gửi request đặt sân + tạo hàm `attempt` cho sniper.

Endpoint & body xác nhận qua mitmproxy — xem docs/api_notes.md mục 3.
Field `cs` (chữ ký) được server BỎ QUA (đã kiểm chứng, mục 4b) nên gửi giá trị bất kỳ.
"""
from __future__ import annotations

import secrets
import time

import httpx

from .auth import Auth
from .catalog import ApiError, BookingOption, Catalog
from .config import Target
from .sniper import AttemptResult


class Booking:
    def __init__(self, client: httpx.AsyncClient, auth: Auth):
        self.client = client
        self.auth = auth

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
            # cs: server không verify (docs mục 4b) — gửi 64-hex ngẫu nhiên cho giống app.
            "cs": secrets.token_hex(32),
        }
        resp = await self.client.post(
            "/utility/v0/customer-utility/booking",
            headers=self.auth.auth_headers(),
            json=body,
        )
        return self._classify(resp, opt)

    def _classify(self, resp: httpx.Response, opt: BookingOption) -> AttemptResult:
        try:
            j = resp.json()
        except Exception:
            return AttemptResult(False, f"{opt.label}: HTTP {resp.status_code} (không parse được)", retryable=True)

        # Thành công: có data.transactionId
        data = j.get("data")
        if resp.status_code == 200 and isinstance(data, dict) and data.get("transactionId"):
            return AttemptResult(True, f"ĐẶT ĐƯỢC {opt.label} · transactionId={data['transactionId']}")

        code = j.get("code")
        msg = j.get("message") or ""
        # 401/token lỗi -> không retry được cho tới khi login lại
        if resp.status_code == 401:
            return AttemptResult(False, f"{opt.label}: token hết hạn (401)", retryable=False)
        # Còn lại (slot bị chiếm / hết chỗ / lỗi input) -> thử lựa chọn khác
        return AttemptResult(False, f"{opt.label}: {msg} (code={code})", retryable=True)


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


def make_resolve_book_attempt(catalog: "Catalog", booking: "Booking", target: "Target", log=None):
    """Attempt cho API mở theo giờ (8:30): mỗi phát tự resolve rồi đặt.

    - Nếu API chưa mở (code 1059) hoặc chưa có sân trống -> trả retryable để sniper bắn lại.
    - Khi resolve được, cache lại danh sách placeId; các phát sau chỉ POST (nhanh). Nếu tất
      cả bị chiếm -> xoá cache để resolve lại (trạng thái đổi).
    - `target.court_codes` khác rỗng -> CHỈ thử đúng các sân đó (lọc trong resolve_options
      qua tham số court_codes hiện chỉ SẮP ƯU TIÊN; ở đây lọc CỨNG để không thử sân khác,
      giảm số lệnh POST khi 1 khu có nhiều sân — vd S1/S2/Masteri có 2 sân).
    - `log`: callback tuỳ chọn (msg: str) -> None, ghi timing chi tiết từng bước để chẩn
      đoán độ trễ (bài học từ lần fail 2026-07-10: log tổng hợp không đủ chi tiết).
    """
    state: dict = {"options": None}

    def _log(msg: str) -> None:
        if log:
            log(msg)

    async def attempt(_i: int) -> AttemptResult:
        if not state["options"]:
            t0 = time.perf_counter()

            # Đường NHANH (0 lệnh API): dùng mapping cố định nếu biết đủ giờ + khu.
            fast = None
            if target.want_hours and target.area_names:
                fast = catalog.resolve_options_fast(
                    target.utility_id, target.date,
                    target.want_hours, target.area_names, target.court_codes or None,
                )

            if fast is not None:
                dt = (time.perf_counter() - t0) * 1000
                _log(f"    ↳ resolve NHANH (0 API call, {dt:.1f}ms): {len(fast)} lựa chọn (mapping cố định)")
                opts = fast
            else:
                try:
                    opts = await catalog.resolve_options(
                        target.utility_id, target.date,
                        target.want_hours or None, target.court_codes or None,
                        target.area_names or None,
                    )
                except ApiError as e:
                    dt = (time.perf_counter() - t0) * 1000
                    _log(f"    ↳ resolve lỗi sau {dt:.0f}ms: {e.message} (code={e.code})")
                    # 1059 = ngoài khung giờ (API chưa mở) -> cứ retry tới khi mở.
                    return AttemptResult(False, f"chưa mở/resolve lỗi: {e.message} (code={e.code})", retryable=True)
                dt = (time.perf_counter() - t0) * 1000
                if target.court_codes:
                    before = len(opts)
                    opts = [o for o in opts if any(c in o.label for c in target.court_codes)]
                    _log(f"    ↳ resolve (cham, goi API) {dt:.0f}ms: {before} lựa chọn -> lọc còn {len(opts)} (chỉ sân: {target.court_codes})")
                else:
                    _log(f"    ↳ resolve (cham, goi API) {dt:.0f}ms: {len(opts)} lựa chọn")

            if not opts:
                return AttemptResult(False, "chưa có sân trống khớp tiêu chí", retryable=True)
            state["options"] = opts

        last = AttemptResult(False, "?", retryable=True)
        for opt in state["options"]:
            t0 = time.perf_counter()
            last = await booking.book(opt)
            dt = (time.perf_counter() - t0) * 1000
            _log(f"    ↳ book {opt.label} ({dt:.0f}ms): {last.message}")
            if last.success or not last.retryable:
                return last
        # tất cả lựa chọn cache bị chiếm -> resolve lại lần sau
        state["options"] = None
        return last

    return attempt
