"""Account creation / login / evaluation-user provisioning."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthError, CommerceError
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.database.models import Cart, User, UserProfile
from app.services.commerce import CommerceService

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,}$")


def _create_user(s: Session, *, email: str | None, password: str | None, display_name: str | None,
                 is_eval: bool, profile: dict[str, Any]) -> User:
    user = User(id=str(uuid.uuid4()), email=email, password_hash=hash_password(password) if password else None,
                display_name=display_name, is_eval=is_eval)
    user.profile = UserProfile(user_id=user.id, diet="nonveg", allergens=[], version=1)
    s.add(user)
    s.flush()
    s.add(Cart(id=uuid.uuid4().hex, user_id=user.id, version=1))
    s.flush()
    if profile:
        CommerceService(s, user.id).update_profile(profile)  # same validation as PUT /api/profile
    return user


def signup(s: Session, email: str, password: str, display_name: str | None, profile: dict[str, Any]) -> tuple[User, str]:
    email = email.strip().lower()
    if not _EMAIL.match(email):
        raise CommerceError("INVALID_EMAIL", "Enter a valid e-mail address", 422)
    if len(password) < 10 or len(password) > 128:
        raise CommerceError("WEAK_PASSWORD", "Password must be 10-128 characters", 422)
    if s.scalar(select(User.id).where(User.email == email)) is not None:
        raise CommerceError("EMAIL_TAKEN", "An account with this e-mail already exists", 409)
    user = _create_user(s, email=email, password=password, display_name=display_name, is_eval=False, profile=profile)
    return user, create_access_token(user.id)


def login(s: Session, email: str, password: str) -> tuple[User, str]:
    user = s.scalar(select(User).where(User.email == email.strip().lower()))
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise AuthError("Incorrect e-mail or password", "INVALID_CREDENTIALS")
    return user, create_access_token(user.id)


def create_eval_user(s: Session, profile: dict[str, Any]) -> str:
    """A fresh, isolated user per call (own profile, cart, orders, conversations)."""
    user = _create_user(s, email=None, password=None, display_name="Evaluation user", is_eval=True, profile=profile)
    return create_access_token(user.id)


def authenticate(s: Session, token: str) -> User:
    """Verify JWT (alg pinned, signature, exp, iss, sub) and that the user still exists."""
    uid = decode_access_token(token)
    user = s.get(User, uid)
    if user is None:
        raise AuthError("Account no longer exists", "USER_NOT_FOUND")
    return user
