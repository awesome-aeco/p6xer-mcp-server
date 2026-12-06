# Monthly series sample

Four updates of one synthetic project, written by `tools/sample_gen.py`. They are not P6 exports.

| File | Data date | What changed | Finish |
|---|---|---|---|
| `update-1.xer` | 2027-01-04 | Baseline | 2027-04-26 |
| `update-2.xer` | 2027-02-01 | Procure steel grows from 30 to 38 days on the driving path (+8 working days) | 2027-05-06 |
| `update-3.xer` | 2027-03-01 | Services grow from 12 to 25 days and gain a link to Erect structure; Commissioning prep (5 days) joins the path, so the driving path moves | 2027-05-26 |
| `update-4.xer` | 2027-04-01 | Services finish 3 days late; Erect structure and Fit-out each win back 3 days | 2027-05-28 |

Expected results are in `tests/expected/series.json`. Try: `analyze_schedule_trend` on this folder, or `compare_xer_files` on two neighbouring files.
