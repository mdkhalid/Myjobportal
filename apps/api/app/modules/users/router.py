from fastapi import APIRouter, Depends, Header, HTTPException

from app.core.security import decode_token
from app.modules.auth.store import store
from app.modules.users.schemas import MeOut

router = APIRouter(prefix="/users", tags=["users"])


def get_current_user(authorization: str | None = Header(default=None)) -> MeOut:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1]
    try:
        payload = decode_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    user = store.users.get(str(payload.get("sub")))
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at.isoformat() if user.created_at else None,
        profile=None,
    )


@router.get("/me", response_model=MeOut)
def me_endpoint(current_user: MeOut = Depends(get_current_user)) -> MeOut:
    return current_user
