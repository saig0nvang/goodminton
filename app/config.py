"""Lưu & đọc cấu hình cục bộ: tài khoản, sân/khung giờ mục tiêu, giờ bắn.

Mật khẩu được mã hoá bằng Fernet với key sinh cục bộ (`.secret.key`). Đây chỉ là bảo vệ
nhẹ để không lưu mật khẩu thô trong file JSON — KHÔNG commit `config.json` và `.secret.key`.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path

from cryptography.fernet import Fernet


def _only_known(cls, data: dict) -> dict:
    """Lọc dict chỉ giữ các key là field của dataclass — bỏ qua field cũ/lạ để tương thích."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in (data or {}).items() if k in names}


def _migrate_sniper(data: dict) -> dict:
    """700ms là mặc định cũ của fire_bias_ms (UI không cho chỉnh) -> chuyển sang mặc định mới."""
    if data.get("fire_bias_ms") == 700:
        data["fire_bias_ms"] = 50
    return data


def compute_schedule(open_time: str = "08:30", bias_ms: int = 50, now=None) -> tuple[str, str]:
    """Tự tính (fire_at_iso, play_date) theo quy tắc mặc định của hệ thống:
    mở lúc `open_time` hàng ngày, đặt HÔM NAY cho slot NGÀY MAI.

    - fire_date = hôm nay nếu giờ hiện tại < open_time, ngược lại = ngày mai (mốc 8:30 kế tiếp).
    - fire_at   = fire_date lúc open_time (+ bias_ms).
    - play_date = fire_date + 1 ngày (slot đăng ký được là hôm sau ngày bắn).
    """
    from datetime import datetime, timedelta, timezone
    vn = timezone(timedelta(hours=7))
    now = now or datetime.now(vn)
    hh, mm = (int(x) for x in open_time.split(":"))
    today_open = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    fire_open = today_open if now < today_open else today_open + timedelta(days=1)
    fire_at = fire_open + timedelta(milliseconds=bias_ms)
    play_date = (fire_open + timedelta(days=1)).strftime("%Y-%m-%d")
    return fire_at.isoformat(), play_date


def pending_dates(dates: list[str], now=None) -> list[str]:
    """Ngày chơi còn đặt được: sau hôm nay (giờ VN), đúng dạng YYYY-MM-DD, bỏ trùng, tăng dần."""
    from datetime import date, datetime, timedelta, timezone
    today = (now or datetime.now(timezone(timedelta(hours=7)))).date()
    out = set()
    for d in dates:
        try:
            if date.fromisoformat(d) > today:
                out.add(d)
        except (TypeError, ValueError):
            pass
    return sorted(out)


def compute_fire_at(play_date: str, open_time: str, days_ahead: int, bias_ms: int) -> str:
    """Tính giờ bắn ISO từ: ngày chơi, giờ mở đăng ký, đặt-trước-N-ngày, lệch bias.

    Giờ bắn = (ngày chơi − days_ahead) tại open_time (+ bias_ms), múi giờ +07:00.
    Vd: chơi 2026-07-10, mở 08:30, days_ahead=1, bias 700ms -> 2026-07-09T08:30:00.700+07:00.
    """
    from datetime import datetime, timedelta, timezone
    y, m, d = (int(x) for x in play_date.split("-"))
    hh, mm = (int(x) for x in open_time.split(":"))
    vn = timezone(timedelta(hours=7))
    fire_day = datetime(y, m, d, hh, mm, 0, tzinfo=vn) - timedelta(days=days_ahead)
    fire_day = fire_day + timedelta(milliseconds=bias_ms)
    return fire_day.isoformat()

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
KEY_PATH = ROOT / ".secret.key"


def _fernet() -> Fernet:
    if KEY_PATH.exists():
        key = KEY_PATH.read_bytes()
    else:
        key = Fernet.generate_key()
        KEY_PATH.write_bytes(key)
    return Fernet(key)


@dataclass
class Account:
    phone: str
    password_enc: str = ""  # ciphertext; dùng set_password/get_password để thao tác

    def set_password(self, raw: str) -> None:
        self.password_enc = _fernet().encrypt(raw.encode()).decode()

    def get_password(self) -> str:
        if not self.password_enc:
            return ""
        return _fernet().decrypt(self.password_enc.encode()).decode()


