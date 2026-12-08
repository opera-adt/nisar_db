"""The QA helper answers on both loopback addresses, and only on those.

``localhost`` resolves to ``::1`` first on some hosts, and VS Code's
Remote-SSH port forwarding does not fall back to IPv4: an IPv4-only helper
refused it, and the viewer never loaded (2026-12).
"""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _helper() -> ModuleType:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(
        "qa_browse_server", SCRIPTS / "qa_browse_server.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ipv6_loopback() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
            s.bind(("::1", 0))
    except OSError:
        return False
    return True


class Hello(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"hello")

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def running():
    """Start the helper's servers on a free port; stop them afterwards."""
    helper = _helper()
    servers = helper.loopback_servers(0, Hello)
    thread = threading.Thread(target=helper.serve, args=(servers,), daemon=True)
    thread.start()
    yield servers
    servers[0].shutdown()
    thread.join(timeout=5)
    assert not thread.is_alive()


def _get(host: str, port: int) -> bytes:
    with urllib.request.urlopen(f"http://{host}:{port}/", timeout=5) as resp:
        return resp.read()


def test_only_loopback_addresses(running) -> None:
    hosts = {s.server_address[0] for s in running}

    assert hosts <= {"127.0.0.1", "::1"}
    assert "127.0.0.1" in hosts


@pytest.mark.skipif(not _ipv6_loopback(), reason="no IPv6 loopback here")
def test_both_loopbacks_answer_on_one_port(running) -> None:
    (port,) = {s.server_port for s in running}

    assert len(running) == 2
    assert _get("127.0.0.1", port) == b"hello"
    assert _get("[::1]", port) == b"hello"


def test_ipv4_only_when_ipv6_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    helper = _helper()

    def no_ipv6(*args: object) -> None:
        raise OSError("Cannot assign requested address")

    monkeypatch.setattr(helper, "_IPv6HTTPServer", no_ipv6)
    servers = helper.loopback_servers(0, Hello)
    try:
        assert [s.server_address[0] for s in servers] == ["127.0.0.1"]
        assert "IPv4 only" in capsys.readouterr().out
    finally:
        servers[0].server_close()
