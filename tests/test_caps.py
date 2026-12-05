"""Response-size caps, paging, and repeat-call safety for every tool."""
import asyncio
import json
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from p6xer_mcp_server.server import MAX_RESPONSE_CHARS, _page, mcp
from tests.helpers import EXAMPLES, make_large_xer

BASELINE = str(EXAMPLES / "warehouse-fitout-baseline.xer")
UPDATE = str(EXAMPLES / "warehouse-fitout-update.xer")
# ~10k tokens at about 3.5 characters per token, with a little room for the JSON wrapper.
MAX_TOKENS = 10_000
CHARS_PER_TOKEN = 3.5


@pytest.fixture(scope="module")
def large(tmp_path_factory) -> str:
    return str(make_large_xer(tmp_path_factory.mktemp("big") / "large.xer", copies=100))


def call(name: str, args: dict) -> tuple[dict, int]:
    """Call a tool through FastMCP and return (parsed result, serialized characters)."""
    result = asyncio.run(mcp.call_tool(name, args))
    if hasattr(result, "content"):  # mcp 2.x returns a CallToolResult
        blocks = result.content
    else:  # mcp 1.x returns (blocks, structured) or blocks
        blocks = result[0] if isinstance(result, tuple) else result
    text = "".join(b.text for b in blocks)
    return json.loads(text), len(text)


def tool_calls(path: str, other: str) -> list[tuple[str, dict]]:
    return [
        ("parse_xer_file", {"file_path": path}),
        ("get_project_activities", {"file_path": path}),
        ("get_project_activities", {"file_path": path, "limit": 500}),
        ("get_critical_path", {"file_path": path}),
        ("analyze_resource_utilization", {"file_path": path}),
        ("check_schedule_quality", {"file_path": path}),
        ("get_resources", {"file_path": path}),
        ("get_resource_assignments", {"file_path": path, "limit": 500}),
        ("get_wbs", {"file_path": path}),
        ("get_relationships", {"file_path": path, "limit": 500}),
        ("get_calendars", {"file_path": path}),
        ("get_schedule_summary", {"file_path": path}),
        ("get_earned_value", {"file_path": path}),
        ("get_activity_detail", {"file_path": path, "task_code": "A1010-0"}),
        ("run_dcma_14_assessment", {"file_path": path}),
        ("compare_xer_files", {"old_file_path": path, "new_file_path": other}),
    ]


def test_every_tool_stays_under_the_token_budget_on_a_large_file(large):
    for name, args in tool_calls(large, large):
        _, size = call(name, args)
        assert size / CHARS_PER_TOKEN <= MAX_TOKENS, f"{name} returned {size} characters"


def test_large_lists_are_truncated_and_say_how_to_continue(large):
    result, _ = call("get_critical_path", {"file_path": large})
    assert result["critical_activities_count"] > len(result["critical_activities"])
    assert result["truncated"] is True
    assert result["next_offset"] == result["offset"] + result["returned"]
    assert result["summary"]["earliest_start"]

    quality, _ = call("check_schedule_quality", {"file_path": large})
    assert max(quality["summary"].values()) > 25
    assert all(len(v) <= 25 for v in quality["details"].values())
    assert any(quality["details_truncated"].values())


def test_paging_walks_every_row_exactly_once(large):
    seen: list[str] = []
    offset = 0
    while True:
        page, _ = call("get_project_activities", {"file_path": large, "limit": 500, "offset": offset})
        seen += [a["task_code"] for a in page["activities"]]
        if not page["truncated"]:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
    assert len(seen) == 2000
    assert len(set(seen)) == 2000


def test_small_files_are_not_truncated():
    result, _ = call("get_project_activities", {"file_path": BASELINE})
    assert result["truncated"] is False
    assert result["next_offset"] is None
    assert result["returned"] == result["total_matching"] == 20


def test_every_tool_gives_the_same_answer_when_called_twice():
    for name, args in tool_calls(BASELINE, UPDATE):
        first, _ = call(name, args)
        second, _ = call(name, args)
        assert first == second, name


def test_collections_can_be_read_more_than_once():
    xer = server._load(BASELINE)
    for attr in ("projects", "activities", "resources", "calendars", "wbss", "relations", "activityresources"):
        first = list(getattr(xer, attr))
        assert first, attr
        assert list(getattr(xer, attr)) == first, attr


def test_resource_tools_see_the_assignments():
    assignments, _ = call("get_resource_assignments", {"file_path": BASELINE})
    assert "error" not in assignments
    assert assignments["total_matching"] == 15
    assert assignments["assignments"][0]["rsrc_name"]

    ev, _ = call("get_earned_value", {"file_path": BASELINE})
    project = ev["projects"][0]
    assert project["planned_value"] == 62640.0  # sum of target_cost in the example
    assert project["schedule_variance"] == -62640.0  # nothing earned yet in the baseline

    detail, _ = call("get_activity_detail", {"file_path": BASELINE, "task_code": "A1010"})
    assert detail["resource_assignments_count"] == 1
    assert len(detail["predecessors"]) == 1
    assert len(detail["successors"]) == 3


def test_page_helper_limits_offsets_and_size():
    rows = list(range(1000))
    page, meta = _page(rows, offset=10, limit=5)
    assert page == [10, 11, 12, 13, 14]
    assert meta == {"total_matching": 1000, "offset": 10, "returned": 5, "truncated": True, "next_offset": 15}

    page, meta = _page(rows, offset=995, limit=50)
    assert page == [995, 996, 997, 998, 999]
    assert meta["truncated"] is False and meta["next_offset"] is None

    page, meta = _page(rows, offset=5000, limit=10)
    assert page == [] and meta["truncated"] is False

    page, meta = _page(rows, limit=10**9)  # limit is clamped
    assert meta["returned"] <= server.MAX_LIMIT

    wide = [{"text": "x" * 5000} for _ in range(100)]
    page, meta = _page(wide, limit=500)  # the size budget cuts before the row limit
    assert 1 <= len(page) < 100
    assert meta["truncated"] is True
    assert sum(len(json.dumps(r, indent=2)) for r in page) <= MAX_RESPONSE_CHARS
    assert _page(wide, limit=1)[0] == wide[:1]  # at least one row always comes back
