"""Print an rclone copy for a finished local digest directory.

This does not call Google, does not read a credential, and does not schedule
anything. The owner runs rclone themselves after reading the plan.
"""

from __future__ import annotations

import argparse
import shlex
import sys


def build_plan(source: str, dest: str) -> str:
    if not source or not dest or dest not in {"0_Inbox", "Resources"}:
        raise SystemExit(2)
    # The remote name is a placeholder. The token stays in the owner's rclone
    # config, outside this repository, and is not printed.
    # POSIX quoting, matching the shell in ADR-0008's cron examples.
    # A space or $() in the directory must stay one argument.
    return (
        f"rclone copy {shlex.quote(source)} ai-knowledge:AI-Knowledge/{dest} "
        "--exclude INDEX.md --exclude keywords.md --exclude open-loops.md"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan a Drive copy. Does not upload.")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--source", required=True)
    parser.add_argument("--dest", required=True)
    args = parser.parse_args(argv)
    if not args.plan:
        print("refusing: pass --plan; this script has no apply mode", file=sys.stderr)
        return 2
    print(build_plan(args.source, args.dest))
    print("credential: outside the repo (not printed)")
    print("network: not called")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
