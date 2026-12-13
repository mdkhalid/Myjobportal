from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10)
    full_name: str = Field(min_length=1)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenRequest(BaseModel):
    token: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=10)


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    email_verified: bool
    created_at: str | None = None


class TokenPairOut(BaseModel):
    user: UserOut
    access_token: str
    refresh_token: str
    expires_in: int
