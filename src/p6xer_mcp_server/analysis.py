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


def _flag(options: list, name: str):
    """True or False when every project's schedule options agree, None when absent, unreadable or mixed."""
    vals = {str(getattr(o, name, "")).strip().upper() for o in options}
    if vals == {"Y"}:
        return True
    if vals == {"N"}:
        return False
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
        sched_options = xer.schedoptions
    else:
        calendars = getattr(xer.calendars, "_calendars", [])
        all_tasks = xer.activities.activities
        all_relations = getattr(xer.relations, "task_pred", [])
        taskrsrc = getattr(xer.activityresources, "_taskrsrc", [])
        all_projects = list(xer.projects)
        sched_options = getattr(getattr(xer, "scheduleoptions", None), "_schoptions", [])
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
            "percent_complete": _f(getattr(t, "phys_complete_pct", None)),
            "remaining_days": None if _f(getattr(t, "remain_drtn_hr_cnt", None)) is None
            else round(_f(t.remain_drtn_hr_cnt) / day_h, 2),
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
    chosen = {str(p.proj_id) for p in projects}  # option rows carry the project id as text
    opts = [o for o in sched_options if str(getattr(o, "proj_id", "")) in chosen]
    return {
        "tasks": tasks,
        "relations": relations,
        "sched_options": {
            "retained_logic": _flag(opts, "sched_retained_logic"),
            "progress_override": _flag(opts, "sched_progress_override"),
        },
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


SKIP_TYPES = ("TT_LOE", "TT_WBS")


def _start(t):
    return parse_date(t["actual_start"]) or parse_date(t["early_start"])


def _finish(t):
    return parse_date(t["actual_finish"]) or parse_date(t["early_finish"])


def _add_working_days(d: datetime, n: float) -> datetime:
    """Move d by n Monday-Friday days (negative moves back). Fractions are rounded to whole days."""
    n = int(round(n))
    step = 1 if n >= 0 else -1
    while n:
        d += timedelta(days=step)
        if d.weekday() < 5:
            n -= step
    return d


def driving_path(snap: dict, max_len: int = 60) -> list[str]:
    """Activity codes on the longest chain that sets the project finish, in order.

    Starts at the activity with the latest finish and walks back along the relationship that fixes each
    activity's date: the predecessor whose constraint date (its start or finish plus the lag, as the link type
    says) is the latest and lands within one working day of the successor's date. The walk stops at the first
    activity that has started, because its dates are actuals, not driven by its predecessors. Level-of-effort
    and WBS summary activities are ignored. Calendar-blind: it uses the dates stored in the file and
    Monday to Friday counting, so holidays can hide a link whose gap is longer than one working day.
    """
    by = {t["code"]: t for t in snap["tasks"] if t["type"] not in SKIP_TYPES and _finish(t)}
    if not by:
        return []
    preds: dict[str, list[dict]] = {}
    for r in snap["relations"]:
        if r["succ"] in by and r["pred"] in by:
            preds.setdefault(r["succ"], []).append(r)
    cur = max(by.values(), key=lambda t: (_finish(t), _start(t) or _finish(t)))
    path, seen = [cur["code"]], {cur["code"]}
    while len(path) < max_len and cur["status"] == "TK_NotStart":
        best = None
        for r in preds.get(cur["code"], []):
            p = by[r["pred"]]
            kind = r["type"]
            from_date = (_finish(p) if kind in ("PR_FS", "PR_FF") else _start(p))
            to_date = (_start(cur) if kind in ("PR_FS", "PR_SS") else _finish(cur))
            if from_date is None or to_date is None:
                continue
            due = _add_working_days(from_date, r["lag_days"])
            gap = working_days_between(due, to_date)
            if gap > 1 or gap < 0 or p["code"] in seen:
                continue
            key = (-gap, due, -(p["float_days"] if p["float_days"] is not None else 0))
            if best is None or key > best[0]:
                best = (key, p)
        if best is None:
            break
        cur = best[1]
        path.append(cur["code"])
        seen.add(cur["code"])
    return path[::-1]


def slip_analysis(old: dict, new: dict, changed: list, rel_added: list, rel_removed: list, rel_changed: list,
                  max_drivers: int = 15) -> dict:
    """Rank what moved the project finish between two updates, using the new driving path.

    Each driver is a change on the old or new driving path: a duration change, an added or removed activity,
    a logic change on one of its links, a constraint change, or a status change. Only duration changes and
    added activities carry a number (working days of the activity's own calendar, taken as Monday to Friday
    for the total); logic, constraint and progress changes are listed without one because their effect depends
    on the network. Whatever the numbers do not explain is reported as unexplained, usually progress against the
    data date, lags and calendars.
    """
    o = {t["code"]: t for t in old["tasks"]}
    n = {t["code"]: t for t in new["tasks"]}
    p_old, p_new = driving_path(old), driving_path(new)
    on_path = set(p_old) | set(p_new)
    shift_cal = _shift_days(old["project_finish"], new["project_finish"])
    f_old, f_new = old["project_finish"], new["project_finish"]
    shift_wd = working_days_between(f_old, f_new) if f_old and f_new else None
    change_by_code = {c["task_code"]: c["changes"] for c in changed}

    drivers = []
    finished_old_path = 0
    for code in sorted(on_path):
        ch = change_by_code.get(code, {})
        base = {"task_code": code, "task_name": (n.get(code) or o.get(code))["name"],
                "on_new_driving_path": code in p_new, "on_old_driving_path": code in p_old}
        if code in n and code not in o:
            drivers.append({**base, "cause": "added_activity", "effect_working_days": n[code]["duration_days"],
                            "detail": "Activity is new and drives the finish."})
            continue
        if code in o and code not in n:
            drivers.append({**base, "cause": "removed_activity", "effect_working_days": -(o[code]["duration_days"] or 0),
                            "detail": "Activity was on the old driving path and is gone."})
            continue
        if "duration_days" in ch and ch["duration_days"]["from"] is not None and ch["duration_days"]["to"] is not None:
            delta = round(ch["duration_days"]["to"] - ch["duration_days"]["from"], 2)
            old_float = o[code]["float_days"]
            absorbed = 0.0
            if delta > 0 and code not in p_old and old_float is not None and old_float > 0:
                absorbed = round(min(delta, old_float), 2)  # float it had before the change absorbs part of the growth
            effect = round(delta - absorbed, 2) if delta > 0 else (delta if code in p_old else 0.0)
            detail = f"Duration {ch['duration_days']['from']} to {ch['duration_days']['to']} working days."
            if absorbed:
                detail += f" It had {old_float} days of float, which absorbed {absorbed}."
            drivers.append({**base, "cause": "duration_change", "effect_working_days": effect, "detail": detail})
        if "constraint" in ch:
            drivers.append({**base, "cause": "constraint_change", "effect_working_days": None,
                            "detail": f"Constraint {ch['constraint']['from']} to {ch['constraint']['to']}."})
        if "status" in ch:
            if code in p_new:
                drivers.append({**base, "cause": "progress", "effect_working_days": None,
                                "detail": f"Status {ch['status']['from']} to {ch['status']['to']}."})
            elif ch["status"]["to"] == "TK_Complete":
                finished_old_path += 1
    for r in rel_added:
        if r["succ"] in on_path:
            drivers.append({"task_code": r["succ"], "task_name": (n.get(r["succ"]) or {}).get("name"),
                            "on_new_driving_path": r["succ"] in p_new, "on_old_driving_path": r["succ"] in p_old,
                            "cause": "logic_added", "effect_working_days": None,
                            "detail": f"New {r['type']} link from {r['pred']} to {r['succ']}, lag {r['lag_days']} days."})
    for r in rel_removed:
        if r["succ"] in on_path:
            drivers.append({"task_code": r["succ"], "task_name": (n.get(r["succ"]) or o.get(r["succ"]) or {}).get("name"),
                            "on_new_driving_path": r["succ"] in p_new, "on_old_driving_path": r["succ"] in p_old,
                            "cause": "logic_removed", "effect_working_days": None,
                            "detail": f"{r['type']} link from {r['pred']} to {r['succ']} was removed."})
    for r in rel_changed:
        if r["succ"] in on_path:
            drivers.append({"task_code": r["succ"], "task_name": (n.get(r["succ"]) or {}).get("name"),
                            "on_new_driving_path": r["succ"] in p_new, "on_old_driving_path": r["succ"] in p_old,
                            "cause": "logic_changed", "effect_working_days": None,
                            "detail": f"Link {r['pred']} to {r['succ']}: {r['from']} to {r['to']}."})

    # Only the new path adds to the finish; changes on the old path are context when the path moved.
    explained = round(sum(d["effect_working_days"] for d in drivers
                          if d["effect_working_days"] is not None and d["on_new_driving_path"]), 2)
    drivers.sort(key=lambda d: (not d["on_new_driving_path"], d["effect_working_days"] is None,
                                -abs(d["effect_working_days"] or 0), d["task_code"]))
    unexplained = None if shift_wd is None else round(shift_wd - explained, 2)
    entered = [c for c in p_new if c not in p_old]
    # Work that finished since the old update leaves the path because it is done, not because the path moved.
    left = [c for c in p_old if c not in p_new and not (c in n and n[c]["status"] == "TK_Complete")]
    hints = []
    if unexplained:
        links = sorted({d["task_code"] for d in drivers if d["cause"].startswith("logic_") and d["on_new_driving_path"]})
        if links:
            hints.append("link changes on the driving path (" + ", ".join(links) + ")")
        if old["data_date"] and new["data_date"] and old["data_date"] != new["data_date"]:
            hints.append(f"progress against the data date ({str(old['data_date'])[:10]} to {str(new['data_date'])[:10]})")
        if any(d["cause"] == "constraint_change" for d in drivers):
            hints.append("constraint changes")
    return {
        "finish_shift_calendar_days": shift_cal,
        "finish_shift_working_days": shift_wd,
        "explained_working_days": explained,
        "unexplained_working_days": unexplained,
        "unexplained_likely_from": hints,
        "old_driving_path": p_old,
        "new_driving_path": p_new,
        "path_changed": bool(entered or left),
        "entered_driving_path": entered,
        "left_driving_path": left,
        "drivers": drivers[:max_drivers],
        "drivers_total": len(drivers),
        "completed_old_path_activities": finished_old_path,
        "note": ("Approximate and calendar-blind. Numbers are working-day changes in duration of activities on "
                 "the new driving path; the sum may differ from the finish shift because of progress against the "
                 "data date, lags, constraints and calendars (the unexplained part). "
                 "The driving path follows the dates stored in the file, not a recalculation."),
    }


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
        "slip_analysis": slip_analysis(old, new, changed, rel_added, rel_removed, rel_changed),
        "note": "Activities are matched on activity code. Lists are limited to max_items entries.",
    }


