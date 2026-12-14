"""Bộ đếm giờ chính xác + logic bắn burst.

API-agnostic: `run()` nhận một callable `attempt` (async) do `booking.py` cung cấp. Sniper
chỉ lo canh đúng giờ server và bắn burst; việc dựng request đặt sân nằm ở booking.py.

`attempt(i)` -> AttemptResult(success: bool, message: str, retryable: bool)
    - success=True  -> đã đặt được, dừng.
    - success=False, retryable=True  -> slot bị chiếm / lỗi tạm, bắn tiếp.
    - success=False, retryable=False -> lỗi cứng (token hỏng...), dừng.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable, Protocol

from .config import SniperSettings
from .timesync import server_now


@dataclass
class AttemptResult:
    success: bool
    message: str = ""
    retryable: bool = True
    transaction_id: int | str | None = None
    code: int | None = None             # mã lỗi nghiệp vụ của server (vd 930 hết chỗ)
    retry_after: float | None = None    # giây chờ trước phát sau; None = burst_interval_ms
    unknown: bool = False               # lệnh đã gửi nhưng không rõ server xử thế nào (mất kết nối, thân lạ)


class Logger(Protocol):
    def __call__(self, msg: str) -> None: ...


AttemptFn = Callable[[int], Awaitable[AttemptResult]]


def parse_fire_at(fire_at_iso: str) -> float:
    """ISO 8601 (kèm offset, vd +07:00) -> epoch giây."""
    return datetime.fromisoformat(fire_at_iso).timestamp()


async def _sleep_until(target_epoch: float, offset: float) -> None:
    """Ngủ tới `target_epoch` theo GIỜ SERVER. Thô trước, mịn (busy-wait) 50ms cuối."""
    while True:
        remaining = target_epoch - server_now(offset)
        if remaining <= 0:
            return
        if remaining > 0.05:
            # ngủ bớt lại một chút để không lố
            await asyncio.sleep(min(remaining - 0.02, 0.5))
        else:
            # 50ms cuối: busy-wait cho chính xác
            while target_epoch - server_now(offset) > 0:
                pass
            return


async def run(
    fire_at_epoch: float,
    offset: float,
    attempt: AttemptFn,
    settings: SniperSettings,
    log: Logger,
    *,
    prewarm: Callable[[], Awaitable[None]] | None = None,
) -> AttemptResult:
    """Chờ tới giờ bắn (đã bù offset server) rồi bắn burst theo cấu hình."""
    fire_local = fire_at_epoch - offset
    now_local = time.time()
    log(
        f"⏳ Chờ bắn lúc {datetime.fromtimestamp(fire_local):%H:%M:%S.%f} "
        f"(giờ máy) | offset server = {offset*1000:.0f} ms | "
        f"còn {(fire_local - now_local):.1f}s"
    )

    # Bắt đầu bắn sớm trước T-0 đúng lead_ms.
    start_epoch = fire_at_epoch - settings.lead_ms / 1000.0

    # Prewarm ngay trước khi vào cửa sổ bắn (giữ kết nối ấm).
    if prewarm is not None:
        # Sớm 2s và không bao giờ được làm trễ phát bắn: quá T-0,1s thì bỏ dở.
        await _sleep_until(start_epoch - 2.0, offset)
        log("🔥 Prewarm kết nối...")
        try:
            await asyncio.wait_for(prewarm(), timeout=max(0.05, start_epoch - 0.1 - server_now(offset)))
        except asyncio.TimeoutError:
            log("⚠️ Prewarm chưa xong sát giờ bắn — bỏ qua, bắn đúng giờ.")

    await _sleep_until(start_epoch, offset)
    log(f"🚀 BẮN! (T-0 = {datetime.fromtimestamp(fire_local):%H:%M:%S})")

    # A late start ("Đặt sân ngay" or a resumed session) still gets an attempt.
    deadline = max(start_epoch, server_now(offset)) + settings.burst_window_ms / 1000.0
    last: AttemptResult = AttemptResult(success=False, message="chưa bắn phát nào")

    for i in range(1, settings.max_attempts + 1):
        if server_now(offset) > deadline:
            log(f"⌛ Hết cửa sổ bắn ({settings.burst_window_ms} ms).")
            break

        t = time.perf_counter()
        try:
            last = await attempt(i)
        except Exception as exc:  # noqa: BLE001 — log mọi lỗi để không crash phiên bắn
            last = AttemptResult(success=False, message=f"lỗi phát {i}: {exc!r}")
        dt = (time.perf_counter() - t) * 1000

        log(f"  • Phát {i} ({dt:.0f} ms): {last.message}")

        if last.success:
            log(f"✅ TRÚNG ở phát {i}: {last.message}")
            return last
        if not last.retryable:
            log(f"🛑 Dừng (lỗi không thể thử lại): {last.message}")
            return last

        wait = last.retry_after if last.retry_after is not None else settings.burst_interval_ms / 1000.0
        await asyncio.sleep(wait)

    log(f"❌ Không đặt được. Kết quả cuối: {last.message}")
    return last
