import re
import secrets
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from grocy.core.client_defaults import client_defaults
from grocy.core.php_values import is_numeric, truthy
from grocy.vendor import is_locale_folder

# Modes with a demo database per locale.
DEMO_MODES = frozenset({"demo", "prerelease"})
# Modes in which Grocy skips authentication.
OPEN_MODES = DEMO_MODES | {"dev"}


class AuthMode(StrEnum):
    """GROCY_AUTH_MODE: Grocy's AUTH_CLASS, and what each mode lets a client do."""

    DEFAULT = "default"
    API_KEY = "api-key"
    SESSION = "session"
    LDAP = "ldap"
    REVERSE_PROXY = "reverse-proxy"

    @property
    def middleware(self) -> str:
        """The Grocy middleware class of this mode."""
        names = {
            AuthMode.DEFAULT: "Default",
            AuthMode.API_KEY: "ApiKey",
            AuthMode.SESSION: "Session",
            AuthMode.LDAP: "Ldap",
            AuthMode.REVERSE_PROXY: "ReverseProxy",
        }
        return "Grocy\\Middleware\\" + names[self] + "AuthMiddleware"

    @property
    def accepts_api_key(self) -> bool:
        return self is not AuthMode.SESSION

    @property
    def needs_api_key(self) -> bool:
        """Only a key signs in; a failed key is not followed by another credential."""
        return self is AuthMode.API_KEY

    @property
    def reads_proxy_user(self) -> bool:
        return self is AuthMode.REVERSE_PROXY

    @property
    def uses_directory(self) -> bool:
        return self is AuthMode.LDAP

    @property
    def issues_session_cookie(self) -> bool:
        return self in {AuthMode.SESSION, AuthMode.LDAP}

    @property
    def has_native_login(self) -> bool:
        """Grocy's login form implements ProcessLogin for these middlewares only."""
        return self in {AuthMode.DEFAULT, AuthMode.LDAP}

    @property
    def manages_users_externally(self) -> bool:
        return self in {AuthMode.LDAP, AuthMode.REVERSE_PROXY}


