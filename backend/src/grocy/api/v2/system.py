"""System pages: about, the login form targets and the language catalogs."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from grocy.api.auth import AuthenticatedActor
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.api.v2.schemas import SqlValue
from grocy.compatibility.lessql import cookie_parameters
from grocy.core.cache_control import LONG_CACHE
from grocy.core.errors import NotFoundError
from grocy.core.request_context import cookie_header
from grocy.core.urls import construct_url, request_base
from grocy.domains.system.changelog import changelog
from grocy.domains.system.localization import available_locales, localization, text_direction
from grocy.domains.system.service import SystemService
from grocy.domains.users.credentials import SESSION_COOKIE

router = APIRouter(tags=["system"])


class LocalizationCatalog(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    domain: str
    plural_forms: str | None = Field(alias="plural-forms")
    # Message context -> message id -> translations, one per plural form.
    messages: dict[str, dict[str, list[str]]]


class WebLocalization(BaseModel):
    locale: str
    direction: str
    languages: list[str]
    catalog: LocalizationCatalog


class SystemInfo(BaseModel):
    grocy_version: SqlValue | dict[str, str]
    php_version: str
    python_version: str
    sqlite_version: str
    db_version: SqlValue
    os: str
    client: str
    server_version: str


class ChangelogItem(BaseModel):
    version: str
    release_date: str
    release_number: int
    body_html: str


class Changelog(BaseModel):
    newest_release_number: int
    changelog_items: list[ChangelogItem]


class About(BaseModel):
    system_info: SystemInfo
    changelog: Changelog


class LoginContext(BaseModel):
    login_url: str
    logout_url: str
    browser_session_supplied: bool


@router.get("/system/about")
async def about(request: Request, _actor: AuthenticatedActor, session: DbSession) -> About:
    return About.model_validate(
        {
            "system_info": await SystemService(session).info(
                request.headers.get("user-agent", "unknown")
            ),
            "changelog": changelog(),
        }
    )


@router.get("/system/login-context")
async def login_context(request: Request) -> LoginContext:
    """Public form targets and cookie presence, without credentials or an authenticated actor."""
    base = request_base(request)
    header = cookie_header(request)
    return LoginContext(
        login_url=construct_url(base, "/login"),
        logout_url=construct_url(base, "/logout"),
        browser_session_supplied=SESSION_COOKIE in cookie_parameters(header),
    )


@router.get("/localization")
async def web_localization(
    request: Request, response: Response, session: DbSession, locale: str | None = None
) -> WebLocalization:
    languages = available_locales()
    if locale:
        if locale not in languages:
            raise NotFoundError("Language not found")
    else:
        locale = await request_locale(request, session, None)
    response.headers["Cache-Control"] = LONG_CACHE
    response.headers["Vary"] = "Accept-Language"
    return WebLocalization.model_validate(
        {
            "locale": locale,
            "direction": text_direction(locale),
            "languages": languages,
            "catalog": localization(locale),
        }
    )
