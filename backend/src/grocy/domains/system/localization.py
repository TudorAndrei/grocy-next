"""Grocy's message catalogs, the translator, and the locale of a user or request."""

import ast
import json
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.php import numeric_value, php_string
from grocy.core.client_defaults import client_defaults
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.php_values import empty
from grocy.domains.users import settings as user_settings
from grocy.vendor import LOCALIZATION, is_locale_folder, localization_entries


def _po_messages(path: Path) -> tuple[dict[str, dict[str, list[str]]], str | None]:
    messages: dict[str, dict[str, list[str]]] = {}
    plural_forms = None
    entry: dict[str, str] = {}
    active = ""

    def save() -> None:
        nonlocal plural_forms
        key = entry.get("msgid")
        if key == "":
            header = entry.get("msgstr", "")
            match = re.search(r"^Plural-Forms: (.+)$", header, re.MULTILINE)
            if match:
                plural_forms = match[1]
        elif key is not None:
            singular = entry.get("msgstr", entry.get("msgstr[0]", ""))
            plurals = [
                entry[name] for name in entry if name.startswith("msgstr[") and name != "msgstr[0]"
            ]
            messages.setdefault(entry.get("msgctxt", ""), {})[key] = (
                [singular, *plurals] if any(plurals) else [singular]
            )
        entry.clear()

    for line in [*path.read_text().splitlines(), ""]:
        line = line.strip()
        if not line:
            save()
            active = ""
        elif line.startswith('"') and active:
            entry[active] += ast.literal_eval(line)
        elif not line.startswith("#"):
            match = re.fullmatch(r'(msgid|msgstr(?:\[\d+\])?|msgctxt|msgid_plural)\s+(".*")', line)
            if match:
                active = match[1]
                entry[active] = ast.literal_eval(match[2])
    return messages, plural_forms


@lru_cache
def available_locales() -> tuple[str, ...]:
    return tuple(sorted(name for name in localization_entries() if is_locale_folder(name)))


def localization(locale: str) -> dict[str, Any]:
    """The message catalog; demo strings are part of it outside production mode."""
    return _catalog(locale, get_settings().mode)


def translator(locale: str) -> Callable[[str], str]:
    """Grocy __t without arguments: the first translation, else the message id."""
    messages = localization(locale)["messages"].get("", {})

    def translate(text: str) -> str:
        found = messages.get(text)
        return found[0] if found and found[0] else text

    return translate


def text_direction(locale: str) -> str:
    # Grocy's BaseController marks only he_IL as right-to-left.
    return "rtl" if locale == "he_IL" else "ltr"


@lru_cache
def _catalog(locale: str, mode: str) -> dict[str, Any]:
    defaults = client_defaults()["localization"]
    folder = LOCALIZATION / locale
    if not is_locale_folder(locale):
        return defaults
    messages: dict[str, dict[str, list[str]]] = {}
    plural_forms = None
    files = [
        "strings",
        "chore_assignment_types",
        "component_translations",
        "stock_transaction_types",
        "chore_period_types",
        "userfield_types",
        "permissions",
        "locales",
    ]
    if mode != "production":
        files.append("demo_data")
    for name in files:
        path = folder / f"{name}.po"
        if path.is_file():
            translated, forms = _po_messages(path)
            for context, values in translated.items():
                messages.setdefault(context, {}).update(values)
            plural_forms = forms or plural_forms
    count = re.search(r"nplurals\s*=\s*([0-9]+)", plural_forms or "")
    if count:
        size = int(count[1])
        for values in messages.values():
            for key, translations in values.items():
                if len(translations) > 1:
                    values[key] = [*translations, *([""] * size)][:size]
    return {"domain": defaults["domain"], "plural-forms": plural_forms, "messages": messages}


async def locale(session: AsyncSession, user_id: int | None, accept_language: str = "") -> str:
    """Grocy's LocaleMiddleware: the user's setting, else Accept-Language, else the default.

    It accepts any scandir() entry of the localization folder, not only translation folders.
    """
    available = localization_entries()
    setting = None if user_id is None else await user_settings.setting(session, user_id, "locale")
    if not empty(setting) and php_string(setting) in available:
        return php_string(setting)
    preferences: dict[str, float] = {}
    for element in accept_language.split(","):
        parts = element.split(";q=")
        preferences[parts[0]] = float(numeric_value(parts[1])) if len(parts) > 1 else 1.0
    for name, _quality in sorted(preferences.items(), key=lambda item: -item[1]):
        for candidate in (name, name[:5], name[:2]):
            if candidate in available:
                return candidate
    return get_settings().default_locale


def log_missing_localization(value: Any) -> None:
    if not isinstance(value, str):
        raise GrocyError("Missing localization text", code=None)
    if value:
        path = get_settings().datapath / "missing-localization.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        values = json.loads(path.read_text()) if path.is_file() else []
        if value not in values:
            values.append(value)
            path.write_text(json.dumps(values, ensure_ascii=False))
