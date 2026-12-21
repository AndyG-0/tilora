"""Outbound-request guard for URLs a user supplies (RSS feeds, bookmark icons).

Such a URL is free to point anywhere, including a LAN IP (Tilora already
trusts users to point other integrations - Pi-hole, Jellyfin, HDHomeRun,
a NAS bookmark - straight at LAN devices), but loopback, link-local (which
covers the 169.254.169.254-style cloud metadata endpoint), multicast,
reserved and unspecified addresses are never a legitimate target.

Two layers enforce that:

- `is_allowed_url` is a cheap up-front check (scheme, and what the hostname
  resolves to right now). Callers run it on the first URL and on every
  redirect hop, so they must fetch with `follow_redirects=False`.
- `guarded_transport` checks the exact address a socket is opened to, so a
  hostname can't pass the up-front check and then resolve somewhere else
  (DNS rebinding). It is the layer that actually protects the request.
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


def is_blocked_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop an IPv6 zone id
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified


def is_blocked_address(host: str) -> bool:
    """True if `host` resolves to any address `is_blocked_ip` refuses."""
    try:
        addrs = {str(info[4][0]) for info in socket.getaddrinfo(host, None)}
    except OSError:
        # Can't resolve it at all - not a block in itself (the fetch will
        # just fail with its own connection error), only a resolvable
        # loopback/link-local/etc target is a confirmed block.
        return False
    return any(is_blocked_ip(addr) for addr in addrs)


async def is_allowed_url(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    return not await asyncio.to_thread(is_blocked_address, parsed.hostname)


def _resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class _GuardedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolves each host itself and connects only to an address it checked.

    httpx would otherwise resolve the hostname again at connect time, after
    any up-front check. TLS still verifies against the URL's hostname: httpcore
    passes that, not the address, as the server name.
    """

    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            addresses = await asyncio.to_thread(_resolve, host, port)
        except OSError as exc:
            raise httpcore.ConnectError(f"Could not resolve {host}") from exc
        if not addresses or any(is_blocked_ip(address) for address in addresses):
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


def guarded_transport() -> httpx.AsyncHTTPTransport:
    """A transport that refuses to connect to a blocked address.

    Passing an explicit transport to `httpx.AsyncClient` also means no
    environment proxy can route around the guard.
    """
    transport = httpx.AsyncHTTPTransport()
    # httpx has no public hook for the network backend; swap in a pool that
    # uses the guarded one (same defaults as the pool httpx builds).
    transport._pool = httpcore.AsyncConnectionPool(  # noqa: SLF001
        ssl_context=httpx.create_ssl_context(), network_backend=_GuardedNetworkBackend()
    )
    return transport