# ── trend over a series of updates ───────────────────────────────────────────────────────────────────────────

MILESTONE_TYPES = ("TT_Mile", "TT_FinMile")


def trend_row(label: str, snap: dict) -> dict:
    """One update's headline numbers for the trend series."""
    real = [t for t in snap["tasks"] if t["type"] not in SKIP_TYPES]
    inc = [t for t in real if t["status"] != "TK_Complete"]
    floats = [t["float_days"] for t in inc if t["float_days"] is not None]
    dcma = dcma14(snap, max_offenders=0)
    return {
        "file": label,
        "data_date": str(snap["data_date"])[:10] if snap["data_date"] else None,
        "project_finish": str(snap["project_finish"])[:10] if snap["project_finish"] else None,
        "activities": len(real),
        "percent_complete_by_count": _pct(len(real) - len(inc), len(real)),
        "critical": sum(1 for t in inc if t["float_days"] is not None and t["float_days"] <= 0),
        "negative_float": sum(1 for t in inc if t["float_days"] is not None and t["float_days"] < 0),
        "average_float_days": round(sum(floats) / len(floats), 1) if floats else None,
        "dcma_passed": dcma["passed"], "dcma_failed": dcma["failed"],
        "dcma_values": {m["number"]: m["value"] for m in dcma["metrics"]},
    }


