import json
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.auth import Auth, Token
from app.booking import Booking
from app.booking_tokens import AndroidBookingTokens, BookingTokenError, sdk_headers
from app.catalog import BookingOption


def token_payload(token='fresh-sdk-token'):
    return {'recaptcha': {'token': token, 'siteKey': 'test-key', 'expectedAction': 'booking_utility'},
            'issued_at': time.time(), 'app_check_token': None}


class BookingTokenTests(unittest.IsolatedAsyncioTestCase):
    def test_header_matches_dart_map_and_omits_unavailable_appcheck(self):
        headers = sdk_headers(token_payload())
        self.assertEqual(headers, {'recaptchaEnterprise':
            '{token: fresh-sdk-token, siteKey: test-key, expectedAction: booking_utility}'})

    def test_invalid_sdk_data_does_not_leak_into_error(self):
        payload = token_payload('secret\r\ninjected-header: secret')
        with self.assertRaises(BookingTokenError) as raised:
            sdk_headers(payload)
        self.assertNotIn('secret', str(raised.exception))

    async def test_each_post_gets_a_new_token_and_does_not_modify_client_headers(self):
        seen = []
        provider = AsyncMock()
        provider.get_headers.side_effect = [{'recaptchaEnterprise': 'first'}, {'recaptchaEnterprise': 'second'}]

        def respond(request):
            seen.append(request.headers['recaptchaEnterprise'])
            self.assertNotIn('recaptchaEnterprise', json.loads(request.content))
            return httpx.Response(200, json={'data': {'transactionId': len(seen)}})

        async with httpx.AsyncClient(base_url='https://example.test', transport=httpx.MockTransport(respond)) as client:
            auth = Auth(client, '', '')
            auth.token = Token('test-token')
            booking = Booking(client, auth, provider)
            for _ in range(2):
                self.assertTrue((await booking.book(BookingOption(0, 826, 587, 78, 'test'))).success)
            self.assertNotIn('recaptchaEnterprise', client.headers)
        self.assertEqual(seen, ['first', 'second'])

    async def test_sdk_failure_does_not_send_a_booking(self):
        provider = AsyncMock()
        provider.get_headers.side_effect = BookingTokenError('SDK unavailable')
        respond = unittest.mock.Mock()
        async with httpx.AsyncClient(base_url='https://example.test', transport=httpx.MockTransport(respond)) as client:
            auth = Auth(client, '', '')
            auth.token = Token('test-token')
            result = await Booking(client, auth, provider).book(BookingOption(0, 826, 587, 78, 'test'))
        self.assertFalse(result.retryable)
        respond.assert_not_called()

    async def test_primed_token_is_consumed_once(self):
        provider = AndroidBookingTokens('test-device')
        with patch.object(provider, '_rpc', AsyncMock(side_effect=[token_payload('first'), token_payload('second')])) as rpc:
            await provider.prime()
            self.assertIn('first', (await provider.get_headers())['recaptchaEnterprise'])
            self.assertIn('second', (await provider.get_headers())['recaptchaEnterprise'])
            self.assertEqual(rpc.await_count, 2)

    async def test_old_token_is_rejected_before_post(self):
        provider = AndroidBookingTokens('test-device')
        payload = token_payload()
        payload['issued_at'] -= 121
        with patch.object(provider, '_rpc', AsyncMock(return_value=payload)):
            with self.assertRaises(BookingTokenError):
                await provider.get_headers()
