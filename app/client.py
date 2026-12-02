"""Tạo httpx.AsyncClient cấu hình sẵn cho tốc độ cao.

- HTTP/2 + keep-alive để giữ kết nối ấm (TCP + TLS handshake xong trước T-0).
- Header nền (User-Agent, app-version...) sẽ được bổ sung từ api_notes.md.
"""
from __future__ import annotations

import socket
from urllib.parse import urlsplit

import httpx

from .transport import CurlTransport

# Từ docs/api_notes.md — bắt được qua mitmproxy, xác nhận 2026-07-05.
BASE_URL = "https://vh.vinhomes.vn/api/vhr"

# ---- DNS pin (tuỳ chọn) ----
# Một số máy có DNS nội bộ ghi đè vh.vinhomes.vn về IP private đã chết (vd 10.147.x.x qua
# VPN/router) khiến ConnectTimeout dù internet vẫn OK. Nếu cấu hình `resolve_ip`, ta ép
# hostname phân giải thẳng về IP đó (SNI/Host vẫn giữ nguyên tên miền -> Cloudflare nhận
# đúng). Cũng giúp KHÔNG phụ thuộc DNS của máy đúng lúc bắn 8:30.
_HOST_OVERRIDE: dict[str, str] = {}
_orig_getaddrinfo = socket.getaddrinfo


def _patched_getaddrinfo(host, *args, **kwargs):
    return _orig_getaddrinfo(_HOST_OVERRIDE.get(host, host), *args, **kwargs)


def pin_host(hostname: str, ip: str) -> None:
    """Ép `hostname` luôn phân giải về `ip` (bỏ qua DNS hệ thống). Gọi 1 lần lúc khởi động."""
    _HOST_OVERRIDE[hostname] = ip
    if socket.getaddrinfo is not _patched_getaddrinfo:
        socket.getaddrinfo = _patched_getaddrinfo


def base_host() -> str:
    return urlsplit(BASE_URL).hostname or "vh.vinhomes.vn"

# Header nền mà app thật (Flutter/Dart) luôn gửi kèm mọi request. `device-id` được
# gắn động theo từng tài khoản (xem config.py), không đặt cứng ở đây.
DEFAULT_HEADERS: dict[str, str] = {
    "user-agent": "Dart/3.12 (dart:io)",
    "app-version-name": "1.6.0",
    "device-inf": "sdk_gphone_x86_64 Google 30",
    "accept-language": "vi",
    "content-type": "application/json; charset=UTF-8",
}

# Giữ nhiều kết nối ấm sẵn để bắn burst song song không phải bắt tay lại.
_LIMITS = httpx.Limits(max_keepalive_connections=20, max_connections=40)
_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)


def make_client(
    base_url: str | None = None,
    headers: dict | None = None,
    transport_mode: str = "chrome",
) -> httpx.AsyncClient:
    """Tạo client.

    transport_mode:
      - "chrome": curl_cffi/BoringSSL với TLS profile Chrome.
      - "dart": curl_cffi/BoringSSL khớp fingerprint TLS đo từ APK, HTTP/1.1,
        không ALPN. Chưa kiểm chứng rằng thay đổi này giải quyết code 1321.
      - "native": httpx/OpenSSL + HTTP/1.1. Chỉ khớp HTTP version của app;
        không đồng nghĩa với TLS fingerprint của Dart. GET 200 không chứng minh
        POST booking sẽ được chấp nhận. Nguyên nhân 1321 vẫn cần đối chiếu.
    """
    if transport_mode not in {"chrome", "native", "dart"}:
        raise ValueError("transport_mode must be 'chrome', 'native' or 'dart'")
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)
    kwargs = dict(
        base_url=base_url or BASE_URL, headers=merged,
        limits=_LIMITS, timeout=_TIMEOUT, trust_env=False,
    )
    if transport_mode == "native":
        # httpx tự quản TLS/HTTP; HTTP/1.1 như dart:io. getaddrinfo đã được pin_host vá.
        return httpx.AsyncClient(http2=False, **kwargs)
    if transport_mode == "dart":
        return httpx.AsyncClient(http2=False, transport=CurlTransport(_HOST_OVERRIDE, tls_profile="dart"), **kwargs)
    return httpx.AsyncClient(http2=True, transport=CurlTransport(_HOST_OVERRIDE), **kwargs)


async def warm_up(client: httpx.AsyncClient, path: str = "/") -> None:
    """Bắn một request 'nháp' để hoàn tất TCP + TLS trước giờ bắn (bỏ qua lỗi)."""
    try:
        await client.get(path)
    except httpx.HTTPError:
        pass
