"""Issue #83: `context` real-stdout bytes are UTF-8, BOM-free and LF-only.

Synthetic only: stores live in a temporary LOCALAPPDATA built from the stage-3
fixture; no real data, credentials, network or X API. A cp932 locale is
simulated with ``PYTHONIOENCODING=cp932`` so the subprocess tests run the same
way on Windows and on POSIX CI.
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from x_context import cli, page_capture
from x_context.x_api import HttpResponse

import test_reference_capture_quality as quality

REPO = Path(__file__).resolve().parents[1]

# Japanese, box drawing, emoji, em dash, tab and cp932-specific characters.
SPECIAL = ("日本語の本文：設計メモ — em dash\n"
           "┌──────┐ 罫線\n│ 図 │\n└──────┘\n"
           "絵文字 🚀✅ ❯ ● ⎿ ▐▛███▜▌\n"
           "cp932固有: ①②③ ～ ― ∥ ￢ ㈱\n"
           "\tタブ字下げ\n"
           "END-MARKER")
POST_TEXT = "合成ポスト — 🚀 ①"

PATHS = {
    "plain": ["context"],
    "combined": ["context", "--include-saved-details"],
    "post": ["context", "--include-saved-details", "--post-id", "100"],
    "full": ["context", "--include-saved-details", "--post-id", "100", "--full-page-text"],
}

OUTPUT_ERROR = {"diagnostic": "error", "operation": "context",
                "error_category": "output_error", "provider_requests_attempted": 0}

# Tripwires for the guarded subprocess run (AC-7).
_GUARD = """
import socket, sys
def _deny(*a, **k):
    sys.stderr.write("NETWORK-ATTEMPT\\n"); raise OSError("denied")
socket.getaddrinfo = _deny; socket.create_connection = _deny; socket.socket.connect = _deny
from x_context import cli
def _cred(*a, **k):
    sys.stderr.write("CREDENTIAL-ATTEMPT\\n"); raise AssertionError("denied")
