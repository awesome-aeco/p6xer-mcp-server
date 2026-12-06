"""Generate synthetic Primavera P6 XER samples with expected results worked out independently.

Run:  python tools/sample_gen.py            (writes examples/samples/*.xer, examples/series/*.xer and tests/expected/*.json)

Everything here is invented. The files are NOT P6 exports: they are written to the XER table layout and
checked only against this module's own scheduling rules, which are documented below. The expected results
come from those rules (and, for counts, from how each network is built), never from the server's code, so
the tests compare two independent computations.

Scheduling rules (day granularity, dates at 08:00):
  * A calendar is a set of working weekdays plus a set of holiday dates. Durations are whole working days.
  * Finish date of a task = start + (duration - 1) working days. A milestone has start = finish.
  * FS: successor starts on the first working day after the predecessor finish, then shifted by the lag in
    working days. SS / FF / SF relate the matching ends. A relationship between different calendars must have
    lag 0 (the generator refuses anything else, so there is no calendar-of-lag ambiguity).
  * Forward pass from the project start, backward pass from the latest early finish.
  * Total float = working days (own calendar) from early finish to late finish, times the calendar's hours/day.
  * Calendar tables carry names and hours per day only. The exceptions (holidays) are NOT written as P6
    `clndr_data`: a hand-written encoding crashed PyP6Xer's parser and could not be checked against a real P6
    export. Holidays therefore show up in the task dates and float, and are listed in the expected results.
  * In-progress tasks restart from the data date for their remaining duration; completed tasks keep their actuals.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

D = date.fromisoformat
START = D("2027-01-04")  # Monday


class Cal:
    def __init__(self, cid, name, days, hours=8, holidays=()):
        self.cid, self.name, self.days, self.hours = cid, name, set(days), hours
        self.holidays = {D(h) for h in holidays}

    def ok(self, d):
        return d.weekday() in self.days and d not in self.holidays

    def on_or_after(self, d):
        while not self.ok(d):
            d += timedelta(days=1)
        return d

    def on_or_before(self, d):
        while not self.ok(d):
            d -= timedelta(days=1)
        return d

    def add(self, d, n):
        """Move n working days from working day d (negative moves back)."""
        step = 1 if n >= 0 else -1
        while n:
            d += timedelta(days=step)
            if self.ok(d):
                n -= step
        return d

    def count(self, a, b):
        """Working days after a up to and including b; negative if b is before a."""
        if a == b:
            return 0
        lo, hi, sign = (a, b, 1) if b > a else (b, a, -1)
        n, d = 0, lo
        while d < hi:
            d += timedelta(days=1)
            n += self.ok(d)
        return sign * n


FIVE = Cal(1, "Five-day week", range(5))
SIX = Cal(2, "Six-day week", range(6))
SEVEN = Cal(3, "Seven-day (curing)", range(7))
HOL = ["2027-01-18", "2027-02-15", "2027-02-16"]
FIVE_H = Cal(1, "Five-day week with holidays", range(5), holidays=HOL)
SIX_H = Cal(2, "Six-day week with holidays", range(6), holidays=HOL)
SEVEN_H = Cal(3, "Seven-day (curing)", range(7))


def T(code, name, dur, wbs=1, cal=None, type_="TT_Task", status="TK_NotStart", **kw):
    return dict(code=code, name=name, dur=dur, wbs=wbs, cal=cal, type=type_, status=status, **kw)


def schedule(tasks, rels, cals, start, data_date, constraints=None):
    """Forward and backward pass. Mutates tasks with ES, EF, LS, LF, TF (working days of own calendar)."""
    by = {t["code"]: t for t in tasks}
    cal_of = lambda t: cals[t["cal"]]
    preds = {t["code"]: [] for t in tasks}
    succs = {t["code"]: [] for t in tasks}
    for p, s, ty, lag in rels:
        if lag and by[p]["cal"] != by[s]["cal"]:
            raise ValueError(f"lag across calendars: {p}->{s}")
        preds[s].append((p, ty, lag))
        succs[p].append((s, ty, lag))
    order, seen = [], set()

    def visit(c):
        if c in seen:
            return
        seen.add(c)
        for p, _, _ in preds[c]:
            visit(p)
        order.append(c)

    for t in tasks:
        visit(t["code"])

    for c in order:
        t, cal = by[c], cal_of(by[c])
        dur = t["dur"]
        span = max(dur - 1, 0)
        if t["status"] == "TK_Complete":
            t["ES"], t["EF"] = t["act_start"], t["act_end"]
            continue
        if t["status"] == "TK_Active":
            t["ES"] = t["act_start"]
            t["EF"] = cal.add(cal.on_or_after(data_date), max(t["rem"] - 1, 0))
            continue
        es = cal.on_or_after(max(start, data_date))
        ef_min = None
        for p, ty, lag in preds[c]:
            P = by[p]
            if ty == "PR_FS":
                cand = cal.add(cal.on_or_after(P["EF"] + timedelta(days=1)), lag) if lag >= 0 else cal.add(cal.on_or_after(P["EF"] + timedelta(days=1)), lag)
                es = max(es, cand)
            elif ty == "PR_SS":
                es = max(es, cal.add(cal.on_or_after(P["ES"]), lag))
            elif ty == "PR_FF":
                cand = cal.add(cal.on_or_after(P["EF"]), lag)
                ef_min = cand if ef_min is None else max(ef_min, cand)
            elif ty == "PR_SF":
                cand = cal.add(cal.on_or_after(P["ES"]), lag)
                ef_min = cand if ef_min is None else max(ef_min, cand)
        ef = cal.add(es, span)
        if ef_min and ef_min > ef:
            ef = ef_min
            es = cal.add(ef, -span)
        t["ES"], t["EF"] = es, ef

    finish = max(t["EF"] for t in tasks if t["type"] != "TT_LOE")
    for c in reversed(order):
        t, cal = by[c], cal_of(by[c])
        span = max(t["dur"] - 1, 0)
        if t["type"] == "TT_LOE":
            continue
        lf = cal.on_or_before(finish)
        for s, ty, lag in succs[c]:
            S = by[s]
            if S["type"] == "TT_LOE":
                continue
            if ty == "PR_FS":
                cand = cal.add(cal.on_or_before(S["LS"] - timedelta(days=1)), -lag)
            elif ty == "PR_SS":
                cand = cal.add(cal.on_or_before(S["LS"]), -lag) 
                cand = cal.add(cand, span)
            elif ty == "PR_FF":
                cand = cal.add(cal.on_or_before(S["LF"]), -lag)
            else:  # SF
                cand = cal.add(cal.on_or_before(S["LF"]), -lag)
                cand = cal.add(cand, span)
            lf = min(lf, cand)
        t["LF"], t["LS"] = lf, cal.add(lf, -span)
        t["TF"] = 0 if t["status"] == "TK_Complete" else cal.count(t["EF"], t["LF"])
    # Level-of-effort activities span from their start link to the project finish and carry no float.
    for t in tasks:
        if t["type"] == "TT_LOE":
            cal = cal_of(t)
            t["EF"] = t["LF"] = cal.on_or_before(finish)
            t["LS"] = t["ES"]
            t["dur"] = cal.count(t["ES"], t["EF"]) + 1
            t["TF"] = 0
    return finish


def fmt(d):
    return f"{d.isoformat()} 08:00" if d else ""


def write_xer(path, projects, cals, resources, tasks, rels, assigns, wbs, data_dates, start, sched=None):
    """projects: [(proj_id, short_name)]; tasks carry 'proj'. Returns nothing."""
    L = ["ERMHDR\t20.12\t" + start.isoformat() + "\tProject\tadmin\tAdministrator\tdbxDatabaseNoName\tProject Management\tUSD",
         "%T\tCURRTYPE",
         "%F\tcurr_id\tdecimal_digit_cnt\tcurr_symbol\tdecimal_symbol\tdigit_group_symbol\tpos_curr_fmt_type\tneg_curr_fmt_type\tcurr_type\tcurr_short_name\tgroup_digit_cnt\tbase_exch_rate",
         "%R\t1\t2\t$\t.\t,\t#1.1\t(#1.1)\tUS Dollar\tUSD\t3\t1",
         "%T\tPROJECT",
         "%F\tproj_id\tproj_short_name\tlast_recalc_date\tplan_start_date\tscd_end_date\tclndr_id\tproject_flag"]
    for pid, name in projects:
        fin = max(t["EF"] for t in tasks if t["proj"] == pid)
        L.append(f"%R\t{pid}\t{name}\t{fmt(data_dates[pid])}\t{fmt(start)}\t{fmt(fin)}\t1\tY")
    L += ["%T\tCALENDAR",
          "%F\tclndr_id\tdefault_flag\tclndr_name\tproj_id\tbase_clndr_id\tclndr_type\tday_hr_cnt\tweek_hr_cnt\tmonth_hr_cnt\tyear_hr_cnt"]
    for c in cals.values():
        L.append(f"%R\t{c.cid}\t{'Y' if c.cid == 1 else 'N'}\t{c.name}\t\t\tCA_Base\t{c.hours}\t{c.hours * len(c.days)}\t{c.hours * len(c.days) * 4}\t{c.hours * len(c.days) * 52}")
    L += ["%T\tPROJWBS",
          "%F\twbs_id\tproj_id\tobs_id\tseq_num\tproj_node_flag\tsum_data_flag\tstatus_code\twbs_short_name\twbs_name\tparent_wbs_id"]
    for w in wbs:
        L.append("%R\t" + "\t".join(str(x) for x in w))
    L += ["%T\tRSRC", "%F\trsrc_id\tparent_rsrc_id\tclndr_id\trsrc_name\trsrc_short_name\trsrc_type"]
    for r in resources:
        L.append(f"%R\t{r['id']}\t\t1\t{r['name']}\t{r['short']}\t{r['type']}")
    L += ["%T\tTASK",
          "%F\ttask_id\tproj_id\twbs_id\tclndr_id\tphys_complete_pct\ttask_type\tduration_type\tstatus_code\ttask_code\ttask_name\ttotal_float_hr_cnt\tfree_float_hr_cnt\tremain_drtn_hr_cnt\ttarget_drtn_hr_cnt\tcstr_date\tcstr_type\tact_start_date\tact_end_date\tearly_start_date\tearly_end_date\tlate_start_date\tlate_end_date\ttarget_start_date\ttarget_end_date"]
    ids = {t["code"]: 1000 + i for i, t in enumerate(tasks)}
    for t in tasks:
        cal = cals[t["cal"]]
        h = cal.hours
        rem = t.get("rem", 0 if t["status"] == "TK_Complete" else t["dur"])
        tgt_s, tgt_e = t.get("target", (t["ES"], t["EF"]))
        pct = t.get("pct", 100 if t["status"] == "TK_Complete" else 0)
        cs = t.get("cstr")
        L.append("\t".join(str(x) for x in [
            "%R", ids[t["code"]], t["proj"], t["wbs"], t["cal"], pct, t["type"], "DT_FixedDUR2", t["status"], t["code"], t["name"],
            t["TF"] * h, 0, rem * h, t["dur"] * h, fmt(cs[1]) if cs else "", cs[0] if cs else "",
            "" if t.get("omit_act_start") else fmt(t.get("act_start")), "" if t.get("omit_act_end") else fmt(t.get("act_end")), fmt(t["ES"]), fmt(t["EF"]), fmt(t["LS"]), fmt(t["LF"]), fmt(tgt_s), fmt(tgt_e)]))
    L += ["%T\tTASKPRED", "%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_proj_id\tpred_type\tlag_hr_cnt"]
    byc = {t["code"]: t for t in tasks}
    for i, (p, s, ty, lag) in enumerate(rels):
        L.append(f"%R\t{5000 + i}\t{ids[s]}\t{ids[p]}\t{byc[s]['proj']}\t{byc[p]['proj']}\t{ty}\t{lag * cals[byc[s]['cal']].hours}")
    L += ["%T\tTASKRSRC", "%F\ttaskrsrc_id\ttask_id\tproj_id\trsrc_id\ttarget_qty\tremain_qty\tact_reg_qty\ttarget_cost\tremain_cost\tact_reg_cost"]
    for i, a in enumerate(assigns):
        L.append(f"%R\t{7000 + i}\t{ids[a['task']]}\t{byc[a['task']]['proj']}\t{a['rsrc']}\t{a['qty']}\t{a['remain_qty']}\t{a['act_qty']}\t{a['cost']}\t{a['remain_cost']}\t{a['act_cost']}")
    if sched:  # (retained_logic, progress_override) as "Y"/"N", one SCHEDOPTIONS row per project
        L += ["%T\tSCHEDOPTIONS", "%F\tschedoptions_id\tproj_id\tsched_retained_logic\tsched_progress_override"]
        for i, (pid, _) in enumerate(projects):
            L.append(f"%R\t{300 + i}\t{pid}\t{sched[0]}\t{sched[1]}")
    L.append("%E")
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return ids


def row(t, cals):
    return {"status": t["status"], "type": t["type"], "target_start": str(t.get("target", (t["ES"], t["EF"]))[0]),
            "target_finish": str(t.get("target", (t["ES"], t["EF"]))[1]), "actual_finish": str(t["act_end"]) if t.get("act_end") else None,
            "early_start": str(t["ES"]), "early_finish": str(t["EF"]), "late_start": str(t["LS"]), "late_finish": str(t["LF"]),
            "total_float_days": t["TF"], "total_float_hours": t["TF"] * cals[t["cal"]].hours, "critical": t["TF"] <= 0 and t["status"] != "TK_Complete" and t["type"] != "TT_LOE"}


# ── sample 1: holidays and three calendars ──────────────────────────────────────────────────────────────────────
def holiday_calendar(out):
    cals = {1: FIVE_H, 2: SIX_H, 3: SEVEN_H}
    tasks = [
        T("H100", "Start of works", 0, 1, 1, "TT_Mile", proj=1),
        T("H110", "Excavate foundations", 10, 1, 2, proj=1),
        T("H120", "Pour foundation", 3, 1, 1, proj=1),
        T("H130", "Cure foundation (7 days a week)", 7, 1, 3, proj=1),
        T("H140", "Erect frame", 12, 1, 1, proj=1),
        T("H150", "Roof deck", 8, 1, 1, proj=1),
        T("H160", "Cladding", 15, 1, 2, proj=1),
        T("H170", "MEP first fix", 20, 1, 1, proj=1),
        T("H180", "Plaster", 10, 1, 1, proj=1),
        T("H190", "Order long-lead switchgear", 1, 1, 1, proj=1),
        T("H200", "Switchgear delivery (7 days a week)", 40, 1, 3, proj=1),
        T("H210", "Switchgear install", 6, 1, 1, proj=1),
        T("H220", "Practical completion", 0, 1, 1, "TT_FinMile", proj=1),
    ]
    rels = [("H100", "H110", "PR_FS", 0), ("H110", "H120", "PR_FS", 0), ("H120", "H130", "PR_FS", 0), ("H130", "H140", "PR_FS", 0),
            ("H140", "H150", "PR_FS", 0), ("H140", "H160", "PR_FS", 0), ("H150", "H170", "PR_FS", 0), ("H160", "H170", "PR_SS", 0),
            ("H170", "H180", "PR_FS", 0), ("H100", "H190", "PR_FS", 0), ("H190", "H200", "PR_FS", 0), ("H200", "H210", "PR_FS", 0),
            ("H210", "H220", "PR_FS", 0), ("H180", "H220", "PR_FS", 0)]
    fin = schedule(tasks, rels, cals, START, START)
    write_xer(f"{out}/holiday-calendar.xer", [(1, "HOLIDAYS")], cals, [], tasks, rels, [],
              [(10, 1, 1, 1, "Y", "Y", "WS_Open", "HC", "Holiday calendar sample", "")], {1: START}, START)
    return {"description": "Three calendars (five-day and six-day with three holidays, seven-day), mixed calendar links with lag 0. H100 and H110 show one day of float although they drive the path: the five-day successor cannot start on the six-day predecessor's Saturday, so the predecessor could finish one six-day working day later.",
            "holidays": HOL, "project_finish": str(fin), "activities": {t["code"]: row(t, cals) for t in tasks},
            "critical": sorted(t["code"] for t in tasks if t["TF"] <= 0 and t["status"] != "TK_Complete" and t["type"] != "TT_LOE"), "calendars": 3, "relationships": len(rels)}


# ── sample 2: resource-loaded, mid-project ─────────────────────────────────────────────────────────────────────
def resource_loaded(out):
    cals = {1: FIVE}
    dd = D("2027-02-08")
    res = [dict(id=1, name="Foreman", short="FRM", type="RT_Labor", rate=60), dict(id=2, name="Laborer", short="LAB", type="RT_Labor", rate=35),
           dict(id=3, name="Excavator", short="EXC", type="RT_Equip", rate=95), dict(id=4, name="Concrete (m3)", short="CON", type="RT_Mat", rate=140)]
    tasks = [
        T("R100", "Mobilise", 3, 1, 1, status="TK_Complete", act_start=D("2027-01-04"), act_end=D("2027-01-06"), proj=1),
        T("R110", "Clear and grub", 5, 1, 1, status="TK_Complete", act_start=D("2027-01-07"), act_end=D("2027-01-13"), proj=1),
        T("R120", "Excavate", 10, 1, 1, status="TK_Active", pct=60, act_start=D("2027-01-14"), rem=4, proj=1),
        T("R130", "Footings", 6, 1, 1, proj=1),
        T("R140", "Slab", 5, 1, 1, proj=1),
        T("R150", "Superstructure", 15, 1, 1, proj=1),
        T("R160", "Handover", 0, 1, 1, "TT_FinMile", proj=1),
    ]
    rels = [("R100", "R110", "PR_FS", 0), ("R110", "R120", "PR_FS", 0), ("R120", "R130", "PR_FS", 0),
            ("R130", "R140", "PR_FS", 0), ("R140", "R150", "PR_FS", 0), ("R150", "R160", "PR_FS", 0)]
    fin = schedule(tasks, rels, cals, START, dd)
    # (task, resource, hours or quantity, actual cost as a share of earned cost, per-unit rate overrides none)
    plan = [("R100", 1, 24, 1.00), ("R100", 2, 48, 1.10), ("R110", 2, 80, 1.25), ("R110", 3, 40, 1.00),
            ("R120", 2, 160, 1.00), ("R120", 3, 80, 1.20), ("R130", 2, 96, 1.0), ("R130", 4, 30, 1.0),
            ("R140", 2, 80, 1.0), ("R140", 4, 55, 1.0), ("R150", 1, 120, 1.0), ("R150", 2, 480, 1.0)]
    rate = {r["id"]: r["rate"] for r in res}
    byc = {t["code"]: t for t in tasks}
    assigns, pv = [], {}
    for task, rid, qty, k in plan:
        t = byc[task]
        cost = round(qty * rate[rid], 2)
        done = 1.0 if t["status"] == "TK_Complete" else (t.get("pct", 0) / 100)
        act_qty = round(qty * done, 2)
        act_cost = round(cost * done * k, 2)
        assigns.append(dict(task=task, rsrc=rid, qty=qty, remain_qty=round(qty - act_qty, 2), act_qty=act_qty, cost=cost,
                            remain_cost=round(cost - cost * done, 2), act_cost=act_cost))
    write_xer(f"{out}/resource-loaded.xer", [(1, "RESOURCED")], cals, res, tasks, rels, assigns,
              [(10, 1, 1, 1, "Y", "Y", "WS_Open", "RL", "Resource-loaded sample", "")], {1: dd}, START)
    PV = round(sum(a["cost"] for a in assigns), 2)
    EV = round(sum(a["cost"] * (byc[a["task"]].get("pct", 100 if byc[a["task"]]["status"] == "TK_Complete" else 0) / 100) for a in assigns), 2)
    AC = round(sum(a["act_cost"] for a in assigns), 2)
    per_res = {r["short"]: {"assignments": sum(1 for a in assigns if a["rsrc"] == r["id"]),
                            "target_qty": round(sum(a["qty"] for a in assigns if a["rsrc"] == r["id"]), 2),
                            "target_cost": round(sum(a["cost"] for a in assigns if a["rsrc"] == r["id"]), 2)} for r in res}
    return {"description": "Four resources (labour, equipment, material), twelve assignments, two complete, one at 60%, data date 2027-02-08.",
            "data_date": str(dd), "project_finish": str(fin), "assignments": len(assigns), "resources": len(res),
            "earned_value": {"planned_value": PV, "earned_value": EV, "actual_cost": AC, "cost_variance": round(EV - AC, 2),
                             "schedule_variance": round(EV - PV, 2), "cpi": round(EV / AC, 4), "spi": round(EV / PV, 4), "eac": round(PV / (EV / AC), 2)},
            "per_resource": per_res, "activities": {t["code"]: row(t, cals) for t in tasks}}


# ── sample 3: relationship types, leads, lags, constraints, baseline slip ────────────────────────────────────────────
def relationship_types(out):
    cals = {1: FIVE}
    dd = D("2027-02-01")
    tasks = [
        T("X100", "Notice to proceed", 0, 1, 1, "TT_Mile", status="TK_Complete", act_start=START, act_end=START, proj=1),
        T("X110", "Design freeze", 10, 1, 1, status="TK_Complete", act_start=D("2027-01-05"), act_end=D("2027-01-18"), proj=1),
        T("X120", "Procure steel", 20, 1, 1, status="TK_Active", pct=50, act_start=D("2027-01-19"), rem=10, proj=1),
        T("X130", "Fabricate steel", 15, 1, 1, proj=1),
        T("X140", "Erect steel", 12, 1, 1, proj=1),
        T("X150", "Inspect steel", 4, 1, 1, proj=1),
        T("X160", "Site office running costs", 60, 1, 1, "TT_LOE", proj=1),
        T("X170", "Fit-out", 25, 1, 1, proj=1),
        T("X180", "Testing", 5, 1, 1, proj=1),
        T("X190", "Dependent works with no successor", 6, 1, 1, proj=1),
        T("X200", "Handover", 0, 1, 1, "TT_FinMile", proj=1),
    ]
    rels = [("X100", "X110", "PR_FS", 0), ("X110", "X120", "PR_FS", 0), ("X120", "X130", "PR_SS", 5), ("X120", "X130", "PR_FF", 0),
            ("X130", "X140", "PR_FS", -2), ("X140", "X150", "PR_FF", 2), ("X140", "X170", "PR_FS", 3), ("X150", "X180", "PR_SF", 3),
            ("X170", "X180", "PR_FS", 0), ("X180", "X200", "PR_FS", 0), ("X110", "X190", "PR_FS", 0), ("X140", "X160", "PR_SS", 0)]
    # X130 has two predecessor links (SS and FF) from X120; keep the pair distinct by pairing code.
    rels[3] = ("X120", "X130", "PR_FF", 0)
    fin = schedule(tasks, rels, cals, START, dd)
    byc = {t["code"]: t for t in tasks}
    byc["X170"]["cstr"] = ("CS_MSO", byc["X170"]["ES"])
    byc["X180"]["cstr"] = ("CS_MEOB", byc["X180"]["EF"] + timedelta(days=7))
    # baseline (target) dates: the original plan finished earlier than the current forecast
    for t in tasks:
        t["target"] = (t["ES"] - timedelta(days=0 if t["status"] == "TK_Complete" else 7), t["EF"] - timedelta(days=0 if t["status"] == "TK_Complete" else 7))
    write_xer(f"{out}/relationship-types.xer", [(1, "RELTYPES")], cals, [], tasks, rels, [],
              [(10, 1, 1, 1, "Y", "Y", "WS_Open", "RT", "Relationship types sample", "")], {1: dd}, START)
    types = {}
    for _, _, ty, _ in rels:
        types[ty] = types.get(ty, 0) + 1
    return {"description": "All four relationship types (X120 to X130 has an SS and an FF link), a lead, positive lags, two hard constraints, an LOE activity, one activity with no successor path to speak of, baseline (target) dates one week earlier than forecast for incomplete work.",
            "data_date": str(dd), "project_finish": str(fin), "relationship_types": types, "relationships": len(rels),
            "leads": sum(1 for r in rels if r[3] < 0), "lags": sum(1 for r in rels if r[3] > 0),
            "hard_constraints": ["X170", "X180"], "loe_activities": ["X160"],
            "links": [{"pred": p, "succ": s, "type": ty, "lag_days": lag} for p, s, ty, lag in rels], "activities": {t["code"]: row(t, cals) for t in tasks}}


# ── sample 4: two projects in one file ──────────────────────────────────────────────────────────────────────────
def two_projects(out):
    cals = {1: FIVE}
    dds = {1: D("2027-01-04"), 2: D("2027-02-01")}
    tasks = [
        T("P100", "Alpha: site setup", 5, 11, 1, proj=1), T("P110", "Alpha: shell", 20, 11, 1, proj=1), T("P120", "Alpha: handover", 0, 11, 1, "TT_FinMile", proj=1),
        T("Q100", "Bravo: demolition", 8, 21, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-01-20"), proj=2),
        T("Q110", "Bravo: structure", 12, 21, 1, status="TK_Active", pct=25, act_start=D("2027-01-21"), rem=9, proj=2),
        T("Q120", "Bravo: services", 10, 21, 1, proj=2), T("Q130", "Bravo: handover", 0, 21, 1, "TT_FinMile", proj=2),
    ]
    rels = [("P100", "P110", "PR_FS", 0), ("P110", "P120", "PR_FS", 0), ("Q100", "Q110", "PR_FS", 0), ("Q110", "Q120", "PR_FS", 0), ("Q120", "Q130", "PR_FS", 0)]
    # run each project through the scheduler with its own data date
    fins = {}
    for pid in (1, 2):
        sub = [t for t in tasks if t["proj"] == pid]
        fins[pid] = schedule(sub, [r for r in rels if r[0][0] == ("P" if pid == 1 else "Q")], cals, START if pid == 1 else D("2027-01-11"), dds[pid])
    write_xer(f"{out}/two-projects.xer", [(1, "ALPHA"), (2, "BRAVO")], cals, [], tasks, rels, [],
              [(10, 1, 1, 1, "Y", "Y", "WS_Open", "AL", "Alpha", ""), (11, 1, 1, 2, "N", "Y", "WS_Open", "ALS", "Alpha work", 10),
               (20, 2, 1, 1, "Y", "Y", "WS_Open", "BR", "Bravo", ""), (21, 2, 1, 2, "N", "Y", "WS_Open", "BRS", "Bravo work", 20)],
              dds, START)
    return {"links": [{"pred": p, "succ": s, "type": ty, "lag_days": lag} for p, s, ty, lag in rels],
            "description": "Two projects in one file with different data dates; filters by project must not mix them.",
            "projects": {"ALPHA": {"activities": 3, "complete": 0, "in_progress": 0, "not_started": 3, "relationships": 2, "finish": str(fins[1]), "data_date": str(dds[1])},
                         "BRAVO": {"activities": 4, "complete": 1, "in_progress": 1, "not_started": 2, "relationships": 3, "finish": str(fins[2]), "data_date": str(dds[2])}},
            "activities": {t["code"]: row(t, cals) for t in tasks}}


# ── sample 5: update integrity ───────────────────────────────────────────────────────────────────────────────────
def update_integrity(out):
    """One progressed update seeded with one example of each defect the integrity check looks for, under retained
    logic. The expected findings are listed by construction, not read from the server."""
    cals = {1: FIVE}
    dd = D("2027-02-01")
    A = dict(proj=1)
    tasks = [
        T("I100", "Notice to proceed", 0, 1, 1, "TT_Mile", status="TK_Complete", act_start=START, act_end=START, **A),
        T("I110", "Design", 10, 1, 1, status="TK_Complete", act_start=D("2027-01-05"), act_end=D("2027-01-18"), **A),
        T("I120", "Procure", 20, 1, 1, status="TK_Active", pct=50, act_start=D("2027-01-19"), rem=10, **A),
        T("I130", "Fabricate (started before Procure finished)", 16, 1, 1, status="TK_Active", pct=10, act_start=D("2027-01-25"), rem=15, **A),
        T("I145", "Prepare site", 5, 1, 1, **A),
        T("I140", "Install (started before Prepare site started)", 12, 1, 1, status="TK_Active", pct=15, act_start=D("2027-01-26"), rem=10, **A),
        T("I160", "Commission", 14, 1, 1, status="TK_Active", pct=40, act_start=D("2027-01-19"), rem=8, **A),
        T("I150", "Test (finished before Commission finished)", 6, 1, 1, status="TK_Complete", act_start=D("2027-01-20"), act_end=D("2027-01-27"), **A),
        T("I170", "Actual start after the data date", 8, 1, 1, status="TK_Active", pct=5, act_start=D("2027-02-15"), rem=8, **A),
        T("I180", "Complete, no actual finish", 4, 1, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-01-14"), omit_act_end=True, **A),
        T("I190", "Active, no actual start", 9, 1, 1, status="TK_Active", pct=30, act_start=D("2027-01-12"), rem=6, omit_act_start=True, **A),
        T("I200", "Not started, has actual start and percent", 5, 1, 1, act_start=D("2027-01-26"), pct=20, **A),
        T("I210", "Not started, forecast start already past", 5, 1, 1, **A),
        T("I220", "Active, forecast finish already past", 7, 1, 1, status="TK_Active", pct=60, act_start=D("2027-01-05"), rem=3, **A),
        T("I230", "Active at 100 percent", 6, 1, 1, status="TK_Active", pct=100, act_start=D("2027-01-13"), rem=2, **A),
        T("I235", "Finish before start", 3, 1, 1, status="TK_Complete", act_start=D("2027-01-20"), act_end=D("2027-01-18"), **A),
        T("I240", "Complete with remaining duration", 5, 1, 1, status="TK_Complete", act_start=D("2027-01-12"), act_end=D("2027-01-18"), rem=4, **A),
        T("I250", "Handover", 0, 1, 1, "TT_FinMile", **A),
    ]
    rels = [("I100", "I110", "PR_FS", 0), ("I110", "I120", "PR_FS", 0), ("I120", "I130", "PR_FS", 0), ("I145", "I140", "PR_SS", 0),
            ("I160", "I150", "PR_FF", 0), ("I110", "I170", "PR_FS", 0), ("I110", "I210", "PR_FS", 0), ("I130", "I250", "PR_FS", 0),
            ("I140", "I250", "PR_FS", 0), ("I150", "I250", "PR_FS", 0), ("I170", "I250", "PR_FS", 0), ("I210", "I250", "PR_FS", 0)]
    fin = schedule(tasks, rels, cals, START, dd)
    byc = {t["code"]: t for t in tasks}
    byc["I210"]["ES"] = D("2027-01-20")  # the forecast start was never moved past the data date
    byc["I220"]["EF"] = D("2027-01-28")  # the forecast finish was never moved past the data date
    write_xer(f"{out}/update-integrity.xer", [(1, "INTEGRITY")], cals, [], tasks, rels, [],
              [(10, 1, 1, 1, "Y", "Y", "WS_Open", "UI", "Update integrity sample", "")], {1: dd}, START, sched=("Y", "N"))
    hold = lambda code: cals[1].count(dd, byc[code]["EF"])
    return {"description": "One progressed update (data date 2027-02-01, retained logic) with one example of each integrity defect.",
            "data_date": str(dd), "project_finish": str(fin), "retained_logic": True, "progress_override": False,
            "activities": {t["code"]: row(t, cals) for t in tasks},
            "findings": {
                "out_of_sequence": [["I120", "I130", "PR_FS", hold("I120")], ["I145", "I140", "PR_SS", None], ["I160", "I150", "PR_FF", hold("I160")]],
                "started_without_actual_start": ["I190"], "complete_without_actual_finish": ["I180"],
                "actual_after_data_date": ["I170"], "actual_finish_before_start": ["I235"], "not_started_with_actuals": ["I200"],
                "forecast_in_the_past": ["I210", "I220"], "percent_complete_vs_status": ["I200", "I230"],
                "remaining_on_complete": ["I240"]}}


# ── series: four monthly updates of one project ─────────────────────────────────────────────────────────────────
SERIES_BASE_RELS = [("S100", "S110", "PR_FS", 0), ("S100", "S130", "PR_FS", 0), ("S110", "S120", "PR_FS", 0),
                    ("S110", "S125", "PR_FS", 0), ("S120", "S140", "PR_FS", 0), ("S130", "S140", "PR_FS", 0),
                    ("S125", "S150", "PR_FS", 0), ("S140", "S150", "PR_FS", 0), ("S150", "S160", "PR_FS", 0)]


def _series_updates():
    """(label, data_date, tasks, rels) for each monthly update. Changes between updates are chosen so that each
    cause has a known size: U2 procurement grows by 8 days on the driving path; U3 services grow from 12 to 25
    days, gain a new link to the structure and a new activity joins the path, so the driving path moves; U4
    recovers 3 days on the structure and 3 on the fit-out."""
    A = dict(proj=1)
    u1 = [T("S100", "Mobilise", 5, 1, 1, **A), T("S110", "Excavate", 10, 1, 1, **A), T("S120", "Foundations", 15, 1, 1, **A),
          T("S125", "Services", 12, 1, 1, **A), T("S130", "Procure steel", 30, 1, 1, **A), T("S140", "Erect structure", 20, 1, 1, **A),
          T("S150", "Fit-out", 25, 1, 1, **A), T("S160", "Handover", 0, 1, 1, "TT_FinMile", **A)]
    u2 = [T("S100", "Mobilise", 5, 1, 1, status="TK_Complete", act_start=D("2027-01-04"), act_end=D("2027-01-08"), **A),
          T("S110", "Excavate", 10, 1, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-01-22"), **A),
          T("S120", "Foundations", 15, 1, 1, status="TK_Active", pct=33, act_start=D("2027-01-25"), rem=10, **A),
          T("S125", "Services", 12, 1, 1, **A),
          T("S130", "Procure steel", 38, 1, 1, status="TK_Active", pct=39, act_start=D("2027-01-11"), rem=23, **A),
          T("S140", "Erect structure", 20, 1, 1, **A), T("S150", "Fit-out", 25, 1, 1, **A),
          T("S160", "Handover", 0, 1, 1, "TT_FinMile", **A)]
    u3 = [T("S100", "Mobilise", 5, 1, 1, status="TK_Complete", act_start=D("2027-01-04"), act_end=D("2027-01-08"), **A),
          T("S110", "Excavate", 10, 1, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-01-22"), **A),
          T("S120", "Foundations", 15, 1, 1, status="TK_Complete", act_start=D("2027-01-25"), act_end=D("2027-02-19"), **A),
          T("S125", "Services", 25, 1, 1, status="TK_Active", pct=52, act_start=D("2027-02-01"), rem=12, **A),
          T("S130", "Procure steel", 38, 1, 1, status="TK_Active", pct=87, act_start=D("2027-01-11"), rem=5, **A),
          T("S140", "Erect structure", 20, 1, 1, **A), T("S145", "Commissioning prep", 5, 1, 1, **A),
          T("S150", "Fit-out", 25, 1, 1, **A), T("S160", "Handover", 0, 1, 1, "TT_FinMile", **A)]
    r3 = SERIES_BASE_RELS + [("S125", "S140", "PR_FS", 0), ("S140", "S145", "PR_FS", 0), ("S145", "S150", "PR_FS", 0)]
    u4 = [T("S100", "Mobilise", 5, 1, 1, status="TK_Complete", act_start=D("2027-01-04"), act_end=D("2027-01-08"), **A),
          T("S110", "Excavate", 10, 1, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-01-22"), **A),
          T("S120", "Foundations", 15, 1, 1, status="TK_Complete", act_start=D("2027-01-25"), act_end=D("2027-02-19"), **A),
          T("S125", "Services", 25, 1, 1, status="TK_Complete", act_start=D("2027-02-01"), act_end=D("2027-03-19"), **A),
          T("S130", "Procure steel", 38, 1, 1, status="TK_Complete", act_start=D("2027-01-11"), act_end=D("2027-03-08"), **A),
          T("S140", "Erect structure", 17, 1, 1, status="TK_Active", pct=18, act_start=D("2027-03-22"), rem=14, **A),
          T("S145", "Commissioning prep", 5, 1, 1, **A), T("S150", "Fit-out", 22, 1, 1, **A),
          T("S160", "Handover", 0, 1, 1, "TT_FinMile", **A)]
    return [("update-1", D("2027-01-04"), u1, SERIES_BASE_RELS), ("update-2", D("2027-02-01"), u2, SERIES_BASE_RELS),
            ("update-3", D("2027-03-01"), u3, r3), ("update-4", D("2027-04-01"), u4, r3)]


def _driving_path(tasks, rels, cals):
    """Independent walk back from the finish along finish-to-start links with no gap: the predecessor whose next
    working day is the successor's start, latest finish first. Stops at the first activity that has started."""
    by = {t["code"]: t for t in tasks}
    cal = cals[1]
    cur = max(tasks, key=lambda t: (t["EF"], t["ES"]))
    path = [cur["code"]]
    while cur["status"] == "TK_NotStart":
        cands = [by[p] for p, s, ty, lag in rels if s == cur["code"] and cal.on_or_after(by[p]["EF"] + timedelta(days=1)) == cur["ES"]]
        if not cands:
            break
        cur = max(cands, key=lambda t: t["EF"])
        path.append(cur["code"])
    return path[::-1]


