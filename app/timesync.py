"""Đo lệch đồng hồ giữa máy bạn và server Vinhomes.

Sniper phải bắn theo **giờ server**, không phải giờ máy. Ta ước lượng offset bằng cách gọi
một endpoint bất kỳ của server và đọc header `Date` trong response (xem measure_offset_precise).

    server_time ≈ local_time + offset

Dùng: `offset = await measure_offset(client, url)`; khi cần giờ server:
    server_now = time.time() + offset
"""
from __future__ import annotations

import asyncio
import math
import time
from email.utils import parsedate_to_datetime

import httpx


def _date_epoch(resp: httpx.Response) -> int | None:
    """Header Date -> epoch giây (Date chỉ có độ chính xác GIÂY, đã làm tròn xuống)."""
    date_hdr = resp.headers.get("Date")
    if not date_hdr:
        return None
    try:
        return int(parsedate_to_datetime(date_hdr).timestamp())
    except (TypeError, ValueError):
        return None


async def measure_offset_precise(client: httpx.AsyncClient, url: str, samples: int = 8,
                                 deadline: float | None = None) -> tuple[float, float]:
    """Trả (offset, sai_số) theo giây, với server_time ≈ local_time + offset ± sai_số.

    Header Date chỉ chính xác tới GIÂY nên lấy 1 mẫu rồi bù nửa RTT có thể lệch tới ~1s
    (docs/api_notes.md 4c) — tool từng phải bắn trễ 700ms để chắc không bắn trước 08:30.
    Ở đây mỗi mẫu cho một KHOẢNG chắc chắn chứa offset:
        server xử lý request lúc s ∈ [D, D+1), theo giờ máy lúc p ∈ [t0, t1]
        => offset = s - p ∈ [D - t1, D + 1 - t0]
    Giao các khoảng lại. Từ mẫu thứ 2, canh giờ gửi để server xử lý request ĐÚNG ranh giới
    giây dự đoán (nếu offset = điểm giữa khoảng) -> Date của mẫu đó cắt đôi khoảng, như chia
    đôi nhị phân. Sau ~8 mẫu (~8s) sai số còn cỡ nửa RTT thay vì ±1s.
    `deadline` (epoch giờ máy): không bắt đầu mẫu mới nếu có thể vượt quá mốc này.
    """
    lo, hi = -math.inf, math.inf
    best_rtt = math.inf
    for k in range(samples):
        if deadline is not None and time.time() + 1.2 > deadline:
            break
        if k and math.isfinite(lo):
            mid = (lo + hi) / 2
            half_rtt = best_rtt / 2
            arrive = time.time() + half_rtt + mid            # giờ server lúc request tới nơi
            boundary = math.floor(arrive) + 1
            if boundary - arrive < 0.05:
                boundary += 1
            await asyncio.sleep(max(0.0, boundary - mid - half_rtt - time.time()))
        t0 = time.time()
        try:
            resp = await client.get(url)
        except httpx.HTTPError:
            continue
        t1 = time.time()
        server_sec = _date_epoch(resp)
        if server_sec is None:
            continue
        best_rtt = min(best_rtt, t1 - t0)
        new_lo, new_hi = max(lo, server_sec - t1), min(hi, server_sec + 1 - t0)
        if new_lo > new_hi:
            continue    # mẫu mâu thuẫn với các mẫu trước (Date bị cache/nhiễu) -> bỏ
        lo, hi = new_lo, new_hi
    if not math.isfinite(lo):
        return 0.0, math.inf
    return (lo + hi) / 2, (hi - lo) / 2


async def measure_offset(client: httpx.AsyncClient, url: str, samples: int = 8) -> float:
    """Trả về offset (giây) sao cho server_time ≈ local_time + offset."""
    offset, _ = await measure_offset_precise(client, url, samples)
    return offset


def server_now(offset: float) -> float:
    """Epoch giây theo giờ server, dựa trên offset đã đo."""
    return time.time() + offset
