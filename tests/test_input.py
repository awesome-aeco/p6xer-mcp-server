"""Defective XER files give a specific message, or a warning and a correct parse."""
import os

import pytest

from p6xer_mcp_server import server

SRC = open(os.path.join(os.path.dirname(__file__), "..", "examples", "warehouse-fitout-baseline.xer"), "rb").read()


def parse(tmp_path, data: bytes):
    f = tmp_path / "t.xer"
    f.write_bytes(data)
    server._cache_clear()
    return server.parse_xer_file(str(f))


@pytest.mark.parametrize("data,fragment", [
    (b"", "is empty"),
    (b"   \n\n", "is empty"),
    (b"hello world\n", "ERMHDR"),
    (SRC.split(b"\n", 1)[1], "ERMHDR"),
    (b"PK\x03\x04rest", "zip archive"),
    (b"<?xml version='1.0'?><Project/>", "XML"),
    (bytes(range(256)) * 20, "binary"),
    (SRC.split(b"%T\tPROJECT")[0] + b"%E\n", "no PROJECT table"),
])
def test_unusable_files_give_a_specific_error(tmp_path, data, fragment):
    r = parse(tmp_path, data)
    assert fragment in r["error"]


def test_blank_lines_are_skipped_with_a_warning(tmp_path):
    r = parse(tmp_path, SRC.replace(b"\n", b"\n\n", 3))
    assert "error" not in r and r["total_activities"] == 20
    assert any("blank line" in w for w in r["warnings"])


def test_cp1252_names_are_kept(tmp_path):
    r = parse(tmp_path, SRC.replace(b"WF-BASE", b"WF-B\xe9ton", 1))
    assert r["total_activities"] == 20
    assert r["projects"][0]["proj_short_name"] == "WF-Béton"
    assert any("Windows-1252" in w for w in r["warnings"])


def test_utf16_and_bom_are_read(tmp_path):
    r = parse(tmp_path, SRC.decode("utf-8").encode("utf-16"))
    assert r["total_activities"] == 20 and any("UTF-16" in w for w in r["warnings"])
    r = parse(tmp_path, b"\xef\xbb\xbf" + SRC)
    assert r["total_activities"] == 20 and "warnings" not in r


def test_crlf_files_are_read(tmp_path):
    assert parse(tmp_path, SRC.replace(b"\n", b"\r\n"))["total_activities"] == 20


def test_cut_short_file_warns(tmp_path):
    r = parse(tmp_path, SRC[: len(SRC) // 2])
    assert any("%E" in w for w in r["warnings"])


def test_clean_file_has_no_warnings(tmp_path):
    assert "warnings" not in parse(tmp_path, SRC)


def test_every_tool_reports_the_same_error_for_a_bad_file(tmp_path):
    f = tmp_path / "bad.xer"
    f.write_bytes(b"hello\n")
    server._cache_clear()
    assert "ERMHDR" in server.get_schedule_summary(str(f))["error"]
    assert "ERMHDR" in server.run_dcma_14_assessment(str(f))["error"]
