"""SSRF guard: tested against real sockets on loopback, not mocks of our own code."""

import asyncio
import ipaddress
from collections.abc import AsyncIterator, Iterable

import httpcore
import httpx
import pytest
from podpod.net.guard import (
    BlockedDestinationError,
    GuardedNetworkBackend,
    ResponseTooLargeError,
    check_addresses,
    is_public_address,
    make_client,
    read_limited,
)

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.8.9.10",
        "0.0.0.0",  # ruff: ignore[hardcoded-bind-all-interfaces]
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # CGNAT
        "224.0.0.1",
        "255.255.255.255",
        "192.0.2.1",  # TEST-NET
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd12:3456::1",
        "ff02::1",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",  # NAT64 of 127.0.0.1
        "2002:7f00:1::",  # 6to4 of 127.0.0.1
    ],
)
def test_non_public_addresses_are_refused(address: str) -> None:
    assert not is_public_address(ipaddress.ip_address(address))


@pytest.mark.parametrize("address", ["8.8.8.8", "93.184.216.34", "2606:4700:4700::1111", "::ffff:8.8.8.8"])
def test_public_addresses_are_allowed(address: str) -> None:
    assert is_public_address(ipaddress.ip_address(address))


def test_one_private_address_poisons_the_name() -> None:
    with pytest.raises(BlockedDestinationError):
        check_addresses("mixed.test", ["8.8.8.8", "127.0.0.1"])


def test_no_address_is_refused() -> None:
    with pytest.raises(BlockedDestinationError):
        check_addresses("empty.test", [])


async def _serve(handler_response: bytes) -> tuple[asyncio.Server, int, list[bytes]]:
    seen: list[bytes] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        seen.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(handler_response)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1], seen


@pytest.fixture
async def loopback_server() -> AsyncIterator[tuple[int, list[bytes]]]:
    server, port, seen = await _serve(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
    async with server:
        yield port, seen


async def test_guard_blocks_loopback(loopback_server: tuple[int, list[bytes]]) -> None:
    port, seen = loopback_server
    # Sanity check: the server answers to a plain client, so a refusal below is the guard's doing.
    async with httpx.AsyncClient(trust_env=False) as plain:
        assert (await plain.get(f"http://127.0.0.1:{port}/")).text == "ok"
    seen.clear()

    async with make_client() as client:
        for url in (
            f"http://127.0.0.1:{port}/",
            f"http://localhost:{port}/",
            f"http://[::ffff:127.0.0.1]:{port}/",
        ):
            with pytest.raises(BlockedDestinationError):
                await client.get(url)
    assert seen == []  # nothing reached the server


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.org/x", "gopher://example.org/"])
async def test_other_schemes_are_refused(url: str) -> None:
    async with make_client() as client:
        with pytest.raises((BlockedDestinationError, httpx.UnsupportedProtocol)):
            await client.get(url)


FAKE_PUBLIC_IP = "93.184.216.34"


class RouteToLocal(httpcore.AsyncNetworkBackend):
    """Below the guard: connections to FAKE_PUBLIC_IP actually go to a local test server."""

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


class PretendPublic(GuardedNetworkBackend):
    """`public.test` resolves to a public address, secretly routed to a local server.

    A real local server plays "the internet", so we can check what the guard does with what
    that server sends back (e.g. a redirect to loopback). The guard itself is unchanged.
    """

    def __init__(self, port: int) -> None:
        self.route = RouteToLocal(port)
        super().__init__(self.route)

    async def resolve(self, host: str, port: int) -> list[str]:
        return [FAKE_PUBLIC_IP] if host == "public.test" else await super().resolve(host, port)


async def test_redirect_to_loopback_is_refused(
    loopback_server: tuple[int, list[bytes]],
) -> None:
    target_port, target_seen = loopback_server
    redirector, port, _ = await _serve(
        f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{target_port}/admin\r\n"
        "Content-Length: 0\r\nConnection: close\r\n\r\n".encode()
    )
    async with redirector:
        backend = PretendPublic(port)
        async with make_client(backend) as client:
            with pytest.raises(BlockedDestinationError):
                await client.get("http://public.test/feed.xml")
    # The first hop was allowed and made; the redirect target was never contacted.
    assert backend.route.connected_to == [FAKE_PUBLIC_IP]
    assert target_seen == []


async def test_public_fetch_works_through_the_guard() -> None:
    server, port, seen = await _serve(
        b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello"
    )
    async with server, make_client(PretendPublic(port)) as client:
        response = await client.get("http://public.test/feed.xml")
    assert response.text == "hello"
    assert seen[0].startswith(b"GET /feed.xml") and b"host: public.test" in seen[0].lower()


async def test_read_limited() -> None:
    body = b"x" * 100
    server, port, _ = await _serve(
        b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + body
    )  # no Content-Length
    async with server, make_client(PretendPublic(port)) as client:
        async with client.stream("GET", "http://public.test/") as response:
            with pytest.raises(ResponseTooLargeError):
                await read_limited(response, 50)
        async with client.stream("GET", "http://public.test/") as response:
            assert await read_limited(response, 100) == body
