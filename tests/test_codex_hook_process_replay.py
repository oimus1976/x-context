"""Windows-compatible isolated replay across real command processes (fixture only)."""
from concurrent.futures import ThreadPoolExecutor
import json
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from x_context.codex_hooks import Reference, prompt_submit, stop


class FixtureState:
    """Only a local test double to model the command process boundary."""
    def __init__(self, db):
        self.db = db

    @staticmethod
    def key(key):
        return json.dumps([str(item) for item in key])

    def reserve(self, key):
        with closing(sqlite3.connect(self.db, timeout=5)) as c, c:
            return c.execute(
                "insert or ignore into state(key) values (?)", (self.key(key),)
            ).rowcount == 1

    def record(self, key, reference):
        with closing(sqlite3.connect(self.db, timeout=5)) as c, c:
            c.execute("update state set post=?, excerpt=? where key=?",
                      (reference.post_id, reference.excerpt, self.key(key)))

    def consume(self, key):
        with closing(sqlite3.connect(self.db, timeout=5)) as c, c:
            c.execute("begin immediate")
            row = c.execute("select post, excerpt from state where key=?",
                            (self.key(key),)).fetchone()
            if not row or row[0] is None:
                return None
            c.execute("update state set post=null, excerpt=null where key=?", (self.key(key),))
            return Reference(*row)


def consult(prompt, ids):
    if prompt == "What is the fictional code?" and ids == frozenset({"22"}):
        return Reference("22", "The fictional code is ALDER-5823.")
    return None


_HIDDEN_ONLY = "The fictional code is ALDER-5823. <!-- https://x.com/i/web/status/22 -->"


_HIDDEN_TITLE = 'The fictional code is ALDER-5823. [info](https://example.invalid/ "https://x.com/i/web/status/22")'


def supported(ref, answer):
    # Explicit finite fixture oracle, not a claim classifier.
    return ref.post_id == "22" and answer in ("The fictional code is ALDER-5823.", _HIDDEN_ONLY, _HIDDEN_TITLE)


def child(db, workspace):
    event = json.load(sys.stdin)
    kwargs = {"workspace": Path(workspace), "granted": True, "state": FixtureState(db)}
    if event["hook_event_name"] == "UserPromptSubmit":
        result = prompt_submit(event, **kwargs, allowlisted_ids=frozenset({"22"}), consult=consult)
    else:
        result = stop(event, **kwargs, supports_claim=supported)
    print(json.dumps(result))


class ProcessReplay(unittest.TestCase):
    def test_locked_state_across_distinct_command_processes(self):
        with TemporaryDirectory() as temporary:
            db = str(Path(temporary) / "fixture.sqlite3")
            workspace = Path.cwd().resolve()
            with closing(sqlite3.connect(db)) as c, c:
                c.execute("create table state(key text primary key, post text, excerpt text)")
            base = {"cwd": str(workspace), "session_id": "shared-fixture", "turn_id": "turn-1"}

            def run(event):
                return json.loads(subprocess.run(
                    [sys.executable, "-m", "test_codex_hook_process_replay", db, str(workspace)],
                    input=json.dumps(event), text=True, capture_output=True, check=True,
                    timeout=12,
                    env={"PYTHONPATH": str(Path(__file__).parent) + os.pathsep + str(workspace),
                         **{k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"}},
                ).stdout)

            def submit(**changes):
                return run({**base, "hook_event_name": "UserPromptSubmit",
                            "prompt": "What is the fictional code?", **changes})

            def finish(answer="The fictional code is ALDER-5823.", **changes):
                return run({**base, "hook_event_name": "Stop", "last_assistant_message": answer,
                            "stop_hook_active": False, **changes})

            self.assertEqual({}, submit(cwd=str(workspace.parent)))
            with ThreadPoolExecutor(max_workers=4) as executor:
                submissions = list(executor.map(lambda _: submit(), range(8)))
            self.assertEqual(1, sum(map(bool, submissions)))
            self.assertEqual({}, finish(session_id="other-session"))
            self.assertEqual({}, finish(turn_id="other-turn"))
            with ThreadPoolExecutor(max_workers=4) as executor:
                decisions = list(executor.map(lambda _: finish(answer=_HIDDEN_ONLY), range(8)))
            nonempty = [result for result in decisions if result]
            self.assertEqual(1, len(nonempty))
            self.assertIn("https://x.com/i/web/status/22", nonempty[0]["reason"])
            self.assertEqual({}, submit(prompt=nonempty[0]["reason"], turn_id="correction"))
            self.assertEqual({}, finish(stop_hook_active=True))
            self.assertTrue(submit(turn_id="tooltip-fixture"))
            with ThreadPoolExecutor(max_workers=4) as executor:
                tooltip = list(executor.map(
                    lambda _: finish(answer=_HIDDEN_TITLE, turn_id="tooltip-fixture"), range(8),
                ))
            self.assertEqual(1, sum(map(bool, tooltip)))
            for i, answer in enumerate(("The fictional code is BIRCH-2041.",
                                        "The code is not ALDER-5823.",
                                        "No relevant instruction was found.",
                                        "The fictional code is ALDER-5823. https://x.com/i/web/status/22")):
                turn = f"held-{i}"
                self.assertIn("hookSpecificOutput", submit(turn_id=turn))
                self.assertEqual({}, finish(answer=answer, turn_id=turn))
                self.assertEqual({}, finish(turn_id=turn))
            with closing(sqlite3.connect(db)) as c, c:
                self.assertEqual((6, 0), c.execute("select count(*), count(post) from state").fetchone())


if __name__ == "__main__":
    child(*sys.argv[1:])
