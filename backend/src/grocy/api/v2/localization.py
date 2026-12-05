"""Public language catalogs for the web login and application screens."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from grocy.core.config import get_settings
from grocy.core.deps import DbSession
from grocy.core.errors import NotFoundError
from grocy.domains.system.service import SystemService, available_locales, localization

router = APIRouter(tags=["localization"])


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


@router.get("/localization")
async def web_localization(
    request: Request, response: Response, session: DbSession, locale: str | None = None
) -> WebLocalization:
    languages = available_locales()
    if locale:
        if locale not in languages:
            raise NotFoundError("Language not found")
    else:
        locale = await SystemService(session).locale(
            None, ",".join(request.headers.getlist("accept-language"))
        )
    response.headers["Cache-Control"] = "max-age=2592000"
    response.headers["Vary"] = "Accept-Language"
    return WebLocalization.model_validate(
        {
            "locale": locale,
            "direction": "rtl" if locale == "he_IL" else "ltr",
            "languages": languages,
            "catalog": localization(locale, get_settings().mode),
        }
    )
