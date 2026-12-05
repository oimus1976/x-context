"""Issue #80: synthetic tests for opt-in same-author thread collection (v2).

No network, no credentials, and no real Post IDs. The stage-2 command is
covered by tests/test_bookmark_threads.py and must keep writing only v1.
"""

import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from x_context import bookmark_enrichment, bookmark_threads_v2, cli, x_api

STAMP = "2026-10-01T00:00:00Z"
NOW = "2026-11-08T00:00:01Z"
BEARER = "FICTIONAL-BEARER-NEVER-USE"
AUTHOR = "7"
USERNAME = "syn_author"


def json_reply(status: int, payload: object, *, headers: dict[str, str] | None = None) -> x_api.HttpResponse:
    return x_api.HttpResponse(
        status=status,
        headers={} if headers is None else headers,
        body=json.dumps(payload).encode("utf-8"),
    )


class FakeThreadTransport:
    def __init__(self, responses: list[x_api.HttpResponse]) -> None:
        self.responses = list(responses)
        self.requests: list[x_api.HttpRequest] = []

    def __call__(self, request: x_api.HttpRequest) -> x_api.HttpResponse:
        idx = len(self.requests)
        self.requests.append(request)
        if idx >= len(self.responses):
            raise AssertionError(f"unexpected X request #{idx + 1}: {request.url}")
        return self.responses[idx]


