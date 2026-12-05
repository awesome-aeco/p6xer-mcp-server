# DCMA 14: this server compared with PyP6Xer's `DCMA14`

PyP6Xer 2.0 ships a `DCMA14` class (`xerparser.dcma14`). This page runs it and `run_dcma_14_assessment` on the two bundled examples and explains each difference. A test (`tests/test_dcma_comparison.py`) fails if either side's numbers change, so the page cannot go stale unnoticed.

Files: `examples/warehouse-fitout-baseline.xer` (20 activities, none started, 22 relationships, data date 2027-01-04) and `examples/warehouse-fitout-update.xer` (20 activities: 5 complete, 2 in progress, 13 not started; data date 2027-03-01). PyP6Xer was run with its defaults.

| Check | This server: baseline | PyP6Xer: baseline | This server: update | PyP6Xer: update | Why they differ |
|---|---|---|---|---|---|
| 1 Logic | 2 of 20 incomplete (10.0%) | no successor 3 (15.0%), no predecessor 1 (5.0%) | 1 of 15 (6.7%) | no successor 2 (10.0%), no predecessor 1 (5.0%) | PyP6Xer reports the two halves separately and over all activities, including complete ones and milestones; DCMA counts incomplete tasks missing either, once |
| 2 Leads | 1 | 1 | 1 | 1 | Same |
| 3 Lags | 2 (9.1%) | 2 (9.1%) | 2 (11.8%) | 2 (9.1%) | Same count; this server's denominator is relationships into incomplete tasks |
| 4 Relationship types | 21 of 22 FS (95.5%) | 21 of 22 | 15 of 17 (88.2%) | 20 of 22 | Population: incomplete only here |
| 5 Hard constraints | 1 | 0 | 1 | 0 | PyP6Xer lists only `CS_MSO` and `CS_MEO` (labelled mandatory, but those codes are "start on" and "finish on"). It misses `CS_MANDSTART`, `CS_MANDFIN` and the "on or before" codes. The example has a `CS_MEOB` |
| 6 High float | 2 above 44 days | 4 with float above 0 | 3 above 44 days | 3 with float above 0 | PyP6Xer's default limit is 0 days (`tf_limit=0`), not 44, so any positive float counts |
| 7 Negative float | 0 | 0 | 11 | 16 | PyP6Xer includes the 5 complete activities that carry negative float in the file |
| 8 High duration | 1 above 44 days | 18 above 1 | 1 above 44 days | 18 above 1 | PyP6Xer's default limit is `duration_limit=1` against the raw duration field, not 44 working days |
| 9 Invalid dates | 0 | 0 | 0 | 7 | PyP6Xer flags every activity whose early start is before the data date, so all 5 complete and 2 in-progress activities are flagged. Past early dates on started work are normal |
| 10 Resources | 3 (16.7%) | 5 | 3 (21.4%) | 5 | PyP6Xer includes milestones and complete activities |
| 11 Missed tasks | 1 of 1 due (100%) | slippage 0 | 4 of 8 due (50.0%) | slippage 14 | Different metric: PyP6Xer counts any activity whose forecast or actual finish is after its target, including future forecast slips, over all activities. DCMA counts tasks due so far that are late or not done |
| 12 Critical path test | not evaluated | passed, chain of 16 | not evaluated | passed, chain of 12 | PyP6Xer passes when a chain of two or more critical activities exists. That is not the DCMA test (inject a delay and see the finish move), so this server does not claim it |
| 13 CPLI | 1.00 | 0.52 | 0.90 | 0.52 | PyP6Xer computes length / (length + float). DCMA defines CPLI as (length + float) / length, so its value moves the wrong way: positive float should raise it |
| 14 BEI | 0.00 (0 of 1 due) | 0.00 (0 of 2) | 0.62 (5 of 8) | 0.875 (7 of 8) | PyP6Xer counts activities that started or finished as "earned" and baseline starts as "required". DCMA counts completed tasks over tasks due to finish |

## Reading the table

- **Population.** Most differences come from this server restricting to incomplete, non-LOE, non-WBS activities, as the DCMA definitions do. PyP6Xer divides by all activities.
- **Defaults.** Metrics 6 and 8 use 44 working days here (the DCMA limit) and 0 and 1 in PyP6Xer.
- **Real disagreements** are metrics 5, 9, 11, 12, 13 and 14. For each, this server follows the published DCMA definition; the PyP6Xer behaviour is described above so users who have seen its numbers can reconcile them.
- **Not settled.** Neither side is validated against P6's own output for the same file. That needs real exported files with P6 results (roadmap 1.1 and 1.6), which are not yet available under an open licence (`plans/p6xer-test-data-sources.md` in the private notes records the search).
