"""Verified TLS connections using either Chrome or the measured APK profile."""
from __future__ import annotations

import httpx
from curl_cffi import CurlOpt, CurlHttpVersion
from curl_cffi.requests import AsyncSession
from curl_cffi.requests.exceptions import RequestException, Timeout

# Measured on APK 1.6.0 / Dart 3.12.1 / ARM32 emulator, 2026-10-26.
# This matches JA3, ALPN, signature algorithms and supported versions observed
# at our local TLS listener. It does not prove server booking acceptance.
DART_JA3 = (
    "771,4867-4865-4866-52393-52392-49195-49199-49196-49200-49161-49171-49162-49172-156-157-47-53,"
    "0-23-65281-10-11-35-13-51-45-43,29-23-24,0"
)
DART_SIGNATURE_ALGORITHMS = [
    "ecdsa_secp256r1_sha256", "rsa_pss_rsae_sha256", "rsa_pkcs1_sha256",
    "ecdsa_secp384r1_sha384", "rsa_pss_rsae_sha384", "rsa_pkcs1_sha384",
    "rsa_pss_rsae_sha512", "rsa_pkcs1_sha512", "rsa_pkcs1_sha1",
]


class CurlTransport(httpx.AsyncBaseTransport):
    def __init__(self, resolve: dict[str, str] | None = None, *, tls_profile: str = "chrome"):
        self.tls_profile = tls_profile
        options = {}
        if resolve:
            options[CurlOpt.RESOLVE] = [f"{host}:443:{ip}" for host, ip in resolve.items()]
        if tls_profile == "dart":
            options[CurlOpt.SSL_ENABLE_ALPN] = 0
            self.session = AsyncSession(
                default_headers=False, max_clients=40, curl_options=options,
                ja3=DART_JA3, http_version=CurlHttpVersion.V1_1,
                extra_fp={
                    "tls_grease": False, "tls_permute_extensions": False,
                    "tls_signature_algorithms": DART_SIGNATURE_ALGORITHMS,
                },
            )
        elif tls_profile == "chrome":
            self.session = AsyncSession(
                impersonate="chrome", default_headers=False, max_clients=40,
                curl_options=options,
            )
        else:
            raise ValueError("Unknown TLS profile")

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        limits = request.extensions.get("timeout", {})
        connect = limits.get("connect") or 5.0
        total = connect + (limits.get("read") or 10.0) + (limits.get("write") or 5.0)
        request_headers = list(request.headers.multi_items())
        if self.tls_profile == "dart":
            # dart:io adds gzip and uses implicit HTTP/1.1 keep-alive. Avoid the
            # extra defaults added by httpx/libcurl on top of the APK headers.
            request_headers = [(k, v) for k, v in request_headers
                               if k.lower() not in {"accept", "connection", "accept-encoding"}]
            request_headers.extend([("Accept", None), ("Accept-Encoding", "gzip")])
        try:
            response = await self.session.request(
                request.method, str(request.url),
                headers=request_headers,
                data=await request.aread(), timeout=(connect, total),
                allow_redirects=False, discard_cookies=True,
            )
        except Timeout as exc:
            raise httpx.ReadTimeout("API request timed out", request=request) from exc
        except RequestException as exc:
            raise httpx.ConnectError("API connection failed", request=request) from exc
        # libcurl already decoded gzip/br. Removing encoding and encoded length
        # prevents httpx from decompressing the same body a second time.
        headers = [
            (k, v) for k, v in response.headers.multi_items()
            if k.lower() not in ("content-encoding", "content-length")
        ]
        return httpx.Response(
            response.status_code, headers=headers, content=response.content,
            extensions={"http_version": b"HTTP/2" if response.http_version == 3 else b"HTTP/1.1"},
        )

    async def aclose(self) -> None:
        await self.session.close()
