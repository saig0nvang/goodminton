"""Đăng nhập SĐT + mật khẩu, giữ token.

Endpoint & header xác nhận qua mitmproxy — xem docs/api_notes.md mục 1.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass

import httpx


def decode_jwt_exp(token: str) -> float | None:
    """Đọc field 'exp' (epoch giây) từ JWT — chỉ giải mã payload, KHÔNG cần verify chữ ký
    (đủ dùng để hiện hạn dùng cho người xem, không dùng cho việc xác thực bảo mật)."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return float(data["exp"])
    except Exception:
        return None


class LoginError(Exception):
    def __init__(self, status: int, code, message: str):
        super().__init__(f"[{status}] code={code}: {message}")
        self.status = status
        self.code = code
        self.message = message

    @property
    def wrong_credentials(self) -> bool:
        # 401 (sai mật khẩu) — không nên retry; 400/429/5xx thường tạm thời -> retry được.
        return self.status == 401 or self.code in {4010003, "4010003"}


@dataclass
class Token:
    access: str
    refresh: str = ""
    expires_at: float = 0.0  # epoch giây; 0 = không rõ hạn (JWT không thấy expiresIn tường minh)

    @property
    def expired(self) -> bool:
        return self.expires_at != 0 and time.time() > self.expires_at - 30


class Auth:
    def __init__(self, client: httpx.AsyncClient, phone: str, password: str):
        self.client = client
        self.phone = phone
        self.password = password
        self.token: Token | None = None

    async def login(self) -> Token:
        resp = await self.client.post(
            "/iam/v0/security/oauth-login",
            json={"username": self.phone, "password": self.password},
        )
        if resp.status_code != 200:
            try:
                j = resp.json()
                raise LoginError(resp.status_code, j.get("code"), j.get("message") or "")
            except ValueError:
                raise LoginError(resp.status_code, None, resp.text[:200])
        data = resp.json()["data"]
        exp = decode_jwt_exp(data["accessToken"]) or 0.0
        self.token = Token(access=data["accessToken"], refresh=data.get("refreshToken", ""), expires_at=exp)
        return self.token

    async def refresh_token(self) -> Token:
        # Chưa bắt được endpoint refresh riêng (docs/api_notes.md mục 1) — tạm login lại.
        return await self.login()

    async def ensure(self) -> Token:
        if self.token is None:
            return await self.login()
        if self.token.expired:
            return await self.refresh_token()
        return self.token

    def invalidate(self) -> None:
        """Gọi khi nhận 401 để lần sau ensure() bắt buộc login lại."""
        self.token = None

    def auth_headers(self) -> dict[str, str]:
        assert self.token is not None, "chưa login"
        return {"x-vinhome-token": self.token.access}
