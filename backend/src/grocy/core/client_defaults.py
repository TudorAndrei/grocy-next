"""Client defaults from the pinned Grocy release."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

# The file sits with the other files taken from Grocy, under its license.
_DEFAULTS = Path(__file__).parents[1] / "compatibility" / "grocy_4_5_0_client_defaults.json"


@lru_cache
def client_defaults() -> dict[str, Any]:
    return json.loads(_DEFAULTS.read_text())
