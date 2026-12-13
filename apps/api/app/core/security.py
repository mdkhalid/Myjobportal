from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import jwt
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context: CryptContext = CryptContext(schemes=["argon2"], deprecated="auto")

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    result: str = pwd_context.hash(password)
    return result


def verify_password(password: str, hashed: str) -> bool:
    result: bool = bool(pwd_context.verify(password, hashed))
    return result


def create_access_token(subject: str, role: str = "user") -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(seconds=settings.access_token_ttl),
    }
    token: str = jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)
    return token


def create_opaque_token() -> str:
    return uuid4().hex + uuid4().hex


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    decoded: dict[str, Any] = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    return decoded


def hash_token(raw_token: str) -> str:
    import hashlib

    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
