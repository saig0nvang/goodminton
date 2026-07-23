"""FastAPI: phục vụ Web UI, lưu cấu hình, và chạy phiên bắn với log realtime qua WebSocket.

Luồng khi bấm Start:
  1) tạo client -> login (auth) -> đo offset đồng hồ server (timesync)
  2) (tuỳ chọn) resolve slot từ catalog
  3) sniper.run() bắn burst, mọi log đẩy realtime về trình duyệt qua WebSocket
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import client as client_mod
from .auth import Auth, LoginError
from .booking import Booking, make_resolve_book_attempt
from .catalog import Catalog
from .config import (
    AppConfig, SniperSettings, Target, _only_known, compute_fire_at, compute_schedule,
)
from .sniper import parse_fire_at, run
from .timesync import measure_offset

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
VN_TZ = timezone(timedelta(hours=7))

app = FastAPI(title="Goodminton")


LOG_FILE = ROOT / "sniper_runs.log"


# ---------------- WebSocket log broadcaster ----------------
class LogHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    def log(self, msg: str) -> None:
        """Gọi được từ code đồng bộ (sniper) — đẩy tin nhắn tới mọi client + ghi ra file.

        Ghi file để chẩn đoán được sau này dù không mở trình duyệt lúc chạy (bài học từ
        lần đầu chạy thật 2026-07-10 — phải nhờ chụp màn hình mới biết chuyện gì xảy ra).
        """
        line = f"[{datetime.now(VN_TZ):%Y-%m-%d %H:%M:%S}] {msg}"
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        for ws in list(self.clients):
            try:
                asyncio.create_task(ws.send_text(msg))
            except RuntimeError:
                pass


hub = LogHub()
_running = False
_task: asyncio.Task | None = None
_saved_token = {"token": None}   # token đăng nhập sớm (dùng lại lúc bắn nếu còn hạn — token sống 24h)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/config")
async def get_config() -> JSONResponse:
    cfg = AppConfig.load()
    return JSONResponse(
        {
            "phone": cfg.account.phone,
            "has_password": bool(cfg.account.password_enc),
            "target": {
                "utility_id": cfg.target.utility_id,
                "date": cfg.target.date,
                "want_hours": cfg.target.want_hours,
                "area_names": cfg.target.area_names,
                "court_codes": cfg.target.court_codes,
            },
            "sniper": cfg.sniper.__dict__,
        }
    )


def _apply_schedule(cfg: AppConfig) -> None:
    """Tính fire_at_iso (+ target.date nếu auto) theo cấu hình lịch."""
    try:
        if cfg.sniper.auto_schedule:
            fire_at, play_date = compute_schedule(cfg.sniper.open_time, cfg.sniper.fire_bias_ms)
            cfg.target.date = play_date
            cfg.sniper.fire_at_iso = fire_at
        elif cfg.target.date:
            cfg.sniper.fire_at_iso = compute_fire_at(
                cfg.target.date, cfg.sniper.open_time,
                cfg.sniper.days_ahead, cfg.sniper.fire_bias_ms,
            )
    except (ValueError, AttributeError):
        pass


@app.post("/api/config")
async def save_config(payload: dict) -> JSONResponse:
    cfg = AppConfig.load()
    acc = payload.get("account", {})
    if acc.get("phone"):
        cfg.account.phone = acc["phone"]
    if acc.get("password"):
        cfg.account.set_password(acc["password"])
    if "target" in payload:
        cfg.target = Target(**_only_known(Target, payload["target"]))
    if "sniper" in payload:
        cfg.sniper = SniperSettings(**_only_known(SniperSettings, payload["sniper"]))
    _apply_schedule(cfg)
    cfg.save()
    return JSONResponse({"ok": True})


@app.post("/api/login")
async def api_login() -> JSONResponse:
    """Đăng nhập TRƯỚC (theo yêu cầu người dùng) để kiểm tra + lưu token dùng lại lúc bắn."""
    cfg = AppConfig.load()
    if not cfg.account.phone or not cfg.account.password_enc:
        return JSONResponse({"ok": False, "error": "Chưa cấu hình tài khoản."}, status_code=400)
    async with client_mod.make_client(headers={"device-id": cfg.device_id}) as http:
        auth = Auth(http, cfg.account.phone, cfg.account.get_password())
        try:
            await auth.login()
        except LoginError as e:
            hub.log(f"⛔ Đăng nhập trước LỖI: [{e.status}] {e.message}")
            return JSONResponse({"ok": False, "error": f"[{e.status}] {e.message}"}, status_code=400)
        except Exception as e:  # noqa: BLE001
            hub.log(f"⛔ Đăng nhập trước lỗi: {e!r}")
            return JSONResponse({"ok": False, "error": repr(e)}, status_code=502)
        # xác nhận token dùng được bằng 1 call nhẹ
        ok = False
        try:
            r = await http.get("/customer/v0/user/me", headers=auth.auth_headers())
            ok = r.status_code == 200
        except httpx.HTTPError:
            pass
        _saved_token["token"] = auth.token
        hub.log("✅ ĐĂNG NHẬP TRƯỚC OK — token đã lưu, tới giờ bắn sẽ dùng lại (khỏi login lại).")
        return JSONResponse({"ok": True, "verified": ok})


@app.get("/api/token-status")
async def token_status() -> JSONResponse:
    """Kiểm tra token đã lưu còn hạn không — đọc từ JWT cục bộ, KHÔNG gọi server.
    An toàn để bấm nhiều lần (không tốn request, không tính vào rate-limit)."""
    tok = _saved_token["token"]
    if tok is None:
        return JSONResponse({"logged_in": False})
    remaining = (tok.expires_at - time.time()) if tok.expires_at else None
    return JSONResponse({
        "logged_in": True,
        "expires_at": datetime.fromtimestamp(tok.expires_at, tz=VN_TZ).isoformat() if tok.expires_at else None,
        "seconds_left": remaining,
        "expired": (remaining is not None and remaining <= 0),
    })


@app.post("/api/token-check")
async def token_check() -> JSONResponse:
    """FORCE check token bằng cách gọi THẬT lên server Vinhomes (/customer/v0/user/me).
    Khác với /api/token-status (chỉ đọc JWT cục bộ) — cái này xác nhận chắc chắn token còn
    dùng được ngay lúc này (phòng trường hợp bị thu hồi dù JWT chưa hết hạn theo exp).
    Tốn 1 request thật -> không bấm liên tục nhiều lần trong thời gian ngắn."""
    tok = _saved_token["token"]
    if tok is None:
        return JSONResponse({"ok": False, "logged_in": False, "error": "Chưa đăng nhập."})
    cfg = AppConfig.load()
    async with client_mod.make_client(headers={"device-id": cfg.device_id}) as http:
        try:
            r = await http.get("/customer/v0/user/me", headers={"x-vinhome-token": tok.access})
        except httpx.HTTPError as e:
            hub.log(f"⚠️ Kiểm tra token lỗi mạng: {e!r}")
            return JSONResponse({"ok": False, "error": repr(e)}, status_code=502)
        live = r.status_code == 200
        if live:
            hub.log("✅ Kiểm tra token (gọi API thật): CÒN SỐNG, dùng được.")
        else:
            hub.log(f"❌ Kiểm tra token (gọi API thật): KHÔNG dùng được (HTTP {r.status_code}).")
        return JSONResponse({"ok": True, "live": live, "http_status": r.status_code})


@app.post("/api/start")
async def start() -> JSONResponse:
    global _running, _task
    if _running:
        return JSONResponse({"ok": False, "error": "Đang chạy/hẹn giờ một phiên rồi. Bấm STOP trước."}, status_code=409)
    cfg = AppConfig.load()
    if not cfg.account.phone or not cfg.account.password_enc:
        return JSONResponse({"ok": False, "error": "Chưa cấu hình tài khoản."}, status_code=400)
    if not cfg.sniper.fire_at_iso:
        return JSONResponse({"ok": False, "error": "Chưa đặt giờ bắn."}, status_code=400)

    _task = asyncio.create_task(_run_session(cfg))
    return JSONResponse({"ok": True})


@app.post("/api/stop")
async def stop() -> JSONResponse:
    global _task
    if _task and not _task.done():
        _task.cancel()
        return JSONResponse({"ok": True})
    return JSONResponse({"ok": False, "error": "Không có phiên nào đang chạy."}, status_code=400)


@app.get("/api/status")
async def status() -> JSONResponse:
    cfg = AppConfig.load()
    return JSONResponse({"running": _running, "fire_at": cfg.sniper.fire_at_iso})


async def _ensure_logged_in(auth: Auth, http: httpx.AsyncClient, log, fire_epoch: float) -> bool:
    """Đảm bảo có token dùng được: ưu tiên token đăng nhập trước; nếu hết hạn/không có -> login retry."""
    import time
    # 1. Thử dùng lại token đã đăng nhập trước.
    if _saved_token["token"] is not None:
        auth.token = _saved_token["token"]
        try:
            r = await http.get("/customer/v0/user/me", headers=auth.auth_headers())
            if r.status_code == 200:
                log("✅ Dùng lại token đăng nhập trước (còn hiệu lực) — không cần login lại.")
                return True
            log(f"⚠️ Token đăng nhập trước hết hiệu lực ({r.status_code}) -> đăng nhập lại.")
        except httpx.HTTPError as e:
            log(f"⚠️ Không verify được token cũ: {e!r} -> đăng nhập lại.")

    # 2. Login CÓ RETRY: lỗi tạm thời thì thử lại tới gần giờ bắn; chỉ dừng nếu sai mật khẩu.
    log("🔐 Đăng nhập...")
    n = 0
    while time.time() < fire_epoch - 2:
        n += 1
        try:
            await auth.login()
            _saved_token["token"] = auth.token
            log(f"✅ Đăng nhập OK (lần {n}).")
            return True
        except LoginError as e:
            if e.wrong_credentials:
                log(f"⛔ Sai tài khoản/mật khẩu (401): {e.message}. Dừng.")
                return False
            log(f"⚠️ Login lần {n} lỗi tạm thời: {e}. Thử lại sau 8s...")
        except Exception as e:  # noqa: BLE001
            log(f"⚠️ Login lần {n} lỗi: {e!r}. Thử lại sau 8s...")
        await asyncio.sleep(8)
    log("💥 Không đăng nhập được trước giờ bắn. Bỏ lỡ phiên này.")
    return False


async def _countdown_until(target_epoch: float, msg_prefix: str) -> None:
    """Chờ tới target_epoch (giờ máy), log đếm ngược định kỳ. Cho phép cancel."""
    import time
    while True:
        remaining = target_epoch - time.time()
        if remaining <= 0:
            return
        if remaining > 1800:
            step = 600      # >30 phút: log mỗi 10 phút
        elif remaining > 300:
            step = 300      # 5-30 phút: mỗi 5 phút
        elif remaining > 60:
            step = 60       # 1-5 phút: mỗi phút
        else:
            step = 20       # <1 phút: mỗi 20s
        m, s = divmod(int(remaining), 60)
        h, m = divmod(m, 60)
        hub.log(f"{msg_prefix} còn {h:02d}:{m:02d}:{s:02d}")
        await asyncio.sleep(min(step, max(1, remaining)))


async def _run_session(cfg: AppConfig) -> None:
    global _running
    import time
    _running = True
    log = hub.log
    try:
        _apply_schedule(cfg)   # auto: tính lại "8:30 gần nhất → hôm sau" theo giờ hiện tại
        fire_epoch = parse_fire_at(cfg.sniper.fire_at_iso)
        log(f"⏰ ĐÃ HẸN GIỜ. Mục tiêu: sân {cfg.target.utility_id} · ngày {cfg.target.date} · "
            f"giờ {cfg.target.want_hours} · khu {cfg.target.area_names or 'bất kỳ'}")
        log(f"   Giờ bắn: {cfg.sniper.fire_at_iso}")

        async with client_mod.make_client(headers={"device-id": cfg.device_id}) as http:
            auth = Auth(http, cfg.account.phone, cfg.account.get_password())
            # Token sống 24h -> dùng/kiểm tra NGAY, không cần chờ sát giờ mới login.
            if not await _ensure_logged_in(auth, http, log, fire_epoch):
                return

            # Đếm ngược thẳng tới giờ bắn (không còn giai đoạn "chờ tới giờ login" riêng).
            if fire_epoch - time.time() > 2:
                await _countdown_until(fire_epoch, "⏳ Đang chờ tới giờ bắn,")

            log("🕐 Đo lệch đồng hồ server...")
            offset = await measure_offset(http, "/customer/v0/user/me")
            log(f"   offset = {offset*1000:.0f} ms")

            catalog = Catalog(http, auth)
            booking = Booking(http, auth)

            async def prewarm() -> None:
                # API đặt sân bị khoá tới giờ mở (code 1059) nên KHÔNG resolve trước được.
                # Chỉ hâm nóng kết nối TLS bằng 1 endpoint luôn mở (user/me).
                try:
                    await http.get("/customer/v0/user/me", headers=auth.auth_headers())
                except httpx.HTTPError:
                    pass
                log("🔥 Đã hâm nóng kết nối, sẵn sàng bắn khi API mở.")

            # attempt tự resolve + đặt ngay tại T-0 (retry xuyên lỗi 1059 tới khi API mở).
            attempt_fn = make_resolve_book_attempt(catalog, booking, cfg.target, log=log)
            await run(fire_epoch, offset, attempt_fn, cfg.sniper, log, prewarm=prewarm)
    except asyncio.CancelledError:
        log("🛑 Đã HUỶ lịch bắn (STOP).")
    except Exception as exc:  # noqa: BLE001
        log(f"💥 Lỗi phiên bắn: {exc!r}")
    finally:
        _running = False
        log("— Kết thúc phiên —")


@app.websocket("/ws")
async def ws_logs(ws: WebSocket) -> None:
    await hub.connect(ws)
    hub.log("🔌 Đã kết nối log realtime.")
    try:
        while True:
            await ws.receive_text()  # giữ kết nối; client không cần gửi gì
    except WebSocketDisconnect:
        hub.disconnect(ws)


# static (nếu sau này tách CSS/JS)
if (WEB_DIR).exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
