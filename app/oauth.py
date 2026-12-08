from base64 import urlsafe_b64encode
from datetime import timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app.auth import DemoUser, Settings, decode_token, issue_access_token, sign_token

router = APIRouter(prefix="/api/auth/github", tags=["Authentication"])
AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
USER_URL = "https://api.github.com/user"
CALLBACK_PATH = "/api/auth/github/callback"
STATE_AUDIENCE = "campusprint-github-oauth"
STATE_LIFETIME = timedelta(minutes=10)
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def oauth_uses_https(settings: Settings) -> bool:
    callback = urlsplit(settings.github_callback_url)
    secure = callback.scheme == "https"
    loopback = callback.scheme == "http" and callback.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not settings.github_client_id
        or not settings.github_client_secret
        or not (secure or loopback)
        or not callback.hostname
        or callback.username is not None
        or callback.path != CALLBACK_PATH
        or callback.query
        or callback.fragment
    ):
        raise HTTPException(status_code=503, detail="GitHub OAuth is not configured")
    return secure


def state_cookie_name(secure: bool) -> str:
    return "__Host-campusprint-oauth" if secure else "campusprint-oauth"


@router.get("/login", response_class=RedirectResponse)
def github_login(settings: Settings) -> RedirectResponse:
    secure = oauth_uses_https(settings)
    state = token_urlsafe(32)
    verifier = token_urlsafe(48)
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    cookie = sign_token(settings, STATE_AUDIENCE, STATE_LIFETIME, {"state": state, "verifier": verifier})
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.github_callback_url,
        "scope": "read:user",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }

    response = RedirectResponse(f"{AUTHORIZE_URL}?{urlencode(params)}", status_code=302, headers=PRIVATE_HEADERS)
    response.set_cookie(
        state_cookie_name(secure),
        cookie,
        max_age=int(STATE_LIFETIME.total_seconds()),
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    return response


async def github_user_id(settings: Settings, code: str, verifier: str) -> int:
    async with httpx.AsyncClient(timeout=10) as client:
        token_response = await client.post(
            TOKEN_URL,
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "redirect_uri": settings.github_callback_url,
                "code": code,
                "code_verifier": verifier,
            },
        )
        token_response.raise_for_status()
        token = token_response.json().get("access_token")
        if not isinstance(token, str) or not token:
            raise ValueError("GitHub did not return an access token")

        profile = await client.get(
            USER_URL,
            headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"},
        )
        profile.raise_for_status()
        user_id = profile.json().get("id")
        if type(user_id) is not int or user_id < 1:
            raise ValueError("GitHub did not return a valid user ID")
        return user_id


@router.get("/callback")
async def github_callback(
    request: Request, settings: Settings, code: str = "", state: str = "", error: str = ""
) -> Response:
    secure = oauth_uses_https(settings)
    cookie_name = state_cookie_name(secure)

    try:
        flow = decode_token(settings, STATE_AUDIENCE, request.cookies.get(cookie_name, ""))
        valid_state = compare_digest(state.encode(), flow["state"].encode())
    except jwt.InvalidTokenError:
        valid_state = False

    if not valid_state:
        return JSONResponse({"detail": "Invalid or expired GitHub OAuth state"}, 400, headers=PRIVATE_HEADERS)

    if error or not code:
        response = JSONResponse({"detail": "GitHub sign-in was not completed"}, 400, headers=PRIVATE_HEADERS)
    else:
        try:
            user_id = await github_user_id(settings, code, flow["verifier"])
        except (httpx.HTTPError, ValueError, AttributeError):
            response = JSONResponse({"detail": "GitHub sign-in could not be verified"}, 502, headers=PRIVATE_HEADERS)
        else:
            token = issue_access_token(settings, DemoUser(f"github:{user_id}", "STUDENT"))
            response = JSONResponse(token.model_dump(), headers=PRIVATE_HEADERS)
    response.delete_cookie(cookie_name, httponly=True, secure=secure, samesite="lax")
    return response
