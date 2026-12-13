from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    ResetPasswordRequest,
    SignupRequest,
    TokenPairOut,
    TokenRequest,
)
from app.modules.auth.service import (
    forgot_password,
    login,
    logout,
    refresh,
    reset_password,
    signup,
    verify_email,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenPairOut, status_code=201)
async def signup_endpoint(
    payload: SignupRequest, db: AsyncSession = Depends(get_db)
) -> TokenPairOut:
    return await signup(db, payload)


@router.post("/login", response_model=TokenPairOut)
async def login_endpoint(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenPairOut:
    return await login(db, payload)


@router.post("/refresh", response_model=TokenPairOut)
async def refresh_endpoint(
    payload: RefreshRequest, db: AsyncSession = Depends(get_db)
) -> TokenPairOut:
    return await refresh(db, payload.refresh_token)


@router.post("/logout", status_code=204)
async def logout_endpoint(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> None:
    await logout(db, payload.refresh_token)


@router.post("/verify-email", status_code=204)
async def verify_email_endpoint(
    payload: TokenRequest, db: AsyncSession = Depends(get_db)
) -> JSONResponse:
    await verify_email(db, payload.token)
    return JSONResponse(status_code=204, content=None)


@router.post("/password/forgot", status_code=202)
async def forgot_password_endpoint(
    payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)
) -> JSONResponse:
    await forgot_password(db, payload)
    return JSONResponse(status_code=202, content={"status": "accepted"})


@router.post("/password/reset", status_code=204)
async def reset_password_endpoint(
    payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)
) -> JSONResponse:
    await reset_password(db, payload)
    return JSONResponse(status_code=204, content=None)
