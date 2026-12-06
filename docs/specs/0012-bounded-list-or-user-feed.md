# SPEC-0012: Bounded list or user-feed read (specification only)

Status: specification only. This document does not add a command, a store, or
a test, and it does not authorize a live X call or an implementation.
Base: `main` `4c3e2203d817bfc21639c6517890372b679c37f0`.
Design source: owner approval on 2026-12-06 of gap-analysis item 5. Item 6
(a theme file) stays deferred until the author-label and PARA-export changes
have merged.
Risk of a later implementation: `HIGH_IMPACT` (`PRIVATE_DATA`,
`PLATFORM_DEPENDENT`, and a cost surface). This document does not change
runtime behavior, so it does not itself perform that implementation.

## What this document is

SPEC-0000 P1 lists owned lists, followed lists, and posts by a user as
candidate read-only capabilities. SPEC-0006 already drafts the authenticated
user's own posts and excludes an arbitrary user timeline and list
relationships. This document is the separate contract those exclusions asked
for. It fixes the bounds of one later read. It does not choose which source
that read uses, and it does not freeze today's X API facts.

The owner still chooses one of these two sources before any implementation:

- a list read: one page of posts from one list the authenticated user owns or follows;
- a user feed: one page of posts from one user other than the authenticated subject.

Home timeline, mentions, followers, following, blocks, and mutes are not this
document. SPEC-0006 remains the contract for the authenticated user's own posts.

## Facts that are not yet product facts

SPEC-0000 does not freeze endpoint names, prices, or entitlement rules. A
later implementation specification must re-check each of the following against
current official X documentation and record the checked value there. Until
that check, the value in this repository is the words below and nothing else.

| Fact | Value |
| --- | --- |
| Endpoint | to be re-checked |
| Authorization scope | to be re-checked |
| Page size | to be re-checked |
| Price | to be re-checked |

No module may copy a numeric price, a page-size maximum, an OAuth scope
string, or a URL path from memory, from this table, or from an old note and
treat it as correct. Those four facts stay "to be re-checked" until a later
spec records a fresh check, including the date and the official source.

## Bounds a later implementation must keep

These bounds apply to whichever source the owner chooses. They are the
contract. They are not an instruction to build it now.

- One invocation reads at most one page. There is no fetch-all, no implicit
  next page, and no scheduled or unattended run inside x-context.
- The command is read-only. It does not create, edit, follow, pin, mute, or
  block a list or a user.
- The target is an id the user passes on that invocation. The tool does not
  walk every owned list, every followed list, or every followed account.
- The authenticated subject is resolved first, the same way existing user
  reads do. A response that is not that subject's data is not saved.
- Output, if a later spec allows it, stays the canonical `id` + `text`
  envelope unless that spec says otherwise. One-shot return is the default.
  Persistence needs its own spec.
- x-context does not write `INDEX.md`, `keywords.md`, `open-loops.md`, or the
  Context indexes. Those files belong to the knowledge-base side.
- NSFW material stays out of normal AI context. This document does not define
  a classifier and does not authorize copying such material into the
  knowledge base.
- This document does not amend SPEC-0008 §6. Unattended daily collection by
  x-context itself stays blocked. A live X call still needs a separate
  per-run approval that names the count, the request cap, the worst-case
  cost, and the save location.
- Tests for a later implementation use a fake transport. A live call is
  outside that test suite.

## What this change does not do

- No CLI flag, no module, no store filename, and no network call.
- No Google API call and no write into the owner's AI-Knowledge folder.
- No theme file (gap-analysis item 6).

## Acceptance for this document

- The endpoint, authorization scope, page size, and price are each written as
  "to be re-checked".
- The diff adds no Python module and no command.
