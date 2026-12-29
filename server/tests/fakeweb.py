"""A tiny local HTTP server that plays "the internet" behind the real SSRF guard.

Hosts ending in ``.test`` resolve to a public-looking address, and connections to that
address are routed to this server. Everything above the socket (the guard's checks, httpx,
redirects, conditional GET) runs for real.
"""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Self

import httpcore
from podpod.net.guard import GuardedNetworkBackend

FAKE_PUBLIC_IP = "93.184.216.34"


@dataclass
class Route:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)


class FakeWeb:
    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], Route] = {}
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        self.server: asyncio.Server | None = None
        self.port = 0

    def add(self, url: str, body: bytes | str = b"", status: int = 200, **headers: str) -> None:
        host, _, path = url.removeprefix("https://").removeprefix("http://").partition("/")
        data = body.encode() if isinstance(body, str) else body
        self.routes[host, "/" + path] = Route(
            status, data, {k.replace("_", "-"): v for k, v in headers.items()}
        )

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        _, path, _ = head[0].split(" ", 2)
        headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in head[1:] if line)}
        host = headers.get("host", "")
        self.requests.append((host, path, headers))
        route = self.routes.get((host, path), Route(404, b"not found"))
        if route.headers.get("etag") and headers.get("if-none-match") == route.headers["etag"]:
            route = Route(304, b"", {"etag": route.headers["etag"]})
        lines = [f"HTTP/1.1 {route.status} X", f"Content-Length: {len(route.body)}", "Connection: close"]
        lines += [f"{k}: {v}" for k, v in route.headers.items()]
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode() + route.body)
        await writer.drain()
        writer.close()

    async def __aenter__(self) -> Self:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self.server is not None
        self.server.close()
        await self.server.wait_closed()

    def backend(self) -> FakeWebBackend:
        return FakeWebBackend(self.port)


class _Route(httpcore.AsyncNetworkBackend):
    def __init__(self, port: int) -> None:
        self.port = port
        self.connected_to: list[str] = []
        self.real: httpcore.AsyncNetworkBackend = httpcore.AnyIOBackend()  # ty: ignore[invalid-assignment]

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # ruff: ignore[async-function-with-timeout]
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        self.connected_to.append(host)
        if host == FAKE_PUBLIC_IP:
            host, port = "127.0.0.1", self.port
        return await self.real.connect_tcp(host, port, timeout, local_address, socket_options)


class FakeWebBackend(GuardedNetworkBackend):
    def __init__(self, port: int) -> None:
        self.route = _Route(port)
        super().__init__(self.route)

    async def resolve(self, host: str, port: int) -> list[str]:
        return [FAKE_PUBLIC_IP] if host.endswith(".test") else await super().resolve(host, port)
