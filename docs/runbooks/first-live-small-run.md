# First live small run — plan only

This runbook prepares one bounded `thread capture --from-saved` batch and the
PARA export that would follow it. It does not approve the run and it does not
close Issue #80.

## What the owner still has to approve

Separately, and not by merging this document:

- bookmark count (`--max-bookmarks`);
- request cap (`--max-requests`);
- the worst-case USD printed by the command;
- the save directory (`--output`).

`--confirm-live-run` only means the person at the keyboard chose to continue
that one process. It is not a standing approval and it is not a record that
Issue #80 is done.

## What decides closing Issue #80

Close Issue #80 only when the owner accepts all three of these:

1. The merged batch contract is the one in SPEC-0011, including the caps, the
   429 stop, `--plan`, the frozen `auto` scopes (PR #91), and the 1.1-second
   Full-Archive gap across bookmarks (PR #91).
2. `thread withdraw`, making v2 the bare `thread capture` default, and any
   live X call are outside that close gate.
3. A live run, if it happens later, is a different approval of count, cap,
   worst-case cost, and save location.

A green test suite does not close the issue. This command does not close it
either (`issue_80_closed_by_this_command` is false).

## Command

```text
python -m x_context live-run --max-bookmarks <1..25> --max-requests <1..100> --output <existing dir>
```

The directory must already exist, must not be named `INDEX.md`, `keywords.md`,
`open-loops.md`, or a Context index, and must not sit inside a git checkout.
The command reads the local bookmark store and prints one JSON plan line. It
does not call X.

Example, five saved bookmarks, no local `created_at`, full-archive search left
off, so each bookmark reserves 4 requests (1 lookup + 3 walk-ups, no search)
and $0.100. With `--max-requests 7` only the first bookmark fits; the other
four are `not_attempted`:

```json
{"diagnostic":"plan","operation":"live_run","bookmark_count":1,"started_ids":["300"],"selected_before_cap":5,"not_attempted":4,"max_bookmarks":5,"max_requests":7,"planned_requests":4,"worst_usd":"0.100","output_dir":"<dir>","price_post_usd":"0.005","price_user_usd":"0.010","price_date":"2026-11-27","price_source":"Issue #80 formula recorded 2026-11-27 and repeated in SPEC-0011: $0.005 per Post resource and $0.010 per User resource. Re-check current X pay-per-use documentation before a live run. Overlap is not subtracted. This is not an invoice.","provider_requests_attempted":0,"issue_80_closed_by_this_command":false}
```

Exit code 2 and `error_category: confirm_required` means the plan was printed
and nothing was collected.

Adding `--confirm-live-run` continues into the existing `--from-saved` batch
and then writes the PARA export into `--output`. Do not add that flag until
the four approvals above are written down for this specific run.

## Pricing source

| Item | Value | Recorded |
| --- | --- | --- |
| Post resource | $0.005 | 2026-11-27, Issue #80 / SPEC-0011 |
| User resource | $0.010 | 2026-11-27, Issue #80 / SPEC-0011 |

The worst case does not subtract resources that one response might reuse. It
is not an invoice. Re-check the X pay-per-use page before relying on it.
