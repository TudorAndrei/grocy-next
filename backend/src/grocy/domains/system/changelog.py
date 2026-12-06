"""Grocy's release notes, with the HTML cleaned for the about page."""

import json
from functools import lru_cache
from typing import Any

import nh3

from grocy.vendor import vendor_path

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
