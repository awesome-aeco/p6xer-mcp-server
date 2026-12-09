# Changelog

## [0.7.0] - 2026-12-10
### Added
- `review_update` tool (19th tool): give it a new update and the one before it and get one answer to "what changed, and is the update sound". A verdict (sound, needs_attention or not_sound) with reasons; the finish movement and its ranked drivers; the driving path and critical-path changes; the new update's integrity and DCMA results against the old file (newly failing and newly passing metrics); and a two-point trend. It reuses the analysis behind `compare_xer_files`, `check_update_integrity`, `run_dcma_14_assessment` and `analyze_schedule_trend`, so the numbers match. Lists show the first `max_items` entries and are halved until the answer fits about 6k tokens (`lists_trimmed_to` says when). A data date that does not advance, or integrity errors, make the verdict not_sound; a project filter that matches nothing is an error, not a clean pass.
- `write_schedule_report` tool (18th tool, and the only one that writes): one call writes a review as a single self-contained HTML page (no script, no external resources, a Content-Security-Policy) or a Markdown file next to the XER file. It holds the overview, the DCMA 14-point result, the update-integrity result and, with `compare_to`, the comparison and slip analysis. It writes in the XER file's folder only, with a plain file name and the extension of the format, never over an XER file, and leaves an existing file alone unless `overwrite` is true. Names and notes taken from the file are escaped. The tool is annotated as not read-only; the other 17 stay read-only. See `docs/report.md`.

## [0.6.0] - 2026-12-06
### Added
- `check_update_integrity` tool (17th tool): checks a progressed update for out-of-sequence progress per link (FS, SS, FF, SF), started or complete work without actual dates, actuals after the data date, actual finish before start, unstarted work with actuals, forecasts left before the data date, and percent complete that disagrees with status. Reports whether the file uses retained logic or progress override (from its schedule options) and, under retained logic, how long each out-of-sequence predecessor still has to run. See `docs/update-integrity.md`. Uses stored statuses and dates; nothing is recalculated.
- Sample `examples/samples/update-integrity.xer`: one update with one seeded example of each defect, expected findings listed by construction in `tools/sample_gen.py`.
- `analyze_schedule_trend` tool (16th tool): point it at a folder of XER updates and get one row per update (finish and its drift, percent complete, critical and negative-float counts, average float, activities that lost 5 or more days of float, DCMA pass and fail counts and values) plus the milestones that moved most. Files are ordered by data date, unreadable files are listed, at most 36 files.
- `compare_xer_files` now returns `slip_analysis`: the driving path in both updates, which activities entered or left it, and a ranked list of drivers (duration change, added or removed activity, link or constraint change, progress) with working-day effects where they can be stated. Float on an activity that was off the path absorbs part of its growth, and what the numbers do not explain is reported as unexplained, with the likely source. It is calendar-blind and follows stored dates, not a recalculation.
- `examples/series/`: four monthly updates of one project with known causes of slip, and `tests/expected/series.json` worked out by `tools/sample_gen.py`.
- One-click install buttons for VS Code, VS Code Insiders and Cursor in the README, with the manual config for each.
- Optional HTTP transport: `p6xer-mcp-server --transport streamable-http` (flags `--host`, `--port`; env `P6XER_TRANSPORT`, `P6XER_HOST`, `P6XER_PORT`). Stdio stays the default and behaves as before. HTTP mode has no authentication and prints a warning when bound to anything but localhost.
- `Dockerfile` (non-root, serves HTTP on port 8000, `--transport stdio` also works) and a CI job that builds it and checks an `initialize` round trip over HTTP and stdio. No image is published yet.
- `--version` flag.

