# ADR-0009 — Bounded daily read of the owner's own bookmarks

- **Status:** Approved by the owner in chat for the scope below; repository authority once a human merges this record
- **Date recorded:** 2026-12-26
- **Decision owner:** repository owner
- **Related:** ADR-0003, ADR-0004, ADR-0005, ADR-0007, SPEC-0008 §6

## Context

ADR-0007 keeps two things blocked: unattended daily collection by x-context,
and any live X run without a separate per-run approval of item count, request
cap, worst-case cost, and save location.

A Windows scheduled task on the owner's PC, `x-context-bookmarks-daily`, has a
daily trigger that starts on 2026-12-23. It reads the first page of the owner's
own bookmarks through the official X API. A status check on 2026-12-26 found
the task active, its last run successful, and no approval recorded in this
repository or its Issues and PRs.

On 2026-12-26, in a chat with an assistant, the owner chose to record this
daily read as an exception and to leave the task running. As ADR-0007 notes,
chat is not repository authority until a spec or ADR says so.

## Decision

ADR-0007's two blocks are lifted for this one task only, within these limits.
They describe the task as inspected on 2026-12-26. For this task they replace
the per-run approval of the four items.

| Item | Limit |
| --- | --- |
| Task | `x-context-bookmarks-daily`, `BookmarkLocal.ps1` in `daily` mode, in the owner's Windows session without elevation |
| Schedule | One attempt per local calendar day, 21:00 JST. A missed start may run later. No automatic retry. |
| Item count | One page of at most 100 bookmarks. No continuation page. |
| Request cap | 3 per day: at most one OAuth refresh, one `GET /2/users/me`, one `GET /2/users/{id}/bookmarks` |
| Worst-case cost | USD 0.51 per day, USD 15.81 per 31 days |
| Save location | `%LOCALAPPDATA%\x-context\data\bookmark-delta-v1.dpapi`, protected with DPAPI `CurrentUser`. A refresh also replaces the managed credential (ADR-0005). |
| Code | The runtime copy of local commit `9f33d3115d9992d8a9f584fa8857349230d8dd9a` |

The cost uses the prices recorded on 2026-11-27 (USD 0.005 per Post, USD 0.010
per User): 100 × 0.005 + 0.010. It is an estimate, not an invoice, and no code
enforces a dollar cap. Prices were not re-checked for this record.

Changing any row needs a new owner decision recorded here or in a later ADR.
That includes a new code version, a second page, or another data source.

## What remains blocked

- Any other unattended or scheduled X collection: likes, own posts, lists,
  other accounts, threads, linked pages, and images.
- Following the continuation token without a separate per-run approval, even
  when the daily check reports that coverage is uncertain.
- Every other live X run without ADR-0007's per-run approval.
- Automatically sending the collected data to Drive, an AI service, GitHub, or
  CI. This record approves a read and a local save, nothing after them.
- Every other limit in ADR-0007, including the index files x-context must not
  write.

## Alternatives considered

- **Stop the task until a record exists.** Offered to the owner, who chose to
  keep it running.
- **Lift the block on unattended collection in general.** Rejected. It would
  cover sources and volumes nobody has reviewed.
- **Edit ADR-0007's text.** Rejected. `docs/adr/README.md` asks for a new or
  superseding ADR instead of rewriting past reasoning.

## Consequences

### Positive

- The running task and the repository's written rule agree once this merges.
- A change in volume, source, or code has a baseline to be compared with.

### Negative / tradeoffs

- X charges can accrue every day without anyone looking at that day's run.
- If more than 100 bookmarks are added between successful runs, one page may
  not reach the older ones. The script reports this and stops for review when
  the page has no overlap with saved bookmarks and more pages exist.
- The running version, `9f33d31`, exists only on the owner's PC and has no
  independent review. A revised version is in Draft PR #100. It is not what the
  task runs, and merging it does not switch the task: a new code version needs
  a new owner decision, as stated above.

## Authority / security / recovery effects

One narrow authority is added: this unattended read. The API boundary, OAuth
scopes, read-only access to X, and credential storage are unchanged.

To stop the reads, disable the scheduled task. This does not delete saved data:

```powershell
Disable-ScheduledTask -TaskName 'x-context-bookmarks-daily'
```

To diagnose a failure, start with the task's last run result, then run the
script's offline `stats` mode, which prints counts and the last daily result.

## Evidence / validation required

Observed on 2026-12-26, read-only: the task is enabled with a daily trigger and
no restart count; its last run at 21:00 JST returned 0; the runtime script
matches the commit above after line-ending normalization, and the runtime
`x_context` files match that commit. The request cap comes from reading the
code. Actual requests and billing were not measured.

This record does not claim that runs before 2026-12-26 had a recorded approval.

## Supersession

Amends ADR-0007 for this task only. ADR-0007 otherwise stays in force.
