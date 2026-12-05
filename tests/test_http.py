"""Optional HTTP transport: argument parsing and one real initialize round trip over loopback."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from p6xer_mcp_server import __version__
from p6xer_mcp_server.server import _parse_args


def test_defaults_are_stdio_on_localhost(monkeypatch):
    for k in ("P6XER_TRANSPORT", "P6XER_HOST", "P6XER_PORT"):
        monkeypatch.delenv(k, raising=False)
    a = _parse_args([])
    assert (a.transport, a.host, a.port) == ("stdio", "127.0.0.1", 8000)


def test_env_and_flags(monkeypatch):
    monkeypatch.setenv("P6XER_TRANSPORT", "streamable-http")
    monkeypatch.setenv("P6XER_HOST", "0.0.0.0")
    monkeypatch.setenv("P6XER_PORT", "9001")
    a = _parse_args([])
    assert (a.transport, a.host, a.port) == ("streamable-http", "0.0.0.0", 9001)
    assert _parse_args(["--transport", "stdio", "--port", "1234"]).port == 1234
    assert _parse_args(["--transport", "stdio"]).transport == "stdio"


def test_bad_port_env_falls_back(monkeypatch):
    monkeypatch.setenv("P6XER_PORT", "abc")
    assert _parse_args([]).port == 8000


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_http_initialize_round_trip():
    port = _free_port()
    env = {**os.environ, "P6XER_TRANSPORT": "streamable-http", "P6XER_PORT": str(port)}
    proc = subprocess.Popen(
        [sys.executable, "-c", "from p6xer_mcp_server.server import run; run()"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        body = json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "0"}},
        }).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp", data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        text, deadline = None, time.time() + 30
        while time.time() < deadline:
            if proc.poll() is not None:
                pytest.fail("server exited: " + proc.stderr.read().decode()[-500:])
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    text = r.read().decode()
                break
            except OSError:
                time.sleep(0.3)
        assert text is not None, "server did not answer"
        assert '"p6xer' in text.lower() or "p6xer" in text.lower()
        assert __version__ in text
    finally:
        proc.terminate()
        proc.wait(timeout=10)
