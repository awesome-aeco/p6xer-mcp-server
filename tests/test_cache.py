"""The parse cache: one parse per file version, and never stale."""
import os
import shutil

import pytest

from p6xer_mcp_server import server
from tests.helpers import make_large_xer

BASELINE = os.path.join(os.path.dirname(__file__), "..", "examples", "warehouse-fitout-baseline.xer")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("P6XER_CACHE_ENTRIES", raising=False)
    monkeypatch.delenv("P6XER_CACHE_MAX_MB", raising=False)
    server._cache_clear()
    parses = []
    real = server.Reader
    monkeypatch.setattr(server, "Reader", lambda p: parses.append(p) or real(p))
    yield parses
    server._cache_clear()


def test_second_load_reuses_the_parse(fresh):
    a = server._load(BASELINE)
    b = server._load(BASELINE)
    assert a is b
    assert len(fresh) == 1
    assert server._CACHE_STATS == {"hits": 1, "misses": 1}


def test_changed_file_is_parsed_again(fresh, tmp_path):
    f = tmp_path / "a.xer"
    shutil.copy(BASELINE, f)
    first = server._load(str(f))
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    second = server._load(str(f))
    assert first is not second
    assert len(fresh) == 2
    assert len(server._CACHE) == 1  # the old version was dropped


def test_least_recently_used_file_is_evicted(fresh, tmp_path, monkeypatch):
    monkeypatch.setenv("P6XER_CACHE_ENTRIES", "2")
    files = []
    for n in range(3):
        f = tmp_path / f"{n}.xer"
        shutil.copy(BASELINE, f)
        files.append(str(f))
    for f in files:
        server._load(f)
    server._load(files[2])  # hit
    server._load(files[0])  # evicted earlier, parsed again
    assert len(fresh) == 4


def test_cache_can_be_turned_off(fresh, monkeypatch):
    monkeypatch.setenv("P6XER_CACHE_ENTRIES", "0")
    assert server._load(BASELINE) is not server._load(BASELINE)
    assert len(fresh) == 2


def test_files_over_the_size_limit_are_not_cached(fresh, monkeypatch):
    monkeypatch.setenv("P6XER_CACHE_MAX_MB", "0")
    server._load(BASELINE)
    server._load(BASELINE)
    assert len(fresh) == 2


def test_missing_file_still_raises():
    with pytest.raises(FileNotFoundError):
        server._load("/nope/missing.xer")


def test_cached_collections_cannot_be_changed():
    xer = server._load(BASELINE)
    with pytest.raises(AttributeError):
        xer.activities.append(1)


def test_second_tool_call_is_fast(tmp_path):
    import time
    big = tmp_path / "big.xer"
    make_large_xer(big, copies=100)
    t0 = time.perf_counter(); server.get_schedule_summary(str(big)); cold = time.perf_counter() - t0
    t0 = time.perf_counter(); server.get_schedule_summary(str(big)); warm = time.perf_counter() - t0
    assert warm < max(0.2, cold / 5)
