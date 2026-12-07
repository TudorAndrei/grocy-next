from __future__ import annotations

import inspect
import re
import secrets
import string
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.input import database_error
from grocy.compatibility.php import loose_equals, php_string
from grocy.compatibility.rows import save_rows
from grocy.core.actor import Actor
from grocy.core.client_defaults import client_defaults
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.php_values import empty, is_numeric
from grocy.db.models.catalog import Location, Product, QuantityUnit
from grocy.domains.products.barcode_plugins import (
    DEMO,
    OPEN_FOOD_FACTS,
    load_plugin,
    user_plugin_path,
)
from grocy.domains.users import settings as user_settings

_OFF_USER_AGENT = "GrocyOpenFoodFactsBarcodeLookupPlugin/1.0 (https://grocy.info)"
_IMAGE_USER_AGENT_PREFIX = "Grocy/"
_REQUIRED = (
    "name",
    "location_id",
    "qu_id_purchase",
    "qu_id_stock",
    "__qu_factor_purchase_to_stock",
    "__barcode",
)


def _preset(settings: dict[str, Any], key: str, first_id: int) -> Any:
    """Grocy's plugins: the user's preset unless it loosely equals -1, else the first row."""
    value = settings.get(key, -1)
    return first_id if loose_equals(value, -1) else value


def _ascii_name(value: str) -> str:
    return re.sub(r"[^\x20-\x7E]", "", value)


async def lookup_open_food_facts(
    session: AsyncSession, actor: Actor, barcode: str, locale: str
) -> dict[str, Any] | None:
    """Grocy's plugin names the product in the request locale (GROCY_LOCALE)."""
    preferences = await user_settings.all_settings(session, actor.user_id)
    localized = f"product_name_{locale[:2]}"
    digits = re.sub(r"[^0-9]", "", barcode)
    url = (
        f"https://world.openfoodfacts.org/api/v2/product/{digits}"
        f"?fields=product_name,image_url,{localized}"
    )
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        response = await client.get(url, headers={"User-Agent": _OFF_USER_AGENT})
    if response.status_code == 404:
        return None
    try:
        data = response.json()
    except ValueError:
        return None
    if response.status_code != 200 or data.get("status") != 1:
        return None
    product = data.get("product") or {}
    name = product.get(localized) or product.get("product_name") or ""
    name = _ascii_name(str(name))
    image_url = product.get("image_url") or ""

    locations = list(
        (await session.execute(select(Location).where(Location.active == 1).order_by(Location.id)))
        .scalars()
        .all()
    )
    units = list(
        (
            await session.execute(
                select(QuantityUnit).where(QuantityUnit.active == 1).order_by(QuantityUnit.id)
            )
        )
        .scalars()
        .all()
    )
    if not locations or not units:
        raise GrocyError("No locations or quantity units available for barcode lookup")

    location_id = _preset(preferences, "product_presets_location_id", locations[0].id)
    qu_id = _preset(preferences, "product_presets_qu_id", units[0].id)

    return {
        "name": name,
        "location_id": location_id,
        "qu_id_purchase": qu_id,
        "qu_id_stock": qu_id,
        "__qu_factor_purchase_to_stock": 1,
        "__barcode": barcode,
        "__image_url": image_url,
    }


def validate_plugin_output(
    output: dict[str, Any],
    *,
    locations: set[int],
    quantity_units: set[int],
) -> dict[str, Any]:
    if not isinstance(output, dict):
        raise GrocyError("Plugin output must be an associative array", code=None)
    for prop in _REQUIRED:
        if prop not in output:
            raise GrocyError(f"Plugin output does not provide needed property {prop}", code=None)
    location_id = output["location_id"]
    if not any(loose_equals(location_id, identity) for identity in locations):
        raise GrocyError(
            f"Provided location_id ({location_id}) is not a valid location id", code=None
        )
    qu_purchase = output["qu_id_purchase"]
    if not any(loose_equals(qu_purchase, identity) for identity in quantity_units):
        raise GrocyError(
            f"Provided qu_id_purchase ({qu_purchase}) is not a valid quantity unit id",
            code=None,
        )
    qu_stock = output["qu_id_stock"]
    if not any(loose_equals(qu_stock, identity) for identity in quantity_units):
        raise GrocyError(
            f"Provided qu_id_stock ({qu_stock}) is not a valid quantity unit id",
            code=None,
        )
    factor = output["__qu_factor_purchase_to_stock"]
    if empty(factor) or not is_numeric(factor):
        raise GrocyError(
            "Provided __qu_factor_purchase_to_stock is empty or not a number", code=None
        )
    return output