@dataclass
class Target:
    """Mục tiêu đặt sân (mô hình theo API Vinhomes — xem docs/api_notes.md)."""
    utility_id: int = 78             # 78 = sân cầu lông (CL) tại Vinhomes Smart City
    date: str = ""                   # ngày cần đặt, YYYY-MM-DD
    # Giờ bắt đầu khung ưu tiên, "HH:MM", thử theo thứ tự (vd ["18:00","16:00"]).
    want_hours: list[str] = field(default_factory=list)
    # Lọc theo TÊN khu/sân chứa chuỗi này (không phân biệt hoa thường), vd ["Tonkin"].
    # Trống = mọi khu.
    area_names: list[str] = field(default_factory=list)
    # Ưu tiên mã sân cụ thể (vd ["VHSMC_CL03"]); để trống = nhận bất kỳ sân trống.
    court_codes: list[str] = field(default_factory=list)
    # Hàng đợi nhiều ngày chơi (YYYY-MM-DD). Mỗi ngày bắn lúc open_time của hôm trước; xong
    # ngày nào (đặt được hay không) thì bỏ khỏi hàng đợi. `date` = ngày kế tiếp sẽ bắn.
    dates: list[str] = field(default_factory=list)
    # Cài riêng theo ngày: {"YYYY-MM-DD": {"want_hours": [...], "area_names": [...]}}, chỉ có
    # khi người dùng chỉnh riêng. Ngày không có ở đây (hoặc thiếu key) dùng giá trị chung ở trên.
    overrides: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.dates and self.date:
            self.dates = [self.date]   # cấu hình cũ chỉ có 1 ngày

    def for_date(self, day: str) -> "Target":
        """Mục tiêu của MỘT ngày: cài riêng của ngày đó (nếu có) đè lên cài chung."""
        o = self.overrides.get(day, {})
        return Target(
            utility_id=self.utility_id, date=day,
            want_hours=list(o.get("want_hours", self.want_hours)),
            area_names=list(o.get("area_names", self.area_names)),
            court_codes=list(self.court_codes),
        )


