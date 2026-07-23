"""Đọc file capture .mitm, in ra endpoint/header/body nhưng CHE giá trị nhạy cảm
(password, phone, token, sign...) — chỉ hiện tên field + cấu trúc, không lộ dữ liệu thật.

Dùng: mitmdump -n -r <file.mitm> -s dump_redacted.py -q
"""
import json
import re

SENSITIVE_KEYS = re.compile(
    r"(password|passwd|pwd|phone|mobile|msisdn|token|access|refresh|secret|sign|signature|auth|otp|pin"
    r"|username|user_name|email|fullname|full_name|address|birthdate|id$|apartmentcode|apartmentid"
    r"|areaname|blockname|floorname|name)",
    re.IGNORECASE,
)


def redact_value(v):
    # Che HOÀN TOÀN - không hiện bất kỳ ký tự nào của giá trị thật, không hiện độ dài.
    return "<redacted>"


def redact_json(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if SENSITIVE_KEYS.search(k):
                out[k] = redact_value(v) if not isinstance(v, (dict, list)) else redact_json(v)
            elif isinstance(v, (dict, list)):
                out[k] = redact_json(v)
            else:
                out[k] = v
        return out
    if isinstance(obj, list):
        return [redact_json(x) for x in obj]
    return obj


def redact_headers(headers):
    out = {}
    for k, v in headers.items():
        if SENSITIVE_KEYS.search(k):
            out[k] = redact_value(v)
        else:
            out[k] = v
    return out


def dump_body(data: bytes):
    if not data:
        return None
    try:
        obj = json.loads(data.decode("utf-8"))
        return redact_json(obj)
    except Exception:
        return f"<non-json, {len(data)} bytes>"


def response(flow):
    req = flow.request
    resp = flow.response
    print("=" * 70)
    print(f"{req.method} {req.scheme}://{req.host}{req.path}")
    print(f"-- request headers --")
    print(json.dumps(redact_headers(dict(req.headers)), ensure_ascii=False, indent=2))
    body = dump_body(req.content)
    if body is not None:
        print(f"-- request body --")
        print(json.dumps(body, ensure_ascii=False, indent=2) if not isinstance(body, str) else body)
    if resp:
        print(f"-- response status: {resp.status_code} --")
        rbody = dump_body(resp.content)
        if rbody is not None:
            print(f"-- response body (redacted) --")
            print(json.dumps(rbody, ensure_ascii=False, indent=2) if not isinstance(rbody, str) else rbody)
    print()