cli.resolve_user_access_token = _cred
raise SystemExit(cli.main())
"""


class _Store:
    """Synthetic stores with SPECIAL text in a bookmark and a thread page."""

    def __init__(self, case: unittest.TestCase):
        helper = quality.ReferenceCaptureQualityTests(
            "test_Q3_01_default_and_full_views_from_one_saved_record")
        helper.setUp()
        case.addCleanup(helper.doCleanups)
        value = json.loads(helper.main.read_text(encoding="utf-8"))
        value["items"][0]["text"] = POST_TEXT
        helper.main.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        helper.write_records([quality._record(0, SPECIAL)])
        self.root = helper.root
        self.data = helper.data
        self.env = dict(helper.env)

    def hashes(self) -> dict:
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self.data.iterdir())}


def _render(env, args) -> str:
    out, err = io.StringIO(), io.StringIO()
    rc = cli.main(args, environ=env, stdout=out, stderr=err)
    assert (rc, err.getvalue()) == (0, ""), (rc, err.getvalue())
    return out.getvalue()


def _child_env(root: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")}
    env.update({"PYTHONIOENCODING": "cp932", "LOCALAPPDATA": str(root),
                "PYTHONPATH": str(REPO)})
    return env


class _FakeRealStdout(io.TextIOWrapper):
    """A process-like stdout: cp932 text layer over a binary buffer."""

    def __init__(self, raw=None):
        super().__init__(raw if raw is not None else io.BytesIO(),
                         encoding="cp932", newline="\r\n")


class _FailingBuffer(io.BytesIO):
    def __init__(self, *, fail_write=False, fail_flush=False):
        super().__init__()
        self.fail_write, self.fail_flush = fail_write, fail_flush

    def write(self, data):
        if self.fail_write:
            raise OSError("SECRET-DETAIL write failed")
        return super().write(data)

    def flush(self):
        if self.fail_flush:
            raise OSError("SECRET-DETAIL flush failed")
        return super().flush()


class _FailingTextFlush(_FakeRealStdout):
    def flush(self):
        raise OSError("SECRET-DETAIL text flush failed")


class ContextStdoutSubprocessTests(unittest.TestCase):
    def setUp(self):
        self.store = _Store(self)
        self.env = _child_env(self.store.root)

    def run_child(self, args, **kw):
        return subprocess.run([sys.executable, "-m", "x_context", *args], cwd=REPO,
                              env=self.env, timeout=60, **kw)

    def test_AC1_AC4_pipe_and_file_succeed_for_all_four_paths(self):
        for name, args in PATHS.items():
            expected = _render(self.store.env, args).encode("utf-8")
            with self.subTest(path=name, sink="pipe"):
                r = self.run_child(args, capture_output=True)
                self.assertEqual((r.returncode, r.stderr), (0, b""))
                self.assertEqual(r.stdout, expected)
            with self.subTest(path=name, sink="file"):
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "out.md"
                    with open(target, "wb") as sink:
                        r = self.run_child(args, stdout=sink, stderr=subprocess.PIPE)
                    self.assertEqual((r.returncode, r.stderr), (0, b""))
                    self.assertEqual(target.read_bytes(), expected)

    def test_AC2_AC3_utf8_without_bom_lf_only_and_characters_kept(self):
        r = self.run_child(PATHS["full"], capture_output=True)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(r.stdout.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", r.stdout)
        text = r.stdout.decode("utf-8")
        self.assertIn(SPECIAL, text)
        self.assertIn(POST_TEXT, text)
        plain = self.run_child(PATHS["plain"], capture_output=True)
        self.assertIn(POST_TEXT, plain.stdout.decode("utf-8"))

    def test_AC6_closed_pipe_is_diagnosed_without_exit_time_reraise(self):
        read_end, write_end = os.pipe()
        os.close(read_end)
        try:
            r = self.run_child(PATHS["full"], stdout=write_end, stderr=subprocess.PIPE)
        finally:
            os.close(write_end)
        self.assert_output_error(r)

    def test_AC6_shared_closed_pipe_preserves_exit_2(self):
        read_end, write_end = os.pipe()
        os.close(read_end)
        try:
            r = self.run_child(PATHS["full"], stdout=write_end, stderr=subprocess.STDOUT)
        finally:
            os.close(write_end)
        self.assertEqual(r.returncode, 2)

    @unittest.skipUnless(sys.platform == "win32", "requires Windows PowerShell 5.1")
    def test_AC8_powershell_51_documented_save_with_spaces_in_userprofile(self):
        def save_command(path):
            return next(line for line in path.read_text(encoding="utf-8").splitlines()
                        if line.startswith(("cmd /c ", "cmd.exe /d /c --% "))
                        and "--full-page-text" in line)

        command = save_command(REPO / "README.md")
        self.assertEqual(command, save_command(
            REPO / "docs/specs/0010-context-stdout-encoding.md"))
        script = (
            'if ($PSVersionTable.PSVersion -notlike "5.1.*") { exit 99 }\n'
            + command.replace("POST_ID", "100") + "\nexit $LASTEXITCODE\n"
        )
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        expected = _render(self.store.env, PATHS["full"]).encode("utf-8")
        child_env = dict(self.env)
        child_env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + child_env["PATH"]
        with tempfile.TemporaryDirectory(prefix="Synthetic User ") as home:
            child_env["USERPROFILE"] = home
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                cwd=REPO, env=child_env,
                capture_output=True, timeout=60,
            )
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
            self.assertEqual((Path(home) / "x-context-context.md").read_bytes(), expected)

    def test_AC6_unwritable_stdout_is_diagnosed_without_exit_time_reraise(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "readonly.md"
            target.write_bytes(b"")
            with open(target, "rb") as sink:
                r = self.run_child(PATHS["post"], stdout=sink, stderr=subprocess.PIPE)
        self.assert_output_error(r)

    def assert_output_error(self, r):
        err = r.stderr.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 2, err)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("Exception ignored", err)
        self.assertEqual([json.loads(line) for line in err.splitlines() if line.strip()],
                         [OUTPUT_ERROR])

    def test_AC7_no_store_change_credentials_network_or_x_api(self):
        before = self.store.hashes()
        for name, args in PATHS.items():
            with self.subTest(path=name):
                r = subprocess.run([sys.executable, "-c", _GUARD, *args], cwd=REPO,
                                   env=self.env, capture_output=True, timeout=60)
                self.assertEqual((r.returncode, r.stderr), (0, b""))
        self.assertEqual(self.store.hashes(), before)


class ContextStdoutInProcessTests(unittest.TestCase):
    def setUp(self):
        self.store = _Store(self)

    def run_real(self, args, fake_stdout):
        err = io.StringIO()
        with patch.object(sys, "stdout", fake_stdout):
            rc = cli.main(args, environ=self.store.env, stderr=err)
        return rc, err.getvalue()

    def test_AC2_real_stdout_bytes_bypass_text_layer_encoding_and_newline(self):
        expected = _render(self.store.env, PATHS["full"]).encode("utf-8")
        fake = _FakeRealStdout()
        rc, err = self.run_real(PATHS["full"], fake)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(fake.buffer.getvalue(), expected)
        self.assertEqual((fake.encoding, fake.buffer.getvalue().count(b"\r")), ("cp932", 0))

    def test_AC5_injected_stdout_keeps_its_own_encoding_and_newline(self):
        view = _render(self.store.env, PATHS["full"])
        raw = io.BytesIO()
        injected = io.TextIOWrapper(raw, encoding="cp932", errors="replace", newline="\r\n")
        rc = cli.main(PATHS["full"], environ=self.store.env, stdout=injected, stderr=io.StringIO())
        injected.flush()
        self.assertEqual(rc, 0)
        self.assertEqual(raw.getvalue(),
                         view.replace("\n", "\r\n").encode("cp932", errors="replace"))
        self.assertEqual(injected.encoding, "cp932")

    def test_AC5_text_only_stdout_replacement_keeps_text_write(self):
        view = _render(self.store.env, PATHS["post"])
        replaced = io.StringIO()
        rc, err = self.run_real(PATHS["post"], replaced)
        self.assertEqual((rc, err, replaced.getvalue()), (0, "", view))

    def test_AC5_read_command_real_stdout_contract_unchanged(self):
        body = json.dumps({"data": {"id": "123", "text": "日本語"}}).encode("utf-8")

        def transport(request):
            return HttpResponse(status=200, headers={}, body=body)

        fake = _FakeRealStdout()
        with patch.object(sys, "stdout", fake):
            rc = cli.main(["read", "https://x.com/example/status/123"],
                          environ={"X_CONTEXT_BEARER_TOKEN": "fake-token"},
                          transport=transport, stderr=io.StringIO())
        fake.flush()
        self.assertEqual(rc, 0)
        raw = fake.buffer.getvalue()
        # Still written through the process text layer: cp932 bytes, CRLF.
        self.assertTrue(raw.endswith(b"\r\n"))
        self.assertIn("日本語".encode("cp932"), raw)
        self.assertNotIn("日本語".encode("utf-8"), raw)
        payload = json.loads(raw.decode("cp932"))
        self.assertEqual((payload["operation"], payload["items"]),
                         ("read", [{"id": "123", "text": "日本語"}]))

    def test_AC6_output_failures_use_fixed_diagnostic_and_exit_2(self):
        cases = {
            "buffer_write": _FakeRealStdout(_FailingBuffer(fail_write=True)),
            "buffer_flush": _FakeRealStdout(_FailingBuffer(fail_flush=True)),
            "text_flush": _FailingTextFlush(),
            "no_stdout": None,
        }
        for name, fake in cases.items():
            with self.subTest(case=name):
                rc, err = self.run_real(PATHS["post"], fake)
                self.assertEqual(rc, 2)
                self.assertEqual(json.loads(err), OUTPUT_ERROR)
                self.assertNotIn("SECRET-DETAIL", err)

    def test_AC6_stderr_write_or_flush_failure_preserves_exit_2(self):
        for method in ("write", "flush"):
            with self.subTest(method=method):
                err = io.StringIO()
                fake = _FakeRealStdout(_FailingBuffer(fail_write=True))
                with (patch.object(sys, "stdout", fake),
                      patch.object(err, method, side_effect=OSError("stderr unavailable"))):
                    rc = cli.main(PATHS["post"], environ=self.store.env, stderr=err)
                self.assertEqual(rc, 2)

    def test_AC6_unencodable_view_writes_no_bytes(self):
        fake = _FakeRealStdout()
        with patch.object(cli, "render_local_context", return_value="ok \ud800 lone surrogate"):
            rc, err = self.run_real(PATHS["plain"], fake)
        self.assertEqual((rc, json.loads(err)), (2, OUTPUT_ERROR))
        self.assertEqual(fake.buffer.getvalue(), b"")
        self.assertNotIn("surrogate", err)

    def test_AC7_in_process_paths_make_no_network_attempt(self):
        before = self.store.hashes()
        with (patch.object(page_capture, "_resolver", side_effect=AssertionError("no DNS")),
              patch.object(page_capture, "_transport", side_effect=AssertionError("no network"))):
            for args in PATHS.values():
                rc, err = self.run_real(args, _FakeRealStdout())
                self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.store.hashes(), before)


if __name__ == "__main__":
    unittest.main()
