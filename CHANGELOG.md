# Changelog

## [Unreleased]
### Changed
- Repository moved to the `awesome-aeco` organization; project URLs updated.
- README: Python badge corrected to 3.10+, install sections merged, comparison with other P6 MCP servers, FAQ and limitations added.
### Added
- `llms.txt`, `AGENTS.md`, `glama.json`, `SECURITY.md` and `CONTRIBUTING.md`.

## [0.1.3] - 2026-03-25
### Fixed
- `FastMCP` initialization by removing unsupported `title` keyword argument from `src/p6xer_mcp_server/server.py` and moving it into `instructions` text.
- Addressed startup crash `TypeError: FastMCP.__init__() got an unexpected keyword argument 'title'`.

## [0.1.2] - 2026-03-24
### Changed
- Updated server metadata for MCP registry publishing.
- Added PyPI and TestPyPI trusted-publishing workflow (GitHub Actions).

## [0.1.1] - 2026-03-24
### Fixed
- `FastMCP` startup error caused by an unsupported `title` argument.
### Added
- Changelog.
