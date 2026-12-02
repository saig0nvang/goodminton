import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

from app.auth import Token
from app import session


class SessionTests(unittest.TestCase):
    def test_encrypted_session_survives_restart_and_expires(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / ".session.enc"
            with patch.object(session, "ROOT", root), patch.object(session, "SESSION_PATH", path), \
                    patch.object(session, "_fernet", return_value=Fernet(Fernet.generate_key())):
                token = Token("test-access-token", expires_at=time.time() + 3600)
                session.save_token(token)
                self.assertNotIn(b"test-access-token", path.read_bytes())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(session.load_token(), token)
                session.save_token(Token("expired", expires_at=time.time() - 1))
                self.assertIsNone(session.load_token())
                path.write_bytes(b"invalid ciphertext")
                self.assertIsNone(session.load_token())
                session.clear_token()
                self.assertFalse(path.exists())
