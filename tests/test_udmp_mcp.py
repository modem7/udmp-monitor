# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json
import time
from unittest.mock import MagicMock

import anyio
import pytest
import requests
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
    monkeypatch.setattr(udmp_mcp, "_legacy_session", None, raising=False)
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


def http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} Client Error", response=response)


def failing_session(error):
    session = MagicMock()
    session.get.side_effect = error
    return session


def count_logins(monkeypatch, make):
    logins = []

    def login():
        logins.append(1)
        return make()

    monkeypatch.setattr(udmp, "make_legacy_session", login)
    return logins


def error_text(result):
    assert result.is_error
    return result.content[0].text


@pytest.mark.anyio
async def test_missing_ui_config_is_tool_error(monkeypatch):
    monkeypatch.delenv("UDMP_UI_USERNAME")
    monkeypatch.delenv("UDMP_UI_PASSWORD")
    async with Client(udmp_mcp.mcp) as client:
        assert "UDMP_UI_USERNAME" in error_text(await client.call_tool("wlans", {}))
        assert payload(await client.call_tool("sites", {}))[0]["name"] == "Home"


@pytest.mark.anyio
async def test_unknown_site_is_tool_error():
    assert "Site 'nope' not found" in error_text(await call("devices", site="nope"))


@pytest.mark.anyio
async def test_timeout_is_tool_error(monkeypatch):
    session = failing_session(requests.Timeout("timed out"))
    monkeypatch.setattr(udmp, "make_session", lambda: session)
    assert "timed out" in error_text(await call("sites"))


@pytest.mark.anyio
async def test_bad_password_logs_in_once(monkeypatch):
    def refuse():
        raise http_error(401)

    logins = count_logins(monkeypatch, refuse)
    text = error_text(await call("wlans"))
    assert "401" in text
    assert "ui-secret" not in text
    assert len(logins) == 1


@pytest.mark.anyio
async def test_legacy_login_is_reused(monkeypatch):
    def slow_session():
        time.sleep(0.05)
        return fake_session(ROUTES)

    logins = count_logins(monkeypatch, slow_session)
    async with Client(udmp_mcp.mcp) as client:
        async with anyio.create_task_group() as group:
            group.start_soon(client.call_tool, "wlans", {})
            group.start_soon(client.call_tool, "ports", {})
    assert len(logins) == 1


@pytest.mark.anyio
async def test_expired_session_logs_in_again(monkeypatch):
    sessions = [fake_session(ROUTES), fake_session(ROUTES)]
    first = sessions[0]
    logins = count_logins(monkeypatch, lambda: sessions.pop(0))
    payload(await call("wlans"))
    first.get.side_effect = http_error(401)
    assert payload(await call("wlans"))[0]["name"] == "Wifi"
    assert len(logins) == 2


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["sites", "protect_status"])
async def test_malformed_key_is_not_quoted(monkeypatch, caplog, tool):
    error = requests.exceptions.InvalidHeader("Invalid header value: 'dummy-key\\nrest'")
    session = failing_session(error)
    monkeypatch.setattr(udmp, "make_session", lambda: session)
    monkeypatch.setattr(udmp, "make_protect_session", lambda: session)
    text = error_text(await call(tool))
    assert "API key" in text
    assert "dummy-key" not in text
    assert "dummy-key" not in caplog.text


@pytest.mark.anyio
async def test_waiting_calls_share_a_failed_login(monkeypatch):
    def refuse():
        time.sleep(0.2)
        raise http_error(401)

    logins = count_logins(monkeypatch, refuse)
    results = []

    async with Client(udmp_mcp.mcp) as client:

        async def run(tool):
            results.append(await client.call_tool(tool, {}))

        async with anyio.create_task_group() as group:
            for tool in ("wlans", "ports", "firewall"):
                group.start_soon(run, tool)
        assert all("401" in error_text(r) for r in results)
        assert len(logins) == 1

        # A call made after the failure tries again.
        await client.call_tool("wlans", {})
        assert len(logins) == 2