def trend_series(items: list[tuple[str, dict]], milestone_limit: int = 10, erosion_days: float = 5.0) -> dict:
    """Trend over updates already sorted by data date. items = [(file label, snapshot)]."""
    rows = [trend_row(label, snap) for label, snap in items]
    first_finish = parse_date(rows[0]["project_finish"]) if rows else None
    prev_finish = None
    prev_snap = None
    for row, (_, snap) in zip(rows, items):
        fin = parse_date(row["project_finish"])
        row["finish_drift_vs_previous_days"] = (fin.date() - prev_finish.date()).days if fin and prev_finish else None
        row["finish_drift_vs_first_days"] = (fin.date() - first_finish.date()).days if fin and first_finish else None
        if prev_snap is not None:
            before = {t["code"]: t for t in prev_snap["tasks"]}
            row["float_eroded_activities"] = sum(
                1 for t in snap["tasks"]
                if t["code"] in before and t["status"] != "TK_Complete" and t["type"] not in SKIP_TYPES
                and t["float_days"] is not None and before[t["code"]]["float_days"] is not None
                and before[t["code"]]["float_days"] - t["float_days"] >= erosion_days)
        else:
            row["float_eroded_activities"] = None
        prev_finish, prev_snap = fin or prev_finish, snap

    series: dict[str, dict] = {}
    for i, (_, snap) in enumerate(items):
        for t in snap["tasks"]:
            if t["type"] in MILESTONE_TYPES and _finish(t):
                series.setdefault(t["code"], {"name": t["name"], "dates": {}})["dates"][i] = _finish(t)
    milestones = []
    for code, m in series.items():
        idx = sorted(m["dates"])
        moves = [(m["dates"][b].date() - m["dates"][a].date()).days for a, b in zip(idx, idx[1:])]
        milestones.append({
            "task_code": code, "task_name": m["name"], "seen_in_updates": len(idx),
            "first_finish": str(m["dates"][idx[0]])[:10], "last_finish": str(m["dates"][idx[-1]])[:10],
            "total_shift_days": (m["dates"][idx[-1]].date() - m["dates"][idx[0]].date()).days,
            "largest_single_update_shift_days": max(moves, key=abs) if moves else 0,
        })
    milestones.sort(key=lambda m: (-abs(m["total_shift_days"]), m["task_code"]))
    return {"updates": rows, "milestones": milestones[:milestone_limit], "milestones_total": len(milestones)}


