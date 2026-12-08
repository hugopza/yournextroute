"""Client-side SCRAM-SHA-256 verifiers for PostgreSQL role passwords.

``ALTER ROLE ... PASSWORD '<plaintext>'`` puts the secret into the statement
text, where server logs (``log_statement``, errors) or client traces may record
it. PostgreSQL also accepts a precomputed verifier
(``SCRAM-SHA-256$<iterations>:<salt>$<StoredKey>:<ServerKey>``, RFC 5802/7677)
and stores it as is, so only the verifier ever crosses the wire.

Standard library only. PostgreSQL normalises passwords with SASLprep; this
module accepts printable ASCII only (identical under SASLprep) and refuses
anything else rather than risk a verifier that does not match.
"""

import base64
import hashlib
import hmac
import secrets

PREFIX = "SCRAM-SHA-256"
DEFAULT_ITERATIONS = 4096  # PostgreSQL's default scram_iterations


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _check_password(password: str) -> bytes:
    if not password or not all(32 <= ord(ch) < 127 for ch in password):
        raise ValueError(
            "The database role password must be non-empty printable ASCII "
            "(needed to precompute its SCRAM verifier)."
        )
    return password.encode("ascii")


def scram_sha256_verifier(
    password: str,
    *,
    salt: bytes | None = None,
    iterations: int = DEFAULT_ITERATIONS,
) -> str:
    raw = _check_password(password)
    salt = salt if salt is not None else secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", raw, salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    return f"{PREFIX}${iterations}:{_b64(salt)}${_b64(stored_key)}:{_b64(server_key)}"


def verifier_matches(verifier: str | None, password: str) -> bool:
    """True when ``verifier`` (as stored in ``pg_authid``) is for ``password``."""
    if not verifier or not verifier.startswith(f"{PREFIX}$"):
        return False
    try:
        _, params, _keys = verifier.split("$")
        iterations_text, salt_b64 = params.split(":")
        expected = scram_sha256_verifier(
            password,
            salt=base64.b64decode(salt_b64, validate=True),
            iterations=int(iterations_text),
        )
    except ValueError:
        return False
    return hmac.compare_digest(expected, verifier)
