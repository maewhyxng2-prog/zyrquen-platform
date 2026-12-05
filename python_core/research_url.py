"""SSRF-safe URL validation for research / webhook tools."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse


def validate_research_url(url: str, *, resolve_dns: bool = True) -> dict[str, Any]:
    raw = str(url or "").strip()
    if not raw:
        return {"valid": False, "reason": "missing_url", "host": "", "scheme": ""}
    try:
        p = urlparse(raw)
        host = (p.hostname or "").lower()
        scheme = (p.scheme or "").lower()
    except ValueError:
        return {"valid": False, "reason": "malformed_url", "host": "", "scheme": ""}
    base = {"host": host, "scheme": scheme}
    if scheme not in ("http", "https"):
        return {**base, "valid": False, "reason": "scheme_not_allowed"}
    if not host or p.username or p.password:
        return {**base, "valid": False, "reason": "host_missing_or_credentials_in_url"}
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return {**base, "valid": False, "reason": "private_host_blocked"}
    addrs: list[str] = []
    try:
        ipaddress.ip_address(host)
        addrs = [host]
    except ValueError:
        if resolve_dns:
            try:
                addrs = sorted({ai[4][0] for ai in socket.getaddrinfo(host, None)})
            except socket.gaierror:
                return {**base, "valid": False, "reason": "dns_resolution_failed"}
    for a in addrs:
        ip = ipaddress.ip_address(a)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return {**base, "valid": False, "reason": "private_address_blocked", "address": a}
    return {**base, "valid": True, "reason": "ok"}