# ── update integrity ──────────────────────────────────────────────────────────────────────────────────────────

def _day(d):
    return d.date() if d else None


def integrity_check(snap: dict, max_offenders: int = 25) -> dict:
    """Checks that a progressed schedule update is internally consistent: progress against logic (out-of-sequence
    work), missing or impossible actual dates, forecasts left in the past, and percent complete against status.
    Also reports how the file treats out-of-sequence progress (retained logic or progress override) and, for
    each out-of-sequence link, how long retained logic would hold the remaining work."""
    dd = snap["data_date"]
    ddd = _day(dd)
    real = {t["code"]: t for t in snap["tasks"] if t["type"] not in SKIP_TYPES}
    opts = snap.get("sched_options", {})
    retained, override = opts.get("retained_logic"), opts.get("progress_override")
    started = lambda t: t["status"] in ("TK_Active", "TK_Complete")
    done = lambda t: t["status"] == "TK_Complete"
    checks = []

    def add(key, name, severity, offenders, note):
        checks.append({"check": key, "name": name, "severity": severity, "count": len(offenders),
                       "status": "fail" if offenders and severity == "error" else ("warn" if offenders else "pass"),
                       "offenders": offenders[:max_offenders], "note": note})

    def ref(t, **extra):
        return {"task_code": t["code"], "task_name": t["name"], **extra}

    # 1 out-of-sequence progress, link by link
    oos = []
    for r in snap["relations"]:
        p, c = real.get(r["pred"]), real.get(r["succ"])
        if not p or not c:
            continue
        kind = r["type"]
        issue = None
        if kind == "PR_FS" and started(c) and not done(p):
            issue = "successor started before its predecessor finished"
        elif kind == "PR_SS" and started(c) and not started(p):
            issue = "successor started before its predecessor started"
        elif kind == "PR_FF" and done(c) and not done(p):
            issue = "successor finished before its predecessor finished"
        elif kind == "PR_SF" and done(c) and not started(p):
            issue = "successor finished before its predecessor started"
        if not issue:
            continue
        item = {"pred": p["code"], "succ": c["code"], "type": kind, "lag_days": r["lag_days"], "issue": issue,
                "pred_status": p["status"], "succ_status": c["status"]}
        pf = _day(parse_date(p["early_finish"])) if kind in ("PR_FS", "PR_FF") else None
        if kind in ("PR_FS", "PR_FF") and pf and ddd and pf > ddd:
            hold = working_days_between(datetime(ddd.year, ddd.month, ddd.day), datetime(pf.year, pf.month, pf.day))
            item["predecessor_finishes_in_working_days"] = hold
            if retained is True and c["status"] == "TK_Active":
                verb = "proceed" if kind == "PR_FS" else "finish"
                item["retained_logic_effect"] = f"Remaining work on {c['code']} cannot {verb} until {p['code']} finishes, about {hold} working days after the data date."
            elif override is True and c["status"] == "TK_Active":
                item["retained_logic_effect"] = "Progress override is on: the link is ignored for the remaining work."
        oos.append(item)
    add("out_of_sequence", "Out-of-sequence progress", "error", oos,
        "Work that started or finished while a predecessor had not. How the schedule treats it depends on the schedule option "
        "(retained logic, progress override or actual dates); see progress_handling.")

    # 2 to 6 actual dates
    add("started_without_actual_start", "Started or complete without an actual start", "error",
        [ref(t, status=t["status"]) for t in real.values() if started(t) and not t["actual_start"]], "")
    add("complete_without_actual_finish", "Complete without an actual finish", "error",
        [ref(t) for t in real.values() if done(t) and not t["actual_finish"]], "")
    future = []
    for t in real.values():
        for field in ("actual_start", "actual_finish"):
            d = _day(parse_date(t[field]))
            if d and ddd and d > ddd:
                future.append(ref(t, field=field, date=str(d), data_date=str(ddd)))
    add("actual_after_data_date", "Actual date after the data date", "error", future,
        "Actuals cannot be later than the data date.")
    add("actual_finish_before_start", "Actual finish before actual start", "error",
        [ref(t, actual_start=str(_day(parse_date(t["actual_start"]))), actual_finish=str(_day(parse_date(t["actual_finish"]))))
         for t in real.values()
         if parse_date(t["actual_start"]) and parse_date(t["actual_finish"]) and parse_date(t["actual_finish"]) < parse_date(t["actual_start"])], "")
    add("not_started_with_actuals", "Not started but has actual dates", "error",
        [ref(t) for t in real.values() if t["status"] == "TK_NotStart" and (t["actual_start"] or t["actual_finish"])], "")

    # 7 and 8 forecasts left in the past
    stale = []
    for t in real.values():
        if not ddd:
            break
        if t["status"] == "TK_NotStart":
            d = _day(parse_date(t["early_start"]))
            if d and d < ddd:
                stale.append(ref(t, forecast="start", date=str(d), data_date=str(ddd)))
        elif t["status"] == "TK_Active":
            d = _day(parse_date(t["early_finish"]))
            if d and d < ddd:
                stale.append(ref(t, forecast="finish", date=str(d), data_date=str(ddd)))
    add("forecast_in_the_past", "Forecast start or finish before the data date", "warning", stale,
        "Unstarted work forecast to start, or started work forecast to finish, before the data date has not been updated.")

    # 9 and 10 percent complete against status
    mismatch = []
    for t in real.values():
        pct = t["percent_complete"]
        if pct is None:
            continue
        if pct >= 100 and not done(t):
            mismatch.append(ref(t, status=t["status"], percent_complete=pct))
        elif done(t) and pct < 100:
            mismatch.append(ref(t, status=t["status"], percent_complete=pct))
        elif t["status"] == "TK_NotStart" and pct > 0:
            mismatch.append(ref(t, status=t["status"], percent_complete=pct))
    add("percent_complete_vs_status", "Percent complete disagrees with status", "warning", mismatch,
        "Physical percent complete only; duration and units percent complete are not in this check.")
    add("remaining_on_complete", "Complete activity with remaining duration", "warning",
        [ref(t, remaining_days=t["remaining_days"]) for t in real.values() if done(t) and (t["remaining_days"] or 0) > 0], "")

    if retained is True and override is not True:
        mode = "Retained logic: remaining work on an out-of-sequence activity waits for its predecessor."
    elif override is True:
        mode = "Progress override: out-of-sequence links are ignored, so the forecast may be shorter than the logic implies."
    elif retained is False:
        mode = "Actual dates: out-of-sequence work is scheduled from its actual dates."
    else:
        mode = "Unknown: the schedule options were not found in the file, or differ between projects."
    judged = [c for c in checks]
    return {
        "project_names": snap["project_names"],
        "data_date": str(dd) if dd else None,
        "activities_checked": len(real),
        "failed": sum(1 for c in judged if c["status"] == "fail"),
        "warnings": sum(1 for c in judged if c["status"] == "warn"),
        "passed": sum(1 for c in judged if c["status"] == "pass"),
        "progress_handling": {"retained_logic": retained, "progress_override": override, "mode": mode},
        "checks": checks,
        "caveats": [
            "Uses the statuses, actual dates and forecast dates stored in the file; nothing is recalculated.",
            "Working days are counted Monday to Friday and ignore holidays.",
            "Level-of-effort and WBS summary activities are excluded.",
            "No data date in the file means the date checks are skipped." if not dd else "Date checks use the project's data date (last recalculation date).",
        ],
    }
