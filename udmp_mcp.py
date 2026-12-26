#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Read-only MCP server over udmp.py: one tool per CLI command, stdio only."""

import functools
import threading
from typing import Any

import requests
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

import udmp

Row = dict[str, Any]

mcp = MCPServer("udmp-monitor")

_legacy_session = None
_login_failures = 0
_login_error = None
_legacy_lock = threading.Lock()


def read_only(func):
    """Register a tool, turning expected failures into tool errors."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        # InvalidHeader quotes the header value, which is the API key.
        except requests.exceptions.InvalidHeader:
            raise ToolError("An API key is malformed: check the UDMP_*_API_KEY values") from None
        # ConfigError is a SystemExit: uncaught, it would stop the server.
        except (udmp.ConfigError, requests.RequestException) as e:
            raise ToolError(str(e)) from e

    return mcp.tool(annotations=ToolAnnotations(read_only_hint=True))(wrapper)


def _integration(fetch, *args):
    udmp.require_api_config()
    return fetch(udmp.make_session(), *args)


def _call_legacy(fetch, *args):
    """Run fetch with one shared login, to stay under the console's login rate limit."""
    global _legacy_session, _login_failures, _login_error
    udmp.require_ui_config()
    failures_on_arrival = _login_failures
    with _legacy_lock:
        if _legacy_session is not None:
            try:
                return fetch(_legacy_session, *args)
            except requests.HTTPError as e:
                if e.response is None or e.response.status_code != 401:
                    raise
                _legacy_session = None
        # A login that failed while this call waited is its answer too.
        if _login_failures != failures_on_arrival:
            raise _login_error
        try:
            _legacy_session = udmp.make_legacy_session()
        except requests.RequestException as e:
            _login_failures += 1
            _login_error = e
            raise
        return fetch(_legacy_session, *args)


@read_only
def sites() -> list[Row]:
    """List the sites on the console."""
    return _integration(udmp.fetch_sites)


@read_only
def devices(site: str | None = None) -> list[Row]:
    """List UniFi devices (gateway, switches, access points) and their state."""
    return _integration(udmp.fetch_devices, site)


@read_only
def clients(site: str | None = None) -> list[Row]:
    """List the clients connected right now."""
    return _integration(udmp.fetch_clients, site)


@read_only
def radios(site: str | None = None) -> Row:
    """List access point radios (channel and width) with channel overlap warnings."""
    return _integration(udmp.fetch_radios, site)


@read_only
def wlans(site: str | None = None) -> list[Row]:
    """List WiFi networks: security, roaming, isolation and VLAN. No passphrases."""
    return _call_legacy(udmp.fetch_wlans, site)


@read_only
def firewall(site: str | None = None) -> list[Row]:
    """List custom firewall policies in priority order (lowest index wins)."""
    return _call_legacy(udmp.fetch_firewall, site)


@read_only
def networks(site: str | None = None) -> list[Row]:
    """List networks and VLANs: subnet, DHCP and WAN type."""
    rows = _call_legacy(udmp.fetch_networks, site)
    return [{k: v for k, v in row.items() if k != "wan_username"} for row in rows]


@read_only
def ports(site: str | None = None) -> list[Row]:
    """List configured switch ports: name, native VLAN and PoE mode."""
    return _call_legacy(udmp.fetch_ports, site)


@read_only
def known_clients(site: str | None = None, include_all: bool = False) -> list[Row]:
    """List clients the console has ever seen. Fixed-IP ones only unless include_all."""
    return _call_legacy(udmp.fetch_known_clients, site, include_all)


@read_only
def protect_status() -> Row:
    """UniFi Protect NVR, camera and chime status. No footage or snapshots."""
    udmp.require_protect_config()
    return udmp.fetch_protect_status(udmp.make_protect_session())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
