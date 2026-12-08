"""Create the owner account from a local shell (alternative to web setup).

Usage (from ``apps/api``)::

    uv run python -m app.scripts.create_owner --email <email>
        [--display-name <name>] [--timezone <IANA zone>] [--password-stdin]

The password is prompted twice (not echoed), or read from the first line of
stdin with ``--password-stdin``. Only works while no account exists, exactly
like first-run setup; it never modifies an existing account. Uses the runtime
role (``APP_DATABASE_URL``), so RLS applies as in the API.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence

from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.db.session import Database
from app.modules.identity import service
from app.modules.identity.schemas import NewAccount


def _read_password(from_stdin: bool, prompt: Callable[[str], str]) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = prompt("Password: ")
    if prompt("Repeat password: ") != first:
        raise ValueError("Passwords do not match.")
    return first


def main(
    argv: Sequence[str] | None = None,
    *,
    database: Database | None = None,
    prompt: Callable[[str], str] = getpass.getpass,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name")
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args(argv)

    owns_database = database is None
    if database is None:
        settings = Settings()
        if not settings.app_database_url:
            print("APP_DATABASE_URL is not configured.", file=sys.stderr)
            return 2
        database = Database(settings.app_database_url)
    try:
        with database.session() as db:
            if not service.setup_required(db):
                print(ALREADY_DONE, file=sys.stderr)
                return 1
        account = _account(args, prompt)
        if account is None:
            return 2
        with database.session() as db:
            try:
                user = service.create_owner(db, account)
            except (service.SetupNotAllowedError, service.EmailTakenError):
                print(ALREADY_DONE, file=sys.stderr)
                return 1
            db.commit()
            print(f"Owner account created (id {user.id}). Sign in with it now.")
            return 0
    finally:
        if owns_database:
            database.dispose()


ALREADY_DONE = "An account already exists; setup is complete. Nothing changed."


def _account(
    args: argparse.Namespace, prompt: Callable[[str], str]
) -> NewAccount | None:
    try:
        password = _read_password(args.password_stdin, prompt)
        return NewAccount(
            email=args.email,
            password=SecretStr(password),
            display_name=args.display_name,
            timezone=args.timezone,
        )
    except ValidationError as exc:
        for error in exc.errors():
            field = ".".join(str(part) for part in error["loc"])
            print(f"{field}: {error['msg']}", file=sys.stderr)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    return None


if __name__ == "__main__":
    raise SystemExit(main())
