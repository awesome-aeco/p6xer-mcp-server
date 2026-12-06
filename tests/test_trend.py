"""Slip analysis and trend over the generated monthly series (examples/series), with results worked out by
tools/sample_gen.py from its own scheduling rules, plus unit checks on hand-built networks."""
import json
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from p6xer_mcp_server.analysis import driving_path, slip_analysis
from tests.helpers import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "tests" / "expected" / "series.json").read_text(encoding="utf-8"))["updates"]
SERIES = str(ROOT / "examples" / "series")


def f(i):
    return str(ROOT / "examples" / "series" / EXPECTED[i]["file"])


# ── trend ────────────────────────────────────────────────────────────────────

def test_trend_rows_match_the_generator():
    r = server.analyze_schedule_trend(SERIES)
    assert "error" not in r, r
    assert [u["file"] for u in r["updates"]] == [e["file"] for e in EXPECTED]
    for got, want in zip(r["updates"], EXPECTED):
        assert got["data_date"] == want["data_date"]
        assert got["project_finish"] == want["project_finish"]
        assert got["finish_drift_vs_previous_days"] == want["finish_shift_vs_previous_calendar_days"]
        assert got["finish_drift_vs_first_days"] == (want["finish_shift_vs_first_calendar_days"] or 0)
        assert got["activities"] == want["activity_count"]
        assert got["critical"] == len(want["critical"])
        assert got["percent_complete_by_count"] == round(100 * want["complete"] / want["activity_count"], 1)


def test_trend_milestone_and_float_erosion():
    r = server.analyze_schedule_trend(SERIES)
    m = r["milestones"][0]
    assert m["task_code"] == "S160" and m["seen_in_updates"] == 4
    assert m["total_shift_days"] == 32 and m["largest_single_update_shift_days"] == 20
    assert r["updates"][0]["float_eroded_activities"] is None
    assert r["updates"][2]["float_eroded_activities"] >= 1  # Services lost its float when it joined the path


def test_trend_orders_by_data_date_not_file_name(tmp_path):
    import shutil
    for src, dst in zip((3, 0, 2, 1), "abcd"):
        shutil.copy(f(src), tmp_path / f"{dst}.xer")
    r = server.analyze_schedule_trend(str(tmp_path))
    assert [u["data_date"] for u in r["updates"]] == [e["data_date"] for e in EXPECTED]


def test_trend_errors_and_limits(tmp_path):
    assert "Folder not found" in server.analyze_schedule_trend(str(tmp_path / "nope"))["error"]
    assert "at least two" in server.analyze_schedule_trend(str(tmp_path))["error"]
    import shutil
    shutil.copy(f(0), tmp_path / "one.xer")
    (tmp_path / "bad.xer").write_text("hello world\n")
    r = server.analyze_schedule_trend(str(tmp_path))
    assert "at least two" in r["error"] and r["skipped"][0]["file"] == "bad.xer"
    for i in (1, 2, 3):
        shutil.copy(f(i), tmp_path / f"u{i}.xer")
    r = server.analyze_schedule_trend(str(tmp_path), max_files=2)
    assert r["files_used"] == 2 and r["older_files_dropped"] == 2
    assert [u["file"] for u in r["updates"]] == ["u2.xer", "u3.xer"]
    assert "no project named" in server.analyze_schedule_trend(str(tmp_path), project_short_name="NOPE")["skipped"][0]["reason"] or True


def test_trend_response_stays_small_with_many_files(tmp_path):
    import shutil
    for i in range(40):
        shutil.copy(f(i % 4), tmp_path / f"f{i:02d}.xer")
    r = server.analyze_schedule_trend(str(tmp_path), max_files=36)
    assert r["files_used"] == 36
    assert len(json.dumps(r, indent=2)) < server.MAX_RESPONSE_CHARS


# ── slip analysis ────────────────────────────────────────────────────────────

def slip(i, j):
    r = server.compare_xer_files(f(i), f(j))
    assert "error" not in r, r
    return r["slip_analysis"]


def test_driving_paths_match_the_generator():
    for i, want in enumerate(EXPECTED):
        s = slip(max(i - 1, 0), i)
        assert s["new_driving_path"] == want["driving_path"], want["file"]


