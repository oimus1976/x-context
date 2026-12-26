# ADR-0007 — Real-data gate for the owner's AI-Knowledge folder

- **Status:** Accepted by the owner for the scope stated below
- **Date recorded:** 2026-12-06
- **Decision owner:** repository owner
- **Related:** SPEC-0008 §6, Issue #57, Issue #80, PR #85

## Context

SPEC-0008 §6, written for Issue #57, kept real X data behind three blocks:
`G1_REAL_ID_METADATA`, `G2_REAL_TEXT_DERIVATIVES`, and
`G3_ROUTINE_X_COLLECTION`. That section still correctly describes the
synthetic publisher: it must not modify the canonical AI-Knowledge knowledge
base, and synthetic tests do not lift the gate by themselves.

On 2026-11-27, in a chat with his assistant, the owner explicitly approved
lifting G1, G2, and G3 for his own data. Issue #80 recorded that chat decision
and also recorded that chat is not repository authority until a spec or ADR
says so. This ADR is that record. It does not implement export, collection, or
a Drive client.

The intended destination for permitted real-data context is the owner's Google
Drive folder `AI-Knowledge`, organized PARA-style (Projects / Areas / Resources
/ Archives / 0_Inbox). That folder is governed by its own `POLICY.md` and
`AGENTS.md`. Those files are not in this repository.

## Decision

For the owner's own X-derived context only, G1–G3 are lifted to the extent
needed to place source-grounded Markdown into `AI-Knowledge`, under that
folder's policy.

x-context must not write these files, which another agent rebuilds:

- `INDEX.md`
- `keywords.md`
- `open-loops.md`
- the Context indexes

NSFW content is kept out of normal AI context. A later export must separate
it from the ordinary knowledge files rather than mix it into them. This ADR
does not define the detector.

## What remains blocked

- Unattended daily collection by x-context itself. A scheduled or implicit
  fetch-all of accounts, lists, or bookmarks is not authorized.
- Any live X API test or collection that lacks a separate per-run approval of
  all four of: item count, request cap, worst-case cost, and save location.
- Writing or rewriting `INDEX.md`, `keywords.md`, `open-loops.md`, or the
  Context indexes.
- Treating synthetic-publisher success, or this ADR, as permission to publish
  real posts into the synthetic sandbox or to modify the five hand-authored
  synthetic PoC docs.
- Training or fine-tuning a model on X content. This ADR is about the owner's
  retrieval context, not model training.

## Alternatives considered

Leaving the blocks only in chat was rejected. SPEC-0008 and AGENTS.md require
repository text before implementation treats a gate as changed.

Lifting the blocks for every destination, including public GitHub and CI logs,
was rejected. Real post text and ids stay out of the repository, issues, pull
requests, and CI artifacts.

## Consequences

### Positive

- Later export and collection work can cite one decision instead of a chat log.
- The files x-context must not touch are named.

### Negative / tradeoffs

- Copying post text into Drive still has X redistribution, retention, and
  deletion obligations recorded in SPEC-0008 §6. This ADR does not erase those
  platform terms.
- NSFW separation is required and not yet implemented.

## Authority / security / recovery effects

Read-only X authority is unchanged. No new credential, scope, or Drive client
is created here. Recovery of a bad Drive file is a human edit in
`AI-Knowledge`, not a repository rollback. The synthetic publisher's refusal
to modify `AI-Knowledge` is unchanged.

## Evidence / validation required

This ADR is the owner's recorded decision. It is not evidence that a live X
call or a Drive write has succeeded. Those remain separate, per-run approvals.

## Supersession

This ADR supersedes the "chat is not yet recorded" note in Issue #80 for the
scope above. It does not delete SPEC-0008 §6's platform-term summary or the
synthetic publisher's non-goals. The amendment in SPEC-0008 §6 points here.

Amended in part by ADR-0009 (2026-12-26): one bounded daily read of the owner's
own bookmarks is an exception to the first two items under "What remains
blocked". Everything else here is unchanged.