def _valid_weekday(value: Any, minimum: int) -> bool:
    if value is None or value is False or value == "":
        return True
    return is_numeric(value) and minimum <= float(value) <= 6


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GROCY_", env_file=".env", extra="ignore")

    app_name: str = "grocy-next"
    use_native_php: bool = False
    php_executable: str = "php"
    mode: str = "production"
    demo_db_suffix: str | None = None
    currency: str = "USD"
    energy_unit: str = "kcal"
    grocycode_type: str = "2D"
    default_locale: str = "en"
    calendar_first_day_of_week: Any = ""
    calendar_show_week_of_year: bool | str = True
    meal_plan_first_day_of_week: Any = ""
    entry_page: str = "stock"
    base_url: str = "/"
    base_path: str = ""
    disable_url_rewriting: bool | str = False
    default_permissions: list[str] = ["ADMIN"]
    default_user_settings: dict[str, Any] = {}
    auth_mode: AuthMode = AuthMode.DEFAULT
    disable_auth: bool | str = False
    reverse_proxy_auth_header: str = "Remote-User"
    reverse_proxy_auth_use_env: bool = False
    ldap_address: str = ""
    ldap_base_dn: str = ""
    ldap_bind_dn: str = ""
    ldap_bind_pw: str = Field(default="", repr=False)
    ldap_user_filter: str = ""
    ldap_uid_attr: str = ""
    ldap_start_tls: bool = False
    ldap_ca_certs_file: Path | None = None
    ldap_connect_timeout: int = Field(default=5, gt=0)
    ldap_receive_timeout: int = Field(default=10, gt=0)
    debug: bool = False
    database_url: str = f"sqlite+aiosqlite:///{Path('data') / 'grocy.db'}"
    database_busy_timeout_ms: int = 5000
    database_wal: bool = True
    api_key_header: str = "GROCY-API-KEY"
    host: str = "127.0.0.1"
    port: int = 8000
    auto_create_schema: bool = True
    seed_demo_data: bool = True
    dev_open_api_key: str = "dev-key"
    # Signs download links. Empty means a random key per process; set it for several workers.
    download_link_secret: str = Field(default="", repr=False)
    setup_token: str = ""
    mcp_enabled: bool = True
    mcp_api_key: str = ""
    files_root: Path = Path("data/files")
    datapath: Path = Path("data")
    stock_barcode_lookup_plugin: str = "OpenFoodFactsBarcodeLookupPlugin"
    max_upload_bytes: int = 20 * 1024 * 1024
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    label_printer_webhook: str = ""
    label_printer_run_server: bool | str = True
    label_printer_hook_json: bool | str = True
    label_printer_params: dict[str, Any] = {"font_family": "Source Sans Pro (Regular)"}
    thermal_printer_device: str = ""
    thermal_printer_host: str = ""
    thermal_printer_port: int = 9100
    tprinter_is_network_printer: bool | str = False
    tprinter_print_quantity_name: bool | str = True
    tprinter_print_notes: bool | str = True
    tprinter_ip: str = "127.0.0.1"
    tprinter_port: int = 9100
    tprinter_connector: str = "/dev/usb/lp0"
    feature_flag_stock: bool | str = True
    feature_flag_shoppinglist: bool | str = True
    feature_flag_recipes: bool | str = True
    feature_flag_chores: bool | str = True
    feature_flag_tasks: bool | str = True
    feature_flag_batteries: bool | str = True
    feature_flag_equipment: bool | str = True
    feature_flag_calendar: bool | str = True
    feature_flag_label_printer: bool | str = False
    feature_flag_stock_price_tracking: bool | str = True
    feature_flag_stock_location_tracking: bool | str = True
    feature_flag_stock_best_before_date_tracking: bool | str = True
    feature_flag_stock_product_opened_tracking: bool | str = True
    feature_flag_stock_product_freezing: bool | str = True
    feature_flag_stock_best_before_date_field_number_pad: bool | str = True
    feature_flag_shoppinglist_multiple_lists: bool | str = True
    feature_flag_recipes_mealplan: bool | str = True
    feature_flag_chores_assignments: bool | str = True
    feature_flag_thermal_printer: bool | str = False
    feature_flag_disable_browser_barcode_camera_scanning: bool | str = False
    feature_flag_auto_torch_on_with_camera: bool | str = True

    @model_validator(mode="before")
    @classmethod
    def parse_feature_flag_values(cls, values: Any) -> Any:
        """Read "true" and "false" in PHP boolean settings, and keep any other text as set."""
        if isinstance(values, dict):
            values = dict(values)
            for name, value in values.items():
                field = cls.model_fields.get(name)
                if field is not None and field.annotation == bool | str and isinstance(value, str):
                    value = value.rstrip("\r\n")
                    values[name] = {"true": True, "false": False}.get(value.lower(), value)
        return values

    @model_validator(mode="after")
    def validate_configuration(self) -> Self:
        modes = ["production", "dev", "demo", "prerelease"]
        if self.mode not in modes:
            raise ValueError(f'Invalid mode "{self.mode}" set, only {", ".join(modes)} allowed')
        if not is_locale_folder(self.default_locale):
            raise ValueError(
                f'Invalid locale "{self.default_locale}" set, '
                "locale needs to exist in folder localization"
            )
        if re.fullmatch(r"[A-z]{3}", self.currency) is None:
            raise ValueError("CURRENCY is not in ISO 4217 format (three letter code)")
        if not _valid_weekday(self.calendar_first_day_of_week, 0):
            raise ValueError("Invalid value for CALENDAR_FIRST_DAY_OF_WEEK")
        pages = [
            "stock",
            "shoppinglist",
            "recipes",
            "chores",
            "tasks",
            "batteries",
            "equipment",
            "calendar",
            "mealplan",
        ]
        if self.entry_page not in pages:
            raise ValueError(
                f'Invalid entry page "{self.entry_page}" set, only {", ".join(pages)} allowed'
            )
        if not _valid_weekday(self.meal_plan_first_day_of_week, -1):
            raise ValueError("Invalid value for MEAL_PLAN_FIRST_DAY_OF_WEEK")
        defaults = self.user_defaults()
        for name in ["auto_night_mode_time_range_from", "auto_night_mode_time_range_to"]:
            value = defaults[name]
            if (
                not isinstance(value, str)
                or re.fullmatch(r"(?:2[0-3]|[01][0-9]):[0-5][0-9]", value) is None
            ):
                raise ValueError(f"{name} is not in HH:mm format ({value})")
        return self

    def _demo_suffix(self) -> str | None:
        if self.mode not in DEMO_MODES:
            return None
        return self.default_locale if self.demo_db_suffix is None else self.demo_db_suffix

    def active_database_url(self) -> str:
        if (suffix := self._demo_suffix()) is not None:
            path = (self.datapath / f"grocy_{suffix}.db").resolve()
            return "sqlite+aiosqlite:///" + str(path)
        return self.database_url

    def database_file(self) -> Path | None:
        """The SQLite file of the active database, or None for an in-memory database."""
        database = make_url(self.active_database_url()).database
        return Path(database) if database and database != ":memory:" else None

    def active_files_root(self) -> Path:
        root = self.files_root
        if (suffix := self._demo_suffix()) is not None:
            root = Path(str(root) + "/" + suffix)
        return root.resolve()

    def user_defaults(self) -> dict[str, Any]:
        return {**client_defaults()["user_settings"], **self.default_user_settings}

    def feature_flags(self) -> dict[str, bool | str]:
        flags = {
            name.upper(): getattr(self, name)
            for name in type(self).model_fields
            if name.startswith("feature_flag_")
        }
        # Keep automatic printer setup for existing Grocy Next deployments.
        if "feature_flag_label_printer" not in self.model_fields_set and self.label_printer_webhook:
            flags["FEATURE_FLAG_LABEL_PRINTER"] = True
        if "feature_flag_thermal_printer" not in self.model_fields_set and (
            self.thermal_printer_host or self.thermal_printer_device
        ):
            flags["FEATURE_FLAG_THERMAL_PRINTER"] = True
        return flags

    def feature_enabled(self, name: str) -> bool:
        return truthy(self.feature_flags()[f"FEATURE_FLAG_{name.upper()}"])

    def thermal_printer_configuration(self) -> dict[str, Any]:
        values = {
            name.upper(): getattr(self, name)
            for name in type(self).model_fields
            if name.startswith("tprinter_")
        }
        aliases = {
            "tprinter_connector": ("thermal_printer_device", ""),
            "tprinter_ip": ("thermal_printer_host", ""),
            "tprinter_port": ("thermal_printer_port", 9100),
        }
        for name, (legacy, default) in aliases.items():
            if name not in self.model_fields_set and getattr(self, legacy) != default:
                values[name.upper()] = getattr(self, legacy)
        if "tprinter_is_network_printer" not in self.model_fields_set and self.thermal_printer_host:
            values["TPRINTER_IS_NETWORK_PRINTER"] = True
        return values

    def label_printer_runs_on_server(self) -> bool:
        return truthy(self.label_printer_run_server)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def _generated_setup_token() -> str:
    return secrets.token_urlsafe(16)


def setup_token() -> str:
    """The configured first-user setup token, or one generated per process and logged."""
    return get_settings().setup_token or _generated_setup_token()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
