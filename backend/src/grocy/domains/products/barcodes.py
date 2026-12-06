"""Read the product and optional stock entry from a Grocycode."""

from grocy.core.errors import GrocyError
from grocy.domains.codes import grocycode


def parse_product_code(barcode: str) -> tuple[int, str | None] | None:
    code = grocycode.parse(barcode)
    if code is None:
        return None
    if code.kind != grocycode.PRODUCT:
        raise GrocyError("The Grocycode does not identify a product")
    if not code.identifier.isascii() or not code.identifier.isdigit() or int(code.identifier) <= 0:
        return None
    return int(code.identifier), code.extra[0] if code.extra else None
