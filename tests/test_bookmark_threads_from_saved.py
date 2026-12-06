"""Issue #80 --from-saved. Fake transport only."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlsplit

from unittest.mock import patch

from x_context import bookmark_enrichment, bookmark_threads_v2, cli, x_api

STAMP = "2026-10-01T00:00:00Z"
NOW = "2026-11-08T00:00:00Z"
BEARER = "FICTIONAL-BEARER-NEVER-USE"


def reply(status, payload):
    return x_api.HttpResponse(status, {}, json.dumps(payload).encode())


class Transport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        if len(self.requests) > len(self.responses):
            raise AssertionError(request.url)
        return self.responses[len(self.requests) - 1]


def lookup(post_id):
    return reply(200, {
        "data": {
            "id": post_id, "text": "synthetic", "author_id": "7",
            "conversation_id": post_id, "created_at": STAMP,
        },
        "includes": {"users": [{"id": "7", "username": "syn_author"}], "posts": []},
    })


class FromSavedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        data = self.root / "x-context" / "data"
        data.mkdir(parents=True)
        self.env = {"LOCALAPPDATA": str(self.root), "X_CONTEXT_BEARER_TOKEN": BEARER}
        items = [
            {"id": str(300 + i), "text": "saved", "first_seen_at": STAMP, "last_seen_at": STAMP}
            for i in range(5)
        ]
        (data / "bookmarks-v1.json").write_text(json.dumps({
            "store_schema_version": "1", "source": "x", "collection": "bookmarks",
            "subject": {"id": "42", "username": "owner_user"},
            "created_at": STAMP, "updated_at": STAMP, "items": items,
        }), encoding="utf-8")

    def run_batch(self, args, responses):
        out, err = io.StringIO(), io.StringIO()
        transport = Transport(responses)
        with patch("x_context.bookmark_threads_v2.utcnow", return_value=NOW):
            code = cli.main(args, environ=self.env, transport=transport, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue(), transport

    def test_request_cap_leaves_the_rest_not_attempted(self):
        code, out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--confirm-network-request",
             "--search-scope", "none", "--max-bookmarks", "5", "--max-requests", "7"],
            [lookup("300")],
        )
        self.assertEqual(code, 0, err)
        self.assertEqual([urlsplit(req.url).path for req in transport.requests], ["/2/tweets/300"])
        summary = json.loads(out)
        self.assertEqual(summary["saved"], 1)
        self.assertEqual(summary["not_attempted"], 4)
        self.assertEqual(json.loads(err)["provider_requests_attempted"], 1)
        self.assertNotIn(BEARER, out + err)

    def test_rate_limit_stops_without_retry(self):
        code, out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0",
             "--max-bookmarks", "3", "--max-requests", "10"],
            [lookup("300"), reply(429, {"status": 429, "type": "https://api.x.com/2/problems/rate-limit-exceeded"})],
        )
        self.assertEqual(code, 3, err)
        self.assertEqual(out, "")
        diag = json.loads(err)
        self.assertEqual(diag["error_category"], "rate_limited")
        self.assertEqual(diag["saved"], 1)
        self.assertEqual(diag["not_attempted"], 1)
        self.assertEqual(len(transport.requests), 2)
        saved = json.loads((self.root / "x-context" / "data" / "bookmark-threads-v2.json").read_text())
        self.assertIn("300", saved["anchors"])
        self.assertNotIn("301", saved["anchors"])

    def test_plan_makes_no_request(self):
        code, out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--plan", "--search-scope", "none",
             "--max-walkup-requests", "0", "--max-bookmarks", "2", "--max-requests", "20"],
            [],
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(transport.requests, [])
        lines = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([line["bookmark_post_id"] for line in lines], ["300", "301"])
        self.assertEqual(lines[0]["max_requests"], 1)
        self.assertEqual(json.loads(err)["provider_requests_attempted"], 0)
        self.assertFalse((self.root / "x-context" / "data" / "bookmark-threads-v2.json").exists())

    def test_missing_confirm_and_post_id_are_rejected(self):
        code, _out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--search-scope", "none"], [])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error_category"], "invalid_input")
        self.assertEqual(transport.requests, [])
        code, _out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--post-id", "300", "--plan"], [])
        self.assertEqual(code, 2)
        self.assertEqual(transport.requests, [])
        code, _out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--only-missing", "--refresh-partial", "--plan"], [])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error_category"], "invalid_input")
        self.assertEqual(transport.requests, [])

    def test_seed_both_keeps_the_scope_reserved_for_the_cap(self):
        record = bookmark_enrichment.capture({
            "id": "300",
            "text": "synthetic quote bookmark",
            "referenced_posts": [{"id": "400", "type": "quoted"}],
        }, {"posts": [{"id": "400", "text": "quoted"}]})
        record["observed_at"] = STAMP
        data = self.root / "x-context" / "data"
        (data / "bookmark-enrichment-v1.json").write_text(json.dumps({
            "schema_version": "1", "subject_id": "42", "items": {"300": record},
        }), encoding="utf-8")
        first = reply(200, {
            "data": {
                "id": "300", "text": "synthetic", "author_id": "7",
                "conversation_id": "400", "created_at": STAMP,
                "referenced_posts": [{"type": "quoted", "id": "400"}],
            },
            "includes": {
                "users": [{"id": "7", "username": "syn_author"}],
                "posts": [{
                    "id": "400", "text": "quoted", "author_id": "7",
                    "conversation_id": "400", "created_at": "2026-11-05T00:00:00Z",
                }],
            },
        })
        code, out, err, transport = self.run_batch(
            ["thread", "capture", "--from-saved", "--confirm-network-request",
             "--seed", "both", "--search-scope", "auto", "--max-walkup-requests", "0",
             "--max-bookmarks", "1", "--max-requests", "2"],
            [first, lookup("400")],
        )
        self.assertEqual(code, 0, err)
        paths = [urlsplit(req.url).path for req in transport.requests]
        self.assertEqual(paths, ["/2/tweets/300", "/2/tweets/400"])
        self.assertEqual(json.loads(out)["saved"], 1)
        self.assertNotIn("search", " ".join(paths))

    def test_full_archive_gap_spans_bookmarks(self):
        clock = {"t": 0.0}
        sleeps: list[float] = []

        def monotonic() -> float:
            return clock["t"]

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock["t"] += seconds

        def search_page():
            return reply(200, {
                "data": [],
                "includes": {"users": [], "posts": []},
                "meta": {"result_count": 0},
            })

        with patch("x_context.bookmark_threads_v2._default_monotonic", monotonic), \
                patch("x_context.bookmark_threads_v2._default_sleep", sleep):
            code, out, err, transport = self.run_batch(
                ["thread", "capture", "--from-saved", "--confirm-network-request",
                 "--search-scope", "all", "--max-walkup-requests", "0",
                 "--max-search-pages", "1", "--max-bookmarks", "2", "--max-requests", "10"],
                [lookup("300"), search_page(), lookup("301"), search_page()],
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["saved"], 2)
        paths = [urlsplit(req.url).path for req in transport.requests]
        self.assertEqual(paths, [
            "/2/tweets/300", "/2/tweets/search/all",
            "/2/tweets/301", "/2/tweets/search/all",
        ])
        self.assertEqual(sleeps, [bookmark_threads_v2.SEARCH_ALL_MIN_INTERVAL_SECONDS])