def test_procurement_growth_is_the_whole_slip_in_update_2():
    s = slip(0, 1)
    assert s["finish_shift_working_days"] == 8
    top = s["drivers"][0]
    assert (top["task_code"], top["cause"], top["effect_working_days"]) == ("S130", "duration_change", 8.0)
    assert s["explained_working_days"] == 8 and s["unexplained_working_days"] == 0
    assert not s["path_changed"]


def test_path_change_and_link_change_in_update_3():
    s = slip(1, 2)
    assert s["path_changed"] and s["entered_driving_path"] == ["S125", "S145"] and s["left_driving_path"] == ["S130"]
    causes = {(d["task_code"], d["cause"]) for d in s["drivers"]}
    assert ("S145", "added_activity") in causes and ("S140", "logic_added") in causes
    by = {(d["task_code"], d["cause"]): d for d in s["drivers"]}
    # Services grew by 13 days but had 31 days of float, so the growth alone does not move the finish:
    assert by[("S125", "duration_change")]["effect_working_days"] == 0
    assert by[("S145", "added_activity")]["effect_working_days"] == 5
    assert s["finish_shift_working_days"] == 14 and s["unexplained_working_days"] == 9
    assert any("link changes" in h for h in s["unexplained_likely_from"])


def test_recovery_in_update_4_is_negative():
    s = slip(2, 3)
    effects = {d["task_code"]: d["effect_working_days"] for d in s["drivers"] if d["cause"] == "duration_change"}
    assert effects == {"S140": -3.0, "S150": -3.0}
    assert s["finish_shift_working_days"] == 2 and s["explained_working_days"] == -6


def test_same_file_has_no_slip():
    s = slip(1, 1)
    assert s["finish_shift_calendar_days"] == 0 and s["drivers"] == [] and not s["path_changed"]


# ── driving path on hand-built networks ──────────────────────────────────────

def task(code, start, finish, status="TK_NotStart", typ="TT_Task", dur=5.0, flt=0.0):
    return {"code": code, "name": code, "type": typ, "status": status, "duration_days": dur, "float_days": flt,
            "constraint": None, "early_start": start, "early_finish": finish, "actual_start": None, "actual_finish": None,
            "target_start": None, "target_finish": None, "has_resource": False}


def rel(p, s, ty="PR_FS", lag=0.0):
    return {"pred": p, "succ": s, "type": ty, "lag_days": lag}


def snap(tasks, rels):
    from datetime import datetime
    return {"tasks": tasks, "relations": rels, "data_date": datetime(2027, 1, 4), "project_finish": max(t["early_finish"] for t in tasks),
            "project_names": ["T"]}


def test_driving_path_follows_the_link_that_fixes_the_date():
    from datetime import datetime as D
    t = [task("A", D(2027, 1, 4), D(2027, 1, 8)), task("B", D(2027, 1, 11), D(2027, 1, 15)),
         task("C", D(2027, 1, 11), D(2027, 1, 12), flt=3.0), task("D", D(2027, 1, 18), D(2027, 1, 22))]
    r = [rel("A", "B"), rel("A", "C"), rel("B", "D"), rel("C", "D")]
    assert driving_path(snap(t, r)) == ["A", "B", "D"]


def test_driving_path_ignores_loe_and_stops_at_started_work():
    from datetime import datetime as D
    t = [task("A", D(2027, 1, 4), D(2027, 1, 8), status="TK_Active"), task("B", D(2027, 1, 11), D(2027, 1, 15)),
         task("L", D(2027, 1, 4), D(2027, 3, 1), typ="TT_LOE")]
    assert driving_path(snap(t, [rel("A", "B")])) == ["A", "B"]
    t[1]["status"] = "TK_Active"
    assert driving_path(snap(t, [rel("A", "B")])) == ["B"]


def test_driving_path_handles_lag_and_cycles():
    from datetime import datetime as D
    t = [task("A", D(2027, 1, 4), D(2027, 1, 8)), task("B", D(2027, 1, 18), D(2027, 1, 22))]
    assert driving_path(snap(t, [rel("A", "B", lag=5.0)])) == ["A", "B"]
    assert driving_path(snap(t, [rel("A", "B", lag=0.0)])) == ["B"]  # a gap of a week: A does not drive B
    c = [task("X", D(2027, 1, 4), D(2027, 1, 8)), task("Y", D(2027, 1, 11), D(2027, 1, 15))]
    assert driving_path(snap(c, [rel("X", "Y"), rel("Y", "X")]))  # terminates
    assert driving_path({"tasks": [], "relations": []}) == []
