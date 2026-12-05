# Changelog

## [0.2.3] - 2026-12-05
### Fixed
- `initialize` reported the MCP library's version (for example 1.30.0) as the server version. It now reports the package version, so clients and directories show the right number.
- `p6xer_mcp_server.__version__` was stuck at 0.1.0; it now reads the installed package version.
### Added
- A test that fails if the version reported on `initialize` differs from `pyproject.toml`.

## [0.2.2] - 2026-12-05
### Added
- Claude plugin manifest (`.claude-plugin/plugin.json`) and `.mcp.json`, so the server can be submitted to the Claude plugin directory.
- A test that keeps the plugin manifest version in step with the package version.
### Changed
- `mcp.json` and `manifest.json` list all 15 tools at the current version (they were stuck at 13 tools and 0.1.0).
- README project structure matches the repository.

## [0.2.1] - 2026-12-05
### Changed
- MCP Registry name moved to `io.github.awesome-aeco/p6xer-mcp-server` to match the repository owner; the release workflow now publishes `server.json` to the registry after PyPI.
- Release instructions in the README use the `awesome-aeco` owner.

## [0.2.0] - 2026-12-05
### Added
- `run_dcma_14_assessment` tool: all 14 DCMA metrics with value, threshold, pass/fail status and offending activities. Metric 12 is reported as not evaluated; metrics 11, 13 and 14 use target dates as the baseline.
- `compare_xer_files` tool: added, removed and changed activities and relationships between two XER files, finish shift, critical path changes and largest float losses.
- Synthetic sample schedules in `examples/` and a "Try it in 60 seconds" README section.
- Test suite (pytest) and a GitHub Actions workflow that runs it on Python 3.10 to 3.13 and checks the built package.
- `llms.txt`, `AGENTS.md`, `glama.json`, `SECURITY.md` and `CONTRIBUTING.md`.
### Fixed
- `check_schedule_quality` flagged nearly every activity as having no successor: the parser's relationship collection is a one-shot iterator and was read twice.
- `check_schedule_quality` never reported long-duration activities: durations that were already in days were divided by 8 again.
### Changed
- Repository moved to the `awesome-aeco` organization; project URLs updated.
- README: Python badge corrected to 3.10+, install sections merged, comparison with other P6 MCP servers, FAQ and limitations added.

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
