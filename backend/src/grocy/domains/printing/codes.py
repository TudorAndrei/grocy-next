"""Grocycode images as Grocy's /grocycode pages serve them."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import format_datetime

from starlette.concurrency import run_in_threadpool

from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import php_error
from grocy.core.config import get_settings
from grocy.core.php_values import truthy
from grocy.domains.codes.image import grocycode_png


@dataclass(frozen=True)
class CodeImage:
    data: bytes
    media_type: str
    headers: dict[str, str] = field(default_factory=dict)


async def code_image(code: str, query_string: bytes) -> CodeImage:
    """Read `size` and `download` from the raw query string like the Grocy controller."""
    parameters = query_parameters(query_string)
    try:
        data = await run_in_threadpool(
            grocycode_png, code, get_settings().grocycode_type, parameters.get("size")
        )
    except ValueError as error:
        raise php_error("Division by zero") from error
    download = truthy(parameters.get("download", False))
    headers = {
        "Cache-Control": "no-cache",
        "Last-Modified": format_datetime(datetime.now(UTC), usegmt=True),
    }
    if download:
        headers["Content-Disposition"] = "attachment; filename=Grocycode.png"
    return CodeImage(data, "application/octet-stream" if download else "image/png", headers)
