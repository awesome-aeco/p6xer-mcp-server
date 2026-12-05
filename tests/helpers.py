"""Test helpers: build a large XER file from the bundled example."""
from __future__ import annotations

from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def make_large_xer(path: Path, copies: int = 100) -> Path:
    """Repeat the baseline example's activities, links and assignments `copies` times.

    The example has 20 activities, so 100 copies gives 2,000 activities: enough that every
    unpaged tool would exceed its size budget. Ids and activity codes are offset per copy.
    """
    lines = (EXAMPLES / "warehouse-fitout-baseline.xer").read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    table = None
    fields: list[str] = []
    block: list[list[str]] = []

    def flush():
        nonlocal block
        if not block:
            return
        id_cols = [i for i, f in enumerate(fields) if f in ("task_id", "pred_task_id", "task_pred_id", "taskrsrc_id")]
        for copy in range(copies):
            for row in block:
                cells = list(row)
                for i in id_cols:
                    cells[i] = str(int(cells[i]) + copy * 100_000)
                if "task_code" in fields:
                    i = fields.index("task_code")
                    cells[i] = f"{cells[i]}-{copy}"
                out.append("\t".join(["%R", *cells]))
        block = []

    for line in lines:
        if line.startswith("%T"):
            flush()
            table = line.split("\t")[1]
            out.append(line)
        elif line.startswith("%F"):
            fields = line.split("\t")[1:]
            out.append(line)
        elif line.startswith("%R") and table in ("TASK", "TASKPRED", "TASKRSRC"):
            block.append(line.split("\t")[1:])
        else:
            if not line.startswith("%R"):
                flush()
            out.append(line)
    flush()
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path
