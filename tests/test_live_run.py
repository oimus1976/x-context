"""live-run plan. Fake transport only. No live X call."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlsplit

from x_context import cli, x_api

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


class LiveRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        data = self.root / "x-context" / "data"
        data.mkdir(parents=True)
        self.output = self.root / "out"
        self.output.mkdir()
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

    def run_live(self, args, responses):
        out, err = io.StringIO(), io.StringIO()
        transport = Transport(responses)
        from unittest.mock import patch
        with patch("x_context.bookmark_threads_v2.utcnow", return_value=NOW):
            code = cli.main(args, environ=self.env, transport=transport, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue(), transport

    def test_plan_refuses_without_confirm_and_makes_no_request(self):
        code, out, err, transport = self.run_live(
            ["live-run", "--max-bookmarks", "5", "--max-requests", "7",
             "--output", str(self.output)],
            [],
        )
        self.assertEqual(code, 2)
        self.assertEqual(transport.requests, [])
        plan = json.loads(out)
        self.assertEqual(plan["started_ids"], ["300"])
        self.assertEqual(plan["bookmark_count"], 1)
        self.assertEqual(plan["not_attempted"], 4)
        self.assertEqual(plan["planned_requests"], 4)
        self.assertEqual(plan["worst_usd"], "0.100")
        self.assertEqual(plan["price_post_usd"], "0.005")
        self.assertEqual(plan["price_user_usd"], "0.010")
        self.assertEqual(plan["price_date"], "2026-11-27")
        self.assertEqual(plan["output_dir"], str(self.output))
        self.assertEqual(plan["provider_requests_attempted"], 0)
        self.assertFalse(plan["issue_80_closed_by_this_command"])
        self.assertEqual(json.loads(err)["error_category"], "confirm_required")
        self.assertFalse((self.root / "x-context" / "data" / "bookmark-threads-v2.json").exists())
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertNotIn(BEARER, out + err)

    def test_confirm_uses_fake_transport_then_exports(self):
        body = reply(200, {
            "data": {
                "id": "300", "text": "synthetic", "author_id": "7",
                "conversation_id": "300", "created_at": STAMP,
            },
            "includes": {"users": [{"id": "7", "username": "syn_author"}], "posts": []},
        })
        code, out, err, transport = self.run_live(
            ["live-run", "--max-bookmarks", "1", "--max-requests", "7",
             "--output", str(self.output), "--confirm-live-run"],
            [body],
        )
        self.assertEqual(code, 0, err)
        self.assertEqual([urlsplit(req.url).path for req in transport.requests], ["/2/tweets/300"])
        lines = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(lines[0]["diagnostic"], "plan")
        self.assertEqual(lines[-1]["operation"], "live_run")
        self.assertEqual(lines[-1]["exported"], 1)
        names = [path.name for path in self.output.iterdir()]
        self.assertTrue(any(name.startswith("kb-x-bookmark-300-") for name in names))
        self.assertNotIn(BEARER, out + err)
