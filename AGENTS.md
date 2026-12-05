# Agent instructions

Read-only MCP server for Primavera P6 XER files, built on PyP6XER (`src/p6xer_mcp_server/server.py`).

- Install and run: `uv sync`, then `uv run p6xer-mcp-server` (stdio) or `uv run mcp dev src/p6xer_mcp_server/server.py` (inspector).
- Run the tests with `uv run pytest`. Add a test for every new tool or metric; `examples/` holds synthetic sample schedules.
- Pure analysis logic lives in `src/p6xer_mcp_server/analysis.py`; keep tool functions in `server.py` thin.
- Parser collections for relationships and resources are one-shot iterators: read their underlying lists (`task_pred`, `_taskrsrc`).
- Keep every tool read-only. Do not add file writes or network calls without discussing it first.
- When the version changes, update `pyproject.toml`, `server.json`, `smithery.yaml`, `manifest.json`, `mcp.json`, `.claude-plugin/plugin.json` and `CHANGELOG.md` together.
- Releases publish through `.github/workflows/publish-to-pypi.yml`: pushes to `main` go to TestPyPI, `v*` tags go to PyPI.
- Do not add AI attribution to commits or pull requests.
