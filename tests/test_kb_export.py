"""Offline PARA export. Synthetic bookmarks only. No network."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from x_context import cli, kb_export


T1 = "2026-10-08T00:00:00Z"
LONG = "あ" * 300


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "x-context" / "data"
        self.data.mkdir(parents=True)
        self.out = self.root / "out"
        self.out.mkdir()
        self.env = {"LOCALAPPDATA": str(self.root)}
        self.store = self.data / "bookmarks-v1.json"
        self.store.write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42", "username": "owner_user"},
            "created_at": T1, "updated_at": T1,
            "items": [
                {"id": "111", "text": "short claim", "first_seen_at": T1, "last_seen_at": T1},
                {"id": "222", "text": LONG, "first_seen_at": T1, "last_seen_at": T1},
            ],
        }), encoding="utf-8")

    def run_export(self, extra=None):
        out, err = io.StringIO(), io.StringIO()
        args = ["export", "--output", str(self.out), *(extra or [])]
        with patch("x_context.x_api._urllib_transport", side_effect=AssertionError("network")), \
             patch("x_context.x_api._bookmarks_transport", side_effect=AssertionError("network")):
            code = cli.main(args, environ=self.env, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_excerpt_roles_and_ledger_skip(self):
        code, out, err = self.run_export()
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertGreaterEqual(summary["exported"], 1)
        text = (self.out / "kb-x-bookmark-111-20261008.md").read_text(encoding="utf-8")
        self.assertIn("verification_status: unverified", text)
        self.assertIn("approval_status: pending", text)
        self.assertIn("## 【外部】投稿の内容（投稿者の主張・未検証）", text)
        self.assertIn("## 【AI】解釈", text)
        self.assertIn("> not_generated", text)
        self.assertIn("## 【本人】判断：未記録", text)
        self.assertIn("> 未記録", text)
        self.assertIn("Author relation: author_not_stored", text)
        long_file = next(self.out.glob("kb-x-bookmark-222-*.md")).read_text(encoding="utf-8")
        self.assertIn("Excerpt: shortened (280 of 300 characters)", long_file)
        self.assertNotIn("あ" * 281, long_file)
        ledger = json.loads((self.out / kb_export.LEDGER_NAME).read_text(encoding="utf-8"))
        self.assertIn("111", ledger["post_ids"])
        code2, out2, err2 = self.run_export()
        self.assertEqual(code2, 0, err2)
        self.assertEqual(json.loads(out2)["exported"], 0)
        self.assertGreater(json.loads(out2)["skipped"], 0)

    def test_full_text_flag_and_direct_roles(self):
        own = kb_export.render_post(
            {"id": "222", "text": LONG, "author_id": "42", "last_seen_at": T1},
            subject_id="42", full_text=True)
        other = kb_export.render_post(
            {"id": "333", "text": "someone else", "author_id": "7", "last_seen_at": T1},
            subject_id="42", full_text=False)
        self.assertIn("Author relation: authenticated_subject", own)
        self.assertIn("あ" * 300, own)
        self.assertNotIn("Excerpt: shortened", own)
        self.assertIn("Author relation: external_author", other)
        self.assertIn("classification: \"0_Inbox\"", other)

    def test_refuses_index_filenames_and_does_not_call_google(self):
        for name in ("INDEX.md", "keywords.md", "open-loops.md", "Context-index.md"):
            target = self.root / name
            target.mkdir()
            with self.subTest(name=name):
                out, err = io.StringIO(), io.StringIO()
                code = cli.main(["export", "--output", str(target)], environ=self.env,
                                stdout=out, stderr=err)
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(err.getvalue())["error_category"], "invalid_input")
                self.assertEqual(list(target.iterdir()), [])
        self.assertFalse((self.out / "INDEX.md").exists())
