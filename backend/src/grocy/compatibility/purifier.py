"""Run the pinned PHP request, field, and database logic."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from grocy.compatibility.php_worker import (
    ControlChannel,
    StatementExecutor,
    action_fields,
    drain_stderr,
    runtime_version,
    stop_process,
)
from grocy.core.errors import GrocyError
from grocy.core.time import server_timezone


class InputPurifier:
    """One PHP CLI worker on stdin and stdout, restarted after any failure."""

    def __init__(
        self,
        executable: str,
        *,
        user_id: int | None = 1,
        datapath: Path | None = None,
    ) -> None:
        self.executable = executable
        self.user_id = user_id
        self.datapath = datapath
        self.php_version = ""
        self._lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._stderr: asyncio.Task[None] | None = None
        self._cache: TemporaryDirectory[str] | None = None
        self._channel = ControlChannel("PHP purifier", self._send_line, self._read_message)

    async def start(self) -> None:
        async with self._lock:
            await self._start()

    async def _start(self) -> None:
        if self._process is not None and self._process.returncode is None:
            return
        await self._stop()
        if self._cache is None:
            self._cache = TemporaryDirectory(prefix="grocy-purifier-")
        try:
            self._process = await asyncio.create_subprocess_exec(
                self.executable,
                "-d",
                "display_errors=stderr",
                "-d",
                "log_errors=0",
                "-d",
                f"date.timezone={server_timezone().key}",
                str(Path(__file__).with_suffix(".php")),
                self._cache.name,
                str(self.user_id) if self.user_id is not None else "-",
                str(self.datapath or self._cache.name),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            self._stderr = asyncio.create_task(drain_stderr(self._process))
            async with asyncio.timeout(10):
                if self._process.stdout is None:
                    raise RuntimeError("The PHP purifier has no output pipe")
                hello = json.loads(await self._process.stdout.readline())
            self.php_version = runtime_version(hello, "PHP purifier")
        except BaseException:
            await self._stop()
            raise

    def _pipes(self) -> tuple[asyncio.StreamWriter, asyncio.StreamReader]:
        process = self._process
        if process is None or process.stdin is None or process.stdout is None:
            raise RuntimeError("The PHP purifier is not running")
        return process.stdin, process.stdout

    async def _send_line(self, line: bytes) -> None:
        stdin, _stdout = self._pipes()
        stdin.write(line)
        await stdin.drain()

    async def _read_message(self) -> Any:
        _stdin, stdout = self._pipes()
        data = bytearray()
        while not data.endswith(b"\n"):
            chunk = await stdout.read(65536)
            if not chunk:
                raise RuntimeError("The PHP purifier stopped before it sent a response")
            data.extend(chunk)
        return json.loads(data)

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
        # Grocy's current user is a PHP constant. Each action owns its request context.
        worker = (
            self
            if self.user_id is None
            else InputPurifier(self.executable, user_id=user_id, datapath=datapath)
        )
        try:
            return await worker._request(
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
        finally:
            if worker is not self:
                await worker.close()

    async def _request(
        self,
        body: bytes,
        fields: dict[str, Any],
        *,
        execute: StatementExecutor | None = None,
    ) -> Any:
        async with self._lock:
            message = self._channel.message(body, fields)
            try:
                await self._start()
                return await self._channel.exchange(message, execute)
            except asyncio.CancelledError:
                await self._stop()
                raise
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                await self._stop()
                raise GrocyError("Input purifier is unavailable", status_code=503) from error
            except BaseException:
                await self._stop()
                raise

    async def _stop(self) -> None:
        process, self._process = self._process, None
        stderr, self._stderr = self._stderr, None
        await stop_process(process, stderr)

    async def close(self) -> None:
        async with self._lock:
            await self._stop()
            if self._cache is not None:
                self._cache.cleanup()
                self._cache = None
