"""Kiểm tra server CÓ thực sự validate field 'cs' không.

Gửi request đặt với slot KHÔNG hợp lệ (placeId giả = an toàn, không đặt nhầm gì)
kèm các giá trị 'cs' khác nhau, so sánh thông báo lỗi:
- Nếu lỗi giống nhau (đều về slot/booking) bất kể cs -> server KHÔNG kiểm cs.
- Nếu có biến thể báo lỗi riêng về checksum/signature -> server CÓ kiểm cs.

Không in token/mật khẩu. Dùng slot giả để không đặt nhầm sân thật.
"""
import asyncio, sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import AppConfig
from app.client import make_client
from app.auth import Auth

INVALID_PLACE = 999999      # placeId chắc chắn không tồn tại -> không thể đặt nhầm
INVALID_TC = 999999
UTILITY_CL = 78


def make_body(cs_value, include_cs=True):
    body = {
        "bookingRequests": [{
            "bookingDate": 1783565451641,
            "placeId": INVALID_PLACE,
            "timeConstraintId": INVALID_TC,
            "utilityId": UTILITY_CL,
            "residentTicket": 1,
            "residentChildTicket": None,
            "guestTicket": None,
            "guestChildTicket": None,
        }],
        "paymentMethod": None,
        "vinClubPoint": None,
        "deviceType": "ANDROID",
    }
    if include_cs:
        body["cs"] = cs_value
    return body


async def probe(http, auth, label, body):
    resp = await http.post(
        "/utility/v0/customer-utility/booking",
        headers=auth.auth_headers(),
        content=json.dumps(body, separators=(",", ":")),
    )
    try:
        j = resp.json()
        msg = j.get("message")
        code = j.get("code")
        err = j.get("error")
    except Exception:
        msg = resp.text[:200]; code = err = None
    print(f"[{label}] HTTP {resp.status_code} | code={code} error={err} | message={msg!r}")


async def main():
    cfg = AppConfig.load()
    async with make_client(headers={"device-id": cfg.device_id}) as http:
        auth = Auth(http, cfg.account.phone, cfg.account.get_password())
        await auth.login()
        print("LOGIN OK\n--- probe cs enforcement (slot gia, an toan) ---")
        # 1. cs rac toan so 0
        await probe(http, auth, "cs=000...0", make_body("0" * 64))
        # 2. cs rac ngau nhien khac
        await probe(http, auth, "cs=deadbeef...", make_body("deadbeef" * 8))
        # 3. khong co field cs
        await probe(http, auth, "khong co cs", make_body(None, include_cs=False))
        # 4. cs = chuoi ngan (sai dinh dang)
        await probe(http, auth, "cs='x'", make_body("x"))

        # 5. SLOT THAT da dat (829/589) + cs RAC -> neu bao "trung/da dat" (khong phai loi
        #    chu ky) thi cs chac chan khong duoc kiem, va KHONG tao booking moi (an toan).
        real = {
            "bookingRequests": [{
                "bookingDate": 1783565451641, "placeId": 829, "timeConstraintId": 589,
                "utilityId": 78, "residentTicket": 1, "residentChildTicket": None,
                "guestTicket": None, "guestChildTicket": None,
            }],
            "paymentMethod": None, "vinClubPoint": None, "deviceType": "ANDROID",
            "cs": "0" * 64,
        }
        await probe(http, auth, "SLOT THAT 829/589 + cs rac", real)


asyncio.run(main())
