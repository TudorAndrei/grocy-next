"""The JSON-line control protocol that the PHP workers in this package speak."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable, Iterable
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol

# The vendored HTMLPurifier release. The PHP worker reports it in its startup message.
HTML_PURIFIER_VERSION = "4.18.0"

StatementExecutor = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class NativeWorker(Protocol):
    """A PHP worker that filters request bodies and runs Grocy's controller actions."""

    async def purify(self, body: bytes) -> Any: ...

    async def native_action(
        self,
        *,
        route: str,
        object_id: str,
        user_id: int,
        method: str,
        body: bytes,
        content_type: str | None,
        query_string: bytes,
        uri: str,
        headers: list[tuple[bytes, bytes]],
        default_permissions: list[str],
        datapath: Path,
        configuration: dict[str, Any],
        execute: StatementExecutor,
        arguments: dict[str, str] | None = None,
    ) -> dict[str, Any]: ...


def encode_headers(headers: Iterable[tuple[bytes, bytes]]) -> list[list[str]]:
    return [
        [base64.b64encode(name).decode(), base64.b64encode(value).decode()]
        for name, value in headers
    ]


def action_fields(
    *,
    route: str,
    object_id: str,
    user_id: int,
    method: str,
    content_type: str | None,
    query_string: bytes,
    uri: str,
    headers: list[tuple[bytes, bytes]],
    default_permissions: list[str],
    configuration: dict[str, Any],
    arguments: dict[str, str] | None,
) -> dict[str, Any]:
    """The control message fields of one Grocy controller action."""
    return {
        "operation": "action",
        "route": route,
        "object_id": object_id,
        "user_id": user_id,
        "method": method,
        "content_type": content_type,
        "query_string": base64.b64encode(query_string).decode("ascii"),
        "uri": uri,
        "headers": encode_headers(headers),
        "default_permissions": default_permissions,
        "configuration": configuration,
        "arguments": arguments or {},
    }


def runtime_version(hello: Any, worker: str) -> str:
    """Check the startup message of a worker and return its PHP version."""
    if not isinstance(hello, dict):
        raise RuntimeError(f"The {worker} sent an invalid startup message")
    if not hello.get("ready") or hello.get("version") != HTML_PURIFIER_VERSION:
        raise RuntimeError(hello.get("error", f"The {worker} version is incorrect"))
    if not isinstance(hello.get("php_version"), str):
        raise RuntimeError(f"The {worker} did not report its runtime version")
    return hello["php_version"]


def _line(value: dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode() + b"\n"


class ControlChannel:
    """Numbered requests to one worker. The worker can ask for SQL before it replies."""

    def __init__(
        self,
        worker: str,
        send_line: Callable[[bytes], Awaitable[None]],
        read_message: Callable[[], Awaitable[Any]],
    ) -> None:
        self.worker = worker
        self._send_line = send_line
        self._read_message = read_message
        self._sequence = 0

    def message(self, body: bytes, fields: dict[str, Any]) -> bytes:
        """Number the next request and encode it."""
        self._sequence += 1
        return _line(
            {"id": self._sequence, "json": base64.b64encode(body).decode("ascii"), **fields}
        )

    async def exchange(self, message: bytes, execute: StatementExecutor | None) -> Any:
        """Send one request, run the SQL that the worker asks for, and return its body."""
        await self._send_line(message)
        while True:
            response = await self._read_message()
            if (
                not isinstance(response, dict)
                or response.get("id") != self._sequence
                or response.get("ok") is not True
            ):
                raise RuntimeError(f"The {self.worker} could not process this request")
            if "query" not in response:
                return response["body"]
            if execute is None:
                raise RuntimeError(f"The {self.worker} requested an unexpected SQL query")
            result = await execute(response["query"])
            await self._send_line(_line({"id": self._sequence, "resume": result}))


async def drain_stderr(process: asyncio.subprocess.Process) -> None:
    if process.stderr is not None:
        while await process.stderr.read(8192):
            pass


async def stop_process(
    process: asyncio.subprocess.Process | None, stderr: asyncio.Task[None] | None
) -> None:
    """Terminate a worker, kill it after two seconds, and stop reading its errors."""
    if process is not None and process.returncode is None:
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=2)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if stderr is not None:
        stderr.cancel()
        with suppress(asyncio.CancelledError, OSError):
            await stderr
