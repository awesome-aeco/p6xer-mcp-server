"""End-to-end tests against the synthetic sample files in examples/."""

from pathlib import Path

import pytest

from p6xer_mcp_server import server

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
BASELINE = str(EXAMPLES / "warehouse-fitout-baseline.xer")
UPDATE = str(EXAMPLES / "warehouse-fitout-update.xer")


def test_parse_baseline():
    r = server.parse_xer_file(BASELINE)
    assert "error" not in r
    assert r["total_activities"] == 20
    assert r["total_relationships"] == 22
    assert r["total_resources"] == 3


def test_missing_file_returns_error():
    assert "error" in server.parse_xer_file(str(EXAMPLES / "does-not-exist.xer"))


def test_critical_path_lists_incomplete_zero_float_activities():
    r = server.get_critical_path(UPDATE)
    assert r["critical_activities_count"] > 0
    assert all(a["status_code"] != "TK_Complete" for a in r["critical_activities"])


def test_quality_check_regressions():
    # Successor detection used to flag nearly every activity because the relation
    # collection is a one-shot iterator; durations used to be divided by 8 twice.
    s = server.check_schedule_quality(BASELINE)["summary"]
    assert s["no_successors"] == 2
    assert s["long_duration"] == 1  # the 60-day MEP rough-in


def test_dcma_baseline_and_update():
    base = server.run_dcma_14_assessment(BASELINE)
    upd = server.run_dcma_14_assessment(UPDATE)
    assert "error" not in base and "error" not in upd
    by = lambda r, n: next(m for m in r["metrics"] if m["number"] == n)
    assert by(base, 7)["value"] == 0 and by(base, 7)["status"] == "pass"
    assert by(upd, 7)["value"] > 0 and by(upd, 7)["status"] == "fail"
    assert by(base, 2)["value"] == 1  # one lead
    assert by(base, 4)["status"] == "pass" and by(upd, 4)["status"] == "fail"
    assert upd["not_evaluated"] == [12]


def test_dcma_project_filter():
    r = server.run_dcma_14_assessment(BASELINE, project_short_name="WF-BASE")
    assert r["incomplete_activities"] == 20
    r = server.run_dcma_14_assessment(BASELINE, project_short_name="NOPE")
    assert r["incomplete_activities"] == 0


def test_compare_files():
    r = server.compare_xer_files(BASELINE, UPDATE)
    assert "error" not in r
    assert [a["task_code"] for a in r["activities_added"]] == ["A1135"]
    assert [a["task_code"] for a in r["activities_removed"]] == ["A1190"]
    assert r["summary"]["project_finish_shift_calendar_days"] == 20
    assert r["relationships_changed"][0]["succ"] == "A1100"


def test_compare_is_order_independent_of_loading():
    # Loading file A then B must not leak state from A into B.
    first = server.compare_xer_files(BASELINE, UPDATE)["summary"]
    again = server.compare_xer_files(BASELINE, UPDATE)["summary"]
    assert first == again
    same = server.compare_xer_files(UPDATE, UPDATE)["summary"]
    assert same["changed"] == 0 and same["added"] == 0


def test_all_tools_are_registered():
    import asyncio
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert {"run_dcma_14_assessment", "compare_xer_files", "check_schedule_quality"} <= names
    assert len(names) == 19


def test_registry_name_matches_readme_and_versions_agree():
    """The MCP Registry checks that the PyPI README carries `mcp-name: <server.json name>`."""
    import json
    import re

    root = Path(__file__).resolve().parent.parent
    meta = json.loads((root / "server.json").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert f"mcp-name: {meta['name']}" in readme
    version = re.search(r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    assert meta["version"] == version
    assert all(p["version"] == version for p in meta["packages"])
    assert f'version: "{version}"' in (root / "smithery.yaml").read_text(encoding="utf-8")


def test_plugin_manifest_matches_package_version():
    """The Claude plugin manifest must track the released version and launch the same package."""
    import json
    import re

    root = Path(__file__).resolve().parent.parent
    version = re.search(r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    plugin = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    mcp = json.loads((root / ".mcp.json").read_text(encoding="utf-8"))
    assert plugin["version"] == version
    assert mcp["mcpServers"]["p6xer"]["args"] == ["p6xer-mcp-server"]


def test_initialize_reports_the_package_version():
    """serverInfo.version must be this package's version, not the MCP library's."""
    import re

    from p6xer_mcp_server import __version__
    from p6xer_mcp_server.server import mcp

    root = Path(__file__).resolve().parent.parent
    version = re.search(r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    assert __version__ == version
    lowlevel = getattr(mcp, "_mcp_server", None) or mcp._lowlevel_server  # name differs in mcp 2.x
    assert lowlevel.version == version
    options = lowlevel.create_initialization_options()
    assert options.server_version == version


def test_every_tool_has_a_title_and_annotations():
    import asyncio

    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 19
    for t in tools:
        assert t.title, t.name
        assert t.annotations is not None, t.name
        a = t.annotations.model_dump(by_alias=True, exclude_none=True)  # the form sent on the wire
        if t.name == "write_schedule_report":  # the one writer; see tests/test_report.py
            assert a["readOnlyHint"] is False
            continue
        assert a == {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}, t.name
    assert len({t.title for t in tools}) == 19
