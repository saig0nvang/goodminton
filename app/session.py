"""Keep the local login session across backend restarts, encrypted at rest."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict

from cryptography.fernet import InvalidToken

from .auth import Token
from .config import ROOT, _fernet


SESSION_PATH = ROOT / ".session.enc"


def load_token() -> Token | None:
    if not SESSION_PATH.exists():
        return None
    try:
        raw = _fernet().decrypt(SESSION_PATH.read_bytes())
        token = Token(**json.loads(raw))
        return None if token.expired else token
    except (OSError, InvalidToken, ValueError, TypeError):
        return None


def save_token(token: Token) -> None:
    data = _fernet().encrypt(json.dumps(asdict(token)).encode())
    fd, path = tempfile.mkstemp(prefix=".session-", dir=ROOT)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(path, SESSION_PATH)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def clear_token() -> None:
    SESSION_PATH.unlink(missing_ok=True)
