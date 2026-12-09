# P6XER MCP Server

mcp-name: io.github.awesome-aeco/p6xer-mcp-server

[![PyPI version](https://badge.fury.io/py/p6xer-mcp-server.svg)](https://badge.fury.io/py/p6xer-mcp-server)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyPI downloads](https://img.shields.io/pypi/dm/p6xer-mcp-server.svg)](https://pypi.org/project/p6xer-mcp-server/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-compatible-green.svg)](https://modelcontextprotocol.io)
[![Featured in Awesome AECO](https://raw.githubusercontent.com/awesome-aeco/Awesome-AECO/main/badges/featured-in-awesome-aeco.svg)](https://github.com/awesome-aeco/Awesome-AECO)

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that lets AI assistants such as Claude, Cursor and VS Code analyze **Primavera P6 XER** schedule files: critical path, earned value, resource loading, the DCMA 14-point assessment, comparison of two schedule updates, WBS and relationships. It runs locally and reads files from your disk. It never changes an XER file and makes no network calls. 18 of its 19 tools are read-only; the 18th writes a report file, only when you ask for one. Built on [PyP6XER](https://github.com/HassanEmam/PyP6Xer).

**Quick start:** `claude mcp add p6xer -- uvx p6xer-mcp-server`, then ask: *"Parse project.xer and show the critical path."*

Exposes **19 Tools**, **3 Resources**, and **2 Prompts** so any MCP-compatible AI client (Claude Desktop, Claude Code, Cursor, etc.) can interactively parse, query, and analyze `.xer` schedule files.

---

## 🚀 Features

### 🔧 Tools (19)

| Tool | Description |
|------|-------------|
| `parse_xer_file` | Parse an XER file — project list, totals, status breakdowns |
| `get_project_activities` | Activities with filters: project_id, project_short_name, status, task_type |
| `get_critical_path` | Critical path activities (float ≤ 0), sorted by early start |
| `analyze_resource_utilization` | Planned/actual hours & costs per resource; over-allocation flags |
| `check_schedule_quality` | Quick check: missing logic, long durations, high float, unresourced tasks |
| `run_dcma_14_assessment` | DCMA 14-point assessment with value, threshold, pass/fail and offending activities per metric. [What each metric counts](docs/dcma.md); [comparison with PyP6Xer's DCMA14](docs/dcma-comparison.md) |
| `review_update` | Start here with a new update and the one before it: a verdict (sound, needs attention, not sound) with reasons, the finish movement and what drove it, the update's integrity and DCMA results against the old file, and a two-point trend, in one answer under the response cap |
| `compare_xer_files` | Compare two XER files: added, removed and changed activities and relationships, finish shift, critical path changes, and a ranked list of what drove the slip (driving path, duration, added activity and link changes) |
| `check_update_integrity` | Check a progressed update: out-of-sequence progress per link (with the retained-logic hold), missing or impossible actual dates, forecasts left in the past, percent complete against status. [What each check does](docs/update-integrity.md) |
| `analyze_schedule_trend` | Trend over a folder of XER updates: finish drift, float erosion, milestone movement and DCMA results over time. [Sample series](examples/series/) |
| `write_schedule_report` | Write one report file (self-contained HTML, or Markdown) next to the XER file: overview, DCMA result, update integrity and, with `compare_to`, the comparison and slip analysis. The only tool that writes. [Details](docs/report.md) |
| `get_resources` | List resources, optionally filtered by type |
| `get_resource_assignments` | Resource–activity assignments with enriched names and costs |
| `get_wbs` | Work Breakdown Structure hierarchy |
| `get_relationships` | Predecessor/successor relationships enriched with task codes |
| `get_calendars` | Calendar definitions with hours-per-period data |
| `get_schedule_summary` | At-a-glance stats: counts, date range, critical count |
| `get_earned_value` | EVM: PV, EV, AC, CV, SV, CPI, SPI, EAC per project |
| `get_activity_detail` | Full detail for one activity (preds + succs + resources) |

### 📋 Resources (3)

| URI | Description |
|-----|-------------|
| `xer-project://{file_path}/{project_id}` | Detailed text summary of a specific project |
| `xer-activities://{file_path}` | Activities summary with status breakdown and duration stats |
| `xer-resources://{file_path}` | Resources summary with type breakdown and assignment stats |

### 💬 Prompts (2)

| Prompt | Types |
|--------|-------|
| `analyze_xer_project` | `general` · `schedule` · `resources` · `progress` · `quality` |
| `xer_reporting_prompt` | `executive` · `detailed` · `critical_path` · `resource` · `milestone` |

### Trend and slip analysis

`analyze_schedule_trend` takes a folder of XER updates and shows how finish, float, milestones and DCMA results moved from update to update. `compare_xer_files` adds a `slip_analysis` section: the driving path before and after, and a ranked list of what moved the finish. Both follow the dates stored in the files, not a recalculation, and count working days as Monday to Friday. Try it on [`examples/series/`](examples/series/): four updates where the cause of each slip is known (see `tests/expected/series.json`).

---

## Install

### Via PyPI (uvx — no install needed)
```bash
uvx p6xer-mcp-server
```

### Via PyPI (pip)
```bash
pip install p6xer-mcp-server
p6xer-mcp-server
```

### Via Smithery
Search for `p6xer-mcp-server` on [smithery.ai](https://smithery.ai) and click Install.
It will generate the correct Claude Desktop config automatically.

### VS Code and Cursor
One click, using `uvx` (install [uv](https://docs.astral.sh/uv/) first):

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_Server-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=p6xer&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22p6xer-mcp-server%22%5D%7D) [![Install in VS Code Insiders](https://img.shields.io/badge/VS_Code_Insiders-Install_Server-24bfa5?style=flat-square&logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=p6xer&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22p6xer-mcp-server%22%5D%7D&quality=insiders) [![Install in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=p6xer&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJwNnhlci1tY3Atc2VydmVyIl19)

Or add it by hand. In VS Code, put this in `.vscode/mcp.json` (or run **MCP: Add Server**); in Cursor, put it in `.cursor/mcp.json`:

```json
{
  "servers": {
    "p6xer": { "command": "uvx", "args": ["p6xer-mcp-server"] }
  }
}
```
Cursor's file uses the key `mcpServers` instead of `servers`.

### Claude Code
The server is also listed in the official MCP Registry. In Claude Code:
```bash
claude mcp add p6xer -- uvx p6xer-mcp-server
```

### Claude Desktop config
```json
{
  "mcpServers": {
    "p6xer": {
      "command": "uvx",
      "args": ["p6xer-mcp-server"]
    }
  }
}
```

---

## Install from source

```bash
# Clone the repo
git clone https://github.com/awesome-aeco/p6xer-mcp-server.git
cd p6xer-mcp-server

# Install with uv (recommended)
uv sync

# Or with pip
pip install "mcp[cli]>=1.6.0,<2.0.0" pyp6xer
```

---

## 🏃 Running

**Development / MCP Inspector:**
```bash
uv run mcp dev src/p6xer_mcp_server/server.py
```

**Stdio (Claude Desktop / Claude Code):**
```bash
uv run p6xer-mcp-server
```

**Docker and HTTP (optional):**
```bash
docker build -t p6xer-mcp-server .
docker run --rm -p 127.0.0.1:8000:8000 -v "$PWD/schedules:/data:ro" p6xer-mcp-server
```
The container serves MCP over streamable HTTP at `http://127.0.0.1:8000/mcp`. Tools read files by path as the container sees them, so mount your folder at `/data` and pass `/data/project.xer`. For a stdio client, run `docker run -i --rm -v "$PWD/schedules:/data:ro" p6xer-mcp-server --transport stdio`. Without Docker: `p6xer-mcp-server --transport streamable-http --port 8000` (flags `--host`, `--port`; env `P6XER_TRANSPORT`, `P6XER_HOST`, `P6XER_PORT`).

Trade-off: the default stdio mode is a local process with no network port. HTTP mode listens on a port and has **no authentication**; anyone who can reach it can read any XER file the process can read. Keep it bound to `127.0.0.1` (as in the command above), mount only the folder you want to expose, and put your own authentication in front of it before sharing it with anyone else. The server makes no outbound calls and writes a file only when `write_schedule_report` is asked to, next to the XER file. With the read-only mounts above that call fails with an error, which is the intended safe default; mount the folder read-write if you want reports.

---

## 🔌 Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "p6xer": {
      "command": "uvx",
      "args": ["p6xer-mcp-server"]
    }
  }
}
```

Config file locations:
- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux**: `~/.config/Claude/claude_desktop_config.json`

## 🔌 Claude Code (CLI)

```bash
claude mcp add p6xer -- uvx p6xer-mcp-server
```

---

## Try it in 60 seconds

The repository includes two synthetic schedules (invented data, MIT licensed): a baseline and a later update of a small warehouse fit-out, in [`examples/`](examples/).

```bash
git clone https://github.com/awesome-aeco/p6xer-mcp-server.git
cd p6xer-mcp-server
claude mcp add p6xer -- uvx p6xer-mcp-server
```

Then ask your assistant:

```
Run the DCMA 14-point assessment on examples/warehouse-fitout-update.xer

Compare examples/warehouse-fitout-baseline.xer with examples/warehouse-fitout-update.xer
and tell me what moved the finish date
```

For the update file, `run_dcma_14_assessment` returns (abridged):

| # | Metric | Value | Limit | Status |
|---|--------|-------|-------|--------|
| 1 | Logic | 6.7% | at most 5% | fail |
| 2 | Leads | 1 | 0 | fail |
| 4 | Finish-to-start share | 88.2% | at least 90% | fail |
| 7 | Negative float | 11 activities | 0 | fail |
| 12 | Critical path test | not evaluated | | |
| 13 | CPLI | 0.9 | at least 0.95 | fail |

and `compare_xer_files` reports a 20 calendar day finish shift, one added activity (`A1135`), one removed (`A1190`) and the changed relationship `A1090` to `A1100`.

---

## 💬 Example Prompts

Once connected:

```
Parse project.xer and give me an overview of all projects

What are all the critical path activities, sorted by start date?

Run a DCMA schedule quality check on project.xer

Calculate earned value metrics — what are the CPI and SPI?

Show all resource assignments for "John Smith"

What are the predecessors and successors of activity A1000?

List all over-allocated labor resources

Generate an executive summary report for project.xer
```

---

## 📊 Tool Reference

### Filter parameters (most tools accept)
- `project_id` – numeric P6 project ID (e.g. `"1234"`)
- `project_short_name` – project short name string (e.g. `"PROJ1"`)

### Paging and response size
Every tool keeps its response under about 10,000 tokens, so a large schedule cannot flood your assistant's context. Tools that return lists (`get_project_activities`, `get_critical_path`, `analyze_resource_utilization`, `get_resources`, `get_resource_assignments`, `get_wbs`, `get_relationships`, `get_calendars`) take `limit` (at most 500) and `offset`. Each response gives `total_matching`, `returned`, `truncated` and `next_offset`; when `truncated` is true, call again with `next_offset`. A page can hold fewer rows than `limit` when the rows are wide. `get_critical_path` leads with a summary before its list. `check_schedule_quality` always reports full counts in `summary` and lists up to `max_items_per_issue` (default 25) examples per issue type. `get_activity_detail` lists at most 50 predecessors, successors and assignments, with the full counts alongside.

### Parse cache

Each file is parsed once and kept in memory, so repeat calls on the same file are fast (about 0.04 s instead of 1.6 s for a 20,000-activity file). The cache is keyed on the file's path, modified time and size, so an edited file is always read again. It holds 3 files and skips files over 64 MB on disk. Set `P6XER_CACHE_ENTRIES` (`0` turns it off) and `P6XER_CACHE_MAX_MB` to change that. A parsed file uses far more memory than its size on disk, so raise these with care.

### File checks

Each file is checked before it is parsed. Empty, zip, XML, binary and non-XER files give an error that says what is wrong. Fixable problems do not stop the read: `parse_xer_file` returns a `warnings` list for skipped blank lines, UTF-16 or Windows-1252 text, and a missing `%E` end marker (the file may be cut short).

### Status codes
`TK_NotStart` · `TK_Active` · `TK_Complete`

### Task types
`TT_Task` · `TT_Mile` · `TT_FinMile` · `TT_WBS`

### Resource types
`RT_Labor` · `RT_Mat` · `RT_Equip`

---

## 🗂️ Project Structure

```
p6xer-mcp-server/
├── src/
│   └── p6xer_mcp_server/
│       ├── __init__.py
│       ├── server.py           # Tools, resources, and prompts
│       └── analysis.py         # DCMA 14-point assessment and schedule comparison
├── tests/                      # pytest suite (run in CI)
├── examples/                   # Synthetic sample XER files (baseline and update)
├── .claude-plugin/plugin.json  # Claude plugin manifest
├── .mcp.json                   # Plugin MCP server config (uvx)
├── server.json                 # Official MCP Registry metadata
├── glama.json                  # Glama listing ownership
├── smithery.yaml               # Smithery registry configuration
├── mcp.json                    # MCP listing metadata
├── manifest.json               # Legacy MCPB manifest (bundles are no longer accepted by the Claude directory)
├── llms.txt                    # Summary for AI crawlers
├── AGENTS.md                   # Guidance for coding agents
├── CHANGELOG.md
├── pyproject.toml
└── README.md
```

---

## 📋 Requirements

- Python ≥ 3.10
- `mcp[cli] >= 1.6.0, < 2.0.0`
- `pyp6xer >= 1.16.0`

---

## How it compares

Several MCP servers read P6 data. This table lists what each documents in its own README, checked 2026-12-05.

| Project | Input | Runs | Writes data | Notes |
|---|---|---|---|---|
| **p6xer-mcp-server** (this repo) | XER files | Local, stdio | No | 18 read-only tools plus one report writer, PyPI/uvx install, DCMA 14-point assessment, schedule comparison, earned value |
| [p6-mcp](https://github.com/shamshirialireza/p6-mcp) | XER files and live P6 EPPM | Local, stdio/HTTP/Docker | Optional, off by default | Larger tool set, DCMA 14-point, baseline comparison |
| [pyp6xer-mcp](https://github.com/paulieb89/pyp6xer-mcp) | XER files | Local or hosted URL | XER edit and export | Works from ChatGPT and Claude.ai through a remote URL |
| [p6-mcp (nizarhamza)](https://github.com/nizarhamza/p6-mcp) | Live P6 Professional database | Local, Windows | Yes, with safeguards | What-if analysis and write-back |

Choose this server if you want a small tool that only reads your XER files that works on exported XER files without touching a live P6 database. Choose one of the others if you need live P6 access, schedule write-back or a hosted endpoint.

## FAQ

**How do I analyze a Primavera P6 XER file with Claude?**
Install the server (`claude mcp add p6xer -- uvx p6xer-mcp-server` for Claude Code, or the config above for Claude Desktop), then ask Claude to parse a `.xer` file by its path.

**Does it change my schedule or send data anywhere?**
No. It never changes the XER file you point it at, and the code makes no network requests. The one tool that writes, `write_schedule_report`, creates a new report file next to the XER file only when asked, refuses to replace an existing file unless told to, and never writes over an XER file.

**Which P6 versions and files work?**
Any `.xer` export that PyP6XER can parse. Export from P6 with File > Export > Primavera PM (XER).

**Does it run the 14 DCMA metrics?**
Yes: `run_dcma_14_assessment` reports all 14. Metric 12 (critical path test) is not evaluated because it needs a scheduling engine. Metrics 11 (missed tasks), 13 (CPLI) and 14 (BEI) use the target dates stored in the XER as the baseline, so treat them as approximations.

**Can it connect to a live P6 database or P6 EPPM?**
No. See "How it compares" for servers that can.

## Limitations

- Local use. No hosted endpoint and no published Docker image; the optional HTTP transport has no authentication.
- No scheduling engine: it reads the dates and float stored in the XER and does not recalculate them.
- DCMA metric 12 is not evaluated, and metrics 11, 13 and 14 are approximations (see the FAQ).
- Date arithmetic ignores holidays.
- Large XER files are parsed on every call, so each call on a 20,000-activity file takes a second or two.

---

## Related

- [Awesome AECO](https://github.com/awesome-aeco/Awesome-AECO) lists this server and other open-source tools for architecture, engineering, construction and operations. Find similar tools on [awesome-aeco.org](https://awesome-aeco.org/), or ask an AI assistant to check the catalog through [awesome-aeco-mcp](https://github.com/awesome-aeco/awesome-aeco-mcp).
- [PyP6Xer](https://github.com/HassanEmam/PyP6Xer), the parser this server is built on.

---

## 📄 License

MIT

---

## 🚢 Publishing to PyPI (GitHub Actions + Trusted Publishing)

This repository includes a release workflow at `.github/workflows/publish-to-pypi.yml` based on the PyPA guide and `pypa/gh-action-pypi-publish`.

### 1) Configure Trusted Publishers

Create trusted publishers for this exact workflow file:

- PyPI: https://pypi.org/manage/account/publishing/
- TestPyPI: https://test.pypi.org/manage/account/publishing/

Use these values:

- Owner: `awesome-aeco`
- Repository: `p6xer-mcp-server`
- Workflow file: `publish-to-pypi.yml`
- Environment: `pypi` (for PyPI), `testpypi` (for TestPyPI)
- Project name: `p6xer-mcp-server`

### 2) Create GitHub Environments

In repository settings, create two environments:

- `pypi`
- `testpypi`

Recommended security setup:

- Require manual approval for `pypi`
- No approval required for `testpypi`

### 3) Build locally (optional sanity check)

```bash
python -m pip install --upgrade build twine
python -m build
python -m twine check dist/*
```

### 4) Release flow

- Push to `main`: publishes to TestPyPI
- Push tag `v*` (for example `v0.1.1`): publishes to PyPI

```bash
git tag v0.1.1
git push origin v0.1.1
```
