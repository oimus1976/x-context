"""P4 fixture loop. No network."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from x_context import cli


class LoopTests(unittest.TestCase):
    def test_loop_keeps_sources_and_feeds_uncertainties_forward(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        fixture = root / "bookmarks.json"
        fixture.write_text(json.dumps([
            {"id": "111", "text": "saved claim #alpha", "last_seen_at": "2026-10-08T00:00:00Z", "subject_id": "42"},
            {"id": "222", "text": "plain saved claim", "last_seen_at": "2026-10-08T00:00:00Z", "subject_id": "42"},
        ]), encoding="utf-8")
        output = root / "out"
        output.mkdir()
        out, err = io.StringIO(), io.StringIO()
        with patch("x_context.x_api._urllib_transport", side_effect=AssertionError("network")):
            code = cli.main(
                ["loop-demo", "--fixture", str(fixture), "--output", str(output)],
                environ={}, stdout=out, stderr=err,
            )
        self.assertEqual(code, 0, err.getvalue())
        summary = json.loads(out.getvalue())
        self.assertEqual(summary["provider_requests_attempted"], 0)
        self.assertEqual(summary["sources"], 2)
        self.assertEqual(summary["next"], 1)
        source = (output / "kb-x-bookmark-111-20261008.md").read_text(encoding="utf-8")
        self.assertIn("## 【外部】", source)
        self.assertIn("saved claim #alpha", source)
        findings = (output / "findings.md").read_text(encoding="utf-8")
        self.assertIn("## 【AI】新しい所見", findings)
        self.assertIn("alpha", findings)
        self.assertNotIn("saved claim", findings)
        seeds = json.loads((output / "next-seeds-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(seeds["post_ids"], ["222"])
        self.assertTrue((output / "next" / "kb-x-bookmark-222-20261008.md").exists())
        self.assertFalse((output / "next" / "kb-x-bookmark-111-20261008.md").exists())
