import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from curl_cffi import CurlOpt, CurlHttpVersion
from curl_cffi.requests.exceptions import Timeout

from app.transport import CurlTransport, DART_JA3


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_dart_profile_uses_measured_tls_without_chrome_or_alpn(self):
        session = SimpleNamespace(close=AsyncMock())
        with patch("app.transport.AsyncSession", return_value=session) as create:
            transport = CurlTransport({'example.test': '127.0.0.1'}, tls_profile='dart')
            await transport.aclose()
        args = create.call_args.kwargs
        self.assertNotIn('impersonate', args)
        self.assertEqual(args['ja3'], DART_JA3)
        self.assertEqual(args['http_version'], CurlHttpVersion.V1_1)
        self.assertEqual(args['curl_options'][CurlOpt.SSL_ENABLE_ALPN], 0)
        self.assertEqual(args['curl_options'][CurlOpt.RESOLVE], ['example.test:443:127.0.0.1'])

    async def test_decoded_body_is_not_decompressed_twice(self):
        session = SimpleNamespace(request=AsyncMock(return_value=SimpleNamespace(
            status_code=200, content=b'{"ok":true}', http_version=3,
            headers=httpx.Headers({"content-encoding": "br", "content-length": "99"}),
        )), close=AsyncMock())
        with patch("app.transport.AsyncSession", return_value=session):
            async with httpx.AsyncClient(transport=CurlTransport()) as client:
                response = await client.post("https://example.test/path?x=1", json={"n": 3})
        self.assertEqual(response.json(), {"ok": True})
        args = session.request.call_args
        self.assertEqual(args.args, ("POST", "https://example.test/path?x=1"))
        self.assertEqual(args.kwargs["data"], b'{"n":3}')
        self.assertFalse(args.kwargs["allow_redirects"])
        session.close.assert_awaited_once()

    async def test_curl_timeout_becomes_httpx_timeout(self):
        session = SimpleNamespace(request=AsyncMock(side_effect=Timeout("timeout")), close=AsyncMock())
        with patch("app.transport.AsyncSession", return_value=session):
            async with httpx.AsyncClient(transport=CurlTransport()) as client:
                with self.assertRaises(httpx.ReadTimeout):
                    await client.get("https://example.test/path")
