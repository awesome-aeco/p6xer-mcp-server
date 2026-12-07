# Schedule report

`write_schedule_report` is the one tool that writes a file. Call it when you want a document to hand to someone; every other tool only reads.

```
write_schedule_report(file_path, format="html", compare_to=None, output_name=None, overwrite=False)
```

| Argument | Meaning |
|---|---|
| `file_path` | The XER file to review. |
| `format` | `html` (one self-contained page) or `markdown`. |
| `compare_to` | An earlier XER file. Adds the comparison and slip analysis against it. |
| `project_id`, `project_short_name` | Limit the report to one project in a multi-project file. |
| `output_name` | A plain file name ending in `.html` or `.md`. Default: `<xer name>-report.html` or `.md`. |
| `overwrite` | Replace an existing file of that name. Default false. |

The tool returns the path, size and section list, not the report text.

## What is in it

1. Overview: project, data date, schedule dates, activity counts, critical activities.
2. Headline: DCMA result, update-integrity result and, with `compare_to`, the finish movement.
3. DCMA 14-point assessment: each metric with its value, limit and result, and the first five offenders.
4. Update integrity: how the file handles out-of-sequence progress, each check with its count, and the first five offenders.
5. Comparison with the earlier update (only with `compare_to`): dates, finish shift in calendar and working days, explained and unexplained days, ranked drivers, the driving path.
6. Method and limits: the caveats the analysis tools carry.

The report uses the same functions as `run_dcma_14_assessment`, `check_update_integrity` and `compare_xer_files`, so its numbers match theirs.

## What it will and will not write

- The file goes in the XER file's own folder. `output_name` cannot contain a folder, start with a dot, or end in anything but the format's extension, so it cannot name an XER file.
- An existing file is left alone unless `overwrite` is true. A symbolic link at the target is refused.
- With `overwrite`, the file is written to a temporary name and renamed over the old one, so a failure does not leave half a report.
- Activity names and notes come from the XER file and are escaped. The HTML has no script and no external resource, and carries a Content-Security-Policy that forbids both. In Markdown, pipes, brackets, angle brackets and line breaks are escaped.
- If the folder is read-only (for example a Docker mount with `:ro`), the call returns an error and nothing is written.

The tool is annotated `readOnlyHint: false`, `destructiveHint: true` (because `overwrite` can replace a file), `openWorldHint: false`. Clients that confirm non-read-only tools will ask before it runs.
