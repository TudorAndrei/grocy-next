"""Grocycode text, `grcy:<kind>:<id>[:<stock id>]`, as Grocy's GrocycodeService writes it."""

from dataclasses import dataclass
from typing import Any

from grocy.compatibility.php import php_string
from grocy.core.errors import GrocyError

PREFIX = "grcy"
PRODUCT = "p"
BATTERY = "b"
CHORE = "c"
RECIPE = "r"


def encode(kind: str, identifier: Any, stock_id: str | None = None) -> str:
    """Identifiers use PHP string conversion; a stock id of None is left out, "" is kept."""
    code = f"{PREFIX}:{kind}:{php_string(identifier)}"
    return code if stock_id is None else f"{code}:{stock_id}"


@dataclass(frozen=True)
class Grocycode:
    kind: str
    identifier: str
    extra: tuple[str, ...]


def parse(text: str) -> Grocycode | None:
    parts = text.split(":")
    if len(parts) < 3 or parts[0] != PREFIX:
        return None
    return Grocycode(parts[1], parts[2], tuple(parts[3:]))


def parse_product_code(text: str) -> tuple[int, str | None] | None:
    """The product id and optional stock id of a product Grocycode; None for other text."""
    code = parse(text)
    if code is None:
        return None
    if code.kind != PRODUCT:
        raise GrocyError("The Grocycode does not identify a product")
    if not code.identifier.isascii() or not code.identifier.isdigit() or int(code.identifier) <= 0:
        return None
    return int(code.identifier), code.extra[0] if code.extra else None


def stock_entry(entry: dict[str, Any] | None) -> str:
    """The code of a stock entry; Grocy's page reads empty properties for a missing entry."""
    entry = entry or {}
    return encode(PRODUCT, entry.get("product_id"), php_string(entry.get("stock_id")))
