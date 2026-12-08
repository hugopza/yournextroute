"""Argon2id password hashing (argon2-cffi, RFC 9106 low-memory profile)."""

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # Argon2id, t=3, m=64 MiB, p=4

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 1024


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("timing-equaliser-not-a-real-password")


def warm_up() -> None:
    """Precompute the dummy hash at startup, so the first unknown-email login
    of a process is not measurably slower than the following ones."""
    _dummy_hash()


def burn_verification_time(password: str) -> None:
    """Spend the same time as a real verification (unknown email path), so
    response timing does not reveal whether an account exists."""
    verify_password(_dummy_hash(), password)
