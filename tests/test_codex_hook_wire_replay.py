"""Offline replay of documented Codex turn-hook JSON; not a registered command hook."""
import json
from pathlib import Path
import unittest

from x_context.codex_hooks import Reference, SyntheticState, prompt_submit, stop


class HookWireReplay(unittest.TestCase):
    def test_documented_payload_roundtrip_and_exact_scope(self):
        workspace = Path.cwd().resolve()
        state = SyntheticState()
        policy = {"workspace": workspace, "granted": True, "state": state}
        ids = frozenset({"22"})
        calls = []

        def consult(prompt, allowed_ids):
            calls.append(allowed_ids)
            if prompt == "架空の研修コードは？":
                return Reference("22", "研修コードは ALDER-5823 です。")
            return None

        base = {"cwd": str(workspace), "session_id": "fixture-session",
                "transcript_path": None, "model": "fixture-only"}
        citation = "https://x.com/i/web/status/22"

        def replay(event, handler, **options):
            parsed = json.loads(json.dumps(event, ensure_ascii=False).encode("utf-8"))
            return json.loads(json.dumps(handler(parsed, **options), ensure_ascii=False))

        def submit(prompt, turn="fixture-1", **overrides):
            return replay({**base, "turn_id": turn, "hook_event_name": "UserPromptSubmit",
                           "prompt": prompt, **overrides}, prompt_submit, **policy,
                          consult=consult, allowlisted_ids=ids)

        def finish(answer, turn="fixture-1", **overrides):
            return replay({**base, "turn_id": turn, "hook_event_name": "Stop",
                           "last_assistant_message": answer, "stop_hook_active": False,
                           **overrides}, stop, **policy,
                          supports_claim=lambda _, text: "ALDER-5823" in text)

        self.assertEqual({}, submit("架空の研修コードは？", session_id=None))
        self.assertEqual({}, submit("架空の研修コードは？", cwd=str(workspace.parent)))
        self.assertEqual([], calls)
        hook = submit("架空の研修コードは？")["hookSpecificOutput"]
        self.assertEqual("UserPromptSubmit", hook["hookEventName"])
        injected = json.loads(hook["additionalContext"].split("\n", 1)[1])
        self.assertEqual({"excerpt": "研修コードは ALDER-5823 です。", "url": citation}, injected)
        self.assertEqual({}, finish("ALDER-5823", session_id="other-session"))
        self.assertEqual({}, finish("ALDER-5823", cwd=str(workspace.parent)))
        self.assertEqual({}, finish("ALDER-5823", turn="other-turn"))
        self.assertEqual({}, finish(f"ALDER-5823。参照：{citation}。"))
        self.assertEqual({}, finish("ALDER-5823"))
        self.assertEqual({}, submit("関係のない質問", turn="fixture-2"))
        self.assertEqual({}, finish("ALDER-5823", turn="fixture-2"))
        next_hook = submit("架空の研修コードは？", turn="fixture-3")
        self.assertIn("hookSpecificOutput", next_hook)
        decision = finish("ALDER-5823", turn="fixture-3")
        self.assertEqual("block", decision["decision"])
        self.assertIn(citation, decision["reason"])
        self.assertEqual({}, submit(decision["reason"], turn="fixture-continuation"))
        self.assertEqual({}, finish("ALDER-5823", turn="fixture-3", stop_hook_active=True))
        self.assertEqual({}, finish("ALDER-5823", turn="fixture-3"))
        submit("架空の研修コードは？", turn="fixture-4")
        self.assertEqual({}, finish(f"ALDER-5823. See {citation}.", turn="fixture-4"))
        submit("架空の研修コードは？", turn="fixture-5")
        nested = f"https://example.invalid/?ref={citation}"
        self.assertEqual("block", finish(f"ALDER-5823 {nested}", turn="fixture-5")["decision"])
        self.assertEqual([ids] * 5, calls)
