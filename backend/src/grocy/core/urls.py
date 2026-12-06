"""Construct legacy links from the request host and configured URL rules."""

from fastapi import Request, Response

from grocy.core.config import get_settings


def request_base(request: Request) -> str:
    forwarded = ", ".join(request.headers.getlist("x-forwarded-proto"))
    secure = "https" in forwarded or request.url.scheme == "https"
    return ("https" if secure else "http") + "://" + request.headers.get("host", "")


def construct_url(base: str, path: str) -> str:
    settings = get_settings()
    root = base if settings.base_url == "/" else settings.base_url
    rewriting = "" if settings.disable_url_rewriting is False else "/index.php"
    return root.rstrip("/") + rewriting + path


def empty_html(status_code: int = 200) -> Response:
    """An empty response with the content type that Slim gives a PHP page."""
    return Response(status_code=status_code, headers={"Content-Type": "text/html; charset=UTF-8"})


def legacy_redirect(request: Request, path: str) -> Response:
    """Grocy's 302 redirect to a page of this installation."""
    response = empty_html(302)
    response.headers["Location"] = construct_url(request_base(request), path)
    return response
