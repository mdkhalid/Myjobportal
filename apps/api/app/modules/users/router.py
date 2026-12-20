from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.security import decode_token
from app.db.models import RemoteType, User, UserProfile, UserRole
from app.db.session import get_db, get_read_db, set_user_context
from app.modules.memory.service import sync_from_profile
from app.modules.users.schemas import MeOut, ProfileOut, ProfilePatch

router = APIRouter(prefix="/users", tags=["users"])


async def get_current_user_obj(
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
    token_query: str | None = Query(default=None, alias="token"),
) -> User:
    # EventSource cannot send Authorization headers, so the SSE stream
    # passes the access token as ?token=. Normal endpoints use the header.
    if token_query:
        token = token_query
    elif authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    else:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    try:
        payload = decode_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    user = await db.get(User, str(payload.get("sub")))
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    # RLS tenant context for the rest of this session (re-applied after commits).
    await set_user_context(db, str(user.id))
    return user


async def get_read_db_for_current_user(
    db: AsyncSession = Depends(get_read_db),
    current_user: User = Depends(get_current_user_obj),
) -> AsyncSession:
    """Read-replica session with the same RLS tenant scope as the auth session.

    Authentication stays on the primary via ``get_current_user_obj`` (so a
    just-created user can still log in), while read-only endpoints use this
    dependency for replica-backed queries. The user context is re-applied to
    the read session because ``SET LOCAL`` is per-session/transaction.
    """
    await set_user_context(db, str(current_user.id))
    return db


def _profile_out(profile: UserProfile | None) -> ProfileOut | None:
    if profile is None:
        return None
    remote_pref = (
        profile.remote_pref.value
        if isinstance(profile.remote_pref, RemoteType)
        else str(profile.remote_pref)
    )
    return ProfileOut(
        headline=profile.headline,
        summary=profile.summary,
        location=profile.location,
        country=profile.country,
        timezone=profile.timezone,
        years_experience=float(profile.years_experience)
        if profile.years_experience is not None
        else None,
        desired_titles=list(profile.desired_titles or []),
        desired_locations=list(profile.desired_locations or []),
        remote_pref=remote_pref,
        min_salary=profile.min_salary,
        salary_currency=profile.salary_currency,
        employment_types=list(profile.employment_types or []),
        skills=list(profile.skills or []),
        links=dict(profile.links or {}),
        excluded_companies=list(profile.excluded_companies or []),
        preferences=dict(profile.preferences or {}),
    )


def _me_out(user: User, profile: UserProfile | None) -> MeOut:
    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    return MeOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=role,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at.isoformat() if user.created_at else None,
        profile=_profile_out(profile),
    )


async def _get_profile(db: AsyncSession, user_id: str) -> UserProfile:
    profile = await db.get(UserProfile, user_id)
    if profile is None:
        profile = UserProfile(user_id=user_id)
        db.add(profile)
        await db.flush()
    return profile


@router.get("/me", response_model=MeOut)
async def me_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> MeOut:
    profile = await _get_profile(db, str(current_user.id))
    await db.commit()
    return _me_out(current_user, profile)


@router.patch("/me/profile", response_model=ProfileOut)
async def patch_profile_endpoint(
    payload: ProfilePatch,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ProfileOut:
    profile = await _get_profile(db, str(current_user.id))
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is None:
            continue
        if field == "remote_pref":
            try:
                profile.remote_pref = RemoteType(str(value))
            except ValueError as exc:
                raise ApiError(422, "VALIDATION_ERROR", f"Invalid remote_pref: {value}") from exc
        else:
            setattr(profile, field, value)
    # Explicit profile edits are confirmed facts in the memory store.
    await sync_from_profile(db, str(current_user.id), profile, fields=set(data))
    await db.commit()
    result = _profile_out(profile)
    if result is None:
        raise ApiError(404, "NOT_FOUND", "Profile not found.")
    return result
