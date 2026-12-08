from pathlib import Path
from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import Accounts, CurrentUser, require_origin, session_cookie
from app.auth_store import SESSION_LIFETIME
from app.reset_email import deliver_reset

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
SameOrigin = Depends(require_origin)
FormValue = Annotated[str, Form()]
PASSWORD_HINT = "Use 15 to 128 characters."
RESET_MESSAGE = "If an account exists for that email, you’ll receive a password reset link."


def email_address(value: str) -> str:
    return validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False).normalized.casefold()


def password_is_valid(password: str) -> bool:
    return 15 <= len(password) <= 128


def page(request: Request, view: str, *, status: int = 200, **context) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="auth.html", context={"view": view, **context}, status_code=status,
    )


def redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def clear_session(request: Request, accounts: Accounts, response: RedirectResponse) -> None:
    accounts.end_session(session_cookie(request, accounts))
    response.delete_cookie(
        accounts.settings.cookie_name, httponly=True, secure=accounts.settings.secure_cookie, samesite="lax",
    )


def throttle(request: Request, accounts: Accounts, action: str, maximum: int, key: str | None = None) -> None:
    ident = request.client.host if request.client else "unknown"
    if not accounts.allow_attempt(f"{action}:ip:{ident}", maximum, 900):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.", headers={"Retry-After": "900"})
    if key and not accounts.allow_attempt(f"{action}:account:{key}", 10, 900):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.", headers={"Retry-After": "900"})


@router.get("/", include_in_schema=False)
def home(request: Request, accounts: Accounts):
    user = accounts.session_user(session_cookie(request, accounts))
    if user is None:
        return redirect("/login")
    return page(request, "home", user=user)


@router.get("/register", include_in_schema=False)
def register_form(request: Request):
    return page(request, "register")


@router.post("/register", dependencies=[SameOrigin], include_in_schema=False)
def register(request: Request, accounts: Accounts, email: FormValue = "", password: FormValue = ""):
    throttle(request, accounts, "register", 10)
    try:
        normalized = email_address(email)
    except EmailNotValidError:
        return page(request, "register", status=422, error="Enter a valid email address.")
    if not password_is_valid(password):
        return page(request, "register", status=422, error=PASSWORD_HINT, email=normalized)
    accounts.create_user(normalized, password)
    return redirect("/login?registered=1")


@router.get("/login", include_in_schema=False)
def login_form(request: Request, registered: bool = False, reset: bool = False):
    message = ""
    if reset:
        message = "Your password was updated. Sign in with your new password."
    elif registered:
        message = "Sign in with your email. If you already have an account, use your existing password."
    return page(request, "login", message=message)


@router.post("/login", dependencies=[SameOrigin], include_in_schema=False)
def login(request: Request, accounts: Accounts, email: FormValue = "", password: FormValue = ""):
    try:
        normalized = email_address(email)
    except EmailNotValidError:
        normalized = ""
    throttle(request, accounts, "login", 30, normalized)
    token = None
    if normalized and password and len(password) <= 128:
        token = accounts.start_session(normalized, password, session_cookie(request, accounts))
    if token is None:
        return page(request, "login", status=401, error="Email or password is incorrect.", email=normalized)

    response = redirect("/")
    response.set_cookie(
        accounts.settings.cookie_name, token, max_age=SESSION_LIFETIME, httponly=True,
        secure=accounts.settings.secure_cookie, samesite="lax",
    )
    return response


@router.post("/logout", dependencies=[SameOrigin], include_in_schema=False)
def logout(request: Request, accounts: Accounts):
    response = redirect("/login")
    clear_session(request, accounts, response)
    return response


@router.get("/forgot-password", include_in_schema=False)
def forgot_form(request: Request):
    return page(request, "forgot")


@router.post("/forgot-password", dependencies=[SameOrigin], include_in_schema=False)
def forgot_password(request: Request, accounts: Accounts, tasks: BackgroundTasks, email: FormValue = ""):
    throttle(request, accounts, "forgot", 10)
    try:
        normalized = email_address(email)
    except EmailNotValidError:
        return page(request, "forgot", status=422, error="Enter a valid email address.")
    if not accounts.settings.smtp_host:
        return page(request, "forgot", status=503, error="Password reset email is temporarily unavailable.")
    tasks.add_task(deliver_reset, accounts, normalized)
    return page(request, "forgot", status=202, message=RESET_MESSAGE)


@router.get("/reset-password", include_in_schema=False)
def reset_form(request: Request):
    return page(request, "reset")


@router.post("/reset-password", dependencies=[SameOrigin], include_in_schema=False)
def reset_password(
    request: Request, accounts: Accounts, token: FormValue = "", password: FormValue = "", confirm: FormValue = "",
):
    throttle(request, accounts, "reset", 15)
    if not password_is_valid(password) or password != confirm:
        error = "The passwords must match." if password != confirm else PASSWORD_HINT
        return page(request, "reset", status=422, error=error, token=token[:43])
    if len(token) != 43 or not accounts.reset_password(token, password):
        return page(request, "reset", status=400, error="This reset link is invalid or has expired.")
    response = redirect("/login?reset=1")
    clear_session(request, accounts, response)
    return response


@router.get("/api/auth/me", tags=["Authentication"])
def me(user: CurrentUser):
    return user
