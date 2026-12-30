"""Outgoing HTTP for user-supplied URLs, with an SSRF guard.

Users type feed URLs; the server fetches them from a machine where other services listen on
loopback. Every fetch of a user-supplied URL (feeds, artwork, audio, chapters) must use
:func:`make_client`, which:

* resolves the host itself and refuses unless *every* address is globally routable
  (loopback, private, link-local, CGNAT, multicast, reserved, unique-local IPv6, and IPv6
  forms that embed one of those are all refused);
* connects to the address it checked, so DNS rebinding between check and connect can't work.
  The check happens at connect time, so it also covers every redirect;
* ignores proxy environment variables (a proxy would make the check meaningless);
* follows at most 5 redirects, with timeouts. Use :func:`read_limited` or
  :func:`iter_limited` to cap body size.

TLS still uses the original hostname for SNI and certificate checks: httpcore takes it from
the request URL, not from the address we hand back.
"""

import collections.abc
import ipaddress
import socket
import ssl

import anyio
import httpcore
import httpx

ALLOWED_SCHEMES = frozenset({"http", "https"})
MAX_REDIRECTS = 5
DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=10.0)

# IPv6 ranges that embed an IPv4 address we must check too.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedDestinationError(httpx.TransportError):
    """The URL points at an address that isn't publicly routable, or a forbidden scheme."""


class ResponseTooLargeError(Exception):
    pass


Address = ipaddress.IPv4Address | ipaddress.IPv6Address


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]
    if ip in _NAT64:
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return None


def is_public_address(ip: Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and (embedded := _embedded_ipv4(ip)) is not None:
        return is_public_address(embedded)
    return ip.is_global and not ip.is_multicast


def check_addresses(host: str, addresses: collections.abc.Iterable[str]) -> list[str]:
    """Return the addresses, or raise if there are none or any of them isn't public.

    All-or-nothing: a name that resolves to one public and one private address is refused,
    rather than hoping the connection lands on the public one.
    """
    unique = list(dict.fromkeys(addresses))
    if not unique:
        msg = f"{host}: no address"
        raise BlockedDestinationError(msg)
    for raw in unique:
        if not is_public_address(ipaddress.ip_address(raw.split("%", 1)[0])):
            msg = f"{host} resolves to a non-public address ({raw})"
            raise BlockedDestinationError(msg)
    return unique


class GuardedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolves, checks, then connects to the checked address."""

    def __init__(self, inner: httpcore.AsyncNetworkBackend | None = None) -> None:
        # httpcore exports AnyIOBackend through a try/except fallback, which type checkers see
        # as a union with a stub; the runtime object is the real backend.
        self._inner: httpcore.AsyncNetworkBackend = inner or httpcore.AnyIOBackend()  # ty: ignore[invalid-assignment]

    async def resolve(self, host: str, port: int) -> list[str]:
        infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        return [str(info[4][0]) for info in infos]

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # ruff: ignore[async-function-with-timeout]  # httpcore's interface
        local_address: str | None = None,
        socket_options: collections.abc.Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            resolved = await self.resolve(host, port)
        except OSError as exc:
            raise httpcore.ConnectError(f"{host}: {exc}") from exc
        addresses = check_addresses(host, resolved)
        last_error: Exception | None = None
        for address in addresses:
            try:
                return await self._inner.connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:
                last_error = exc
        assert last_error is not None  # ruff: ignore[assert]  # addresses is non-empty
        raise last_error

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,  # ruff: ignore[async-function-with-timeout]
        socket_options: collections.abc.Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise BlockedDestinationError("unix sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, network_backend: httpcore.AsyncNetworkBackend | None = None) -> None:
        super().__init__(retries=0)
        # httpx doesn't expose network_backend, so replace the pool it built. Covered by
        # test_guard_blocks_loopback: if httpx changes this, that test fails.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=network_backend or GuardedNetworkBackend(),
            max_connections=20,
            keepalive_expiry=30.0,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.scheme not in ALLOWED_SCHEMES:
            msg = f"scheme {request.url.scheme!r} not allowed"
            raise BlockedDestinationError(msg, request=request)
        return await super().handle_async_request(request)


def make_client(
    network_backend: httpcore.AsyncNetworkBackend | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=GuardedTransport(network_backend),
        trust_env=False,
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        timeout=DEFAULT_TIMEOUT,
        headers={"User-Agent": "podpod (+podcast player)"},
    )


async def iter_limited(response: httpx.Response, max_bytes: int) -> collections.abc.AsyncGenerator[bytes]:
    """Stream a response body, refusing anything larger than ``max_bytes``."""
    declared = response.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        msg = f"declared {declared} bytes > {max_bytes}"
        raise ResponseTooLargeError(msg)
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > max_bytes:
            msg = f"more than {max_bytes} bytes"
            raise ResponseTooLargeError(msg)
        yield chunk


async def read_limited(response: httpx.Response, max_bytes: int) -> bytes:
    """Read a streamed response body, refusing anything larger than ``max_bytes``."""
    return b"".join([chunk async for chunk in iter_limited(response, max_bytes)])
