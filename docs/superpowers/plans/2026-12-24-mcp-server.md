# Read-only MCP Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local stdio MCP server with one read-only tool per `udmp.py` command (issue #34).

**Architecture:** `udmp.py` gains one `fetch_*` function per command, which the CLI prints. A new `udmp_mcp.py` calls the same functions and returns the results as MCP tools.

**Tech Stack:** Python 3.12+, `requests`, official MCP Python SDK `mcp>=2,<3`, pytest with the anyio marker.

**Spec:** `docs/superpowers/specs/2026-12-24-mcp-server-design.md`

## Global Constraints

- No write to the controller. The only POST stays the legacy login.
- stdio transport only. No Docker change, no new UniFi endpoints.
- `requirements.txt` and the base install stay as they are.
- No password or API key in a tool result or a log.
- CLI output and the dashboard do not change, apart from the paging fix added
  after the real-console run (lists were cut off at 25 rows).
- `ruff check .`, `ruff format --check .` and `pytest -v` pass after every task.
- No AI attribution in commits or the PR.

## Review Focus

- Login session expires while the server is running: log in once more and answer (Task 3).
- Wrong UI password: a tool error, one login attempt, server stays up (Task 3).
- Console unreachable or timing out: a tool error naming the failure (Task 3).
- Several legacy tools called at once: one login, not one each (Task 3).
- Only the API key is configured: API tools work, others name the missing variables (Task 3).

---

### Task 1: Data functions in `udmp.py`

**Files:**
- Modify: `udmp.py` (the `cmd_*` functions)
- Test: `tests/test_udmp.py`

**Interfaces:**
- Produces:
  - `fetch_sites(session) -> list`
  - `fetch_devices(session, site=None) -> list`, and the same shape for `fetch_clients`, `fetch_wlans`, `fetch_firewall`, `fetch_networks`, `fetch_ports`
  - `fetch_radios(session, site=None) -> dict` (`{"radios": [...], "warnings": [...]}`)
  - `fetch_known_clients(session, site=None, include_all=False) -> list`
  - `fetch_protect_status(session) -> dict`

- [ ] **Step 1: Write the failing test**

```python
def test_fetch_known_clients_include_all():
    routes = {
        "/self/sites": {"data": [{"name": "default", "desc": "Home"}]},
        "/s/default/rest/user": {"data": [{"name": "Phone", "mac": "bb"}]},
        "/s/default/rest/networkconf": {"data": []},
    }
    assert udmp.fetch_known_clients(fake_session(routes)) == []
    assert udmp.fetch_known_clients(fake_session(routes), include_all=True)[0]["name"] == "Phone"
```

- [ ] **Step 2:** `pytest -k fetch_known_clients -v`. Expected: FAIL, no attribute `fetch_known_clients`.
- [ ] **Step 3:** Move each `cmd_*` body into its `fetch_*`. Each `cmd_*` becomes `emit(fetch_...(...))`.
- [ ] **Step 4:** `pytest -v`. Expected: PASS, with no existing test edited.
- [ ] **Step 5:** `git commit -m "refactor: return command data from fetch functions"`

### Task 2: The server and its ten tools

**Files:**
- Create: `udmp_mcp.py`, `tests/test_udmp_mcp.py`
- Modify: `pyproject.toml`, `requirements-dev.txt` (add `mcp>=2,<3`)

**Interfaces:**
- Consumes: the `fetch_*` functions; `udmp.make_session`, `make_legacy_session`, `make_protect_session`, `require_api_config`, `require_ui_config`, `require_protect_config`.
- Produces: `udmp_mcp.mcp` (an `MCPServer("udmp-monitor")`), `udmp_mcp.main() -> None` (runs stdio).

- [ ] **Step 1: Write the failing tests** (reuse `fake_session` from `tests/test_udmp.py`; add an `anyio_backend` fixture returning `"asyncio"`, and an env fixture like the one there)

```python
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


@pytest.mark.anyio
async def test_tools_are_listed_and_read_only():
    async with Client(udmp_mcp.mcp) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    assert all(t.annotations.read_only_hint for t in tools)


@pytest.mark.anyio
async def test_networks_omits_wan_username(monkeypatch):
    # UI credentials set; make_legacy_session patched to return a fake_session
    # whose networkconf row is {"name": "WAN", "wan_username": "isp-user"}
    result = await call("networks")
    assert result.structured_content["result"][0]["name"] == "WAN"
    assert "wan_username" not in result.structured_content["result"][0]
```

