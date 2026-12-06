"""Stock-entry paper labels from the pinned template, with embedded print assets."""

import base64
from html import escape
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.php import php_string
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.domains.codes import grocycode
from grocy.domains.codes.image import grocycode_png
from grocy.domains.printing.assets import print_font_styles
from grocy.domains.system.service import SystemService, localization


async def stock_entry_label(
    session: AsyncSession, entry: dict[str, Any] | None, locale: str, base_url: str
) -> str:
    name = ""
    due = ""
    identity = php_string(entry["id"]) if entry is not None else ""
    image = f"{base_url}/stockentry/{identity}/grocycode?size=100"
    if entry is not None:
        name = php_string(
            await session.scalar(
                text("SELECT name FROM products WHERE id=:id"), {"id": entry["product_id"]}
            )
        )
        due = php_string(entry["best_before_date"])
        code = grocycode.encode(
            grocycode.PRODUCT, entry["product_id"], php_string(entry["stock_id"])
        )
        try:
            png = await run_in_threadpool(grocycode_png, code, get_settings().grocycode_type, 100)
        except (GrocyError, ValueError):
            # Grocy links the image as a separate request, so a failed image never
            # fails the label; keep the URL fallback in that case.
            pass
        else:
            image = "data:image/png;base64," + base64.b64encode(png).decode()
    translations = localization(locale, get_settings().mode)["messages"][""].get("DD")
    caption = translations[0] if translations and translations[0] else "DD"
    date = (
        f"<span>{escape(caption)}: {escape(due)}</span>"
        if get_settings().feature_enabled("STOCK_BEST_BEFORE_DATE_TRACKING")
        else ""
    )
    fonts = await run_in_threadpool(print_font_styles)
    return f"""<html>
<head><meta charset="utf-8"><title>{escape(name)}</title>
<style>{fonts}
body {{ font-family: 'Roboto', sans-serif; }}
img {{ float: left; margin-right: .5rem; max-height: 25px; width: auto; margin-top: 2px; }}
.productname {{ font-size: 20px; display: inline-block; font-weight: bold; }}
</style></head>
<body><p><img src="{escape(image)}"><span class="productname">{escape(name)}</span><br>
{date}</p></body></html>"""


async def stock_entry_paper(
    session: AsyncSession,
    entry: dict[str, Any] | None,
    user_id: int,
    accept_language: str,
    base_url: str,
) -> str:
    locale = await SystemService(session).locale(user_id, accept_language)
    return await stock_entry_label(session, entry, locale, base_url)
