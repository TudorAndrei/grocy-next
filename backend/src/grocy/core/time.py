"""The server time zone shared by API times and calendar events."""

import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def server_timezone() -> ZoneInfo:
    return _zone(os.environ.get("TZ"))


@lru_cache
def _zone(configured: str | None) -> ZoneInfo:
    if configured is not None:
        name = configured.removeprefix(":") or "UTC"
    else:
        local = str(Path("/etc/localtime").resolve())
        name = local.partition("zoneinfo/")[2]
        if not name and Path("/etc/timezone").is_file():
            name = Path("/etc/timezone").read_text().strip()
    try:
        return ZoneInfo(name or "UTC")
    except (ValueError, ZoneInfoNotFoundError):
        return ZoneInfo("UTC")


def server_timestamp() -> str:
    """The current server-local time in Grocy's SQL text format."""
    return datetime.now(server_timezone()).strftime("%Y-%m-%d %H:%M:%S")