@dataclass
class SniperSettings:
    fire_at_iso: str = ""            # thời điểm bắn (tự tính)
    auto_schedule: bool = True      # True = tự tính "8:30 gần nhất, đặt cho hôm sau" theo giờ hiện tại
    open_time: str = "08:30"        # giờ mở đăng ký hàng ngày "HH:MM" (giờ VN)
    days_ahead: int = 1             # (chế độ ngày thủ công) đặt trước mấy ngày
    # Lệch trễ so với open_time. Từng là 700ms vì đo giờ server chỉ chính xác ±1s; nay đo
    # chính xác ~nửa RTT (timesync.measure_offset_precise) nên chỉ cần trễ chút để không vào
    # trước giờ mở — vào hàng chờ của server sớm hơn (2026-10-29: chuỗi đặt mất 11s lúc 08:30).
    # Lỡ sớm thì nhận 1059 và thử lại sau 0,15s.
    fire_bias_ms: int = 50
    lead_ms: int = 0                # bắt đầu bắn sớm trước T-0 bao nhiêu ms
    burst_window_ms: int = 15000    # tổng cửa sổ bắn tối đa
    burst_interval_ms: int = 850    # khoảng cách giữa 2 phát (giãn để né rate-limit per-endpoint)
    max_attempts: int = 3           # trần số phát (khớp ngân sách 3 request/endpoint/60s)
    # Rate-limit thật: 3 request/endpoint/60s (docs/api_notes.md mục 4c). TỔNG số lệnh POST
    # /booking trong 1 phiên bắn không được vượt số này, nếu không server trả "chỉ được đặt
    # một tiện ích trong vòng 60s" và phá hỏng phần còn lại của cửa sổ bắn.
    book_budget: int = 3
    # Đợt thử muộn sau phát T+0 thất bại (docs/decisions.md #010): chờ `late_retry_after_s` kể
    # từ khi phát trước kết thúc (cửa sổ rate-limit 60s đã sạch) rồi xem lại từ đầu -> ticket-info
    # -> book. 3/12 sân 18:00 còn trống ở T+74,7s và đặt được. Đợt 2 chỉ chạy khi đợt 1 thấy sân
    # trống mà không đặt được. 0 = tắt. Owner đã bác "canh sân nhả" kéo dài -> giữ vài phút.
    late_waves: int = 2
    # Một phát duy nhất (owner 3/12: "Chỉ một phát duy nhất", docs/decisions.md #012): xem sân +
    # ticket-info từ T+0, book ĐÚNG 1 lần ở T+single_book_at_s (giờ server), không đợt muộn. Lúc 08:30
    # mọi lệnh book trong ~12s đầu đều 930, nhiều lần là 930 giả. False = đường cũ (burst + đợt muộn).
    single_shot: bool = True
    single_book_at_s: float = 13.0
    # #013 (owner 4/12 chọn (a)+(b)): xem lại khu ưu tiên ở T+single_refresh_at_s, kín thì sang khu kế,
    # rồi ticket-info lại sân sẽ book (A23). 0 hoặc ≥ single_book_at_s = tắt (về đúng #012).
    single_refresh_at_s: float = 9.5
    # Xem lại sân ngay sau lệnh book để biết 930 thật hay giả (chỉ ghi log, không đổi kết quả).
    single_check_after_book: bool = True
    # #014 (chỉ đo, không thêm lệnh book): sau lệnh book xem mọi khu mỗi ~1s tới T+single_watch_until_s
    # để biết từng sân chuyển KÍN lúc nào (0 = tắt). single_poll_before: xem thêm các khu khác TRƯỚC
    # giờ xem lại — mặc định tắt tới khi chạy khô với server thật.
    single_watch_until_s: float = 60.0
    single_poll_before: bool = False
    # #015: hạn chót chờ ticket-info trước lệnh book (giây sau T-0). 0 = mốc book + 5s (như #012–#014).
    single_gate_deadline_s: float = 0.0
    # #016 (owner 14/12: "đồng ý, tool làm như tôi"): lệnh book bị 930/1321 mà xem lại sân còn trống thì
    # xem -> ticket-info -> book lại như owner bấm tay; dừng khi đặt được, mọi sân đã chọn kín, đủ
    # single_max_books lệnh, hoặc quá T+single_retry_until_s. single_max_books=1 = một lệnh như #012–#015.
    # 120 lệnh / T+180s: trần an toàn, không phải nhịp. Sân từng còn trống tới T+57 (5/12) và T+75 (3/12,
    # lần duy nhất tool đặt được); hết nghẽn tool gửi ~1 lệnh/giây nên trần 30 cũ hết ở ~T+45 (review 14/12).
    single_max_books: int = 120
    single_retry_until_s: float = 180.0
    # > 0: sau một lệnh 930, book lại ngay cùng sân chừng này lần bằng quyền book đang có (không xem lại)
    # rồi mới đi một vòng xem -> ticket-info -> book. Mặc định TẮT (chờ owner quyết; A20 mới đo lúc vắng).
    single_fast_rebooks: int = 0
    # > 0 (và single_fast_rebooks > 0): trước T+single_fast_until_s chỉ book lại ngay, không xem lại
    # (đoạn nghẽn đầu phiên một vòng xem -> ticket-info mất 5–8s: 5/12). Hết cửa sổ: xem lại rồi về nhịp thường.
    single_fast_until_s: float = 0.0
    # #017: > 0 = BẤM DỒN chừng này lệnh book/giây vào cùng một sân bằng quyền book đang có, gửi chồng
    # nhau; ngoài cửa sổ single_fast_until_s thì 5s xem lại sân một lần. 0 = tắt (nhịp #016).
    single_burst_rate: float = 0.0
    # #017 canh sân nhả: "HH:MM" giờ VN, vd "17:29". Phát 08:30 không đặt được thì tới giờ này, cứ
    # release_watch_period_s giây xem -> ticket-info -> book từng sân đã chọn kể cả khi hiện KÍN (sân vừa
    # có người hủy còn hiện KÍN ~2 phút nhưng book được, A31). Đặt được thì GIỮ vé. "" = tắt.
    release_watch_until: str = ""
    release_watch_period_s: float = 30.0
    late_retry_after_s: float = 61.0
    # True = lúc bắn GỌI booking-time + places LIVE để lấy đúng timeConstraintId/placeId +
    # trạng thái trống THẬT từ server rồi mới POST (giống app). False = đút mã cứng (0 API,
    # nhanh hơn nhưng RỦI RO: mã 18:00->591 chưa kiểm chứng, và đặt mù không biết sân trống).
    # Bằng chứng 2026-07-11: đút mã cứng bị 930 "hết chỗ" OAN dù slot còn trống (đặt tay qua
    # app OK ngay sau đó) -> để MẶC ĐỊNH True. Slot 18:00 không bị tranh tốc độ nên +400ms
    # resolve live không ảnh hưởng.
    live_resolve: bool = True
    # ⚠️ MẶC ĐỊNH TẮT — đã thử 2026-10-27 và KHÔNG dùng được: bỏ booking-time/places để đi
    # thẳng phễu làm server trả 1321. Server YÊU CẦU cả chuỗi giống app (booking-time →
    # places → ticket-info → total-point) như "bằng chứng đã xem slot"; thiếu call nào ở đầu
    # chuỗi -> ticket-info/book bị gắn cờ "thao tác bất thường". Giữ cờ + code để tài liệu
    # hoá; nếu bật, có live-fallback nên phát sau vẫn đặt được (chỉ phí phát đầu). Xem booking.py.
    fast_path: bool = False
    # Đánh dấu "đã hẹn giờ" để khôi phục lịch nếu tiến trình bị restart (xem app/main.py).
    armed: bool = False
    # Cách đặt sân:
    #   "http" = POST thẳng API (hiện gặp 1321; nguyên nhân chưa xác nhận bằng capture).
    #   "ui"   = LÁI APP THẬT trên emulator qua accessibility CLI (chậm hơn nhưng app tự
    #            kèm attestation nên KHÔNG dính 1321). Xem app/ui_booking.py + api_notes 4.
    mode: str = "http"


