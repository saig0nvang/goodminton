"""Trích RAW request/response của request POST booking (byte gốc, không format lại)
để dò công thức tính field "cs" (chữ ký). Chỉ che field thật sự cá nhân (username/mobile/
fullName/email/token) — giữ nguyên ID kỹ thuật (placeId, utilityId, timeConstraintId...)
vì chúng không phải dữ liệu cá nhân.

Dùng: mitmdump -n -r <file.mitm> -s extract_booking_raw.py -q
"""
import json
import re

PERSONAL = re.compile(r"(username|password|mobile|fullname|email|token|address)", re.IGNORECASE)


def redact_personal(obj):
    if isinstance(obj, dict):
        return {
            k: ("<personal-redacted>" if PERSONAL.search(k) else redact_personal(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_personal(x) for x in obj]
    return obj


def response(flow):
    if "customer-utility/booking" not in flow.request.path:
        return
    print("RAW BODY BYTES (hex, 200 dau):", flow.request.content[:200].hex())
    print("RAW BODY (utf-8, nguyen ban khong format lai):")
    print(flow.request.content.decode("utf-8"))
    print()
    print("Parsed + che field ca nhan:")
    print(json.dumps(redact_personal(json.loads(flow.request.content)), ensure_ascii=False, indent=2))
    print()
    if flow.response:
        print("RESPONSE:", flow.response.status_code)
        print(json.dumps(redact_personal(json.loads(flow.response.content)), ensure_ascii=False, indent=2))
