# udmp-monitor

[![CI](https://github.com/modem7/udmp-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/modem7/udmp-monitor/actions/workflows/ci.yml)
[![Last Commit](https://img.shields.io/github/last-commit/modem7/udmp-monitor)](https://github.com/modem7/udmp-monitor/commits/master)
[![Built with Claude](https://img.shields.io/badge/Built%20with-Claude-D97757?logo=claude&logoColor=fff)](https://claude.com/claude-code)

Read-only monitoring for a UniFi Dream Machine Pro (and an optional UniFi
Protect NVR). It has three parts:

- **`udmp.py`**, a JSON-only CLI that Claude runs to answer questions about
  your network: sites, devices, clients, radios, WLANs, firewall policies,
  VLANs, switch ports and camera/NVR status.
- **A live dashboard** (`docs/`) that a human opens in a browser, also
  available as a Docker image.
- **An MCP server** (`udmp_mcp.py`) that gives any MCP client the same data
  as read-only tools.

> **Vibe-coded.** This was built almost entirely by prompting Claude. It
> hasn't been hand-reviewed line by line. It works for my setup; read the
> code before trusting it with yours.

![Dashboard screenshot](docs/images/dashboard-screenshot.png)

*The live dashboard with entirely made-up sample data. No real network
details.*

## Contents

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Setup](#setup)
- [Configuration](#configuration)
- [Commands](#commands)
- [MCP server](#mcp-server)
- [Live dashboard](#live-dashboard)
- [Docker](#docker)
- [Use as a library](#use-as-a-library)
- [Development](#development)

## How it works

![Architecture: Claude, an MCP client or a browser calls udmp.py, the MCP server and the dashboard server, which query three UniFi APIs on the console](docs/images/architecture.svg)

The CLI is not meant for humans to run interactively. Claude invokes
`python3 udmp.py <command>` and parses the JSON on stdout, so output is
machine-readable rather than formatted tables. See [`CLAUDE.md`](CLAUDE.md)
for the operating rules. The dashboard imports `udmp.py` and calls the same
functions, so both share one set of dependencies and credentials. The
[MCP server](#mcp-server) does the same for MCP clients.

Three separate APIs are used, each with its own credentials:

| API | Used for | Credential | Stability |
|---|---|---|---|
| Network Integration API | `sites`, `devices`, `clients`, `radios` | `UDMP_API_KEY` | Official, versioned |
| Legacy session API | `wlans`, `firewall`, `networks`, `ports`, `known-clients` | `UDMP_UI_USERNAME` / `UDMP_UI_PASSWORD` | Undocumented, can break on a firmware update |
| Protect Integration API | `protect-status` (optional) | `UDMP_PROTECT_API_KEY` | Official, versioned |

Everything is read-only. The legacy API is only used because the
Integration API doesn't expose WLAN/SSID config or firewall policies (checked
by probing the controller, not assumed).

## Quick start

```bash
git clone https://github.com/modem7/udmp-monitor.git
cd udmp-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then fill in your host and keys
.venv/bin/python3 udmp.py sites
```

## Setup

Set up only the credentials for the commands you need.

1. **Network Integration API** (`sites`, `devices`, `clients`, `radios`).
   On the UDMP go to **Settings > Control Plane > Integrations**, enable the
   Network API and generate an API key (`UDMP_API_KEY`).

2. **Legacy session API** (`wlans`, `firewall`, `networks`, `ports`,
   `known-clients`). Create a **dedicated local admin account**, not your
   personal login, under **Settings > Admins**. Give it the most restrictive
   role that still has Network-app read access, and set
   `UDMP_UI_USERNAME` / `UDMP_UI_PASSWORD`.

3. **Protect Integration API** (`protect-status`, optional). Needed only if
   you have a Protect NVR. The NVR is often a standalone appliance, so it has
   its own host and key: generate one in the Protect app's integrations
   settings and set `UDMP_PROTECT_HOST` / `UDMP_PROTECT_API_KEY`.

4. **Install dependencies** in a virtual environment (see [Quick
   start](#quick-start)). Run commands with `.venv/bin/python3`, or
   `source .venv/bin/activate` first.

   Two dead ends to avoid:
   - **PEP 668 "externally-managed-environment" errors** on Debian/Ubuntu,
     where a bare `pip install` is blocked by the system Python.
   - **`pipx install requests python-dotenv`**. `pipx` gives each package its
     own isolated venv for standalone CLI apps, so the packages aren't
     importable by `udmp.py` or `dashboard_server.py`. It's tempting right
     after the PEP 668 error, which suggests it.

   Without a venv, `pip install --break-system-packages -r requirements.txt`
   installs into the system Python. The flag is only required on
   externally-managed distros and is harmless elsewhere.

## Configuration

Set these in `.env` (gitignored; start from [`.env.example`](.env.example))
or as shell environment variables. Never paste them into chat or pass them
as command-line arguments.

| Variable | Required for | Notes |
|---|---|---|
| `UDMP_HOST` | everything except `protect-status` | Console address, e.g. `192.168.1.1` |
| `UDMP_API_KEY` | Integration API commands | |
| `UDMP_UI_USERNAME`, `UDMP_UI_PASSWORD` | legacy API commands | Dedicated local admin |
| `UDMP_PROTECT_HOST`, `UDMP_PROTECT_API_KEY` | `protect-status` | Separate from the gateway if the NVR is standalone |
| `UDMP_VERIFY_SSL` | optional | The controller's cert is self-signed, so TLS verification is off unless this is `true` |
| `UDMP_DASHBOARD_HOST` | optional | Default `127.0.0.1`; see [Live dashboard](#live-dashboard) |
| `UDMP_DASHBOARD_PORT` | optional | Default `8765` |

## Commands

```bash
python3 udmp.py sites
python3 udmp.py devices  [--site <id-or-name>]
python3 udmp.py clients  [--site <id-or-name>]
python3 udmp.py radios   [--site <id-or-name>]   # AP channel/width + overlap warnings

# legacy API: needs UDMP_UI_USERNAME/UDMP_UI_PASSWORD
python3 udmp.py wlans          [--site <name-or-desc>]  # SSID config: security, roaming, isolation, VLAN
python3 udmp.py firewall       [--site <name-or-desc>]  # custom firewall policies, priority order
python3 udmp.py networks       [--site <name-or-desc>]  # VLANs, subnets, DHCP, WAN config
python3 udmp.py ports          [--site <name-or-desc>]  # per-switch port name/VLAN/PoE assignments
python3 udmp.py known-clients  [--site <name-or-desc>] [--all]  # every client ever seen (fixed-IP only by default)

# Protect API: needs UDMP_PROTECT_HOST/UDMP_PROTECT_API_KEY, no --site
python3 udmp.py protect-status  # NVR/camera/chime status only, no snapshots or recordings
```

If `--site` is omitted, the first site returned by the controller is used.

## MCP server

`udmp_mcp.py` is a local [MCP](https://modelcontextprotocol.io) server over
stdio, with one read-only tool per command: `sites`, `devices`, `clients`,
`radios`, `wlans`, `firewall`, `networks`, `ports`, `known_clients` and
`protect_status`. It needs the same [credentials](#setup) as the CLI; a tool
whose credentials are missing says which variables to set.

Install it from your clone, then register it with your client. For Claude Code:

```bash
.venv/bin/pip install -e ".[mcp]"
claude mcp add --transport stdio udmp -- /path/to/udmp-monitor/.venv/bin/udmp-mcp
```

On Windows the command is `.venv\Scripts\udmp-mcp.exe`. Keep the `-e`: it lets
the server find the `.env` in your clone.

> **Your network details leave your machine.** Tool results, including client
> names, IP and MAC addresses, go to whichever model your client uses.

`networks` leaves out the WAN username. There is no network (HTTP) transport,
and the Docker image does not include the server.

## Live dashboard

`docs/dashboard_server.py` serves `docs/dashboard-live.html`, a local
dashboard that queries the controller fresh on every load. It needs the same
dependencies and `.env` as the CLI.

```bash
.venv/bin/python3 docs/dashboard_server.py
# open http://127.0.0.1:8765
```

It binds to `127.0.0.1` by default (this machine only). Set
`UDMP_DASHBOARD_HOST=0.0.0.0` to reach it from your LAN.

> **No authentication.** The dashboard has none of its own. The server checks
> the `Host` header to block DNS-rebinding attacks, but that isn't auth. Don't
> expose it beyond a trusted network.

**Snapshots.** Click **Save snapshot** in the dashboard header to download
what's currently rendered as one self-contained HTML file, with the same
styling and data and working search and filters. It needs no server, so it's
safe to share or back up. Snapshots aren't committed, and there's no
generation script to keep in sync: the live dashboard is the source.

**Network documentation.** A disaster-recovery writeup of the whole network
can be generated from live controller data using the commands above. It
contains real topology detail, so it lives in a separate private repo.

## Docker

The dashboard can run as a container. It writes nothing to disk, so it needs
no volumes, only env vars for credentials.

```bash
docker build -t udmp-monitor .
docker run -d -p 8765:8765 --env-file .env udmp-monitor
```

Or with the included `docker-compose.yml`:

```bash
docker compose up -d --remove-orphans
docker compose down
```

- **Host networking.** The Compose file uses `network_mode: host` instead of
  a mapped port, so the "open from another device" address printed at
  startup is your host's real LAN IP rather than a bridge-network IP. The
  trade-off is no network-namespace isolation from the host, which matters
  more because the dashboard has no auth. Use it only on a trusted host, or
  stay in bridge mode with `docker run -p 8765:8765` as above.
- **Non-root.** The container runs as UID/GID 101. Override at build time with
  `--build-arg UID=1000 --build-arg GID=1000` (or `build.args` in Compose),
  or at runtime with `docker run -u 1000:1000`.
- **Bind address.** `UDMP_DASHBOARD_HOST=0.0.0.0` is already set in the image,
  which Docker's port mapping needs in bridge mode.

## Use as a library

Another Python project (3.12 or later) can install `udmp.py` from git and
import it. Pin a commit:

```bash
pip install "udmp-monitor @ git+https://github.com/modem7/udmp-monitor@<commit>"
```

- Set the `UDMP_*` environment variables yourself. The import-time `.env`
  lookup searches from where `udmp.py` is installed, not your project.
- Missing settings and unknown sites raise `udmp.ConfigError`, a
  `SystemExit` subclass, so catch it by name. HTTP and connection errors are
  ordinary `requests` exceptions.
- Importing `udmp` silences urllib3's `InsecureRequestWarning` for the whole
  process.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
```

## Licence

[AGPL-3.0-or-later](LICENSE), with attribution terms in [NOTICE](NOTICE). Versions released before the change remain available under MIT.
