"""Render a schedule review as one Markdown or one self-contained HTML document.

Pure functions: they take the results the analysis tools already produce and return text. Nothing here
touches the file system. Names and notes come from the XER file, so everything is escaped: Markdown table
cells lose pipes, line breaks and angle brackets; HTML is escaped and carries no script, no external
resource and a Content-Security-Policy that forbids both.
"""
from __future__ import annotations

import html
import re
from typing import Any

OFFENDERS_SHOWN = 5

_STATUS_WORD = {"pass": "Pass", "fail": "Fail", "warn": "Warning", "info": "Info", "not_evaluated": "Not evaluated"}


def _fmt(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _offender_text(o: dict) -> str:
    """One short line for an offender (activity or link)."""
    if "task_code" in o:
        name = f" {o['task_name']}" if o.get("task_name") else ""
        extra = [f"{k.replace('_', ' ')} {_fmt(v)}" for k, v in o.items() if k not in ("task_code", "task_name")]
        return f"{o['task_code']}{name}" + (f" ({', '.join(extra)})" if extra else "")
    if "pred" in o and "succ" in o:
        bits = [f"{k.replace('_', ' ')} {_fmt(v)}" for k, v in o.items() if k not in ("pred", "succ")]
        return f"{o['pred']} to {o['succ']}" + (f" ({', '.join(bits)})" if bits else "")
    return ", ".join(f"{k} {_fmt(v)}" for k, v in o.items())


def build_sections(summary: dict, dcma: dict, integrity: dict, comparison: dict | None = None) -> dict:
    """Arrange the analysis results as plain data: a title, a list of sections, each a list of blocks.

    Block kinds: ("para", text), ("kv", [(label, value)]), ("table", header, rows, status_column_or_None),
    ("list", [text]). Both renderers read this, so the two formats cannot drift apart.
    """
    names = ", ".join(n for n in dcma.get("project_names") or [] if n) or "Schedule"
    sections: list[tuple[str, list]] = []

    status = summary.get("status_breakdown", {})
    sections.append(("Overview", [
        ("kv", [
            ("Project", names),
            ("Data date", _fmt(dcma.get("data_date") and dcma["data_date"][:10])),
            ("Schedule start", _fmt(summary.get("schedule_start") and summary["schedule_start"][:10])),
            ("Schedule finish", _fmt(summary.get("schedule_finish") and summary["schedule_finish"][:10])),
            ("Activities", _fmt(summary.get("total_activities"))),
            ("Not started / in progress / complete",
             f"{_fmt(status.get('not_started'))} / {_fmt(status.get('in_progress'))} / {_fmt(status.get('completed'))}"),
            ("Critical activities", _fmt(summary.get("critical_activities"))),
            ("Relationships", _fmt(summary.get("total_relationships"))),
        ]),
    ]))

    # Headline: what needs attention first.
    failing = [m for m in dcma["metrics"] if m["status"] == "fail"]
    bad_checks = [c for c in integrity["checks"] if c["status"] == "fail"]
    warn_checks = [c for c in integrity["checks"] if c["status"] == "warn"]
    lines = [
        f"DCMA 14-point: {dcma['passed']} passed, {dcma['failed']} failed"
        + (f" ({', '.join('#' + str(m['number']) for m in failing)})" if failing else "")
        + (f", not evaluated: {', '.join('#' + str(n) for n in dcma['not_evaluated'])}" if dcma["not_evaluated"] else "") + ".",
        f"Update integrity: {integrity['failed']} failed, {integrity['warnings']} warnings, {integrity['passed']} passed"
        + (f" ({', '.join(c['name'] for c in bad_checks)})" if bad_checks else "") + ".",
    ]
    if comparison:
        s = comparison["summary"]
        shift = s.get("project_finish_shift_calendar_days")
        lines.append("Against the earlier update: project finish "
                     + ("is unchanged" if not shift else f"moved {shift:+d} calendar days")
                     + f", {s['added']} activities added, {s['removed']} removed, {s['changed']} changed.")
    sections.append(("Headline", [("list", lines)]))

    # DCMA
    rows = []
    for m in dcma["metrics"]:
        thr = "" if m["threshold"] is None else f"{m['rule']} {_fmt(m['threshold'])}"
        rows.append([str(m["number"]), m["name"], f"{_fmt(m['value'])} {m['unit']}".strip(), thr,
                     _STATUS_WORD.get(m["status"], m["status"]), _fmt(m["offender_count"])])
    blocks: list = [("table", ["#", "Metric", "Value", "Limit", "Result", "Offenders"], rows, 4)]
    for m in dcma["metrics"]:
        if m["offenders"]:
            more = m["offender_count"] - min(len(m["offenders"]), OFFENDERS_SHOWN)
            items = [_offender_text(o) for o in m["offenders"][:OFFENDERS_SHOWN]]
            if more > 0:
                items.append(f"and {more} more")
            blocks.append(("para", f"#{m['number']} {m['name']}: offenders"))
            blocks.append(("list", items))
    sections.append(("DCMA 14-point assessment", blocks))

    # Integrity
    mode = integrity["progress_handling"]["mode"]
    rows = [[c["name"], _STATUS_WORD.get(c["status"], c["status"]), str(c["count"])] for c in integrity["checks"]]
    blocks = [("para", mode), ("table", ["Check", "Result", "Count"], rows, 1)]
    for c in integrity["checks"]:
        if c["offenders"]:
            more = c["count"] - min(len(c["offenders"]), OFFENDERS_SHOWN)
            items = []
            for o in c["offenders"][:OFFENDERS_SHOWN]:
                text = _offender_text(o)
                if o.get("retained_logic_effect"):
                    text += ": " + o["retained_logic_effect"]
                items.append(text)
            if more > 0:
                items.append(f"and {more} more")
            blocks.append(("para", f"{c['name']}: offenders"))
            blocks.append(("list", items))
    sections.append(("Update integrity", blocks))

    # Comparison
    if comparison:
        s, slip = comparison["summary"], comparison["slip_analysis"]
        blocks = [("kv", [
            ("Old data date", _fmt(s["old_data_date"] and s["old_data_date"][:10])),
            ("New data date", _fmt(s["new_data_date"] and s["new_data_date"][:10])),
            ("Old project finish", _fmt(s["old_project_finish"] and s["old_project_finish"][:10])),
            ("New project finish", _fmt(s["new_project_finish"] and s["new_project_finish"][:10])),
            ("Finish shift", f"{_fmt(slip['finish_shift_calendar_days'])} calendar days, "
                             f"{_fmt(slip['finish_shift_working_days'])} working days"),
            ("Explained / unexplained working days",
             f"{_fmt(slip['explained_working_days'])} / {_fmt(slip['unexplained_working_days'])}"),
            ("Activities added / removed / changed", f"{s['added']} / {s['removed']} / {s['changed']}"),
            ("Relationships added / removed / changed",
             f"{s['relationships_added']} / {s['relationships_removed']} / {s['relationships_changed']}"),
            ("Critical activities old / new", f"{s['critical_activities_old']} / {s['critical_activities_new']}"),
        ])]
        if slip["unexplained_likely_from"]:
            blocks.append(("para", "The unexplained part likely comes from " + "; ".join(slip["unexplained_likely_from"]) + "."))
        if slip["drivers"]:
            rows = [[d["task_code"], d["task_name"] or "", d["cause"].replace("_", " "),
                     "n/a" if d["effect_working_days"] is None else f"{d['effect_working_days']:+g}",
                     "new path" if d["on_new_driving_path"] else "old path"] for d in slip["drivers"]]
            blocks.append(("table", ["Activity", "Name", "Cause", "Working days", "Path"], rows, None))
        if slip["new_driving_path"]:
            blocks.append(("para", "Driving path now: " + " > ".join(slip["new_driving_path"])))
        if comparison["entered_critical_path"]:
            blocks.append(("para", "Entered the critical path: " + ", ".join(comparison["entered_critical_path"][:20])))
        if comparison["left_critical_path"]:
            blocks.append(("para", "Left the critical path: " + ", ".join(comparison["left_critical_path"][:20])))
        blocks.append(("para", slip["note"]))
        sections.append(("Comparison with the earlier update", blocks))

    notes = list(dcma.get("caveats", [])) + list(integrity.get("caveats", []))
    sections.append(("Method and limits", [("list", notes)]))
    return {"title": f"Schedule review: {names}", "sections": sections}


# ── Markdown ───────────────────────────────────────────────────────────────────────────────────────

def _md(text: Any) -> str:
    """Make file-supplied text safe inside a Markdown table cell or list item."""
    s = re.sub(r"\s+", " ", str(text))
    for ch in ("\\", "|", "`", "<", ">", "[", "]", "*", "_", "#"):
        s = s.replace(ch, "\\" + ch)
    return s


def render_markdown(doc: dict, footer: str) -> str:
    out = [f"# {_md(doc['title'])}", ""]
    for heading, blocks in doc["sections"]:
        out += [f"## {_md(heading)}", ""]
        for b in blocks:
            kind = b[0]
            if kind == "para":
                out += [_md(b[1]), ""]
            elif kind == "kv":
                out += ["| | |", "|---|---|"] + [f"| {_md(k)} | {_md(v)} |" for k, v in b[1]] + [""]
            elif kind == "table":
                out += ["| " + " | ".join(_md(h) for h in b[1]) + " |", "|" + "---|" * len(b[1])]
                out += ["| " + " | ".join(_md(c) for c in row) + " |" for row in b[2]] + [""]
            elif kind == "list":
                out += [f"- {_md(i)}" for i in b[1]] + [""]
    out += ["---", _md(footer), ""]
    return "\n".join(out)


# ── HTML ─────────────────────────────────────────────────────────────────────────────────────────

_CSS = """
body{font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1b1f24}
h1{font-size:1.6rem;margin-bottom:.25rem}h2{font-size:1.2rem;margin-top:2rem;border-bottom:1px solid #d0d7de;padding-bottom:.2rem}
table{border-collapse:collapse;width:100%;margin:.75rem 0}th,td{text-align:left;padding:.35rem .6rem;border-bottom:1px solid #e5e8eb;vertical-align:top}
th{background:#f6f8fa}td.num{text-align:right}
.s-fail{color:#a40e26;font-weight:600}.s-warn{color:#8a5a00;font-weight:600}.s-pass{color:#1a7f37;font-weight:600}
.s-info,.s-not_evaluated{color:#57606a}
ul{padding-left:1.2rem}footer{margin-top:2.5rem;color:#57606a;font-size:.85rem}
@media print{body{margin:0;max-width:none}}
"""

_CSP = "default-src 'none'; style-src 'unsafe-inline'"


def _h(text: Any) -> str:
    return html.escape(str(text), quote=True)


def render_html(doc: dict, footer: str) -> str:
    p = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
         f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f"<title>{_h(doc['title'])}</title>", f"<style>{_CSS}</style></head><body>", f"<h1>{_h(doc['title'])}</h1>"]
    for heading, blocks in doc["sections"]:
        p.append(f"<h2>{_h(heading)}</h2>")
        for b in blocks:
            kind = b[0]
            if kind == "para":
                p.append(f"<p>{_h(b[1])}</p>")
            elif kind == "kv":
                p.append("<table>" + "".join(f"<tr><th scope=\"row\">{_h(k)}</th><td>{_h(v)}</td></tr>" for k, v in b[1]) + "</table>")
            elif kind == "table":
                head = "".join(f'<th scope="col">{_h(h)}</th>' for h in b[1])
                rows = []
                for row in b[2]:
                    cells = []
                    for i, c in enumerate(row):
                        if b[3] is not None and i == b[3]:
                            key = next((k for k, w in _STATUS_WORD.items() if w == c), "info")
                            cells.append(f'<td class="s-{key}">{_h(c)}</td>')
                        else:
                            cells.append(f"<td>{_h(c)}</td>")
                    rows.append("<tr>" + "".join(cells) + "</tr>")
                p.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")
            elif kind == "list":
                p.append("<ul>" + "".join(f"<li>{_h(i)}</li>" for i in b[1]) + "</ul>")
    p.append(f"<footer>{_h(footer)}</footer></body></html>")
    return "\n".join(p)
