"""Which API family a request path belongs to."""

API_ROOT = "/api"
API_PREFIX = API_ROOT + "/"
HEALTH_PATH = "/api/health"
# Grocy's calendar feed also accepts the key of its sharing link as `secret`.
CALENDAR_FEED_PATH = "/api/calendar/ical"
V2_ROOT = "/api/v2"
V2_PREFIX = V2_ROOT + "/"
MCP_PATH = V2_PREFIX + "mcp"

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def is_next_api(path: str) -> bool:
    """Grocy Next's own API: the v2 routes and the health check."""
    return path.startswith(V2_PREFIX) or path == HEALTH_PATH


def is_legacy_api(path: str) -> bool:
    """The Grocy-compatible API, which keeps the pinned release's HTTP and error rules."""
    return path.startswith(API_PREFIX) and not is_next_api(path)


def is_calendar_feed(path: str) -> bool:
    return path == CALENDAR_FEED_PATH
