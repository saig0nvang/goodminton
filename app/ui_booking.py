"""Macro đặt sân bằng cách LÁI APP THẬT trên emulator (xem app/ui_driver.py lý do).

`UiBooking.attempt(i)` thực hiện trọn một lượt: từ màn "Danh sách tiện ích" → Sân cầu lông
→ chọn ngày → chọn khung giờ → Tiếp tục → chọn khu/sân → xác nhận → đọc kết quả. Trả
`AttemptResult` giống hệt đường HTTP nên dùng lại nguyên bộ canh giờ ở app/sniper.py.

Trạng thái "đã biết chắc" (test hôm nay, 2026-10-26):
  - Màn danh sách tiện ích: node text 'Sân cầu lông'.
  - Ngoài 08:30–17:30 bấm vào hiện hộp thoại '... từ 08:30 đến 17:30 ...' + nút 'Đóng'
    -> coi là CHƯA MỞ, retryable (sniper bắn lại tới khi mở).
  - Màn kết quả thành công: có text 'Mã đặt lịch' (+ 'Mã giao dịch').

Các bước GIỮA (chọn ngày/giờ/khu/xác nhận) chỉ vào được trong khung 08:30–17:30 nên
selector sẽ được chốt LIVE sáng mai; chúng tập trung ở các hằng CANDIDATES bên dưới để
chỉnh một chỗ. Mỗi bước nếu không thấy element kỳ vọng sẽ log toàn bộ text màn hình để
lần chạy thật tự ghi lại bằng chứng (bài học docs/api_notes.md: log chi tiết từng bước).
"""
from __future__ import annotations

from datetime import date
from typing import Callable

from .config import Target
from .sniper import AttemptResult
from .ui_driver import UiDriver, UiError, Node

Logger = Callable[[str], None]

# --- marker nhận biết màn hình ---
UTILITY_LIST_MARKERS = ("Danh sách tiện ích", "Tiện ích Vinhomes")
BADMINTON_LABEL = "Sân cầu lông"
OUT_OF_WINDOW_MARKERS = ("08:30 đến 17:30", "từ 08:30")
SUCCESS_MARKERS = ("Mã đặt lịch", "Mã giao dịch")
# Lỗi nghiệp vụ đọc từ toast/dialog -> dừng (không retry vô ích).
ERROR_HARD_MARKERS = {
    "hết hạn mức": "căn hộ đã hết hạn mức 1 sân/ngày",
    "đã đăng ký": "đã đăng ký tiện ích này",
    "bất thường": "server báo thao tác bất thường (1321) — không mong đợi ở đường UI",
}
# Lỗi có thể do tranh slot -> thử lại.
ERROR_SOFT_MARKERS = ("hết chỗ", "đã được đặt", "không còn", "vui lòng chọn")

# --- nút điều hướng (ứng viên; chốt live sáng mai) ---
CONTINUE_CANDIDATES = ("Tiếp tục", "Tiếp theo", "Tiếp")
CONFIRM_CANDIDATES = ("Xác nhận", "Đồng ý", "Đặt sân", "Đặt lịch", "Hoàn tất")
CLOSE_CANDIDATES = ("Đóng", "OK", "Đã hiểu")


