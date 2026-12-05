"""Which API family a request path belongs to."""

HEALTH_PATH = "/api/health"
V2_PREFIX = "/api/v2/"


def is_next_api(path: str) -> bool:
    """Grocy Next's own API: the v2 routes and the health check."""
    return path.startswith(V2_PREFIX) or path == HEALTH_PATH


def is_legacy_api(path: str) -> bool:
    """The Grocy-compatible API, which keeps the pinned release's HTTP and error rules."""
    return path.startswith("/api/") and not is_next_api(path)
