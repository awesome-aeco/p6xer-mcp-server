"""Unit tests for the DCMA 14-point assessment and schedule comparison (no XER parsing)."""

from datetime import datetime

from p6xer_mcp_server.analysis import (
    compare_snapshots,
    dcma14,
    parse_date,
    working_days_between,
)

DD = datetime(2027, 3, 1)


def task(code, **kw):
    base = {
        "task_id": code, "code": code, "name": code, "type": "TT_Task", "status": "TK_NotStart",
        "duration_days": 5.0, "float_days": 0.0, "constraint": None,
        "early_start": datetime(2027, 3, 2), "early_finish": datetime(2027, 3, 8),
        "actual_start": None, "actual_finish": None,
        "target_start": datetime(2027, 3, 2), "target_finish": datetime(2027, 3, 8),
        "has_resource": True,
    }
    base.update(kw)
    return base


def rel(pred, succ, type_="PR_FS", lag=0.0):
    return {"pred": pred, "succ": succ, "type": type_, "lag_days": lag}


def snap(tasks, rels, dd=DD):
    finish = max((t["early_finish"] for t in tasks if t["early_finish"]), default=None)
    return {"tasks": tasks, "relations": rels, "data_date": dd, "project_finish": finish, "project_names": ["T"]}


def metric(result, number):
    return next(m for m in result["metrics"] if m["number"] == number)


def test_working_days_skip_weekends():
    assert working_days_between(datetime(2027, 3, 1), datetime(2027, 3, 8)) == 5  # Mon to Mon
    assert working_days_between(datetime(2027, 3, 5), datetime(2027, 3, 8)) == 1  # Fri to Mon
    assert working_days_between(datetime(2027, 3, 8), datetime(2027, 3, 1)) == -5
    assert working_days_between(datetime(2027, 3, 1), datetime(2027, 3, 1)) == 0


def test_parse_date_formats():
    assert parse_date("2027-03-01 08:00") == datetime(2027, 3, 1, 8)
    assert parse_date("2027-03-01") == datetime(2027, 3, 1)
    assert parse_date("") is None and parse_date(None) is None and parse_date("junk") is None


def test_logic_leads_lags_and_relationship_types():
    tasks = [task("A", type="TT_Mile", duration_days=0), task("B"), task("C"), task("D", type="TT_FinMile", duration_days=0)]
    rels = [rel("A", "B"), rel("B", "C", "PR_SS", 3.0), rel("C", "D", lag=-2.0)]
    r = dcma14(snap(tasks, rels))
    assert metric(r, 1)["offender_count"] == 0
    assert metric(r, 2)["value"] == 1 and metric(r, 2)["status"] == "fail"
    assert metric(r, 3)["offender_count"] == 1
    assert metric(r, 4)["value"] == round(100 * 2 / 3, 1)


def test_missing_predecessor_and_successor_are_found():
    tasks = [task("A"), task("B"), task("C")]
    r = dcma14(snap(tasks, [rel("A", "B")]))
    codes = {o["task_code"] for o in metric(r, 1)["offenders"]}
    assert codes == {"A", "B", "C"}  # A has no predecessor, B no successor, C neither


def test_completed_activities_are_excluded():
    tasks = [task("A", status="TK_Complete", actual_start=datetime(2027, 2, 1), actual_finish=datetime(2027, 2, 5)), task("B")]
    r = dcma14(snap(tasks, [rel("A", "B")]))
    assert r["incomplete_activities"] == 1


def test_hard_constraints_float_and_duration():
    tasks = [
        task("A", constraint="CS_MANDFIN"),
        task("B", constraint="CS_MSOA"),  # soft
        task("C", float_days=60.0),
        task("D", float_days=-3.0),
        task("E", duration_days=50.0),
    ]
    r = dcma14(snap(tasks, []))
    assert [o["task_code"] for o in metric(r, 5)["offenders"]] == ["A"]
    assert [o["task_code"] for o in metric(r, 6)["offenders"]] == ["C"]
    assert [o["task_code"] for o in metric(r, 7)["offenders"]] == ["D"]
    assert [o["task_code"] for o in metric(r, 8)["offenders"]] == ["E"]