class UiBooking:
    def __init__(self, driver: UiDriver, target: Target, log: Logger = lambda _m: None):
        self.d = driver
        self.target = target
        self.log = log

    # ---------- tiện ích nội bộ ----------
    async def _texts(self) -> list[str]:
        return [n.label for n in await self.d.layout() if n.label]

    async def _screen_has(self, markers) -> bool:
        texts = [t.lower() for t in await self._texts()]
        return any(any(m.lower() in t for t in texts) for m in markers)

    async def _dump(self, why: str) -> None:
        try:
            texts = await self._texts()
        except UiError as exc:
            self.log(f"    ⚠️ {why}: không đọc được layout ({exc})")
            return
        self.log(f"    🖥️ {why} — màn hình thấy: {texts}")

    async def _tap_first(self, candidates, *, wait_ms: int = 4000) -> str | None:
        """Thử tap lần lượt các text ứng viên, trả text đã tap được (hoặc None)."""
        for label in candidates:
            if await self.d.tap_label(label, wait_ms=wait_ms):
                return label
        return None

    # ---------- chuẩn bị trước giờ bắn ----------
    async def prestage(self) -> None:
        """Đưa app về màn danh sách tiện ích, sẵn sàng cho attempt. Best-effort."""
        try:
            if not await self.d.app_foreground():
                self.log("    ↳ mở lại app Vinhomes…")
                await self.d.launch_app()
            # Nếu đang ở màn kết quả cũ -> 'Đặt lịch khác' quay lại danh sách.
            if await self._screen_has(SUCCESS_MARKERS):
                await self.d.tap_label("Đặt lịch khác", wait_ms=4000)
            # Thoát mọi dialog còn mở.
            if await self._screen_has(OUT_OF_WINDOW_MARKERS):
                await self._tap_first(CLOSE_CANDIDATES)
            if await self._screen_has(UTILITY_LIST_MARKERS):
                self.log("    ↳ đã ở Danh sách tiện ích, sẵn sàng.")
            else:
                self.log("    ↳ chưa thấy Danh sách tiện ích; sẽ điều hướng lúc bắn.")
                await self._dump("prestage")
        except UiError as exc:
            self.log(f"    ⚠️ prestage lỗi (bỏ qua): {exc}")

    # ---------- một lượt đặt ----------
    async def attempt(self, _i: int) -> AttemptResult:
        try:
            return await self._attempt_once()
        except UiError as exc:
            # Lỗi điều khiển UI (timeout/layout) -> coi là tạm, thử lại.
            return AttemptResult(False, f"UI lỗi: {exc}", retryable=True)

    async def _attempt_once(self) -> AttemptResult:
        # 1) Về danh sách tiện ích nếu cần.
        if not await self._screen_has(UTILITY_LIST_MARKERS):
            if not await self.d.app_foreground():
                await self.d.launch_app()
            if await self._screen_has(SUCCESS_MARKERS):
                await self.d.tap_label("Đặt lịch khác", wait_ms=4000)
            if not await self._screen_has(UTILITY_LIST_MARKERS):
                await self._dump("không thấy danh sách tiện ích")
                return AttemptResult(False, "chưa về được màn danh sách tiện ích", retryable=True)

        # 2) Vào Sân cầu lông.
        if not await self.d.tap_label(BADMINTON_LABEL, wait_ms=4000):
            return AttemptResult(False, "không tap được 'Sân cầu lông'", retryable=True)

        # 3) Ngoài khung giờ -> chưa mở, thử lại.
        if await self._screen_has(OUT_OF_WINDOW_MARKERS):
            await self._tap_first(CLOSE_CANDIDATES)
            return AttemptResult(False, "ngoài khung 08:30–17:30 (API chưa mở)", retryable=True)

        # 4) Chọn NGÀY (chốt selector live sáng mai).
        if not await self._select_date():
            await self._dump("chọn ngày thất bại")
            return AttemptResult(False, "không chọn được ngày mục tiêu", retryable=True)

        # 5) Chọn KHUNG GIỜ.
        if not await self._select_time():
            await self._dump("chọn giờ thất bại")
            return AttemptResult(False, "không chọn được khung giờ mục tiêu", retryable=True)

        # 6) Tiếp tục -> màn chọn khu/sân.
        await self._tap_first(CONTINUE_CANDIDATES)

        # 7) Chọn KHU/SÂN.
        if not await self._select_court():
            await self._dump("chọn sân thất bại")
            return AttemptResult(False, "không chọn được khu/sân mục tiêu", retryable=True)

        # 8) Tiếp tục/Đặt + 9) xác nhận cuối.
        await self._tap_first(CONTINUE_CANDIDATES)
        await self._tap_first(CONFIRM_CANDIDATES)

        # 10) Đọc kết quả.
        return await self._read_result()

    # ---- các bước cần chốt selector LIVE (sáng mai) ----
    async def _select_date(self) -> bool:
        """Chọn ngày = target.date. App thường hiện dải ngày theo SỐ NGÀY trong tháng."""
        try:
            day = str(date.fromisoformat(self.target.date).day)
        except ValueError:
            return False
        # Ứng viên: text đúng số ngày (vd '28'); nếu app hiện 'dd/mm' thì bổ sung ở đây.
        return await self.d.tap_label(day, wait_ms=4000)

    async def _select_time(self) -> bool:
        """Chọn khung giờ đầu tiên trong want_hours khớp text hiển thị (vd '08:00')."""
        for hh in self.target.want_hours:
            if await self.d.tap_label(hh, wait_ms=4000):
                return True
        return False

    async def _select_court(self) -> bool:
        """Chọn sân: ưu tiên court_codes, rồi area_names; nếu đều trống -> sân trống đầu tiên.

        Trả False nếu không có gì tap được (màn chưa tải/hết sân)."""
        for code in self.target.court_codes:
            if await self.d.tap_label(code, wait_ms=3000):
                return True
        for area in self.target.area_names:
            if await self.d.tap_label(area, wait_ms=3000):
                return True
        # Không ràng buộc khu -> tap sân trống đầu tiên (node clickable chứa 'Sân').
        if not self.target.court_codes and not self.target.area_names:
            for n in await self.d.layout():
                if n.clickable and "sân" in n.label.lower():
                    if await self.d.tap_label(n.label, wait_ms=2000):
                        return True
        return False

    async def _read_result(self) -> AttemptResult:
        texts = await self._texts()
        joined = " | ".join(texts).lower()
        if any(m.lower() in joined for m in SUCCESS_MARKERS):
            booking_id = _extract_after(texts, "Mã đặt lịch")
            txn = _extract_after(texts, "Mã giao dịch")
            msg = f"ĐẶT ĐƯỢC qua app · mã đặt lịch={booking_id or '?'} · giao dịch={txn or '?'}"
            return AttemptResult(True, msg, transaction_id=txn)
        for marker, human in ERROR_HARD_MARKERS.items():
            if marker in joined:
                return AttemptResult(False, f"{human}", retryable=False)
        if any(m in joined for m in ERROR_SOFT_MARKERS):
            await self._tap_first(CLOSE_CANDIDATES)
            return AttemptResult(False, "slot bị chiếm/hết chỗ — thử lại", retryable=True)
        await self._dump("kết quả không xác định")
        return AttemptResult(False, "không xác định được kết quả sau xác nhận", retryable=True)


def _extract_after(texts: list[str], label: str) -> str | None:
    """Lấy giá trị đi ngay sau 1 nhãn. App gộp nhiều dòng vào 1 node:
    'Sân cầu lông\\nMã đặt lịch\\n2465908\\nMã giao dịch\\n5601755...' -> tách theo dòng."""
    for t in texts:
        lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            if label.lower() in ln.lower() and idx + 1 < len(lines):
                nxt = lines[idx + 1]
                if nxt.lower() != label.lower():
                    return nxt
    return None
