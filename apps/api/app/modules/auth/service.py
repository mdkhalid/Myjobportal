from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import (
    create_access_token,
    create_opaque_token,
    hash_password,
    verify_password,
)
from app.modules.auth.schemas import LoginRequest, SignupRequest, TokenPairOut, UserOut
from app.modules.auth.store import RefreshRecord, UserRecord, store


def _user_out(user: UserRecord) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at.isoformat() if user.created_at else None,
    )


def _token_pair(user: UserRecord, family_id: str | None = None) -> TokenPairOut:
    settings = get_settings()
    access = create_access_token(user.id, user.role)
    refresh = create_opaque_token()
    expires = datetime.now(timezone.utc) + timedelta(seconds=settings.refresh_token_ttl)
    store.refresh_tokens[refresh] = RefreshRecord(
        token=refresh,
        user_id=user.id,
        family_id=family_id or str(uuid4()),
        expires_at=expires,
    )
    return TokenPairOut(
        user=_user_out(user),
        access_token=access,
        refresh_token=refresh,
        expires_in=settings.access_token_ttl,
    )


def signup(payload: SignupRequest) -> TokenPairOut:
    if store.get_by_email(payload.email) is not None:
        raise ApiError(409, "CONFLICT", "An account with this email already exists.")
    user = store.create_user(payload.email, hash_password(payload.password), payload.full_name)
    return _token_pair(user)


def login(payload: LoginRequest) -> TokenPairOut:
    user = store.get_by_email(payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, "UNAUTHORIZED", "Invalid email or password.")
    return _token_pair(user)


def refresh(refresh_token: str) -> TokenPairOut:
    record = store.refresh_tokens.get(refresh_token)
    if record is None:
        raise ApiError(401, "UNAUTHORIZED", "Invalid refresh token.")
    if record.revoked:
        # Reuse detected: revoke the whole family.
        for r in store.refresh_tokens.values():
            if r.family_id == record.family_id:
                r.revoked = True
        raise ApiError(401, "UNAUTHORIZED", "Refresh token revoked.")
    if record.expires_at < datetime.now(timezone.utc):
        raise ApiError(401, "TOKEN_EXPIRED", "Refresh token expired.")
    record.revoked = True
    user = store.users[record.user_id]
    return _token_pair(user, family_id=record.family_id)


def logout(refresh_token: str) -> None:
    record = store.refresh_tokens.get(refresh_token)
    if record is not None:
        record.revoked = True
