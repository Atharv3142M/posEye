"""A reconstruction archive that stops arriving part way must not be left behind as if it were complete."""
from __future__ import annotations

import http.server
import threading
from pathlib import Path

import pytest

from orchestrator.nodeodm import NodeODMClient, NodeODMError


class _Truncating(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", "100000")
        self.end_headers()
        self.wfile.write(b"PK" + b"0" * 5000)  # the connection closes after 5 KB of 100 KB
        self.wfile.flush()
        self.close_connection = True

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture()
def truncating_engine():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Truncating)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_truncated_archive_is_not_left_at_its_final_name(tmp_path: Path, truncating_engine):
    dest = tmp_path / "all.zip"
    with pytest.raises(Exception):
        NodeODMClient(truncating_engine).download_asset("uuid-1", "all.zip", dest)
    assert not dest.exists(), "a partial download must not look like a finished archive"
