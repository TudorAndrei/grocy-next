"""Paths into the copied third-party sources under grocy/_vendor."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent / "_vendor"
GROCY_CORE = ROOT / "grocy-core"
LOCALIZATION = GROCY_CORE / "localization"


def vendor_path(*parts: str) -> Path:
    return ROOT.joinpath(*parts)


@lru_cache
def openapi_specification() -> dict[str, Any]:
    return json.loads((GROCY_CORE / "grocy.openapi.json").read_text())