## [0.5.0] - 2026-12-05
### Added
- Four more sample schedules in `examples/samples/` (holidays and three calendars, resource-loaded with earned value, all four relationship types with a lead, lags, constraints and baseline dates, and two projects in one file), each with expected results in `tests/expected/samples.json`. They come from `tools/sample_gen.py`, a deterministic generator with its own day-level scheduling rules, so the expected dates, float and totals are worked out independently of the server. A test regenerates the files and fails if they drift. The samples are synthetic, not P6 exports, and their calendars carry no holiday data (see the generator's docstring).
- `docs/dcma.md`: what each of the 14 metrics counts, its population, threshold and approximations.
- `docs/dcma-comparison.md`: this server's DCMA results next to PyP6Xer 2.0's `DCMA14` on the bundled examples, with the reason for every difference. Notable: PyP6Xer inverts the CPLI formula, misses mandatory and "on or before" constraints, and flags completed work as having invalid dates.
- Tests pin both sides' numbers, so the comparison page cannot go stale.
- Tests that fail CI if the tool schema grows past about 6,000 tokens (it is about 4,300 now), if server code imports a network module or a tool opens a connection, or if a 20,000-activity file breaks the response budget (opt-in with `P6XER_SCALE=1`, run on one CI job).
- Windows and macOS test jobs.
### Fixed
- `get_earned_value` computed EAC from the CPI after rounding it to four decimals, so EAC could be off by tens of currency units (71,540.24 instead of 71,536.94 on the new resource sample). It now uses the unrounded ratio.
- Level-of-effort and WBS summary activities are no longer listed as critical in `get_critical_path`, the critical count of `get_schedule_summary` and the resource prompt; they take their dates from other work and have no float of their own.

## [0.4.0] - 2026-12-05
### Added
- All 15 tools carry a title and the hints `readOnlyHint`, `idempotentHint`, `destructiveHint=false` and `openWorldHint=false`. Every tool only reads a local file. Directories and clients that ask for read-only hints (including the Claude directory) can now see them.
- Files are checked before parsing. An empty file, a zip, an XML export, a binary file, a file with no `ERMHDR` header (not a P6 XER file or edited) and a file with no PROJECT table each give a specific message that says what to do.
- `parse_xer_file` returns `warnings` when it had to adjust the file: blank lines skipped, a UTF-16 file converted, a non-UTF-8 file read as Windows-1252, or a missing `%E` end marker (the file may be cut short).
- CI jobs: dependency audit (`pip-audit`), tests with `mcp` 1.x, and tests with the oldest allowed versions of `mcp` and `pyp6xer`.
### Fixed
- Blank lines no longer crash the parser with "list index out of range".
- Accented characters in Windows-1252 files are kept; the parser used to drop them silently.
### Changed
- Each file is parsed once and kept in a small in-memory cache, keyed on its path, modified time and size. On a 20,000-activity file (5.3 MB) the first call takes about 1.6 s and later calls about 0.04 s. An edited or replaced file is read again. Set `P6XER_CACHE_ENTRIES` (default 3, `0` turns the cache off) and `P6XER_CACHE_MAX_MB` (default 64) to tune it.
- Parsed collections are tuples, so a tool cannot change a cached file by accident.
- Works with both `mcp` 1.x and 2.x (`mcp>=1.22.0,<3`). Version 2 renamed `FastMCP` to `MCPServer`; the server picks whichever is installed. The old floor of 1.6.0 never worked with current `pydantic`; 1.22.0 is the oldest version that passes the tests.
- `uv.lock` updated: `mcp` 2.3.0, `pyp6xer` 2.0, `starlette` 1.10, `urllib3` 2.8. `pip-audit` reports no known vulnerabilities (54 before).

## [0.3.0] - 2026-12-05
### Added
- Every tool response is capped at about 10,000 tokens. List tools take `limit` and `offset` and report `total_matching`, `returned`, `truncated` and `next_offset`. On a 20,000-activity file `get_critical_path` used to return about 9 MB and `check_schedule_quality` about 530 KB; both are now bounded.
- `get_critical_path` starts with a summary (status split, negative-float count, earliest start, latest finish).
- `check_schedule_quality` takes `max_items_per_issue` (default 25) and reports `details_truncated`.
- `get_activity_detail` caps each list at 50 and reports the full counts.
### Fixed
- Resource and assignment data was silently lost: the parser's collections are one-shot, so a second loop over the same collection returned nothing. `get_earned_value` reported zero planned value, `get_resource_assignments` failed with an `_taskrsrc` error, and `get_activity_detail` could miss predecessors and resources. Files are now read into lists once.
### Changed
- `get_critical_path`, `get_resources`, `get_wbs` and `get_calendars` now return a page, not the whole list. Pass `limit` and `offset` to read further.
- Tests build a 2,000-activity file and assert that every tool stays under the token budget and answers the same on repeat calls.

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
