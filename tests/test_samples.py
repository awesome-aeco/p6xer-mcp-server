"""The generated sample schedules (examples/samples/) against results worked out by tools/sample_gen.py.

The expected file is written by the generator from its own scheduling rules and from how each network is
built, not from this server's code, so these tests compare two independent computations. The samples are
synthetic, not P6 exports; see the generator's docstring for the rules and the limits.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from tests.helpers import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "tests" / "expected" / "samples.json").read_text(encoding="utf-8"))["samples"]
SAMPLES = sorted(EXPECTED)


def path(name):
    return str(EXAMPLES / "samples" / f"{name}.xer")


def activities(name, **kw):
    r = server.get_project_activities(path(name), limit=500, **kw)
    assert "error" not in r, r
    return {a["task_code"]: a for a in r["activities"]}


def day(value):
    return None if value is None else str(value)[:10]


def test_samples_are_up_to_date_with_the_generator(tmp_path):
    """Regenerating gives byte-identical files, so the checked-in samples and expected results never drift."""
    subprocess.run([sys.executable, str(ROOT / "tools" / "sample_gen.py"), str(tmp_path)], check=True)
    for f in (EXAMPLES / "samples").glob("*.xer"):
        assert (tmp_path / "examples" / "samples" / f.name).read_bytes() == f.read_bytes(), f.name
    assert (tmp_path / "tests" / "expected" / "samples.json").read_bytes() == (ROOT / "tests" / "expected" / "samples.json").read_bytes()
    for f in (EXAMPLES.parent / "examples" / "series").glob("*.xer"):
        assert (tmp_path / "examples" / "series" / f.name).read_bytes() == f.read_bytes(), f.name
    assert (tmp_path / "tests" / "expected" / "series.json").read_bytes() == (ROOT / "tests" / "expected" / "series.json").read_bytes()


@pytest.mark.parametrize("name", SAMPLES)
def test_every_activity_dates_and_float_are_read_as_written(name):
    got = activities(name)
    want = EXPECTED[name]["activities"]
    assert set(got) == set(want)
    for code, w in want.items():
        g = got[code]
        assert day(g["early_start_date"]) == w["early_start"], code
        assert day(g["early_end_date"]) == w["early_finish"], code
        assert day(g["late_end_date"]) == w["late_finish"], code
        assert g["total_float_hr_cnt"] == w["total_float_hours"], code
        assert g["status_code"] == w["status"] and g["task_type"] == w["type"], code


@pytest.mark.parametrize("name", ["holiday-calendar", "resource-loaded", "relationship-types"])
def test_critical_path_matches(name):
    r = server.get_critical_path(path(name), limit=500)
    assert sorted(a["task_code"] for a in r["critical_activities"]) == sorted(c for c, a in EXPECTED[name]["activities"].items() if a["critical"])


def test_holiday_sample_summary_and_calendars():
    exp = EXPECTED["holiday-calendar"]
    s = server.get_schedule_summary(path("holiday-calendar"))
    assert s["total_calendars"] == exp["calendars"] == 3
    assert s["total_relationships"] == exp["relationships"]
    assert day(s["schedule_finish"]) == exp["project_finish"]
    assert [c["clndr_name"] for c in server.get_calendars(path("holiday-calendar"))["calendars"]] == [
        "Five-day week with holidays", "Six-day week with holidays", "Seven-day (curing)"]


def test_resource_sample_earned_value_and_resource_totals():
    exp = EXPECTED["resource-loaded"]
    ev = server.get_earned_value(path("resource-loaded"))["projects"][0]
    for key, value in exp["earned_value"].items():
        assert ev[key] == pytest.approx(value, abs=0.01), key
    a = server.get_resource_assignments(path("resource-loaded"), limit=500)
    assert a["total_matching"] == exp["assignments"]
    util = server.analyze_resource_utilization(path("resource-loaded"))
    by_name = {r["rsrc_name"]: r for r in util["resources"]}
    assert util["resources_count"] == exp["resources"]
    names = {"FRM": "Foreman", "LAB": "Laborer", "EXC": "Excavator", "CON": "Concrete (m3)"}
    for short, tot in exp["per_resource"].items():
        r = by_name[names[short]]
        assert r["assignments_count"] == tot["assignments"], short
        assert r["total_target_qty"] == pytest.approx(tot["target_qty"]), short
        assert r["total_target_cost"] == pytest.approx(tot["target_cost"]), short


def test_relationship_sample_dcma_counts_follow_the_construction():
    exp = EXPECTED["relationship-types"]
    acts = exp["activities"]
    incomplete = {c for c, a in acts.items() if a["status"] != "TK_Complete" and a["type"] not in ("TT_LOE", "TT_WBS")}
    into = [l for l in exp["links"] if l["succ"] in incomplete]
    r = server.run_dcma_14_assessment(path("relationship-types"))
    m = {x["number"]: x for x in r["metrics"]}
    assert r["incomplete_activities"] == len(incomplete)
    assert r["relationships_to_incomplete"] == len(into)
    assert m[2]["value"] == sum(1 for l in into if l["lag_days"] < 0) == exp["leads"]
    assert m[3]["value"] == pytest.approx(100 * sum(1 for l in into if l["lag_days"] > 0) / len(into), abs=0.05)
    assert m[4]["value"] == pytest.approx(100 * sum(1 for l in into if l["type"] == "PR_FS") / len(into), abs=0.05)
    assert sorted(o["task_code"] for o in m[5]["offenders"]) == exp["hard_constraints"]
    assert m[7]["value"] == sum(1 for c in incomplete if acts[c]["total_float_days"] < 0) == 0
    # missed tasks and BEI from the baseline (target) dates, counted here from the expected activity rows
    dd = exp["data_date"]
    due = [c for c, a in acts.items() if a["type"] != "TT_LOE" and a["target_finish"] <= dd]
    missed = [c for c in due if acts[c]["status"] != "TK_Complete" or (acts[c]["actual_finish"] or "") > acts[c]["target_finish"]]
    done = [c for c in acts if acts[c]["status"] == "TK_Complete" and acts[c]["type"] != "TT_LOE"]
    assert m[11]["value"] == pytest.approx(100 * len(missed) / len(due), abs=0.05)
    assert m[14]["value"] == pytest.approx(len(done) / len(due), abs=0.005)


def test_relationships_match_including_two_links_between_one_pair():
    r = server.get_relationships(path("relationship-types"), limit=500)
    got = sorted((x["pred_task_code"], x["task_code"], x["pred_type"], x["lag_hr_cnt"] / 8) for x in r["relationships"])
    want = sorted((l["pred"], l["succ"], l["type"], l["lag_days"]) for l in EXPECTED["relationship-types"]["links"])
    assert got == want
    assert [t for p, s, t, _ in got if (p, s) == ("X120", "X130")] == ["PR_FF", "PR_SS"]


def test_two_projects_are_not_mixed():
    exp = EXPECTED["two-projects"]["projects"]
    for name, want in exp.items():
        s = server.get_schedule_summary(path("two-projects"), project_short_name=name)
        assert s["total_activities"] == want["activities"], name
        assert s["status_breakdown"] == {"not_started": want["not_started"], "in_progress": want["in_progress"],
                                          "completed": want["complete"], "other": 0}, name
        d = server.run_dcma_14_assessment(path("two-projects"), project_short_name=name)
        assert d["project_names"] == [name]
        assert d["data_date"][:10] == want["data_date"]
        acts = activities("two-projects", project_short_name=name)
        assert max(day(a["early_end_date"]) for a in acts.values()) == want["finish"]
    assert server.parse_xer_file(path("two-projects"))["total_projects"] == 2
