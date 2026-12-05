# P6XER MCP Server

mcp-name: io.github.osama-ata/p6xer-mcp-server

[![PyPI version](https://badge.fury.io/py/p6xer-mcp-server.svg)](https://badge.fury.io/py/p6xer-mcp-server)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyPI downloads](https://img.shields.io/pypi/dm/p6xer-mcp-server.svg)](https://pypi.org/project/p6xer-mcp-server/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-compatible-green.svg)](https://modelcontextprotocol.io)

A read-only [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that lets AI assistants such as Claude, Cursor and VS Code analyze **Primavera P6 XER** schedule files: critical path, earned value, resource loading, DCMA-style schedule quality checks, WBS and relationships. It runs locally and reads files from your disk. It does not write to XER files and makes no network calls. Built on [PyP6XER](https://github.com/HassanEmam/PyP6Xer).

**Quick start:** `claude mcp add p6xer -- uvx p6xer-mcp-server`, then ask: *"Parse project.xer and show the critical path."*

Exposes **13 Tools**, **3 Resources**, and **2 Prompts** so any MCP-compatible AI client (Claude Desktop, Claude Code, Cursor, etc.) can interactively parse, query, and analyze `.xer` schedule files.

---

## 🚀 Features

### 🔧 Tools (13)

| Tool | Description |
|------|-------------|
| `parse_xer_file` | Parse an XER file — project list, totals, status breakdowns |
| `get_project_activities` | Activities with filters: project_id, project_short_name, status, task_type |
| `get_critical_path` | Critical path activities (float ≤ 0), sorted by early start |
| `analyze_resource_utilization` | Planned/actual hours & costs per resource; over-allocation flags |
| `check_schedule_quality` | DCMA-style check: missing logic, long durations, high float, unresourced tasks |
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
│       └── server.py       # All tools, resources, and prompts
├── manifest.json           # MCPB bundle manifest
├── mcp.json                # MCP registry metadata
├── smithery.yaml           # Smithery registry configuration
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
| **p6xer-mcp-server** (this repo) | XER files | Local, stdio | No | 13 read-only tools, PyPI/uvx install, DCMA-style checks, earned value |
| [p6-mcp](https://github.com/shamshirialireza/p6-mcp) | XER files and live P6 EPPM | Local, stdio/HTTP/Docker | Optional, off by default | Larger tool set, DCMA 14-point, baseline comparison |
| [pyp6xer-mcp](https://github.com/paulieb89/pyp6xer-mcp) | XER files | Local or hosted URL | XER edit and export | Works from ChatGPT and Claude.ai through a remote URL |
| [p6-mcp (nizarhamza)](https://github.com/nizarhamza/p6-mcp) | Live P6 Professional database | Local, Windows | Yes, with safeguards | What-if analysis and write-back |

Choose this server if you want a small, read-only tool that works on exported XER files without touching a live P6 database. Choose one of the others if you need live P6 access, schedule write-back or a hosted endpoint.

## FAQ

**How do I analyze a Primavera P6 XER file with Claude?**
Install the server (`claude mcp add p6xer -- uvx p6xer-mcp-server` for Claude Code, or the config above for Claude Desktop), then ask Claude to parse a `.xer` file by its path.

**Does it change my schedule or send data anywhere?**
No. It only reads the file you point it at, and the code makes no network requests.

**Which P6 versions and files work?**
Any `.xer` export that PyP6XER can parse. Export from P6 with File > Export > Primavera PM (XER).

**Does it run the 14 DCMA metrics?**
Not yet. `check_schedule_quality` covers missing logic, long durations, high float and unresourced tasks. The full DCMA 14-point assessment is planned.

**Can it connect to a live P6 database or P6 EPPM?**
No. See "How it compares" for servers that can.

## Limitations

- Read-only, local stdio only. No hosted endpoint, Docker image or HTTP transport.
- No baseline comparison or schedule diff between two XER files.
- Quality checks are DCMA-style, not the full 14 metrics.
- Large XER files may be slow to parse.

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

- Owner: `osama-ata`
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
