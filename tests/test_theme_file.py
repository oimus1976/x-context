"""AI theme file. Offline grouper only. No network and no model call."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from x_context import cli, theme_file


POST = """---
id: "x-bookmark-111"
verification_status: unverified
approval_status: pending
---

## 【外部】投稿の内容（投稿者の主張・未検証）

> saved claim #alpha about a thing

## 【AI】解釈

> not_generated

## 【本人】判断：未記録

> 未記録
"""


class ThemeTests(unittest.TestCase):
    def test_default_grouper_links_sources_and_omits_their_text(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / "in"
        source.mkdir()
        (source / "kb-x-bookmark-111-20261008.md").write_text(POST, encoding="utf-8")
        other = POST.replace("#alpha", "no tag").replace("111", "222")
        (source / "kb-x-bookmark-222-20261008.md").write_text(other, encoding="utf-8")
        output = root / "themes.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("x_context.bookmark_threads_v2.utcnow", return_value="2026-12-06T00:00:00Z"):
            code = cli.main(
                ["themes", "--input", str(source), "--output", str(output)],
                environ={}, stdout=out, stderr=err,
            )
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["themes"], 2)
        text = output.read_text(encoding="utf-8")
        self.assertIn("verification_status: unverified", text)
        self.assertIn("approval_status: pending", text)
        self.assertIn("## 【AI】テーマ", text)
        self.assertIn("[kb-x-bookmark-111-20261008.md](kb-x-bookmark-111-20261008.md)", text)
        self.assertIn("### alpha", text)
        self.assertIn("### unthemed", text)
        self.assertNotIn("saved claim", text)
        self.assertNotIn("未記録", text)
        self.assertNotIn("## 【本人】", text)
        self.assertNotIn("## 【外部】", text)

    def test_custom_grouper_is_used_and_makes_no_request(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / "in"
        source.mkdir()
        (source / "kb-x-bookmark-111-20261008.md").write_text(POST, encoding="utf-8")
        output = root / "themes.md"

        def grouper(records):
            self.assertEqual(len(records), 1)
            return [("fixed-theme", [records[0][0]])]

        counts = theme_file.write_theme_file(
            source, output, updated_at="2026-12-06T00:00:00Z", grouper=grouper)
        self.assertEqual(counts, {"themes": 1, "bookmarks": 1})
        self.assertIn("### fixed-theme", output.read_text(encoding="utf-8"))

    def test_refuses_an_index_filename(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / "in"
        source.mkdir()
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            ["themes", "--input", str(source), "--output", str(root / "INDEX.md")],
            environ={}, stdout=out, stderr=err,
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err.getvalue())["error_category"], "invalid_input")
