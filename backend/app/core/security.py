import base64
import hashlib
from datetime import datetime, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.errors import AppError

ACCESS_TTL = 8 * 60 * 60
CHAT_TTL = 30 * 60
_LONG_PASSWORD = "bcrypt-sha256:"


def _digest(password: bytes) -> bytes:
    # bcrypt accepts at most 72 bytes. Keep all bytes of longer UTF-8 passwords.
    return base64.b64encode(hashlib.sha256(password).digest())


def hash_password(password: str) -> str:
    raw = password.encode()
    if len(raw) > 72:
        return _LONG_PASSWORD + bcrypt.hashpw(_digest(raw), bcrypt.gensalt()).decode()
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode()


def verify_password(password: str, encoded: str) -> bool:
    raw = password.encode()
    if encoded.startswith(_LONG_PASSWORD):
        raw = _digest(raw)
        encoded = encoded.removeprefix(_LONG_PASSWORD)
    elif len(raw) > 72:
        return False
    try:
        return bcrypt.checkpw(raw, encoded.encode())
    except ValueError:
        return False


def _secret() -> str:
    key = get_settings().jwt_secret
    if not key.strip():
        raise RuntimeError("JWT_SECRET must be configured for authentication")
    return key


def issue_token(user_id: int, role: str, user_type: str, *, chat: bool = False) -> str:
    ttl = CHAT_TTL if chat else ACCESS_TTL
    claims = {
        "sub": str(user_id), "role": role, "type": user_type,
        "exp": int(datetime.now(timezone.utc).timestamp()) + ttl,
    }
    if chat:
        claims["purpose"] = "chat"
    return jwt.encode(claims, _secret(), algorithm="HS256")


def _decode(token: str, *, chat: bool) -> dict[str, Any]:
    try:
        claims = jwt.decode(token, _secret(), algorithms=["HS256"],
                            options={"require": ["sub", "role", "type", "exp"]})
    except jwt.ExpiredSignatureError:
        raise AppError("TOKEN_EXPIRED", 401, "身份令牌已过期") from None
    except jwt.InvalidTokenError:
        raise AppError("UNAUTHORIZED", 401, "身份令牌无效") from None

    sub = claims["sub"]
    valid_id = isinstance(sub, str) and sub.isascii() and sub.isdecimal() and 0 < len(sub) <= 20
    valid_purpose = claims.get("purpose") == "chat" if chat else "purpose" not in claims
    if not valid_id or not (0 < int(sub) < 2**64) or not valid_purpose:
        raise AppError("UNAUTHORIZED", 401, "身份令牌无效")
    return claims


def decode_access_token(token: str) -> dict[str, Any]:
    return _decode(token, chat=False)


def decode_chat_token(token: str) -> dict[str, Any]:
    """Decode the short-lived identity token consumed by aiChatInit."""
    return _decode(token, chat=True)
