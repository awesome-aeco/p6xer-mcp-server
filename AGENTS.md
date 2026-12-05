# Agent instructions

Read-only MCP server for Primavera P6 XER files, built on PyP6XER (`src/p6xer_mcp_server/server.py`).

- Install and run: `uv sync`, then `uv run p6xer-mcp-server` (stdio) or `uv run mcp dev src/p6xer_mcp_server/server.py` (inspector).
- Keep every tool read-only. Do not add file writes or network calls without discussing it first.
- When the version changes, update `pyproject.toml`, `server.json`, `smithery.yaml`, `manifest.json` and `CHANGELOG.md` together.
- Releases publish through `.github/workflows/publish-to-pypi.yml`: pushes to `main` go to TestPyPI, `v*` tags go to PyPI.
- Do not add AI attribution to commits or pull requests.