@dataclass
class AppConfig:
    account: Account = field(default_factory=lambda: Account(phone=""))
    target: Target = field(default_factory=Target)
    sniper: SniperSettings = field(default_factory=SniperSettings)
    # Header "device-id" mà app thật gửi kèm mọi request (dạng ANDROID_ID, 16 hex).
    # Sinh 1 lần và giữ cố định cho tài khoản này.
    device_id: str = field(default_factory=lambda: secrets.token_hex(8))
    # Tuỳ chọn: ép vh.vinhomes.vn phân giải về IP này (bỏ qua DNS máy nếu DNS trỏ sai/chết).
    # Để trống = dùng DNS hệ thống. Xem app/client.py::pin_host.
    resolve_ip: str = ""
    # "dart" = measured APK TLS profile; "chrome" = Chrome profile;
    # "native" = httpx/OpenSSL HTTP/1.1.
    # HTTP/1.1 khớp giao thức app; OpenSSL không có cùng TLS fingerprint với Dart.
    transport: str = "dart"
    # Optional SDK header source. "android" requires an already running APK/emulator,
    # but performs no UI interaction; the tool submits the HTTP booking itself.
    booking_tokens: str = "none"

    # ---- persistence ----
    @classmethod
    def load(cls) -> "AppConfig":
        if not CONFIG_PATH.exists():
            return cls()
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return cls(
            account=Account(**_only_known(Account, raw.get("account", {"phone": ""}))),
            target=Target(**_only_known(Target, raw.get("target", {}))),
            sniper=SniperSettings(**_migrate_sniper(_only_known(SniperSettings, raw.get("sniper", {})))),
            device_id=raw.get("device_id") or secrets.token_hex(8),
            resolve_ip=raw.get("resolve_ip", ""),
            transport=raw.get("transport", "dart"),
            booking_tokens=raw.get("booking_tokens", "none"),
        )

    def save(self) -> None:
        CONFIG_PATH.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
