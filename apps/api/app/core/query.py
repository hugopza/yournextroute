"""Small query helpers shared by list endpoints."""

import base64
import binascii
import hashlib
import re
import unicodedata

MAX_OFFSET = 100_000


class InvalidCursorError(ValueError):
    pass


def encode_offset_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode().rstrip("=")


def decode_offset_cursor(cursor: str | None) -> int:
    """Opaque cursor -> offset. Lists are small (one catalog, a handful of
    users), so offset pagination behind an opaque cursor is sufficient and can
    be swapped for keyset pagination without changing the API."""
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode()).decode()
        prefix, _, value = raw.partition(":")
        offset = int(value)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError("Invalid cursor.") from exc
    if prefix != "o" or not 0 <= offset <= MAX_OFFSET:
        raise InvalidCursorError("Invalid cursor.")
    return offset


def contains_pattern(value: str) -> str:
    """ILIKE pattern matching ``value`` literally anywhere (escape char ``\\``)."""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def normalize_name(value: str) -> str:
    """Case- and punctuation-insensitive key for company names."""
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[^\w&+]+", " ", text).split())[:300]


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
