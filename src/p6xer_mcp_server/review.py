"""One-call review of an update against the one before it: is it sound, and what changed.

Combines three analyses that already exist (update integrity, DCMA 14-point and the old-to-new comparison
with slip analysis, plus the two-point trend) into one answer small enough for a single tool response.
Nothing here recalculates a schedule; it reads the stored dates, like the tools it builds on.
"""
from __future__ import annotations

import json

from p6xer_mcp_server.analysis import compare_snapshots, dcma14, integrity_check, trend_series

TOP = 5  # offenders and drivers shown per item; the individual tools list more
BUDGET_CHARS = 20_000  # about 6k tokens of JSON, well inside the 10k-token response cap


def _day(v):
    return str(v)[:10] if v else None


def review_update(old: dict, new: dict, top: int = TOP) -> dict:
    """Build the review with `top` items per list; if that is over the budget, halve `top` until it fits."""
    top = max(1, int(top))
    asked = top
    while True:
        result = _review(old, new, top)
        if len(json.dumps(result, indent=2, default=str)) <= BUDGET_CHARS or top == 1:
            break
        top = max(1, top // 2)
    if top != asked:
        result["lists_trimmed_to"] = top
    return result


def _review(old: dict, new: dict, top: int) -> dict:
    cmp = compare_snapshots(old, new, max_items=top)
    slip = cmp["slip_analysis"]
    summ = cmp["summary"]
    integ = integrity_check(new, max_offenders=top)
    d_old, d_new = dcma14(old, max_offenders=0), dcma14(new, max_offenders=top)
    trend = trend_series([("old", old), ("new", new)], milestone_limit=top)
    row_old, row_new = trend["updates"]

    # Verdict: only things that make the update itself unreliable count as "not sound".
    errors, attention = [], []
    if old["data_date"] and new["data_date"] and new["data_date"] <= old["data_date"]:
        errors.append(f"The new file's data date ({_day(new['data_date'])}) is not later than the old file's ({_day(old['data_date'])}); "
                      "these may be the wrong files or in the wrong order.")
    if old["project_names"] != new["project_names"]:
        attention.append(f"Project names differ ({', '.join(map(str, old['project_names']))} vs {', '.join(map(str, new['project_names']))}); "
                         "activities are matched on activity code, so check these are the same project.")
    for c in integ["checks"]:
        if c["status"] == "fail":
            errors.append(f"{c['name']}: {c['count']}.")
        elif c["status"] == "warn":
            attention.append(f"{c['name']}: {c['count']}.")
    old_status = {m["number"]: m["status"] for m in d_old["metrics"]}
    newly_failing = [m for m in d_new["metrics"] if m["status"] == "fail" and old_status.get(m["number"]) != "fail"]
    for m in newly_failing:
        attention.append(f"DCMA #{m['number']} {m['name']} now fails ({m['value']} {m['unit']}); it did not before.")
    if d_new["failed"] and not newly_failing:
        attention.append(f"DCMA: {d_new['failed']} metric(s) fail, no worse than before.")
    verdict = "not_sound" if errors else ("needs_attention" if attention else "sound")

    shift = summ["project_finish_shift_calendar_days"]
    result = {
        "verdict": verdict,
        "verdict_reasons": errors + attention,
        "projects": new["project_names"],
        "finish": {
            "old": summ["old_project_finish"] and summ["old_project_finish"][:10],
            "new": summ["new_project_finish"] and summ["new_project_finish"][:10],
            "shift_calendar_days": shift,
            "shift_working_days": slip["finish_shift_working_days"],
            "old_data_date": summ["old_data_date"] and summ["old_data_date"][:10],
            "new_data_date": summ["new_data_date"] and summ["new_data_date"][:10],
        },
        "what_changed": {
            "activities": {"old": summ["activities_old"], "new": summ["activities_new"], "added": summ["added"],
                           "removed": summ["removed"], "changed": summ["changed"]},
            "added_examples": [a["task_code"] for a in cmp["activities_added"]],
            "removed_examples": [a["task_code"] for a in cmp["activities_removed"]],
            "relationships": {"added": summ["relationships_added"], "removed": summ["relationships_removed"],
                              "changed": summ["relationships_changed"]},
            "slip_drivers": [{k: d[k] for k in ("task_code", "task_name", "cause", "effect_working_days", "on_new_driving_path")}
                             for d in slip["drivers"][:top]],
            "drivers_total": slip["drivers_total"],
            "explained_working_days": slip["explained_working_days"],
            "unexplained_working_days": slip["unexplained_working_days"],
            "unexplained_likely_from": slip["unexplained_likely_from"],
            "driving_path_now": slip["new_driving_path"],
            "driving_path_changed": slip["path_changed"],
            "entered_critical_path": cmp["entered_critical_path"][:top * 2],
            "left_critical_path": cmp["left_critical_path"][:top * 2],
            "largest_float_losses": [{"task_code": x["task_code"], "task_name": x["task_name"],
                                      "float_days": x["changes"]["float_days"]} for x in cmp["largest_float_losses"][:top]],
        },
        "update_quality": {
            "progress_handling": integ["progress_handling"]["mode"],
            "integrity_failed": integ["failed"], "integrity_warnings": integ["warnings"],
            "problems": [{"check": c["name"], "status": c["status"], "count": c["count"], "examples": c["offenders"][:top]}
                         for c in integ["checks"] if c["status"] != "pass"],
            "dcma": {
                "old": {"passed": d_old["passed"], "failed": d_old["failed"]},
                "new": {"passed": d_new["passed"], "failed": d_new["failed"], "not_evaluated": d_new["not_evaluated"]},
                "failing_now": [{"number": m["number"], "name": m["name"], "value": m["value"], "unit": m["unit"],
                                 "threshold": m["threshold"], "examples": m["offenders"][:top]}
                                for m in d_new["metrics"] if m["status"] == "fail"],
                "newly_failing": [m["number"] for m in newly_failing],
                "newly_passing": [m["number"] for m in d_new["metrics"]
                                  if m["status"] == "pass" and old_status.get(m["number"]) == "fail"],
            },
        },
        "trend": {
            "old": {k: row_old[k] for k in ("data_date", "project_finish", "percent_complete_by_count", "critical", "negative_float", "average_float_days")},
            "new": {k: row_new[k] for k in ("data_date", "project_finish", "percent_complete_by_count", "critical", "negative_float", "average_float_days")},
            "float_eroded_activities": row_new["float_eroded_activities"],
            "milestones_moved": [m for m in trend["milestones"] if m["total_shift_days"]][:top],
        },
        "caveats": [
            "Follows the dates, float and statuses stored in the files; nothing is recalculated.",
            "Working days are Monday to Friday and ignore holidays; the driving path stops at started work.",
            "Activities are matched on activity code. Lists show the first few items; the individual tools "
            "(compare_xer_files, check_update_integrity, run_dcma_14_assessment) list more.",
        ],
    }
    return result
