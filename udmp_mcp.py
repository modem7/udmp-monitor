#!/usr/bin/env python3
"""Read-only MCP server over udmp.py: one tool per CLI command, stdio only."""

from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

import udmp

Row = dict[str, Any]

mcp = MCPServer("udmp-monitor")
read_only = mcp.tool(annotations=ToolAnnotations(read_only_hint=True))


def _integration(fetch, *args):
    udmp.require_api_config()
    return fetch(udmp.make_session(), *args)


def _legacy(fetch, *args):
    udmp.require_ui_config()
    return fetch(udmp.make_legacy_session(), *args)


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
    return _legacy(udmp.fetch_wlans, site)


@read_only
def firewall(site: str | None = None) -> list[Row]:
    """List custom firewall policies in priority order (lowest index wins)."""
    return _legacy(udmp.fetch_firewall, site)


@read_only
def networks(site: str | None = None) -> list[Row]:
    """List networks and VLANs: subnet, DHCP and WAN type."""
    rows = _legacy(udmp.fetch_networks, site)
    return [{k: v for k, v in row.items() if k != "wan_username"} for row in rows]


@read_only
def ports(site: str | None = None) -> list[Row]:
    """List configured switch ports: name, native VLAN and PoE mode."""
    return _legacy(udmp.fetch_ports, site)


@read_only
def known_clients(site: str | None = None, include_all: bool = False) -> list[Row]:
    """List clients the console has ever seen. Fixed-IP ones only unless include_all."""
    return _legacy(udmp.fetch_known_clients, site, include_all)


@read_only
def protect_status() -> Row:
    """UniFi Protect NVR, camera and chime status. No footage or snapshots."""
    udmp.require_protect_config()
    return udmp.fetch_protect_status(udmp.make_protect_session())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
