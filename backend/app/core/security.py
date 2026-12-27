"""Password hashing (Argon2id) and JWT issue/verify (PyJWT)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings
from app.core.errors import AuthError

_ph = PasswordHasher()
# Pre-computed hash so login timing does not reveal whether an e-mail exists.
_DUMMY_HASH = _ph.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        ok = _ph.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return bool(ok) and password_hash is not None


def create_access_token(user_id: str, *, minutes: int | None = None) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes or s.jwt_expire_minutes)).timestamp()),
        "iss": s.jwt_issuer,
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> str:
    """Return the subject (user id) of a valid token or raise AuthError.

    The algorithm is pinned to the configured one (``alg: none`` and algorithm
    confusion are rejected); signature, expiry, issuer and subject are required.
    """
    s = get_settings()
    try:
        claims = jwt.decode(
            token,
            s.jwt_secret,
            algorithms=[s.jwt_algorithm],
            issuer=s.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
    except jwt.ExpiredSignatureError:
        raise AuthError("Session expired, please sign in again", "TOKEN_EXPIRED") from None
    except jwt.PyJWTError:
        raise AuthError("Invalid token", "INVALID_TOKEN") from None
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthError("Invalid token subject", "INVALID_TOKEN")
    return sub


def new_secret_token(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(24)}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
