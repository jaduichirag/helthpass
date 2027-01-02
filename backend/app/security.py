"""Password hashing, password policy and JWT helpers."""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

ISSUER = "healthpass"
PASSWORD_MIN = 10
_COMMON = {"password", "healthpass", "qwerty", "123456", "admin", "welcome", "letmein", "doctor", "hospital"}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except Exception:
        return False


def password_problem(password: str) -> str | None:
    """Return why a new password is too weak, or None when it is acceptable."""
    if len(password) < PASSWORD_MIN:
        return f"Password must be at least {PASSWORD_MIN} characters"
    if len(password) > 128:
        return "Password must be at most 128 characters"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain letters and numbers"
    lowered = password.lower()
    if any(word in lowered for word in _COMMON) and len(set(lowered)) < 8:
        return "Password is too easy to guess"
    return None


def temporary_password() -> str:
    """A random first-login password for accounts created by someone else."""
    return f"Hp-{secrets.token_urlsafe(9)}{secrets.randbelow(10)}"


def _create_token(subject: str, token_type: str, role: str, expires_minutes: int, version: int = 0,
                  act: str | None = None, sid: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type,
        "role": role,
        "ver": version or 0,
        "iss": ISSUER,
        "jti": secrets.token_urlsafe(16),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    if sid:
        # One sign-in: kept through every refresh, so the activity log can group by it.
        payload["sid"] = sid
    if act:
        # A family member opened this person's records: "act" is the guardian's user id.
        payload["act"] = act
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def create_access_token(subject: str, role: str, version: int = 0, act: str | None = None,
                        sid: str | None = None) -> str:
    return _create_token(subject, "access", role, settings.ACCESS_TOKEN_EXPIRE_MINUTES, version, act, sid)


def create_refresh_token(subject: str, role: str, version: int = 0, act: str | None = None,
                         sid: str | None = None) -> str:
    return _create_token(subject, "refresh", role, settings.REFRESH_TOKEN_EXPIRE_MINUTES, version, act, sid)


def new_session_id() -> str:
    return secrets.token_urlsafe(12)


def decode_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
    # Tokens issued before "iss" was added are still accepted until they expire.
    if payload.get("iss", ISSUER) != ISSUER:
        return None
    return payload
