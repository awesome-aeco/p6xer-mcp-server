"""Expected DCMA results for the bundled examples, for this server and for PyP6Xer's DCMA14.

The numbers are the ones printed in docs/dcma-comparison.md. If either side changes, this test
fails and the page has to be reviewed.
"""
import json
import warnings
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from tests.helpers import EXAMPLES

FILES = {
    "baseline": str(EXAMPLES / "warehouse-fitout-baseline.xer"),
    "update": str(EXAMPLES / "warehouse-fitout-update.xer"),
}
EXPECTED = json.loads((Path(__file__).parent / "expected" / "dcma-ours.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["baseline", "update"])
def test_this_server_matches_the_expected_results(name):
    r = server.run_dcma_14_assessment(FILES[name])
    exp = EXPECTED[name]
    assert r["data_date"] == exp["data_date"]
    assert r["incomplete_activities"] == exp["incomplete_activities"]
    assert r["relationships_to_incomplete"] == exp["relationships_to_incomplete"]
    got = {str(m["number"]): m for m in r["metrics"]}
    assert set(got) == set(exp["metrics"])
    for num, want in exp["metrics"].items():
        assert got[num]["value"] == want["value"], f"metric {num}"
        assert got[num]["offender_count"] == want["offender_count"], f"metric {num}"
        assert got[num]["status"] == want["status"], f"metric {num}"


# What PyP6Xer 2.0's DCMA14 returns with its defaults (see docs/dcma-comparison.md).
THEIRS = {
    "baseline": dict(successors=3, predecessors=1, lags=2, leads=1, fs=21, relations=22, constraints=0,
                     totalfloat=4, negativefloat=0, duration=18, invaliddates=0, resources=5, slippage=0,
                     critical=16, cpli=0.52, bei=(0, 2)),
    "update": dict(successors=2, predecessors=1, lags=2, leads=1, fs=20, relations=22, constraints=0,
                   totalfloat=3, negativefloat=16, duration=18, invaliddates=7, resources=5, slippage=14,
                   critical=12, cpli=0.52, bei=(7, 8)),
}


@pytest.mark.parametrize("name", ["baseline", "update"])
def test_pyp6xer_dcma14_still_gives_the_documented_numbers(name):
    dcma = pytest.importorskip("xerparser.dcma14", reason="needs PyP6Xer 2.x")
    from xerparser.reader import Reader

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        a = dcma.DCMA14(Reader(FILES[name])).analysis()["analysis"]
    want = THEIRS[name]
    assert a["successors"]["cnt"] == want["successors"]
    assert a["predecessors"]["cnt"] == want["predecessors"]
    assert a["lags"]["cnt"] == want["lags"]
    assert a["leads"]["cnt"] == want["leads"]
    assert (a["relations"]["fs_cnt"], a["summary"]["relationship_cnt"]) == (want["fs"], want["relations"])
    assert a["constraints"]["cstr_cnt"] == want["constraints"]
    for key in ("totalfloat", "negativefloat", "duration", "invaliddates", "resources", "slippage", "critical"):
        assert a[key]["cnt"] == want[key], key
    assert round(a["cpli"]["cpli"], 2) == want["cpli"]
    assert (a["bei"]["earned"], a["bei"]["required"]) == want["bei"]