Add one parametrised test that calls each of the ten tools against a fake session and asserts `structured_content` equals what the matching `fetch_*` returns (`networks` minus `wan_username`). Include a wlanconf row with `x_passphrase` and assert that value appears nowhere in the `wlans` result.

- [ ] **Step 2:** `pip install -r requirements-dev.txt && pytest tests/test_udmp_mcp.py -v`. Expected: FAIL, no module `udmp_mcp`.
- [ ] **Step 3:** Write `udmp_mcp.py`. Each tool is annotated `ToolAnnotations(read_only_hint=True)`, has a one-line docstring and a typed return. `site: str | None = None` where the CLI has `--site`; `include_all: bool = False` on `known_clients`.
- [ ] **Step 4:** In `pyproject.toml` add `udmp_mcp` to `py-modules`, `[project.optional-dependencies] mcp = ["mcp>=2,<3"]` and `[project.scripts] udmp-mcp = "udmp_mcp:main"`.
- [ ] **Step 5:** `pytest -v`. Expected: PASS.
- [ ] **Step 6:** `git commit -m "feat: add read-only MCP server"`

### Task 3: Errors and login reuse

**Files:**
- Modify: `udmp_mcp.py`, `tests/test_udmp_mcp.py`

**Interfaces:**
- Produces: `udmp_mcp._call_legacy(fetch: Callable[[requests.Session], T]) -> T` and a module-level cached session, reset between tests by a fixture.

- [ ] **Step 1: Write the failing tests**

| Test | Setup | Assert |
|---|---|---|
| `test_missing_ui_config_is_tool_error` | only `UDMP_HOST`, `UDMP_API_KEY` | `wlans`: `is_error`, text contains `UDMP_UI_USERNAME`; `sites` then succeeds |
| `test_unknown_site_is_tool_error` | `devices` with `site="nope"` | `is_error`, text contains `Site 'nope' not found` |
| `test_timeout_is_tool_error` | session `get` raises `requests.Timeout("timed out")` | `is_error`, text contains `timed out` |
| `test_bad_password_logs_in_once` | `make_legacy_session` raises `HTTPError` (401) | `is_error`, one call, password not in text |
| `test_legacy_login_is_reused` | two concurrent legacy tool calls | one `make_legacy_session` call |
| `test_expired_session_logs_in_again` | first session's `get` raises 401, second works | success, two logins |

- [ ] **Step 2:** `pytest tests/test_udmp_mcp.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3:** Convert `udmp.ConfigError` (catch by name, it is a `SystemExit`) and `requests.RequestException` to `mcp.server.mcpserver.exceptions.ToolError`. `_call_legacy` holds a `threading.Lock` for the whole call, and retries once only when a reused session gets a 401. A failed login is not retried or cached.
- [ ] **Step 4:** `pytest -v`. Expected: PASS.
- [ ] **Step 5:** `git commit -m "fix: MCP tool errors and legacy login reuse"`

### Task 4: Docs and a real run

**Files:**
- Modify: `README.md`, `CLAUDE.md`

- [ ] **Step 1:** README: add an "MCP server" section and contents entry. Install with `.venv/bin/pip install -e ".[mcp]"` (editable, so `.env` in the clone is found), then `claude mcp add udmp -- /path/to/udmp-monitor/.venv/bin/udmp-mcp`. Say that results, including client names, IPs and MACs, go to whichever model the client uses. Update the intro's "two parts".
- [ ] **Step 2:** `CLAUDE.md`: one line saying a new command needs a `fetch_*` function and an MCP tool.
- [ ] **Step 3:** With the user's own `.env` in place (never read or print it), call every configured tool against the real console and compare each with the CLI. Expected: same results, apart from `wan_username`.
- [ ] **Step 4:** `ruff check . && ruff format --check . && pytest -v`. Expected: all pass.
- [ ] **Step 5:** `git commit -m "docs: MCP server setup"`
