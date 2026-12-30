"""Tests for scripts/release/update_release_ffmpeg_section.py against a fake GitHub API.

The fake server answers GET /repos/<repo>/releases/tags/<tag> and PATCH /repos/<repo>/releases/<id>
and records every request, so the tests can check exactly what would be sent.
"""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "release"))
import update_release_ffmpeg_section as upd  # noqa: E402

REPO = "owner/repo"
OLD_SECTION = "## FFmpeg source\n\nold text line\n"
NEW_SECTION = "## FFmpeg source\n\nnew text line\n"
BODY = (
    "# posEye 1.0.0\n\nIntro paragraph.\n\n"
    + OLD_SECTION
    + "\n## Known issues\n\n- one\n"
)


class FakeGitHub:
    def __init__(self, release):
        self.release = release
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append(("GET", self.path, None, self.headers.get("Authorization")))
                if self.path == f"/repos/{REPO}/releases/tags/v1.0.0":
                    return self._send(200, outer.release)
                self._send(404, {"message": "Not Found"})

            def do_PATCH(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"null")
                outer.requests.append(("PATCH", self.path, payload, self.headers.get("Authorization")))
                if self.path == f"/repos/{REPO}/releases/{outer.release['id']}":
                    outer.release["body"] = payload.get("body", outer.release["body"])
                    return self._send(200, outer.release)
                self._send(404, {"message": "Not Found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def patches(self):
        return [r for r in self.requests if r[0] == "PATCH"]


class UpdateSectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.section_file = Path(self.tmp.name) / "section.md"
        self.section_file.write_text(NEW_SECTION, encoding="utf-8")
        self.env_backup = dict(os.environ)
        os.environ["GH_TOKEN"] = "test-token-not-real"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env_backup)
        self.tmp.cleanup()

    def run_script(self, fake, *extra):
        argv = ["--api", fake.url, "--repo", REPO, "--section-file", str(self.section_file), *extra]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = upd.main(argv)
        return code, out.getvalue(), err.getvalue()

    def release(self, body=BODY, draft=False):
        return {"id": 42, "tag_name": "v1.0.0", "name": "posEye 1.0.0", "draft": draft, "body": body}

    # --- pure function ---
    def test_replaces_only_the_section(self):
        out = upd.replace_section(BODY, NEW_SECTION)
        self.assertEqual(out, "# posEye 1.0.0\n\nIntro paragraph.\n\n" + NEW_SECTION + "\n## Known issues\n\n- one\n")

    def test_section_at_end_of_body(self):
        body = "# t\n\n" + OLD_SECTION
        self.assertEqual(upd.replace_section(body, NEW_SECTION), "# t\n\n" + NEW_SECTION)

    def test_other_text_is_byte_identical(self):
        out = upd.replace_section(BODY, NEW_SECTION)
        self.assertTrue(out.startswith("# posEye 1.0.0\n\nIntro paragraph.\n\n"))
        self.assertTrue(out.endswith("\n## Known issues\n\n- one\n"))

    def test_missing_heading_is_refused(self):
        with self.assertRaises(ValueError):
            upd.replace_section("# t\n\nno section here\n", NEW_SECTION)

    def test_two_headings_are_refused(self):
        with self.assertRaises(ValueError):
            upd.replace_section(BODY + "\n" + OLD_SECTION, NEW_SECTION)

    # --- against the fake API ---
    def test_dry_run_sends_nothing(self):
        with FakeGitHub(self.release()) as fake:
            code, out, _ = self.run_script(fake)
            self.assertEqual(code, 0)
            self.assertEqual(fake.patches(), [])
            self.assertIn("Dry run", out)

    def test_apply_sends_one_patch_with_only_body(self):
        with FakeGitHub(self.release()) as fake:
            code, out, _ = self.run_script(fake, "--apply")
            self.assertEqual(code, 0)
            patches = fake.patches()
            self.assertEqual(len(patches), 1)
            method, path, payload, auth = patches[0]
            self.assertEqual(path, f"/repos/{REPO}/releases/42")
            self.assertEqual(list(payload.keys()), ["body"])
            self.assertEqual(payload["body"], upd.replace_section(BODY, NEW_SECTION))
            self.assertEqual(auth, "Bearer test-token-not-real")

    def test_second_run_is_a_no_op(self):
        with FakeGitHub(self.release(body=upd.replace_section(BODY, NEW_SECTION))) as fake:
            code, out, _ = self.run_script(fake, "--apply")
            self.assertEqual(code, 0)
            self.assertEqual(fake.patches(), [])
            self.assertIn("already matches", out)

    def test_other_tag_is_refused(self):
        with FakeGitHub(self.release()) as fake:
            code, _, err = self.run_script(fake, "--tag", "v1.0.1", "--apply")
            self.assertEqual(code, 2)
            self.assertEqual(fake.requests, [])
            self.assertIn("only v1.0.0", err)

    def test_draft_release_is_refused(self):
        with FakeGitHub(self.release(draft=True)) as fake:
            code, _, err = self.run_script(fake, "--apply")
            self.assertEqual(code, 1)
            self.assertEqual(fake.patches(), [])

    def test_missing_heading_sends_nothing(self):
        with FakeGitHub(self.release(body="# t\n\nno section\n")) as fake:
            code, _, err = self.run_script(fake, "--apply")
            self.assertEqual(code, 1)
            self.assertEqual(fake.patches(), [])

    def test_missing_token_is_refused(self):
        del os.environ["GH_TOKEN"]
        with FakeGitHub(self.release()) as fake:
            code, _, err = self.run_script(fake, "--apply")
            self.assertEqual(code, 2)
            self.assertEqual(fake.requests, [])

    def test_section_file_must_start_with_heading(self):
        self.section_file.write_text("just text\n", encoding="utf-8")
        with FakeGitHub(self.release()) as fake:
            code, _, _ = self.run_script(fake, "--apply")
            self.assertEqual(code, 2)
            self.assertEqual(fake.requests, [])


if __name__ == "__main__":
    unittest.main()
