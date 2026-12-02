import asyncio
import math
import time
import unittest
from email.utils import formatdate

import httpx

from app.timesync import measure_offset_precise


def fake_server(true_offset: float, one_way: float):
    """Máy chủ giả: đồng hồ lệch `true_offset`, header Date làm tròn xuống giây như thật."""
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(one_way)
        server_now = time.time() + true_offset
        response = httpx.Response(401, headers={"Date": formatdate(math.floor(server_now), usegmt=True)})
        await asyncio.sleep(one_way)
        return response
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://x")


class MeasureOffsetTests(unittest.IsolatedAsyncioTestCase):
    async def test_estimate_brackets_true_offset_far_tighter_than_one_second(self):
        async with fake_server(0.37, 0.015) as client:
            offset, err = await measure_offset_precise(client, "/me", samples=6)
        self.assertLessEqual(abs(offset - 0.37), err + 0.01)
        self.assertLess(err, 0.1)

    async def test_no_date_header_reports_unknown(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)), base_url="https://x")
        async with client:
            offset, err = await measure_offset_precise(client, "/me", samples=2)
        self.assertEqual((offset, err), (0.0, math.inf))


if __name__ == '__main__':
    unittest.main()
