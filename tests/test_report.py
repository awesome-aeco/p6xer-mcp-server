"""The report tool: content, safety of what it writes, and where it writes."""
from __future__ import annotations

import asyncio
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from p6xer_mcp_server.report import render_html, render_markdown, build_sections

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "examples" / "samples"
SERIES = ROOT / "examples" / "series"


@pytest.fixture()
def work(tmp_path):
    for f in list(SAMPLES.glob("*.xer")) + list(SERIES.glob("*.xer")):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def test_tool_is_the_only_writer_and_says_so():
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    a = tools["write_schedule_report"].annotations.model_dump(by_alias=True, exclude_none=True)
    assert a["readOnlyHint"] is False and a["openWorldHint"] is False
    writers = [n for n, t in tools.items() if not t.annotations.model_dump(by_alias=True)["readOnlyHint"]]
    assert writers == ["write_schedule_report"]


def test_html_report_next_to_input(work):
    xer = work / "update-integrity.xer"
    r = server.write_schedule_report(str(xer))
    assert "error" not in r, r
    out = Path(r["report_path"])
    assert out == work.resolve() / "update-integrity-report.html" and out.exists()
    text = out.read_text(encoding="utf-8")
    assert "DCMA 14-point assessment" in text and "Update integrity" in text
    assert "<script" not in text.lower() and "http://" not in text and "https://" not in text
    assert "Content-Security-Policy" in text
    HTMLParser().feed(text)  # parses without error
    assert r["bytes"] == len(text.encode("utf-8"))
    assert xer.read_bytes() == (SAMPLES / "update-integrity.xer").read_bytes()  # input untouched


def test_markdown_report_with_comparison(work):
    r = server.write_schedule_report(str(work / "update-4.xer"), format="markdown", compare_to=str(work / "update-3.xer"))
    assert "error" not in r, r
    text = Path(r["report_path"]).read_text(encoding="utf-8")
    assert text.startswith("# Schedule review") and Path(r["report_path"]).suffix == ".md"
    assert "Comparison with the earlier update" in text and "Driving path now" in text


def test_refuses_to_overwrite_unless_asked(work):
    xer = str(work / "relationship-types.xer")
    first = server.write_schedule_report(xer)
    path = Path(first["report_path"])
    path.write_text("mine", encoding="utf-8")
    again = server.write_schedule_report(xer)
    assert "already exists" in again["error"] and path.read_text() == "mine"
    third = server.write_schedule_report(xer, overwrite=True)
    assert third["replaced_existing"] is True and path.read_text() != "mine"
    assert not list(work.glob(".p6xer-report-*"))  # no temp file left behind


@pytest.mark.parametrize("name", ["../x.html", "sub/x.html", "a\\b.html", ".hidden.html", "x.xer", "x.txt", "relationship-types.xer"])
def test_rejects_unsafe_output_names(work, name):
    r = server.write_schedule_report(str(work / "relationship-types.xer"), output_name=name)
    assert "error" in r
    assert not list(work.glob("*.txt")) and (work / "relationship-types.xer").read_bytes() == (SAMPLES / "relationship-types.xer").read_bytes()


def test_custom_name_and_bad_format(work):
    ok = server.write_schedule_report(str(work / "relationship-types.xer"), output_name="board.html")
    assert Path(ok["report_path"]).name == "board.html"
    assert "error" in server.write_schedule_report(str(work / "relationship-types.xer"), format="pdf")
    assert "error" in server.write_schedule_report(str(work / "nope.xer"))


def test_refuses_symlink_target(work):
    link = work / "relationship-types-report.html"
    link.symlink_to(work / "elsewhere.html")
    r = server.write_schedule_report(str(work / "relationship-types.xer"), overwrite=True)
    assert "symbolic link" in r["error"] and not (work / "elsewhere.html").exists()


def test_file_text_is_escaped():
    evil = "<script>alert(1)</script> | **x** `y`\nz"
    dcma = {"project_names": [evil], "data_date": None, "passed": 0, "failed": 1, "not_evaluated": [],
            "metrics": [{"number": 1, "name": evil, "value": 1.0, "unit": "%", "threshold": 5, "rule": "at most",
                         "status": "fail", "offender_count": 1, "offenders": [{"task_code": "A", "task_name": evil}], "note": ""}],
            "caveats": [evil]}
    integ = {"failed": 0, "warnings": 0, "passed": 0, "checks": [], "progress_handling": {"mode": evil}, "caveats": []}
    doc = build_sections({"status_breakdown": {}}, dcma, integ)
    h = render_html(doc, evil)
    assert "<script>" not in h and "&lt;script&gt;" in h
    m = render_markdown(doc, evil)
    assert "<script>" not in m and "\\|" in m  # pipes escaped, so the table keeps its shape
    assert all(line.count("|") == line.count("\\|") + 7 for line in m.splitlines() if line.startswith("| 1 |"))
