from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from os import getenv
from secrets import compare_digest
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

Role = Literal["STUDENT", "STAFF", "ADMIN"]
ISSUER = "campusprint"
ACCESS_AUDIENCE = "campusprint-api"
ACCESS_LIFETIME = timedelta(minutes=30)


@dataclass(frozen=True)
class DemoUser:
    id: str
    role: Role


USERS = {
    "student-1605": DemoUser("student-1605", "STUDENT"),
    "student-1609": DemoUser("student-1609", "STUDENT"),
    "staff-01": DemoUser("staff-01", "STAFF"),
    "admin-01": DemoUser("admin-01", "ADMIN"),
}


@dataclass(frozen=True)
class AuthSettings:
    jwt_secret: str = field(default="", repr=False)
    passwords: dict[str, str] = field(default_factory=dict, repr=False)
    github_client_id: str = ""
    github_client_secret: str = field(default="", repr=False)
    github_callback_url: str = "http://127.0.0.1:8000/api/auth/github/callback"

    @classmethod
    def from_env(cls) -> "AuthSettings":
        return cls(
            jwt_secret=getenv("CAMPUSPRINT_JWT_SECRET", ""),
            passwords={
                user_id: getenv(f"CAMPUSPRINT_{user_id.upper().replace('-', '_')}_PASSWORD", "")
                for user_id in USERS
            },
            github_client_id=getenv("GITHUB_CLIENT_ID", ""),
            github_client_secret=getenv("GITHUB_CLIENT_SECRET", ""),
            github_callback_url=getenv("GITHUB_CALLBACK_URL", cls.github_callback_url),
        )

    def signing_key(self) -> bytes:
        key = self.jwt_secret.encode()
        if len(key) < 32:
            raise HTTPException(status_code=503, detail="CampusPrint JWT signing is not configured")
        return key


def get_auth_settings(request: Request) -> AuthSettings:
    return request.app.state.auth_settings


Settings = Annotated[AuthSettings, Depends(get_auth_settings)]


def sign_token(settings: AuthSettings, audience: str, lifetime: timedelta, claims: dict) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {**claims, "iss": ISSUER, "aud": audience, "iat": now, "exp": now + lifetime},
        settings.signing_key(),
        algorithm="HS256",
    )


def decode_token(settings: AuthSettings, audience: str, token: str) -> dict:
    return jwt.decode(
        token,
        settings.signing_key(),
        algorithms=["HS256"],
        issuer=ISSUER,
        audience=audience,
        options={"require": ["iss", "aud", "iat", "exp"], "strict_aud": True},
    )


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: DemoUser


def issue_access_token(settings: AuthSettings, user: DemoUser) -> TokenResponse:
    token = sign_token(settings, ACCESS_AUDIENCE, ACCESS_LIFETIME, {"sub": user.id})
    return TokenResponse(access_token=token, expires_in=int(ACCESS_LIFETIME.total_seconds()), user=user)


def resolve_user(subject: str) -> DemoUser | None:
    if subject.startswith("github:"):
        github_id = subject.removeprefix("github:")
        if github_id.isascii() and github_id.isdecimal() and not github_id.startswith("0"):
            return DemoUser(subject, "STUDENT")
    return USERS.get(subject)


router = APIRouter(prefix="/api/auth", tags=["Authentication"])
bearer = HTTPBearer(auto_error=False)


def get_user(
    settings: Settings,
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DemoUser:
    error = HTTPException(
        status_code=401,
        detail="A valid CampusPrint bearer token is required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if authorization is None:
        raise error
    try:
        claims = decode_token(settings, ACCESS_AUDIENCE, authorization.credentials)
    except jwt.InvalidTokenError:
        raise error from None
    subject = claims.get("sub")
    user = resolve_user(subject) if isinstance(subject, str) else None
    if user is None:
        raise error
    return user


CurrentUser = Annotated[DemoUser, Depends(get_user)]


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginInput, response: Response, settings: Settings) -> TokenResponse:
    password = settings.passwords.get(payload.user_id, "")
    matches = compare_digest(sha256(payload.password.encode()).digest(), sha256(password.encode()).digest())
    user = USERS.get(payload.user_id)
    if user is None or not password or not matches:
        raise HTTPException(status_code=401, detail="Invalid user ID or password")

    response.headers["Cache-Control"] = "no-store"
    return issue_access_token(settings, user)


@router.get("/me", response_model=DemoUser)
def me(user: CurrentUser) -> DemoUser:
    return user


def require_role(user: DemoUser, role: Role) -> None:
    if user.role != role:
        raise HTTPException(status_code=403, detail=f"Only {role.lower()} users can do this")
