"""
Primavera P6 XER MCP Server
============================
A full-featured MCP server for PyP6XER, exposing:
  • 19 Tools   – parse, query, analyze, quality-check and compare XER schedules
  • 3 Resources – live project / activities / resources data feeds
  • 2 Prompts   – guided analysis and reporting prompt generators

Run (development / inspector):
    uv run mcp dev src/p6xer_mcp_server/server.py

Run (stdio, for Claude Desktop / Claude Code):
    uv run p6xer-mcp-server
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from collections import OrderedDict
from typing import Any

# ── MCP ──────────────────────────────────────────────────────────────────────
# mcp 2.x renamed FastMCP to MCPServer; mcp 1.x still has FastMCP. Support both.
try:
    from mcp.server.mcpserver import MCPServer as _Server  # mcp 2.x

    _V2 = True
except ImportError:
    try:
        from mcp.server.fastmcp import FastMCP as _Server  # mcp 1.x

        _V2 = False
    except ImportError:
        print("Error: mcp not installed. Run: pip install 'mcp[cli]'", file=sys.stderr)
        sys.exit(1)

from mcp.types import ToolAnnotations

# ── PyP6XER ──────────────────────────────────────────────────────────────────
from p6xer_mcp_server import __version__
from p6xer_mcp_server.analysis import (
    build_snapshot, compare_snapshots, dcma14, integrity_check, parse_date, trend_series,
)
from p6xer_mcp_server.review import review_update as _review_update
from p6xer_mcp_server.report import build_sections, render_html, render_markdown
from p6xer_mcp_server.xer_input import XerFormatError, prepare  # noqa: F401

try:
    from xerparser.reader import Reader  # type: ignore
except ImportError:
    print("Error: PyP6XER not installed. Run: pip install PyP6XER", file=sys.stderr)
    sys.exit(1)

mcp = _Server(
    "p6xer-mcp-server",
    **({"version": __version__} if _V2 else {}),
    instructions=(
        "P6XER — Primavera P6 Schedule Analyzer\n"
        "Use this server to parse, query, and analyze Primavera P6 XER schedule files. "
        "Start with parse_xer_file to load a file, then use the other tools to query "
        "activities, resources, critical path, earned value, and schedule quality."
    ),
)
# Every tool except write_schedule_report only reads a local file; nothing is sent anywhere.
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
# The one tool that writes: a report file next to the input. It can replace an earlier report only when asked to.
WRITES_REPORT = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)

if not _V2:
    # FastMCP 1.x does not take a version argument; without this, initialize reports the MCP library's version.
    mcp._mcp_server.version = __version__

# ═══════════════════════════════════════════════════════════════════════════════
# Internal helpers
# ═══════════════════════════════════════════════════════════════════════════════

class _Xer:
    """A parsed XER file with every collection as a read-only tuple.

    PyP6Xer's collections (projects, activities, resources, calendars, WBS, relationships,
    resource assignments) are one-shot iterators: a second loop over the same collection yields
    nothing, and `list()` on some of them raises. Reading their backing lists once here makes
    every tool safe to loop as often as it needs. Tuples keep a cached file from being changed
    by a tool. `raw` is the untouched Reader.
    """

    _BACKING = {
        "projects": "_projects",
        "activities": "activities",
        "resources": "_rsrcs",
        "calendars": "_calendars",
        "wbss": "_wbss",
        "relations": "task_pred",
        "activityresources": "_taskrsrc",
        "schedoptions": "_schoptions",
    }
    _READER_ATTR = {"schedoptions": "scheduleoptions"}  # the Reader's name for the collection

    def __init__(self, reader: Reader, warnings: list[str] | None = None):
        self.raw = reader
        self.warnings = tuple(warnings or ())
        for name, backing in self._BACKING.items():
            collection = getattr(reader, self._READER_ATTR.get(name, name), None)
            items = getattr(collection, backing, None)
            setattr(self, name, tuple(items) if items is not None else ())


# ── Parse cache ──────────────────────────────────────────────────────────────
# Parsing takes a second or two for a large file and every tool call used to repeat it. Parsed files
# are kept in a small least-recently-used cache keyed on the file's real path, modified time and size,
# so an edited or replaced file is always read again. A parsed file takes far more memory than its
# size on disk (roughly 150 to 200 times), so the cache is small and skips very large files.
#   P6XER_CACHE_ENTRIES   files kept in memory (default 3; 0 turns the cache off)
#   P6XER_CACHE_MAX_MB    largest file that is cached, in MB on disk (default 64)
_CACHE: "OrderedDict[tuple, _Xer]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_STATS = {"hits": 0, "misses": 0}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _cache_clear() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()
        _CACHE_STATS.update(hits=0, misses=0)


def _parse(file_path: str) -> _Xer:
    """Check the file's bytes, clean them if needed, and parse."""
    with open(file_path, "rb") as fh:
        raw = fh.read()
    prepared = prepare(raw, os.path.basename(file_path))
    if not prepared.changed:
        return _Xer(Reader(file_path), prepared.warnings)
    fd, tmp = tempfile.mkstemp(suffix=".xer")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(prepared.text)
        return _Xer(Reader(tmp), prepared.warnings)
    finally:
        os.unlink(tmp)


def _load(file_path: str) -> _Xer:
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"XER file not found: {file_path}")
    entries = _env_int("P6XER_CACHE_ENTRIES", 3)
    stat = os.stat(file_path)
    cacheable = entries > 0 and stat.st_size <= _env_int("P6XER_CACHE_MAX_MB", 64) * 1024 * 1024
    key = (os.path.realpath(file_path), stat.st_mtime_ns, stat.st_size)

    if cacheable:
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
            if cached is not None:
                _CACHE.move_to_end(key)
                _CACHE_STATS["hits"] += 1
                return cached

    parsed = _parse(file_path)
    if cacheable:
        with _CACHE_LOCK:
            _CACHE_STATS["misses"] += 1
            # Drop older versions of the same file, then the least recently used entries.
            for old in [k for k in _CACHE if k[0] == key[0]]:
                del _CACHE[old]
            _CACHE[key] = parsed
            while len(_CACHE) > entries:
                _CACHE.popitem(last=False)
    return parsed


def _s(val: Any) -> Any:
    """Safe JSON-serialisable value."""
    if val is None:
        return None
    try:
        json.dumps(val)
        return val
    except (TypeError, ValueError):
        return str(val)


def _d(val: Any) -> str | None:
    """Stringify a date/None safely."""
    return str(val) if val is not None else None


def _is_critical(a) -> bool:
    """Incomplete activity with total float of zero or less. Level-of-effort and WBS summary activities
    take their dates from other work and have no float of their own, so they are never critical."""
    return (
        getattr(a, "total_float_hr_cnt", None) is not None
        and float(getattr(a, "total_float_hr_cnt", 1)) <= 0
        and getattr(a, "status_code", "") != "TK_Complete"
        and getattr(a, "task_type", "") not in ("TT_LOE", "TT_WBS")
    )


