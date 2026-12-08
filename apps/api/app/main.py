from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings
from app.core.errors import install_problem_handlers
from app.core.security.csrf import CSRFOriginMiddleware
from app.db.session import Database
from app.modules.identity.router import LoginLimiters, auth_router, me_router
from app.modules.profile.router import router as profile_router

VERSION = version("yournextroute-api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    database = (
        Database(settings.app_database_url) if settings.app_database_url else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if database is not None:
            database.dispose()

    app = FastAPI(title="YourNextRoute API", version=VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.state.login_limiters = LoginLimiters(
        settings.login_max_failures, settings.login_failure_window_seconds
    )
    install_problem_handlers(app)

    # Order: CORS is outermost so preflights are answered before the CSRF check.
    app.add_middleware(CSRFOriginMiddleware, trusted_origins=settings.cors_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health", operation_id="get_health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    app.include_router(auth_router)
    app.include_router(me_router)
    app.include_router(profile_router)
    return app
