from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.config import Settings
from app.core.errors import problem_responses
from app.core.security.rate_limit import (
    AttemptLimiter,
    RateLimitedError,
    Reservation,
    release_all,
    reserve_all,
)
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
    PasswordChangeRequest,
    RegisterRequest,
    SettingsOut,
    SettingsUpdate,
    SetupRequest,
    UserOut,
)
from app.modules.identity.setup_token import SetupToken

auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
me_router = APIRouter(prefix="/api/v1", tags=["me"], responses=problem_responses(401))


class AuthLimiters:
    """Attempt limits, reserved atomically *before* any password hashing.

    - login, per (email, IP): ``LOGIN_MAX_FAILURES`` failures;
    - login, per email (any IP) and per IP (any email): 4x that, which caps
      distributed guessing and spraying without letting one client lock an
      account out for everyone after a handful of attempts;
    - registration, per IP: ``REGISTER_MAX_ATTEMPTS`` attempts, successful or
      not (account creation hashes a password);
    - password change, per user: ``LOGIN_MAX_FAILURES`` wrong current passwords.
    """

    def __init__(self, settings: Settings) -> None:
        window = settings.login_failure_window_seconds
        failures = settings.login_max_failures
        keys = settings.rate_limit_max_keys
        self.login_email_ip = AttemptLimiter(failures, window, max_keys=keys)
        self.login_email = AttemptLimiter(failures * 4, window, max_keys=keys)
        self.login_ip = AttemptLimiter(failures * 4, window, max_keys=keys)
        self.register_ip = AttemptLimiter(
            settings.register_max_attempts, window, max_keys=keys
        )
        self.password_user = AttemptLimiter(failures, window, max_keys=keys)


def _limiters(request: Request) -> AuthLimiters:
    limiters: AuthLimiters = request.app.state.auth_limiters
    return limiters


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@contextmanager
def _rate_limited(
    pairs: list[tuple[AttemptLimiter, str]], detail: str
) -> Iterator[list[Reservation]]:
    """Reserve on every limiter (or answer 429). Reservations are released if
    the body raises anything but an HTTP error (e.g. a database failure)."""
    try:
        reservations = reserve_all(pairs)
    except RateLimitedError as exc:
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    try:
        yield reservations
    except HTTPException:
        raise
    except BaseException:
        release_all(reservations)
        raise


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
    responses=problem_responses(403, 409, 422),
)
def setup(
    body: SetupRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> UserOut:
    """First-run only: create the owner account (and sign in). Requires the
    one-time ``setup_token`` printed to the server console at startup (403 if
    wrong). Rejected with 409 as soon as any user exists."""
    if not service.setup_required(db):
        raise HTTPException(status_code=409, detail="Setup has already been completed.")
    setup_token: SetupToken = request.app.state.setup_token
    if not setup_token.matches(body.setup_token.get_secret_value()):
        raise HTTPException(status_code=403, detail="Invalid setup token.")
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
    responses=problem_responses(403, 409, 422, 429),
)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> UserOut:
    """Self-registration; only when ``REGISTRATION_MODE=open``, which is
    allowed in development/test only (default closed). Rate-limited per IP."""
    if settings.registration_mode != "open":
        raise HTTPException(status_code=403, detail="Registration is closed.")
    limiters = _limiters(request)
    with _rate_limited(
        [(limiters.register_ip, _client_ip(request))],
        "Too many registration attempts. Try again later.",
    ):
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
    ip_key = _client_ip(request)
    with _rate_limited(
        [
            (limiters.login_email_ip, f"{email_key}\x00{ip_key}"),
            (limiters.login_email, email_key),
            (limiters.login_ip, ip_key),
        ],
        "Too many failed login attempts. Try again later.",
    ) as reservations:
        user = service.authenticate(db, body.email, body.password.get_secret_value())
        if user is None:
            # Keep the reservations: this failure counts.
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        release_all(reservations)
    limiters.login_email_ip.reset(f"{email_key}\x00{ip_key}")
    issued = service.issue_session(
        db,
        user,
        ttl=session_ttl(settings),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookie(response, settings, issued.token, issued.expires_at)
    return UserOut.model_validate(user)


@auth_router.post(
    "/password",
    operation_id="change_password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(400, 401, 422, 429),
)
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    auth: CurrentAuth,
    settings: AppSettings,
) -> None:
    """Change the signed-in user's password. Every session of the user is
    revoked (other browsers are signed out); this browser gets a fresh session
    cookie. 400 if ``current_password`` is wrong."""
    limiters = _limiters(request)
    with _rate_limited(
        [(limiters.password_user, str(auth.user.id))],
        "Too many failed password change attempts. Try again later.",
    ) as reservations:
        try:
            issued = service.change_password(
                auth.db,
                auth.user,
                current_password=body.current_password.get_secret_value(),
                new_password=body.new_password.get_secret_value(),
                ttl=session_ttl(settings),
                user_agent=request.headers.get("user-agent"),
            )
        except service.InvalidPasswordError as exc:
            raise HTTPException(
                status_code=400, detail="Current password is incorrect."
            ) from exc
        release_all(reservations)
    set_session_cookie(response, settings, issued.token, issued.expires_at)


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
