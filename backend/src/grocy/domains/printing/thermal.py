"""Thermal shopping list receipts in ESC/POS, as Grocy's PrintService sends them."""

import asyncio
import os
import socket
import unicodedata
import zlib
from contextlib import suppress
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.php import (
    loose_equals,
    numeric_value,
    pdo_parameter,
    php_error,
    php_round,
    php_string,
)
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.php_values import truthy
from grocy.core.time import server_timezone
from grocy.db.rows import rows
from grocy.vendor import vendor_path

_ESCPOS_CHARACTERS = vendor_path(
    "mike42-escpos-php",
    "src",
    "Mike42",
    "Escpos",
    "PrintBuffers",
    "cache",
    "Characters-default.ser.z",
)
_ESC = b"\x1b"
_GS = b"\x1d"
_JUSTIFY_LEFT = 0
_JUSTIFY_CENTER = 1
_MODE_FONT_A = 0
_MODE_DOUBLE_WIDTH = 32
_CUT_FULL = 65
_CONNECT_TIMEOUT = 60


def _unserialize(data: bytes, position: int) -> tuple[Any, int]:
    kind = data[position : position + 1]
    if kind == b"i":
        end = data.index(b";", position)
        return int(data[position + 2 : end]), end + 1
    colon = data.index(b":", position + 2)
    size = int(data[position + 2 : colon])
    if kind == b"s":
        start = colon + 2
        return data[start : start + size].decode(), start + size + 2
    position = colon + 2
    values: dict[Any, Any] = {}
    for _ in range(size):
        key, position = _unserialize(data, position)
        values[key], position = _unserialize(data, position)
    return values, position + 1


@lru_cache
def _character_tables() -> tuple[dict[int, int], dict[int, dict[int, int]]]:
    tables, _ = _unserialize(zlib.decompress(_ESCPOS_CHARACTERS.read_bytes()), 0)
    return tables["available"], tables["encode"]


class _EscposPrinter:
    def __init__(self) -> None:
        self.data = bytearray(_ESC + b"@")
        self.table = 0

    def text(self, value: str) -> None:
        available, encode = _character_tables()
        table = self.table
        block: list[int] = []
        for character in unicodedata.normalize("NFC", value):
            point = ord(character)
            if point not in available or point in encode.get(table, {}):
                block.append(point)
            else:
                self._write(block, table)
                table = available[point]
                block = [point]
        if block:
            self._write(block, table)

    def _write(self, points: list[int], table: int) -> None:
        mapping = _character_tables()[1].get(table, {})
        raw = bytearray()
        for point in points:
            if point in mapping:
                raw.append(mapping[point])
            elif 31 < point < 127 or point == 10:
                raw.append(point)
            elif point != 13:
                raw += b"?"
        if self.table != table:
            self.data += _ESC + b"t" + bytes([table])
            self.table = table
        self.data += raw

    def feed(self, lines: int = 1) -> None:
        self.data += b"\n" if lines <= 1 else _ESC + b"d" + bytes([lines])

    def justify(self, justification: int) -> None:
        self.data += _ESC + b"a" + bytes([justification])

    def mode(self, mode: int) -> None:
        self.data += _ESC + b"!" + bytes([mode])

    def size(self, width: int, height: int) -> None:
        self.data += _GS + b"!" + bytes([16 * (width - 1) + height - 1])

    def reverse(self, enabled: bool) -> None:
        self.data += _GS + b"B" + bytes([1 if enabled else 0])

    def cut(self) -> None:
        self.data += _GS + b"V" + bytes([_CUT_FULL, 3])


def _shopping_list_output(print_header: bool, lines: list[str]) -> bytes:
    printer = _EscposPrinter()
    if print_header:
        printer.justify(_JUSTIFY_CENTER)
        printer.mode(_MODE_DOUBLE_WIDTH)
        printer.size(4, 4)
        printer.reverse(True)
        printer.text("Grocy")
        printer.justify(_JUSTIFY_LEFT)
        printer.size(1, 1)
        printer.reverse(False)
        printer.feed(2)
        printer.text(datetime.now(server_timezone()).strftime("%d/%m/%Y %H:%M"))
        printer.mode(_MODE_FONT_A)
        printer.feed(2)
    for line in lines:
        printer.text(line)
        printer.feed()
    printer.feed(3)
    printer.cut()
    return bytes(printer.data)


