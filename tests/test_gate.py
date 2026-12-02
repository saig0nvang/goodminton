import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import gate, main

PASSWORD = 'test-only-password'


class GateTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'APP_PASSWORD': PASSWORD})
        self.env.start()
        gate._fails.clear()
        # https để trình duyệt giả gửi lại cookie Secure; không dùng `with` -> không chạy startup
        self.client = TestClient(main.app, base_url='https://testserver', follow_redirects=False)

    def tearDown(self):
        self.env.stop()
        gate._fails.clear()

    def login(self, password=PASSWORD):
        return self.client.post('/login', data={'password': password})

    def test_locked_without_cookie(self):
        self.assertEqual(self.client.get('/').status_code, 303)
        self.assertEqual(self.client.get('/').headers['location'], '/login')
        self.assertEqual(self.client.get('/static/app.js').status_code, 303)
        self.assertEqual(self.client.get('/api/config').status_code, 401)
        self.assertEqual(self.client.post('/api/start').status_code, 401)
        self.assertEqual(self.client.post('/api/cancel', json={}).status_code, 401)

    def test_websocket_rejected_without_cookie(self):
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect('/ws'):
                pass

    def test_login_page_and_css_are_public(self):
        page = self.client.get('/login')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Mở khoá', page.text)
        self.assertNotIn('{{', page.text)
        self.assertEqual(self.client.get('/static/app.css').status_code, 200)

    def test_correct_password_unlocks_then_logout_locks(self):
        response = self.login()
        self.assertEqual(response.status_code, 303)
        cookie = response.headers['set-cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('Secure', cookie)
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/static/app.js').status_code, 200)
        self.assertEqual(self.client.post('/logout').status_code, 303)
        self.assertEqual(self.client.get('/').status_code, 303)

    def test_page_and_scripts_are_revalidated_after_deploy(self):
        self.login()
        for path in ('/', '/static/app.js', '/static/app.css'):
            self.assertEqual(self.client.get(path).headers.get('cache-control'), 'no-cache', path)

    def test_websocket_accepted_with_cookie(self):
        cookie = self.login().cookies[gate.COOKIE]
        # TestClient không tự gửi cookie khi bắt tay websocket -> gửi tay
        with patch.object(main, 'LOG_FILE', os.devnull):
            with self.client.websocket_connect('/ws', headers={'cookie': f'{gate.COOKIE}={cookie}'}) as ws:
                self.assertIn('Đã kết nối', ws.receive_text())

    def test_wrong_password_rejected(self):
        response = self.login('sai')
        self.assertEqual(response.status_code, 401)
        self.assertIn('Sai mật khẩu', response.text)
        self.assertEqual(self.client.get('/api/config').status_code, 401)

    def test_too_many_failures_lock_out_even_correct_password(self):
        for _ in range(gate.MAX_FAILS):
            self.login('sai')
        self.assertEqual(self.login('sai').status_code, 429)
        self.assertEqual(self.login().status_code, 429)

    def test_empty_password_blocks_everything(self):
        with patch.dict(os.environ, {'APP_PASSWORD': ''}):
            self.assertEqual(self.login('').status_code, 503)
            self.assertEqual(self.client.get('/login').status_code, 503)
            self.assertEqual(self.client.get('/api/config').status_code, 401)

    def test_changing_password_invalidates_old_cookie(self):
        self.login()
        with patch.dict(os.environ, {'APP_PASSWORD': 'another-password'}):
            self.assertEqual(self.client.get('/api/config').status_code, 401)

    def test_forged_or_expired_cookie_rejected(self):
        self.assertFalse(gate.cookie_valid('9999999999.deadbeef', PASSWORD))
        old = gate.make_cookie(PASSWORD, now=1000)
        self.assertFalse(gate.cookie_valid(old, PASSWORD))
        self.assertTrue(gate.cookie_valid(gate.make_cookie(PASSWORD), PASSWORD))


if __name__ == '__main__':
    unittest.main()
