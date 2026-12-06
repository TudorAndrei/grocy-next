"""Stored files below the files root: names, groups, picture resizing, writes and removal.

Two rule sets exist on purpose. GROCY_FILES reproduces Grocy's FilesApiController
(PHP base64 names, the five Grocy groups, GD resizing, its error texts). APP_FILES
serves the web application (strict base64 or plain names, two more groups,
Pillow thumbnails, error codes). The HTTP adapters live in api/compatibility/files.py
and api/v2/files.py.
"""

import base64
import binascii
import math
import mimetypes
import os
import re
import tempfile
from collections.abc import AsyncIterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from grocy.compatibility.php import php_error
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, NotFoundError
from grocy.domains.files.gd import picture_bytes

FILE_GROUPS = frozenset(
    {"equipmentmanuals", "recipepictures", "productpictures", "userfiles", "userpictures"}
)
NUTRITION_GROUP = "nutrition"
_FILE_NAME = re.compile(r"^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$")
_NUMERIC = re.compile(
    r"[ \t\n\r\v\f]*[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[ \t\n\r\v\f]*"
)
_CHUNK = 1048576


@dataclass(frozen=True)
class FileRules:
    groups: frozenset[str]
    grocy: bool
    error_code: str | None


GROCY_FILES = FileRules(FILE_GROUPS, grocy=True, error_code=None)
APP_FILES = FileRules(
    FILE_GROUPS | {"equipment", NUTRITION_GROUP}, grocy=False, error_code="invalid_path"
)


@dataclass(frozen=True)
class StoredFile:
    path: Path
    name: str
    media_type: str


def _php_base64(value: str) -> bytes:
    """PHP base64_decode without strict mode: skip foreign characters, pad the tail."""
    data = re.sub(r"[^A-Za-z0-9+/]", "", value)
    if len(data) % 4 == 1:
        data = data[:-1]
    return base64.b64decode(data + "=" * (-len(data) % 4))


def _stem(name: str) -> tuple[str, str]:
    stem, dot, extension = name.rpartition(".")
    return (stem, extension) if dot else (name, "")


def _dimension(value: str | int | None) -> tuple[str, int] | None:
    if isinstance(value, int):
        return str(value), value
    if value in (None, "", "0") or _NUMERIC.fullmatch(value) is None:
        return None
    number = float(value)
    return value, int(number) if math.isfinite(number) else 0


def _name(rules: FileRules, file_name: str) -> str:
    if rules.grocy:
        try:
            name = _php_base64(file_name).decode()
        except UnicodeDecodeError as error:
            raise GrocyError("Invalid filename", code=None) from error
        if _FILE_NAME.match(name) is None:
            raise GrocyError("Invalid filename", code=None)
        return name
    with suppress(binascii.Error, UnicodeDecodeError, ValueError):
        return base64.b64decode(file_name + "=" * (-len(file_name) % 4), validate=True).decode()
    return file_name


def _require_group(rules: FileRules, group: str) -> None:
    if group not in rules.groups:
        raise GrocyError("Invalid file group", code=None)


def _file_path(rules: FileRules, group: str, name: str) -> tuple[Path, str]:
    if name in {"", ".", ".."} or any(
        character in name for character in ("/", "\\", "\x00", "\r", "\n")
    ):
        raise GrocyError("Invalid filename", code=rules.error_code)
    root = get_settings().active_files_root()
    path = (root / group / name).resolve()
    if not path.is_relative_to(root):
        raise GrocyError("Invalid file path", code=rules.error_code)
    return path, name


def group_directory(group: str) -> Path:
    return get_settings().active_files_root() / group


def resolve(rules: FileRules, group: str, file_name: str) -> tuple[Path, str]:
    """The path of an API file name (base64 of the stored name)."""
    _require_group(rules, group)
    return _file_path(rules, group, _name(rules, file_name))


def resolve_named(rules: FileRules, group: str, file_name: str) -> tuple[Path, str]:
    """The path of a page file name `<base64 stored name>_<base64 shown name>`."""
    _require_group(rules, group)
    parts = file_name.split("_")
    if len(parts) < 2:
        raise php_error("Invalid filename")
    name = _name(rules, parts[1])
    if any(character in name for character in ("\x00", "\r", "\n")):
        raise GrocyError("Invalid filename", code=None)
    try:
        internal = _php_base64(parts[0]).decode()
    except UnicodeDecodeError as error:
        raise GrocyError("Invalid filename", code=None) from error
    path, _ = _file_path(rules, group, internal)
    return path, name


