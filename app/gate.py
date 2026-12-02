"""Khoá cả trang bằng MỘT mật khẩu trước khi mở web ra internet.

- Mật khẩu lấy từ biến môi trường APP_PASSWORD (đặt bằng drop-in systemd, KHÔNG để trong repo).
  Trống/không đặt -> chặn hết: quên đặt mật khẩu thì trang khoá, không bao giờ tự mở.
- Mở khoá ở /login -> cookie ký HMAC bằng chính mật khẩu, hạn 30 ngày. Đổi mật khẩu = mọi
  phiên cũ mất hiệu lực, không cần file phiên.
- Sai quá MAX_FAILS lần trong FAIL_WINDOW giây theo IP -> khoá tạm (429). IP thật đến từ
  header proxy (uvicorn --proxy-headers --forwarded-allow-ips=127.0.0.1).
- Middleware ASGI thuần chặn cả http lẫn websocket; chỉ trang /login và CSS là công khai.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import time
from collections import defaultdict, deque
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .config import AppConfig

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
COOKIE = "gm_gate"
SESSION_TTL = 30 * 24 * 3600
MAX_FAILS = 10
FAIL_WINDOW = 15 * 60
PUBLIC_PATHS = {"/login", "/static/app.css"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

_fails: dict[str, deque[float]] = defaultdict(deque)
router = APIRouter()


def _password() -> str:
    return os.environ.get("APP_PASSWORD", "")


def _sign(password: str, exp: int) -> str:
    return hmac.new(password.encode(), f"gm1:{exp}".encode(), hashlib.sha256).hexdigest()


def make_cookie(password: str, now: float | None = None) -> str:
    exp = int((now or time.time()) + SESSION_TTL)
    return f"{exp}.{_sign(password, exp)}"


def cookie_valid(value: str | None, password: str, now: float | None = None) -> bool:
    if not password or not value:
        return False
    exp, _, sig = value.partition(".")
    if not exp.isdigit() or int(exp) < (now or time.time()):
        return False
    return hmac.compare_digest(sig, _sign(password, int(exp)))


def _recent_fails(ip: str, now: float) -> deque[float]:
    q = _fails[ip]
    while q and q[0] <= now - FAIL_WINDOW:
        q.popleft()
    return q


def _cookie_from_scope(scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"cookie":
            jar = SimpleCookie()
            jar.load(value.decode("latin-1"))
            if COOKIE in jar:
                return jar[COOKIE].value
    return None


class GateMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if kind == "http" and scope["path"] in PUBLIC_PATHS:
            return await self.app(scope, receive, send)
        if cookie_valid(_cookie_from_scope(scope), _password()):
            return await self.app(scope, receive, send)

        if kind == "websocket":
            await receive()  # websocket.connect — từ chối trước khi accept
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["path"].startswith("/api/"):
            response = JSONResponse({"ok": False, "error": "Trang đang khoá.", "login": "/login"},
                                    status_code=401)
        else:
            response = RedirectResponse("/login", status_code=303)
        await response(scope, receive, send)


def _render(msg: str, tone: str = "idle", status: int = 200, locked: bool = False) -> HTMLResponse:
    page = (WEB_DIR / "login.html").read_text(encoding="utf-8")
    page = (page.replace("{{open_time}}", html.escape(AppConfig.load().sniper.open_time))
                .replace("{{tone}}", tone)
                .replace("{{msg}}", html.escape(msg))
                .replace("{{disabled}}", "disabled" if locked else ""))
    return HTMLResponse(page, status_code=status)


HINT = "Mở khoá một lần, trình duyệt này nhớ trong 30 ngày."


@router.get("/login", response_model=None)
async def login_page(request: Request) -> HTMLResponse | RedirectResponse:
    password = _password()
    if not password:
        return _render("Máy chủ chưa đặt mật khẩu (APP_PASSWORD) nên trang đang khoá hẳn.",
                       "bad", 503, locked=True)
    if cookie_valid(request.cookies.get(COOKIE), password):
        return RedirectResponse("/", status_code=303)
    return _render(HINT)


@router.post("/login", response_model=None)
async def login_submit(request: Request) -> HTMLResponse | RedirectResponse:
    password = _password()
    if not password:
        return _render("Máy chủ chưa đặt mật khẩu (APP_PASSWORD) nên trang đang khoá hẳn.",
                       "bad", 503, locked=True)
    ip = request.client.host if request.client else "?"
    now = time.time()
    fails = _recent_fails(ip, now)
    if len(fails) >= MAX_FAILS:
        wait = max(1, round((fails[0] + FAIL_WINDOW - now) / 60))
        return _render(f"Sai quá {MAX_FAILS} lần. Thử lại sau {wait} phút.", "bad", 429, locked=True)

    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    given = (form.get("password") or [""])[0]
    if not hmac.compare_digest(given.encode(), password.encode()):
        fails.append(now)
        left = MAX_FAILS - len(fails)
        if left <= 0:
            return _render(f"Sai quá {MAX_FAILS} lần. Thử lại sau {FAIL_WINDOW // 60} phút.",
                           "bad", 429, locked=True)
        return _render(f"Sai mật khẩu. Còn {left} lần thử.", "bad", 401)

    fails.clear()
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, make_cookie(password), max_age=SESSION_TTL, httponly=True,
                        samesite="lax", secure=request.url.hostname not in LOOPBACK_HOSTS)
    return response


@router.post("/logout")
async def logout() -> RedirectResponse:
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(COOKIE)
    return response
