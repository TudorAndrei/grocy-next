"""Paths into the copied third-party sources under grocy/_vendor."""

from pathlib import Path

ROOT = Path(__file__).parent / "_vendor"
GROCY_CORE = ROOT / "grocy-core"
LOCALIZATION = GROCY_CORE / "localization"


def vendor_path(*parts: str) -> Path:
    return ROOT.joinpath(*parts)
