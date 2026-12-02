import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import config, main


class ConfigTransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'config.json'
        self.patch = patch.object(config, 'CONFIG_PATH', self.path)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_transport_survives_save_and_reload(self):
        cfg = config.AppConfig(transport='dart', booking_tokens='android')
        cfg.save()
        self.assertEqual(config.AppConfig.load().transport, 'dart')
        self.assertEqual(config.AppConfig.load().booking_tokens, 'android')

    async def test_api_switches_transport_without_replacing_credentials(self):
        cfg = config.AppConfig(account=config.Account('test-account', 'encrypted-placeholder'))
        cfg.save()
        response = await main.save_config({'transport': 'native'})
        self.assertEqual(response.status_code, 200)
        loaded = config.AppConfig.load()
        self.assertEqual(loaded.transport, 'native')
        self.assertEqual(loaded.account.password_enc, 'encrypted-placeholder')
        self.assertEqual(json.loads((await main.get_config()).body)['transport'], 'native')

    async def test_invalid_transport_does_not_modify_config(self):
        config.AppConfig().save()
        before = self.path.read_bytes()
        response = await main.save_config({'transport': 'unknown'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.path.read_bytes(), before)
