import json

import pytest
from mcp import Client
from test_udmp import fake_session

import udmp
import udmp_mcp

TOOLS = {
    "sites",
    "devices",
    "clients",
    "radios",
    "wlans",
    "firewall",
    "networks",
    "ports",
    "known_clients",
    "protect_status",
}

ROUTES = {
    "/integration/v1/sites": {"data": [{"id": "s1", "name": "Home"}]},
    "/sites/s1/devices": {"data": [{"id": "d1", "name": "AP", "interfaces": ["radios"]}]},
    "/sites/s1/devices/d1": {
        "interfaces": {"radios": [{"frequencyGHz": 5, "channel": 36, "channelWidthMHz": 80}]}
    },
    "/sites/s1/clients": {"data": [{"name": "laptop"}]},
    "/self/sites": {"data": [{"name": "default", "desc": "Home"}]},
    "/rest/wlanconf": {"data": [{"name": "Wifi", "x_passphrase": "wifi-secret"}]},
    "/rest/networkconf": {"data": [{"_id": "n1", "name": "WAN", "wan_username": "isp-user"}]},
    "/firewall-policies": [{"name": "Block", "action": "BLOCK", "index": 1}],
    "/rest/firewallgroup": {"data": []},
    "/stat/device": {"data": [{"name": "Switch", "port_overrides": [{"port_idx": 1}]}]},
    "/rest/user": {"data": [{"name": "Phone", "mac": "bb"}]},
    "/meta/info": {"applicationVersion": "7.1.87"},
    "/nvrs": {"name": "NVR"},
    "/cameras": [{"name": "Doorbell"}],
    "/chimes": [],
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def console(monkeypatch):
    for var, value in {
        "UDMP_HOST": "udmp.test",
        "UDMP_API_KEY": "test-key",
        "UDMP_UI_USERNAME": "viewer",
        "UDMP_UI_PASSWORD": "ui-secret",
        "UDMP_PROTECT_HOST": "protect.test",
        "UDMP_PROTECT_API_KEY": "protect-key",
    }.items():
        monkeypatch.setenv(var, value)
    for maker in ("make_session", "make_legacy_session", "make_protect_session"):
        monkeypatch.setattr(udmp, maker, lambda: fake_session(ROUTES))


async def call(tool, **arguments):
    async with Client(udmp_mcp.mcp) as client:
        return await client.call_tool(tool, arguments)


def payload(result):
    assert not result.is_error, result.content
    data = result.structured_content
    return data["result"] if set(data) == {"result"} else data


@pytest.mark.anyio
async def test_tools_are_listed_and_read_only():
    async with Client(udmp_mcp.mcp) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    assert all(t.annotations.read_only_hint for t in tools)


@pytest.mark.anyio
@pytest.mark.parametrize("tool", sorted(TOOLS - {"networks"}))
async def test_tool_returns_what_the_cli_prints(tool):
    expected = getattr(udmp, f"fetch_{tool}")(fake_session(ROUTES))
    assert payload(await call(tool)) == expected


@pytest.mark.anyio
async def test_known_clients_include_all():
    assert payload(await call("known_clients", include_all=True))[0]["name"] == "Phone"


@pytest.mark.anyio
async def test_networks_omits_wan_username():
    rows = payload(await call("networks"))
    assert rows[0]["name"] == "WAN"
    assert "wan_username" not in rows[0]
    assert "isp-user" not in json.dumps(rows)


@pytest.mark.anyio
async def test_wlans_leaves_out_the_passphrase():
    result = await call("wlans")
    assert "wifi-secret" not in result.model_dump_json()
