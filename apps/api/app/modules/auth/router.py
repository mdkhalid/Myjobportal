from fastapi import APIRouter

from app.modules.auth.schemas import (
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenPairOut,
)
from app.modules.auth.service import login, logout, refresh, signup

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenPairOut, status_code=201)
def signup_endpoint(payload: SignupRequest) -> TokenPairOut:
    return signup(payload)


@router.post("/login", response_model=TokenPairOut)
def login_endpoint(payload: LoginRequest) -> TokenPairOut:
    return login(payload)


@router.post("/refresh", response_model=TokenPairOut)
def refresh_endpoint(payload: RefreshRequest) -> TokenPairOut:
    return refresh(payload.refresh_token)


@router.post("/logout", status_code=204)
def logout_endpoint(payload: RefreshRequest) -> None:
    logout(payload.refresh_token)
