"""check_update_integrity against the generated update-integrity sample. The expected findings are listed by
construction in tools/sample_gen.py (one seeded defect per check), not read from the server."""
import json
from pathlib import Path

from p6xer_mcp_server import server
from p6xer_mcp_server.analysis import integrity_check

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "tests" / "expected" / "samples.json").read_text(encoding="utf-8"))["samples"]["update-integrity"]
PATH = str(ROOT / "examples" / "samples" / "update-integrity.xer")


def result():
    r = server.check_update_integrity(PATH)
    assert "error" not in r, r
    return r


def by_check(r):
    return {c["check"]: c for c in r["checks"]}


def test_every_seeded_defect_is_found_and_nothing_else():
    r = result()
    checks = by_check(r)
    want = EXPECTED["findings"]
    assert set(checks) == set(want)
    for key, expected in want.items():
        c = checks[key]
        if key == "out_of_sequence":
            got = [[o["pred"], o["succ"], o["type"], o.get("predecessor_finishes_in_working_days")] for o in c["offenders"]]
        else:
            got = [o["task_code"] for o in c["offenders"]]
        assert got == expected, key
        assert c["count"] == len(expected)
    assert r["failed"] == 6 and r["warnings"] == 3 and r["passed"] == 0


def test_schedule_options_are_read():
    r = result()
    assert r["progress_handling"]["retained_logic"] is True
    assert r["progress_handling"]["progress_override"] is False
    assert r["progress_handling"]["mode"].startswith("Retained logic")
    oos = by_check(r)["out_of_sequence"]["offenders"]
    assert "I120 finishes, about 9 working days" in oos[0]["retained_logic_effect"]
    assert "retained_logic_effect" not in oos[1]  # SS link: no predecessor finish to wait for
    assert "retained_logic_effect" not in oos[2]  # the successor is already complete: no remaining work to hold


def test_clean_updates_pass_and_unknown_options_are_reported():
    r = server.check_update_integrity(str(ROOT / "examples" / "series" / "update-2.xer"))
    assert r["failed"] == 0 and r["warnings"] == 0 and r["passed"] == 9
    assert r["progress_handling"]["retained_logic"] is None and r["progress_handling"]["mode"].startswith("Unknown")


def test_offender_lists_are_capped():
    r = server.check_update_integrity(PATH, max_offenders=1)
    oos = by_check(r)["out_of_sequence"]
    assert oos["count"] == 3 and len(oos["offenders"]) == 1


def test_project_filter_and_errors():
    assert server.check_update_integrity(PATH, project_short_name="INTEGRITY")["failed"] == 6
    assert server.check_update_integrity(PATH, project_short_name="NOPE")["activities_checked"] == 0
    assert "not found" in server.check_update_integrity(str(ROOT / "nope.xer"))["error"]


def test_no_data_date_skips_date_checks():
    snap = {"tasks": [{"code": "A", "name": "A", "type": "TT_Task", "status": "TK_Active", "actual_start": "2027-02-15",
                       "actual_finish": None, "early_start": None, "early_finish": "2020-01-01", "percent_complete": None,
                       "remaining_days": None, "float_days": 0, "duration_days": 1}],
            "relations": [], "data_date": None, "project_names": ["X"], "sched_options": {}}
    c = by_check(integrity_check(snap))
    assert c["actual_after_data_date"]["count"] == 0 and c["forecast_in_the_past"]["count"] == 0