def _list_parameter(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    if any(isinstance(key, str) for key in value):
        raise GrocyError(
            "SQLSTATE[HY093]: Invalid parameter number: parameter was not defined", code=None
        )
    if list(value) != [0]:
        raise GrocyError("SQLSTATE[HY000]: General error: 25 column index out of range", code=None)
    return value[0]


async def shopping_list_lines(session: AsyncSession, list_id: Any) -> list[str]:
    identifier = pdo_parameter(_list_parameter(list_id))
    if not await rows(session, "SELECT * FROM `shopping_lists` WHERE (id = ?)", (identifier,)):
        raise GrocyError("Shopping list does not exist", code=None)
    configuration = get_settings().thermal_printer_configuration()
    print_notes = truthy(configuration["TPRINTER_PRINT_NOTES"])
    print_names = truthy(configuration["TPRINTER_PRINT_QUANTITY_NAME"])
    quantities: list[str] = []
    products: list[str] = []
    items = await rows(
        session,
        "SELECT * FROM `uihelper_shopping_list` WHERE (shopping_list_id = ?)",
        (identifier,),
    )
    for item in items:
        valid = not loose_equals(item["product_id"], None) and not loose_equals(
            item["product_id"], ""
        )
        amount = 0.0
        note = ""
        if valid:
            product = next(
                iter(
                    await rows(
                        session,
                        "SELECT * FROM `products` WHERE (id = ?)",
                        (pdo_parameter(item["product_id"]),),
                    )
                ),
                None,
            )
            conversions = await rows(
                session,
                "SELECT * FROM `cache__quantity_unit_conversions_resolved` "
                "WHERE (product_id = ? AND from_qu_id = ? AND to_qu_id = ?)",
                (
                    pdo_parameter(None if product is None else product["id"]),
                    pdo_parameter(None if product is None else product["qu_id_stock"]),
                    pdo_parameter(item["qu_id"]),
                ),
            )
            factor = conversions[0]["factor"] if conversions else 1.0
            amount = php_round(numeric_value(item["amount"]) * numeric_value(factor))
            if print_notes and not loose_equals(item["note"], ""):
                note = " (" + php_string(item["note"]) + ")"
        if valid:
            quantity = php_string(amount)
            if print_names:
                unit = item["qu_name_plural"] if amount > 1 else item["qu_name"]
                quantity += " " + php_string(unit)
            quantities.append(quantity)
            products.append(php_string(item["product_name"]) + note)
        else:
            quantities.append(php_string(php_round(item["amount"])))
            products.append(php_string(item["note"]))
    width = max([1, *(len(quantity.encode()) for quantity in quantities)])
    return [
        quantity + " " * (width - len(quantity.encode())) + "  " + product
        for quantity, product in zip(quantities, products, strict=True)
    ]


def _connection_error(error: OSError) -> str:
    if isinstance(error, TimeoutError):
        return "Connection timed out"
    if isinstance(error, socket.gaierror) or error.errno is None:
        return error.strerror or str(error)
    return os.strerror(error.errno)


def _write_device(path: str, data: bytes) -> None:
    if path == "":
        raise php_error("Path must not be empty")
    try:
        with Path(path).open("wb+") as device:
            device.write(data)
    except OSError as error:
        raise GrocyError("Cannot initialise FilePrintConnector.", code=None) from error


async def _send_to_printer(data: bytes) -> None:
    configuration = get_settings().thermal_printer_configuration()
    if not truthy(configuration["TPRINTER_IS_NETWORK_PRINTER"]):
        await run_in_threadpool(
            _write_device, php_string(configuration["TPRINTER_CONNECTOR"]), data
        )
        return
    try:
        async with asyncio.timeout(_CONNECT_TIMEOUT):
            _reader, writer = await asyncio.open_connection(
                php_string(configuration["TPRINTER_IP"]), int(configuration["TPRINTER_PORT"])
            )
    except OSError as error:
        raise GrocyError(
            "Cannot initialise NetworkPrintConnector: " + _connection_error(error), code=None
        ) from error
    # The escpos-php connector ignores fwrite and fclose failures, so Grocy still reports OK.
    try:
        writer.write(data)
        with suppress(OSError):
            await writer.drain()
    finally:
        writer.close()
        with suppress(OSError):
            await writer.wait_closed()


async def print_shopping_list(
    session: AsyncSession, list_id: Any, print_header: bool
) -> dict[str, str]:
    lines = await shopping_list_lines(session, list_id)
    await _send_to_printer(_shopping_list_output(print_header, lines))
    return {"result": "OK"}
