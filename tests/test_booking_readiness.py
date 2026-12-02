import json
import unittest
from unittest.mock import AsyncMock, patch

from app import main
from app.booking_tokens import BookingTokenError
from app.config import AppConfig


class ReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_readiness_never_returns_token_material_or_submits_a_booking(self):
        provider = AsyncMock()
        provider.get_headers.return_value = {'recaptchaEnterprise': 'SECRET', 'appCheckToken': 'SECRET2'}
        cfg = AppConfig(booking_tokens='android')
        with patch.object(main.AppConfig, 'load', return_value=cfg), \
                patch.object(main, '_running', False), \
                patch.object(main, 'AndroidBookingTokens', return_value=provider), \
                patch.object(main.Booking, 'book', AsyncMock()) as book:
            result = await main.booking_readiness()
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('SECRET', result.body.decode())
        self.assertFalse(json.loads(result.body)['booking_submitted'])
        book.assert_not_awaited()
        provider.close.assert_awaited_once()

    async def test_sdk_failure_is_reported_without_starting_a_session(self):
        provider = AsyncMock()
        provider.connect.side_effect = BookingTokenError('SDK unavailable')
        with patch.object(main.AppConfig, 'load', return_value=AppConfig(booking_tokens='android')), \
                patch.object(main, '_running', False), \
                patch.object(main, 'AndroidBookingTokens', return_value=provider):
            result = await main.booking_readiness()
            self.assertFalse(main._running)
        self.assertEqual(result.status_code, 503)
        self.assertFalse(json.loads(result.body)['booking_submitted'])
        provider.get_headers.assert_not_awaited()
        provider.close.assert_awaited_once()
