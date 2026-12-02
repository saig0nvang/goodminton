"""Optional fresh booking headers from the installed APK's SDKs, without app UI.

The HTTP request is still built and sent by Booking. Server acceptance of these
headers is not yet verified; see docs/api-investigation.md.
"""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Protocol

from .config import ROOT


class BookingTokenError(Exception):
    """Sanitized error suitable for logs; must never contain token material."""


class BookingTokenProvider(Protocol):
    async def get_headers(self) -> dict[str, str]: ...


def sdk_headers(payload: dict) -> dict[str, str]:
    """Match Map.toString() passed by this APK to Dio/dart:io HttpHeaders.

    The wire format is inferred from APK + Dio/Dart source, pending a native
    POST capture. It is not JSON: the Dart SDK calls value.toString() on Maps.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get('recaptcha'), dict):
        raise BookingTokenError('SDK trả dữ liệu reCAPTCHA không hợp lệ.')
    recaptcha = payload['recaptcha']
    parts = [recaptcha.get(k) for k in ('token', 'siteKey', 'expectedAction')]
    if not all(isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_./=+\-]+', v) for v in parts):
        raise BookingTokenError('SDK trả dữ liệu reCAPTCHA không hợp lệ.')
    if parts[2] != 'booking_utility':
        raise BookingTokenError('SDK trả sai action đặt tiện ích.')
    headers = {'recaptchaEnterprise': '{token: %s, siteKey: %s, expectedAction: %s}' % tuple(parts)}
    app_check = payload.get('app_check_token')
    if app_check:
        if not isinstance(app_check, str) or not re.fullmatch(r'[A-Za-z0-9_.\-]+', app_check):
            raise BookingTokenError('SDK trả App Check không hợp lệ.')
        headers['appCheckToken'] = app_check
    return headers


class AndroidBookingTokens:
    def __init__(self, device_id: str, *, serial: str = 'emulator-5554'):
        self.device_id = device_id
        self.serial = serial
        self.session = None
        self.script = None
        self._primed: tuple[float, dict[str, str]] | None = None
        self.app_check_available = False

    async def connect(self) -> None:
        try:
            import frida
            import frida_tools
        except ImportError:
            raise BookingTokenError('Thiếu SDK bridge; cài requirements-android.txt.') from None
        adb = ROOT / '.local-tools/platform-tools/adb'
        try:
            proc = await asyncio.create_subprocess_exec(
                str(adb), '-s', self.serial, 'shell', 'pidof', 'com.vinhomes.resident',
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
            pid = int(stdout.strip())
        except (OSError, ValueError, TimeoutError):
            raise BookingTokenError('Không tìm thấy app đã đăng nhập trên emulator; bridge không tự mở UI.') from None

        def attach():
            device = frida.get_device(self.serial, timeout=10)
            with frida.Cancellable() as cancellation:
                import threading
                timer = threading.Timer(35, cancellation.cancel)
                timer.start()
                try:
                    self.session = device.attach(pid)
                finally:
                    timer.cancel()
            bridge = Path(frida_tools.__file__).parent / 'bridges/java.js'
            source = bridge.read_text() + '\n;globalThis.Java = bridge;\n'
            source += Path(__file__).with_name('android_booking_tokens.js').read_text()
            self.script = self.session.create_script(source)
            self.script.load()

        try:
            await asyncio.to_thread(attach)
            meta = await self._rpc('prepare', timeout=45)
            if meta.get('device_id') != self.device_id:
                raise BookingTokenError('device-id của tool khác emulator; chưa gửi yêu cầu đặt.')
        except BookingTokenError:
            await self.close()
            raise
        except Exception:
            await self.close()
            raise BookingTokenError('Không kết nối được SDK bridge trên emulator.') from None
        except asyncio.CancelledError:
            await self.close()
            raise

    async def _rpc(self, name: str, *, timeout: float = 35):
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(getattr(self.script.exports_sync, name)), timeout=timeout,
            )
        except asyncio.CancelledError:
            await self.close()
            raise
        except Exception:
            await self.close()
            raise BookingTokenError('SDK không cấp được token mới; chưa gửi yêu cầu đặt.') from None

    async def prime(self) -> None:
        payload = await self._rpc('headers')
        issued_at = payload.get('issued_at', 0)
        if not isinstance(issued_at, (int, float)) or not 0 <= time.time() - issued_at < 90:
            raise BookingTokenError('Token SDK đã quá hạn hoặc đồng hồ emulator sai.')
        headers = sdk_headers(payload)
        self.app_check_available = 'appCheckToken' in headers
        self._primed = issued_at, headers

    async def get_headers(self) -> dict[str, str]:
        if self._primed is None or time.time() - self._primed[0] >= 90:
            await self.prime()
        _, headers = self._primed
        self._primed = None  # A reCAPTCHA token is consumed by at most one booking POST.
        return headers

    async def close(self) -> None:
        self._primed = None
        session, self.session = self.session, None
        self.script = None
        if session is not None:
            try:
                await asyncio.to_thread(session.detach)
            except Exception:
                pass
