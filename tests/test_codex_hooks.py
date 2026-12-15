import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from x_context.codex_hooks import Reference, SyntheticState, prompt_submit, stop


class CodexHooksTest(unittest.TestCase):
    def setUp(self):
        self.workspace = Path.cwd().resolve()
        self.policy = {"workspace": self.workspace, "granted": True, "state": SyntheticState()}
        self.provider = Mock(return_value=Reference("22", "The fictional workshop code is ALDER-5823."))
        self.supports = Mock(side_effect=lambda _ref, answer: "ALDER-5823" in answer)
        self.base = {"cwd": str(self.workspace), "session_id": "fake-s", "turn_id": "fake-t"}

    def submit(self, prompt="What is the fictional workshop code?", *, event=None, **kwargs):
        return prompt_submit(
            {**self.base, "hook_event_name": "UserPromptSubmit", "prompt": prompt, **(event or {})},
            **{**self.policy, "allowlisted_ids": frozenset({"22"}), "consult": self.provider, **kwargs},
        )

    def finish(self, answer="It is ALDER-5823.", *, event=None, **kwargs):
        return stop(
            {**self.base, "hook_event_name": "Stop", "last_assistant_message": answer,
             "stop_hook_active": False, **(event or {})},
            **{**self.policy, "supports_claim": self.supports, **kwargs},
        )

    def test_synthetic_end_to_end(self):
        self.assertIn("ALDER-5823", self.submit()["hookSpecificOutput"]["additionalContext"])
        self.assertEqual({}, self.submit())
        decision = self.finish()
        self.assertEqual("block", decision["decision"])
        for turn in ("fake-t", "fresh-t"):
            self.assertEqual({}, self.submit(decision["reason"], event={"turn_id": turn}))
            self.assertEqual({}, self.finish(event={"turn_id": turn, "stop_hook_active": True}))
        self.assertEqual({}, self.finish())
        self.provider.assert_called_once()

    def test_exact_citation(self):
        self.submit()
        self.assertEqual({}, self.finish("ALDER-5823. [source](https://x.com/i/web/status/22)"))
        self.supports.assert_not_called()

    def test_exact_citation_with_japanese_punctuation(self):
        for i, (left, right) in enumerate((
            ("\u53c2\u7167\uff1a", "\u3002"), ("\u300c", "\u300d"),
            ("\u300e", "\u300f"), ("\uff08", "\uff09"), (" ", "\u3001"),
        )):
            with self.subTest(left=left, right=right):
                event = {"turn_id": f"punct-{i}"}
                self.submit(event=event)
                self.assertEqual({}, self.finish(
                    f"ALDER-5823 {left}https://x.com/i/web/status/22{right}", event=event,
                ))
        self.supports.assert_not_called()

    def test_visible_citation_vs_html_comments_and_punctuation(self):
        url = "https://x.com/i/web/status/22"
        visible = (
            f"<!-- hidden https://example.invalid/ --> [source]({url})",
            f"<!-- hidden -->{url}",
            f"[source](<{url}>)",
            f"[source]({url} \"reference title\")",
            f"<{url}>",
            f"See {url}, then continue.",
            f"{url}<!-- note --> and then continue.",
            f"[source]({url} 'A normal title')",
            f"[source]({url} (A normal title))",
            *(f"See {url}{end}" for end in (".", ";", "!", ":")),
        )
        missing = (
            f"<!-- {url} -->",
            f"<!-- multiline\n{url}\n-->",
            f"<!-- unclosed\n{url}",
            f"prefix<!-- ignored -->{url}",
            f"https://example.invalid/<!-- ignored -->{url}",
            f"https://x.com/i/web/status/2<!-- ignored -->2",
            f"prefix{url}",
            f"ref={url}",
            f"https://example.invalid/?source={url},",
            f"https://example.invalid/?source=<{url}>",
            f"https://example.invalid/?source=({url})",
            f"https://example.invalid/?source=[{url}]",
            f'https://example.invalid/?source="{url}"',
            f"{url.replace('https:', 'http:')}",
            f"[source]({url},)",
            f"<{url}.>",
            f"{url}?",
            f"{url}#",
            f"{url}?changed=1!",
            f"{url}<!-- note -->?visible=1",
            f"{url}<!-- note -->#visible",
            f"{url}<!-- note -->3",
            f'[source](https://example.invalid/ "{url}")',
            f"[source](https://example.invalid/ '{url}')",
            f"[source](https://example.invalid/ ({url}))",
            f'[source](<https://example.invalid/x>\n"{url}")',
            f'[source](https://example.invalid/p(q(r)s) "tooltip {url}")',
            f'[source]({url}?modified=1 "{url}")',
            f'[source]({url}(modified) "Normal title")',
            f"![logo]({url})",
            f"[]({url})",
            f"{url}#changed;",
            f"{url}!changed",
        )
        for expectation, cases in (("present", visible), ("missing", missing)):
            for i, citation in enumerate(cases):
                with self.subTest(expectation=expectation, citation=citation):
                    event = {"turn_id": f"{expectation}-{i}"}
                    self.assertTrue(self.submit(event=event))
                    stop_result = self.finish(f"ALDER-5823. {citation}", event=event)
                    if expectation == "present":
                        self.assertEqual({}, stop_result)
                    else:
                        self.assertEqual("block", stop_result["decision"])
                    self.assertEqual({}, self.finish(event=event))

    def test_reference_definitions_are_not_visible_citations(self):
        url = "https://x.com/i/web/status/22"
        other = "https://example.invalid/"
        missing = (
            f'[info][source]\n\n[source]: {other} "{url}"',
            f"[source]: {other} '{url}'",
            f"[source]: {other} ({url})",
            f'[source]: <{other}>\n  "{url}"',
            f'[source]: <{other}>\n  "link <{url}>"',
            f'[source]:\n  <{other}>\n  "Title first line\n  {url}\n  last line"',
            f'> [source]: {other}\n> "{url}"',
            f"[source]: {url}",
            f"[source]:\n  <{url}>",
            f'[source]: {other} "hidden \\"quote\\" {url}"',
        )
        visible = (
            f'[source]: {other} "title"\n\nReference: {url}',
            f'[source]: {other} "{url}"\n\n[visible]({url})',
            f'[source]: {other}\n\nReference: {url}',
            f'[source]: {other} "title"\nReference: {url}',
        )
        for expected, cases in (("missing", missing), ("present", visible)):
            for i, citation in enumerate(cases):
                with self.subTest(expected=expected, citation=citation):
                    event = {"turn_id": f"ref-{expected}-{i}"}
                    self.assertTrue(self.submit(event=event))
                    result = self.finish(f"ALDER-5823.\n\n{citation}", event=event)
                    if expected == "missing":
                        self.assertEqual("block", result.get("decision"))
                    else:
                        self.assertEqual({}, result)

    def test_altered_citations_do_not_satisfy(self):
        for i, suffix in enumerate(("3", "/other", "?query=1", "#section")):
            event = {"turn_id": f"fake-{i}"}
            self.submit(event=event)
            self.assertEqual("block", self.finish(f"ALDER-5823 https://x.com/i/web/status/22{suffix}\u3002", event=event)["decision"])

    def test_no_citation_for_unrelated_answer(self):
        self.submit()
        self.assertEqual({}, self.finish("We found only the schedule."))
        self.supports.assert_called_once()

    def test_default_off_higher_gate_bad_scope_or_bad_event(self):
        for policy in ({"granted": False}, {"workspace": None}, {"workspace": self.workspace / "other"},
                       {"allowlisted_ids": frozenset({"1", "2", "3", "4", "5"})}):
            self.assertEqual({}, self.submit(**policy))
        self.assertEqual({}, self.submit(event={"hook_event_name": "Stop"}))
        self.assertEqual({}, self.submit(event={"turn_id": ""}))
        self.provider.assert_not_called()
        self.submit()
        self.assertEqual({}, self.finish(granted=False))
        self.supports.assert_not_called()

    def test_invalid_provider_result_is_not_retried(self):
        self.provider.return_value = Reference("23", "Unapproved fictional post.")
        self.assertEqual({}, self.submit())
        self.assertEqual({}, self.submit())
        self.assertEqual({}, self.finish())
        self.provider.assert_called_once()

    def test_concurrent_duplicates_are_atomic(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: bool(self.submit()), range(16)))
            self.assertEqual(1, sum(outcomes))
            outcomes = list(pool.map(lambda _: bool(self.finish()), range(16)))
            self.assertEqual(1, sum(outcomes))
        self.provider.assert_called_once()
        self.supports.assert_called_once()

    def test_provider_error_does_not_trigger_retry(self):
        self.provider.side_effect = ValueError("fictional provider error")
        self.assertEqual({}, self.submit())
        self.assertEqual({}, self.submit())
        self.assertEqual({}, self.finish())
        self.provider.assert_called_once()