def series(out):
    cals = {1: FIVE}
    result = {"description": "Four monthly updates of one project (S100 to S160). U2: Procure steel grows from 30 to 38 days on the driving path (+8). U3: Services grow from 12 to 25 days, gain a link to Erect structure, and Commissioning prep (5 days) joins the path, so the driving path moves from the procurement branch to the services branch. U4: Services finish three working days later than forecast, Erect structure 20 to 17 and Fit-out 25 to 22 (-3 each) win most of it back, net +2 calendar days.",
              "updates": []}
    Path(out).mkdir(parents=True, exist_ok=True)
    prev = None
    for label, dd, tasks, rels in _series_updates():
        fin = schedule(tasks, rels, cals, START, dd)
        write_xer(f"{out}/{label}.xer", [(1, "SERIES")], cals, [], tasks, rels, [],
                  [(10, 1, 1, 1, "Y", "Y", "WS_Open", "SR", "Series sample", "")], {1: dd}, START)
        entry = {"file": f"{label}.xer", "data_date": str(dd), "project_finish": str(fin),
                 "critical": sorted(t["code"] for t in tasks if t["TF"] <= 0 and t["status"] != "TK_Complete" and t["type"] != "TT_LOE"),
                 "driving_path": _driving_path(tasks, rels, cals), "activities": {t["code"]: row(t, cals) for t in tasks},
                 "complete": sum(1 for t in tasks if t["status"] == "TK_Complete"), "activity_count": len(tasks),
                 "finish_shift_vs_previous_calendar_days": (fin - prev).days if prev else None,
                 "finish_shift_vs_first_calendar_days": (fin - D(result["updates"][0]["project_finish"])).days if prev else None}
        result["updates"].append(entry)
        prev = fin
    return result


def main(root: Path):
    out = root / "examples" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    expected = {"generated_by": "tools/sample_gen.py", "rules": "see the module docstring",
                "samples": {"holiday-calendar": holiday_calendar(str(out)), "resource-loaded": resource_loaded(str(out)),
                            "relationship-types": relationship_types(str(out)), "two-projects": two_projects(str(out)),
                                "update-integrity": update_integrity(str(out))}}
    (root / "tests" / "expected").mkdir(parents=True, exist_ok=True)
    (root / "tests" / "expected" / "series.json").write_text(json.dumps(series(str(root / "examples" / "series")), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    (root / "tests" / "expected" / "samples.json").write_text(json.dumps(expected, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