async def read(
    rules: FileRules,
    group: str,
    file_name: str,
    *,
    width: str | int | None = None,
    height: str | int | None = None,
    picture: bool = False,
    named: bool = False,
) -> StoredFile:
    path, name = (resolve_named if named else resolve)(rules, group, file_name)
    if not path.is_file():
        raise NotFoundError("File not found")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if picture:
        path, media_type = await run_in_threadpool(
            _picture, path, _dimension(height), _dimension(width), rules.grocy
        )
    return StoredFile(path, name, media_type)


def _picture(
    path: Path,
    height: tuple[str, int] | None,
    width: tuple[str, int] | None,
    grocy: bool,
) -> tuple[Path, str]:
    from PIL import Image, UnidentifiedImageError

    stem, extension = _stem(path.name)
    cached = path.with_name(
        f"{stem}__downscaledto{height[0] if height else 'auto'}"
        f"x{width[0] if width else 'auto'}.{extension}"
    )
    try:
        if not cached.is_file():
            if grocy and (
                (height is not None and width is None)
                or any(value is not None and value[1] <= 0 for value in (width, height))
            ):
                raise php_error(
                    "imagecreatetruecolor(): Argument #1 ($width) must be greater than 0"
                )
            if any(value is not None and not 0 < value[1] <= 4096 for value in (width, height)):
                raise GrocyError("Invalid image dimensions")
            with Image.open(path) as image:
                if image.width * image.height > 25_000_000:
                    raise GrocyError("Image exceeds the pixel limit", status_code=413)
                image_format = image.format or "PNG"
                rendered = (
                    picture_bytes(
                        path,
                        image_format,
                        image.getexif().get(274, 1),
                        width[0] if width else None,
                        height[0] if height else None,
                    )
                    if grocy
                    else None
                )
                image.thumbnail(
                    (width[1] if width else image.width, height[1] if height else image.height)
                )
                descriptor, temporary = tempfile.mkstemp(dir=path.parent)
                try:
                    with os.fdopen(descriptor, "wb") as stream:
                        if rendered is None:
                            image.save(stream, image_format)
                        else:
                            stream.write(rendered)
                    os.replace(temporary, cached)
                finally:
                    Path(temporary).unlink(missing_ok=True)
        with Image.open(cached) as image:
            media_type = Image.MIME.get(image.format or "", "application/octet-stream")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        message = "Unsupported file type" if grocy else "File is not a valid image"
        raise GrocyError(message, code=None) from error
    return cached, media_type


async def write(rules: FileRules, group: str, file_name: str, chunks: AsyncIterable[bytes]) -> None:
    """Create a new file; an existing name is an error, like Grocy's fopen(..., "x")."""
    path, name = resolve(rules, group, file_name)
    if path.exists():
        raise GrocyError(f"Error while creating file {name}", code=None)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    size = 0
    pending = bytearray()
    try:
        with os.fdopen(descriptor, "wb") as stream:
            async for chunk in chunks:
                size += len(chunk)
                if size > get_settings().max_upload_bytes:
                    raise GrocyError("File exceeds the upload limit", status_code=413)
                if not rules.grocy:
                    await run_in_threadpool(stream.write, chunk)
                    continue
                pending.extend(chunk)
                while len(pending) >= _CHUNK:
                    await run_in_threadpool(stream.write, pending[:_CHUNK])
                    del pending[:_CHUNK]
            # Grocy writes each 1 MiB read only when PHP treats it as true: a last "0" is lost.
            if rules.grocy and pending and pending != b"0":
                await run_in_threadpool(stream.write, pending)
        try:
            await run_in_threadpool(os.link, temporary, path)
        except FileExistsError as error:
            raise GrocyError(f"Error while creating file {name}", code=None) from error
    finally:
        Path(temporary).unlink(missing_ok=True)


async def remove(rules: FileRules, group: str, file_name: str) -> None:
    path, _ = resolve(rules, group, file_name)
    await run_in_threadpool(_remove, path)


def _remove(path: Path) -> None:
    from PIL import Image, UnidentifiedImageError

    if not path.is_file():
        return
    try:
        with Image.open(path):
            image = True
    except Image.DecompressionBombError:
        image = True
    except (UnidentifiedImageError, OSError):
        image = False
    if image:
        prefix = _stem(path.name)[0] + "__downscaledto"
        for entry in path.parent.iterdir():
            if entry.name.startswith(prefix) and entry.is_file():
                entry.unlink(missing_ok=True)
    path.unlink(missing_ok=True)
