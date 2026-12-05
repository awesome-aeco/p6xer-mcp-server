"""Guards that fail CI when the tool schema grows too large, when code reaches for the network,
or (opt-in) when a very large file breaks the response budget."""
import ast
import asyncio
import json
import os
import socket
import time
from pathlib import Path

import pytest

from p6xer_mcp_server import server
from tests.helpers import EXAMPLES, make_large_xer
from tests.test_caps import CHARS_PER_TOKEN, MAX_TOKENS, call, tool_calls

BASELINE = str(EXAMPLES / "warehouse-fitout-baseline.xer")
UPDATE = str(EXAMPLES / "warehouse-fitout-update.xer")
SRC = Path(server.__file__).parent

# The schema (names, descriptions, input schemas, annotations) is sent to the model on every
# session, so it counts against the user's context. Measured at about 4,300 tokens for 15 tools.
SCHEMA_BUDGET_TOKENS = 6_000
PER_TOOL_BUDGET_CHARS = 2_500


def _wire_tools() -> list[dict]:
    tools = asyncio.run(server.mcp.list_tools())
    return [t.model_dump(by_alias=True, exclude_none=True) for t in tools]


def test_tool_schema_stays_within_its_token_budget():
    tools = _wire_tools()
    total = sum(len(json.dumps(t)) for t in tools)
    assert total / CHARS_PER_TOKEN <= SCHEMA_BUDGET_TOKENS, f"tool schema is {total} characters"
    for t in tools:
        assert len(json.dumps(t)) <= PER_TOOL_BUDGET_CHARS, f"{t['name']} schema is too long"


def test_every_tool_documents_its_parameters_and_purpose():
    for t in _wire_tools():
        assert len(t.get("description", "")) >= 40, f"{t['name']} needs a description"


# ── No network ───────────────────────────────────────────────────────────────

NETWORK_MODULES = {"requests", "urllib", "urllib3", "http", "httpx", "aiohttp", "socket", "ssl", "ftplib", "smtplib", "websockets"}


def test_server_code_does_not_import_network_modules():
    for path in SRC.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for n in names:
                assert n.split(".")[0] not in NETWORK_MODULES, f"{path.name} imports {n}"


LOOPBACK = {"127.0.0.1", "::1", "localhost", ""}


def test_no_tool_opens_a_network_connection(monkeypatch):
    """Block every outbound connection. Loopback stays open: asyncio builds its own socket pair
    on 127.0.0.1 on Windows."""
    def host_of(addr):
        return addr[0] if isinstance(addr, tuple) else None  # None: a Unix socket path

    def guard(real):
        def wrapper(first, *a, **k):
            # socket.connect(self, addr) has the address second; create_connection(addr) first.
            addr = a[0] if isinstance(first, socket.socket) else first
            if host_of(addr) not in LOOPBACK | {None}:
                raise AssertionError("a tool tried to use the network")
            return real(first, *a, **k)
        return wrapper

    def guard_name(real):
        def wrapper(host, *a, **k):
            if host not in LOOPBACK:
                raise AssertionError("a tool tried to use the network")
            return real(host, *a, **k)
        return wrapper

    monkeypatch.setattr(socket.socket, "connect", guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guard(socket.socket.connect_ex))
    monkeypatch.setattr(socket, "create_connection", guard(socket.create_connection))
    monkeypatch.setattr(socket, "getaddrinfo", guard_name(socket.getaddrinfo))
    monkeypatch.setattr(socket, "gethostbyname", guard_name(socket.gethostbyname))
    server._cache_clear()
    for name, args in tool_calls(BASELINE, UPDATE):
        result, _ = call(name, args)
        # Tools turn exceptions into {"error": ...}, so a refused connection shows up here.
        assert "network" not in str(result.get("error", "")), f"{name} used the network"


# ── Scale (opt-in: P6XER_SCALE=1, run in CI on one job) ──────────────────────

@pytest.mark.skipif(not os.environ.get("P6XER_SCALE"), reason="set P6XER_SCALE=1 to run the 20,000-activity test")
def test_twenty_thousand_activities_stay_within_budget_and_time(tmp_path):
    big = make_large_xer(tmp_path / "big.xer", copies=1000)
    server._cache_clear()
    t0 = time.perf_counter()
    for name, args in tool_calls(str(big), str(big)):
        _, size = call(name, args)
        assert size / CHARS_PER_TOKEN <= MAX_TOKENS, f"{name} returned {size} characters"
    assert time.perf_counter() - t0 < 120
