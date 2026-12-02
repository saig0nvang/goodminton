"""Test logic đường UI (lái app thật) bằng một driver GIẢ LẬP — không cần emulator.

Mô phỏng máy trạng thái màn hình: mỗi tap khớp một chuyển cảnh -> đổi màn. Qua đó kiểm tra
UiBooking đi đúng chuỗi và phân loại kết quả đúng (thành công / ngoài giờ / lỗi cứng)."""
import asyncio
import unittest

from app.config import Target
from app.ui_booking import UiBooking
from app.ui_driver import Node


def _nodes(labels, clickable=True):
    return [Node(text=l, desc="", cls="android.view.View", center=(1, 1), clickable=clickable)
            for l in labels]


class FakeDriver:
    """Driver giả: `screens` tên->list[Node]; `transitions` (screen, substr)->screen_kế."""

    def __init__(self, screens, transitions, start, *, foreground=True):
        self.screens = screens
        self.transitions = transitions
        self.current = start
        self.foreground = foreground
        self.taps: list[str] = []

    async def layout(self, *, no_idle=True, timeout=None):
        return self.screens[self.current]

    async def _match_transition(self, label):
        for (screen, sub), nxt in self.transitions.items():
            if screen == self.current and sub.lower() in label.lower():
                return nxt
        return "__none__"

    async def tap_text(self, label, *, wait_ms=6000):
        nxt = await self._match_transition(label)
        if nxt != "__none__":
            self.taps.append(label)
            if nxt is not None:
                self.current = nxt
            return True
        # không có chuyển cảnh: chỉ thành công nếu label hiển thị trên màn hiện tại
        present = any(label.lower() in n.label.lower() for n in self.screens[self.current])
        if present:
            self.taps.append(label)
        return present

    async def tap(self, selector, *, wait_ms=6000, timeout=None):
        label = selector.split("=", 1)[1] if "=" in selector else selector
        return await self.tap_text(label, wait_ms=wait_ms)

    async def tap_desc(self, desc, *, wait_ms=6000):
        return await self.tap_text(desc, wait_ms=wait_ms)

    async def tap_label(self, label, *, wait_ms=6000):
        return await self.tap_text(label, wait_ms=wait_ms)

    async def app_foreground(self):
        return self.foreground

    async def launch_app(self):
        self.foreground = True


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


UTIL_LIST = _nodes(["Danh sách tiện ích", "Sân cầu lông", "Sân Tennis"])
DATE_SCREEN = _nodes(["Chọn thời gian", "27", "28", "08:00 - 10:00", "10:00 - 12:00"])
COURT_SCREEN = _nodes(["Chọn vị trí", "Tonkin", "S1", "VHSMC_CL09"])
CONFIRM_SCREEN = _nodes(["Xác nhận đặt sân", "Tiếp tục", "Xác nhận"])
SUCCESS_SCREEN = _nodes(["Chi tiết đặt lịch",
                         "Sân cầu lông\nMã đặt lịch\n2465908\nMã giao dịch\n5601755\nThời gian"])
OUT_OF_WINDOW = _nodes(["Thông báo",
                        "Ban quản lý chỉ nhận đăng ký Sân cầu lông từ 08:30 đến 17:30 mỗi ngày",
                        "Đóng"])
QUOTA_SCREEN = _nodes(["Thông báo", "Căn hộ đã hết hạn mức đăng ký tiện ích cho phép", "Đóng"])


class UiBookingHappyPath(unittest.TestCase):
    def test_full_success_flow(self):
        target = Target(utility_id=78, date="2026-10-28", want_hours=["08:00"],
                        area_names=["S1"], court_codes=["VHSMC_CL09"])
        transitions = {
            ("list", "Sân cầu lông"): "date",
            ("date", "28"): "date",            # chọn ngày, ở lại màn
            ("date", "08:00"): "date",         # chọn giờ
            ("date", "Tiếp tục"): "court",
            ("court", "VHSMC_CL09"): "court",
            ("court", "Tiếp tục"): "confirm",
            ("confirm", "Xác nhận"): "success",
        }
        screens = {"list": UTIL_LIST, "date": DATE_SCREEN, "court": COURT_SCREEN,
                   "confirm": CONFIRM_SCREEN, "success": SUCCESS_SCREEN}
        d = FakeDriver(screens, transitions, "list")
        res = run(UiBooking(d, target).attempt(1))
        self.assertTrue(res.success, res.message)
        self.assertEqual(res.transaction_id, "5601755")
        self.assertIn("2465908", res.message)
        self.assertIn("Sân cầu lông", d.taps)
        self.assertIn("VHSMC_CL09", d.taps)

    def test_out_of_window_is_retryable(self):
        target = Target(date="2026-10-28", want_hours=["08:00"], area_names=["S1"])
        transitions = {("list", "Sân cầu lông"): "blocked"}
        screens = {"list": UTIL_LIST, "blocked": OUT_OF_WINDOW}
        d = FakeDriver(screens, transitions, "list")
        res = run(UiBooking(d, target).attempt(1))
        self.assertFalse(res.success)
        self.assertTrue(res.retryable)
        self.assertIn("08:30", res.message)

    def test_quota_exhausted_is_hard_stop(self):
        target = Target(date="2026-10-28", want_hours=["08:00"],
                        area_names=["S1"], court_codes=["VHSMC_CL09"])
        transitions = {
            ("list", "Sân cầu lông"): "date",
            ("date", "28"): "date", ("date", "08:00"): "date", ("date", "Tiếp tục"): "court",
            ("court", "VHSMC_CL09"): "court", ("court", "Tiếp tục"): "confirm",
            ("confirm", "Xác nhận"): "quota",
        }
        screens = {"list": UTIL_LIST, "date": DATE_SCREEN, "court": COURT_SCREEN,
                   "confirm": CONFIRM_SCREEN, "quota": QUOTA_SCREEN}
        d = FakeDriver(screens, transitions, "list")
        res = run(UiBooking(d, target).attempt(1))
        self.assertFalse(res.success)
        self.assertFalse(res.retryable)
        self.assertIn("hạn mức", res.message)


class ExtractAfterTests(unittest.TestCase):
    def test_extract_multiline_node(self):
        from app.ui_booking import _extract_after
        texts = ["Sân cầu lông\nMã đặt lịch\n2465908\nMã giao dịch\n5601755\nThời gian"]
        self.assertEqual(_extract_after(texts, "Mã đặt lịch"), "2465908")
        self.assertEqual(_extract_after(texts, "Mã giao dịch"), "5601755")
        self.assertIsNone(_extract_after(texts, "Không có"))


if __name__ == "__main__":
    unittest.main()