async def _download_image(image_url: str, barcode: str) -> str | None:
    if not image_url:
        return None
    version = client_defaults()["grocy_version"]["Version"]
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(
                image_url,
                headers={"User-Agent": f"{_IMAGE_USER_AGENT_PREFIX}{version} (https://grocy.info)"},
            )
            if response.status_code >= 400:
                return None
            body = response.content
    except httpx.HTTPError:
        return None
    path_part = urlparse(image_url).path
    extension = Path(path_part).suffix.lstrip(".")
    file_name = f"{barcode}.{extension}"
    root = get_settings().active_files_root() / "productpictures"
    root.mkdir(parents=True, exist_ok=True)
    target = (root / file_name).resolve()
    if not target.is_relative_to(root):
        return None

    def _write() -> None:
        target.write_bytes(body)

    await run_in_threadpool(_write)
    return file_name


async def create_product_from_lookup(
    session: AsyncSession,
    plugin_output: dict[str, Any],
) -> dict[str, Any]:
    name = plugin_output["name"]
    existing = (
        (await session.execute(select(Product).where(Product.name == name))).scalars().first()
    )
    if existing is not None:
        raise GrocyError(f'Product "{name}" already exists', code=None)

    product_data = {
        key: value
        for key, value in plugin_output.items()
        if key not in {"__barcode", "__qu_factor_purchase_to_stock", "__image_url"}
    }
    picture = await _download_image(
        php_string(plugin_output.get("__image_url") or ""),
        php_string(plugin_output["__barcode"]),
    )
    if picture:
        product_data["picture_file_name"] = picture

    try:
        identity = await save_rows(session, "products", product_data)
        await save_rows(
            session,
            "product_barcodes",
            {"product_id": identity, "barcode": plugin_output["__barcode"]},
        )
        if not loose_equals(plugin_output["qu_id_stock"], plugin_output["qu_id_purchase"]):
            await save_rows(
                session,
                "quantity_unit_conversions",
                {
                    "product_id": identity,
                    "from_qu_id": plugin_output["qu_id_purchase"],
                    "to_qu_id": plugin_output["qu_id_stock"],
                    "factor": plugin_output["__qu_factor_purchase_to_stock"],
                },
            )
    except DBAPIError as error:
        await session.rollback()
        raise database_error(error) from error
    result = dict(plugin_output)
    result["id"] = identity
    return result


async def _plugin_output(
    session: AsyncSession,
    actor: Actor,
    name: str,
    barcode: str,
    locale: str,
    locations: list[Location],
    units: list[QuantityUnit],
) -> Any:
    if path := user_plugin_path(name):
        try:
            plugin_class = await run_in_threadpool(load_plugin, path, name)
            plugin = plugin_class(
                [
                    {column.key: getattr(row, column.key) for column in Location.__table__.columns}
                    for row in locations
                ],
                [
                    {
                        column.key: getattr(row, column.key)
                        for column in QuantityUnit.__table__.columns
                    }
                    for row in units
                ],
                await user_settings.all_settings(session, actor.user_id),
            )
            result = await run_in_threadpool(plugin.execute_lookup, barcode)
            return await result if inspect.isawaitable(result) else result
        except GrocyError:
            raise
        except Exception as error:
            raise GrocyError(str(error), code=None) from error
    if name == OPEN_FOOD_FACTS:
        return await lookup_open_food_facts(session, actor, barcode, locale)
    if name == DEMO:
        # Grocy's demo plugin answers these two barcodes with no result and an error.
        if barcode == "nothing":
            return None
        if barcode == "error":
            raise GrocyError("This is the error message from the plugin...", code=None)
        settings = await user_settings.all_settings(session, actor.user_id)
        return {
            "name": "LookedUpProduct_"
            + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(5)),
            "location_id": _preset(settings, "product_presets_location_id", locations[0].id),
            "qu_id_purchase": _preset(settings, "product_presets_qu_id", units[0].id),
            "qu_id_stock": _preset(settings, "product_presets_qu_id", units[0].id),
            "__qu_factor_purchase_to_stock": 1,
            "__barcode": barcode,
        }
    raise GrocyError(f"Plugin {name} was not found", code=None)


async def external_barcode_lookup(
    session: AsyncSession,
    actor: Actor,
    barcode: str,
    locale: str,
    *,
    add: bool,
) -> dict[str, Any] | None:
    plugin = get_settings().stock_barcode_lookup_plugin
    if empty(plugin):
        raise GrocyError("No barcode lookup plugin defined", code=None)
    locations = list(
        (await session.execute(select(Location).where(Location.active == 1))).scalars().all()
    )
    units = list(
        (await session.execute(select(QuantityUnit).where(QuantityUnit.active == 1)))
        .scalars()
        .all()
    )
    raw = await _plugin_output(session, actor, plugin, barcode, locale, locations, units)
    if raw is None:
        return None
    output = validate_plugin_output(
        raw, locations={row.id for row in locations}, quantity_units={row.id for row in units}
    )
    if add:
        return await create_product_from_lookup(session, output)
    return output
