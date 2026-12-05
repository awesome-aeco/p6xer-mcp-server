# Contributing

Issues and pull requests are welcome.

## Setup

```bash
git clone https://github.com/awesome-aeco/p6xer-mcp-server.git
cd p6xer-mcp-server
uv sync
uv run mcp dev src/p6xer_mcp_server/server.py   # MCP Inspector
uv run pytest                                    # tests
```

## Guidelines

- Tools must stay read-only.
- Describe what a tool does in plain terms. Include a sample XER snippet or the P6 version when reporting a parsing bug. Do not attach confidential schedules.
- Update `CHANGELOG.md` for user-visible changes.
- Keep commit messages and pull request descriptions plain text.
