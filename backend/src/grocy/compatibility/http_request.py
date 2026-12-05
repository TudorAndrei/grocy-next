"""Run each compatibility request in PHP's HTTP SAPI with a private SQL channel."""

import asyncio
import json
import os
import secrets
import socket
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from grocy.compatibility.php_worker import (
    ControlChannel,
    StatementExecutor,
    action_fields,
    drain_stderr,
    encode_headers,
    runtime_version,
    stop_process,
)
from grocy.core.errors import GrocyError
from grocy.core.time import server_timezone


class NativeHttpTerminal(Exception):
    """PHP ended the HTTP response before another control reply was needed."""


class NativeHttpRequests:
    def __init__(self, executable: str, datapath: Path) -> None:
        self.executable = executable
        self.datapath = datapath
        self.active: set[NativeHttpRuntime] = set()

    def request(self, scope: Scope, receive: Receive, send: Send) -> "NativeHttpRuntime":
        runtime = NativeHttpRuntime(self, scope, receive, send)
        self.active.add(runtime)
        return runtime

    async def close(self) -> None:
        await asyncio.gather(*(runtime.close() for runtime in list(self.active)))


class NativeHttpRuntime:
    """One request in PHP's built-in HTTP server, with a control socket for its SQL."""

    def __init__(self, owner: NativeHttpRequests, scope: Scope, receive: Receive, send: Send):
        self.owner, self.scope, self.receive, self.send = owner, scope, receive, send
        self.executable = owner.executable
        self.php_version = ""
        self._lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._stderr: asyncio.Task[None] | None = None
        self._channel = ControlChannel("PHP HTTP worker", self._send_line, self._read)
        self._directory: TemporaryDirectory[str] | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._client: httpx.AsyncClient | None = None
        self._pump: asyncio.Task[None] | None = None
        self._closing = False
        self.sent = False
        self._control_buffer = bytearray()

    async def _upload(self, path: Path):
        with path.open("rb") as body:
            while chunk := body.read(65536):
                yield chunk

    async def _relay(self, request: httpx.Request) -> None:
        assert self._client is not None
        response = await self._client.send(request, stream=True)
        try:
            headers = [
                (name.lower(), value)
                for name, value in response.headers.raw
                if name.lower() not in {b"connection", b"transfer-encoding"}
            ]
            try:
                await self.send(
                    {
                        "type": "http.response.start",
                        "status": response.status_code,
                        "headers": headers,
                    }
                )
                self.sent = True
                async for chunk in response.aiter_raw():
                    await self.send(
                        {"type": "http.response.body", "body": chunk, "more_body": True}
                    )
                await self.send({"type": "http.response.body", "body": b"", "more_body": False})
            except OSError as error:
                raise ClientDisconnect() from error
        finally:
            await response.aclose()

    async def _start(self) -> None:
        if self._reader is not None:
            return
        self._directory = TemporaryDirectory(prefix="grocy-http-", dir="/tmp")
        root = Path(self._directory.name)
        upload = root / "body"
        with upload.open("wb") as body:
            while True:
                message = await self.receive()
                if message["type"] == "http.disconnect":
                    raise ClientDisconnect()
                body.write(message.get("body", b""))
                if not message.get("more_body", False):
                    break
        control = root / "control"
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(control))
        listener.listen(1)
        listener.setblocking(False)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        token = secrets.token_hex(32)
        address = f"127.0.0.1:{port}"
        environment = {
            key: value for key, value in os.environ.items() if key != "PHP_CLI_SERVER_WORKERS"
        }
        environment.update(
            GROCY_NATIVE_HTTP_TOKEN=token,
            GROCY_NATIVE_CONTROL=str(control),
            GROCY_NATIVE_CACHE=str(root),
            GROCY_NATIVE_DATAPATH=str(self.owner.datapath),
        )
        self._process = await asyncio.create_subprocess_exec(
            self.executable,
            "-d",
            f"date.timezone={server_timezone().key}",
            "-S",
            address,
            str(Path(__file__).with_name("request_http.php")),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env=environment,
        )
        self._stderr = asyncio.create_task(drain_stderr(self._process))
        try:
            async with asyncio.timeout(10):
                while True:
                    if self._process.returncode is not None:
                        raise RuntimeError("The PHP HTTP worker stopped during startup")
                    try:
                        _reader, writer = await asyncio.open_connection("127.0.0.1", port)
                        writer.close()
                        await writer.wait_closed()
                        break
                    except OSError:
                        await asyncio.sleep(0.02)
                self._client = httpx.AsyncClient(timeout=None, trust_env=False)
                self._client.headers.clear()
                path = self.scope.get("raw_path", self.scope["path"].encode())
                url = httpx.URL("http://" + address).copy_with(
                    raw_path=b"/"
                    + token.encode()
                    + path
                    + (b"?" + self.scope["query_string"] if self.scope["query_string"] else b"")
                )
                headers = [
                    (name, value)
                    for name, value in self.scope["headers"]
                    if name.lower()
                    not in {
                        b"content-length",
                        b"transfer-encoding",
                        b"connection",
                    }
                ]
                headers.extend(
                    [
                        (b"content-length", str(upload.stat().st_size).encode()),
                    ]
                )
                request = self._client.build_request(
                    self.scope["method"], url, headers=headers, content=self._upload(upload)
                )
                self._pump = asyncio.create_task(self._relay(request))
                accept = asyncio.create_task(asyncio.get_running_loop().sock_accept(listener))
                done, _pending = await asyncio.wait(
                    {accept, self._pump}, return_when=asyncio.FIRST_COMPLETED
                )
                if accept not in done:
                    accept.cancel()
                    with suppress(asyncio.CancelledError):
                        await accept
                    await self._pump
                    raise NativeHttpTerminal()
                channel, _address = accept.result()
                self._reader, self._writer = await asyncio.open_connection(sock=channel)
                self.php_version = runtime_version(await self._read(), "PHP HTTP worker")
        finally:
            listener.close()

    async def _read(self) -> dict[str, Any]:
        assert self._reader is not None
        while True:
            boundary = self._control_buffer.find(b"\n")
            if boundary >= 0:
                line = self._control_buffer[:boundary]
                del self._control_buffer[: boundary + 1]
                return json.loads(line)
            chunk = await self._reader.read(65536)
            if not chunk:
                await self.finish()
                raise NativeHttpTerminal()
            self._control_buffer.extend(chunk)

    async def _send_line(self, line: bytes) -> None:
        assert self._writer is not None
        self._writer.write(line)
        await self._writer.drain()

    async def _request(
        self,
        body: bytes,
        fields: dict[str, Any],
        *,
        execute: StatementExecutor | None = None,
    ) -> Any:
        async with self._lock:
            try:
                await self._start()
                return await self._channel.exchange(self._channel.message(body, fields), execute)
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TimeoutError,
                httpx.HTTPError,
            ) as error:
                if self._pump is not None and self._pump.done():
                    failure = self._pump.exception()
                    if isinstance(failure, ClientDisconnect):
                        raise failure from error
                raise GrocyError("The PHP HTTP worker is unavailable", status_code=503) from error

    async def purify(self, body: bytes) -> Any:
        return await self._request(body, {})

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
    ) -> dict[str, Any]:
        """Run an action in this request's worker, which already holds the request context."""
        return await self._request(
            body,
            action_fields(
                route=route,
                object_id=object_id,
                user_id=user_id,
                method=method,
                content_type=content_type,
                query_string=query_string,
                uri=uri,
                headers=headers,
                default_permissions=default_permissions,
                configuration=configuration,
                arguments=arguments,
            ),
            execute=execute,
        )

    async def request_context(self, **arguments: Any) -> dict[str, Any]:
        headers = arguments.pop("headers")
        execute = arguments.pop("execute")
        return await self._request(
            b"",
            {
                "operation": "context",
                **arguments,
                "headers": encode_headers(headers),
                "client": self.scope.get("client"),
            },
            execute=execute,
        )

    async def emit(self, status: int, headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        await self._request(
            body,
            {
                "operation": "http_emit",
                "status": status,
                "headers": encode_headers(
                    (name, value) for name, value in headers if name.lower() != b"content-length"
                ),
            },
        )

    async def finish(self) -> None:
        if self._pump is not None:
            await self._pump

    async def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._pump is not None and not self._pump.done():
            self._pump.cancel()
        if self._pump is not None:
            with suppress(asyncio.CancelledError, Exception):
                await self._pump
        if self._writer is not None:
            self._writer.close()
            with suppress(OSError):
                await self._writer.wait_closed()
        if self._client is not None:
            await self._client.aclose()
        process, self._process = self._process, None
        stderr, self._stderr = self._stderr, None
        await stop_process(process, stderr)
        if self._directory is not None:
            self._directory.cleanup()
        self.owner.active.discard(self)
