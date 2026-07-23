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


def compute_schedule(open_time: str = "08:30", bias_ms: int = 700, now=None) -> tuple[str, str]:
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


@dataclass
class SniperSettings:
    fire_at_iso: str = ""            # thời điểm bắn (tự tính)
    auto_schedule: bool = True      # True = tự tính "8:30 gần nhất, đặt cho hôm sau" theo giờ hiện tại
    open_time: str = "08:30"        # giờ mở đăng ký hàng ngày "HH:MM" (giờ VN)
    days_ahead: int = 1             # (chế độ ngày thủ công) đặt trước mấy ngày
    fire_bias_ms: int = 700         # lệch trễ so với open_time để tránh bắn trước giờ mở
    lead_ms: int = 0                # bắt đầu bắn sớm trước T-0 bao nhiêu ms
    burst_window_ms: int = 15000    # tổng cửa sổ bắn tối đa
    burst_interval_ms: int = 850    # khoảng cách giữa 2 phát (giãn để né rate-limit per-endpoint)
    max_attempts: int = 5           # trần số phát


@dataclass
class AppConfig:
    account: Account = field(default_factory=lambda: Account(phone=""))
    target: Target = field(default_factory=Target)
    sniper: SniperSettings = field(default_factory=SniperSettings)
    # Header "device-id" mà app thật gửi kèm mọi request (dạng ANDROID_ID, 16 hex).
    # Sinh 1 lần và giữ cố định cho tài khoản này.
    device_id: str = field(default_factory=lambda: secrets.token_hex(8))

    # ---- persistence ----
    @classmethod
    def load(cls) -> "AppConfig":
        if not CONFIG_PATH.exists():
            return cls()
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return cls(
            account=Account(**_only_known(Account, raw.get("account", {"phone": ""}))),
            target=Target(**_only_known(Target, raw.get("target", {}))),
            sniper=SniperSettings(**_only_known(SniperSettings, raw.get("sniper", {}))),
            device_id=raw.get("device_id") or secrets.token_hex(8),
        )

    def save(self) -> None:
        CONFIG_PATH.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
