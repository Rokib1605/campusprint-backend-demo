from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.auth_config import AuthSettings
from app.auth_store import AuthStore
from app.auth_views import router as auth_router
from app.options import router as option_router
from app.orders import router as order_router
from app.storage import MemoryStore


def create_app(store: MemoryStore | None = None, *, auth_settings: AuthSettings | None = None) -> FastAPI:
    settings = auth_settings if auth_settings is not None else AuthSettings.from_env()
    accounts = AuthStore(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.validate()
        accounts.initialize()
        yield

    app = FastAPI(
        title="CampusPrint",
        description="Print options, orders, and account authentication for CampusPrint.",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.state.store = store if store is not None else MemoryStore.seeded()
    app.state.auth_store = accounts
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(auth_router)
    app.include_router(option_router)
    app.include_router(order_router)

    @app.middleware("http")
    async def protect_account_pages(request: Request, call_next):
        response = await call_next(request)
        if request.url.path in {"/", "/register", "/login", "/logout", "/forgot-password", "/reset-password"}:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
            )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok"}

    return app


load_dotenv()
app = create_app()
