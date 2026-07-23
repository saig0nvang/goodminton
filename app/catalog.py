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

# Mã lỗi nghiệp vụ đã gặp (docs/api_notes.md)
QUOTA_EXCEEDED_CODE = 1102     # "Căn hộ đã hết hạn mức đăng ký tiện ích cho phép."


class ApiError(Exception):
    def __init__(self, status: int, code, message: str):
        super().__init__(f"[{status}] code={code}: {message}")
        self.status = status
        self.code = code
        self.message = message


def booking_date_ms(date_str: str) -> int:
    """YYYY-MM-DD -> epoch ms tại 12:00 trưa GMT+7 của ngày đó.

    Server chỉ dùng bookingDate để xác định NGÀY; chọn giữa trưa để không lệch ngày do
    timezone. Dùng cùng giá trị này cho cả booking-time query lẫn request đặt.
    """
    y, m, d = (int(x) for x in date_str.split("-"))
    dt = datetime(y, m, d, 12, 0, 0, tzinfo=VN_TZ)
    return int(dt.timestamp() * 1000)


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


class Catalog:
    def __init__(self, client: httpx.AsyncClient, auth: Auth):
        self.client = client
        self.auth = auth

    async def _get(self, path: str, params: dict | None = None):
        resp = await self.client.get(path, params=params, headers=self.auth.auth_headers())
        if resp.status_code != 200:
            try:
                j = resp.json()
                raise ApiError(resp.status_code, j.get("code"), j.get("message") or "")
            except ValueError:
                raise ApiError(resp.status_code, None, resp.text[:200])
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

    def resolve_options_fast(
        self,
        utility_id: int,
        date_str: str,
        want_hours: list[str],
        area_names: list[str],
        court_codes: list[str] | None = None,
    ) -> list[BookingOption] | None:
        """Resolve HOÀN TOÀN KHÔNG GỌI API — dùng mapping cố định đã đo thật (classifyId,
        timeConstraintId, placeId đều không đổi theo ngày, xem docs/api_notes.md mục 4b/4e).

        Trả về None nếu want_hours/area_names có giá trị KHÔNG nằm trong mapping đã biết
        (khi đó gọi resolve_options() bản đầy đủ như cũ để an toàn — có thể Vinhomes thêm
        khu/giờ mới chưa cập nhật vào KNOWN_*).

        Đây là đường NHANH NHẤT: bỏ qua booking-time + classifies + places, đi thẳng vào
        book() — chỉ còn ĐÚNG 1 lệnh gọi API (đặt sân) trong toàn bộ đường găng lúc bắn.
        Đánh đổi: không biết trước sân có trống hay không (places bị bỏ qua) — nhưng bản
        thân book() vẫn trả lỗi "hết chỗ" bình thường nếu vậy, không mất gì.
        """
        area_lc = [a.lower() for a in area_names]
        if not all(a in KNOWN_TIME_CONSTRAINT_IDS for a in want_hours):
            return None
        if not all(a in KNOWN_PLACE_IDS for a in area_lc):
            return None

        bdate = booking_date_ms(date_str)
        options: list[BookingOption] = []
        for hour in want_hours:
            tc_id = KNOWN_TIME_CONSTRAINT_IDS[hour]
            for area in area_lc:
                places = list(KNOWN_PLACE_IDS[area])
                if court_codes:
                    pref = {c: i for i, c in enumerate(court_codes)}
                    places.sort(key=lambda pc: pref.get(pc[1], len(court_codes)))
                for place_id, code in places:
                    options.append(BookingOption(
                        booking_date_ms=bdate, place_id=place_id,
                        time_constraint_id=tc_id, utility_id=utility_id,
                        label=f"{hour} · {code}",
                    ))
        return options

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
        - court_codes: ưu tiên các sân có code này (vd ["VHSMC_CL03"]); None = mọi sân.
        Thứ tự trả về theo ưu tiên want_hours rồi tới court_codes.
        """
        area_lc = [a.lower() for a in (area_names or [])]
        bdate = booking_date_ms(date_str)
        options: list[BookingOption] = []
        frames = await self.time_frames(utility_id, bdate)
        # sắp khung giờ theo ưu tiên want_hours (nếu có)
        if want_hours:
            order = {h: i for i, h in enumerate(want_hours)}
            frames = [f for f in frames if hhmm(f.from_time) in order]
            frames.sort(key=lambda f: order[hhmm(f.from_time)])
        for fr in frames:
            if fr.is_full:
                continue

            # Tối ưu tốc độ: nếu MỌI khu yêu cầu đều có classifyId đã biết trước (cố định,
            # xác nhận qua nhiều khung giờ khác nhau) -> BỎ QUA bước gọi API `classifies`,
            # đi thẳng tới `places`. Giảm 1 round-trip mạng trong đường găng lúc bắn.
            known_ids: list[int] | None = None
            if area_lc:
                ids = [KNOWN_CLASSIFY_IDS.get(a) for a in area_lc]
                if all(i is not None for i in ids):
                    known_ids = ids  # type: ignore[assignment]

            if known_ids is not None:
                classify_ids = known_ids
            else:
                try:
                    cls_list = await self.classifies(utility_id, fr.time_constraint_id, fr.from_time)
                except ApiError as e:
                    # Hết quota là lỗi cấp tài khoản (không riêng khung này) -> báo ngay, dừng.
                    if e.code == QUOTA_EXCEEDED_CODE:
                        raise
                    continue  # lỗi khác ở riêng khung này -> bỏ qua, thử khung khác
                classify_ids = [
                    cl.classify_id for cl in cls_list
                    if not cl.is_full and (not area_lc or any(a in (cl.name or "").lower() for a in area_lc))
                ]

            for classify_id in classify_ids:
                try:
                    places = await self.places(utility_id, classify_id, fr.time_constraint_id, fr.from_time)
                except ApiError as e:
                    if e.code == QUOTA_EXCEEDED_CODE:
                        raise
                    continue
                avail = [p for p in places if not p.is_full]
                if court_codes:
                    pref = {c: i for i, c in enumerate(court_codes)}
                    avail.sort(key=lambda p: pref.get(p.code, len(court_codes)))
                for p in avail:
                    options.append(BookingOption(
                        booking_date_ms=bdate, place_id=p.place_id,
                        time_constraint_id=fr.time_constraint_id, utility_id=utility_id,
                        label=f"{fr.label} · {p.code or p.name}",
                    ))
        return options
