import logging
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings
from app.core.errors import install_problem_handlers
from app.core.security.csrf import CSRFOriginMiddleware
from app.core.security.passwords import warm_up
from app.core.storage import LocalFileStorage
from app.db.session import Database
from app.modules.ai.router import router as ai_router
from app.modules.applications.router import follow_ups_router
from app.modules.applications.router import router as applications_router
from app.modules.companies.router import companies_router, contacts_router
from app.modules.files.router import router as files_router
from app.modules.identity import service as identity_service
from app.modules.identity.router import AuthLimiters, auth_router, me_router
from app.modules.identity.setup_token import SetupToken
from app.modules.jobs.router import router as jobs_router
from app.modules.messages.router import router as messages_router
from app.modules.overview.router import router as overview_router
from app.modules.profile.router import router as profile_router
from app.modules.resumes.router import router as resumes_router
from app.modules.scheduler.runner import SyncScheduler
from app.modules.sources.router import router as sources_router
from app.modules.sources.service import SyncRunner

VERSION = version("yournextroute-api")

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    database = (
        Database(settings.app_database_url) if settings.app_database_url else None
    )

    executor = ThreadPoolExecutor(
        max_workers=max(1, settings.sync_workers), thread_name_prefix="sync"
    )
    runner = SyncRunner(database, executor) if database is not None else None
    setup_token = SetupToken(settings.setup_token)
    warm_up()  # dummy Argon2 hash for unknown-email logins

    def announce_setup_if_needed() -> None:
        if database is None:
            return
        try:
            with database.session() as db:
                required = identity_service.setup_required(db)
        except Exception:  # DB down at startup: setup will tell later
            log.warning("could not check first-run setup state at startup")
            return
        if required:
            setup_token.announce()

    @asynccontextmanager
    async def lifespan(app_: FastAPI) -> AsyncIterator[None]:
        announce_setup_if_needed()
        scheduler: SyncScheduler | None = None
        if settings.scheduler_enabled and database is not None:
            scheduler = SyncScheduler(
                database,
                app_.state.sync_runner,
                tick_seconds=settings.scheduler_tick_seconds,
            )
            scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown()
            executor.shutdown(wait=False, cancel_futures=True)
            if database is not None:
                database.dispose()

    app = FastAPI(title="YourNextRoute API", version=VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.state.sync_runner = runner
    app.state.auth_limiters = AuthLimiters(settings)
    app.state.setup_token = setup_token
    app.state.file_storage = LocalFileStorage(settings.data_dir)
    install_problem_handlers(app)

    # Order: CORS is outermost so preflights are answered before the CSRF check.
    app.add_middleware(
        CSRFOriginMiddleware,
        trusted_origins=settings.cors_origins,
        allowed_hosts=settings.allowed_hosts,
        session_cookie_name=settings.session_cookie_name,
    )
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
    app.include_router(sources_router)
    app.include_router(jobs_router)
    app.include_router(companies_router)
    app.include_router(contacts_router)
    app.include_router(applications_router)
    app.include_router(follow_ups_router)
    app.include_router(overview_router)
    app.include_router(files_router)
    app.include_router(resumes_router)
    app.include_router(messages_router)
    app.include_router(ai_router)
    return app
