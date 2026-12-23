"""An httpx transport that refuses to connect to addresses outside fetches
should never reach.

Used wherever the backend fetches a URL someone else chose (a bookmark's
favicon, a page the AI assistant asked to read). The address rule is
enforced where the socket is opened, against the exact IP connected to, so
a hostname can't pass an earlier check and then resolve somewhere else (DNS
rebinding), and every redirect hop made through the same client goes
through it too.

Two strengths:

- default: loopback, link-local (which covers the 169.254.169.254-style
  cloud metadata endpoint), multicast, reserved and unspecified addresses
  are refused. LAN addresses stay reachable, for features whose whole point
  is a LAN device (a bookmark to a NAS or router).
- `allow_private=False`: only globally routable addresses are allowed, so
  RFC 1918, CGNAT, IPv6 ULA and the like are refused as well. For fetches
  that are only ever meant to reach the public internet.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx


def is_blocked_ip(address: str, *, allow_private: bool = True) -> bool:
    """Whether a connection to `address` must be refused."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop an IPv6 zone id
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return True
    return not allow_private and not ip.is_global


def resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def is_blocked_address(host: str, *, allow_private: bool = True) -> bool:
    """Whether `host` currently resolves to any address `is_blocked_ip` refuses.

    A host that doesn't resolve at all is not a block in itself: the fetch
    fails with its own connection error.
    """
    try:
        addresses = resolve(host, 0)
    except OSError:
        return False
    return any(is_blocked_ip(a, allow_private=allow_private) for a in addresses)


async def is_allowed_url(url: str, *, allow_private: bool = True) -> bool:
    """A cheap up-front check of a URL (or one redirect hop): http(s), has a
    host, and that host doesn't resolve to a refused address right now.

    It lets callers report a refused URL clearly (follow redirects by hand
    and run it on every hop). `guarded_transport` is still what protects the
    request, since DNS can change between this check and the connect.
    """
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    return not await asyncio.to_thread(is_blocked_address, parsed.hostname, allow_private=allow_private)


class GuardedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolves each host itself and connects only to an address it checked.

    httpx would otherwise resolve the hostname again at connect time, after
    any up-front check. TLS still verifies against the URL's hostname: httpcore
    passes that, not the address, as the server name.
    """

    def __init__(self, *, allow_private: bool = True) -> None:
        self._inner = httpcore.AnyIOBackend()
        self._allow_private = allow_private

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            addresses = await asyncio.to_thread(resolve, host, port)
        except OSError as exc:
            raise httpcore.ConnectError(f"Could not resolve {host}") from exc
        if not addresses or any(is_blocked_ip(a, allow_private=self._allow_private) for a in addresses):
            raise httpcore.ConnectError(f"{host} is not an allowed address")
        return await self._inner.connect_tcp(
            addresses[0], port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )

    async def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Iterable[Any] | None = None
    ) -> httpcore.AsyncNetworkStream:
        raise httpcore.ConnectError("Unix sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def guarded_transport(*, allow_private: bool = True) -> httpx.AsyncHTTPTransport:
    """A transport whose connections all go through `GuardedNetworkBackend`.

    Passing it explicitly to an `httpx.AsyncClient` also means no environment
    proxy can route around the guard.
    """
    transport = httpx.AsyncHTTPTransport()
    # httpx has no public hook for the network backend; swap in a pool that
    # uses the guarded one (same defaults as the pool httpx builds).
    transport._pool = httpcore.AsyncConnectionPool(  # noqa: SLF001
        ssl_context=httpx.create_ssl_context(),
        network_backend=GuardedNetworkBackend(allow_private=allow_private),
    )
    return transport
