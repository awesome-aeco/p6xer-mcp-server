# Update integrity checks

`check_update_integrity` checks that a progressed update is consistent with itself. It reads the statuses, actual dates and forecast dates stored in the file and recalculates nothing. Level-of-effort and WBS summary activities are left out. The date checks use the project's data date (`last_recalc_date`); without one they are skipped.

| Check | Severity | Flags |
|---|---|---|
| `out_of_sequence` | error | A link where the successor moved first: FS successor started while the predecessor is not complete; SS successor started while the predecessor has not; FF successor finished while the predecessor is not complete; SF successor finished while the predecessor has not started |
| `started_without_actual_start` | error | Active or complete with no actual start |
| `complete_without_actual_finish` | error | Complete with no actual finish |
| `actual_after_data_date` | error | An actual start or finish later than the data date |
| `actual_finish_before_start` | error | Actual finish earlier than actual start |
| `not_started_with_actuals` | error | Status not started but an actual date is present |
| `forecast_in_the_past` | warning | Not started with an early start before the data date, or in progress with an early finish before it |
| `percent_complete_vs_status` | warning | Physical percent complete of 100 on work that is not complete, under 100 on complete work, or above 0 on work not started |
| `remaining_on_complete` | warning | Complete with a remaining duration |

A check is `fail` when it has offenders and is an error, `warn` when it has offenders and is a warning, and `pass` otherwise.

## How out-of-sequence work is treated

The file's schedule options decide this, and the tool reports them under `progress_handling`:

- **Retained logic** (`sched_retained_logic` = Y): remaining work on an out-of-sequence activity waits for its predecessor. For each such link whose predecessor is still running, the tool gives `predecessor_finishes_in_working_days`: the working days from the data date to the predecessor's early finish, which is how long retained logic can hold the remaining work. It is an upper bound; the hold may be shorter if the successor's remaining start already falls later.
- **Progress override** (`sched_progress_override` = Y): the link is ignored for the remaining work, so the forecast can be shorter than the logic implies.
- **Actual dates**: out-of-sequence work is scheduled from its actual dates.
- **Unknown**: the file has no schedule options, or the projects disagree.

## Approximations

- Working days are Monday to Friday and ignore holidays and calendars.
- Percent complete is the physical percent only; duration and units percent are not read.
- A link is judged by the two activities' statuses, not by their dates, so an activity that started a day before its predecessor finished is flagged and one that started the same day is not distinguishable from the file alone.
- The retained-logic hold is not a recalculation. For that, see roadmap item 1.2.
