"""Test chuỗi đọc: login -> resolve_options (booking-time/classifies/places).
Chỉ ĐỌC, không đặt gì. Không in token/mật khẩu.
"""
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import AppConfig
from app.client import make_client
from app.auth import Auth
from app.catalog import Catalog, booking_date_ms, hhmm, ApiError

DATE = sys.argv[1] if len(sys.argv) > 1 else "2026-07-09"


async def main():
    cfg = AppConfig.load()
    async with make_client(headers={"device-id": cfg.device_id}) as http:
        auth = Auth(http, cfg.account.phone, cfg.account.get_password())
        await auth.login()
        print("LOGIN OK")
        cat = Catalog(http, auth)
        print(f"bookingDate({DATE}) = {booking_date_ms(DATE)} ({hhmm(booking_date_ms(DATE))})")
        try:
            frames = await cat.time_frames(78, booking_date_ms(DATE))
            print(f"TIME FRAMES ({len(frames)}):")
            for f in frames:
                print(f"  tcId={f.time_constraint_id} {f.label} full={f.is_full}")
        except Exception as e:
            print(f"time_frames loi: {type(e).__name__}: {e}")
            return
        print("\n--- resolve_options (mọi khung, mọi sân) ---")
        try:
            opts = await cat.resolve_options(78, DATE)
            print(f"TONG {len(opts)} lua chon dat duoc:")
            for o in opts[:20]:
                print(f"  {o.label}  (placeId={o.place_id} tcId={o.time_constraint_id})")
        except ApiError as e:
            print(f"resolve_options -> ApiError (xu ly gon, khong crash): {e}")
            if e.code == 1102:
                print("  => Tai khoan da het quota hom nay (da dat 1 san). Binh thuong.")


asyncio.run(main())
