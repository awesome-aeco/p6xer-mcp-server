"""Pure analysis helpers: schedule snapshots, DCMA 14-point assessment and schedule comparison.

These functions work on plain dictionaries so they can be tested without parsing a file.
A snapshot is built from a parsed XER by :func:`build_snapshot`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

DATE_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d")

# Constraint types treated as "hard" by the DCMA assessment: mandatory start/finish,
# start/finish on, and start/finish on or before. "On or after" and ALAP are soft.
HARD_CONSTRAINTS = {
    "CS_MANDSTART", "CS_MANDFIN", "CS_MSO", "CS_MEO", "CS_MSOB", "CS_MEOB",
}
NON_DURATION_TYPES = {"TT_Mile", "TT_FinMile", "TT_LOE", "TT_WBS"}
DEFAULT_DAY_HOURS = 8.0


# ── dates ─────────────────────────────────────────────────────────────────────

def parse_date(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    return None


def working_days_between(start: datetime, end: datetime) -> int:
    """Whole Monday-Friday days from start to end (negative if end < start).

    This is an approximation: it ignores project calendars and holidays.
    """
    lo, hi, sign = start.date(), end.date(), 1
    if hi < lo:
        lo, hi, sign = hi, lo, -1
    count, d = 0, lo
    while d < hi:
        d += timedelta(days=1)
        if d.weekday() < 5:
            count += 1
    return sign * count


# ── snapshot ──────────────────────────────────────────────────────────────────

def _f(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def build_snapshot(xer, project_ids: set | None = None) -> dict:
    """Convert a parsed Reader into plain data.

    Uses list attributes of the parser collections instead of iterating the collections,
    because the relationship and resource collections are one-shot iterators.
    """
    # Accept the server's tuple wrapper (safe to loop repeatedly, and shared by the parse cache)
    # or a raw Reader (whose collections are one-shot, so read the backing lists once).
    if hasattr(xer, "raw"):
        calendars, all_tasks = xer.calendars, xer.activities
        all_relations, taskrsrc, all_projects = xer.relations, xer.activityresources, xer.projects
    else:
        calendars = getattr(xer.calendars, "_calendars", [])
        all_tasks = xer.activities.activities
        all_relations = getattr(xer.relations, "task_pred", [])
        taskrsrc = getattr(xer.activityresources, "_taskrsrc", [])
        all_projects = list(xer.projects)
    cal_hours = {}
    for c in calendars:
        if getattr(c, "day_hr_cnt", None):
            cal_hours[c.clndr_id] = float(c.day_hr_cnt)

    raw_tasks = list(all_tasks)
    if project_ids is not None:
        raw_tasks = [t for t in raw_tasks if getattr(t, "proj_id", None) in project_ids]
    ids = {t.task_id for t in raw_tasks}
    code_by_id = {t.task_id: t.task_code for t in raw_tasks}

    rsrc_tasks = {getattr(tr, "task_id", None) for tr in taskrsrc}

    tasks = []
    for t in raw_tasks:
        day_h = cal_hours.get(getattr(t, "clndr_id", None), DEFAULT_DAY_HOURS)
        dur_h = _f(getattr(t, "target_drtn_hr_cnt", None))
        tf_h = _f(getattr(t, "total_float_hr_cnt", None))
        tasks.append({
            "task_id": t.task_id,
            "code": t.task_code,
            "name": t.task_name,
            "type": t.task_type,
            "status": t.status_code,
            "duration_days": None if dur_h is None else round(dur_h / day_h, 2),
            "float_days": None if tf_h is None else round(tf_h / day_h, 2),
            "constraint": getattr(t, "cstr_type", None),
            "early_start": getattr(t, "early_start_date", None),
            "early_finish": getattr(t, "early_end_date", None),
            "actual_start": getattr(t, "act_start_date", None),
            "actual_finish": getattr(t, "act_end_date", None),
            "target_start": getattr(t, "target_start_date", None),
            "target_finish": getattr(t, "target_end_date", None),
            "has_resource": t.task_id in rsrc_tasks,
        })

    relations = []
    for r in all_relations:
        if r.task_id in ids and r.pred_task_id in ids:
            relations.append({
                "pred": code_by_id[r.pred_task_id],
                "succ": code_by_id[r.task_id],
                "type": r.pred_type,
                "lag_days": round((r.lag_hr_cnt or 0.0) / DEFAULT_DAY_HOURS, 2),
            })

    projects = []
    for p in all_projects:
        if project_ids is None or p.proj_id in project_ids:
            projects.append(p)
    data_date = None
    for p in projects:
        d = parse_date(getattr(p, "last_recalc_date", None))
        if d and (data_date is None or d > data_date):
            data_date = d
    finish = max((t["early_finish"] for t in tasks if t["early_finish"]), default=None)
    return {
        "tasks": tasks,
        "relations": relations,
        "data_date": data_date,
        "project_finish": finish,
        "project_names": [getattr(p, "proj_short_name", None) for p in projects],
    }


# ── DCMA 14-point ─────────────────────────────────────────────────────────────

def _metric(num, name, value, unit, threshold, direction, offenders, note="", status=None):
    if status is None:
        if value is None:
            status = "not_evaluated"
        elif direction == "max":
            status = "pass" if value <= threshold else "fail"
        else:
            status = "pass" if value >= threshold else "fail"
    return {
        "number": num, "name": name, "value": value, "unit": unit,
        "threshold": threshold, "rule": {"max": "at most", "min": "at least", None: ""}[direction],
        "status": status, "offender_count": len(offenders), "offenders": offenders, "note": note,
    }


def _pct(n, d):
    return round(100.0 * n / d, 1) if d else 0.0


def dcma14(snap: dict, high_float_days: float = 44, high_duration_days: float = 44,
           max_offenders: int = 25) -> dict:
    tasks, rels, dd = snap["tasks"], snap["relations"], snap["data_date"]
    by_code = {t["code"]: t for t in tasks}
    # Level-of-effort and WBS summary activities are excluded; completed work is excluded from most metrics.
    real = [t for t in tasks if t["type"] not in ("TT_LOE", "TT_WBS")]
    inc = [t for t in real if t["status"] != "TK_Complete"]
    inc_codes = {t["code"] for t in inc}
    inc_rels = [r for r in rels if r["succ"] in inc_codes]

    def ref(t, **extra):
        d = {"task_code": t["code"], "task_name": t["name"]}
        d.update(extra)
        return d

    has_pred = {r["succ"] for r in rels}
    has_succ = {r["pred"] for r in rels}
    metrics = []

    # 1 Logic
    bad = [ref(t) for t in inc
           if (t["code"] not in has_pred and t["type"] != "TT_Mile")
           or (t["code"] not in has_succ and t["type"] not in ("TT_Mile", "TT_FinMile"))]
    metrics.append(_metric(1, "Logic (missing predecessor or successor)", _pct(len(bad), len(inc)), "% of incomplete activities", 5, "max", bad[:max_offenders]))
    # 2 Leads
    leads = [{"pred": r["pred"], "succ": r["succ"], "type": r["type"], "lag_days": r["lag_days"]} for r in inc_rels if r["lag_days"] < 0]
    metrics.append(_metric(2, "Leads (negative lag)", len(leads), "relationships", 0, "max", leads[:max_offenders]))
    # 3 Lags
    lags = [{"pred": r["pred"], "succ": r["succ"], "type": r["type"], "lag_days": r["lag_days"]} for r in inc_rels if r["lag_days"] > 0]
    metrics.append(_metric(3, "Lags (positive lag)", _pct(len(lags), len(inc_rels)), "% of relationships", 5, "max", lags[:max_offenders]))
    # 4 Relationship types
    fs = [r for r in inc_rels if r["type"] == "PR_FS"]
    non_fs = [{"pred": r["pred"], "succ": r["succ"], "type": r["type"]} for r in inc_rels if r["type"] != "PR_FS"]
    metrics.append(_metric(4, "Relationship types (finish-to-start share)", _pct(len(fs), len(inc_rels)) if inc_rels else None, "% of relationships", 90, "min", non_fs[:max_offenders]))
    # 5 Hard constraints
    hard = [ref(t, constraint=t["constraint"]) for t in inc if t["constraint"] in HARD_CONSTRAINTS]
    metrics.append(_metric(5, "Hard constraints", _pct(len(hard), len(inc)), "% of incomplete activities", 5, "max", hard[:max_offenders]))
    # 6 High float
    hf = [ref(t, float_days=t["float_days"]) for t in inc if t["float_days"] is not None and t["float_days"] > high_float_days]
    metrics.append(_metric(6, f"High float (> {high_float_days:g} working days)", _pct(len(hf), len(inc)), "% of incomplete activities", 5, "max", hf[:max_offenders]))
    # 7 Negative float
    nf = [ref(t, float_days=t["float_days"]) for t in inc if t["float_days"] is not None and t["float_days"] < 0]
    metrics.append(_metric(7, "Negative float", len(nf), "activities", 0, "max", nf[:max_offenders]))
    # 8 High duration
    dur_pool = [t for t in inc if t["type"] not in NON_DURATION_TYPES]
    hd = [ref(t, duration_days=t["duration_days"]) for t in dur_pool if t["duration_days"] is not None and t["duration_days"] > high_duration_days]
    metrics.append(_metric(8, f"High duration (> {high_duration_days:g} working days)", _pct(len(hd), len(dur_pool)), "% of incomplete non-milestone activities", 5, "max", hd[:max_offenders]))
    # 9 Invalid dates
    if dd is None:
        metrics.append(_metric(9, "Invalid dates", None, "activities", 0, "max", [], "No data date (last recalc date) in the file."))
    else:
        inv = []
        for t in real:
            if t["status"] == "TK_NotStart" and t["early_start"] and t["early_start"] < dd:
                inv.append(ref(t, issue="forecast start before data date"))
            elif t["status"] == "TK_Active" and t["actual_start"] and t["actual_start"] > dd:
                inv.append(ref(t, issue="actual start after data date"))
            elif t["status"] == "TK_Complete" and t["actual_finish"] and t["actual_finish"] > dd:
                inv.append(ref(t, issue="actual finish after data date"))
        metrics.append(_metric(9, "Invalid dates", len(inv), "activities", 0, "max", inv[:max_offenders]))
    # 10 Resources
    res_pool = [t for t in inc if t["type"] not in NON_DURATION_TYPES and (t["duration_days"] or 0) > 0]
    nr = [ref(t) for t in res_pool if not t["has_resource"]]
    metrics.append(_metric(10, "Resources (no resource assignment)", _pct(len(nr), len(res_pool)), "% of incomplete tasks with duration", None, None, nr[:max_offenders],
                           "Informational. The DCMA assessment reports this value and sets no pass/fail limit.", status="info"))
    # 11 Missed tasks, 14 BEI: target dates stand in for the baseline
    approx = "Uses the target dates stored in the XER as the baseline, not a separate baseline project."
    if dd is None or not any(t["target_finish"] for t in real):
        metrics.append(_metric(11, "Missed tasks", None, "% of tasks due", 5, "max", [], "Needs a data date and target dates."))
        metrics.append(_metric(14, "Baseline execution index (BEI)", None, "ratio", 0.95, "min", [], "Needs a data date and target dates."))
    else:
        due = [t for t in real if t["target_finish"] and t["target_finish"] <= dd]
        missed = [ref(t, target_finish=str(t["target_finish"]), actual_finish=str(t["actual_finish"]) if t["actual_finish"] else None)
                  for t in due if t["status"] != "TK_Complete" or (t["actual_finish"] and t["actual_finish"] > t["target_finish"])]
        metrics.append(_metric(11, "Missed tasks", _pct(len(missed), len(due)) if due else 0.0, "% of tasks due", 5, "max", missed[:max_offenders], approx))
        done = [t for t in real if t["status"] == "TK_Complete" and t["actual_finish"] and t["actual_finish"] <= dd]
        bei = round(len(done) / len(due), 2) if due else None
        metrics.append(_metric(14, "Baseline execution index (BEI)", bei, "ratio", 0.95, "min", [], approx))
    # 12 Critical path test
    metrics.append(_metric(12, "Critical path test", None, "", None, None, [],
                           "Needs a schedule recalculation with an injected delay. This server does not run a scheduling engine.", status="not_evaluated"))
    # 13 CPLI
    cpli_note = "Approximation: path length is Monday-Friday days from the data date to the latest early finish; float is the smallest total float of incomplete activities. Calendars and holidays are ignored."
    floats = [t["float_days"] for t in inc if t["float_days"] is not None]
    if dd is None or snap["project_finish"] is None or not floats:
        metrics.append(_metric(13, "Critical path length index (CPLI)", None, "ratio", 0.95, "min", [], "Needs a data date, early finish dates and float values."))
    else:
        cpl = working_days_between(dd, snap["project_finish"])
        if cpl <= 0:
            metrics.append(_metric(13, "Critical path length index (CPLI)", None, "ratio", 0.95, "min", [], "Project finish is not after the data date."))
        else:
            metrics.append(_metric(13, "Critical path length index (CPLI)", round((cpl + min(floats)) / cpl, 2), "ratio", 0.95, "min", [], cpli_note))
    metrics.sort(key=lambda m: m["number"])

    judged = [m for m in metrics if m["status"] in ("pass", "fail")]
    return {
        "project_names": snap["project_names"],
        "data_date": str(dd) if dd else None,
        "incomplete_activities": len(inc),
        "relationships_to_incomplete": len(inc_rels),
        "passed": sum(1 for m in judged if m["status"] == "pass"),
        "failed": sum(1 for m in judged if m["status"] == "fail"),
        "not_evaluated": [m["number"] for m in metrics if m["status"] == "not_evaluated"],
        "metrics": metrics,
        "caveats": [
            "Working-day figures use an 8-hour day from the activity calendar; date arithmetic ignores holidays.",
            "Metrics 11, 13 and 14 are approximations (see each note). Metric 12 is not evaluated.",
            "Hard constraints: " + ", ".join(sorted(HARD_CONSTRAINTS)) + ".",
        ],
    }


# ── comparison ────────────────────────────────────────────────────────────────

def _shift_days(a: datetime | None, b: datetime | None) -> int | None:
    if a is None or b is None:
        return None
    return (b.date() - a.date()).days


def compare_snapshots(old: dict, new: dict, max_items: int = 50) -> dict:
    o = {t["code"]: t for t in old["tasks"]}
    n = {t["code"]: t for t in new["tasks"]}
    added = [{"task_code": c, "task_name": n[c]["name"], "duration_days": n[c]["duration_days"]} for c in n if c not in o]
    removed = [{"task_code": c, "task_name": o[c]["name"], "duration_days": o[c]["duration_days"]} for c in o if c not in n]

    changed = []
    for c in n:
        if c not in o:
            continue
        a, b = o[c], n[c]
        diff = {}
        for key in ("name", "status", "duration_days", "float_days", "constraint"):
            if a[key] != b[key]:
                diff[key] = {"from": a[key], "to": b[key]}
        s = _shift_days(a["early_start"], b["early_start"])
        f = _shift_days(a["early_finish"], b["early_finish"])
        if s:
            diff["early_start_shift_days"] = s
        if f:
            diff["early_finish_shift_days"] = f
        if diff:
            changed.append({"task_code": c, "task_name": b["name"], "changes": diff})

    ro = {(r["pred"], r["succ"]): r for r in old["relations"]}
    rn = {(r["pred"], r["succ"]): r for r in new["relations"]}
    rel_added = [dict(r) for k, r in rn.items() if k not in ro]
    rel_removed = [dict(r) for k, r in ro.items() if k not in rn]
    rel_changed = []
    for k, r in rn.items():
        if k in ro and (ro[k]["type"] != r["type"] or ro[k]["lag_days"] != r["lag_days"]):
            rel_changed.append({"pred": k[0], "succ": k[1],
                                "from": {"type": ro[k]["type"], "lag_days": ro[k]["lag_days"]},
                                "to": {"type": r["type"], "lag_days": r["lag_days"]}})

    def critical(m):
        return {c for c, t in m.items() if t["status"] != "TK_Complete" and t["float_days"] is not None and t["float_days"] <= 0}

    co, cn = critical(o), critical(n)
    finish_shift = _shift_days(old["project_finish"], new["project_finish"])
    worst = sorted(
        (x for x in changed if "float_days" in x["changes"] and x["changes"]["float_days"]["from"] is not None and x["changes"]["float_days"]["to"] is not None),
        key=lambda x: x["changes"]["float_days"]["to"] - x["changes"]["float_days"]["from"])[:10]

    def cut(lst):
        return lst[:max_items]

    return {
        "summary": {
            "old_data_date": str(old["data_date"]) if old["data_date"] else None,
            "new_data_date": str(new["data_date"]) if new["data_date"] else None,
            "old_project_finish": str(old["project_finish"]) if old["project_finish"] else None,
            "new_project_finish": str(new["project_finish"]) if new["project_finish"] else None,
            "project_finish_shift_calendar_days": finish_shift,
            "activities_old": len(o), "activities_new": len(n),
            "added": len(added), "removed": len(removed), "changed": len(changed),
            "relationships_added": len(rel_added), "relationships_removed": len(rel_removed),
            "relationships_changed": len(rel_changed),
            "critical_activities_old": len(co), "critical_activities_new": len(cn),
        },
        "activities_added": cut(added),
        "activities_removed": cut(removed),
        "activities_changed": cut(changed),
        "relationships_added": cut(rel_added),
        "relationships_removed": cut(rel_removed),
        "relationships_changed": cut(rel_changed),
        "entered_critical_path": sorted(cn - co),
        "left_critical_path": sorted(co - cn),
        "largest_float_losses": worst,
        "note": "Activities are matched on activity code. Lists are limited to max_items entries.",
    }
