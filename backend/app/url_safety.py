"""Shared SSRF / outbound URL safety checks for HTTP Request and MCP connections."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from typing import Awaitable, Callable

import httpx

from app.config import allow_private_urls, blocked_host_suffixes

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
HostResolver = Callable[[str, int], Awaitable[list[IPAddress]]]


class URLSafetyError(ValueError):
    """Raised when an outbound URL is invalid, private/internal, or cannot be resolved."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class ValidatedURL:
    url: httpx.URL
    request_url: httpx.URL
    hostname: str
    port: int
    resolved_ip: str | None
    host_header: str | None
    sni_hostname: str | None


def is_public_ip(address: IPAddress) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped.is_global
    return address.is_global


def is_internal_hostname(hostname: str) -> bool:
    """Return True for Docker service names, localhost, and private/internal suffixes."""
    normalized = hostname.strip("[]").rstrip(".").lower()
    if not normalized:
        return True
    try:
        ipaddress.ip_address(normalized)
        return False
    except ValueError:
        pass
    if normalized == "localhost" or "." not in normalized:
        return True
    return any(normalized.endswith(suffix) for suffix in blocked_host_suffixes())


async def resolve_host_addresses(host: str, port: int) -> list[IPAddress]:
    results = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: list[IPAddress] = []
    for result in results:
        address = result[4][0].split("%", 1)[0]
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            continue
        if parsed not in addresses:
            addresses.append(parsed)
    return addresses


async def validate_outbound_url(
    url: str,
    *,
    allow_private: bool | None = None,
    allow_fragment: bool = True,
    resolver: HostResolver | None = None,
    label: str = "URL",
) -> ValidatedURL:
    """Validate an outbound HTTP(S) URL and pin its resolved public IP when required."""
    try:
        target = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise URLSafetyError(f"{label} URL is invalid") from exc

    if (
        target.scheme not in {"http", "https"}
        or not target.host
        or target.username
        or target.password
        or (not allow_fragment and target.fragment)
    ):
        suffix = " or a fragment" if not allow_fragment else ""
        raise URLSafetyError(
            f"{label} URL must be HTTP(S) without embedded credentials{suffix}"
        )

    port = target.port or (443 if target.scheme == "https" else 80)
    hostname = target.host.strip("[]")
    private_allowed = allow_private_urls() if allow_private is None else allow_private

    if private_allowed:
        return ValidatedURL(
            url=target,
            request_url=target,
            hostname=hostname,
            port=port,
            resolved_ip=None,
            host_header=None,
            sni_hostname=None,
        )

    addresses: list[IPAddress]
    try:
        addresses = [ipaddress.ip_address(hostname)]
    except ValueError:
        if is_internal_hostname(hostname):
            raise URLSafetyError(
                f"{label} targets cannot use private, localhost, or Docker hostnames"
            ) from None
        resolve_fn = resolver or resolve_host_addresses
        try:
            addresses = await resolve_fn(hostname, port)
        except OSError as exc:
            raise URLSafetyError(f"{label} host could not be resolved", retryable=True) from exc

    if not addresses:
        raise URLSafetyError(f"{label} host has no usable address", retryable=True)
    if any(not is_public_ip(address) for address in addresses):
        raise URLSafetyError(f"{label} targets must resolve only to public IP addresses")

    resolved_ip = str(addresses[0])
    request_url = target.copy_with(host=resolved_ip)
    host_header = f"[{hostname}]" if ":" in hostname else hostname
    if target.port is not None:
        host_header = f"{host_header}:{target.port}"
    sni_hostname = hostname if target.scheme == "https" else None

    return ValidatedURL(
        url=target,
        request_url=request_url,
        hostname=hostname,
        port=port,
        resolved_ip=resolved_ip,
        host_header=host_header,
        sni_hostname=sni_hostname,
    )
