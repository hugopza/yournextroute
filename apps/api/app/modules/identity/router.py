from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.errors import problem_responses
from app.core.security.rate_limit import FailedAttemptLimiter
from app.modules.identity import service
from app.modules.identity.deps import (
    AppSettings,
    CurrentAuth,
    DbSession,
    clear_session_cookie,
    session_ttl,
    set_session_cookie,
)
from app.modules.identity.schemas import (
    AuthStatus,
    LoginRequest,
    RegisterRequest,
    SettingsOut,
    SettingsUpdate,
    SetupRequest,
    UserOut,
)

auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
me_router = APIRouter(prefix="/api/v1", tags=["me"], responses=problem_responses(401))


class LoginLimiters:
    """Failed-login limits per email and (looser) per client IP."""

    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self.by_email = FailedAttemptLimiter(max_failures, window_seconds)
        self.by_ip = FailedAttemptLimiter(max_failures * 4, window_seconds)


def _limiters(request: Request) -> LoginLimiters:
    limiters: LoginLimiters = request.app.state.login_limiters
    return limiters


@auth_router.get("/status", operation_id="get_auth_status")
def auth_status(db: DbSession, settings: AppSettings) -> AuthStatus:
    return AuthStatus(
        setup_required=service.setup_required(db),
        registration_open=settings.registration_mode == "open",
    )


@auth_router.post(
    "/setup",
    operation_id="setup_owner",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(409, 422),
)
def setup(
    body: SetupRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> UserOut:
    """First-run only: create the owner account (and sign in). Rejected with
    409 as soon as any user exists."""
    try:
        issued = service.setup_owner(
            db,
            body,
            ttl=session_ttl(settings),
            user_agent=request.headers.get("user-agent"),
        )
    except (service.SetupNotAllowedError, service.EmailTakenError) as exc:
        raise HTTPException(
            status_code=409, detail="Setup has already been completed."
        ) from exc
    set_session_cookie(response, settings, issued.token, issued.expires_at)
    return UserOut.model_validate(issued.user)


@auth_router.post(
    "/register",
    operation_id="register",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(403, 409, 422),
)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> UserOut:
    """Self-registration; only when ``REGISTRATION_MODE=open`` (default closed)."""
    if settings.registration_mode != "open":
        raise HTTPException(status_code=403, detail="Registration is closed.")
    try:
        issued = service.register_member(
            db,
            body,
            ttl=session_ttl(settings),
            user_agent=request.headers.get("user-agent"),
        )
    except service.SetupNotAllowedError as exc:
        raise HTTPException(
            status_code=409, detail="Complete first-run setup first."
        ) from exc
    except service.EmailTakenError as exc:
        raise HTTPException(
            status_code=409, detail="Could not register this email."
        ) from exc
    set_session_cookie(response, settings, issued.token, issued.expires_at)
    return UserOut.model_validate(issued.user)


@auth_router.post(
    "/login", operation_id="login", responses=problem_responses(401, 422, 429)
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> UserOut:
    limiters = _limiters(request)
    email_key = body.email.strip().lower()
    ip_key = request.client.host if request.client else "unknown"
    retry_after = limiters.by_email.retry_after(
        email_key
    ) or limiters.by_ip.retry_after(ip_key)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = service.authenticate(db, body.email, body.password.get_secret_value())
    if user is None:
        limiters.by_email.record_failure(email_key)
        limiters.by_ip.record_failure(ip_key)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    limiters.by_email.reset(email_key)
    issued = service.issue_session(
        db,
        user,
        ttl=session_ttl(settings),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookie(response, settings, issued.token, issued.expires_at)
    return UserOut.model_validate(user)


@auth_router.post(
    "/logout", operation_id="logout", status_code=status.HTTP_204_NO_CONTENT
)
def logout(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> None:
    """Revoke the current session server-side and clear the cookie. Idempotent."""
    token = request.cookies.get(settings.session_cookie_name)
    if token and len(token) <= 256:
        service.logout(db, token)
    clear_session_cookie(response, settings)


@me_router.get("/me", operation_id="get_me")
def me(auth: CurrentAuth) -> UserOut:
    return UserOut.model_validate(auth.user)


@me_router.get("/settings", operation_id="get_settings")
def get_settings(auth: CurrentAuth) -> SettingsOut:
    return SettingsOut.model_validate(service.get_settings(auth.db, auth.user))


@me_router.patch(
    "/settings", operation_id="update_settings", responses=problem_responses(422)
)
def update_settings(body: SettingsUpdate, auth: CurrentAuth) -> SettingsOut:
    return SettingsOut.model_validate(service.update_settings(auth.db, auth.user, body))
