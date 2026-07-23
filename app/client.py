"""Tạo httpx.AsyncClient cấu hình sẵn cho tốc độ cao.

- HTTP/2 + keep-alive để giữ kết nối ấm (TCP + TLS handshake xong trước T-0).
- Header nền (User-Agent, app-version...) sẽ được bổ sung từ api_notes.md.
"""
from __future__ import annotations

import httpx

# Từ docs/api_notes.md — bắt được qua mitmproxy, xác nhận 2026-07-05.
BASE_URL = "https://vh.vinhomes.vn/api/vhr"

# Header nền mà app thật (Flutter/Dart) luôn gửi kèm mọi request. `device-id` được
# gắn động theo từng tài khoản (xem config.py), không đặt cứng ở đây.
DEFAULT_HEADERS: dict[str, str] = {
    "user-agent": "Dart/3.9 (dart:io)",
    "app-version-name": "1.5.7",
    "device-inf": "Phone Genymobile 30",
    "accept-language": "vi",
    "content-type": "application/json; charset=UTF-8",
}

# Giữ nhiều kết nối ấm sẵn để bắn burst song song không phải bắt tay lại.
_LIMITS = httpx.Limits(max_keepalive_connections=20, max_connections=40)
_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)


def make_client(base_url: str | None = None, headers: dict | None = None) -> httpx.AsyncClient:
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)
    return httpx.AsyncClient(
        base_url=base_url or BASE_URL,
        headers=merged,
        http2=True,
        limits=_LIMITS,
        timeout=_TIMEOUT,
    )


async def warm_up(client: httpx.AsyncClient, path: str = "/") -> None:
    """Bắn một request 'nháp' để hoàn tất TCP + TLS trước giờ bắn (bỏ qua lỗi)."""
    try:
        await client.get(path)
    except httpx.HTTPError:
        pass
