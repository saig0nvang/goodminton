"""FastAPI: phục vụ Web UI, lưu cấu hình, và chạy phiên bắn với log realtime qua WebSocket.

Luồng khi bấm Start:
  1) tạo client -> login (auth) -> đo offset đồng hồ server (timesync)
  2) (tuỳ chọn) resolve slot từ catalog
  3) sniper.run() bắn burst, mọi log đẩy realtime về trình duyệt qua WebSocket
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import client as client_mod
from .auth import Auth, LoginError
from .booking import Booking, late_retry, make_resolve_book_attempt, make_single_shot_attempt, watch_released
from .booking_tokens import AndroidBookingTokens, BookingTokenError
from .catalog import QUOTA_EXCEEDED_CODE, ApiError, Catalog
from .config import (
    AppConfig, SniperSettings, Target, _only_known, compute_fire_at, compute_schedule,
    pending_dates,
)
from .gate import GateMiddleware, router as gate_router
from .sniper import AttemptResult, parse_fire_at, run
from .timesync import measure_offset_precise, server_now
from .session import clear_token, load_token, save_token

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
VN_TZ = timezone(timedelta(hours=7))

app = FastAPI(title="Goodminton")
app.add_middleware(GateMiddleware)  # khoá mật khẩu: xem app/gate.py
app.include_router(gate_router)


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
_saved_token = {"token": load_token()}
RESULT_PATH = ROOT / ".last-run.json"
try:
    _last_result = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
except (OSError, ValueError):
    _last_result = None


def _store_result(state: str, message: str, target: Target, transaction_id=None,
                  returned: bool = False) -> None:
    """Ghi kết quả của MỘT ngày chơi; `by_date` giữ kết quả từng ngày (7 ngày gần nhất).
    `returned`: sân đã đặt rồi bị hủy (trả lại) — khác với hủy lịch bắn."""
    global _last_result
    now = datetime.now(VN_TZ)
    entry = {"state": state, "message": message, "updated_at": now.isoformat(),
             "transaction_id": transaction_id}
    if returned:
        entry["returned"] = True
    keep_from = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    by_date = {d: r for d, r in ((_last_result or {}).get("by_date") or {}).items() if d >= keep_from}
    if target.date:
        by_date[target.date] = {**entry, "hours": target.want_hours, "areas": target.area_names}
    _last_result = {**entry, "target": target.__dict__, "by_date": by_date}
    RESULT_PATH.write_text(json.dumps(_last_result, ensure_ascii=False), encoding="utf-8")
    RESULT_PATH.chmod(0o600)


# Không có Cache-Control thì trình duyệt tự giữ HTML/JS cũ nhiều ngày (heuristic theo
# Last-Modified) -> deploy xong vẫn chạy giao diện cũ. no-cache = luôn hỏi lại (304 nếu y nguyên).
NO_CACHE = {"Cache-Control": "no-cache"}


class _NoCacheStatic(StaticFiles):
    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers.update(NO_CACHE)
        return resp


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", headers=NO_CACHE)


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
                "dates": cfg.target.dates,
                "overrides": cfg.target.overrides,
            },
            "sniper": cfg.sniper.__dict__,
            "transport": cfg.transport,
            "booking_tokens": cfg.booking_tokens,
        }
    )


def _apply_schedule(cfg: AppConfig) -> None:
    """Tính fire_at_iso (+ target.date nếu auto) theo cấu hình lịch."""
    try:
        if cfg.sniper.auto_schedule:
            fire_at, play_date = compute_schedule(cfg.sniper.open_time, cfg.sniper.fire_bias_ms)
            cfg.target.date = play_date
            cfg.target.dates = [play_date]
            cfg.sniper.fire_at_iso = fire_at
        else:
            # Hàng đợi: bỏ ngày đã qua, `date` + giờ bắn = ngày sớm nhất còn lại.
            t = cfg.target
            t.dates = pending_dates(t.dates)
            t.overrides = {d: o for d, o in t.overrides.items() if d in t.dates}
            t.date = t.dates[0] if t.dates else ""
            cfg.sniper.fire_at_iso = compute_fire_at(
                t.date, cfg.sniper.open_time, cfg.sniper.days_ahead, cfg.sniper.fire_bias_ms,
            ) if t.date else ""
    except (ValueError, AttributeError):
        pass


@app.post("/api/config")
async def save_config(payload: dict) -> JSONResponse:
    if "transport" in payload and payload["transport"] not in ("chrome", "native", "dart"):
        return JSONResponse(
            {"ok": False, "error": "transport phải là chrome, native hoặc dart."}, status_code=400,
        )
    if "booking_tokens" in payload and payload["booking_tokens"] not in ("none", "android"):
        return JSONResponse(
            {"ok": False, "error": "booking_tokens phải là none hoặc android."}, status_code=400,
        )
    if _running and any(k in payload for k in ("account", "target", "sniper", "transport", "booking_tokens")):
        return JSONResponse(
            {"ok": False, "error": "Đang hẹn giờ — huỷ lịch trước khi đổi cấu hình hoặc tài khoản."},
            status_code=409,
        )
    cfg = AppConfig.load()
    if "transport" in payload:
        cfg.transport = payload["transport"]
    if "booking_tokens" in payload:
        cfg.booking_tokens = payload["booking_tokens"]
    acc = payload.get("account", {})
    if acc.get("password") or (acc.get("phone") and acc["phone"] != cfg.account.phone):
        _saved_token["token"] = None
        clear_token()
    if acc.get("phone"):
        cfg.account.phone = acc["phone"]
    if acc.get("password"):
        cfg.account.set_password(acc["password"])
    if "target" in payload:
        cfg.target = Target(**_only_known(Target, payload["target"]))
    if "sniper" in payload:
        armed = cfg.sniper.armed      # cờ hẹn giờ do máy chủ quản, không lấy theo trình duyệt
        cfg.sniper = SniperSettings(**_only_known(SniperSettings, payload["sniper"]))
        cfg.sniper.armed = armed
    _apply_schedule(cfg)
    cfg.save()
    return JSONResponse({"ok": True})


@app.post("/api/login")
async def api_login() -> JSONResponse:
    """Đăng nhập TRƯỚC (theo yêu cầu người dùng) để kiểm tra + lưu token dùng lại lúc bắn."""
    if _running:
        # Mỗi tài khoản chỉ 1 phiên sống: đăng nhập lúc này làm token của phiên đang canh giờ 401.
        return JSONResponse({"ok": False, "error": "Đang hẹn giờ — tool tự kiểm và đăng nhập lại trước giờ bắn, "
                                                   "đừng đăng nhập lúc này."}, status_code=409)
    cfg = AppConfig.load()
    if not cfg.account.phone or not cfg.account.password_enc:
        return JSONResponse({"ok": False, "error": "Chưa cấu hình tài khoản."}, status_code=400)
    async with client_mod.make_client(headers={"device-id": cfg.device_id}, transport_mode=cfg.transport) as http:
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
        save_token(auth.token)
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
    async with client_mod.make_client(headers={"device-id": cfg.device_id}, transport_mode=cfg.transport) as http:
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
    _apply_schedule(cfg)
    if not cfg.target.date or not cfg.sniper.fire_at_iso:
        return JSONResponse({"ok": False, "error": "Chưa chọn ngày chơi (ngày đã qua không đặt được)."}, status_code=400)
    missing = [d for d in cfg.target.dates if not cfg.target.for_date(d).want_hours]
    if missing:
        return JSONResponse({"ok": False, "error": f"Ngày {missing[0]} chưa chọn giờ chơi — bấm chọn ít nhất 1 khung giờ."}, status_code=400)

    # Đánh dấu "đã hẹn giờ" xuống đĩa để khôi phục nếu tiến trình bị restart trước giờ bắn.
    cfg.sniper.armed = True
    cfg.save()
    _running = True
    _task = asyncio.create_task(_run_session(cfg))
    return JSONResponse({"ok": True})


@app.post("/api/preflight")
async def preflight() -> JSONResponse:
    """Read the configured slots with the existing login; never POST a booking."""
    if _running:
        return JSONResponse({"ok": False, "error": "Đang hẹn giờ; kiểm tra sân sau khi phiên kết thúc."}, status_code=409)
    cfg = AppConfig.load()
    hh, mm = (int(x) for x in cfg.sniper.open_time.split(":"))
    now = datetime.now(VN_TZ)
    opening = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if timedelta(minutes=-5) <= now - opening <= timedelta(minutes=1):
        # booking-time/places ở đây ăn vào giới hạn 3 lệnh/60s của chính lần bắn sắp tới.
        return JSONResponse({"ok": False, "error": f"Sát giờ mở sân ({cfg.sniper.open_time}) — kiểm tra sân sau "
                                                   "khi bắn xong để không ăn giới hạn tốc độ."}, status_code=409)
    token = _saved_token["token"]
    if token is None or token.expired:
        return JSONResponse({"ok": False, "error": "Đăng nhập trên Web UI trước khi kiểm tra sân."}, status_code=400)
    target = cfg.target.for_date(cfg.target.date)
    if not target.date or not target.want_hours:
        return JSONResponse({"ok": False, "error": "Chọn ngày và giờ chơi trước."}, status_code=400)
    async with client_mod.make_client(headers={"device-id": cfg.device_id}, transport_mode=cfg.transport) as http:
        auth = Auth(http, cfg.account.phone, "")
        auth.token = token
        try:
            opts = await Catalog(http, auth).resolve_options(
                target.utility_id, target.date, target.want_hours,
                target.court_codes or None, target.area_names or None,
            )
        except ApiError as exc:
            return JSONResponse({"ok": False, "error": exc.message, "code": exc.code}, status_code=400)
        except httpx.HTTPError:
            return JSONResponse({"ok": False, "error": "Không kết nối được API Vinhomes."}, status_code=502)
    return JSONResponse({
        "ok": True, "date": target.date,
        "slots": [{"label": o.label, "place_id": o.place_id,
                   "time_constraint_id": o.time_constraint_id} for o in opts],
    })


@app.post("/api/booking-readiness")
async def booking_readiness() -> JSONResponse:
    """Check optional SDK headers; never submit a booking or expose any token."""
    if _running:
        return JSONResponse({"ok": False, "error": "Đang có phiên đặt sân."}, status_code=409)
    cfg = AppConfig.load()
    if cfg.booking_tokens != "android":
        return JSONResponse({
            "ok": True, "booking_submitted": False, "sdk_enabled": False,
            "transport": cfg.transport,
        })
    provider = AndroidBookingTokens(cfg.device_id)
    try:
        await provider.connect()
        headers = await provider.get_headers()
        return JSONResponse({
            "ok": True, "booking_submitted": False, "sdk_enabled": True,
            "recaptcha_available": "recaptchaEnterprise" in headers,
            "app_check_available": "appCheckToken" in headers,
            "transport": cfg.transport,
        })
    except BookingTokenError as exc:
        return JSONResponse({"ok": False, "error": str(exc), "booking_submitted": False}, status_code=503)
    finally:
        await provider.close()


def _disarm() -> None:
    """Xoá cờ 'armed' xuống đĩa để lần khởi động sau KHÔNG tự chạy lại phiên đã kết thúc/huỷ."""
    try:
        cfg = AppConfig.load()
        if cfg.sniper.armed:
            cfg.sniper.armed = False
            cfg.save()
    except Exception:  # noqa: BLE001 — dọn cờ là best-effort, không được làm hỏng luồng chính
        pass


@app.post("/api/stop")
async def stop() -> JSONResponse:
    global _task, _running
    _disarm()   # huỷ tay -> gỡ cờ để restart sau không tự chạy lại
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
        _running = False
        return JSONResponse({"ok": True})
    return JSONResponse({"ok": False, "error": "Không có phiên nào đang chạy."}, status_code=400)


@app.get("/api/status")
async def status() -> JSONResponse:
    cfg = AppConfig.load()
    return JSONResponse({
        "running": _running, "fire_at": cfg.sniper.fire_at_iso, "result": _last_result,
        "date": cfg.target.date, "dates": cfg.target.dates,
        "mode": cfg.sniper.mode, "transport": cfg.transport, "booking_tokens": cfg.booking_tokens,
    })


@app.post("/api/cancel")
async def api_cancel(payload: dict | None = None) -> JSONResponse:
    """Hủy sân ĐÃ ĐẶT. Nhận {booking_id} hoặc {transaction_id}; thiếu cả hai -> dùng
    transaction_id của lần đặt gần nhất. Giải transactionId -> bookingId qua get-by-transaction
    rồi gọi Booking.cancel. KHÔNG cần OTP cho sân 0đ (xác nhận 2026-10-27)."""
    if _running:
        return JSONResponse({"ok": False, "error": "Đang chạy phiên; dừng (Huỷ lịch) trước khi hủy sân."}, status_code=409)
    cfg = AppConfig.load()
    token = _saved_token["token"]
    if token is None or token.expired:
        return JSONResponse({"ok": False, "error": "Đăng nhập trên Web UI trước khi hủy."}, status_code=400)
    payload = payload or {}
    booking_id = payload.get("booking_id")
    txn = payload.get("transaction_id") or (_last_result or {}).get("transaction_id")
    async with client_mod.make_client(headers={"device-id": cfg.device_id}, transport_mode=cfg.transport) as http:
        auth = Auth(http, cfg.account.phone, "")
        auth.token = token
        booking = Booking(http, auth)
        if not booking_id:
            if not txn:
                return JSONResponse({"ok": False, "error": "Không có sân nào để hủy (thiếu mã giao dịch)."}, status_code=400)
            try:
                r = await http.get("/utility/v0/customer-utility/get-by-transaction",
                                   headers=auth.auth_headers(), params={"transactionId": txn})
                data = r.json().get("data")
                data = data[0] if isinstance(data, list) else data
                booking_id = data.get("id") if isinstance(data, dict) else None
            except (httpx.HTTPError, ValueError, KeyError, AttributeError):
                booking_id = None
            if not booking_id:
                return JSONResponse({"ok": False, "error": "Không tra được mã đặt lịch từ giao dịch."}, status_code=400)
        res = await booking.cancel(int(booking_id))
    if res.success:
        hub.log(f"🗑️ {res.message} (#{booking_id})")
        _mark_returned(txn, booking_id)
        return JSONResponse({"ok": True, "message": res.message, "booking_id": booking_id})
    return JSONResponse({"ok": False, "error": res.message}, status_code=400)


def _mark_returned(txn, booking_id) -> None:
    """Sân vừa hủy thành công -> kết quả của ngày đó thôi báo "đã đặt" (phiếu, hàng đợi)."""
    last = _last_result or {}
    if not txn:
        return
    if last.get("transaction_id") == txn and last.get("target"):
        target = Target(**last["target"])
    else:
        day = next((d for d, r in (last.get("by_date") or {}).items()
                    if r.get("transaction_id") == txn), None)
        if day is None:
            return
        r = last["by_date"][day]
        target = Target(date=day, want_hours=r.get("hours") or [], area_names=r.get("areas") or [])
    _store_result("cancelled", f"Đã hủy sân đã đặt (#{booking_id}), sân trả lại hệ thống",
                  target, txn, returned=True)


LOGIN_RETRY_NEAR_S = 600      # còn dưới chừng này giây tới giờ bắn: thử lại login mỗi 3s
LOGIN_RETRY_MAX_WAIT_S = 300  # còn xa giờ bắn: giãn dần 3, 6, 12... tối đa chừng này giây


def _login_retry_wait(n: int, until_fire_s: float) -> float:
    """Chờ bao lâu trước lần login thứ n+1. 6/12 tối IAM trả 503 liên tục: thử mỗi 3s suốt đêm là
    ~13.000 lệnh login (503 của nginx cũng là mã chặn tần suất mặc định). Xa giờ bắn thì giãn dần,
    nhưng không ngủ lố vào 10 phút cuối; gần giờ bắn thì 3s như cũ."""
    if until_fire_s <= LOGIN_RETRY_NEAR_S:
        return 3.0
    wait = min(LOGIN_RETRY_MAX_WAIT_S, 3.0 * 2 ** max(0, n - 1))
    return max(3.0, min(wait, until_fire_s - LOGIN_RETRY_NEAR_S))


EDGE_BLOCK_RECHECK_S = 20.0    # bị chặn ở tầng Cloudflare/nginx: hỏi lại user/me sau chừng này giây


def _edge_blocked(r) -> bool:
    """Phản hồi KHÔNG phải của app (Cloudflare / nginx chặn hay lỗi): 403/429/5xx mà thân không phải JSON.
    Token bị hủy thật thì app trả 401 JSON. 7/12 08:27 Cloudflare trả 403 HTML cho mọi lệnh; code cũ
    coi là token hỏng, bỏ token đang tốt rồi dội 59 lệnh đăng nhập và bỏ phiên."""
    if r.status_code not in (403, 429) and r.status_code < 500:
        return False
    headers = getattr(r, "headers", None) or {}
    if headers.get("cf-mitigated"):
        return True
    return "json" not in (headers.get("content-type") or "").lower()


async def _ensure_logged_in(auth: Auth, http: httpx.AsyncClient, log, fire_epoch: float,
                            need_until: float = 0.0) -> bool:
    """Đảm bảo có token MÁY CHỦ còn chấp nhận và còn hạn tới `need_until`; không thì login retry.

    Phải hỏi máy chủ (user/me), không chỉ đọc hạn trong JWT: mỗi tài khoản chỉ 1 phiên sống —
    đăng nhập ở app điện thoại / máy khác làm token của tool 401 ngay (đo 2026-10-29, api_notes 4h)."""
    import time
    # 1. Thử token mới nhất đã biết (đăng nhập trên web) rồi token phiên đang dùng.
    candidates = [t for t in (_saved_token["token"], auth.token) if t is not None]
    if len(candidates) == 2 and candidates[0].access == candidates[1].access:
        candidates.pop()
    for tok in candidates:
        if tok.expires_at and tok.expires_at < need_until:
            log("⚠️ Token sẽ hết hạn trước khi bắn xong -> đăng nhập lại cho chắc.")
            continue
        auth.token = tok
        try:
            r = await http.get("/customer/v0/user/me", headers=auth.auth_headers())
            # Bị chặn ở tầng ngoài (không phải app trả lời): token chưa chắc hỏng -> GIỮ token, không
            # đăng nhập dồn dập (dễ bị chặn lâu hơn); hỏi lại thưa tới sát giờ bắn rồi vẫn bắn.
            while _edge_blocked(r):
                left = fire_epoch - time.time()
                if left <= 5:
                    log(f"⚠️ Máy chủ vẫn chặn ở tầng ngoài (HTTP {r.status_code}, không phải app trả lời) tới "
                        "sát giờ bắn — GIỮ token đang có và vẫn bắn.")
                    return True
                log(f"⚠️ Máy chủ chặn ở tầng ngoài (HTTP {r.status_code}, không phải app trả lời) — giữ token, "
                    f"hỏi lại sau {min(EDGE_BLOCK_RECHECK_S, left - 5):.0f}s.")
                await asyncio.sleep(min(EDGE_BLOCK_RECHECK_S, left - 5))
                r = await http.get("/customer/v0/user/me", headers=auth.auth_headers())
            if r.status_code == 200:
                log("✅ Token còn hiệu lực trên máy chủ.")
                return True
            log(f"⚠️ Token bị máy chủ từ chối ({r.status_code}) — có thể do đăng nhập ở app/máy khác.")
        except httpx.HTTPError as e:
            log(f"⚠️ Không kiểm được token: {e!r}.")

    # 2. Login CÓ RETRY: lỗi tạm thời thì thử lại tới gần giờ bắn; chỉ dừng nếu sai mật khẩu.
    log("🔐 Đăng nhập...")
    n = 0
    # Luôn thử ít nhất 1 lần — kể cả khi giờ bắn đã qua (sân đã mở, đặt ngay).
    while n == 0 or time.time() < fire_epoch - 2:
        n += 1
        try:
            await auth.login()
            _saved_token["token"] = auth.token
            save_token(auth.token)
            log(f"✅ Đăng nhập OK (lần {n}).")
            return True
        except LoginError as e:
            if e.wrong_credentials:
                log(f"⛔ Sai tài khoản/mật khẩu (401): {e.message}. Dừng.")
                return False
            log(f"⚠️ Login lần {n} lỗi tạm thời: {e}. Thử lại sau "
                f"{_login_retry_wait(n, fire_epoch - time.time()):.0f}s...")
        except Exception as e:  # noqa: BLE001
            log(f"⚠️ Login lần {n} lỗi: {e!r}. Thử lại sau "
                f"{_login_retry_wait(n, fire_epoch - time.time()):.0f}s...")
        await asyncio.sleep(_login_retry_wait(n, fire_epoch - time.time()))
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


async def _run_ui_session(cfg: AppConfig, target: Target, fire_epoch: float, log) -> AttemptResult:
    """Đường 'ui': canh giờ bằng đồng hồ máy rồi lái app thật tap đặt sân.

    Dùng lại bộ canh giờ sniper.run với offset=0 (08:30 là mốc giờ địa phương). prewarm =
    prestage (mở app, về Danh sách tiện ích, hâm nóng accessibility service)."""
    from .ui_driver import UiDriver
    from .ui_booking import UiBooking

    import dataclasses

    driver = UiDriver()
    ui = UiBooking(driver, target, log)
    log("📱 Chế độ UI: sẽ lái app thật trên emulator (né 1321 vì app tự kèm reCAPTCHA/App Check).")

    # Nhịp bắn riêng cho UI: mỗi lượt tap mất vài giây, và phải kiên trì bắn lại xuyên qua
    # mốc mở 08:30 (hộp thoại 'ngoài khung giờ') + lúc tranh slot. Cửa sổ 2 phút, giãn 1.5s.
    ui_settings = dataclasses.replace(
        cfg.sniper, lead_ms=0, burst_window_ms=120_000, max_attempts=40, burst_interval_ms=1500,
    )

    async def prewarm() -> None:
        await ui.prestage()

    return await run(fire_epoch, 0.0, ui.attempt, ui_settings, log, prewarm=prewarm)


def _pop_queue_date(day: str) -> None:
    """Xong một ngày (đặt được hay không) -> bỏ khỏi hàng đợi trên đĩa. Chỉ đụng hàng đợi,
    không ghi đè phần cấu hình khác (vd tài khoản vừa đăng nhập lại giữa các ngày)."""
    cfg = AppConfig.load()
    cfg.target.dates = [d for d in cfg.target.dates if d != day]
    cfg.target.overrides.pop(day, None)
    _apply_schedule(cfg)
    cfg.save()


async def _run_session(cfg: AppConfig) -> None:
    """Chạy cả hàng đợi: lần lượt từng ngày chơi, mỗi ngày bắn lúc giờ mở của hôm trước."""
    global _running
    _running = True
    log = hub.log
    target = cfg.target.for_date(cfg.target.date)
    try:
        first = True
        while True:
            if not first:
                cfg = AppConfig.load()   # đọc lại: hàng đợi đã bớt ngày vừa xong
            _apply_schedule(cfg)     # auto: tính lại "8:30 gần nhất → hôm sau" theo giờ hiện tại
            if not cfg.target.date or not cfg.sniper.fire_at_iso:
                break
            target = cfg.target.for_date(cfg.target.date)
            left = len(cfg.target.dates)
            await _run_one(cfg, target, left)
            if cfg.sniper.auto_schedule:
                break
            _pop_queue_date(target.date)
            first = False
            if left > 1:
                log(f"📋 Xong ngày {target.date}. Hàng đợi còn {left - 1} ngày.")
    except asyncio.CancelledError:
        log("🛑 Đã HUỶ lịch bắn (STOP).")
        _store_result("cancelled", "Đã huỷ lịch bắn", target)
    finally:
        _running = False
        _disarm()   # phiên đã kết thúc -> gỡ cờ để restart sau không chạy lại phiên cũ
        log("— Kết thúc phiên —")


async def _late_waves(catalog: Catalog, booking: Booking, target: Target, settings, log,
                      first: AttemptResult) -> AttemptResult:
    """Phát T+0 không đặt được -> tối đa `late_waves` đợt thử muộn (docs/decisions.md #010).
    Mỗi đợt chờ `late_retry_after_s` kể từ khi đợt trước kết thúc để mọi lệnh cũ ra khỏi cửa sổ
    rate-limit 60s. Đợt sau chỉ chạy khi đợt trước thấy sân trống mà không đặt được."""
    waves = max(0, settings.late_waves)
    result = first
    if waves == 0:
        return first
    for wave in range(1, waves + 1):
        log(f"⏳ Chưa đặt được ({result.message}) -> đợt thử muộn {wave}/{waves} sau "
            f"{settings.late_retry_after_s:.0f}s (xem lại sân từ đầu).")
        await asyncio.sleep(settings.late_retry_after_s)
        log(f"🔁 Đợt thử muộn {wave}/{waves}: xem lại sân từ đầu.")
        late, hope = await late_retry(catalog, booking, target, log=log)
        if late.success:
            log(f"✅ TRÚNG ở đợt thử muộn {wave}: {late.message}")
            return late
        result = AttemptResult(False, f"{first.message} · đợt muộn {wave}: {late.message}",
                               retryable=False, code=late.code)
        if late.code in (401, QUOTA_EXCEEDED_CODE) or not hope:
            break
    log(f"❌ Không đặt được sau {waves} đợt thử muộn. Kết quả cuối: {result.message}")
    return result


RELEASE_RELOGIN_WAIT_S = 600.0   # canh sân nhả bị 401 (owner mở app): chờ chừng này rồi mới đăng nhập lại
RELEASE_RELOGIN_MAX = 8          # tối đa chừng này lần đăng nhập lại mỗi ngày


def _release_until_epoch(hhmm: str, now: float | None = None) -> float | None:
    """ "HH:MM" giờ VN của HÔM NAY -> epoch; None nếu trống/sai định dạng."""
    try:
        hh, mm = (int(x) for x in hhmm.strip().split(":"))
        day = datetime.fromtimestamp(time.time() if now is None else now, tz=VN_TZ)
        return day.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
    except (ValueError, AttributeError):
        return None


def _release_watch_wanted(cfg: AppConfig, result: AttemptResult) -> bool:
    """Canh sân nhả chỉ chạy khi phát 08:30 không đặt được vì lý do bình thường (không phải 401/1102/bị chặn)."""
    until = _release_until_epoch(cfg.sniper.release_watch_until)
    if until is None or time.time() >= until or result.success:
        return False
    return result.code not in (401, QUOTA_EXCEEDED_CODE) and "chặn" not in result.message \
        and "Cloudflare" not in result.message


async def _release_watch(cfg: AppConfig, target: Target, catalog: Catalog, booking: Booking, auth: Auth,
                         http: httpx.AsyncClient, log, first: AttemptResult) -> AttemptResult:
    """#017: sau phát 08:30 hỏng, canh sân nhả tới `release_watch_until`. Bị 401 (đăng nhập nơi khác) thì chờ
    10 phút rồi đăng nhập lại, tối đa RELEASE_RELOGIN_MAX lần."""
    until = _release_until_epoch(cfg.sniper.release_watch_until)
    period = max(5.0, cfg.sniper.release_watch_period_s)
    log(f"👀 Canh sân nhả tới {cfg.sniper.release_watch_until}: mỗi {period:.0f}s xem → ticket-info → book từng sân "
        f"đã chọn, kể cả khi hiện KÍN. Đặt được thì GIỮ vé.")
    relog = 0
    while True:
        r = await watch_released(catalog, booking, target, until, period, log=log)
        if r.success:
            log(f"✅ ĐẶT ĐƯỢC sân nhả: {r.message}")
            _store_result("success", r.message, target, r.transaction_id)
            return r
        if r.code == 401 and relog < RELEASE_RELOGIN_MAX and time.time() + RELEASE_RELOGIN_WAIT_S < until - 60:
            relog += 1
            log(f"⚠️ Phiên bị đá (đăng nhập nơi khác) -> chờ {RELEASE_RELOGIN_WAIT_S / 60:.0f} phút rồi đăng nhập "
                f"lại ({relog}/{RELEASE_RELOGIN_MAX}).")
            await asyncio.sleep(RELEASE_RELOGIN_WAIT_S)
            auth.token = None
            _saved_token["token"] = None
            if await _ensure_logged_in(auth, http, log, time.time()):
                continue
            r = AttemptResult(False, "không đăng nhập lại được khi canh sân nhả", retryable=False)
        log(f"⏹ Dừng canh sân nhả: {r.message}")
        _store_result("failed", f"{first.message} · {r.message}", target)
        return r


async def _run_one(cfg: AppConfig, target: Target, left: int = 1) -> None:
    """Bắn cho MỘT ngày chơi. Lỗi của ngày này được ghi lại, không làm dừng cả hàng đợi."""
    import time
    log = hub.log
    token_provider = None
    try:
        fire_epoch = parse_fire_at(cfg.sniper.fire_at_iso)
        _store_result("armed", "Đã hẹn giờ đặt sân", target)
        log(f"⏰ ĐÃ HẸN GIỜ. Mục tiêu: sân {target.utility_id} · ngày {target.date} · "
            f"giờ {target.want_hours} · khu {target.area_names or 'bất kỳ'}"
            + (f" · hàng đợi còn {left} ngày" if left > 1 else ""))
        log(f"   Giờ bắn: {cfg.sniper.fire_at_iso}")
        # Đường UI: lái app thật trên emulator (không cần HTTP/login/offset — xem
        # app/ui_booking.py). 08:30 là mốc giờ ĐỊA PHƯƠNG, thang giây -> dùng đồng hồ máy.
        if cfg.sniper.mode == "ui":
            result = await _run_ui_session(cfg, target, fire_epoch, log)
            _store_result("success" if result.success else "failed", result.message, target,
                          result.transaction_id)
            return

        if cfg.booking_tokens == "android":
            log("🔐 HTTP đặt sân: chuẩn bị SDK cấp token nền, không thao tác UI app.")
            token_provider = AndroidBookingTokens(cfg.device_id)
            await token_provider.connect()

        async with client_mod.make_client(headers={"device-id": cfg.device_id}, transport_mode=cfg.transport) as http:
            auth = Auth(http, cfg.account.phone, cfg.account.get_password())
            # Token phải còn hạn qua hết cửa sổ bắn + các đợt thử muộn (+60s dư), và được MÁY CHỦ chấp nhận.
            need_until = (fire_epoch + cfg.sniper.burst_window_ms / 1000 + 60
                          + max(0, cfg.sniper.late_waves) * (cfg.sniper.late_retry_after_s + 30))
            # Token sống 24h -> dùng/kiểm tra NGAY, không cần chờ sát giờ mới login.
            if not await _ensure_logged_in(auth, http, log, fire_epoch, need_until):
                _store_result("failed", "Không đăng nhập được; xem nhật ký đăng nhập.", target)
                return

            # T-3 phút: kiểm lại với máy chủ (app điện thoại/máy khác có thể đã đá phiên); còn
            # thời gian để đăng nhập lại có retry mà không lấn vào giờ bắn.
            if fire_epoch - time.time() > 180:
                await _countdown_until(fire_epoch - 180, "⏳ Đang chờ tới giờ bắn,")
                if not await _ensure_logged_in(auth, http, log, fire_epoch, need_until):
                    _store_result("failed", "Không làm mới được phiên đăng nhập trước giờ đặt.", target)
                    return

            if fire_epoch - time.time() > 15:
                await _countdown_until(fire_epoch - 15, "⏳ Đang chờ tới giờ bắn,")
            log("🕐 Đo lệch đồng hồ server...")
            offset, err = await measure_offset_precise(http, "/customer/v0/user/me", deadline=fire_epoch - 5)
            log(f"   offset = {offset*1000:.0f} ms"
                + (f" (sai số ±{err*1000:.0f} ms)" if err != float("inf") else " (không đo được, dùng giờ máy)"))
            # Sai số lớn hơn độ trễ cài sẵn -> lùi giờ bắn: bắn sớm thì 1059 ăn mất giới hạn 3 lệnh/60s.
            bias = cfg.sniper.fire_bias_ms / 1000
            shift = 0.7 - bias if err == float("inf") else max(0.0, err - bias + 0.02)
            if shift > 0:
                fire_epoch += shift
                log(f"   lùi giờ bắn {shift*1000:.0f} ms vì sai số đo giờ")

            # Lần cuối trước giờ bắn: ai đó vừa đăng nhập app thì token đã chết -> đăng nhập lại ngay.
            if fire_epoch - time.time() > 2:
                if not await _ensure_logged_in(auth, http, log, fire_epoch, need_until):
                    _store_result("failed", "Token bị hủy sát giờ bắn và không đăng nhập lại được.", target)
                    return

            if token_provider is not None:
                await token_provider.prime()
                log("🔐 Đã có token SDK mới cho một yêu cầu HTTP đặt sân.")

            catalog = Catalog(http, auth)
            booking = Booking(http, auth, token_provider)

            async def prewarm() -> None:
                # API đặt sân bị khoá tới giờ mở (code 1059) nên KHÔNG resolve trước được.
                # Chỉ hâm nóng kết nối TLS bằng endpoint luôn mở (user/me). Transport dart là
                # HTTP/1.1: lúc bắn có 4 lệnh chạy chồng (booking-time ∥ places ∥ ticket-info ∥
                # book nối đuôi) -> cần sẵn 4 kết nối, khỏi bắt tay TLS đúng lúc 08:30.
                results = await asyncio.gather(
                    *(http.get("/customer/v0/user/me", headers=auth.auth_headers()) for _ in range(4)),
                    return_exceptions=True,
                )
                ok = sum(not isinstance(r, BaseException) for r in results)
                log(f"🔥 Đã hâm nóng {ok}/4 kết nối, sẵn sàng bắn khi API mở.")

            # Mốc T-0 danh nghĩa (08:30:00 giờ server, chưa cộng bias/shift) cho chế độ một phát.
            t0_server = parse_fire_at(cfg.sniper.fire_at_iso) - cfg.sniper.fire_bias_ms / 1000

            def _make_attempt():
                if cfg.sniper.single_shot:
                    # #012–#015: một lệnh book; #016 (owner 14/12 "đồng ý, tool làm như tôi"): bị 930 mà
                    # sân còn trống thì xem lại -> ticket-info -> book lại, tối đa single_max_books lệnh.
                    return make_single_shot_attempt(
                        catalog, booking, target, clock=lambda: server_now(offset) - t0_server, log=log,
                        book_at_s=cfg.sniper.single_book_at_s,
                        refresh_at_s=cfg.sniper.single_refresh_at_s or None,
                        check_after_book=cfg.sniper.single_check_after_book,
                        watch_until_s=cfg.sniper.single_watch_until_s,
                        poll_before=cfg.sniper.single_poll_before,
                        gate_deadline_s=cfg.sniper.single_gate_deadline_s or None,
                        max_books=cfg.sniper.single_max_books,
                        retry_until_s=cfg.sniper.single_retry_until_s,
                        fast_rebooks=cfg.sniper.single_fast_rebooks,
                        fast_until_s=cfg.sniper.single_fast_until_s,
                        burst_rate=cfg.sniper.single_burst_rate)
                # attempt tự resolve + đặt ngay tại T-0 (retry xuyên lỗi 1059 tới khi API mở).
                return make_resolve_book_attempt(catalog, booking, target, log=log,
                                                 book_budget=cfg.sniper.book_budget)

            if cfg.sniper.single_shot:
                rf = cfg.sniper.single_refresh_at_s
                again = cfg.sniper.single_max_books > 1 and cfg.sniper.single_retry_until_s > 0
                log(f"🎯 Chế độ {'BẤM LẠI NHƯ TAY' if again else 'MỘT PHÁT'}: xem sân + ticket-info từ T+0"
                    + (f", xem lại lúc T+{rf:.1f}s" if 0 < rf < cfg.sniper.single_book_at_s else "")
                    + (f", book ngay khi ticket-info xong (hạn chót T+"
                       f"{cfg.sniper.single_gate_deadline_s or 5:.0f}s)" if cfg.sniper.single_book_at_s <= 0 else
                       f", book lúc T+{cfg.sniper.single_book_at_s:.1f}s")
                    + (f"; bị báo hết chỗ mà sân còn trống thì xem lại → ticket-info → book lại, tối đa "
                       f"{cfg.sniper.single_max_books} lệnh book, tới T+{cfg.sniper.single_retry_until_s:.0f}s"
                       + (f"; BẤM DỒN {cfg.sniper.single_burst_rate:g} lệnh book/giây"
                          if cfg.sniper.single_burst_rate > 0 else "")
                       + (f", mỗi lần 930 book lại ngay {cfg.sniper.single_fast_rebooks} lần trước khi xem lại"
                          + (f" (trước T+{cfg.sniper.single_fast_until_s:.0f}s: chỉ book lại ngay, không xem lại)"
                             if cfg.sniper.single_fast_until_s > 0 else "")
                          if cfg.sniper.single_fast_rebooks > 0 else "")
                       if again else ", đúng 1 lệnh book, không thử lại")
                    + (", xem lại sân sau lệnh book." if cfg.sniper.single_check_after_book else "."))
                log(f"   Thứ tự khu: {', '.join(target.area_names or []) or 'bất kỳ'}")
            result = await run(fire_epoch, offset, _make_attempt(), cfg.sniper, log, prewarm=prewarm)
            if result.code == 401:
                # Token bị đá TRƯỚC lệnh book (đăng nhập app/máy khác) -> đăng nhập lại, bắn lại 1 lần.
                log("⚠️ Token bị hủy giữa lúc đặt -> đăng nhập lại và bắn lại ngay.")
                auth.token = None
                _saved_token["token"] = None
                if await _ensure_logged_in(auth, http, log, time.time()):
                    result = await run(time.time() + offset, offset, _make_attempt(), cfg.sniper, log)
            if not cfg.sniper.single_shot and not result.success and result.code not in (401, QUOTA_EXCEEDED_CODE):
                result = await _late_waves(catalog, booking, target, cfg.sniper, log, result)
            _store_result("success" if result.success else "failed", result.message, target, result.transaction_id)
            if _release_watch_wanted(cfg, result):
                await _release_watch(cfg, target, catalog, booking, auth, http, log, result)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log(f"💥 Lỗi phiên bắn: {exc!r}")
        _store_result("failed", f"Lỗi phiên đặt: {type(exc).__name__}", target)
    finally:
        if token_provider is not None:
            await token_provider.close()


@app.on_event("startup")
async def _install_dns_pin() -> None:
    """Nếu cấu hình resolve_ip -> ép vh.vinhomes.vn về IP đó (DNS máy có thể trỏ sai/chết)."""
    cfg = AppConfig.load()
    if cfg.resolve_ip:
        client_mod.pin_host(client_mod.base_host(), cfg.resolve_ip)
        hub.log(f"📌 Ghim {client_mod.base_host()} -> {cfg.resolve_ip} (bỏ qua DNS máy).")


@app.on_event("startup")
async def _resume_armed_session() -> None:
    """Nếu tiến trình bị restart trong lúc đang hẹn giờ (cờ armed còn true) -> tự chạy lại
    phiên bắn. Nhờ vậy lịch không mất khi uvicorn/laptop bị khởi động lại trước giờ bắn."""
    global _task, _running
    try:
        cfg = AppConfig.load()
    except Exception:  # noqa: BLE001
        return
    if not cfg.sniper.armed:
        return
    if not cfg.account.phone or not cfg.account.password_enc:
        _disarm()   # thiếu tài khoản thì không chạy được, gỡ cờ luôn
        return
    hub.log("♻️ Phát hiện lịch đang hẹn (armed) — khôi phục phiên bắn sau restart.")
    _running = True
    _task = asyncio.create_task(_run_session(cfg))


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
    app.mount("/static", _NoCacheStatic(directory=WEB_DIR), name="static")
