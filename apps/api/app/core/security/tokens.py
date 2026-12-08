import hashlib
import secrets


def new_session_token() -> str:
    """256-bit random opaque token (sent to the browser only, never stored)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
