"""Label printer webhook payloads (Grocy LABEL_PRINTER feature)."""

import asyncio
import unicodedata
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.php_values import truthy
from grocy.db.pinned_schema import SCHEMA
from grocy.db.rows import rows
from grocy.domains.codes import grocycode
from grocy.domains.system.localization import translator

_STOCK_ROW_KEYS = (
    "product",
    "quantity_unit_stock",
    "default_quantity_unit_purchase",
    "default_quantity_unit_consume",
    "quantity_unit_price",
    "location",
    "default_consume_location",
)


def automatic_stock_labels_enabled() -> bool:
    settings = get_settings()
    return settings.feature_enabled("LABEL_PRINTER") and settings.label_printer_runs_on_server()


class DatabaseRow(dict[str, Any]):
    """A LessQL row object in a webhook payload.

    In JSON mode Grocy encodes it like an array. In form mode http_build_query
    reads only public object properties, and LessQL rows have none, so the row
    adds no form fields.
    """


def _rows_in(details: dict[str, Any], names: tuple[str, ...]) -> dict[str, Any]:
    return {
        key: DatabaseRow(value) if key in names and isinstance(value, dict) else value
        for key, value in details.items()
    }


def _stock_details(details: dict[str, Any]) -> dict[str, Any]:
    result = _rows_in(details, _STOCK_ROW_KEYS)
    result["product_barcodes"] = [DatabaseRow(row) for row in details["product_barcodes"]]
    return result


def _form_values(value: Any, name: str) -> list[tuple[str, str]]:
    if isinstance(value, DatabaseRow):
        return []
    if isinstance(value, dict):
        return [
            pair for key, item in value.items() for pair in _form_values(item, f"{name}[{key}]")
        ]
    if isinstance(value, list):
        return [
            pair for key, item in enumerate(value) for pair in _form_values(item, f"{name}[{key}]")
        ]
    if value is None:
        return []
    if isinstance(value, bool):
        return [(name, "1" if value else "0")]
    if isinstance(value, float):
        number = format(value, ".14g")
        if "e" in number:
            mantissa, exponent = number.split("e")
            if "." not in mantissa:
                mantissa += ".0"
            number = f"{mantissa}E{int(exponent):+d}"
        return [(name, number)]
    return [(name, str(value))]


async def send_label(payload: dict[str, Any]) -> None:
    settings = get_settings()
    if not settings.label_printer_runs_on_server():
        return
    options: dict[str, Any]
    if truthy(settings.label_printer_hook_json):
        options = {"json": payload}
    else:
        fields = [pair for name, value in payload.items() for pair in _form_values(value, name)]
        options = {
            "content": urlencode(fields).replace("~", "%7E"),
            "headers": {"Content-Type": "application/x-www-form-urlencoded"},
        }
    try:
        async with (
            asyncio.timeout(2),
            httpx.AsyncClient(timeout=2, follow_redirects=True, max_redirects=5) as client,
        ):
            response = await client.post(settings.label_printer_webhook, **options)
            if 400 <= response.status_code < 600:
                url = response.request.url
                if b":" in url.userinfo:
                    url = url.copy_with(username=url.username, password="***")
                label = "Client error" if response.status_code < 500 else "Server error"
                message = (
                    f"{label}: `{response.request.method} {url}` resulted in a "
                    f"`{response.status_code} {response.reason_phrase}` response"
                )
                try:
                    summary = response.content[:120].decode()
                except UnicodeDecodeError:
                    summary = ""
                if summary and all(
                    unicodedata.category(character)[0] in "LMNPSZ" or character in "\n\r\t"
                    for character in summary
                ):
                    if len(response.content) > 120:
                        summary += " (truncated...)"
                    message += ":\n" + summary + "\n"
                raise GrocyError(message, code=None)
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as exc:
        raise GrocyError("Label printer request failed", code=None) from exc


async def stock_label(
    product_id: int,
    details: dict[str, Any],
    entry: dict[str, Any],
    due_date: str | None,
    locale: str,
) -> dict[str, Any]:
    payload = {
        "product": details["product"]["name"],
        "grocycode": grocycode.encode(grocycode.PRODUCT, product_id, entry["stock_id"]),
        "details": _stock_details(details),
        "stock_entry": DatabaseRow(entry),
        **get_settings().label_printer_params,
    }
    if get_settings().feature_enabled("STOCK_BEST_BEFORE_DATE_TRACKING"):
        payload["due_date"] = f"{translator(locale)('DD')}: {due_date or ''}"
    await send_label(payload)
    return payload


async def _object_label(
    kind: str, code: str, identifier: str, name: Any, details: Any
) -> dict[str, Any]:
    payload = {
        kind: name,
        "grocycode": grocycode.encode(code, identifier),
        "details": details,
        **get_settings().label_printer_params,
    }
    await send_label(payload)
    return payload


async def chore_label(chore_id: str, details: dict[str, Any]) -> dict[str, Any]:
    payload = _rows_in(details, ("chore", "last_done_by", "next_execution_assigned_user"))
    name = details["chore"]["name"]
    return await _object_label("chore", grocycode.CHORE, chore_id, name, payload)


async def battery_label(battery_id: str, details: dict[str, Any]) -> dict[str, Any]:
    rows = _rows_in(details, ("battery",))
    return await _object_label(
        "battery", grocycode.BATTERY, battery_id, details["battery"]["name"], rows
    )


async def recipe_label(session: AsyncSession, recipe_id: str) -> dict[str, Any]:
    fields = ", ".join(f"`{field}`" for field in SCHEMA["tables"]["recipes"])
    found = await rows(session, f"SELECT {fields} FROM `recipes` WHERE `id` = ?", (recipe_id,))
    if not found:
        return await _object_label("recipe", grocycode.RECIPE, recipe_id, None, None)
    recipe = found[0]
    return await _object_label(
        "recipe", grocycode.RECIPE, recipe_id, recipe["name"], DatabaseRow(recipe)
    )


async def product_label(details: dict[str, Any]) -> dict[str, Any]:
    product = details["product"]
    return await _object_label(
        "product", grocycode.PRODUCT, product["id"], product["name"], _stock_details(details)
    )