def _activity_dict(a) -> dict:
    return {
        "task_id":            _s(getattr(a, "task_id", None)),
        "task_code":          _s(getattr(a, "task_code", None)),
        "task_name":          _s(getattr(a, "task_name", None)),
        "status_code":        _s(getattr(a, "status_code", None)),
        "task_type":          _s(getattr(a, "task_type", None)),
        "duration":           _s(getattr(a, "duration", None)),
        "total_float_hr_cnt": _s(getattr(a, "total_float_hr_cnt", None)),
        "free_float_hr_cnt":  _s(getattr(a, "free_float_hr_cnt", None)),
        "phys_complete_pct":  _s(getattr(a, "phys_complete_pct", None)),
        "early_start_date":   _d(getattr(a, "early_start_date", None)),
        "early_end_date":     _d(getattr(a, "early_end_date", None)),
        "late_start_date":    _d(getattr(a, "late_start_date", None)),
        "late_end_date":      _d(getattr(a, "late_end_date", None)),
        "act_start_date":     _d(getattr(a, "act_start_date", None)),
        "act_end_date":       _d(getattr(a, "act_end_date", None)),
        "target_start_date":  _d(getattr(a, "target_start_date", None)),
        "target_end_date":    _d(getattr(a, "target_end_date", None)),
        "wbs_id":             _s(getattr(a, "wbs_id", None)),
        "clndr_id":           _s(getattr(a, "clndr_id", None)),
        "proj_id":            _s(getattr(a, "proj_id", None)),
    }


def _project_dict(p) -> dict:
    activities = list(getattr(p, "activities", []))
    return {
        "proj_id":          _s(getattr(p, "proj_id", None)),
        "proj_short_name":  _s(getattr(p, "proj_short_name", None)),
        "proj_name":        _s(getattr(p, "proj_long_name", getattr(p, "proj_name", None))),
        "scd_start_date":   _d(getattr(p, "scd_start_date", getattr(p, "plan_start_date", None))),
        "scd_end_date":     _d(getattr(p, "scd_end_date",   getattr(p, "plan_end_date",   None))),
        "last_recalc_date": _d(getattr(p, "last_recalc_date", None)),
        "activity_count":   len(activities),
        "completed":   sum(1 for a in activities if getattr(a, "status_code", "") == "TK_Complete"),
        "in_progress": sum(1 for a in activities if getattr(a, "status_code", "") == "TK_Active"),
        "not_started": sum(1 for a in activities if getattr(a, "status_code", "") == "TK_NotStart"),
    }


def _resource_dict(r) -> dict:
    return {
        "rsrc_id":        _s(getattr(r, "rsrc_id", None)),
        "rsrc_name":      _s(getattr(r, "rsrc_name", None)),
        "rsrc_short_name":_s(getattr(r, "rsrc_short_name", None)),
        "rsrc_type":      _s(getattr(r, "rsrc_type", None)),
        "email_addr":     _s(getattr(r, "email_addr", None)),
        "parent_rsrc_id": _s(getattr(r, "parent_rsrc_id", None)),
    }


def _wbs_dict(w) -> dict:
    return {
        "wbs_id":        _s(getattr(w, "wbs_id", None)),
        "wbs_name":      _s(getattr(w, "wbs_name", None)),
        "wbs_short_name":_s(getattr(w, "wbs_short_name", None)),
        "parent_wbs_id": _s(getattr(w, "parent_wbs_id", None)),
        "proj_id":       _s(getattr(w, "proj_id", None)),
        "seq_num":       _s(getattr(w, "seq_num", None)),
    }


def _filter_activities(xer: _Xer, project_id: str | None, project_short_name: str | None):
    """Return activities filtered by project_id OR project_short_name (both optional)."""
    acts = list(xer.activities)
    if project_id:
        acts = [a for a in acts if str(getattr(a, "proj_id", "")) == str(project_id)]
    elif project_short_name:
        ids = {
            getattr(p, "proj_id", None) for p in xer.projects
            if getattr(p, "proj_short_name", "") == project_short_name
        }
        acts = [a for a in acts if getattr(a, "proj_id", None) in ids]
    return acts


# Every tool response stays under roughly 10k tokens. Lists are paged by row count and cut off by a
# character budget measured on the same indented JSON FastMCP sends, so one call cannot flood the
# model's context. Callers page further with `offset`; `next_offset` is set whenever rows remain.
MAX_RESPONSE_CHARS = 30_000
MAX_LIMIT = 500


def _page(items: list, offset: int = 0, limit: int = 100, build=lambda x: x, overhead: int = 1_500) -> tuple[list, dict]:
    """Return (rows, meta) for one page of `items`, built lazily and capped by size.

    meta has total, offset, returned, truncated and next_offset. `truncated` is True when rows
    remain after this page, whether the cut was the limit or the size budget.
    """
    total = len(items)
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), MAX_LIMIT))
    rows: list = []
    size = overhead
    for item in items[offset:offset + limit]:
        row = build(item)
        row_size = len(json.dumps(row, indent=2, default=str)) + 2
        if rows and size + row_size > MAX_RESPONSE_CHARS:
            break
        rows.append(row)
        size += row_size
    end = offset + len(rows)
    meta = {
        "total_matching": total,
        "offset": offset,
        "returned": len(rows),
        "truncated": end < total,
        "next_offset": end if end < total else None,
    }
    return rows, meta


# ═══════════════════════════════════════════════════════════════════════════════
# TOOLS
# ═══════════════════════════════════════════════════════════════════════════════

