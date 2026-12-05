# DCMA 14-point assessment: what each metric computes

`run_dcma_14_assessment` follows the 14 checks of the DCMA schedule assessment (thresholds as commonly published) and reads everything from the XER file. This page says exactly what each metric counts, so a result can be checked by hand. Where a metric is an approximation, it says so, and the tool repeats the note in its output.

**Common rules**

- **Incomplete** activities are those whose status is not `TK_Complete`. Level-of-effort (`TT_LOE`) and WBS summary (`TT_WBS`) activities are left out of every metric.
- **Days** are working days: hours divided by the 8-hour day of the activity's own calendar (`day_hr_cnt`; 8 when the calendar has none). Durations are the original (target) durations. Holidays and calendar exceptions are not modelled in date arithmetic.
- **Data date** is the latest `last_recalc_date` among the selected projects.
- Pass or fail uses the threshold shown. Metric 10 is informational and has no limit.
- Use `project_id` or `project_short_name` to assess one project of a multi-project file. Change the two 44-day limits with `high_float_days` and `high_duration_days`.

| # | Metric | Value is | Pass when | Counted population and rule |
|---|---|---|---|---|
| 1 | Logic | % of incomplete activities | at most 5% | Missing a predecessor (start milestones `TT_Mile` are exempt) or a successor (milestones `TT_Mile` and `TT_FinMile` are exempt). One activity missing both counts once |
| 2 | Leads | count | 0 | Relationships into an incomplete activity with negative lag |
| 3 | Lags | % of relationships | at most 5% | Relationships into an incomplete activity with positive lag, over all such relationships |
| 4 | Relationship types | % finish-to-start | at least 90% | Finish-to-start (`PR_FS`) over relationships into incomplete activities |
| 5 | Hard constraints | % of incomplete activities | at most 5% | Constraint type is `CS_MANDSTART`, `CS_MANDFIN`, `CS_MSO` (start on), `CS_MEO` (finish on), `CS_MSOB` (start on or before) or `CS_MEOB` (finish on or before) |
| 6 | High float | % of incomplete activities | at most 5% | Total float greater than 44 working days |
| 7 | Negative float | count | 0 | Incomplete activities with total float below 0 |
| 8 | High duration | % of incomplete activities that are not milestones | at most 5% | Original duration greater than 44 working days. Milestones, LOE and WBS summaries are excluded from numerator and denominator |
| 9 | Invalid dates | count | 0 | Not started with an early start before the data date; in progress with an actual start after it; complete with an actual finish after it |
| 10 | Resources | % of incomplete tasks with duration and no assignment | no limit (info) | Incomplete activities with a duration above 0, not milestones, with no `TASKRSRC` row |
| 11 | Missed tasks | % of tasks due | at most 5% | Due: target (baseline) finish on or before the data date. Missed: not complete, or completed after the target finish |
| 12 | Critical path test | not evaluated | n/a | Needs a recalculation with an injected delay. The server runs no scheduling engine (roadmap 1.2) |
| 13 | CPLI | ratio | at least 0.95 | (critical path length + minimum total float) / critical path length. Path length is Monday to Friday days from the data date to the latest early finish |
| 14 | BEI | ratio | at least 0.95 | Complete with an actual finish on or before the data date, divided by the number due (as metric 11) |

## Approximations to know about

- **Baseline (11, 14):** the target dates stored in the XER stand in for the baseline. A separate baseline project is not read.
- **CPLI (13):** path length ignores calendars and holidays, and uses the smallest float of any incomplete activity, not the float of one traced critical path.
- **Invalid dates (9):** an in-progress activity whose forecast finish is before the data date is not flagged. The check also reads only the early dates, not the late dates.
- **Float (6, 7):** the values are those stored in the file at its last recalculation. They are not recomputed, so a file saved without scheduling gives stale float.
- **Constraints (5):** "start on or before" and "finish on or before" count as hard, in line with common DCMA practice. Some reviewers count only mandatory and "on" constraints; the offender list names the constraint type so the difference is visible.
- **Multiple projects:** the data date is the latest across the selection, which can mislabel activities in an older project as past due. Assess projects one at a time.

## Where this differs from PyP6Xer's `DCMA14`

See [dcma-comparison.md](dcma-comparison.md). The two do not give the same numbers, mainly because of different populations (incomplete only here, all activities there), different default limits, and three metrics defined differently (CPLI, BEI, invalid dates).
