"""PHP SAPI's $_POST parsing of a form request body."""

from email import policy
from email.parser import BytesParser
from typing import Any
from urllib.parse import quote_from_bytes, unquote_to_bytes

from fastapi import Request

from grocy.compatibility.lessql import query_parameters


def _form_parameters(pairs: list[bytes], maximum: int) -> dict[Any, Any]:
    registered: list[tuple[Any, bytes]] = []
    for pair in pairs[:maximum]:
        name, _, value = pair.partition(b"=")
        # PHP truncates variable names at NUL, while field values retain it.
        name = unquote_to_bytes(name.replace(b"+", b" ")).split(b"\x00", 1)[0]
        encoded = quote_from_bytes(name, safe="").encode() + b"=" + value
        parsed = query_parameters(encoded)
        if not parsed:
            continue
        key, nested = next(iter(parsed.items()))
        depth = 0
        while isinstance(nested, dict) and nested:
            depth += 1
            nested = next(iter(nested.values()))
        if depth > 64:
            # An over-deep registration removes an earlier value of this variable.
            registered = [item for item in registered if item[0] != key]
        else:
            registered.append((key, encoded))
    return query_parameters(b"&".join(pair for _key, pair in registered))


async def post_parameters(request: Request) -> dict[Any, Any] | None:
    """PHP's $_POST, which Slim only receives for these two exact media types."""
    headers = request.headers.getlist("content-type")
    content_type = headers[-1].strip(" \t") if headers else ""
    media = content_type.split(";", 1)[0]
    if media == "application/x-www-form-urlencoded":
        # PHP SAPI, unlike parse_str, registers the 1001st URL-encoded pair.
        return _form_parameters((await request.body()).split(b"&"), 1001)
    if media != "multipart/form-data":
        return None
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + await request.body()
    )
    fields = []
    if message.is_multipart():
        for part in message.iter_parts():
            if part.get_content_disposition() != "form-data":
                continue
            name = part.get_param("name", header="content-disposition")
            filename = part.get_param("filename", header="content-disposition")
            if not isinstance(name, str) or filename is not None:
                continue
            # PHP does not decode a multipart field's Content-Transfer-Encoding.
            if "Content-Transfer-Encoding" in part:
                del part["Content-Transfer-Encoding"]
            value = part.get_payload(decode=True)
            if not isinstance(value, bytes):
                continue
            fields.append(
                quote_from_bytes(name.encode("utf-8", "surrogateescape"), safe="")
                + "="
                + quote_from_bytes(value, safe="")
            )
    return _form_parameters([field.encode() for field in fields], 1000)
