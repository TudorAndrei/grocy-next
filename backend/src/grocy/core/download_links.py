"""Short-lived, path-scoped download tokens for clients that cannot send headers."""

import hashlib
import hmac
import re
import secrets
import time
from functools import lru_cache

from grocy.core.config import get_settings
from grocy.core.routing import CALENDAR_FEED_PATH

LIFETIME_SECONDS = 60
TOKEN_PARAMETER = "download_token"

# Read-only GET routes that the web client opens in the system browser. FastAPI keeps
# its route tree internal, so the routes cannot declare themselves here.
_ALLOWED = (
    re.compile(r"/api/files/[A-Za-z0-9_-]+/[^/?#\\]+"),
    re.compile(
        r"/api/v2/(?:products|chores|batteries|recipes)/[0-9]+/grocycode(?:\?download=true)?"
    ),
    re.compile(re.escape(CALENDAR_FEED_PATH)),
)


@lru_cache
def _process_secret() -> bytes:
    return secrets.token_bytes(32)


def _key() -> bytes:
    configured = get_settings().download_link_secret
    return configured.encode() if configured else _process_secret()


def is_allowed(path_and_query: str) -> bool:
    """Whether a path with its query may be reached with a download token."""
    if ".." in path_and_query.split("?", 1)[0].split("/"):
        return False
    return any(pattern.fullmatch(path_and_query) for pattern in _ALLOWED)


def _signature(user_id: int, expires: int, path_and_query: str) -> str:
    message = f"{user_id}\n{expires}\nGET\n{path_and_query}".encode()
    return hmac.new(_key(), message, hashlib.sha256).hexdigest()


def issue(user_id: int, path_and_query: str, *, now: float | None = None) -> tuple[str, int]:
    expires = int(time.time() if now is None else now) + LIFETIME_SECONDS
    return f"{user_id}.{expires}.{_signature(user_id, expires, path_and_query)}", expires


def verify(token: str, path_and_query: str, *, now: float | None = None) -> int | None:
    """The signing user id when the token matches this exact path and is unexpired."""
    parts = token.split(".")
    if len(parts) != 3 or not parts[0].isascii() or not parts[0].isdigit():
        return None
    if not parts[1].isascii() or not parts[1].isdigit():
        return None
    user_id, expires = int(parts[0]), int(parts[1])
    expected = _signature(user_id, expires, path_and_query)
    if not hmac.compare_digest(expected.encode(), parts[2].encode()):
        return None
    if (time.time() if now is None else now) >= expires or not is_allowed(path_and_query):
        return None
    return user_id


def strip_token(query: str) -> tuple[str | None, str]:
    """Split the download token from a raw query string, keeping the other parameters as sent."""
    token = None
    rest = []
    for pair in query.split("&") if query else []:
        if pair.startswith(f"{TOKEN_PARAMETER}="):
            token = pair.removeprefix(f"{TOKEN_PARAMETER}=")
        else:
            rest.append(pair)
    return token, "&".join(rest)
