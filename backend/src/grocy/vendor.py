"""Paths into the copied third-party sources under grocy/_vendor."""

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent / "_vendor"
GROCY_CORE = ROOT / "grocy-core"
LOCALIZATION = GROCY_CORE / "localization"


def vendor_path(*parts: str) -> Path:
    return ROOT.joinpath(*parts)


def is_locale_folder(name: str) -> bool:
    """A translation folder that the catalog may load (Grocy's configuration check)."""
    return re.fullmatch(r"[A-Za-z0-9_@-]+", name) is not None and (LOCALIZATION / name).is_dir()


@lru_cache
def localization_entries() -> frozenset[str]:
    """PHP scandir() of the localization folder: ".", ".." and the .pot files included."""
    return frozenset({".", "..", *os.listdir(LOCALIZATION)})


@lru_cache
def openapi_specification() -> dict[str, Any]:
    return json.loads((GROCY_CORE / "grocy.openapi.json").read_text())