def zulu(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def post(pid: str, text: str, created: str, parent: str | None = None, *,
         conv: str = "100", author: str = AUTHOR) -> dict:
    body = {
        "id": pid, "text": text, "author_id": author, "conversation_id": conv, "created_at": created,
    }
    if parent is not None:
        body["referenced_posts"] = [{"type": "replied_to", "id": parent}]
    return body


def lookup(body: dict, includes: list | None = None, users: list | None = None) -> x_api.HttpResponse:
    return json_reply(200, {
        "data": body,
        "includes": {
            "users": [{"id": AUTHOR, "username": USERNAME}] if users is None else users,
            "posts": [] if includes is None else includes,
        },
    })


def search(posts: list, *, token: str | None = None, includes: list | None = None) -> x_api.HttpResponse:
    meta: dict[str, object] = {"result_count": len(posts)}
    if token is not None:
        meta["next_token"] = token
    return json_reply(200, {
        "data": posts,
        "includes": {"users": [{"id": AUTHOR, "username": USERNAME}], "posts": [] if includes is None else includes},
        "meta": meta,
    })


def forbidden() -> x_api.HttpResponse:
    return json_reply(403, {"status": 403, "type": "about:blank", "title": "Forbidden"})


def rate_limited() -> x_api.HttpResponse:
    return json_reply(429, {"type": "https://api.x.com/2/problems/rate-limit-exceeded", "status": 429})


def missing() -> x_api.HttpResponse:
    return json_reply(404, {"type": "https://api.x.com/2/problems/resource-not-found", "status": 404})


class BookmarkThreadV2Tests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "x-context" / "data"
        self.data.mkdir(parents=True)
        self.env = {"LOCALAPPDATA": str(self.root), "X_CONTEXT_BEARER_TOKEN": BEARER}
        self.main_store = self.data / "bookmarks-v1.json"
        self.enrichment_store = self.data / "bookmark-enrichment-v1.json"
        self.v1_store = self.data / "bookmark-threads-v1.json"
        self.v2_store = self.data / "bookmark-threads-v2.json"
        self.main_store.write_text(json.dumps({
            "store_schema_version": "1",
            "source": "x",
            "collection": "bookmarks",
            "subject": {"id": "42", "username": "owner_user"},
            "created_at": STAMP,
            "updated_at": STAMP,
            "items": [
                {"id": "103", "text": "synthetic bookmark", "first_seen_at": STAMP, "last_seen_at": STAMP},
                {"id": "102", "text": "synthetic bookmark two", "first_seen_at": STAMP, "last_seen_at": STAMP},
                {"id": "101", "text": "synthetic bookmark three", "first_seen_at": STAMP, "last_seen_at": STAMP},
                {"id": "200", "text": "synthetic quote bookmark", "first_seen_at": STAMP, "last_seen_at": STAMP},
            ],
        }), encoding="utf-8")

    def run_cli(self, args: list[str], *, transport=None, env: dict | None = None, now: str = NOW):
        out, err = io.StringIO(), io.StringIO()
        with patch("x_context.bookmark_threads_v2.utcnow", return_value=now):
            rc = cli.main(args, environ=self.env if env is None else env, transport=transport, stdout=out, stderr=err)
        return rc, out.getvalue(), err.getvalue()

    def chain(self) -> list[dict]:
        return [
            post("100", "root", "2026-10-01T00:00:00Z"),
            post("101", "second", "2026-10-01T00:01:00Z", "100"),
            post("102", "third", "2026-10-01T00:02:00Z", "101"),
            post("103", "bookmarked", "2026-10-01T00:03:00Z", "102"),
        ]

    def walk_replies(self) -> list[x_api.HttpResponse]:
        posts = {item["id"]: item for item in self.chain()}
        # Walk starts at the bookmark and climbs to the root.
        return [lookup(posts[pid]) for pid in ("103", "102", "101", "100")]

    def test_scope_decision_boundaries_use_only_local_time(self) -> None:
        now = datetime(2026, 11, 8, 0, 0, 1, tzinfo=timezone.utc)
        recent = zulu(now - timedelta(days=6, hours=23, minutes=59))
        older = zulu(now - timedelta(days=7, minutes=1))
        stamp = zulu(now)
        self.assertEqual(bookmark_threads_v2.decide_search_scope(recent, stamp, full_archive_enabled=False), "recent")
        self.assertEqual(bookmark_threads_v2.decide_search_scope(older, stamp, full_archive_enabled=False), "none")
        self.assertEqual(bookmark_threads_v2.decide_search_scope(older, stamp, full_archive_enabled=True), "all")
        self.assertEqual(bookmark_threads_v2.decide_search_scope(None, stamp, full_archive_enabled=False), "none")
        self.assertEqual(bookmark_threads_v2.decide_search_scope(None, stamp, full_archive_enabled=True), "all")

    def test_walkup_restores_root_without_search(self) -> None:
        before = self.main_store.read_bytes()
        transport = FakeThreadTransport(self.walk_replies())
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual([urlsplit(req.url).path for req in transport.requests],
                         ["/2/tweets/103", "/2/tweets/102", "/2/tweets/101", "/2/tweets/100"])
        self.assertNotIn("search", transport.requests[0].url)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        thread = saved["threads"]["100:7"]
        self.assertEqual(thread["ordered_post_ids"], ["100", "101", "102", "103"])
        self.assertEqual(thread["completeness"], "walkup_only")
        self.assertEqual(thread["completeness_flags"], ["walkup_only"])
        self.assertEqual(saved["posts"]["102"]["sources"], ["post_lookup"])
        self.assertEqual(saved["anchors"]["103"][0]["target_post_id"], "103")
        self.assertFalse(self.v1_store.exists())
        self.assertEqual(self.main_store.read_bytes(), before)
        self.assertNotIn(BEARER, self.v2_store.read_text(encoding="utf-8") + out + err)
        rc2, md, err2 = self.run_cli(["context", "--include-saved-details", "--post-id", "103"])
        self.assertEqual((rc2, err2), (0, ""))
        self.assertIn("### Same-author thread (bookmarked_post)", md)
        self.assertIn("#### [-3] 100", md)
        self.assertIn("#### [-1] 102", md)
        self.assertIn("#### [bookmarked] 103", md)
        self.assertIn("Completeness flags: walkup_only", md)
        self.assertNotIn("### Collected same-author X thread", md)

    def test_walkup_budget_stops_and_records_partial(self) -> None:
        transport = FakeThreadTransport(self.walk_replies()[:2])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "1"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(transport.requests), 2)
        thread = json.loads(self.v2_store.read_text(encoding="utf-8"))["threads"]["100:7"]
        self.assertEqual(thread["ordered_post_ids"], ["102", "103"])
        self.assertIn("partial_walkup_budget", thread["completeness_flags"])
        self.assertEqual(thread["completeness"], "partial_walkup_budget")
        self.assertEqual(thread["missing_parent_id"], "101")
        self.assertNotIn("partial_missing_parent", thread["completeness_flags"])

    def test_missing_parent_stops_the_walk(self) -> None:
        transport = FakeThreadTransport([self.walk_replies()[0], missing()])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(transport.requests), 2)
        thread = json.loads(self.v2_store.read_text(encoding="utf-8"))["threads"]["100:7"]
        self.assertEqual(thread["ordered_post_ids"], ["103"])
        self.assertEqual(thread["completeness"], "partial_missing_parent")
        self.assertIn("walkup_only", thread["completeness_flags"])
        self.assertEqual(thread["missing_parent_id"], "102")

    def test_includes_resolve_ancestors_without_extra_lookups(self) -> None:
        posts = {item["id"]: item for item in self.chain()}
        transport = FakeThreadTransport([
            lookup(posts["103"], includes=[posts["102"], posts["101"]]),
            lookup(posts["100"]),
        ])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual([urlsplit(req.url).path for req in transport.requests],
                         ["/2/tweets/103", "/2/tweets/100"])
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["threads"]["100:7"]["ordered_post_ids"], ["100", "101", "102", "103"])
        self.assertEqual(saved["posts"]["102"]["sources"], ["post_lookup_includes"])
        self.assertEqual(saved["posts"]["100"]["sources"], ["post_lookup"])

    def test_auto_uses_saved_created_at_and_does_not_call_both_searches(self) -> None:
        first = FakeThreadTransport(self.walk_replies())
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "none"],
            transport=first,
        )
        self.assertEqual(rc, 0, err)
        # One day after the root: auto may use recent search, and must not call full-archive.
        recent_now = "2026-10-02T00:00:00Z"
        recent = FakeThreadTransport([
            lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z", "102")),
            search([]),
        ])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "auto"],
            transport=recent, now=recent_now,
        )
        self.assertEqual(rc, 0, err)
        paths = [urlsplit(req.url).path for req in recent.requests]
        self.assertIn("/2/tweets/search/recent", paths)
        self.assertNotIn("/2/tweets/search/all", paths)
        self.assertEqual(json.loads(out)["seeds"][0]["search_scope_used"], "recent")
        # Ten days after the root, with no full-archive opt-in: no search at all.
        quiet = FakeThreadTransport([lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z", "102"))])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "auto"],
            transport=quiet, now="2026-10-11T00:00:00Z",
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual([urlsplit(req.url).path for req in quiet.requests], ["/2/tweets/103"])
        self.assertEqual(json.loads(out)["seeds"][0]["search_scope_used"], "none")
        # The same age with the non-secret opt-in calls full-archive once and not recent.
        env = dict(self.env)
        env["X_CONTEXT_FULL_ARCHIVE_SEARCH"] = "1"
        archive = FakeThreadTransport([
            lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z", "102")),
            search([]),
        ])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "auto"],
            transport=archive, now="2026-10-11T00:00:00Z", env=env,
        )
        self.assertEqual(rc, 0, err)
        paths = [urlsplit(req.url).path for req in archive.requests]
        self.assertEqual(paths, ["/2/tweets/103", "/2/tweets/search/all"])
        self.assertEqual(json.loads(out)["seeds"][0]["search_scope_used"], "all")

    def test_recent_window_note_for_an_old_root(self) -> None:
        # Bookmark 103's lookup returns 103, whose conversation root is older than 7 days.
        body = post("103", "bookmarked", "2026-10-28T00:00:00Z", "100", conv="100")
        root = post("100", "old root", "2026-10-01T00:00:00Z")
        transport = FakeThreadTransport([
            lookup(body, includes=[root]),
            search([post("104", "inside window", "2026-10-28T01:00:00Z", "103")]),
        ])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "recent", "--max-walkup-requests", "0"],
            transport=transport, now="2026-10-29T00:00:00Z",
        )
        self.assertEqual(rc, 0, err)
        query = parse_qs(urlsplit(transport.requests[1].url).query)
        self.assertEqual(urlsplit(transport.requests[1].url).path, "/2/tweets/search/recent")
        self.assertNotIn("start_time", query)
        self.assertEqual(query["sort_order"], ["recency"])
        thread = json.loads(self.v2_store.read_text(encoding="utf-8"))["threads"]["100:7"]
        self.assertIn("partial_search_window", thread["completeness_flags"])
        _rc, md, err2 = self.run_cli(["context", "--include-saved-details", "--post-id", "103"])
        self.assertEqual(err2, "")
        self.assertIn("limited to the recent 7-day search window", md)

    def test_full_archive_refusal_saves_walkup_and_does_not_retry(self) -> None:
        before = self.main_store.read_bytes()
        transport = FakeThreadTransport([*self.walk_replies(), forbidden()])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-walkup-requests", "3"],
            transport=transport,
        )
        self.assertEqual(rc, 3, err)
        self.assertEqual(out, "")
        diag = json.loads(err)
        self.assertEqual(diag["error_category"], "authorization_failed")
        self.assertTrue(diag["persistence_succeeded"])
        paths = [urlsplit(req.url).path for req in transport.requests]
        self.assertEqual(paths[-1], "/2/tweets/search/all")
        self.assertNotIn("/2/tweets/search/recent", paths)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["threads"]["100:7"]["ordered_post_ids"], ["100", "101", "102", "103"])
        self.assertEqual(saved["threads"]["100:7"]["last_collection"]["search_state"], "unavailable_entitlement")
        self.assertIn("walkup_only", saved["threads"]["100:7"]["completeness_flags"])
        self.assertEqual(self.main_store.read_bytes(), before)
        self.assertNotIn(BEARER, err)

    def test_usage_block_also_saves_walkup_without_another_endpoint(self) -> None:
        transport = FakeThreadTransport([
            lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z")),
            json_reply(429, {"type": "https://api.x.com/2/problems/usage-capped", "status": 429}),
        ])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-walkup-requests", "0"],
            transport=transport,
        )
        self.assertEqual(rc, 3, err)
        self.assertEqual(json.loads(err)["error_category"], "usage_blocked")
        self.assertEqual([urlsplit(req.url).path for req in transport.requests],
                         ["/2/tweets/103", "/2/tweets/search/all"])
        self.assertTrue(self.v2_store.exists())

    def test_search_pages_stop_at_budget_and_space_full_archive_calls(self) -> None:
        clock = {"t": 0.0}
        sleeps: list[float] = []

        def monotonic() -> float:
            return clock["t"]

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock["t"] += seconds

        root = post("103", "bookmarked root", "2026-10-01T00:00:00Z", conv="103")
        transport = FakeThreadTransport([
            lookup(root),
            search([post("104", "page1", "2026-10-01T00:01:00Z", "103", conv="103")], token="SYN-NEXT-1"),
            search([post("105", "page2", "2026-10-01T00:02:00Z", "104", conv="103")], token="SYN-NEXT-2"),
        ])
        with patch("x_context.bookmark_threads_v2._default_monotonic", monotonic), \
             patch("x_context.bookmark_threads_v2._default_sleep", sleep):
            rc, out, err = self.run_cli(
                ["thread", "capture", "--post-id", "103", "--confirm-network-request",
                 "--search-scope", "all", "--max-search-pages", "2", "--max-walkup-requests", "0"],
                transport=transport,
            )
        self.assertEqual(rc, 0, err)
        self.assertEqual(sleeps, [bookmark_threads_v2.SEARCH_ALL_MIN_INTERVAL_SECONDS])
        self.assertGreaterEqual(clock["t"], 1.1)
        queries = [parse_qs(urlsplit(req.url).query) for req in transport.requests[1:]]
        self.assertEqual(queries[1].get("next_token"), ["SYN-NEXT-1"])
        self.assertNotIn("SYN-NEXT-1", out + err)
        thread = json.loads(self.v2_store.read_text(encoding="utf-8"))["threads"]["103:7"]
        self.assertEqual(thread["last_collection"]["search_pages"], 2)
        self.assertTrue(thread["last_collection"]["search_truncated"])
        self.assertIn("partial_truncated", thread["completeness_flags"])
        self.assertEqual(thread["ordered_post_ids"], ["103", "104", "105"])

    def test_rate_limit_does_not_retry_or_replace_a_saved_thread(self) -> None:
        first = FakeThreadTransport(self.walk_replies())
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "none"],
            transport=first,
        )
        self.assertEqual(rc, 0, err)
        before = self.v2_store.read_bytes()
        transport = FakeThreadTransport([
            lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z", "102")),
            search([post("104", "page1", "2026-10-01T00:04:00Z", "103")], token="SYN-NEXT-1"),
            rate_limited(),
        ])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-search-pages", "2", "--max-walkup-requests", "0"],
            transport=transport,
        )
        self.assertEqual(rc, 3, err)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(err)["error_category"], "rate_limited")
        self.assertFalse(json.loads(err)["persistence_succeeded"])
        self.assertEqual(len(transport.requests), 3)
        self.assertEqual(self.v2_store.read_bytes(), before)

    def test_other_authors_are_not_part_of_the_self_thread(self) -> None:
        root = post("103", "bookmarked root", "2026-10-01T00:00:00Z", conv="103")
        own_reply = post("104", "own continuation", "2026-10-01T00:01:00Z", "103", conv="103")
        reply_to_bob = post("105", "aside to someone else", "2026-10-01T00:02:00Z", "888", conv="103")
        bob = post("888", "bob's post", "2026-10-01T00:01:30Z", conv="103", author="8")
        transport = FakeThreadTransport([
            lookup(root, users=[{"id": AUTHOR, "username": USERNAME}, {"id": "8", "username": "syn_other"}]),
            search([own_reply, reply_to_bob], includes=[bob]),
        ])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-walkup-requests", "0"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["threads"]["103:7"]["ordered_post_ids"], ["103", "104"])
        self.assertNotIn("888", saved["posts"])
        self.assertNotIn("105", saved["threads"]["103:7"]["ordered_post_ids"])
        self.assertGreater(saved["threads"]["103:7"]["excluded_unlinked_count"], 0)
        _rc, md, _err = self.run_cli(["context", "--include-saved-details", "--post-id", "103"])
        chain, _sep, external = md.partition("#### External references")
        self.assertNotIn("bob's post", chain)
        self.assertNotIn("aside to someone else", chain)

    def test_same_observation_merges_without_dropping_or_duplicating(self) -> None:
        transport = FakeThreadTransport(self.walk_replies())
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "none"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        first = json.loads(self.v2_store.read_text(encoding="utf-8"))
        # Replay the same bodies. Stored parents are not fetched again.
        again = FakeThreadTransport([lookup(post("103", "bookmarked", "2026-10-01T00:03:00Z", "102"))])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "none"],
            transport=again,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(again.requests), 1)
        second = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(second["threads"]["100:7"]["ordered_post_ids"], first["threads"]["100:7"]["ordered_post_ids"])
        self.assertEqual({pid: post["text"] for pid, post in second["posts"].items()},
                         {pid: post["text"] for pid, post in first["posts"].items()})
        self.assertEqual(second["posts"]["100"]["first_observed_at"], first["posts"]["100"]["first_observed_at"])
        self.assertEqual(len(second["posts"]), len(first["posts"]))

    def test_absent_search_hit_is_kept_and_marked_not_returned(self) -> None:
        root = post("103", "bookmarked root", "2026-10-01T00:00:00Z", conv="103")
        kept = post("104", "stays", "2026-10-01T00:01:00Z", "103", conv="103")
        dropped = post("105", "missing on refresh", "2026-10-01T00:02:00Z", "103", conv="103")
        first = FakeThreadTransport([lookup(root), search([kept, dropped])])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-walkup-requests", "0"],
            transport=first,
        )
        self.assertEqual(rc, 0, err)
        second = FakeThreadTransport([lookup(root), search([kept])])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "all", "--max-walkup-requests", "0"],
            transport=second,
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["posts"]["105"]["latest_observation"], "not_returned")
        self.assertEqual(saved["posts"]["105"]["text"], "missing on refresh")
        self.assertIn("105", saved["threads"]["103:7"]["ordered_post_ids"])
        self.assertEqual(saved["posts"]["104"]["latest_observation"], "returned")

    def test_contradictory_parent_link_does_not_change_the_file(self) -> None:
        first = FakeThreadTransport(self.walk_replies())
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "none"],
            transport=first,
        )
        self.assertEqual(rc, 0, err)
        before = self.v2_store.read_bytes()
        changed = post("103", "bookmarked", "2026-10-01T00:03:00Z", "999")
        transport = FakeThreadTransport([lookup(changed)])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=transport,
        )
        self.assertEqual(rc, 2, err)
        self.assertEqual(json.loads(err)["error_category"], "storage_error")
        self.assertEqual(self.v2_store.read_bytes(), before)

    def test_two_bookmarks_share_posts_and_keep_two_anchors(self) -> None:
        posts = {item["id"]: item for item in self.chain()}
        first = FakeThreadTransport([lookup(posts[pid]) for pid in ("101", "100")])
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "101", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=first,
        )
        self.assertEqual(rc, 0, err)
        second = FakeThreadTransport(self.walk_replies())
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=second,
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(sorted(saved["anchors"]), ["101", "103"])
        self.assertEqual(saved["threads"]["100:7"]["ordered_post_ids"], ["100", "101", "102", "103"])
        self.assertEqual(len(saved["posts"]), 4)
        rc, md, err = self.run_cli(["context", "--include-saved-details", "--max-items", "10"])
        self.assertEqual(rc, 0, err)
        self.assertIn("Shared thread: see thread 100:7 above", md)
        self.assertEqual(md.count("> root"), 1)

    def test_v1_is_migrated_and_left_unchanged(self) -> None:
        posts = {item["id"]: item for item in self.chain()}
        v1_transport = FakeThreadTransport([
            lookup(posts["103"]),
            search([posts["102"], posts["101"], posts["100"]]),
        ])
        out, err = io.StringIO(), io.StringIO()
        rc = cli.main(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request"],
            environ=self.env, transport=v1_transport, stdout=out, stderr=err,
        )
        self.assertEqual(rc, 0, err.getvalue())
        v1_bytes = self.v1_store.read_bytes()
        transport = FakeThreadTransport([lookup(posts["103"])])
        rc, _out, err_text = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err_text)
        self.assertEqual(self.v1_store.read_bytes(), v1_bytes)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["migrated_v1_sha256"], hashlib.sha256(v1_bytes).hexdigest())
        self.assertIn("migrated_v1", saved["posts"]["103"]["sources"])
        # A later valid edit of v1 blocks the next v2 save and does not touch v2.
        v1 = json.loads(v1_bytes.decode("utf-8"))
        v1["items"]["103"]["retrieved_at"] = "2026-10-02T00:00:00Z"
        self.v1_store.write_text(json.dumps(v1), encoding="utf-8")
        before = self.v2_store.read_bytes()
        blocked = FakeThreadTransport([lookup(posts["103"])])
        rc, _out, err_text = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=blocked,
        )
        self.assertEqual(rc, 2, err_text)
        self.assertEqual(json.loads(err_text)["error_category"], "storage_error")
        self.assertEqual(self.v2_store.read_bytes(), before)

    def test_seed_both_collects_the_quote_and_the_bookmark(self) -> None:
        record = bookmark_enrichment.capture({
            "id": "200",
            "text": "synthetic quote bookmark",
            "referenced_posts": [{"id": "300", "type": "quoted"}],
        }, {"posts": [{"id": "300", "text": "quoted root"}]})
        record["observed_at"] = STAMP
        self.enrichment_store.write_text(json.dumps({
            "schema_version": "1", "subject_id": "42", "items": {"200": record},
        }), encoding="utf-8")
        bookmark = post("200", "bookmark in its thread", "2026-10-01T00:02:00Z", "201", conv="201")
        parent = post("201", "bookmark root", "2026-10-01T00:01:00Z", conv="201")
        quoted = post("300", "quoted root", "2026-10-02T00:00:00Z", conv="300")
        transport = FakeThreadTransport([
            lookup(bookmark), lookup(parent), lookup(quoted),
        ])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "200", "--confirm-network-request",
             "--seed", "both", "--search-scope", "none", "--max-walkup-requests", "3"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(transport.requests), 3)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        roles = [row["seed_role"] for row in saved["anchors"]["200"]]
        self.assertEqual(roles, ["bookmarked_post", "quoted_post"])
        self.assertIn("201:7", saved["threads"])
        self.assertIn("300:7", saved["threads"])
        self.assertEqual(len(json.loads(out)["seeds"]), 2)

    def test_plan_is_local_and_confirmation_is_required_to_collect(self) -> None:
        loud = FakeThreadTransport([])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--plan", "--search-scope", "all"],
            transport=loud,
        )
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(loud.requests, [])
        plan = json.loads(out)
        self.assertEqual(plan["search_scope"], "all")
        self.assertEqual(plan["provider_requests_attempted"], 0)
        self.assertEqual(plan["max_requests"], 5)
        self.assertEqual(plan["worst_post_resources"], 72)
        self.assertEqual(plan["worst_user_resources"], 24)
        self.assertEqual(plan["worst_usd"], "0.600")
        self.assertNotIn(BEARER, out)
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--plan", "--search-scope", "auto"],
            transport=FakeThreadTransport([]),
        )
        self.assertEqual(rc, 0, err)
        quiet = json.loads(out)
        self.assertEqual(quiet["search_scope"], "none")
        self.assertEqual(quiet["max_requests"], 4)
        self.assertEqual(quiet["worst_usd"], "0.100")
        refused = FakeThreadTransport([])
        rc, out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--search-scope", "recent"],
            transport=refused,
        )
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(err)["error_category"], "invalid_input")
        self.assertEqual(refused.requests, [])
        self.assertFalse(self.v2_store.exists())

    def test_auto_capture_uses_the_same_v1_timestamp_as_plan(self) -> None:
        body = post("103", "bookmarked root", "2026-11-07T00:00:00Z", conv="103")
        out, err = io.StringIO(), io.StringIO()
        rc = cli.main(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request"],
            environ=self.env, transport=FakeThreadTransport([lookup(body), search([])]),
            stdout=out, stderr=err,
        )
        self.assertEqual(rc, 0, err.getvalue())
        self.assertFalse(self.v2_store.exists())
        rc, plan_out, plan_err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--plan", "--search-scope", "auto"],
            transport=FakeThreadTransport([]),
        )
        self.assertEqual((rc, plan_err), (0, ""))
        self.assertEqual(json.loads(plan_out)["search_scope"], "recent")
        transport = FakeThreadTransport([lookup(body), search([])])
        rc, out_text, err_text = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request", "--search-scope", "auto"],
            transport=transport,
        )
        self.assertEqual(rc, 0, err_text)
        self.assertEqual(
            [urlsplit(req.url).path for req in transport.requests],
            ["/2/tweets/103", "/2/tweets/search/recent"],
        )
        self.assertEqual(json.loads(out_text)["seeds"][0]["search_scope_used"], "recent")

    def test_later_lookup_fills_missing_author_and_conversation(self) -> None:
        bare = json_reply(200, {
            "data": {"id": "103", "text": "identity later", "created_at": STAMP},
            "includes": {"users": [], "posts": []},
        })
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=FakeThreadTransport([bare]),
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertIsNone(saved["posts"]["103"]["author_id"])
        self.assertIsNone(saved["posts"]["103"]["conversation_id"])
        complete = lookup(post("103", "identity later", STAMP, conv="103"))
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=FakeThreadTransport([complete]),
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["posts"]["103"]["author_id"], AUTHOR)
        self.assertEqual(saved["posts"]["103"]["conversation_id"], "103")
        self.assertIn("103", saved["threads"]["103:7"]["ordered_post_ids"])

    def test_one_post_can_be_both_a_reply_parent_and_a_quote(self) -> None:
        other = post("888", "other author", "2026-10-01T00:02:00Z", conv="888", author="8")
        users = [{"id": AUTHOR, "username": USERNAME}, {"id": "8", "username": "syn_other"}]
        reply = post("103", "replies outward", "2026-10-01T00:03:00Z", "888", conv="103")
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "1"],
            transport=FakeThreadTransport([lookup(reply, includes=[other], users=users)]),
        )
        self.assertEqual(rc, 0, err)
        quoting = post("102", "quotes the other", "2026-10-02T00:00:00Z", conv="102")
        quoting["referenced_posts"] = [{"type": "quoted", "id": "888"}]
        rc, _out, err = self.run_cli(
            ["thread", "capture", "--post-id", "102", "--confirm-network-request",
             "--search-scope", "none", "--max-walkup-requests", "0"],
            transport=FakeThreadTransport([lookup(quoting, includes=[other], users=users)]),
        )
        self.assertEqual(rc, 0, err)
        saved = json.loads(self.v2_store.read_text(encoding="utf-8"))
        self.assertEqual(saved["referenced_posts"]["888:replied_to"]["relation"], "replied_to")
        self.assertEqual(saved["referenced_posts"]["888:quoted"]["relation"], "quoted")
        self.assertIn("103", saved["referenced_posts"]["888:replied_to"]["from_post_ids"])
        self.assertIn("102", saved["referenced_posts"]["888:quoted"]["from_post_ids"])

    def test_stage2_command_still_writes_only_v1(self) -> None:
        body = post("103", "bookmarked root", "2026-10-01T00:00:00Z", conv="103")
        transport = FakeThreadTransport([lookup(body), search([])])
        out, err = io.StringIO(), io.StringIO()
        rc = cli.main(
            ["thread", "capture", "--post-id", "103", "--confirm-network-request"],
            environ=self.env, transport=transport, stdout=out, stderr=err,
        )
        self.assertEqual(rc, 0, err.getvalue())
        self.assertTrue(self.v1_store.exists())
        self.assertFalse(self.v2_store.exists())
        self.assertNotIn("schema_version\": \"2", out.getvalue())