def test_thresholds_are_configurable():
    tasks = [task("A", float_days=30.0), task("B", duration_days=30.0)]
    r = dcma14(snap(tasks, []), high_float_days=20, high_duration_days=20)
    assert metric(r, 6)["offender_count"] == 1 and metric(r, 8)["offender_count"] == 1


def test_invalid_dates_need_a_data_date():
    tasks = [task("A", early_start=datetime(2027, 2, 1))]
    assert metric(dcma14(snap(tasks, [])), 9)["offender_count"] == 1
    assert metric(dcma14(snap(tasks, [], dd=None)), 9)["status"] == "not_evaluated"


def test_resources_metric_is_informational():
    tasks = [task("A", has_resource=False), task("B", has_resource=True)]
    m = metric(dcma14(snap(tasks, [])), 10)
    assert m["status"] == "info" and m["value"] == 50.0


def test_missed_tasks_and_bei():
    due_done = task("A", status="TK_Complete", target_finish=datetime(2027, 2, 10),
                    actual_start=datetime(2027, 2, 1), actual_finish=datetime(2027, 2, 9))
    due_open = task("B", target_finish=datetime(2027, 2, 20))
    future = task("C", target_finish=datetime(2027, 4, 1))
    r = dcma14(snap([due_done, due_open, future], []))
    assert metric(r, 11)["value"] == 50.0
    assert metric(r, 14)["value"] == 0.5 and metric(r, 14)["status"] == "fail"


def test_critical_path_test_is_never_evaluated():
    r = dcma14(snap([task("A")], []))
    assert metric(r, 12)["status"] == "not_evaluated"
    assert 12 in r["not_evaluated"]


def test_cpli_drops_with_negative_float():
    ok = dcma14(snap([task("A", float_days=0.0, early_finish=datetime(2027, 4, 1))], []))
    bad = dcma14(snap([task("A", float_days=-10.0, early_finish=datetime(2027, 4, 1))], []))
    assert metric(ok, 13)["value"] == 1.0
    assert metric(bad, 13)["value"] < 0.95 and metric(bad, 13)["status"] == "fail"


def test_all_fourteen_metrics_are_reported():
    r = dcma14(snap([task("A")], []))
    assert [m["number"] for m in r["metrics"]] == list(range(1, 15))


def test_compare_reports_all_change_kinds():
    old = snap([task("A"), task("B", float_days=10.0), task("C")], [rel("A", "B"), rel("B", "C")])
    new = snap(
        [task("A"), task("B", float_days=-2.0, duration_days=9.0, early_finish=datetime(2027, 3, 15)), task("D")],
        [rel("A", "B", "PR_SS", 2.0), rel("B", "D")],
    )
    c = compare_snapshots(old, new)
    assert [x["task_code"] for x in c["activities_added"]] == ["D"]
    assert [x["task_code"] for x in c["activities_removed"]] == ["C"]
    changed = {x["task_code"]: x["changes"] for x in c["activities_changed"]}
    assert changed["B"]["duration_days"] == {"from": 5.0, "to": 9.0}
    assert changed["B"]["early_finish_shift_days"] == 7
    assert c["relationships_changed"][0]["to"] == {"type": "PR_SS", "lag_days": 2.0}
    assert c["relationships_added"][0]["succ"] == "D" and c["relationships_removed"][0]["succ"] == "C"
    assert "B" in c["entered_critical_path"] or c["largest_float_losses"]
    assert c["summary"]["project_finish_shift_calendar_days"] == 7


def test_compare_identical_snapshots_is_empty():
    s = snap([task("A")], [])
    c = compare_snapshots(s, s)
    assert c["summary"]["changed"] == 0 and c["summary"]["added"] == 0 and c["summary"]["removed"] == 0
