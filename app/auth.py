from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.auth_store import AuthStore, Role, User


def get_auth_store(request: Request) -> AuthStore:
    return request.app.state.auth_store


Accounts = Annotated[AuthStore, Depends(get_auth_store)]


def session_cookie(request: Request, accounts: AuthStore) -> str | None:
    return request.cookies.get(accounts.settings.cookie_name)


def require_origin(request: Request, accounts: Accounts) -> None:
    if request.headers.get("origin") != accounts.settings.origin:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")


def get_user(request: Request, accounts: Accounts) -> User:
    user = accounts.session_user(session_cookie(request, accounts))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_origin(request, accounts)
    return user


CurrentUser = Annotated[User, Depends(get_user)]


def require_role(user: User, role: Role) -> None:
    if user.role != role:
        raise HTTPException(status_code=403, detail=f"Only {role.lower()} accounts can do this")
