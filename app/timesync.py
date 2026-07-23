"""Đo lệch đồng hồ giữa máy bạn và server Vinhomes.

Sniper phải bắn theo **giờ server**, không phải giờ máy. Ta ước lượng offset bằng cách gọi
một endpoint bất kỳ của server, đọc header `Date` trong response, và bù nửa RTT.

    server_time ≈ local_time + offset

Dùng: `offset = await measure_offset(client, url)`; khi cần giờ server:
    server_now = time.time() + offset
"""
from __future__ import annotations

import time
from email.utils import parsedate_to_datetime

import httpx


async def measure_offset(client: httpx.AsyncClient, url: str, samples: int = 5) -> float:
    """Trả về offset (giây) sao cho server_time ≈ local_time + offset.

    Lấy nhiều mẫu, chọn mẫu có RTT nhỏ nhất (ít nhiễu nhất).
    """
    best_rtt = float("inf")
    best_offset = 0.0

    for _ in range(samples):
        t0 = time.time()
        try:
            resp = await client.get(url)
        except httpx.HTTPError:
            continue
        t1 = time.time()

        date_hdr = resp.headers.get("Date")
        if not date_hdr:
            continue
        try:
            server_dt = parsedate_to_datetime(date_hdr)
        except (TypeError, ValueError):
            continue

        server_epoch = server_dt.timestamp()
        rtt = t1 - t0
        # Giả định response được tạo ở giữa quãng đi-về:
        local_mid = t0 + rtt / 2
        offset = server_epoch - local_mid

        if rtt < best_rtt:
            best_rtt = rtt
            best_offset = offset

    return best_offset


def server_now(offset: float) -> float:
    """Epoch giây theo giờ server, dựa trên offset đã đo."""
    return time.time() + offset
