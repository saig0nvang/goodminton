"""Lấy danh sách tiện ích, khung giờ, khu vực, sân — và resolve thành lựa chọn đặt cụ thể.

Toàn bộ endpoint xác nhận qua mitmproxy — xem docs/api_notes.md mục 2 & 3.

Luồng điều hướng để đặt 1 sân:
  booking-time (khung giờ) -> classifies (khu vực) -> places (sân cụ thể)
Đặt sân cần: bookingDate(ms) + placeId + timeConstraintId + utilityId.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

import httpx

from .auth import Auth

BADMINTON_CODE = "CL"          # mã tiện ích sân cầu lông
BADMINTON_UTILITY_ID = 78      # id tương ứng (khu Vinhomes Smart City) — xác nhận qua capture
VN_TZ = timezone(timedelta(hours=7))

# classifyId (khu vực) CỐ ĐỊNH — xác nhận không đổi qua nhiều khung giờ khác nhau
# (đo thật 2026-07-10). Dùng để BỎ QUA bước gọi API `classifies` khi đã biết khu, giảm 1
# round-trip mạng trong đường găng lúc bắn (mỗi giây đều quý lúc tranh slot).
KNOWN_CLASSIFY_IDS: dict[str, int] = {
    "tonkin": 131,
    "s1": 129,
    "s2": 130,
    "masteri": 306,
    "mik": 262,
}

# timeConstraintId CỐ ĐỊNH theo giờ-trong-ngày — xác nhận giống hệt nhau qua 2 ngày khác
# nhau (2026-07-11 và 2026-07-12). Dùng để BỎ QUA bước gọi API `booking-time`.
KNOWN_TIME_CONSTRAINT_IDS: dict[str, int] = {
    "06:00": 586, "08:00": 587, "10:00": 588, "14:00": 589,
    "16:00": 590, "18:00": 591, "20:00": 592,
}

# placeId (sân cụ thể) CỐ ĐỊNH theo khu — xác nhận qua nhiều ngày/giờ khác nhau
# (2026-07-10). Dùng để BỎ QUA bước gọi API `places`. Mỗi khu có 1-2 sân.
KNOWN_PLACE_IDS: dict[str, list[tuple[int, str]]] = {
    "tonkin": [(829, "VHSMC_CL06")],
    "s1": [(825, "VHSMC_CL10"), (826, "VHSMC_CL09")],
    "s2": [(827, "VHSMC_CL08"), (828, "VHSMC_CL07")],
    "masteri": [(1453, "VHSMC_CL04"), (1454, "VHSMC_CL03")],
    "mik": [(1370, "VHSMC_CL05")],
}

# placeUtilityId cố định theo từng SÂN (code) — đo thật 2026-10-27, không đổi theo ngày.
# Cần cho ticket-info "đón đầu" (booking.make_resolve_book_attempt) gửi trước khi `places` trả
# về. Thiếu sân nào -> sân đó không đón đầu được, vẫn đi phễu thường (an toàn nếu Vinhomes
# thêm sân mới).
KNOWN_PLACE_UTILITY_IDS: dict[str, int] = {
    "VHSMC_CL06": 652,                       # Tonkin
    "VHSMC_CL10": 648, "VHSMC_CL09": 649,    # S1
    "VHSMC_CL08": 650, "VHSMC_CL07": 651,    # S2
    "VHSMC_CL04": 1503, "VHSMC_CL03": 1504,  # Masteri
    "VHSMC_CL05": 1345,                       # MIK
}

# Mã lỗi nghiệp vụ đã gặp (docs/api_notes.md)
QUOTA_EXCEEDED_CODE = 1102     # "Căn hộ đã hết hạn mức đăng ký tiện ích cho phép."


class ApiError(Exception):
    def __init__(self, status: int, code, message: str):
        super().__init__(f"[{status}] code={code}: {message}")
        self.status = status
        self.code = code
        self.message = message


def is_hard_api_error(e: ApiError) -> bool:
    """Lỗi cấp tài khoản/phiên (không riêng một khung giờ) -> thử khung khác cũng vô ích."""
    return e.code in {QUOTA_EXCEEDED_CODE, 1321, 1059} or e.status in {401, 403, 429}


def booking_date_ms(date_str: str) -> int:
    """YYYY-MM-DD -> epoch ms tại 12:00 trưa GMT+7 của ngày đó.

    Server chỉ dùng bookingDate để xác định NGÀY; chọn giữa trưa để không lệch ngày do
    timezone. Dùng cùng giá trị này cho cả booking-time query lẫn request đặt.
    """
    y, m, d = (int(x) for x in date_str.split("-"))
    dt = datetime(y, m, d, 12, 0, 0, tzinfo=VN_TZ)
    return int(dt.timestamp() * 1000)


def court_rank(code: str, wanted: list[str]) -> int | None:
    """Vị trí ưu tiên của sân `code` trong danh sách mã sân người dùng nhập, None = không khớp.
    Không phân biệt hoa/thường và chấp nhận viết tắt: "cl06" khớp "VHSMC_CL06"."""
    code = (code or "").upper()
    for i, w in enumerate(wanted):
        w = w.strip().upper()
        if w and (code == w or code.endswith("_" + w)):
            return i
    return None


def slot_frame_guess(date_str: str, hour: str) -> "TimeFrame | None":
    """Khung giờ dựng từ ID cố định (KNOWN_TIME_CONSTRAINT_IDS) — để gọi `places` ngay, song
    song với `booking-time`, không chờ nó trả về. None nếu giờ chưa có trong mapping."""
    tc_id = KNOWN_TIME_CONSTRAINT_IDS.get(hour)
    if tc_id is None:
        return None
    y, m, d = (int(x) for x in date_str.split("-"))
    hh, mm = (int(x) for x in hour.split(":"))
    start = int(datetime(y, m, d, hh, mm, tzinfo=VN_TZ).timestamp() * 1000)
    hours = 1 if hour == "20:00" else 2     # khung cuối ngày chỉ 20:00-21:00
    return TimeFrame(tc_id, start, start + hours * 3600 * 1000, False)


def hhmm(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, VN_TZ).strftime("%H:%M")


@dataclass
class Facility:
    id: str
    code: str
    name: str
    require_captcha: bool
    max_days_reservation: int | None


@dataclass
class TimeFrame:
    time_constraint_id: int
    from_time: int      # epoch ms
    to_time: int        # epoch ms
    is_full: bool

    @property
    def label(self) -> str:
        return f"{hhmm(self.from_time)}-{hhmm(self.to_time)}"


@dataclass
class Classify:
    classify_id: int
    place_utility_id: int
    name: str
    is_full: bool


@dataclass
class Place:
    place_id: int
    place_utility_id: int
    code: str
    name: str
    is_full: bool


@dataclass
class BookingOption:
    """Một lựa chọn đặt cụ thể đã resolve xong ID — chỉ việc POST."""
    booking_date_ms: int
    place_id: int
    time_constraint_id: int
    utility_id: int
    label: str          # mô tả người đọc: "14:00-16:00 · VHSMC_CL03"
    # placeUtilityId (khác placeId) — cần cho call ticket-info trong "phễu" trước khi đặt.
    # 0 = chưa biết -> sẽ bỏ ticket-info (rủi ro 1321).
    place_utility_id: int = 0


class Catalog:
    def __init__(self, client: httpx.AsyncClient, auth: Auth):
        self.client = client
        self.auth = auth

    async def _get(self, path: str, params: dict | None = None):
        resp = await self.client.get(path, params=params, headers=self.auth.auth_headers())
        if resp.status_code != 200:
            try:
                j = resp.json()
            except ValueError:
                raise ApiError(resp.status_code, None, resp.text[:200])
            code = j.get("code")
            if isinstance(code, str) and code.isdigit():
                code = int(code)            # server có lúc trả mã dạng chuỗi
            raise ApiError(resp.status_code, code, j.get("message") or "")
        return resp.json()["data"]

    async def list_facilities(self) -> list[Facility]:
        items = await self._get("/utility/v0/utility")
        return [
            Facility(
                id=str(it["id"]), code=it["code"], name=it.get("name", ""),
                require_captcha=bool(it.get("requireCaptcha", False)),
                max_days_reservation=it.get("maxNumberOfDaysReservation"),
            )
            for it in items
        ]

    async def time_frames(self, utility_id: int, booking_date_ms_: int) -> list[TimeFrame]:
        items = await self._get(
            f"/utility/v0/utility/{utility_id}/booking-time",
            {"bookingDate": booking_date_ms_},
        )
        return [
            TimeFrame(
                time_constraint_id=it["id"], from_time=it["fromTime"],
                to_time=it["toTime"], is_full=bool(it.get("isFull", False)),
            )
            for it in items
        ]

    async def classifies(self, utility_id: int, time_constraint_id: int, from_time: int) -> list[Classify]:
        items = await self._get(
            f"/utility/v0/utility/{utility_id}/classifies",
            {"timeConstraintId": time_constraint_id, "monthlyTicket": "false", "fromTime": from_time},
        )
        return [
            Classify(
                classify_id=it["id"], place_utility_id=it.get("placeUtilityId"),
                name=it.get("name", ""), is_full=bool(it.get("isFull", False)),
            )
            for it in items
        ]

    async def places(self, utility_id: int, classify_id: int, time_constraint_id: int, from_time: int) -> list[Place]:
        items = await self._get(
            f"/utility/v0/utility/{utility_id}/places",
            {"classifyId": classify_id, "fromTime": from_time,
             "timeConstraintId": time_constraint_id, "monthlyTicket": "false"},
        )
        return [
            Place(
                place_id=it["id"], place_utility_id=it.get("placeUtilityId"),
                code=it.get("code", ""), name=it.get("name", ""),
                is_full=bool(it.get("isFull", False)),
            )
            for it in items
        ]

    async def wanted_frames(self, utility_id: int, date_str: str,
                            want_hours: list[str] | None = None) -> list[TimeFrame]:
        """1 lệnh booking-time: các khung giờ còn chỗ, xếp theo thứ tự ưu tiên want_hours."""
        frames = await self.time_frames(utility_id, booking_date_ms(date_str))
        if want_hours:
            order = {h: i for i, h in enumerate(want_hours)}
            frames = [f for f in frames if hhmm(f.from_time) in order]
            frames.sort(key=lambda f: order[hhmm(f.from_time)])
        return [f for f in frames if not f.is_full]

    async def classify_ids_for(self, utility_id: int, frame: TimeFrame,
                               area_names: list[str] | None = None) -> list[int]:
        """Các khu (classifyId) cần xem trong một khung giờ.

        Tối ưu tốc độ: nếu MỌI khu yêu cầu đều có classifyId đã biết trước (cố định, xác
        nhận qua nhiều khung giờ khác nhau) -> BỎ QUA bước gọi API `classifies`, đi thẳng
        tới `places`. Giảm 1 round-trip mạng trong đường găng lúc bắn."""
        area_lc = [a.lower() for a in (area_names or [])]
        if area_lc:
            ids = [KNOWN_CLASSIFY_IDS.get(a) for a in area_lc]
            if all(i is not None for i in ids):
                return ids  # type: ignore[return-value]
        cls_list = await self.classifies(utility_id, frame.time_constraint_id, frame.from_time)
        return [
            cl.classify_id for cl in cls_list
            if not cl.is_full and (not area_lc or any(a in (cl.name or "").lower() for a in area_lc))
        ]

    async def frame_options(self, utility_id: int, date_str: str, frame: TimeFrame, classify_id: int,
                            court_codes: list[str] | None = None) -> list[BookingOption]:
        """1 lệnh places: các sân còn trống của một khu trong một khung giờ. Có `court_codes` thì
        CHỈ giữ sân khớp, xếp theo thứ tự ưu tiên đã nhập."""
        places = await self.places(utility_id, classify_id, frame.time_constraint_id, frame.from_time)
        avail = [p for p in places if not p.is_full]
        if court_codes:
            avail = [p for p in avail if court_rank(p.code, court_codes) is not None]
            avail.sort(key=lambda p: court_rank(p.code, court_codes))
        bdate = booking_date_ms(date_str)
        return [
            BookingOption(
                booking_date_ms=bdate, place_id=p.place_id,
                time_constraint_id=frame.time_constraint_id, utility_id=utility_id,
                label=f"{frame.label} · {p.code or p.name}",
                place_utility_id=p.place_utility_id,
            )
            for p in avail
        ]

    async def resolve_options(
        self,
        utility_id: int,
        date_str: str,
        want_hours: list[str] | None = None,
        court_codes: list[str] | None = None,
        area_names: list[str] | None = None,
    ) -> list[BookingOption]:
        """Duyệt khung giờ -> khu vực -> sân, trả về các lựa chọn đặt cụ thể (chưa full).

        - want_hours: lọc theo giờ bắt đầu "HH:MM" (vd ["18:00","16:00"]); None = tất cả.
        - area_names: chỉ lấy khu (classify) có TÊN chứa 1 trong các chuỗi này (vd
          ["Tonkin"], không phân biệt hoa thường); None = mọi khu.
        - court_codes: CHỈ lấy các sân có code này, theo thứ tự (vd ["VHSMC_CL03"], "cl03" cũng
          được); None = mọi sân.
        Thứ tự trả về theo ưu tiên want_hours rồi tới court_codes.
        """
        options: list[BookingOption] = []
        for fr in await self.wanted_frames(utility_id, date_str, want_hours):
            try:
                classify_ids = await self.classify_ids_for(utility_id, fr, area_names)
            except ApiError as e:
                # Hết quota là lỗi cấp tài khoản (không riêng khung này) -> báo ngay, dừng.
                if is_hard_api_error(e):
                    raise
                continue  # lỗi khác ở riêng khung này -> bỏ qua, thử khung khác
            for classify_id in classify_ids:
                try:
                    options += await self.frame_options(utility_id, date_str, fr, classify_id, court_codes)
                except ApiError as e:
                    if is_hard_api_error(e):
                        raise
                    continue
        return options

    async def ticket_info(self, booking_date_ms_: int, place_utility_id: int, time_constraint_id: int):
        """GET ticket-info — 1 trong 2 call "phễu" app luôn gọi NGAY TRƯỚC khi đặt. Thiếu nó
        (và total-point) thì POST booking bị server trả 1321 "thao tác bất thường"
        (xác nhận 2026-10-27 bằng capture app thật — xem docs/api_notes.md mục 4·0)."""
        return await self._get(
            "/utility/v0/utility/ticket-info",
            {"bookingDate": booking_date_ms_, "placeUtilityId": place_utility_id,
             "timeConstraintId": time_constraint_id},
        )

    async def total_point(self):
        """GET total-point — call "phễu" thứ 2 app gọi trước khi đặt (xem ticket_info)."""
        return await self._get("/payment/v0/vinclub/total-point")