@mcp.tool(title="Parse XER file", annotations=READ_ONLY)
def parse_xer_file(file_path: str) -> dict:
    """
    Parse a Primavera P6 XER file and return basic project information:
    project list with status breakdowns, total activities, resources, calendars,
    WBS elements, and relationships.
    """
    try:
        xer = _load(file_path)
        projects = xer.projects
        project_rows, project_meta = _page(projects, 0, 50, _project_dict)
        return {
            "file_path":           file_path,
            "projects":            project_rows,
            "projects_truncated":  project_meta["truncated"],
            "total_projects":      len(projects),
            "total_activities":    len(xer.activities),
            "total_resources":     len(list(xer.resources)),
            "total_calendars":     len(list(xer.calendars)),
            "total_wbs":           len(list(xer.wbss)),
            "total_relationships": len(list(xer.relations)),
            **({"warnings": list(xer.warnings)} if xer.warnings else {}),
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List project activities", annotations=READ_ONLY)
def get_project_activities(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    status: str | None = None,
    task_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    Get activities from an XER file, one page at a time.

    Filter options:
    - project_id: numeric P6 project ID
    - project_short_name: project short name string
    - status: TK_NotStart | TK_Active | TK_Complete
    - task_type: TT_Task | TT_Mile | TT_FinMile | TT_WBS
    - limit: max rows per page (default 100, at most 500)
    - offset: rows to skip. When `truncated` is true, call again with `next_offset`.
    The response is also cut at about 10k tokens, so a page can hold fewer rows than `limit`.
    """
    try:
        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        if status:
            acts = [a for a in acts if getattr(a, "status_code", "") == status]
        if task_type:
            acts = [a for a in acts if getattr(a, "task_type", "") == task_type]
        rows, meta = _page(acts, offset, limit, _activity_dict)
        return {
            "file_path":           file_path,
            "project_id":          project_id,
            "project_short_name":  project_short_name,
            **meta,
            "activities":          rows,
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Get critical path", annotations=READ_ONLY)
def get_critical_path(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """
    Find critical path activities (total float <= 0, incomplete only).
    Results are sorted by early start date ascending and returned one page at a time.
    Accepts either project_id (numeric) or project_short_name as a filter.
    The summary (count, status split, earliest and latest early dates) comes first; page through
    `critical_activities` with `limit` (default 50, at most 500) and `offset`. When `truncated`
    is true, call again with `next_offset`.
    """
    try:
        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        critical = sorted(
            [
                a for a in acts
                if _is_critical(a)
            ],
            key=lambda a: str(getattr(a, "early_start_date", None) or ""),
        )
        starts = [str(getattr(a, "early_start_date", None)) for a in critical if getattr(a, "early_start_date", None)]
        ends = [str(getattr(a, "early_end_date", None)) for a in critical if getattr(a, "early_end_date", None)]
        rows, meta = _page(critical, offset, limit, _activity_dict)
        return {
            "file_path":                 file_path,
            "project_id":                project_id,
            "project_short_name":        project_short_name,
            "critical_activities_count": len(critical),
            "summary": {
                "in_progress":      sum(1 for a in critical if getattr(a, "status_code", "") == "TK_Active"),
                "not_started":      sum(1 for a in critical if getattr(a, "status_code", "") == "TK_NotStart"),
                "negative_float":   sum(1 for a in critical if float(getattr(a, "total_float_hr_cnt", 0)) < 0),
                "earliest_start":   min(starts) if starts else None,
                "latest_finish":    max(ends) if ends else None,
            },
            **meta,
            "critical_activities":       rows,
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Analyze resource utilization", annotations=READ_ONLY)
def analyze_resource_utilization(
    file_path: str,
    max_hours_per_year: float = 2080,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """
    Summarize resource utilization: planned/actual hours and costs per resource.
    Labor resources (RT_Labor) are flagged as over_allocated if planned hours
    exceed max_hours_per_year (default 2080 = 40 hrs/week x 52 weeks).
    Results are sorted by planned hours descending and returned one page at a time
    (`limit` default 50, at most 500; `offset`; when `truncated` is true, call again with
    `next_offset`). `resources_count` is the total across all pages.
    """
    try:
        xer = _load(file_path)
        rsrc_map = {r.rsrc_id: r for r in xer.resources}
        util: dict[Any, dict] = {}

        for a in xer.activityresources:
            rid = getattr(a, "rsrc_id", None)
            if rid is None:
                continue
            if rid not in util:
                rsrc = rsrc_map.get(rid)
                util[rid] = {
                    "rsrc_id":          _s(rid),
                    "rsrc_name":        _s(getattr(rsrc, "rsrc_name", None)) if rsrc else None,
                    "rsrc_type":        _s(getattr(rsrc, "rsrc_type", None)) if rsrc else None,
                    "assignments_count":0,
                    "total_target_qty": 0.0,
                    "total_target_cost":0.0,
                    "total_actual_qty": 0.0,
                    "total_actual_cost":0.0,
                }
            u = util[rid]
            u["assignments_count"] += 1
            u["total_target_qty"]  += float(getattr(a, "target_qty",  0) or 0)
            u["total_target_cost"] += float(getattr(a, "target_cost", 0) or 0)
            u["total_actual_qty"]  += float(getattr(a, "act_reg_qty", 0) or 0) + float(getattr(a, "act_ot_qty",  0) or 0)
            u["total_actual_cost"] += float(getattr(a, "act_reg_cost",0) or 0) + float(getattr(a, "act_ot_cost", 0) or 0)

        result = []
        for u in util.values():
            u["total_target_qty"]  = round(u["total_target_qty"],  2)
            u["total_target_cost"] = round(u["total_target_cost"], 2)
            u["total_actual_qty"]  = round(u["total_actual_qty"],  2)
            u["total_actual_cost"] = round(u["total_actual_cost"], 2)
            if u["rsrc_type"] == "RT_Labor":
                u["over_allocated"]  = u["total_target_qty"] > max_hours_per_year
                u["utilization_pct"] = round(u["total_target_qty"] / max_hours_per_year * 100, 1)
            result.append(u)

        result.sort(key=lambda x: x["total_target_qty"], reverse=True)
        rows, meta = _page(result, offset, limit)
        return {
            "file_path":           file_path,
            "resources_count":     len(result),
            "over_allocated_count":sum(1 for u in result if u.get("over_allocated")),
            "max_hours_threshold": max_hours_per_year,
            **meta,
            "resources":           rows,
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Check schedule quality", annotations=READ_ONLY)
def check_schedule_quality(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    long_duration_days: float = 20,
    high_float_days: float = 44,
    max_items_per_issue: int = 25,
) -> dict:
    """
    DCMA-style schedule quality check on open/in-progress activities.

    `summary` always holds the full count for every issue type. `details` lists at most
    `max_items_per_issue` examples per type (default 25); `details_truncated` says which
    types have more. For the complete DCMA assessment use run_dcma_14_assessment.

    Identifies:
    - Activities missing predecessors (excluding start milestones)
    - Activities missing successors (excluding finish milestones)
    - Long-duration activities (threshold: long_duration_days, default 20)
    - High-float activities (threshold: high_float_days, default 44)
    - TT_Task activities without any resource assignment
    - Activities missing early start dates
    """
    try:
        xer = _load(file_path)
        HOURS_PER_DAY = 8.0
        acts = _filter_activities(xer, project_id, project_short_name)
        open_acts = [a for a in acts if getattr(a, "status_code", "") in ("TK_NotStart", "TK_Active")]

        # Use relation table for accurate pred/succ detection
        relations = xer.relations
        tasks_with_preds = {getattr(r, "task_id",      None) for r in relations}
        tasks_with_succs = {getattr(r, "pred_task_id", None) for r in relations}
        tasks_with_rsrc  = {getattr(a, "task_id",      None) for a in xer.activityresources}

        issues: dict[str, list] = {
            "no_predecessors":        [],
            "no_successors":          [],
            "long_duration":          [],
            "high_float":             [],
            "no_resource_assignment": [],
            "missing_dates":          [],
        }

        for act in open_acts:
            tid    = getattr(act, "task_id",           None)
            tcode  = getattr(act, "task_code",         "?")
            tname  = getattr(act, "task_name",         "?")
            ttype  = getattr(act, "task_type",         "")
            dur    = getattr(act, "duration",          None)
            tfloat = getattr(act, "total_float_hr_cnt",None)
            estart = getattr(act, "early_start_date",  None)
            ref    = {"task_code": tcode, "task_name": tname}

            if tid not in tasks_with_preds and ttype != "TT_Mile":
                issues["no_predecessors"].append(ref)

            if tid not in tasks_with_succs and ttype not in ("TT_FinMile", "TT_Mile"):
                issues["no_successors"].append(ref)

            if dur is not None:
                dur_days = float(dur)  # already in days (activity.duration)
                if dur_days > long_duration_days:
                    issues["long_duration"].append({**ref, "duration_days": round(dur_days, 1)})

            if tfloat is not None:
                float_days = float(tfloat) / HOURS_PER_DAY
                if float_days > high_float_days:
                    issues["high_float"].append({**ref, "float_days": round(float_days, 1)})

            if ttype == "TT_Task" and tid not in tasks_with_rsrc:
                issues["no_resource_assignment"].append(ref)

            if estart is None and ttype != "TT_Mile":
                issues["missing_dates"].append(ref)

        counts = {k: len(v) for k, v in issues.items()}
        cap = max(1, min(int(max_items_per_issue), 200))
        details = {k: v[:cap] for k, v in issues.items()}
        details_truncated = {k: len(v) > cap for k, v in issues.items()}
        return {
            "file_path":                      file_path,
            "project_id":                     project_id,
            "project_short_name":             project_short_name,
            "total_open_activities_checked":  len(open_acts),
            "total_issues_found":             sum(counts.values()),
            "summary":                        counts,
            "details_truncated":              details_truncated,
            "details":                        details,
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List resources", annotations=READ_ONLY)
def get_resources(
    file_path: str,
    rsrc_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    List resources in an XER file, one page at a time (`limit` default 100, at most 500;
    `offset`; when `truncated` is true, call again with `next_offset`).
    Optionally filter by type: RT_Labor | RT_Mat | RT_Equip
    """
    try:
        xer = _load(file_path)
        resources = list(xer.resources)
        if rsrc_type:
            resources = [r for r in resources if getattr(r, "rsrc_type", "") == rsrc_type]
        rows, meta = _page(resources, offset, limit, _resource_dict)
        return {"count": len(resources), **meta, "resources": rows}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List resource assignments", annotations=READ_ONLY)
def get_resource_assignments(
    file_path: str,
    rsrc_name: str | None = None,
    task_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    Get resource-activity assignments, enriched with resource and activity names, one page at
    a time (`limit` default 100, at most 500; `offset`; when `truncated` is true, call again
    with `next_offset`).
    - rsrc_name: partial match on resource name (case-insensitive)
    - task_code: exact match on activity task code
    """
    try:
        xer = _load(file_path)
        rsrc_map = {r.rsrc_id: r for r in xer.resources}
        task_map = {a.task_id: a for a in xer.activities}
        assignments = list(xer.activityresources)

        if rsrc_name:
            ids = {r.rsrc_id for r in xer.resources
                   if rsrc_name.lower() in (getattr(r, "rsrc_name", "") or "").lower()}
            assignments = [a for a in assignments if getattr(a, "rsrc_id", None) in ids]

        if task_code:
            ids2 = {t.task_id for t in xer.activities
                    if (getattr(t, "task_code", "") or "").lower() == task_code.lower()}
            assignments = [a for a in assignments if getattr(a, "task_id", None) in ids2]

        def build(a):
            rsrc = rsrc_map.get(getattr(a, "rsrc_id", None))
            task = task_map.get(getattr(a, "task_id", None))
            return {
                "taskrsrc_id":  _s(getattr(a,    "taskrsrc_id", None)),
                "task_id":      _s(getattr(a,    "task_id",     None)),
                "task_code":    _s(getattr(task, "task_code",   None)) if task else None,
                "task_name":    _s(getattr(task, "task_name",   None)) if task else None,
                "rsrc_id":      _s(getattr(a,    "rsrc_id",     None)),
                "rsrc_name":    _s(getattr(rsrc,  "rsrc_name",  None)) if rsrc else None,
                "rsrc_type":    _s(getattr(rsrc,  "rsrc_type",  None)) if rsrc else None,
                "target_qty":   _s(getattr(a, "target_qty",     None)),
                "target_cost":  _s(getattr(a, "target_cost",    None)),
                "act_reg_qty":  _s(getattr(a, "act_reg_qty",    None)),
                "act_reg_cost": _s(getattr(a, "act_reg_cost",   None)),
                "act_ot_qty":   _s(getattr(a, "act_ot_qty",     None)),
                "act_ot_cost":  _s(getattr(a, "act_ot_cost",    None)),
            }

        rows, meta = _page(assignments, offset, limit, build)
        return {**meta, "assignments": rows}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List WBS elements", annotations=READ_ONLY)
def get_wbs(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict:
    """
    Get the Work Breakdown Structure (WBS) hierarchy, optionally filtered by project, one page
    at a time (`limit` default 200, at most 500; `offset`; when `truncated` is true, call again
    with `next_offset`).
    """
    try:
        xer = _load(file_path)
        wbs_list = list(xer.wbss)
        if project_id:
            wbs_list = [w for w in wbs_list if str(getattr(w, "proj_id", "")) == str(project_id)]
        elif project_short_name:
            ids = {getattr(p, "proj_id", None) for p in xer.projects
                   if getattr(p, "proj_short_name", "") == project_short_name}
            wbs_list = [w for w in wbs_list if getattr(w, "proj_id", None) in ids]
        rows, meta = _page(wbs_list, offset, limit, _wbs_dict)
        return {"count": len(wbs_list), **meta, "wbs": rows}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List relationships", annotations=READ_ONLY)
def get_relationships(
    file_path: str,
    task_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    Get activity predecessor/successor relationships, enriched with task codes, one page at a
    time (`limit` default 100, at most 500; `offset`; when `truncated` is true, call again with
    `next_offset`).
    If task_code is supplied, returns only relationships where that activity
    appears as the successor or as the predecessor.
    """
    try:
        xer = _load(file_path)
        task_map = {a.task_id: a for a in xer.activities}
        rels = list(xer.relations)

        if task_code:
            target = {t.task_id for t in xer.activities
                      if (getattr(t, "task_code", "") or "").lower() == task_code.lower()}
            rels = [r for r in rels
                    if getattr(r, "task_id",      None) in target
                    or getattr(r, "pred_task_id", None) in target]

        def build(r):
            task = task_map.get(getattr(r, "task_id",      None))
            pred = task_map.get(getattr(r, "pred_task_id", None))
            return {
                "task_pred_id":   _s(getattr(r, "task_pred_id",  None)),
                "task_id":        _s(getattr(r, "task_id",       None)),
                "task_code":      _s(getattr(task, "task_code",  None)) if task else None,
                "pred_task_id":   _s(getattr(r, "pred_task_id",  None)),
                "pred_task_code": _s(getattr(pred, "task_code",  None)) if pred else None,
                "pred_type":      _s(getattr(r, "pred_type",     None)),
                "lag_hr_cnt":     _s(getattr(r, "lag_hr_cnt",    None)),
            }

        rows, meta = _page(rels, offset, limit, build)
        return {**meta, "relationships": rows}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="List calendars", annotations=READ_ONLY)
def get_calendars(file_path: str, limit: int = 100, offset: int = 0) -> dict:
    """
    List calendar definitions in the XER file with hours-per-period data, one page at a time
    (`limit` default 100, at most 500; `offset`; when `truncated` is true, call again with
    `next_offset`).
    """
    try:
        xer = _load(file_path)
        cals = [
            {
                "clndr_id":    _s(getattr(c, "clndr_id",    None)),
                "clndr_name":  _s(getattr(c, "clndr_name",  None)),
                "clndr_type":  _s(getattr(c, "clndr_type",  None)),
                "day_hr_cnt":  _s(getattr(c, "day_hr_cnt",  None)),
                "week_hr_cnt": _s(getattr(c, "week_hr_cnt", None)),
                "month_hr_cnt":_s(getattr(c, "month_hr_cnt",None)),
                "year_hr_cnt": _s(getattr(c, "year_hr_cnt", None)),
            }
            for c in xer.calendars
        ]
        rows, meta = _page(cals, offset, limit)
        return {"count": len(cals), **meta, "calendars": rows}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Get schedule summary", annotations=READ_ONLY)
def get_schedule_summary(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
) -> dict:
    """
    Comprehensive schedule summary: activity counts by status, critical activity count,
    milestone count, resource/calendar/WBS/relationship totals, and date range.
    """
    try:
        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        total       = len(acts)
        not_started = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_NotStart")
        in_progress = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_Active")
        completed   = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_Complete")
        milestones  = sum(1 for a in acts if getattr(a, "task_type", "") in ("TT_Mile", "TT_FinMile"))
        critical    = sum(
            1 for a in acts
            if _is_critical(a)
        )
        starts  = [getattr(a, "target_start_date", None) or getattr(a, "early_start_date", None) for a in acts]
        ends    = [getattr(a, "target_end_date",   None) or getattr(a, "early_end_date",   None) for a in acts]
        starts  = [d for d in starts if d]
        ends    = [d for d in ends   if d]

        return {
            "file_path":          file_path,
            "project_id":         project_id,
            "project_short_name": project_short_name,
            "total_projects":     len(list(xer.projects)),
            "total_activities":   total,
            "status_breakdown": {
                "not_started": not_started,
                "in_progress": in_progress,
                "completed":   completed,
                "other":       total - not_started - in_progress - completed,
            },
            "milestones":          milestones,
            "critical_activities": critical,
            "total_resources":     len(list(xer.resources)),
            "total_calendars":     len(list(xer.calendars)),
            "total_wbs_elements":  len(list(xer.wbss)),
            "total_relationships": len(list(xer.relations)),
            "schedule_start":      str(min(starts)) if starts else None,
            "schedule_finish":     str(max(ends))   if ends   else None,
        }
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Get earned value", annotations=READ_ONLY)
def get_earned_value(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
) -> dict:
    """
    Calculate Earned Value Management (EVM) metrics per project:
    PV (Planned Value), EV (Earned Value), AC (Actual Cost),
    CV (Cost Variance), SV (Schedule Variance), CPI, SPI, EAC.
    """
    try:
        xer = _load(file_path)
        projs = list(xer.projects)
        if project_id:
            projs = [p for p in projs if str(getattr(p, "proj_id", "")) == str(project_id)]
        elif project_short_name:
            projs = [p for p in projs if getattr(p, "proj_short_name", "") == project_short_name]

        task_map = {a.task_id: a for a in xer.activities}
        results = []

        for proj in projs:
            pid      = getattr(proj, "proj_id", None)
            task_ids = {a.task_id for a in xer.activities if getattr(a, "proj_id", None) == pid}
            assigns  = [a for a in xer.activityresources if getattr(a, "task_id", None) in task_ids]

            pv = ev = ac = 0.0
            for a in assigns:
                task = task_map.get(getattr(a, "task_id", None))
                tc   = float(getattr(a, "target_cost",  0) or 0)
                arc  = float(getattr(a, "act_reg_cost", 0) or 0)
                aoc  = float(getattr(a, "act_ot_cost",  0) or 0)
                pct  = float(getattr(task, "phys_complete_pct", 0) or 0) if task else 0.0
                pv  += tc
                ev  += tc * (pct / 100.0)
                ac  += arc + aoc

            cpi = round(ev / ac,  4) if ac > 0 else None
            spi = round(ev / pv,  4) if pv > 0 else None
            # EAC = budget / CPI, taken from the unrounded ratio so the 4-digit CPI above does not skew it.
            eac = round(pv / (ev / ac), 2) if ac > 0 and ev > 0 else None

            results.append({
                "project":           _s(getattr(proj, "proj_short_name", None)),
                "project_id":        _s(pid),
                "planned_value":     round(pv, 2),
                "earned_value":      round(ev, 2),
                "actual_cost":       round(ac, 2),
                "cost_variance":     round(ev - ac, 2),
                "schedule_variance": round(ev - pv, 2),
                "cpi": cpi,
                "spi": spi,
                "eac": eac,
            })

        return {"projects": results}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Get activity detail", annotations=READ_ONLY)
def get_activity_detail(file_path: str, task_code: str) -> dict:
    """
    Get full detail for a single activity by its task_code (case-insensitive).
    Returns all scheduling fields plus enriched predecessors, successors,
    and resource assignments with names and costs.
    """
    try:
        xer = _load(file_path)
        activity = next(
            (a for a in xer.activities
             if (getattr(a, "task_code", "") or "").lower() == task_code.lower()),
            None,
        )
        if activity is None:
            return {"error": f"Activity '{task_code}' not found."}

        tid      = getattr(activity, "task_id", None)
        detail   = _activity_dict(activity)
        task_map = {a.task_id: a for a in xer.activities}
        rsrc_map = {r.rsrc_id: r for r in xer.resources}

        preds = [r for r in xer.relations if getattr(r, "task_id",      None) == tid]
        succs = [r for r in xer.relations if getattr(r, "pred_task_id", None) == tid]

        detail["predecessors"] = [
            {
                "pred_task_code": _s(getattr(task_map.get(getattr(r, "pred_task_id", None)), "task_code", None)),
                "pred_task_name": _s(getattr(task_map.get(getattr(r, "pred_task_id", None)), "task_name", None)),
                "pred_type":      _s(getattr(r, "pred_type",  None)),
                "lag_hr_cnt":     _s(getattr(r, "lag_hr_cnt", None)),
            }
            for r in preds
        ]
        detail["successors"] = [
            {
                "succ_task_code": _s(getattr(task_map.get(getattr(r, "task_id", None)), "task_code", None)),
                "succ_task_name": _s(getattr(task_map.get(getattr(r, "task_id", None)), "task_name", None)),
                "pred_type":      _s(getattr(r, "pred_type",  None)),
                "lag_hr_cnt":     _s(getattr(r, "lag_hr_cnt", None)),
            }
            for r in succs
        ]
        detail["resource_assignments"] = [
            {
                "rsrc_name":    _s(getattr(rsrc_map.get(getattr(a, "rsrc_id", None)), "rsrc_name", None)),
                "rsrc_type":    _s(getattr(rsrc_map.get(getattr(a, "rsrc_id", None)), "rsrc_type", None)),
                "target_qty":   _s(getattr(a, "target_qty",   None)),
                "target_cost":  _s(getattr(a, "target_cost",  None)),
                "act_reg_qty":  _s(getattr(a, "act_reg_qty",  None)),
                "act_reg_cost": _s(getattr(a, "act_reg_cost", None)),
            }
            for a in xer.activityresources if getattr(a, "task_id", None) == tid
        ]
        # A hub activity can have thousands of links; keep the counts and cap each list.
        for key in ("predecessors", "successors", "resource_assignments"):
            full = detail[key]
            detail[f"{key}_count"] = len(full)
            detail[key] = full[:50]
            detail[f"{key}_truncated"] = len(full) > 50
        return detail
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Run DCMA 14-point assessment", annotations=READ_ONLY)
def run_dcma_14_assessment(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    high_float_days: float = 44,
    high_duration_days: float = 44,
) -> dict:
    """
    DCMA 14-point schedule assessment: logic, leads, lags, relationship types, hard
    constraints, high float, negative float, high duration, invalid dates, resources,
    missed tasks, critical path test, CPLI and BEI.

    Each metric returns its value, the DCMA threshold, a pass/fail/info status and a list
    of offending activities. Metrics 11 (missed tasks), 13 (CPLI) and 14 (BEI) use the
    target dates stored in the XER as the baseline and are approximations. Metric 12
    (critical path test) needs a scheduling engine and is reported as not_evaluated.
    """
    try:
        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        ids = {getattr(a, "proj_id", None) for a in acts}
        snap = build_snapshot(xer, ids)
        result = dcma14(snap, high_float_days=high_float_days, high_duration_days=high_duration_days)
        result["file_path"] = file_path
        return result
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Compare two XER files", annotations=READ_ONLY)
def compare_xer_files(
    old_file_path: str,
    new_file_path: str,
    max_items: int = 50,
) -> dict:
    """
    Compare two XER files (for example a baseline and a monthly update, or two revisions).

    Matches activities on activity code and reports added, removed and changed activities
    (status, duration, float, constraint, early date shifts), added, removed and changed
    relationships, activities that entered or left the critical path, the shift in project
    finish, and the largest float losses. Lists are limited to max_items entries.
    """
    try:
        old = build_snapshot(_load(old_file_path))
        new = build_snapshot(_load(new_file_path))
        result = compare_snapshots(old, new, max_items=max(1, int(max_items)))
        result["old_file_path"] = old_file_path
        result["new_file_path"] = new_file_path
        return result
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Check schedule update integrity", annotations=READ_ONLY)
def check_update_integrity(
    file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    max_offenders: int = 25,
) -> dict:
    """
    Check that a progressed schedule update is internally consistent.

    Looks for out-of-sequence progress (work started or finished before a predecessor did, per link),
    started or complete activities with no actual start or finish, actual dates after the data date,
    actual finish before start, unstarted work with actuals, forecasts left before the data date, and
    percent complete that disagrees with status. Reports how the file handles out-of-sequence work
    (retained logic or progress override, from the schedule options) and, for retained logic, how long
    each out-of-sequence predecessor still has to run. Uses stored statuses and dates; nothing is
    recalculated. Offender lists are limited to max_offenders per check.
    """
    try:
        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        ids = {getattr(a, "proj_id", None) for a in acts}
        result = integrity_check(build_snapshot(xer, ids), max_offenders=max(1, int(max_offenders)))
        result["file_path"] = file_path
        return result
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(title="Review a schedule update", annotations=READ_ONLY)
def review_update(
    old_file_path: str,
    new_file_path: str,
    project_id: str | None = None,
    project_short_name: str | None = None,
    max_items: int = 5,
) -> dict:
    """
    Start here with a new schedule update and the one before it: what changed, and is the update sound.

    Returns a verdict (sound, needs_attention, not_sound) with reasons; the finish movement; what drove it
    (ranked slip drivers, driving path, critical-path changes, float losses, added and removed activities);
    the new update's integrity and DCMA results against the old; and a two-point trend. Lists show the first
    max_items. For more, use compare_xer_files, check_update_integrity or run_dcma_14_assessment.
    """
    try:
        snaps = []
        for path in (old_file_path, new_file_path):
            xer = _load(path)
            acts = _filter_activities(xer, project_id, project_short_name)
            if not acts:
                raise ValueError(f"No activities found in {os.path.basename(path)}"
                                 + (" for that project filter." if project_id or project_short_name else "."))
            snaps.append(build_snapshot(xer, {getattr(a, "proj_id", None) for a in acts}))
        result = _review_update(snaps[0], snaps[1], top=min(max(1, int(max_items)), 25))
        result["old_file_path"] = old_file_path
        result["new_file_path"] = new_file_path
        return result
    except Exception as e:
        return {"error": str(e)}


_REPORT_SUFFIX = {"html": ".html", "markdown": ".md"}


def _report_target(file_path: str, fmt: str, output_name: str | None) -> str:
    """Where a report goes: the input file's own folder, a plain file name, the extension of the format."""
    suffix = _REPORT_SUFFIX[fmt]
    name = output_name or f"{os.path.splitext(os.path.basename(file_path))[0]}-report{suffix}"
    if name != os.path.basename(name) or "\\" in name or "/" in name or name.startswith("."):
        raise ValueError("output_name must be a plain file name: no folders, and not starting with a dot.")
    if not name.lower().endswith(suffix):
        raise ValueError(f"output_name must end with {suffix} for the {fmt} format.")
    return os.path.join(os.path.dirname(os.path.realpath(file_path)), name)


@mcp.tool(title="Write schedule report", annotations=WRITES_REPORT)
def write_schedule_report(
    file_path: str,
    format: str = "html",
    compare_to: str | None = None,
    project_id: str | None = None,
    project_short_name: str | None = None,
    output_name: str | None = None,
    overwrite: bool = False,
) -> dict:
    """
    Write a schedule review as one file next to the XER file. Call only when the user asks for a report file.

    Holds the overview, DCMA 14-point result, update integrity and, if compare_to names an earlier XER file,
    the comparison and slip analysis. format is "html" (one self-contained page) or "markdown". Named
    <xer name>-report.html or .md unless output_name gives a plain file name. Written in the XER file's folder
    only, never over an XER file, and never over an existing file unless overwrite is true. Returns the path.
    """
    try:
        fmt = (format or "").strip().lower()
        if fmt == "md":
            fmt = "markdown"
        if fmt not in _REPORT_SUFFIX:
            raise ValueError('format must be "html" or "markdown".')
        target = _report_target(file_path, fmt, output_name)
        if os.path.islink(target):
            raise ValueError(f"{os.path.basename(target)} is a symbolic link; refusing to write through it.")
        if os.path.exists(target) and not overwrite:
            raise FileExistsError(f"{os.path.basename(target)} already exists. Pass overwrite=true to replace it, or choose another output_name.")

        xer = _load(file_path)
        acts = _filter_activities(xer, project_id, project_short_name)
        ids = {getattr(a, "proj_id", None) for a in acts}
        snap = build_snapshot(xer, ids)
        summary = get_schedule_summary(file_path, project_id, project_short_name)
        if "error" in summary:
            raise ValueError(summary["error"])
        comparison = None
        if compare_to:
            comparison = compare_snapshots(build_snapshot(_load(compare_to)), snap, max_items=50)
        doc = build_sections(summary, dcma14(snap), integrity_check(snap), comparison)
        footer = (f"Generated by p6xer-mcp-server {__version__} from {os.path.basename(file_path)}"
                  + (f" compared with {os.path.basename(compare_to)}" if compare_to else "")
                  + ". Read-only analysis of the stored dates; nothing was recalculated.")
        text = (render_html if fmt == "html" else render_markdown)(doc, footer)

        data = text.encode("utf-8")
        existed = os.path.exists(target)
        if not overwrite:
            with open(target, "xb") as out:  # "x" fails if another process created the file since the check
                out.write(data)
        else:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".p6xer-report-", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as out:
                    out.write(data)
                os.replace(tmp, target)
            except BaseException:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        return {
            "report_path": target,
            "format": fmt,
            "bytes": len(data),
            "sections": [h for h, _ in doc["sections"]],
            "compared_with": compare_to,
            "replaced_existing": existed,
        }
    except Exception as e:
        return {"error": str(e)}


MAX_TREND_FILES = 36


@mcp.tool(title="Analyze schedule trend over a folder of updates", annotations=READ_ONLY)
def analyze_schedule_trend(
    folder_path: str,
    project_short_name: str | None = None,
    max_files: int = 24,
    milestone_limit: int = 10,
) -> dict:
    """
    Trend over a folder of XER updates of one project, for example monthly updates.

    Reads the .xer files directly inside folder_path (not subfolders), orders them by data date, and returns
    one row per update: project finish and its drift against the previous update and the first one, percent
    complete by activity count, critical and negative-float counts, average float, how many activities lost
    5 days of float or more since the previous update, and the DCMA pass and fail counts with each metric's
    value. Also lists the milestones that moved most. Files that cannot be read are listed under `skipped`.
    If a file holds several projects, pass project_short_name to follow one. At most max_files files
    (default 24, limit 36, newest kept when there are more). Activities are matched on activity code.
    """
    try:
        if not os.path.isdir(folder_path):
            raise FileNotFoundError(f"Folder not found: {folder_path}")
        max_files = max(2, min(int(max_files), MAX_TREND_FILES))
        names = sorted(n for n in os.listdir(folder_path) if n.lower().endswith(".xer"))
        loaded, skipped = [], []
        for name in names:
            full = os.path.join(folder_path, name)
            try:
                xer = _load(full)
                ids = None
                if project_short_name:
                    ids = {getattr(p, "proj_id", None) for p in xer.projects
                           if getattr(p, "proj_short_name", "") == project_short_name}
                    if not ids:
                        skipped.append({"file": name, "reason": f"no project named {project_short_name}"})
                        continue
                loaded.append((name, build_snapshot(xer, ids)))
            except Exception as e:
                skipped.append({"file": name, "reason": str(e)[:200]})
        if len(loaded) < 2:
            return {"error": f"Need at least two readable .xer files in {folder_path}; found {len(loaded)}.",
                    "skipped": skipped}
        loaded.sort(key=lambda it: (it[1]["data_date"] is None, it[1]["data_date"] or parse_date("1900-01-01"), it[0]))
        dropped = max(0, len(loaded) - max_files)
        loaded = loaded[dropped:]
        result = trend_series(loaded, milestone_limit=max(1, int(milestone_limit)))
        result.update({
            "folder_path": folder_path, "files_used": len(loaded), "older_files_dropped": dropped, "skipped": skipped,
            "note": ("Updates are ordered by data date. Activities and milestones are matched on activity code. "
                     "Float is in working days of each activity's calendar; dates come from the file, not a recalculation."),
        })
        return result
    except Exception as e:
        return {"error": str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# RESOURCES  (live URI-addressed data feeds)
# ═══════════════════════════════════════════════════════════════════════════════

@mcp.resource("xer-project://{file_path}/{project_id}")
def xer_project_resource(file_path: str, project_id: str) -> str:
    """Detailed text summary for a specific project from an XER file."""
    try:
        xer  = _load(file_path)
        proj = next(
            (p for p in xer.projects if str(getattr(p, "proj_id", "")) == str(project_id)),
            None,
        )
        if not proj:
            return f"Project '{project_id}' not found in {file_path}"

        acts      = list(getattr(proj, "activities", []))
        completed = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_Complete")
        in_prog   = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_Active")
        not_start = sum(1 for a in acts if getattr(a, "status_code", "") == "TK_NotStart")
        critical  = sum(
            1 for a in acts
            if _is_critical(a)
        )
        scd_start = getattr(proj, "scd_start_date", getattr(proj, "plan_start_date", "N/A"))
        scd_end   = getattr(proj, "scd_end_date",   getattr(proj, "plan_end_date",   "N/A"))

        return (
            f"Project Details\n"
            f"===============\n"
            f"ID:           {proj.proj_id}\n"
            f"Short Name:   {getattr(proj, 'proj_short_name', 'N/A')}\n"
            f"Full Name:    {getattr(proj, 'proj_long_name', getattr(proj, 'proj_name', 'N/A'))}\n"
            f"Start Date:   {scd_start}\n"
            f"Finish Date:  {scd_end}\n"
            f"\nActivity Summary\n"
            f"----------------\n"
            f"Total:        {len(acts)}\n"
            f"Not Started:  {not_start}\n"
            f"In Progress:  {in_prog}\n"
            f"Completed:    {completed}\n"
            f"Critical:     {critical}\n"
        )
    except Exception as e:
        return f"Error: {e}"


@mcp.resource("xer-activities://{file_path}")
def xer_activities_resource(file_path: str) -> str:
    """Activities summary: status breakdown and duration statistics for an XER file."""
    try:
        xer  = _load(file_path)
        acts = list(xer.activities)

        status_counts: dict[str, int] = {}
        for a in acts:
            s = getattr(a, "status_code", "Unknown")
            status_counts[s] = status_counts.get(s, 0) + 1

        durations = [float(getattr(a, "duration", 0) or 0) for a in acts if getattr(a, "duration", None)]
        dur_section = ""
        if durations:
            avg = sum(durations) / len(durations)
            dur_section = (
                f"\nDuration Statistics (hours)\n"
                f"---------------------------\n"
                f"Average: {avg:.1f}\n"
                f"Max:     {max(durations):.1f}\n"
                f"Min:     {min(durations):.1f}\n"
            )

        status_lines = "\n".join(f"  {k}: {v}" for k, v in sorted(status_counts.items()))
        return (
            f"Activities Summary\n"
            f"==================\n"
            f"File:  {file_path}\n"
            f"Total: {len(acts)}\n"
            f"\nStatus Breakdown\n"
            f"----------------\n"
            f"{status_lines}\n"
            f"{dur_section}"
        )
    except Exception as e:
        return f"Error: {e}"


@mcp.resource("xer-resources://{file_path}")
def xer_resources_resource(file_path: str) -> str:
    """Resources summary: type breakdown and assignment statistics for an XER file."""
    try:
        xer       = _load(file_path)
        resources = list(xer.resources)

        type_counts: dict[str, int] = {}
        for r in resources:
            rt = getattr(r, "rsrc_type", "Unknown")
            type_counts[rt] = type_counts.get(rt, 0) + 1

        total_assigns = len(list(xer.activityresources))
        avg_assign    = total_assigns / len(resources) if resources else 0

        type_lines = "\n".join(f"  {k}: {v}" for k, v in sorted(type_counts.items()))
        return (
            f"Resources Summary\n"
            f"=================\n"
            f"File:              {file_path}\n"
            f"Total Resources:   {len(resources)}\n"
            f"\nResource Types\n"
            f"--------------\n"
            f"{type_lines}\n"
            f"\nAssignment Statistics\n"
            f"---------------------\n"
            f"Total Assignments:            {total_assigns}\n"
            f"Avg Assignments per Resource: {avg_assign:.1f}\n"
        )
    except Exception as e:
        return f"Error: {e}"


# ═══════════════════════════════════════════════════════════════════════════════
# PROMPTS  (guided AI analysis starters)
# ═══════════════════════════════════════════════════════════════════════════════

@mcp.prompt()
def analyze_xer_project(file_path: str, analysis_type: str = "general") -> str:
    """
    Generate an analysis prompt for a Primavera P6 XER project file.

    analysis_type options:
    - general    – comprehensive overview (default)
    - schedule   – critical path, milestones, timeline risks
    - resources  – allocation, over-allocation, optimisation
    - progress   – completion %, earned value, variances
    - quality    – DCMA-style logic and schedule health
    """
    focus_map = {
        "general":  "Provide a comprehensive analysis: project overview, schedule health, resource utilisation, and key insights.",
        "schedule": "Analyse the schedule: critical path activities, milestone tracking, schedule quality issues, and timeline risks.",
        "resources":"Analyse resource allocation and utilisation patterns, flag over-allocated resources, and suggest optimisation opportunities.",
        "progress": "Analyse project progress via completion percentages, earned value metrics (CPI/SPI), schedule/cost variances, and forecast to complete.",
        "quality":  "Perform a DCMA-style schedule quality assessment: missing logic, inappropriate constraints, long durations, high float, and best-practice violations.",
    }
    focus = focus_map.get(analysis_type, focus_map["general"])
    return (
        f"Please analyse the Primavera P6 XER file at: {file_path}\n\n"
        f"Analysis focus ({analysis_type}):\n{focus}\n\n"
        f"Use the available MCP tools — parse_xer_file, get_project_activities, "
        f"get_critical_path, analyze_resource_utilization, check_schedule_quality, "
        f"get_earned_value — to gather the data, then present a clear, structured report."
    )


@mcp.prompt()
def xer_reporting_prompt(file_path: str, report_type: str = "executive") -> str:
    """
    Generate a prompt for creating a professional project report from XER data.

    report_type options:
    - executive      – high-level KPIs and risks for stakeholders (default)
    - detailed       – full activity, resource, and schedule detail
    - critical_path  – critical activities and risk mitigation
    - resource       – utilisation, costs, and optimisation
    - milestone      – milestone status and forecast dates
    """
    report_map = {
        "executive":    "Create an executive summary: key metrics (CPI, SPI, % complete), top risks, and recommendations for senior stakeholders.",
        "detailed":     "Create a detailed report covering all activities, resource assignments, schedule dates, float values, and variance analysis.",
        "critical_path":"Create a critical path report: all critical activities, their dates, float values, schedule risks, and recommended mitigation.",
        "resource":     "Create a resource utilisation report: planned vs actual hours and costs per resource, over-allocation flags, and optimisation recommendations.",
        "milestone":    "Create a milestone tracking report: all milestone activities, planned vs actual dates, and any forecast delays.",
    }
    focus = report_map.get(report_type, report_map["executive"])
    return (
        f"Generate a professional {report_type.title()} Report from: {file_path}\n\n"
        f"{focus}\n\n"
        f"Structure the report with: Executive Summary, Key Findings, Detailed Analysis, "
        f"Risks & Issues, and Recommendations. Use MCP tool data to populate each section."
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Entry point
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_args(argv: list[str] | None = None):
    """Command-line options. Defaults give the normal local stdio server; flags and P6XER_* variables
    switch on the optional HTTP transport (for Docker or a self-hosted setup)."""
    import argparse

    ap = argparse.ArgumentParser(
        prog="p6xer-mcp-server",
        description="Read-only Primavera P6 XER analysis over MCP. Default: stdio, for local clients.",
    )
    ap.add_argument("--transport", choices=["stdio", "streamable-http"],
                    default=os.environ.get("P6XER_TRANSPORT", "stdio"),
                    help="stdio (default) or streamable-http (env P6XER_TRANSPORT)")
    ap.add_argument("--host", default=os.environ.get("P6XER_HOST", "127.0.0.1"),
                    help="HTTP bind address, default 127.0.0.1 (env P6XER_HOST)")
    ap.add_argument("--port", type=int, default=_env_int("P6XER_PORT", 8000),
                    help="HTTP port, default 8000 (env P6XER_PORT)")
    ap.add_argument("--version", action="version", version=f"p6xer-mcp-server {__version__}")
    return ap.parse_args(argv)


def run(argv: list[str] | None = None) -> None:
    """Console script entry point. Stdio unless --transport streamable-http is given."""
    args = _parse_args(argv)
    if args.transport == "stdio":
        mcp.run()
        return
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"p6xer-mcp-server: listening on {args.host}:{args.port} with no authentication. "
              "Anyone who can reach this port can read any XER file this process can read. "
              "Bind to localhost, or put it behind your own authentication.", file=sys.stderr)
    if _V2:
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run("streamable-http")


if __name__ == "__main__":
    run()
