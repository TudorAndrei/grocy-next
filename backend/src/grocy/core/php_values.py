"""PHP 8 scalar rules shared by the configuration and the compatibility layer."""

import re
from typing import Any

WHITESPACE = " \t\n\r\v\f"
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def is_numeric(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    return isinstance(value, str) and NUMBER.fullmatch(value.strip(WHITESPACE)) is not None


def empty(value: Any) -> bool:
    if isinstance(value, str):
        return value in ("", "0")
    return not value


def truthy(value: Any) -> bool:
    return not empty(value)
