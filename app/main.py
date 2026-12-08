from fastapi import FastAPI

from app.auth import AuthSettings, router as auth_router
from app.oauth import router as oauth_router
from app.options import router as option_router
from app.orders import router as order_router
from app.storage import MemoryStore


def create_app(store: MemoryStore | None = None, *, auth_settings: AuthSettings | None = None) -> FastAPI:
    """App factory allows each test to have independent data."""
    app = FastAPI(
        title="CampusPrint CRUD & Integration Testing Demo",
        description="Print options and orders with JWT authentication, GitHub OAuth, and integration tests.",
        version="1.1.0",
    )
    app.state.store = store if store is not None else MemoryStore.seeded()
    app.state.auth_settings = auth_settings if auth_settings is not None else AuthSettings.from_env()
    app.include_router(auth_router)
    app.include_router(oauth_router)
    app.include_router(option_router)
    app.include_router(order_router)

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok"}

    return app


app = create_app()
