"""author_id on bookmarks save, and the context label. Synthetic data only."""
import io
import json
from pathlib import Path
import tempfile
import unittest

from x_context import bookmark_store, cli, local_context, x_api
from x_context.canonical import CanonicalEnvelope, CanonicalPost, Page
from datetime import datetime, timezone


T1 = "2026-10-08T00:00:00Z"


def _reply(status, payload):
    return x_api.HttpResponse(status, {}, json.dumps(payload).encode())


class BookmarkAuthorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "x-context" / "data"
        self.data.mkdir(parents=True)
        self.env = {"LOCALAPPDATA": str(self.root), "X_CONTEXT_USER_ACCESS_TOKEN": "synthetic-token"}
        self.store = self.data / "bookmarks-v1.json"

    def save(self, posts):
        def transport(request):
            transport.calls.append(request)
            if len(transport.calls) == 1:
                return _reply(200, {"data": {"id": "42", "username": "owner_user"}})
            return _reply(200, {"data": posts, "meta": {"result_count": len(posts)}})
        transport.calls = []
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["bookmarks", "save", "--max-results", str(len(posts))],
                        environ=self.env, transport=transport, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue(), transport.calls

    def test_save_requests_author_on_the_existing_bookmark_get(self):
        code, out, err, calls = self.save([
            {"id": "111", "text": "mine", "author_id": "42"},
            {"id": "222", "text": "theirs", "author_id": "7"},
            {"id": "333", "text": "unknown"},
        ])
        self.assertEqual(code, 0, err)
        self.assertNotIn("author_id", json.loads(out)["items"][0])
        query = calls[1].url
        self.assertIn("post.fields=author_id", query)
        self.assertEqual(len(calls), 2)
        saved = json.loads(self.store.read_text(encoding="utf-8"))
        by_id = {item["id"]: item for item in saved["items"]}
        self.assertEqual(by_id["111"]["author_id"], "42")
        self.assertEqual(by_id["222"]["author_id"], "7")
        self.assertNotIn("author_id", by_id["333"])
        view = local_context.render(saved, max_items=10)
        self.assertIn("Author relation: authenticated_subject (the authenticated user's own text)", view)
        self.assertIn("Author relation: external_author (another person's text that the user bookmarked)", view)
        self.assertIn("Author relation: author_not_stored", view)

    def test_older_store_without_author_still_renders(self):
        self.store.write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42"}, "created_at": T1, "updated_at": T1,
            "items": [{"id": "111", "text": "old", "first_seen_at": T1, "last_seen_at": T1}],
        }), encoding="utf-8")
        snapshot = bookmark_store.preflight(self.env)
        self.assertIsNone(snapshot.value["items"][0].get("author_id"))
        self.assertIn("author_not_stored", local_context.render(snapshot.value))

    def test_conflicting_author_does_not_replace_the_store(self):
        self.store.write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42", "username": "owner_user"}, "created_at": T1, "updated_at": T1,
            "items": [{"id": "111", "text": "old", "author_id": "42",
                       "first_seen_at": T1, "last_seen_at": T1}],
        }), encoding="utf-8")
        before = self.store.read_bytes()
        code, _out, err, _calls = self.save([{"id": "111", "text": "old", "author_id": "99"}])
        self.assertEqual(code, 2, err)
        self.assertEqual(json.loads(err)["error_category"], "storage_error")
        self.assertEqual(self.store.read_bytes(), before)

    def test_later_save_fills_a_missing_author_and_keeps_absence_as_absence(self):
        self.store.write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42", "username": "owner_user"}, "created_at": T1, "updated_at": T1,
            "items": [{"id": "111", "text": "old", "first_seen_at": T1, "last_seen_at": T1}],
        }), encoding="utf-8")
        code, _out, err, _calls = self.save([{"id": "111", "text": "old", "author_id": "7"}])
        self.assertEqual(code, 0, err)
        item = json.loads(self.store.read_text(encoding="utf-8"))["items"][0]
        self.assertEqual(item["author_id"], "7")
        self.assertEqual(item["first_seen_at"], T1)

    def test_malformed_author_is_provider_error_and_writes_nothing(self):
        code, _out, err, _calls = self.save([{"id": "111", "text": "bad", "author_id": "nope"}])
        self.assertEqual(code, 3, err)
        self.assertEqual(json.loads(err)["error_category"], "provider_error")
        self.assertFalse(self.store.exists())

    def test_direct_save_without_authors_leaves_old_author(self):
        snapshot = bookmark_store.preflight(self.env)
        envelope = CanonicalEnvelope(
            "bookmarks", datetime(2026, 10, 8, tzinfo=timezone.utc),
            x_api.AuthenticatedSubject("42", None),
            (CanonicalPost("111", "text"),), Page(None, True))
        self.store.write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42"}, "created_at": T1, "updated_at": T1,
            "items": [{"id": "111", "text": "old", "author_id": "42",
                       "first_seen_at": T1, "last_seen_at": T1}],
        }), encoding="utf-8")
        snapshot = bookmark_store.preflight(self.env)
        bookmark_store.save(snapshot, envelope, author_ids=(None,))
        item = json.loads(self.store.read_text(encoding="utf-8"))["items"][0]
        self.assertEqual(item["author_id"], "42")
        self.assertEqual(item["text"], "text")
