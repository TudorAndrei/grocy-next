"""Presentation data for native system pages."""

import json
from functools import lru_cache
from typing import Any

import nh3
from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import SqlValue
from grocy.compatibility.lessql import cookie_parameters
from grocy.core.request_context import cookie_header
from grocy.core.urls import construct_url, request_base
from grocy.domains.system.service import SystemService
from grocy.domains.users.credentials import SESSION_COOKIE
from grocy.vendor import vendor_path

router = APIRouter(tags=["system"])
_RESOURCES = vendor_path("grocy-system")


@lru_cache
def changelog() -> dict[str, Any]:
    data = json.loads((_RESOURCES / "changelog.json").read_text())
    for item in data["changelog_items"]:
        item["body_html"] = nh3.clean(
            item["body_html"],
            tags={
                "a",
                "b",
                "blockquote",
                "br",
                "code",
                "del",
                "em",
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
                "hr",
                "img",
                "li",
                "ol",
                "p",
                "pre",
                "strong",
                "table",
                "tbody",
                "td",
                "th",
                "thead",
                "tr",
                "ul",
            },
            attributes={"a": {"href", "title"}, "img": {"src", "alt", "title"}},
            url_schemes={"http", "https"},
            clean_content_tags={"script", "style"},
            link_rel="noopener noreferrer",
        )
    return data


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
