"""review_update: one call for "what changed, and is the update sound", checked against the generated series
(whose causes of slip are known) and the seeded-defect sample, and kept inside the response cap."""
import json
import shutil
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from tests.helpers import EXAMPLES, make_large_xer

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "tests" / "expected" / "series.json").read_text(encoding="utf-8"))["updates"]
SERIES = ROOT / "examples" / "series"


def f(i):
    return str(SERIES / EXPECTED[i]["file"])


def test_series_step_matches_the_generator():
    r = server.review_update(f(1), f(2))
    assert "error" not in r, r
    want = EXPECTED[2]
    assert r["finish"]["new"] == want["project_finish"]
    assert r["finish"]["shift_calendar_days"] == want["finish_shift_vs_previous_calendar_days"]
    assert r["what_changed"]["driving_path_changed"] is True  # U3 moves the path to the services branch
    drivers = {d["task_code"] for d in r["what_changed"]["slip_drivers"]}
    assert {"S125", "S145"} <= drivers  # Services grew and Commissioning prep joined the path in U3
    assert r["verdict"] == "sound" and r["verdict_reasons"] == []


def test_last_step_and_unexplained_are_reported():
    r = server.review_update(f(2), f(3))
    assert r["finish"]["shift_calendar_days"] == EXPECTED[3]["finish_shift_vs_previous_calendar_days"] == 2
    wc = r["what_changed"]
    assert wc["unexplained_working_days"] is not None and wc["explained_working_days"] is not None
    assert r["trend"]["new"]["project_finish"] == EXPECTED[3]["project_finish"]


def test_agrees_with_the_individual_tools():
    old, new = f(1), f(2)
    r = server.review_update(old, new)
    cmp = server.compare_xer_files(old, new)
    assert r["finish"]["shift_working_days"] == cmp["slip_analysis"]["finish_shift_working_days"]
    assert r["what_changed"]["driving_path_now"] == cmp["slip_analysis"]["new_driving_path"]
    integ = server.check_update_integrity(new)
    assert r["update_quality"]["integrity_failed"] == integ["failed"]
    dcma = server.run_dcma_14_assessment(new)
    assert r["update_quality"]["dcma"]["new"]["failed"] == dcma["failed"]


def test_seeded_defects_make_it_not_sound():
    r = server.review_update(str(EXAMPLES / "warehouse-fitout-baseline.xer"), str(EXAMPLES / "samples" / "update-integrity.xer"))
    assert r["verdict"] == "not_sound"
    assert any("Out-of-sequence" in x for x in r["verdict_reasons"])
    assert any("Project names differ" in x for x in r["verdict_reasons"])
    problems = {p["check"] for p in r["update_quality"]["problems"]}
    assert "Out-of-sequence progress" in problems
    assert r["update_quality"]["problems"][0]["examples"]


def test_wrong_order_is_not_sound():
    r = server.review_update(f(3), f(1))
    assert r["verdict"] == "not_sound"
    assert "not later than" in r["verdict_reasons"][0]


def test_same_file_is_not_sound_and_has_no_change():
    r = server.review_update(f(1), f(1))
    assert r["finish"]["shift_calendar_days"] in (0, None)
    assert r["what_changed"]["activities"]["changed"] == 0
    assert r["verdict"] == "not_sound"  # data date did not advance


def test_errors_are_returned_not_raised(tmp_path):
    assert "not found" in server.review_update(str(tmp_path / "a.xer"), f(0))["error"]
    bad = tmp_path / "bad.xer"
    bad.write_text("hello\n")
    assert "error" in server.review_update(f(0), str(bad))
    assert "No activities found" in server.review_update(f(0), f(1), project_short_name="NOPE")["error"]


def test_response_is_small_even_on_a_large_pair(tmp_path):
    big = make_large_xer(tmp_path / "big.xer", copies=100)
    other = tmp_path / "big2.xer"
    shutil.copy(big, other)
    r = server.review_update(str(big), str(other), max_items=25)
    assert "error" not in r, r
    assert len(json.dumps(r, indent=2)) <= 21_000  # inside the budget, well under the ~10k-token cap
    assert r.get("lists_trimmed_to", 25) < 25
    assert len(json.dumps(server.review_update(f(0), f(3), max_items=500), indent=2)) < server.MAX_RESPONSE_CHARS


def test_registered_as_read_only():
    import asyncio
    t = {x.name: x for x in asyncio.run(server.mcp.list_tools())}["review_update"]
    assert t.annotations.model_dump(by_alias=True)["readOnlyHint"] is True
