# Project Status

## Current: Issue #80 — `--from-saved` batch

Working branch: `cursor/issue-80-from-saved-7bbe`, based on `main`
`4c3e2203d817bfc21639c6517890372b679c37f0` (Issue #80 v2 / PR #85 merged).
Requirement: Issue #80 §4. Contract: `docs/specs/0011-bookmark-thread-collection-v2.md`
(batch section). Risk: `HIGH_IMPACT` with `PRIVATE_DATA`, `CREDENTIALS`,
`PLATFORM_DEPENDENT`, and a larger request/cost surface than one bookmark.
`thread capture --from-saved` selects saved bookmarks in store order
(`--only-missing` by default, or `--refresh-partial`), stops before a bookmark
whose worst-case request count would pass `--max-requests`, records the rest
as `not_attempted`, and stops the batch on 429 without retry. `--plan` prints
one local estimate per seed and makes no request. The single-bookmark v2
command and the bare stage-2 command are unchanged. Tests use a fake transport
only. Real X API access, billing, and the owner's bookmark files are not
exercised. Ready and merge are human-final.

## Current: ADR-0007 — real-data gate for AI-Knowledge (documentation)

Working branch records the owner's 2026-11-27 decision, confirmed 2026-12-06,
to lift G1–G3 for his own data into Google Drive `AI-Knowledge`.
`docs/adr/0007-real-data-knowledge-gate.md` and the SPEC-0008 §6 amendment
name what x-context must not write and what stays blocked. No product code.
Risk: authority boundary, `HIGH_IMPACT`, documentation only. Ready and merge
are human-final.

## Historical: Issue #80 — opt-in same-author thread collection (v2)

Working branch: `cursor/issue-80-thread-v2-7bbe`, based on `main`
`a98b202713925c307c8b4cb81f29918d10172a09` (Issue #83 / PR #84 merged).
Requirement: Issue #80. Contract: `docs/specs/0011-bookmark-thread-collection-v2.md`
(0009 and 0010 were already used). Risk: `HIGH_IMPACT` with `PRIVATE_DATA`,
`CREDENTIALS`, and `PLATFORM_DEPENDENT`. The bare stage-2 `thread capture`
command is unchanged. The new flags walk the author's own replies, choose
Recent Search, Full-Archive Search, or no search, and write
`bookmark-threads-v2.json`. Other people's replies are not collected. A refused
search keeps the walk-up. A rate limit does not replace a saved v2 file.
`--from-saved` batch collection is not in this change. Review fixes on
the same branch: `auto` capture reads a saved v1 timestamp the same way `--plan`
does; a later lookup may fill a blank author or conversation id; one referenced
post may be both a reply parent and a quote. Tests use a fake
transport only. Real X API access, billing, and the owner's bookmark files
are not exercised. Ready and merge are human-final.

## Historical: Issue #83 — Windows `context` output as UTF-8 (2026-11-30, Draft)

Working branch: `issue-83-windows-context-utf8`, based on GitHub `main`
`048c144aca93ce22472d8c96491b557998bd82f3` (PR #82 merged). Requirement and
AC: Issue #83; contract in `docs/specs/0010-context-stdout-encoding.md`. Risk
facets: `PRIVATE_DATA`, `PLATFORM_DEPENDENT`; project default `HIGH_IMPACT`
kept. Motivation: the first owner-side AI-use trial after Q-6 found that a
piped/redirected `context` stdout on Japanese Windows used cp932 and failed on
the header's em dash for every view (traceback, exit 1); a UTF-8 workaround
still produced CRLF, and Windows PowerShell 5.1's own pipeline re-decodes
native output with the console encoding. Change (`cli.py` only): without an
injected `stdout`, a successful `context` view is written to the binary layer
of `sys.stdout` as UTF-8, no BOM, LF only; injected streams, text-only
`sys.stdout` replacements, renderers, stores and other commands are unchanged;
output failures end with `error_category: output_error` and exit 2, and a failed
descriptor is pointed at the null device so exit-time flushing does not
re-raise. README gives `cmd /c "… > file"` as the PowerShell 5.1 procedure.
Initial implementation evidence: RED at `048c144` — 9 of 12 new test methods failed (15 subtest
failures, 7 errors; the 3 AC-5 guards pass before and after), GREEN 12/12;
100 related tests OK; Windows full suite 605 tests OK (skipped 1); `verify_repo` PASS;
`git diff --check` PASS. AC-8 (owner device, Windows PowerShell 5.1, console
forced to cp932, synthetic store): direct console display exit 0 with all
test characters shown; the README `cmd /c` procedure produced bytes identical
to the expected UTF-8/LF output; a PowerShell pipeline under cp932 still
garbles (documented, not the standard procedure).
Initial exact-head CI passed the required jobs. Independent L2 on `6048181`
requested changes (PR #84 comment 7263861409). The remediation keeps exit 2
when stdout and stderr share a closed pipe, and retains the fixed diagnostic
when stderr is writable. The revised PowerShell 5.1 save command quotes the
profile path. Synthetic subprocess tests cover both findings. Ready and merge
are human-final. Validation of this change uses synthetic data only.

## Historical: Issue #77 — reference page capture quality (merged PR #82)

Merged 2026-11-29 UTC (2026-11-30 JST; `048c144`, PR head `d64d7a5`). Real Gist re-capture Q-6 PASS
with comparison-range constraints (PR #82 comment 7262426040: 4,096 → 41,583
saved characters, page UI 1,203 → 0, rendered body complete against the real
DOM; raw Markdown and other sites not verified). Post-merge LOCAL CLOSEOUT
PASS; SAFE CLEANUP plan-only BLOCKED by unrelated legacy worktrees (Git
dubious ownership), deferred as maintenance (Issue #77 comment 7262589859).
The Draft text below is kept as history.

Working branch: `issue-77-reference-capture-quality`, based on GitHub `main`
`8bd7505249203eded1f04b1c6f8a4b58eccffd9f` (PR #81 merged). Design and AC:
Issue #77 comment 7236934301; requirement and Q-1..Q-6 in
`docs/specs/0009-thread-page-capture.md` ("Capture-quality topic"). Risk
facets/level: `PRIVATE_DATA`, `CREDENTIALS`, `PLATFORM_DEPENDENT`,
`SECURITY_BOUNDARY` (`HIGH_IMPACT`).
Motivation (real Gist UAT, PR #81 comment 7236789348): 1,203 of 4,096 saved
characters were page UI inside `main`, and the 4096-character limit cut the
body; 512 KiB was not binding. Changes, technical (thread-page) path only:
(1) the worker prefers Gist-like file names and bodies (`file` →
`gist-blob-name`, `blob-wrapper`/`markdown-body`), excludes line-number cells,
keeps code layout, and falls back to `main`/`article` → body unless every
file container yielded body text and no region was dropped by the stack bound
(class names are a hypothesis; the real DOM was not compared); (2) saved-text limit 4096 →
65,536 characters, worker output bound 32,768 → 402,496 bytes (6 JSON bytes
per character), same v1 sidecar and fields, 16 MiB store and atomic replace
unchanged; (3) display separated from storage: the default view shows at most
4096 characters per page with an explicit `Excerpt display: shortened` line,
and `context --include-saved-details --post-id <id> --full-page-text` shows
saved text in full, offline and read-only, with 262,144 as the upper bound on
the total excerpt characters shown across all pages (then source, state and
`not_shown` only; the stdout byte bound is separate). Legacy page capture (4096 characters, 32,768 bytes),
the capture boundary and the thread output contract are unchanged. An older
build fails closed (`storage_error`) on a store holding an excerpt above 4096
characters.
Evidence: RED 13/17 new tests failed before implementation, GREEN 17/17; two
stage-3 truncation tests moved their boundary to the technical limit; product
suite 582 tests OK (skipped 1); `verify_repo` PASS; `git diff --check` PASS.
Synthetic fakes only. First-round exact-head CI on `fc99ab0` passed; the
independent L2 review (PR #82 comment 7239419089) was CHANGES_REQUIRED
(MAJOR 2 / MINOR 2): incomplete Gist candidates dropped bodies, the full view
kept 4096 characters per page beyond the 262,144 budget, a region lost to the
stack bound dropped text, and TEST_MATRIX kept the old boundary. Remediation:
complete-candidate rule with fallback, remaining-budget display, docs; RED
7 of 9 new/rewritten tests at `fc99ab0`, then GREEN. The independent L2
re-review (PR #82 comment 7255020921) kept MAJOR-1 open (an unrecognized
`file` container was left out of the completeness check; a name-only `main`
was adopted before the body candidate); the other findings were resolved.
Re-review remediation: every outermost `file` container counts for
completeness and each candidate is judged before adoption; RED 3 of 3 new
tests at `0d7b75a`, then GREEN. Exact-head CI and independent L2 re-review of
the remediated head are pending; Q-6 (re-capture of the real Gist), real sites, owner data,
Ready and merge are NOT_RUN and need separate approval.

## Historical: Issue #77 stage 3 — one saved thread reference page (merged PR #81)

Merged 2026-11-28 (merge commit `8bd7505`, PR head `a77ba9b`). Real Gist UAT
at `a77ba9b` PASS with an extraction-volume constraint (PR #81 comment
7236789348: 1 DNS / 1 GET / X API 0, 150,354 bytes, 4096-character excerpt
full, 1,203 characters of page UI; original-text comparison and real tab
preservation not observed). Post-merge LOCAL CLOSEOUT PASS; the plan-only
SAFE CLEANUP was BLOCKED by unrelated legacy worktrees and is deferred as a
separate maintenance item. The Draft text below is kept as history.

Working branch: `issue-77-thread-page-capture`, based on GitHub `main`
`7c8878c3c83bb765de07a1b84006b3d82a6e1bd6` (PR #79 merged; LOCAL CLOSEOUT PASS).
Design: Issue #77 comment 7232454206; requirement and AC in
`docs/specs/0009-thread-page-capture.md`. Adds `page capture --source-post-id
<saved Post> --url-index <0..49>` for one URL already saved in a bookmark's
thread record, reusing `page_capture.capture_one` with opt-in `deny_x_hosts`
(X/Twitter/t.co refused initially and on every redirect) and a `technical`
worker mode (code layout kept, `main`/`article` preferred, `excerpt_truncated`).
Results go to a separate `bookmark-thread-pages-v1.json` via the shared
`page_capture.atomic_replace`. `context --include-saved-details` shows them, or
`stale_reference` when the current thread URL differs. The legacy page path,
other stores and the request bounds are unchanged. Risk facets/level:
`PRIVATE_DATA`, `CREDENTIALS`, `PLATFORM_DEPENDENT`, `SECURITY_BOUNDARY`
(`HIGH_IMPACT`).
Design decisions recorded during implementation: (1) the thread-page Markdown is
its own section after the thread section instead of inline under each thread
URL, so the stage-2 thread-section bound stays valid; it has its own
record-derived bound for `--post-id`; (2) the atomic write was factored out of
`page_capture.save` so both sidecars share one tested path; (3) a duplicate
source Post is one source only if every occurrence has the same URL at the
index; (4) the CLI `--url-index` default became `None`, mapped back to 0 for the
legacy path.
Evidence: RED 14/19 new tests failed before implementation, GREEN 19/19;
`python -m unittest discover -s tests` 555 tests OK (skipped 1); `verify_repo`
PASS; `git diff --check` PASS. Exact-head CI at `2ea14a5` SUCCESS.
Independent L2 review 6096552383 at `2ea14a5`: CHANGES_REQUIRED (MAJOR 2, MINOR 2).
Remediation (new path only): M-1 blank lines/empty Gist cells/tabs preserved to
Markdown; M-2 literal fenced display of untrusted thread-page fields (fence
longer than any backtick run; section bound 8x record bytes + labels with
`--post-id`, 256 KiB cap unchanged otherwise); m-1 redirect to X on the last
allowed GET recorded as `blocked_target` without an extra request; m-2 observed
final URL shown for non-captured states. The review's reproductions were RED
before (8 failing) and GREEN after; 26/26 thread-page tests, 80 related tests and
562 product tests OK (skipped 1). Exact-head CI at `e6f5cd9` SUCCESS.
Independent L2 delta re-review 6096632061 at `e6f5cd9`: M-2, m-1 and m-2
resolved; M-1 still open because leading/trailing blank code lines were
stripped. Remediation: the technical `_layout` keeps all newlines of
preformatted blocks and of the joined excerpt (ordinary text stays
normalized). Reproductions were RED before (3 tests; 5 failures counting each
4095/4096/4097 case) and GREEN after; 29/29 thread-page tests, 83 related and 565
product tests OK (skipped 1). Synthetic fakes only. Exact-head CI and the M-1
L2 re-review on the new HEAD are pending; a real Gist UAT,
real sites, owner data, Ready and merge are NOT_RUN and remain human-final.

## Historical: Issue #77 stage 2 — bookmark-anchored same-author thread collection (merged PR #79)

Merged 2026-11-28 (`7c8878c`). Third owner-device live UAT at `8ca4460` PASS
(2 GETs; 3 Posts with parent-child links; `note_post` full text; Gist URL
saved; other records unchanged). Post-merge LOCAL CLOSEOUT PASS. The plan-only
SAFE CLEANUP was BLOCKED by unrelated legacy worktrees (Git dubious ownership)
and is deferred as a separate maintenance item. The Draft text below is kept as
history.

Working branch: `issue-77-bookmark-thread-collection`, based on GitHub `main`
`1c15c1047a8da7b7d3d509941750365fb2e10201` (PR #78 merged).
Adds explicit `thread capture --post-id <id> --confirm-network-request [--max-results 10..100]`
reusing `x_context/x_api.py` with `X_CONTEXT_BEARER_TOKEN`, official `GET /2/tweets/{id}`
and at most one 1-page `GET /2/tweets/search/all` (`conversation_id:<id> from:<username> to:<username> -is:retweet`,
explicit `start_time`), strict same-author `replied_to` chain reconstruction, separate
versioned `bookmark-threads-v1.json` persistence, and opt-in `context --include-saved-details [--post-id <id>]`
offline Markdown display. Existing `bookmarks-v1.json`, `bookmark-enrichment-v1.json`,
default `context`, and prior AC-1..AC-5 behaviors remain unchanged. Risk facets/level:
`PRIVATE_DATA`, `CREDENTIALS`, `PLATFORM_DEPENDENT` (`HIGH_IMPACT`).
Remediation after independent L2 review (`#issuecomment-7116281903` at
`20ba850715d3414e4c1675715ff2fe27a2cfedd4`): fixed MAJOR M-1 so descendant-direction
missing parents are resolved against already-fetched search results/`includes` with zero
extra API requests, separated from proven non-thread exclusions via `unverified_unlinked_count`
and `unverified_missing_parent_ids`, reflected as partial `completeness`, and preserved
across save, reload, and combined Markdown display; corrected MINOR-1 cost estimate in
Draft PR #79 body without claiming an unverified guaranteed cap; documented MINOR-6
`start_time` assumptions (`2006-03-21T00:00:00Z` fallback and omitted-window behavior)
as live-smoke verification items. MINOR-2..5 remain intentionally deferred outside this
remediation (quoted-post seed priority in `select_target` is retained; dual-side
collection of both bookmarked and quoted threads is a future candidate).
Second owner-device live UAT (2026-11-25, PR head `32d3f8d`) returned only the thread
root (expected 3 Posts) with `partial_truncated_and_missing_parent`: the single 20-result
page was filled by the author's later replies to third parties, and the long-form root text
was truncated. Remediation (synthetic only): search adds `to:<username>`; Post Lookup/Search
request `note_post` and prefer a valid long-form note, merging its URL entities and recording
per-Post `text_source`; legacy thread records stay readable. Request bounds are unchanged.
Live `note_post` acceptance and `to:` self-reply matching are next-UAT verification items;
the next UAT reuses the already saved bookmark without a new bookmark fetch.
Independent L2 re-review (`#issuecomment-7161565558` at `ab5de36`) found MAJOR M-2:
a correctly saved long-form thread could exceed the 256 KiB combined Markdown cap, so the
selected `--post-id` view failed as `storage_error`. Remediation (display only): for an
explicit `--post-id` selection the thread section is bounded by the saved record
(6x canonical JSON bytes + fixed per-entry labels; record within the 16 MiB store) and
rendered in full; the rest of the output keeps 256 KiB, and the no-`--post-id` view,
plain `context`, storage format and request bounds are unchanged. The reviewer's
4 x 24,000-character reproduction was RED before and GREEN after (synthetic only).
Only synthetic fake-transport tests were run locally; exact-head CI and independent
L2 re-review on the new HEAD are pending; real X API access, billing, writes to owner
`%LOCALAPPDATA%\x-context\data`, Stage 3 external-article fetch, Ready, and merge are
NOT_RUN and remain human-final gates.


## Historical: Issue #77 stage 1 — saved referenced X Post Markdown (2026-11-23, merged PR #78)

Working branch: `issue-77-local-reference-display`, based on GitHub main
`eaa8de1d361ff127975e24f48b42c65440311ded`.
Opt-in `context --include-saved-details` now renders already-saved reference
type, ID-derived URL and `included_posts` text with separate provenance
and missing-text states. Existing source/sidecar schema, default context, local
stored files and collection/API behavior remain unchanged. No real data, X/Web
network or owner Windows access is part of this implementation. Independent
review, exact-head CI and owner-device read-only display are distinct evidence
steps; Ready and merge remain human-final. The Issue #64 historical checkpoint
below is retained; its outstanding AC-4/AC-6 have not been closed.


## Current: Issue #64 AC-5 — combined saved Markdown (2026-11-19, Draft implementation)

GitHub `main` at task start: `03cd32bb73054a6bf942fe91e459c8026df65781`.
PRs #72 / #73 / #74 (AC-1/2/3) and PR #75 (SPEC-0000 direction) are merged.
This workstream targets `issue-64-ac5-combined-markdown`, an isolated Draft candidate.
AC-5 adds only opt-in local rendering of already-saved, subject-bound X metadata,
page capture and verified image assets. Plain `context` and existing data stores
are unchanged. No live X/Web/Drive communication, model transfer, or autonomously
scheduled collection is authorized. Synthetic CI and independent exact-head review
remain separate evidence gates; Windows local closeout for PR #75 is NOT_RUN.
AC-4/AC-6 and owner-device UAT must not be inferred PASS from this renderer.
This section supersedes older issue-specific checkpoints below without rewriting
their historical evidence. Ready/merge remain human-final.


## Issue #67 — pending-state explicit authentication repair (2026-10-23)

Branch `issue-67-pending-reauth` starts at merged canonical main
`80c6d4e5fbaa505f53a066460d71a8eaed7c4fe0` (PRs #63/#66 merged).
Only explicit approved login bypasses publication State construction; sandbox
and publish pending/invalid-registry barriers, bootstrap consent and credential
overwrite protection remain intact. No provider/store/recovery behavior changes.
Seven focused synthetic methods reproduced RED (8 failures including subtests),
then all passed GREEN after command dispatch separation. Pre-commit Windows full
regression passed 444 tests with zero failures/errors/skips. Exact-head runner
and hosted CI evidence are recorded with the Draft PR at its published head.
Independent L2 remains required before human Ready/merge. No real Google/X,
credentials, registry/sidecar/backup, normal publishing or scheduler is exercised;
the existing 17 worktrees are retained and outside this implementation's scope.

## Issue #65 / Draft #66 — review remediation (2026-10-20)

Target remains `issue-65-registry-reconciliation-spec`, starting
`aab87149a0e926c11e49c2c2471e0b1cbbfa5408`, with unchanged Draft #63 base
`f098de73eec2dd75ddfa315a2067835121622387`.

F1/F3 bind semantic history to the exact bounded captured sidecar bytes and
the unchanged Journal writer's canonical encoding. F7 removes filesystem I/O
from the write-phase exception handler and treats possible-claim outcomes as
uncertain. Essential F6 tests cover actual ID collision, folder/doc metadata,
CURRENT links, malformed input, no-auth/network/remote-write tripwires,
exact reentry and backup/atomic-replacement failures. F2 keeps exact historical
revision equality: drift blocks before backup until a separate human decision.
F4/F5 now distinguish module checks from future operator identity, locking,
dependency/caller binding, no-refresh transport, budgets and approval duties.

RED on the unchanged starting implementation: 34 focused tests, 8 failures
(including subtests), 2 errors, 3.962s; forged evidence/noncanonical bytes and
raw filesystem error reproduced. First focused GREEN: 34 PASS in 3.584s.
The matrix records final test names and subsequent evidence; exact new HEAD,
Windows runner and hosted checks are reported in the PR evidence after commit.
An initial sandbox temp-permission failure is environment evidence, not RED.
Pre-commit final full Windows regression: 437 tests PASS in 149.688s, zero
failures/errors/skips, including all 35 reconciliation methods. Baseline,
policy-script compilation and diff checks passed. This is pre-commit evidence;
committed exact-head Windows validation and separate L2 are distinct gates.

No real Google/X, operator registry/sidecar/backup or actual credentials are
accessed. Independent new-head L2 is assigned separately to Claude Code and
remains required. PRs #63/#66 remain Draft; Ready/merge/live R/W are unapproved.

## Historical: Issue #65 / Draft PR #66 — initial implementation (2026-10-18)

Workstream: `issue-65-registry-reconciliation-spec`, based on Draft PR #63
`f098de73eec2dd75ddfa315a2067835121622387`; PR #66 targets that topic
branch while PR #63 remains unmerged. Keep both branches isolated.

Added `google_reconcile.py` and fake-only tests. Strict local parsing requires
the exact successful 29-event sidecar sequence and original C001-only registry.
Fresh read-only app-visible provider snapshots must match all six manifest IDs,
bodies, revisions, privacy, parent, namespace, and canonical CURRENT. The
projection installs all six IDs before clearing pending. The separately gated
local write claims a byte-exact backup at a fixed registry-derived path,
rejecting any alternate claim filename, repeats provider checks and attempts
one v1 atomic replacement; failure after claim means inspection, no retry.
Plans bind raw local bytes and running module source digest plus a caller-supplied
reviewed-code label. That label does not verify caller identity or dependencies.
No live operator entrypoint or credential loader was added.

RED at `84c4b5a6d8fe414c0e44f91a71ad25bfc5dd0d60`:
GitHub project-ci failed on missing `google_reconcile` import, as intended.
GREEN at `23474bc9e5f2aa9737cf038e15da27046f63e750`:
GitHub project-ci succeeded. A later broader fault-test run exposed one incorrect
test assumption about canonical vs raw original-state evidence; repaired to
bind raw byte drift when replanning, without weakening history validation.
Latest exact-head CI and policy evidence is tracked on Draft PR #66.

Gate S only: the synthetic fake environment is exercised; actual Google
credentials, local owner registry/sidecar, provider GET/WRITE, normal publish,
Ready/merge and cleanup are NOT performed. Real Gate R and W remain separately
owner-approved; direct Windows exact-head testing and independent L2 are still
required, regardless of Linux CI success. Existing PR #63 stays independent.


## PR #63 review #5532355581 - narrow first-create executor

Branch codex/issue-62-drive-api, starting 69395fa560a87c3f16b70c3df746fed94a53f581.
The injected owner-gated baseline-only executor reuses the inspector, freshly
checks state before each effect, writes the SAME empty C001 ID conditionally,
creates only the remaining four records plus CURRENT last, and durably records
intent/returned IDs/verified receipts/completion in an exclusive append-only
sidecar. Original v1 state/pending stay unchanged, so normal publish stays blocked
even after recovery; later reconciliation is outside this narrow slice.
Requirements REC-01..07 precede RED; fault injection covers every fake HTTP
request and every journal write before/after, with no automatic retry.
No real Google, credentials or actual registry is accessed by this task. The
prior owner-approved PARTIAL_UNPUBLISHED is review/operator evidence; auth and
remote state have not been requalified. Windows/current-head CI/L2 evidence is
reported in the updated Draft PR body; historical checkpoints below are separate.
Ready, merge, cleanup and real-machine recovery remain unperformed/separately gated.

## Historical checkpoint: review #5528374222 - native tab ID and design

Existing branch codex/issue-62-drive-api; starting HEAD
4209f4bb3a9fad8c4ae33aa0f0c2ed4fa218279a. The latest review reports an
owner-approved live publish stopped PARTIAL_UNPUBLISHED after C001 create:
Google tabId t.0 was rejected by a Drive-file ID validator. Dedicated tab
validation and Google-shaped RED/GREEN regressions correct that mismatch;
ordinary pending barriers and strict file/path IDs remain unchanged.
Read-only real local diagnosis confirmed one registered C001, no CURRENT,
and exactly CREATE_ATTEMPT then matching CREATED_EMPTY_UNVERIFIED. Remote
blank/private/same-folder facts remain review observations, not live rechecks.
The read-only inspector is fake-tested. Same-ID resume is DESIGN ONLY in
`docs/specs/0008-first-create-recovery.md`: retain history, verify both local and
remote identity/privacy/body/revision, conditional write, CURRENT last, separate
owner approval. No recovery executor, credential access, live API retry, real
registry mutation, Ready, merge or cleanup. Full Windows/exact-head/CI/L2
results belong to the final PR evidence; earlier pending-auth sections below
are historical checkpoints and do not establish present login/publication state.

## PR #63 review #5518750357 — Google callback issuer correction

Existing branch `codex/issue-62-drive-api`, starting head `2505229003cfeff382eb0388097e30dc4f278e0d`.
The operator reported a real first-login loopback HTTP 400 with Google's RFC9207
`iss` parameter; token exchange, credential persistence and CLI outcome remain
unconfirmed. No callback URL/code or screenshot is retained here.
The correction requires one exact `https://accounts.google.com` issuer, rejects
missing/nonexact issuers and all duplicate/unknown keys (including blank keys),
and preserves state, code, PKCE, endpoint, timeout and redaction boundaries.
Google advertises issuer support, so issuer-less callbacks are unsupported.
Fictional Google-shaped callback RED reproduced; bootstrap GREEN 12 PASS.
Full regression, committed exact-head evidence, CI and independent delta L2 are
recorded in Draft #63; pre-commit checkpoint: `docs/verification/issue-62-red-green.md`.
This correction performs no real Google login, actual credential read/save,
Drive write, Ready/merge or cleanup. Real provider qualification remains pending;
earlier sections' NOT_RUN statements describe those implementation checkpoints.

## Issue #62 — app-scoped unattended synthetic publisher (Draft implementation)

Latest main / merged PR61: 440073d52584d7a9a6c1fd9960795d5999db8f69.
Separate Google Desktop OAuth/DPAPI lifecycle and REST backend reuse publisher
and connector checks: drive.file only, new private app folder, exact-ID registry,
app-visible pagination, revision writes, CURRENT-last and pending-effect journal.
Issue60's fixed target/global-inventory contract is preserved. No Google
project/client/first consent/real credential saving/product API smoke performed:
LIVE_GOOGLE_AUTH_PENDING. No real X/store/credential access or sharing.
Meowth/PC-off OPTIONAL/DEFERRED, not acceptance blockers or PASS. Issue60's
manual PoC remains separate. Ready/merge/cleanup remain human-final.
See unattended addendum/ADR0006 for owner C2 and explicit authorization plan.

PR #63 review #5505171117 remediation accepts only the exact official legacy/v2
Desktop `auth_uri` metadata URLs. Actual authorization remains compiled v2 and
token metadata remains exact. Literal provider-shaped fictional JSON reproduces
the old rejection; malformed metadata tests require zero server/browser/token/
save effects. Live Google bootstrap/credential access/Drive traffic remain
NOT_RUN. Progress/evidence: `docs/verification/issue-62-red-green.md`.


## Issue #60 — synthetic connected transport (Draft implementation)

PR #59 merged as `327bee86e917be250f19cb5a77127d6c8f5eaa05`; normal
non-admin Windows non-destructive closeout independently passed on 2026-10-13,
canonical main synchronized and clean; existing branches/worktrees retained.
Issue #60 adds an injected synthetic adapter with empty-root staging, verified
move before content, complete-inventory/owner-only checks and stage journaling.
Requirement/test mapping: `docs/specs/0008-connected-synthetic-workflow.md`.
No authenticated Python bridge is installed. The connected tools expose no
verified complete all-type inventory, so generated five-record cloud publication
and live update/withdrawal are NOT_RUN_UNSUPPORTED_INVENTORY_AND_BRIDGE.
Meowth generated-view/offline-origin UAT remains PENDING. Existing sentinel is
read-only, X/OAuth/actual-data traffic stays zero. Issue #60 remains open;
independent exact-head review and human Ready/merge are separate gates.

## Completed Issue #58 — synthetic shared context (merged PR #59)

SPEC-0008 v0.2 from Issue #57 now has a standalone offline generator, named
allowlisted five-record fixtures, preview/verify, deterministic JSON/Markdown
and manifest, explicit tombstones and a fake-backed injectable Drive publisher.
No actual bookmark/credential read or live X request is part of this feature.
Python Drive authentication is unavailable: live publication is partial
integration, AC-10 NOT_RUN_AUTH_UNAVAILABLE; generated-view Meowth and origin-PC-
offline UAT (AC-11/12) remain PENDING. Validation/review evidence is recorded in
the Issue #58 PR at its observed SHA. Ready/merge are human-final for follow-ups.


## 30-second state

- **Issue #53 / Draft PR #54 (2026-10-10):** Published head `b1722b006747541b2dc03868d09e0de7560b5224` includes explicit SPEC-0007 `bookmarks save` and the review-5475286240 local `storage_error` exit-2 correction. Exact-head `project-ci` (38034013823) / `policy-check` (38034013793) succeeded; Linux ran 291 tests with one platform skip. The operator-provided independent L2 report for that head is recorded in PR comment `6095150524`: CRITICAL=0, MAJOR=0, MINOR=5; it is not a new local rerun or a GitHub review submitted by the independent reviewer. The current uncommitted batch addresses MINOR-1..4: synthetic repository markers, existing-directory LOCALAPPDATA preflight, current-status sync, and README save disclosures. Historical RED/GREEN Windows 291/291 evidence remains in `docs/verification/issue-53-local-red-green.md` as a reported pre-commit checkpoint. Local validation passed 27 bookmark-store tests and 293 total tests with zero skips; a markerless archive also passed all 293 tests and baseline, with all 100 source-file hashes/inventory unchanged. Publication, new exact-head CI and independent delta-L2 are still required; final PR-body sync (MINOR-5), owner C2 and human Ready/merge remain pending. Plain bookmarks stays non-persistent; the store stays plaintext, one-subject, single-writer, and never prunes absent items. No live X API, actual bookmarks, actual credentials, or destructive cleanup is part of this batch.

- **Goal:** Read X content through the official X API for local tooling and AI-assisted analysis while preserving a narrow read-only authority boundary.
- **Repository:** `oimus1976/x-context` is public; GitHub remains the implementation/history/share-state authority.
- **Completed product foundation:** FR-001 URL parsing, FR-002 official single-Post lookup, FR-005 canonical read JSON, FR-006 read CLI, authenticated-subject binding, FR-003 bookmarks, FR-004 likes, OAuth 2.0 Authorization Code + PKCE acquisition, credential lifecycle, the end-user OAuth bootstrap CLI, and SPEC-0006 authenticated own-post read (`x-context posts`).
- **OAuth bootstrap closeout:** PR #37 merged as `45d4347fd7caa1d1232cd7a7a306396eb4c5d301`; Issue #36 closed, merge-commit `project-ci` / `policy-check` passed, and canonical local `main` was fast-forwarded cleanly with local closeout PASS.
- **Completed maintenance:** Issue #38 / PR #39 delivered authoritative post-merge closeout. Real PR #39 dogfood exposed a closing-Issue state lookup incompatibility; Issue #40 / PR #41 fixed it and merged as `f6d0335ffefea882e8f3cecf2b7911892ecb1a65`.
- **Completed specification:** Issue #42 / PR #43 specified authenticated own-post read in SPEC-0006 and the test matrix. PR #43 merged as `7ca8549d1622c930986d23c12eca5eb2cd85f778`; this was documentation-only.
- **Implementation status (2026-10-05):** Issue #45 / PR #46 merged as `9cda4bfae282dad52bc58c41773065c5e9f973b4`; `x-context posts` is in `main`. Codex-reported local Windows evidence was 225/225 PASS with no skips (23 own-post, 201 pre-existing, 1 shared refresh-accounting regression). Issue #47 / PR #48 repaired scoped non-destructive closeout and merged as `91a2133b64c71727d34718c5c2b315ec615ec7b2` (current GitHub `main` at this checkpoint). Both issues are closed; real X API qualification remains unperformed.
- **Verified GitHub evidence:** Both PR #46 and #48 were merged after review and hosted PR checks; required merge-commit `push` workflows `project-ci` / `policy-check` succeeded for #46 (37268993842 / 37268993881) and #48 (37279890100 / 37279890006). Operator-supplied Windows transcripts report non-destructive `POST-MERGE CLOSEOUT: PASS` for both and canonical local `LOCAL CLOSEOUT: PASS`, not independently executed by Chat. None of this establishes real X API/provider qualification.
- **Human decisions:** Ready, merge, destructive cleanup, real-provider login/refresh/revoke qualification, and any authority expansion remain human-final.

## Completed Issue #40 — closing-Issue state compatibility

PR #39's first real dogfood failed closed before canonical synchronization because real GitHub CLI `closingIssuesReferences` reports Issue identity but not nested Issue state. Issue #40 / PR #41 corrected the boundary by resolving each referenced Issue's state separately with authenticated `gh issue view <number> -R owner/repo --json number,state`, including final evidence revalidation.

PR #41 merged as `f6d0335ffefea882e8f3cecf2b7911892ecb1a65`. Exact PR head `52d815f8e1a72db3cf30c5e7406e401c6ec67527` had successful hosted `project-ci` and `policy-check`. The repair preserves fail-closed Issue-state validation, ff-only canonical synchronization, separate destructive cleanup, and the existing PR authority boundary. Normative clarification: `docs/specs/0005-closing-issue-state-clarification.md`.

## Completed authenticated own-post read — Issue #45 / PR #46

Issue #42 / PR #43 added normative `docs/specs/0006-own-post-read.md`, updated the SPEC-0001 canonical operation contract, and mapped AC-OWNPOST-001..007 in `docs/TEST_MATRIX.md`. PR #43 merged as `7ca8549d1622c930986d23c12eca5eb2cd85f778` (head `dd28edb9dc32c90a8a51235f7e557648a76645cf`, hosted `project-ci` and `policy-check` passed). This specification PR changed no implementation code or test bodies; Issue #42 is closed as a specification workstream.

SPEC-0006 binds the read to lifecycle-managed or explicitly overridden user-context credentials and the subject returned by official `GET /2/users/me`. Only `GET /2/users/{authenticated-subject-id}/tweets` with `exclude=retweets` is allowed; the subject's replies and quote posts remain eligible. It requires the existing `operation=posts` canonical envelope, page size default 25 / range 5..100, opaque explicit continuation, one tweets page per invocation, early local input rejection, existing errors/accounting, and credential/post-payload redaction and non-persistence boundaries.

Issue #45 / PR #46 added `posts [--max-results n] [--page-token opaque]` through the existing collection, canonical, and credential lifecycle paths. It resolves and binds the authenticated subject, requests exactly one tweets page with `exclude=retweets`, and rejects invalid local input before credential load/refresh. Bookmarks/likes retain 1..100. The shared parser rejects control-bearing provider continuation tokens; shared diagnostics count a failed refresh once rather than twice.

Codex-reported local Windows Python 3.12.14 validation passed all 225 tests with zero failures/errors/skips, including the real-DPAPI synthetic test. The 23 test contracts were preserved with 16 assertion hardenings across two files, and local policy compilation / `verify_repo.py --repository oimus1976/x-context` passed. Published implementation commit `6bd45ed26584994825228265317c1946e1d6cf11` received independent production/test-source review and successful GitHub-hosted `project-ci` (run 37267450298) / `policy-check` (run 37267450322). This hosted evidence is specific to that implementation SHA, separate from the local Windows report. Final PR #46 head `b14f79861eec52200c17abee41afef1c4e95fe11` passed subsequent docs-only exact-head checks and merged as `9cda4bfae282dad52bc58c41773065c5e9f973b4`; the merge-commit push checks passed and Issue #45 closed. Real-provider qualification remains unperformed. Arbitrary user selection, fetch-all, expansions, extra scopes, and unofficial access stay excluded. Ready, merge, and destructive cleanup remain human-final.

## Completed Issue #47 — scoped non-destructive closeout

PR #46's first Windows-local closeout stopped before canonical sync when seven unrelated Administrator-owned worktrees produced Git `dubious ownership`. Issue #47 / PR #48 narrowed **non-destructive** registry inspection to the canonical and relevant PR worktrees, retained strict pre-sync target checks, and left **destructive** cleanup safeguards unchanged. Codex-reported Windows validation for this change was 266/266 tests PASS without skips (225 existing + 41 new), not independently rerun by Chat.

PR #48 merged as `91a2133b64c71727d34718c5c2b315ec615ec7b2`, with Issue #47 closed and both merge-commit push checks successful. Operator-supplied PowerShell evidence then reported `POST-MERGE CLOSEOUT: PASS` for PRs #48 and #46 and `LOCAL CLOSEOUT: PASS`; clean canonical `main` and `origin/main` both matched that SHA. No worktree/branch deletion, ownership change, trust bypass, or live X provider qualification was part of this closeout.

## Completed OAuth bootstrap

Issue #36 / PR #37 closed the P0 usability gap between OAuth acquisition and lifecycle persistence by adding `python -m x_context auth login`.

The merged behavior:

- reads non-secret `X_CONTEXT_OAUTH_CLIENT_ID` and exact registered `X_CONTEXT_OAUTH_REDIRECT_URI`;
- composes the existing `OAuthConfig`, `acquire_user_token(..., refresh_capable=True)`, and lifecycle persistence boundaries;
- requests only `tweet.read users.read bookmark.read like.read offline.access`;
- requires a refresh token and positive expiry duration before persistence;
- never imports `X_CONTEXT_USER_ACCESS_TOKEN` into managed storage;
- performs no X content read during login;
- uses the existing Windows DPAPI `CurrentUser` protected store and atomic whole-record replacement.

Final PR #37 head `71248c4558e5bedd5e15e6549d5cfe55c3057995` passed 175 Windows tests including the real-DPAPI synthetic test, `git diff --check`, clean verification-worktree removal, and `FINAL_RESULT=PASS`. After merge, both required push workflows passed on `45d4347fd7caa1d1232cd7a7a306396eb4c5d301`, Issue #36 closed, and canonical local `main` synchronized cleanly. Real-provider browser/login qualification remains a separate human-gated decision.

## Completed credential lifecycle

Issue #32 introduced a lifecycle-managed user-context credential path while preserving the existing read-only/same-subject authority boundary.

The merged design is:

- Windows DPAPI `CurrentUser` protects one versioned credential envelope stored in a per-user local file;
- the complete protected envelope is the atomic replacement unit;
- OAuth acquisition remains non-persistent by default and persistence is explicit;
- `X_CONTEXT_USER_ACCESS_TOKEN` remains an explicit per-operation compatibility/recovery override and is never auto-imported;
- `X_CONTEXT_BEARER_TOKEN` remains app-only and is never a user-context fallback;
- known expiry uses a 300-second refresh-before-use safety window;
- one resolution performs at most one official refresh request;
- a successful refresh is accepted only when a safe access token and replacement refresh token are both returned;
- refresh-token omission fails closed and preserves the previously committed credential;
- local deletion and provider-side single-token revoke are distinct operations;
- provider revoke prefers the refresh token when present, otherwise the access token, and does not claim complete logout or token-family invalidation;
- collection-local invalid input is rejected before credential resolution so invalid input cannot trigger refresh or collection traffic;
- the first storage slice remains single-process/single-writer by contract.

ADR-0005 records the DPAPI choice. Generic Windows Credential Manager was considered but rejected for this slice because its Generic Credential blob has a documented size ceiling and splitting one logical token envelope across multiple credential records would weaken the desired whole-record atomic replacement model.

## Review and validation closeout for Issue #32

PR #33 underwent repeated adversarial/L2 review. Material findings were remediated before merge:

1. **Refresh-token omission semantics:** carrying the old refresh token forward would rely on undocumented provider reuse semantics. The merged implementation fails closed when a refresh response omits the replacement refresh token.
2. **Revoke/logout overclaim:** the contract is a bounded single-token revoke plus local delete, not complete provider logout or token-family invalidation.
3. **Invalid-input ordering regression:** bookmarks/likes validate local arguments before lifecycle credential resolution, so invalid input cannot trigger OAuth refresh or X collection traffic.
4. **Real DPAPI evidence gap:** a Windows-only synthetic integration test exercises the real `CryptProtectData` / `CryptUnprotectData` boundary, verifies round-trip behavior, confirms plaintext token sentinels are absent from the durable protected file, and deletes the temporary credential.

Final PR #33 head before merge:

`54c4e762cc857c159ef6a3d30a11e339f91d8c28`

Authoritative Windows exact-head evidence on that head:

- 163 tests passed;
- `test_CRED_real_windows_dpapi_round_trip_and_plaintext_absent` passed on Windows and was not skipped;
- `git diff --check origin/main...HEAD` passed;
- verification worktree was clean and removed normally;
- canonical checkout returned to `main`, clean, with the then-current `main == origin/main`;
- durable UTF-8 evidence log: `logs/verification/issue-32-final-dpapi-exact-head-20260917-213451.log`;
- `FINAL_RESULT=PASS`.

Post-merge GitHub evidence on PR #33 merge commit `d98d04be9c4ea82ababe7cb6b16a85e3b1dc240f` and documentation closeout merge `4f0bd3151d737b5ea40cb1891ca0a97fa3fa1efc` passed the hosted `project-ci` and `policy-check` workflows. Canonical local `main` was subsequently fast-forwarded to `4f0bd3151d737b5ea40cb1891ca0a97fa3fa1efc` with a clean working tree and `FINAL_RESULT=PASS` in the transient closeout log.

Real-provider login/refresh/revoke qualification was not performed as part of the lifecycle closeout and remains a separate explicit human decision.

## Authority and safety boundaries

- Official X APIs are the only supported provider boundary.
- No scraping, browser-cookie reuse, unofficial/internal GraphQL fallback, OAuth 1.0a fallback, write scope, or client secret is introduced.
- Actual credentials and private X payloads must not enter the repository, Issues/PRs, CI artifacts, normal logs, or retained validation evidence.
- DPAPI protection is an at-rest/current-user boundary, not isolation from every process running as that same user.
- Corrupt/unreadable/unsupported credential state fails closed and is not auto-deleted.
- Real-provider login/refresh/revoke qualification remains human-gated.
- Ready and merge are separate human-final gates.
- Destructive local/remote branch cleanup remains a separate human decision.

## Recovery / first diagnostic entry points

- Current workstream: docs-only Issue #49 restores status/changelog/test-matrix consistency after merged #46 and #48. No open product-implementation PR at this checkpoint. Next proposed practical work after documentation closeout is a separately human-authorized, minimal real-X-API smoke check; not executed by this documentation work.
- Normative own-post requirement/AC: `docs/specs/0006-own-post-read.md` and `docs/TEST_MATRIX.md`.
- Implementation entry points to inspect: `x_context/canonical.py`, `x_context/x_api.py`, `x_context/cli.py`, authenticated-subject binding, and existing bookmarks/likes collection tests.
- Completed closing-Issue compatibility: Issue #40 / PR #41; `docs/specs/0005-closing-issue-state-clarification.md` and `tests/test_post_merge_closeout_command.py`.
- Existing non-destructive merge closeout command: `scripts/post_merge_closeout.py`.
- Existing non-destructive verifier: `scripts/verify_local_closeout.py`.
- Separate destructive cleanup boundary: `scripts/post_merge_cleanup.py`.
- Shared Git/worktree state helpers: `scripts/closeout_state.py`.
- Completed OAuth bootstrap: Issue #36 / PR #37; normative contract `docs/specs/0004-oauth-bootstrap-cli.md`.
- Lifecycle requirement and acceptance contract: `docs/specs/0003-credential-lifecycle.md`.
- Storage decision: `docs/adr/0005-dpapi-credential-storage.md`.
- Traceability: `docs/TEST_MATRIX.md`.
- Authoritative exact-head validator: `scripts/Invoke-XContextValidation.ps1`.
- Preserve unaccounted local work and fail closed on uncertain GitHub evidence, native-command failure, credential/private-data exposure, or destructive cleanup.

## Issue #65 Gate R caller — in-progress fake-only implementation

Branch `codex/issue-65-gate-r-caller`; acceptance contract is
`docs/verification/issue-65-gate-r-caller-ac.md`. The read caller composes
existing strict local inspection and two-snapshot planning, binds selected
Windows SID/paths/code/evidence/fixture/limits, checks current account
permissionId and uses bounded GET-only transport with no refresh/save. A local
named mutex is a cooperative caller guard, not a remote or general writer lock.
Synthetic normal trace: 81 Drive (including about) and 24 Docs GET. The owner
must separately approve any actual Gate R; Gate W, ordinary publication, Ready
and merge are not authorized by this implementation. Exact-head Windows/CI and
independent L2 evidence must be checked at the eventual PR head.
