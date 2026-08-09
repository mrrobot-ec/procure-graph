"""Streaming ASGI SSE client for tests.

httpx's ASGITransport collects the whole response body before returning, so it
can never read an unbounded SSE stream. This minimal client speaks raw ASGI to
the same in-process app and parses Server-Sent Events as they are sent,
including a clean http.disconnect on exit so the endpoint's cleanup runs.
"""

import asyncio
from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass
from typing import Any

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
AsgiApp = Callable[
    [Scope, Callable[[], Awaitable[Message]], Callable[[Message], Awaitable[None]]],
    Awaitable[None],
]


@dataclass(frozen=True)
class SseFrame:
    """One parsed SSE frame: its id field (if any) and joined data lines."""

    event_id: str | None
    data: str


class SseAsgiClient:
    """One live GET stream against an ASGI app; frames parse incrementally."""

    def __init__(self, app: AsgiApp, path: str, headers: dict[str, str] | None = None) -> None:
        self._app = app
        self._path = path
        self._headers = dict(headers or {})
        self._incoming: asyncio.Queue[Message] = asyncio.Queue()
        self._chunks: asyncio.Queue[bytes] = asyncio.Queue()
        self._started = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._buffer = ""
        self.status: int | None = None

    async def __aenter__(self) -> "SseAsgiClient":
        raw_headers = [
            (key.lower().encode(), value.encode()) for key, value in self._headers.items()
        ]
        raw_headers.append((b"accept", b"text/event-stream"))
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": self._path,
            "raw_path": self._path.encode(),
            "query_string": b"",
            "headers": raw_headers,
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "root_path": "",
        }
        self._incoming.put_nowait({"type": "http.request", "body": b"", "more_body": False})
        self._task = asyncio.create_task(self._app(scope, self._receive, self._send))
        await asyncio.wait_for(self._started.wait(), timeout=10)
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        self._incoming.put_nowait({"type": "http.disconnect"})
        assert self._task is not None
        try:
            await asyncio.wait_for(self._task, timeout=10)
        except TimeoutError:
            self._task.cancel()

    async def next_frame(self, timeout: float = 10.0) -> SseFrame:
        """Return the next SSE frame carrying data; heartbeat comments are skipped."""
        while True:
            frame = self._pop_frame()
            if frame is None:
                chunk = await asyncio.wait_for(self._chunks.get(), timeout=timeout)
                self._buffer += chunk.decode("utf-8").replace("\r\n", "\n")
                continue
            if frame.data:
                return frame

    async def expect_quiet(self, quiet_seconds: float = 0.5) -> None:
        """Assert no further data frame arrives within the window."""
        try:
            frame = await self.next_frame(timeout=quiet_seconds)
        except TimeoutError:
            return
        raise AssertionError(f"expected a quiet stream, received {frame}")

    async def _receive(self) -> Message:
        return await self._incoming.get()

    async def _send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.status = int(message["status"])
            self._started.set()
        elif message["type"] == "http.response.body":
            body = message.get("body", b"")
            if body:
                self._chunks.put_nowait(bytes(body))

    def _pop_frame(self) -> SseFrame | None:
        boundary = self._buffer.find("\n\n")
        if boundary < 0:
            return None
        raw, self._buffer = self._buffer[:boundary], self._buffer[boundary + 2 :]
        event_id: str | None = None
        data_lines: list[str] = []
        for line in raw.split("\n"):
            if line.startswith("id:"):
                event_id = line[3:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        return SseFrame(event_id=event_id, data="\n".join(data_lines))
