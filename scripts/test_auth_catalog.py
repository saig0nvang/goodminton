"""Test login + lấy danh sách tiện ích thật với server Vinhomes.

Chỉ in kết quả AN TOÀN (thành công/thất bại, mã/tên tiện ích) — không bao giờ in
token hay mật khẩu. Đọc tài khoản từ config.json đã lưu qua Web UI.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import AppConfig
from app.client import make_client
from app.auth import Auth
from app.catalog import Catalog


async def main():
    cfg = AppConfig.load()
    if not cfg.account.phone or not cfg.account.password_enc:
        print("CHUA CO TAI KHOAN trong config.json")
        return

    async with make_client(headers={"device-id": cfg.device_id}) as http:
        auth = Auth(http, cfg.account.phone, cfg.account.get_password())
        try:
            await auth.login()
            print("LOGIN: OK (nhan duoc accessToken)")
        except Exception as e:
            print(f"LOGIN: THAT BAI - {type(e).__name__}: {e}")
            return

        catalog = Catalog(http, auth)
        try:
            facilities = await catalog.list_facilities()
            print(f"DANH SACH TIEN ICH: {len(facilities)} muc")
            for f in facilities:
                print(f"  - code={f.code!r} id={f.id} requireCaptcha={f.require_captcha} maxDays={f.max_days_reservation}")
            badminton = await catalog.find_badminton()
            if badminton:
                print(f"SAN CAU LONG (CL): id={badminton.id} tim thay OK")
            else:
                print("SAN CAU LONG (CL): KHONG TIM THAY trong danh sach")
        except Exception as e:
            print(f"CATALOG: THAT BAI - {type(e).__name__}: {e}")


asyncio.run(main())
