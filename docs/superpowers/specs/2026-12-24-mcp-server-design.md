# Read-only MCP server: design

## Intent

Let any MCP client on your own machine query a UniFi console through
`udmp-monitor`, without running the CLI. It is also meant as a small public
project that is easy to audit.

## Goals and non-goals

- Goals: one tool for each CLI command, local stdio only, same credentials and
  data as the CLI, a short README section on adding it to a client.
- Non-goals: any write to the controller, a network (HTTP) transport, a Docker
  image, new UniFi endpoints, camera snapshots or recordings.
- Anti-goal: a password or key reaching a tool result or a log.

## Approaches

1. One tool per command, in a new file in this repo. Clear names, more tool
   definitions in the client's context. **Picked.**
2. A single query tool taking the command name. Less context, but the client is
   more likely to pick the wrong query.
3. Use an existing UniFi MCP server. Nothing to build, but it is not this tool.

## Design

- New `udmp_mcp.py`, using the official Python SDK (`mcp>=2,<3`).
- Ten tools: `sites`, `devices`, `clients`, `radios`, `wlans`, `firewall`,
  `networks`, `ports`, `known_clients`, `protect_status`. Each is annotated
  read-only. `site` is optional where the CLI has `--site`; `known_clients` also
  takes `include_all` (the CLI's `--all`).
- Each command's data gathering in `udmp.py` moves into a function that returns
  the result. The CLI prints it and the MCP tool returns it, so the two cannot
  drift. This change leaves CLI output and the dashboard as they were.
- One intended change, found on a real controller: the `sites`, `devices` and
  `clients` lists read every page, not the first 25 rows. This affects the CLI
  and dashboard too.
- `networks` leaves out `wan_username` in MCP results only.
- Missing settings, unknown sites, HTTP errors and connection errors become tool
  errors. `ConfigError` is a `SystemExit`, so it is caught by name and never
  stops the server. A tool whose credentials are not set says which variables
  are missing.
- The legacy login is reused between calls, to avoid the console's login rate
  limit, and repeated once if the session has expired.
- Install: an optional extra, `pip install -e ".[mcp]"` (editable, so `.env` is found), with a `udmp-mcp` command.
  The base install and `requirements.txt` stay as they are;
  `requirements-dev.txt` gains `mcp` for tests.

## Testing

- Unit tests with the existing `fake_session()` helper: tool list and read-only
  annotations, each tool's result, the `wan_username` omission, error handling
  and the login reuse.
- Existing CLI tests pass unchanged.
- One run against the real controller before the PR, as `CLAUDE.md` requires.

## Left to the builder

Internal function names, and the wording of tool descriptions.
