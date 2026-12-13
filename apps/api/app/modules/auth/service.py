from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import (
    create_access_token,
    create_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.db.models import AuthRefreshToken, AuthToken, User, UserProfile, UserRole, UserStatus
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    SignupRequest,
    TokenPairOut,
    UserOut,
)


def _user_out(user: User) -> UserOut:
    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    return UserOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=role,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at.isoformat() if user.created_at else None,
    )


async def _issue_tokens(
    db: AsyncSession,
    user: User,
    family_id: str | None = None,
    user_agent: str | None = None,
    ip: str | None = None,
) -> TokenPairOut:
    settings = get_settings()
    access = create_access_token(str(user.id), _user_out(user).role)
    refresh_raw = create_opaque_token()
    record = AuthRefreshToken(
        user_id=user.id,
        token_hash=hash_token(refresh_raw),
        family_id=family_id or str(uuid4()),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.refresh_token_ttl),
        user_agent=user_agent,
        ip=ip,
    )
    db.add(record)
    await db.flush()
    return TokenPairOut(
        user=_user_out(user),
        access_token=access,
        refresh_token=refresh_raw,
        expires_in=settings.access_token_ttl,
    )


async def _create_auth_token(db: AsyncSession, user: User, kind: str, ttl_seconds: int) -> str:
    raw = create_opaque_token()
    db.add(
        AuthToken(
            user_id=user.id,
            kind=kind,
            token_hash=hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
        )
    )
    await db.flush()
    return raw


async def signup(db: AsyncSession, payload: SignupRequest) -> TokenPairOut:
    existing = await db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if existing is not None:
        raise ApiError(409, "CONFLICT", "An account with this email already exists.")
    user = User(
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.user,
        status=UserStatus.pending,
    )
    db.add(user)
    await db.flush()
    db.add(UserProfile(user_id=user.id))
    await _create_auth_token(db, user, "verify_email", 24 * 3600)
    result = await _issue_tokens(db, user)
    await db.commit()
    return result


async def login(db: AsyncSession, payload: LoginRequest) -> TokenPairOut:
    user = await db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, "UNAUTHORIZED", "Invalid email or password.")
    user.last_login_at = datetime.now(timezone.utc)
    result = await _issue_tokens(db, user)
    await db.commit()
    return result


async def refresh(db: AsyncSession, refresh_token: str) -> TokenPairOut:
    token_hash = hash_token(refresh_token)
    record = await db.scalar(
        select(AuthRefreshToken).where(AuthRefreshToken.token_hash == token_hash)
    )
    if record is None:
        raise ApiError(401, "UNAUTHORIZED", "Invalid refresh token.")
    if record.revoked_at is not None:
        await db.execute(
            update(AuthRefreshToken)
            .where(AuthRefreshToken.family_id == record.family_id)
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await db.commit()
        raise ApiError(401, "UNAUTHORIZED", "Refresh token revoked.")
    if record.expires_at < datetime.now(timezone.utc):
        raise ApiError(401, "TOKEN_EXPIRED", "Refresh token expired.")
    record.revoked_at = datetime.now(timezone.utc)
    user = await db.get(User, record.user_id)
    if user is None:
        raise ApiError(401, "UNAUTHORIZED", "Invalid refresh token.")
    result = await _issue_tokens(db, user, family_id=str(record.family_id))
    await db.commit()
    return result


async def logout(db: AsyncSession, refresh_token: str) -> None:
    token_hash = hash_token(refresh_token)
    record = await db.scalar(
        select(AuthRefreshToken).where(AuthRefreshToken.token_hash == token_hash)
    )
    if record is not None and record.revoked_at is None:
        record.revoked_at = datetime.now(timezone.utc)
        await db.commit()


async def verify_email(db: AsyncSession, token: str) -> None:
    record = await db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(token),
            AuthToken.kind == "verify_email",
        )
    )
    if (
        record is None
        or record.used_at is not None
        or record.expires_at < datetime.now(timezone.utc)
    ):
        raise ApiError(400, "VALIDATION_ERROR", "This verification link is invalid or expired.")
    record.used_at = datetime.now(timezone.utc)
    user = await db.get(User, record.user_id)
    if user is not None:
        user.email_verified_at = datetime.now(timezone.utc)
        if user.status == UserStatus.pending:
            user.status = UserStatus.active
    await db.commit()


async def forgot_password(db: AsyncSession, payload: ForgotPasswordRequest) -> None:
    user = await db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is not None:
        await _create_auth_token(db, user, "password_reset", 3600)
        await db.commit()


async def reset_password(db: AsyncSession, payload: ResetPasswordRequest) -> None:
    record = await db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(payload.token),
            AuthToken.kind == "password_reset",
        )
    )
    if (
        record is None
        or record.used_at is not None
        or record.expires_at < datetime.now(timezone.utc)
    ):
        raise ApiError(400, "VALIDATION_ERROR", "This reset link is invalid or expired.")
    record.used_at = datetime.now(timezone.utc)
    user = await db.get(User, record.user_id)
    if user is None:
        raise ApiError(400, "VALIDATION_ERROR", "This reset link is invalid or expired.")
    user.password_hash = hash_password(payload.new_password)
    await db.execute(
        update(AuthRefreshToken)
        .where(AuthRefreshToken.user_id == user.id)
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()
