"""The configured barcode lookup plugin: built-in names and user plugin files."""

import importlib.util
import logging
import re
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from grocy.compatibility.php import php_string
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.plugins import BaseBarcodeLookupPlugin

OPEN_FOOD_FACTS = "OpenFoodFactsBarcodeLookupPlugin"
DEMO = "DemoBarcodeLookupPlugin"
_BUILT_IN_NAMES = {OPEN_FOOD_FACTS: "Open Food Facts", DEMO: "Demo"}

logger = logging.getLogger(__name__)
_loaded: dict[tuple[Path, int], type[BaseBarcodeLookupPlugin]] = {}


def user_plugin_path(name: str) -> Path | None:
    """The plugin file in the data folder, when `name` is a class name and the file exists."""
    path = get_settings().datapath / "plugins" / (name + ".py")
    return path if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) and path.is_file() else None


def load_plugin(path: Path, name: str) -> type[BaseBarcodeLookupPlugin]:
    """The plugin class, executed again only when its file changes."""
    key = (path, path.stat().st_mtime_ns)
    if (plugin := _loaded.get(key)) is None:
        plugin = _loaded[key] = _execute_plugin(path, name)
    return plugin


def _execute_plugin(path: Path, name: str) -> type[BaseBarcodeLookupPlugin]:
    specification = importlib.util.spec_from_file_location("grocy_user_plugin_" + name, path)
    if specification is None or specification.loader is None:
        raise GrocyError(f"Plugin {name} was not found", code=None)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    plugin = getattr(module, name, None)
    if not isinstance(plugin, type) or not issubclass(plugin, BaseBarcodeLookupPlugin):
        raise GrocyError(f"Plugin {name} must extend BaseBarcodeLookupPlugin", code=None)
    return plugin


async def barcode_lookup_plugin_name() -> str:
    name = get_settings().stock_barcode_lookup_plugin
    if path := user_plugin_path(name):
        try:
            plugin = await run_in_threadpool(load_plugin, path, name)
            return php_string(plugin.plugin_name)
        except Exception:
            # The pages still render; the lookup itself reports the error.
            logger.exception("Barcode lookup plugin %s cannot be loaded", name)
            return ""
    return _BUILT_IN_NAMES.get(name, "")
