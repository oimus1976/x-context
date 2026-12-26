# Changelog

## ADR-0009 — bounded daily bookmark read (documentation only)

- Record the owner's 2026-12-26 decision to allow one scheduled read per day of the owner's own bookmarks: one page of at most 100, at most 3 requests, worst case USD 0.51 per day at the prices recorded 2026-11-27, saved locally under DPAPI.
- This is an exception to ADR-0007 for that task only. Other unattended collection, continuation pages, and any transfer of the data stay blocked.
- No code or scheduled task is changed. The task runs local commit `9f33d31`. A revised script is in Draft PR #100 and is neither run by the task nor reviewed by this change.

## Live-run plan (preparation only)

- `live-run --max-bookmarks N --max-requests N --output DIR` prints the bookmarks that would start, the reserved request count, the worst-case USD, and the output directory. It makes no X request.
- Prices are the Issue #80 figures recorded 2026-11-27: $0.005 per Post resource and $0.010 per User resource. Re-check current X documentation before a live run. The figure is not an invoice.
- Without `--confirm-live-run` the command exits 2. That flag is a per-run switch, not the owner's approval of count, cap, cost, and save location, and it does not close Issue #80.
- See `docs/runbooks/first-live-small-run.md`.

## Bookmark author label

- `bookmarks save` asks for `author_id` on the existing bookmark GET. No new endpoint. Plain `bookmarks` stdout stays `id` and `text`.
- The store item may include `author_id`. Rows saved before this field omit it. A later save can fill a missing author. A different non-empty author fails closed and leaves the file unchanged.
- `context` prints `author_not_stored`, `authenticated_subject (the authenticated user's own text)`, or `external_author (another person's text that the user bookmarked)`.

## Export thread, quote, and link metadata

- `export` keeps saved URL metadata, the quoted post, and the same-author thread inside `## 【外部】`, each with a source label. It does not fetch a page and it does not put that text under `## 【AI】` or `## 【本人】`.
- Missing sidecars leave the previous export body unchanged. No new X request.

## ADR-0007 — real-data gate for AI-Knowledge

- Record the owner's 2026-11-27 approval, confirmed again on 2026-12-06, lifting G1–G3 for his own data destined for the Google Drive `AI-Knowledge` folder (PARA).
- x-context does not write `INDEX.md`, `keywords.md`, `open-loops.md`, or the Context indexes. NSFW content stays out of normal AI context.
- Unattended daily collection by x-context, and any live X run without a per-run approval of count, request cap, worst-case cost, and save location, stay blocked.
- SPEC-0008 §6 keeps its platform-term summary and points at ADR-0007. No exporter or Drive client is added.

## SPEC-0012 — bounded list or user feed (specification only)

- Add `docs/specs/0012-bounded-list-or-user-feed.md`. It bounds one later read of either one list's posts or one user's posts. It does not choose which, and it adds no command, store, or network call.
- The endpoint, authorization scope, page size, and price are each marked "to be re-checked". SPEC-0000 points at this document. SPEC-0006 still covers the authenticated user's own posts.

## P4 fixture loop

- `loop-demo --fixture <json> --output <dir>` writes source Markdown, the offline theme file, AI findings, open uncertainties, and `next-seeds-v1.json`.
- A second pass in `next/` keeps only the uncertain ids. No X request and no paid model. See `docs/runbooks/p4-first-loop.md`.

## Offline PARA bookmark export

- Add `export --output <dir> [--full-text]`. It writes `kb-x-bookmark-<post id>-<YYYYMMDD>.md` and `exported-post-ids-v1.json`. A second run skips ids already in the ledger.
- The body keeps three headings: the poster's unverified claim, `【AI】解釈` as `not_generated`, and `【本人】判断：未記録`. Default text is 280 characters.
- Refuses `INDEX.md`, `keywords.md`, `open-loops.md`, and Context index names. No X or Google call.

## Digest sync without assistant credits

- ADR-0008 splits the three Drive digests. x-context and `rclone` can write and upload bookmark files. Narrative summaries, the weekly AI-news digest, and the daily AI-dev digest still need an assistant or another model.
- `scripts/drive_digest_sync.py --plan` prints an `rclone copy` and does not call Google, print a credential, or install a schedule. The source path is quoted for a POSIX shell.
- Issues #60 and #62 are not the digest path. #65 and PR #69 stay the one-time synthetic recovery reconciliation, not an uploader.

## Issue #80 — `--from-saved` batch

- `thread capture --from-saved` collects saved bookmarks that have no thread record yet, up to `--max-bookmarks` (default 5, max 25) and `--max-requests` (default 20, max 100).
- The cap uses the worst-case request count, so a run never starts a bookmark that could exceed it. The remainder is `not_attempted`.
- A 429 stops the batch with no retry. Bookmarks already saved stay saved.
- `--plan` prints one local estimate per selected bookmark and makes no request. `--only-missing` is the default selection. `--refresh-partial` re-collects bookmarks that already have a v2 thread. The two selection flags cannot be combined. `--post-id` cannot be combined with `--from-saved`.
- `--search-scope auto` collects each seed at the scope reserved for the cap. A lookup cannot turn a later seed from `none` into a search. Full-Archive searches in one batch stay at least 1.1 seconds apart, including the gap between bookmarks.

## Issue #80 — opt-in same-author thread collection (v2)

- Add an opt-in extension of `thread capture` (SPEC-0011). The bare stage-2 command still performs one Post Lookup and one Full-Archive Search page and still writes only `bookmark-threads-v1.json`.
- With `--search-scope`, `--max-walkup-requests`, `--max-search-pages`, `--seed`, or `--plan`, follow the bookmarked author's own `replied_to` posts in the same conversation. Do not collect other people's replies. Walk-up is at most 10 lookups (default 3). Search is at most 3 pages (default 1) of Recent Search or Full-Archive Search, with `sort_order=recency`, and Full-Archive pages are at least 1.1 seconds apart. There is no retry and no silent switch to the other search endpoint.
- `--search-scope auto` chooses from a `created_at` already on disk and the clock, before any request. `--plan` prints a worst-case request and cost estimate and does not use the network. A refused or spend-capped search keeps the walk-up. A rate limit keeps the previous v2 file.
- Persist by Post ID in a new `bookmark-threads-v2.json`. Posts already saved are not deleted. A contradictory `replied_to` link fails closed. v1 is imported once and then only read; a later change to v1 blocks the next v2 save. `bookmarks-v1.json` and the other sidecars are not modified.
- `context --include-saved-details` shows the v2 thread for a bookmark that has one, including position labels, completeness, and a note when Recent Search did not cover the whole conversation. A thread already shown for another bookmark in the same view is not repeated.
- Add synthetic fake-transport tests (`tests/test_bookmark_threads_v2.py`). Real X API calls, billing, and real local bookmark files are not exercised.
- Codex review on the first head: `auto` capture now uses a saved v1 `created_at` the same way `--plan` does; a later lookup can fill a blank `author_id` or `conversation_id`; one referenced post may be both a reply parent and a quote. Conflicting non-empty links are still rejected.

## Issue #83 — Windows `context` output as UTF-8 (Draft)

- `context` writes the process stdout as UTF-8 without BOM and with LF line endings, bypassing the locale encoding (e.g. cp932) and CRLF translation of a piped/redirected Windows stdout (SPEC-0010). Previously every `context` view failed with `UnicodeEncodeError` (traceback, exit 1) under cp932 because of the header's em dash.
- An injected `stdout`, a text-only `sys.stdout` replacement, the renderers, the stores and other commands' outputs are unchanged. No `--output-file` option.
- Output failures (no stdout, unencodable view, write or flush failure) exit 2. Writable stderr receives the fixed `error_category: output_error` diagnostic without data or exception text. Failed process stream descriptors are pointed at the null device so exit-time flushing does not re-raise, including when stdout and stderr share a closed pipe. Partial output of a failed run is not a valid result.
- README documents the Windows PowerShell 5.1 save procedure using `cmd.exe` for byte-preserving redirection and a quoted destination for profile paths containing spaces.
- Add synthetic tests (`tests/test_context_stdout_encoding.py`), including real subprocesses with `PYTHONIOENCODING=cp932`, separate and shared closed pipes, an unwritable stdout, and the PowerShell 5.1 save procedure with a space-containing profile path.

## AI theme file

- `themes --input <export dir> --output <new file>` groups `kb-x-bookmark-*.md` files. The default grouper is offline: the first hashtag, otherwise `unthemed`.
- The written file uses the knowledge-base frontmatter with `verification_status: unverified` and `approval_status: pending`. Its body is `## 【AI】テーマ` plus links to the source files. It does not copy post text or the owner-judgment section.
- Tests pass another grouper without a network call. No paid model runs in CI.

## Issue #77 — reference page capture quality (merged in PR #82)

- Technical (thread-page) extraction prefers GitHub-Gist-like file text: inside a `file` container, the file name (`gist-blob-name`) and the body region (`blob-wrapper` / `markdown-body`) in document order, each on its own line; line-number cells are excluded. Page/file actions and comments outside those regions are not collected; no UI word is deleted from text. The file candidate is used only if every outermost `file` container (including one with no recognized region) yielded body text and no region state was dropped by the 256-entry stack bound; otherwise (name only, partial or no recognition, deep nesting) the unchanged `main`/`article` → body fallback recovers the body. Each candidate is judged before adoption, so an empty or names-only `main`/`article` moves on to body; if no candidate holds more than file names the result is `no_extractable_text` (PR #82 L2 MAJOR-1 / MINOR-1 and re-review MAJOR-1). The class names are a hypothesis from public markup; the real Gist DOM was not compared.
- Separate the technical saved-text limit from the legacy one: 4096 → 65,536 characters (`page_capture.TECHNICAL_MAX_PAGE_TEXT`), worker output bound 32,768 → 402,496 bytes (6 JSON bytes per character for title + description + excerpt), checked in the worker, the parent and the `bookmark-thread-pages-v1.json` record validator. Same v1 sidecar and fields; stage-3 records stay valid. A build from before this change fails closed (`storage_error`) on a store holding an excerpt longer than 4096 characters. 16 MiB store cap and atomic replace unchanged.
- Separate display from storage: `context --include-saved-details` shows at most 4096 characters per thread page and adds an `Excerpt display: shortened (…)` line when the saved text continues. New `--full-page-text` (only with `--include-saved-details --post-id`) shows saved text in full, offline and read-only; 262,144 is the upper bound on the total excerpt characters shown across all pages (a page gets at most the remaining budget, then only source, state and `not_shown`; PR #82 L2 MAJOR-2). The stdout byte bound (fences, escaping, labels) is separate and unchanged. `Excerpt truncated` still means capture-time truncation. The thread section and legacy views are unchanged.
- Legacy `page capture`, the capture boundary (1 URL, 3 GETs, 8 s, 512 KiB, X API 0, X/`t.co` refusal) and other stores are unchanged.
- Merged in PR #82 (`048c144`). Real Gist re-capture (Q-6) PASSED with comparison-range constraints (PR #82 comment 7262426040); post-merge LOCAL CLOSEOUT PASS.
- Add 17 synthetic tests (`tests/test_reference_capture_quality.py`; 25 after the PR #82 L2 remediation, which also rewrote the multi-page budget test; 28 after the re-review remediation); two stage-3 truncation tests move their boundary to the technical limit and also check the full view. At the synthetic-test checkpoint, real Gist re-capture (Q-6), other real sites and owner data were NOT_RUN. The later Q-6 result is recorded above.

## Issue #77 stage 3 — one saved thread reference page (merged in PR #81)

- Add `page capture --post-id <bookmark> --source-post-id <saved Post> --url-index <0..49> --confirm-network-request` (SPEC-0009). It selects one URL already saved in that bookmark's `bookmark-threads-v1.json` record (thread Post or thread-related referenced Post). No arbitrary URL input, no X request, at most 1 URL / 3 HTTP GETs, no retry.
- Reuse `page_capture.capture_one` unchanged in its network boundary. Two new opt-in parameters, both off for the legacy path: `deny_x_hosts` refuses X/Twitter/`t.co` before DNS on the initial URL and every redirect hop, and `technical` selects a layout-preserving worker mode (keeps `pre`/Gist code line breaks and indentation, prefers `main`/`article`, reports `excerpt_truncated`). Size, time and character limits are unchanged.
- Persist results to a separate subject-bound `bookmark-thread-pages-v1.json` (key `<bookmark>:<source post>:<url index>`). It reuses the existing atomic replace, now factored as `page_capture.atomic_replace`; the legacy `page_capture.save` behavior is unchanged. No other store is modified.
- Show saved thread pages in `context --include-saved-details`. When the current thread record no longer has the same URL (or no thread record exists), only `stale_reference` is shown. With `--post-id` the section is bounded by its saved records; without `--post-id` the 256 KiB cap is unchanged.
- Legacy `page capture` keeps URL index 0..19 with default 0 and its outputs. Duplicate occurrences of a source Post with different URLs are rejected as ambiguous before any network access.
- Add 19 synthetic tests (`tests/test_thread_page_capture.py`). A real Gist capture, real sites, owner data and Windows qualification are NOT_RUN.
- Remediate independent L2 review 6096552383 (at `2ea14a5`), new path only:
  - M-1: blank lines, empty Gist code cells and tab indentation are kept in the saved excerpt and in the Markdown.
  - M-2: untrusted thread-page fields (URLs, title, description, excerpt) are shown literally in backtick-fenced blocks longer than any backtick run in the value, so Markdown/HTML is not interpreted and the value cannot close the fence. The `--post-id` section bound becomes 8x record bytes (6x escaping + 2x fences) + labels; the no-`--post-id` 256 KiB cap is unchanged.
  - m-1: a redirect to X/`t.co` returned by the last allowed GET is `blocked_target`, not `redirect_limit` (decided locally; no extra request).
  - m-2: the network-observed final URL is shown also for `http_error` and other non-captured states.
  - Add 7 synthetic tests (26 in total), including a 50-record worst-case output-bound check.
- Remediate the remaining M-1 from independent L2 delta re-review 6096632061 (at `e6f5cd9`): the technical `_layout` no longer strips newlines in preformatted blocks or from the whole excerpt, so leading and trailing blank code lines (in `pre` and Gist-style empty code cells) are kept in the saved excerpt and the Markdown fence, and they count toward the 4096-character `excerpt_truncated` boundary. Ordinary text is still whitespace-normalized. Add 3 synthetic tests (29 in total).

## Issue #77 stage 2 — bookmark-anchored same-author thread collection (merged in PR #79)

- Add `thread capture --post-id <id> --confirm-network-request [--max-results 10..100]` reusing existing official X API transport/error handling and `X_CONTEXT_BEARER_TOKEN` (App-Only) authentication.
- For one explicitly selected local bookmark (following a saved `quoted` reference when present in `bookmark-enrichment-v1.json`, otherwise anchoring directly on the bookmarked Post), run at most one `GET /2/tweets/{id}` detail lookup (`post.fields=conversation_id,created_at,entities`, `expansions=author_id,referenced_posts`, `user.fields=username`) and at most one page of `GET /2/tweets/search/all` (`query=conversation_id:<id> from:<username> -is:retweet`, default `max_results=20`, explicit `start_time` set to root `created_at` when known, else fallback `2006-03-21T00:00:00Z`; whether omitting `start_time` defaults to 30 days and whether `2006-03-21T00:00:00Z` is accepted by the live API are unconfirmed live-smoke verification items).
- Reconstruct the connected same-author `replied_to` ancestor/continuation chain using already-fetched search results and `includes` with zero extra API requests, keeping quoted/external-replied-to Posts separated with explicit provenance, and persist atomically to `bookmark-threads-v1.json` without modifying `bookmarks-v1.json` or `bookmark-enrichment-v1.json`.
- Remediate independent L2 MAJOR M-1: distinguish unlinked same-author search posts whose `replied_to` chain terminates at a missing/unverified parent from proven non-thread exclusions (such as replies to another author in `includes`), record `unverified_unlinked_count` and `unverified_missing_parent_ids`, mark `completeness` partial (`partial_missing_parent` / `partial_truncated_and_missing_parent`) without claiming continuation, and preserve these states across save, reload, and Markdown display.
- Extend opt-in `context --include-saved-details [--post-id <id>]` to display saved same-author threads, URLs, truncation/missing-parent/unverified-unlinked/root/no-results states, and escaped untrusted quotations while leaving plain `context` and AC-5 sidecar outputs unchanged when no thread record exists.
- Remediate second owner-device live UAT findings (synthetic tests only): (1) the one bounded search page was filled by the thread author's later replies to third parties, so earlier same-author continuations were not returned; the search query is now `conversation_id:<id> from:<username> to:<username> -is:retweet`, limiting results to the author's self-replies while the non-reply conversation root is still kept via Post Lookup or search `includes` (same-author, conversation and `replied_to` validation, the 2-GET / 20-result / 1-page / no-retry bounds and M-1 missing/truncated states are unchanged); (2) long-form Post text was cut at the standard text length; `post.fields` now also requests `note_post` (current OpenAPI name; the data dictionary still says `note_tweet`, so either response key is accepted), a valid long-form note text is preferred, its `entities.urls` are merged after the normal URL entities, and each saved thread/referenced Post records `text_source` (`note_post`, `post_text`, `post_text_note_invalid`). Records saved before this change remain readable without migration and are shown as `legacy_not_recorded`. Live acceptance of `note_post` and of `to:` matching self-replies remain live-smoke verification items.
- Remediate independent L2 MAJOR M-2 (`#issuecomment-7161565558` at `ab5de36`): a correctly saved long-form thread (e.g. 4 Posts x 24,000 Japanese characters, ~291 KB of Markdown) failed the whole `context --include-saved-details --post-id <id>` view with `storage_error` because of the 256 KiB combined cap. For an explicit `--post-id` selection the saved thread section is now rendered in full and bounded by the saved record itself (at most 6x its canonical JSON bytes for worst-case display escaping, plus fixed per-entry labels; the record is within the 16 MiB thread store and 200+200 Post limits) instead of 256 KiB; exceeding that derived bound fails closed, never truncates. The non-thread part of the output keeps the 256 KiB cap; views without `--post-id`, plain `context`, and AC-5 outputs without a thread record are unchanged. Storage format, request bounds and network behavior are unchanged.
- Add synthetic fake-transport tests covering quoted seeds, mid-thread seeds, zero-result searches, truncated pagination/ancestor missing parents, descendant missing-parent detection and proven third-party reply distinction, fetched `includes` resolution without extra requests, save/reload/Markdown state consistency, external references, local fail-closed guards, search API errors, and corrupt/mismatched sidecar isolation. Real X API calls, billing, and real local data writes remain NOT_RUN.


## Issue #77 — render previously saved referenced X posts (Draft)

- Show already-saved X reference type, ID-derived source URL, included Post text and missing-text state alongside the bookmarked Post in opt-in combined Markdown.
- Reuse the existing validated enrichment sidecar; no X/Web reads, local writes, credential access, new storage or AI value assessment.
- Add one ordinary quoted-Post regression that checks offline output, escaped untrusted text and original file bytes.


## Issue #64 AC-5 — opt-in combined, source-grounded Markdown (synthetic-only Draft)

- Add `context --include-saved-details` to read and join existing local bookmark, X-metadata, captured-page and image manifests; preserve plain `context` and `bookmarks-v1.json` unchanged.
- Label original Post quotations, X-supplied short/expanded URLs, captured page source/URL/status/time and locally SHA-256-verified image paths distinctly; absent, failed or stale source links do not become verified facts.
- Keep owner notes and AI annotations explicitly unrecorded/ungenerated. No new storage, retrieval, external communication, model service or implicit write is added.
- Golden, immutability, missing/corrupt asset, stale-reference and no-network/credential tests are synthetic only. Actual X/site access, real-data AI transfer and Windows UAT require separate approval.
- Prior PR #75 merged SPEC-0000 product-direction realignment as documentation only; that merge did not deliver autonomous research or actual use.


## Issue #64 AC-3 — one selected saved-Post thumbnail (Draft; synthetic-only)

- Reuse AC-1 included-media provenance to select exactly one image, and AC-2's public-IP, pinned TLS, redirects and shared network deadline. No implicit image/HTML traversal or authenticated X/Google API request.
- Accept PNG/JPEG/WebP with matching signatures up to 512 KiB. Save content-addressed image bytes and an independently versioned local manifest with relative path, MIME, SHA-256, byte size, source URL/field, final URL and stable result state.
- Emit an AC-3-only relative Markdown image link after local hash/size/signature readback, or a status without an image link when missing or mismatched. Full combined Markdown remains AC-5.
- Synthetic-only test coverage includes source selection, failures, storage immutability, failed-write cleanup, stale manifest, symlinks and asset verification. Real HTTP, actual X bookmarks and owner-machine live writes are NOT_RUN and separately gated.

## Issue #64 AC-2 — one selected external HTML page (2026-11-10; Draft)

- After independent L2 found uninterruptible HTMLParser EOF parsing (26–31 s on 512 KiB malformed input), extract HTML in a short-lived isolated Python subprocess. The parent kills it at the shared monotonic deadline and validates bounded JSON output; no new dependency, external request, or credential inheritance. Real Windows qualification remains NOT_RUN.

- Add explicit, bounded `page capture` route selecting one stored URL by Post ID/index, with no X or Google access. No actual network use in development.
- Enforce public DNS/IP pinning through connection, capped redirects/body with a shared monotonic deadline (OS DNS lookup caveat), and deterministic HTML title, description and excerpt extraction. Save success or stable failure state in an independent versioned local sidecar.
- Add synthetic HTTP and local-store tests including blocked IP, private redirect, HTTP errors, oversized data, race/corruption boundaries and unchanged original bookmark bytes.
- This change is not AC-3 image download, AC-5 Markdown, or real provider/Windows validation.

## Issue #67 — explicit authentication while publication is pending (2026-10-23)

- Dispatch approved `login` before constructing publication State. Pending,
  missing or malformed registry state no longer blocks explicit authentication;
  registry bytes/history remain untouched.
- Preserve login argument/reauthorization guards and the pending/invalid-state
  barriers for sandbox initialization and publish preview/apply before auth/API.
- Add synthetic consent, state-isolation, credential-protection and zero-effect
  regressions. No real Google access or permission to publish/recover is added.

## Issue #65 / PR #66 — review F1/F3/F7 remediation (2026-10-20)

- Parse and hash the same bounded captured sidecar bytes with duplicate-key/NaN
  rejection; reject any encoding different from the unchanged Journal writer.
  An overridable Journal.load cannot supply evidence for unrelated file bytes.
- Return a safe uncertain status for every ordinary exception in the exclusive
  claim/write phase, without throwing filesystem I/O in the error handler.
- Add synthetic collision/metadata/CURRENT/no-auth/network/GET-only tripwires,
  bounded capture drift, exact reentry and targeted persistence fault tests.
- Retain strict historical revision equality and document its human stop rule.
  Clarify future caller identity, locking, full source binding, budget and owner
  approval duties. No live caller, provider access or authority expansion.

## Issue #65 / Draft PR #66 — fake-only completed-recovery reconciliation

- Add an injected, incident-specific local inspector for the exact 29-event
  first-create sidecar and original one-C001/two-pending v1 registry.
- Verify six app-visible private native Docs, immutable receipts, revisions,
  baseline bodies and canonical CURRENT without title adoption or remote writes.
- Derive a deterministic full six-ID v1 registry projection; bind plans to
  original raw bytes, sidecar bytes, remote snapshots, baseline, caller label
  and running reconciler source bytes.
- Add explicit Gate W owner path/hash/read-permission checks, an exclusive
  byte-exact backup at a registry-derived, fixed claim path and one atomic registry replace. Ambiguous persistence
  stops without retry or rollback; ordinary publish is never invoked.
- Add fake-only RED/GREEN tests, mutation/race and persistence fault checks.
  No owner credential, actual registry/sidecar, live Google/X or publisher
  operation is invoked. Gate R/W live qualification remains separate.


## Issue #62 / PR #63 - first-create recovery executor

- Add an injected, explicitly approved baseline-only continuation from the exact
  registered-empty-C001/no-CURRENT state. Preserve C001 ID with revision-conditional
  text, verify four remaining records and write CURRENT last.
- Preserve the original registry/pending and use a bounded exclusive append-only
  sidecar for original history, intent, returned IDs, verified receipts and final
  manifest. Any ambiguity stops; existing sidecars block re-entry. Ordinary publish
  remains blocked, including after recovery, until separate reconciliation.
- Add fake request/save fault injection and local synthetic persistence tests.
  No live use, credential access, automatic retry or generic recovery is included.

## Issue #62 / PR #63 - native tab IDs and partial first-create design

- Validate Google Docs tab IDs separately, including observed t.0, while retaining
  strict Drive ID/HTTP path checks. Use provider-shaped native response regressions
  and t.0 in the existing fake publication flows.
- Add an injected read-only inspector for the exact registered-empty-C001 pending
  state. Preserve the normal pending stop before auth/network. Document proposed
  owner-gated same-ID recovery with retained history and CURRENT completion last;
  no recovery write executor or live retry is included.

## Issue #62 / PR #63 — Google OAuth callback issuer

- Accept the RFC 9207 `iss` callback key only with the exact Google issuer
  `https://accounts.google.com`. Require issuer presence because Google declares
  support; reject missing/empty/altered values before exchange or credential save.
- Reject every duplicate decoded key and unknown key, including empty/bare
  parameters. Preserve state/code, fixed endpoints, PKCE, timeout and safe errors.
- Add fictional Google-shaped callback regressions. Real Google login retry and
  authenticated Drive publishing remain unperformed by this correction.

## Issue #62 / PR #63 — Desktop OAuth metadata compatibility

- Accept Google's exact legacy and v2 `installed.auth_uri` metadata URLs so
  downloaded Desktop client JSON can pass local validation. Actual browser
  authorization stays fixed to v2; token URI validation stays exact.
- Reject altered/non-Google URLs and malformed metadata before authorization
  effects. Fictional JSON and fake bootstrap regressions cover the correction;
  live Google authentication and publishing remain unqualified.

## Issue #60 — synthetic connected transport boundary

- Added a small injected adapter for verified generated SPEC-0008 fixtures,
  exact sandbox/owner-only metadata, complete all-type inventory, immutable
  sentinel exclusion, faithful CRLF canonicalization and journaled empty-root
  staging followed by verified move before text insertion.
- Preserved existing CURRENT-last/stable-ID/no-op/withdrawal behavior and the
  disconnected CLI. No Python authentication setup or live-publication claim;
  current connected-tool inventory and bridge limitations remain blockers.

## SPEC-0008 synthetic shared context — Issue #58

- Add a standalone offline mode for reviewed fictional fixtures: preview,
  deterministic JSON/Markdown/manifest generation, no-op updates, verification
  and explicit withdrawal tombstones; reject arbitrary files/content.
- Add a tiny injectable native-Doc publisher and in-memory fake with stable
  identities, restricted-sandbox validation, per-record readback and index-last
  completion. Live Drive publishing remains unavailable; real-data sharing and
  X/OAuth integration are outside this slice.

Record meaningful semantic changes. This is not a duplicate commit log.

For each entry, prefer:

- what goal or behavior changed;
- why it changed;
- what safety/authority boundary changed or stayed the same;
- the related Issue/PR/ADR;
- validation status when material.

Do not copy long implementation chronology that already exists in Git/PR history.

## Unreleased

### Explicit bookmark local persistence (Issue #53 / Draft PR #54, published implementation)

- Added `bookmarks save` over the existing FR-003 one-page acquisition. Plain `bookmarks` remains non-persistent. The fixed `%LOCALAPPDATA%/x-context/data/bookmarks-v1.json` is UTF-8 plaintext, accepts one subject, merges by Post ID, preserves first observation/creation time and advances latest observation/text. A missing item in a later page never causes deletion.
- Configuration and existing-store validation precede credential/provider work. The complete validated image is written to a same-directory temporary file, compared against the final observed store snapshot, replaced whole, and verified by exact-byte readback before canonical stdout. Pre-effect failure preserves the prior store; post-replacement failure reports that persistence may have occurred without rollback. This remains single-writer, with no after-read/ABA guarantee or encryption claim.
- Review `5475286240` was remediated in published head `b1722b006747541b2dc03868d09e0de7560b5224`: `storage_error` exits 2; `subject_mismatch` and provider/read exit behavior are preserved. Exact-head `project-ci` (38034013823) / `policy-check` (38034013793) succeeded (Linux: 291 tests, one platform skip). PR comment `6095150524` records an operator-provided independent L2 result at that head: no CRITICAL/MAJOR, five MINORs. The current uncommitted batch adds existing-directory LOCALAPPDATA preflight, synthetic repository-marker regressions and README disclosures, and updates current status. Historical pre-commit RED/GREEN and reported Windows 291/291 evidence remain unchanged in `docs/verification/issue-53-local-red-green.md`. Local validation passed 27 bookmark-store / 293 total tests without skips; a markerless archive passed 293 tests and baseline with all 100 source-file hashes/inventory unchanged. Publication, new exact-head CI, independent delta-L2, final PR-body sync and human Ready/merge remain pending; no real X/private-data qualification was performed.

### Authenticated own-post read (Issue #45 / PR #46, merged)

- Added `posts [--max-results n] [--page-token opaque]` through the existing authenticated collection pipeline. Only the subject resolved by `/2/users/me` can target `/2/users/{subject-id}/tweets`; `exclude=retweets` is mandatory, with replies and quote posts eligible and no fields/expansions. The canonical operation is `posts`, page size defaults to 25 with range 5..100, and each invocation fetches at most one tweets page.
- Preserved credential lifecycle, local validation before credential load/refresh, redaction, and no default payload persistence. Bookmarks/likes retain 1..100. The shared collection parser rejects control-bearing provider continuations; failed credential refresh is now counted once in collection diagnostics, with a bookmarks/likes regression for HTTP and transport failures.
- Independent RED source review preceded implementation. The 23 test contracts were preserved, with 16 assertion hardenings across two test files to prevent private payloads in failing unittest output. Codex-reported local Windows Python 3.12.14 evidence is 225/225 PASS with no skips, including real-DPAPI synthetic coverage; local baseline and policy compilation passed. Implementation commit `6bd45ed26584994825228265317c1946e1d6cf11` was independently reviewed, with hosted `project-ci` (37267450298) and `policy-check` (37267450322) successful at that SHA. The subsequent docs-only final head `b14f79861eec52200c17abee41afef1c4e95fe11` also passed exact-head checks. Human-merged PR #46 as `9cda4bfae282dad52bc58c41773065c5e9f973b4`; Issue #45 closed and exact merge-push CI succeeded (37268993842 / 37268993881). Real X/provider qualification remains unperformed.

### Scoped non-destructive closeout with foreign-owned worktrees (Issue #47 / PR #48, merged)

- The first real PR #46 local closeout failed closed before canonical synchronization because strict worktree enumeration probed seven unrelated Administrator-owned entries and received Git `dubious ownership`. The fix scopes non-destructive registry inspection and validates all relevant targets before canonical ff-only; destructive cleanup continues to use its pre-existing strict safeguards, with no ownership/trust override or deletion.
- Codex-reported Windows local validation passed 266/266 tests (41 new); PR #48's hosted head checks passed. PR #48 merged as `91a2133b64c71727d34718c5c2b315ec615ec7b2`, Issue #47 closed, and merge-commit push CI passed (37279890100 / 37279890006). Subsequent operator-supplied PowerShell transcripts reported non-destructive closeout PASS for PR #48 and PR #46 and local verifier PASS at clean canonical `main == origin/main`; this local execution was not independently performed by Chat. No live X API test was performed.

### Authenticated own-post read (specification only)

- Issue #42 / PR #43 specified the authenticated subject's own read-only posts through official `GET /2/users/me` followed by `GET /2/users/{subject-id}/tweets` with `exclude=retweets`, including replies and quote posts but no reposts, expansions, arbitrary user selection, fetch-all, or other scopes. SPEC-0006 fixes Requirement and AC-OWNPOST-001..007; SPEC-0001 adds canonical `operation=posts`, and TEST_MATRIX records the acceptance-test plan.
- The contract reuses existing credential lifecycle / authenticated-subject binding, canonical envelope, error/accounting, and privacy protections. Posts use bounded single-page pagination (default 25, range 5..100), opaque explicit tokens, local invalid-input rejection before credential resolution, and no default private-post persistence or retained secret/payload evidence. PR #43 head `dd28edb9dc32c90a8a51235f7e557648a76645cf` passed hosted `project-ci` / `policy-check`, and merged as `7ca8549d1622c930986d23c12eca5eb2cd85f778`. No command/provider implementation or test bodies were added; implementation remains a separate test-first workstream.

### Authoritative post-merge closeout

- Issue #38 / PR #39 added `python scripts/post_merge_closeout.py --pr <number> --repository owner/repo` so post-merge closeout no longer depends on manually copied PR-head or merge-commit SHAs. The command derives merged PR state, exact head/merge SHAs, closing-Issue state, and required merge-commit `push` workflow evidence through authenticated GitHub CLI reads, binds those facts to the configured repository remote, and fails closed on missing, malformed, contradictory, pending, or unsuccessful evidence.
- The command refreshes only the canonical remote branch, proves the authoritative merge commit is contained in that fresh branch, and synchronizes the canonical worktree only with `git merge --ff-only`. It then reuses `verify_local_closeout.py`, revalidates GitHub closing-Issue/CI evidence before final PASS, and inventories matching PR worktrees without deleting or switching them. `post_merge_cleanup.py` remains a separate destructive authority boundary.
- This workstream was prompted by the PR #37 closeout incident where an unreplaced merge-SHA placeholder reached Git and correctly failed with a non-zero exit. SPEC-0005 therefore makes native exit status authoritative while retaining diagnostics, rejects malformed SHAs before Git, and redacts HTTPS GitHub remote userinfo from surfaced native output. Requirement/AC and tests preceded implementation; exact-head validation remains pending before the human Ready gate.

- PR #39 merged as `62b61978676d30158db740ff61aba917114bc738`; merge-commit `project-ci` / `policy-check` passed and Issue #38 closed. The first real PR #39 dogfood then failed closed before canonical synchronization because GitHub CLI `closingIssuesReferences` does not include nested Issue state. Issue #40 / PR #41 corrected this by treating those objects as references and reading each Issue's current state separately with `gh issue view --json number,state`; cross-repository closing Issues are checked in the repository GitHub reports, while cross-repository PRs remain unsupported. PR #41 merged as `f6d0335ffefea882e8f3cecf2b7911892ecb1a65`.

### End-user OAuth bootstrap CLI

- Issue #36 / PR #37 added `python -m x_context auth login` as the bounded end-user composition of the existing native/public-client Authorization Code + PKCE acquisition and DPAPI-backed lifecycle persistence boundaries. Configuration is non-secret `X_CONTEXT_OAUTH_CLIENT_ID` plus exact registered `X_CONTEXT_OAUTH_REDIRECT_URI`; the command accepts no token, code, state, verifier, client-secret, or scope argument and performs no X content read.
- The command requests only the existing P0 read scopes plus `offline.access`, resolves a supported secure store before browser launch, and persists only after the normalized result contains both a refresh token and positive expiry duration. Missing lifecycle metadata fails closed rather than fabricating token lifetime or silently downgrading to an unmanaged/non-refreshable credential. `X_CONTEXT_USER_ACCESS_TOKEN` remains an explicit unmanaged compatibility/recovery override and is never imported into managed storage.
- Final Windows exact-head validation on PR head `71248c4558e5bedd5e15e6549d5cfe55c3057995` passed 175 tests including the real DPAPI synthetic integration test, plus `git diff --check` and clean verification-worktree removal. PR #37 merged as `45d4347fd7caa1d1232cd7a7a306396eb4c5d301`; merge-commit `project-ci` / `policy-check` both passed, Issue #36 closed, and canonical local `main` was fast-forwarded cleanly to the merge commit with local closeout PASS. Real browser/provider login qualification remains separately human-gated.

### Credential lifecycle

- Issue #32 / PR #33 added a lifecycle-managed user-context credential path for bookmarks/likes without expanding the existing read-only authority. ADR-0005 selects one versioned per-user credential envelope protected by Windows DPAPI `CurrentUser`; the complete protected envelope is atomically replaced as one unit. OAuth acquisition remains non-persistent by default, `X_CONTEXT_USER_ACCESS_TOKEN` remains an explicit unmanaged compatibility/recovery override, and `X_CONTEXT_BEARER_TOKEN` remains app-only rather than a user-context fallback.
- Known expiry uses a 300-second refresh-before-use safety window and each resolution performs at most one official public-client refresh. A refresh result is accepted only when it supplies both a safe access token and replacement refresh token; omission fails closed and preserves the previously committed state rather than assuming undocumented old-token reuse. Local deletion and provider single-token revoke remain distinct; revoke prefers the refresh token when present but does not claim complete provider logout or token-family invalidation.
- Adversarial review found and remediated a network-ordering regression where invalid collection CLI input could trigger credential refresh before `max-results` / page-token validation. Collection-local invalid input now fails before credential resolution, with regression tests proving zero OAuth and zero X API requests even when the stored credential is due for refresh.
- L2 review additionally found that the initial DPAPI tests exercised only injected fake protect/unprotect functions. The merged work includes a Windows-only synthetic integration test that calls the real DPAPI boundary, verifies round-trip behavior, confirms plaintext token sentinels are absent from the durable protected file, and deletes the temporary credential. Non-Windows hosted CI skips that platform test by design.
- Final Windows exact-head validation on PR head `54c4e762cc857c159ef6a3d30a11e339f91d8c28` passed 163 tests, including the real Windows DPAPI integration test, plus `git diff --check`, clean verification-worktree removal, and `FINAL_RESULT=PASS`. PR #33 merged as `d98d04be9c4ea82ababe7cb6b16a85e3b1dc240f`; post-merge `project-ci` and `policy-check` both passed. Real-provider refresh/revoke remains separately human-gated.

### OAuth 2.0 Authorization Code + PKCE acquisition

- Issue #23 adds a native/public-client OAuth acquisition boundary using only the official X authorization and token endpoints. Each bounded attempt generates fresh independent state and PKCE verifier material, requires S256, binds a fixed registered IPv4 loopback callback before launching the external system browser, accepts only the configured callback path/state, and performs at most one authorization-code exchange.
- The acquisition result is secret-bearing and in-memory only. Client secret use, write scopes, OAuth 1.0a/unofficial/browser-cookie fallback, automatic retry/relaunch, token persistence, clipboard/environment export, refresh lifecycle assumptions, and changes to the existing `X_CONTEXT_USER_ACCESS_TOKEN` collection source remain out of scope. `offline.access` is requested only by explicit refresh-capable acquisition, and unexpected refresh authority fails closed.
- Security remediation additionally hides the state-bearing authorization URL from object repr and prevents unrelated loopback requests such as `/favicon.ico` from terminating the callback listener. Authoritative exact-head validation on implementation head `f1205d11625cfa4d15d318067b5615292abe6c62` passed all 139 tests, `git diff --check`, clean verification worktree removal, and clean/synchronized canonical `main`. Real OAuth/browser qualification remains unperformed and human-gated.

### FR-004 bounded liked-post CLI

- Issue #21 adds `likes [--max-results 1..100] [--page-token ...]`, defaulting to 25 and at most one official GET liked_tweets collection request. Only `X_CONTEXT_USER_ACCESS_TOKEN` supplies authority; each invocation first resolves `/2/users/me` and binds the exact subject. No app-only fallback or target-user argument is accepted.
- A small shared collection helper reuses the FR-003 validation, transport, canonical normalization, and error/accounting flow. The bookmarks public helper/result type and observable behavior are preserved. Likes output uses the existing Post representation and subject provenance; completeness depends only on provider continuation. Shared diagnostics retain separate endpoint rates and omit private contents, credentials, arbitrary headers, and page-token values. No default persistence, mutations, retries, or automatic pagination are added.
- TEST_MATRIX and failing FR-004 contract/security tests preceded product changes in a separate test commit. Initial fake-transport validation passed 18 FR-004 and 115 total tests. Final exact-head validation/review is recorded separately; real X qualification remains unverified because this task prohibits live credentials and reads.

### FR-003 bounded bookmarks CLI

- Issue #19 adds `bookmarks [--max-results 1..100] [--page-token ...]`, defaulting to 25 and one collection request. Each invocation resolves `/2/users/me` with only `X_CONTEXT_USER_ACCESS_TOKEN` and passes its exact ID through the shared binding guard before official GET bookmarks lookup. No app-only fallback or target-user argument is accepted.
- Canonical bookmarks output carries minimal authenticated subject provenance, existing Post id/text fields, and explicit continuation/completeness. Payloads are returned without default persistence. Diagnostics count both provider attempts and keep safe rate metadata separate by endpoint; private Post fields, request URLs, raw responses, and continuation values are excluded from repr/diagnostics. The bookmarks transport refuses redirects and transport exceptions are reduced to stable conservative errors.
- TEST_MATRIX and failing contract/security tests preceded production changes. Fake-transport validation covers 14 FR-003 test methods plus existing regressions. Live qualification is unverified because this task prohibits live credentials. OAuth ceremony, storage, likes, mutations, arbitrary targets, and automatic pagination remain deferred.

### Authenticated subject boundary

- Began Issue #11 as the shared identity boundary required before FR-003 bookmarks and FR-004 likes. Authenticated subject resolution uses only the official `GET /2/users/me` endpoint with an explicit user-context access token and does not fall back to the app-only `X_CONTEXT_BEARER_TOKEN`. The domain contract retains only an ASCII-decimal user ID plus optional username, exposes only allow-listed rate metadata and provider-request accounting outside canonical JSON, and fails closed for malformed or contradictory success payloads, ambiguous provider states, and transport failures. `bind_collection_subject(...)` permits only exact equality with the resolved subject and rejects invalid or different targets locally before any future collection request. No bookmarks/likes payload retrieval, OAuth browser ceremony, token persistence, write authority, arbitrary-user collection access, or unofficial fallback is introduced. See Issue #11.

### Validation log encoding

- Issue #16 hardens the authoritative Windows PowerShell 5.1 validation runner so durable evidence is written explicitly as UTF-8 rather than appended through `Tee-Object`, avoiding NUL-interleaved/mixed-encoding logs observed during Issue #11 remediation. Native command output still remains visible while exit status continues to come from the native process, workspace/final-state fail-closed checks are unchanged, and failed diagnostic worktrees are still never force-removed. A non-ASCII UTF-8 probe is recorded in authoritative logs so the encoding contract can be verified from exact-head evidence. See Issue #16.

### FR-006 `read` CLI

- Began Issue #9 as the first CLI composition slice after FR-001, FR-005, and FR-002. The logical `x-context read <x-status-url>` interface accepts only a supported status URL; direct Post-ID input is intentionally rejected and the app-only Bearer Token is supplied only through `X_CONTEXT_BEARER_TOKEN`, not a CLI argument. Successful stdout is canonical JSON only, while human-readable NFR-005 usage diagnostics remain on stderr and report operation, provider-request count, returned-item count, continuation state, and only allow-listed rate metadata when present. Exit codes are deliberately grouped as `0` success, `2` local/parser/input/configuration failure, and `3` provider/read failure while stable error categories provide the finer cause. Local URL/provider-ID/credential rejection remains zero-request, provider transport attempts are counted, raw provider bodies/arbitrary headers/credential material are not exposed, and transport exception chaining is suppressed. The existing `lookup_post(...) -> CanonicalEnvelope` behavior remains compatible through a diagnostic-aware wrapper rather than adding provider metadata to the canonical schema. No OAuth user flow, authenticated-subject binding, bookmarks/likes, optional canonical expansion fields, persistence, pricing/cap enforcement, or unofficial fallback is introduced. Exact-head validation on `735f9c55fed0a1276a6ed1dbb12787fc8a91b361` passed all 45 FR-001/FR-002/FR-005/FR-006 tests, matched the expected SHA, returned `git diff --check` exit 0, and had a clean worktree; this CHANGELOG-only update moves the head, so final exact-head confirmation remains required before human Ready consideration. See Issue #9.

### FR-002 official single-Post lookup

- Began Issue #7 as the provider slice after FR-005. The implementation uses only the documented official `GET https://api.x.com/2/tweets/{id}` endpoint with an app-only Bearer Token and requests no optional `post.fields` or `expansions`; only provider `data.id` and `data.text` are normalized into the existing canonical `read` envelope. Provider-compatible Post IDs are checked against the current official 1..19 ASCII-decimal path contract before network access. Stable failure categories distinguish authentication, authorization, unavailable resources, short-window rate limits, safely identified usage caps, configuration/input failures, and conservative provider failures. Raw provider payloads and credential material are not exposed through the canonical model or normal error text; Authorization-bearing request headers are excluded from dataclass `repr`, transport exception chaining is suppressed, and CR/LF-bearing Bearer values are rejected before transport. Current rate limits, prices, monthly caps, and Owned Read qualification remain external facts rather than hard-coded behavior; the currently conflicting official monthly-cap figures are recorded as an external documentation risk rather than resolved by implementation. FR-006 CLI, OAuth user flows, authenticated-subject binding, bookmarks/likes, and optional canonical expansion fields remain out of scope. See Issue #7.

### FR-005 canonical `read` schema

- Began Issue #5 as a separate local-only slice before FR-002 network/provider work. Added the minimum canonical successful-`read` model: `schema_version = "1"`, `source = "x"`, `operation = "read"`, UTC `retrieved_at`, `subject = null`, explicit page metadata, and post items containing normalized numeric `id` plus `text`. Optional expansion-backed fields are not fabricated before official provider behavior is verified; their omission means unrequested/unresolved/not represented, not known-empty. Raw/provider response passthrough and credential-shaped constructor fields are not part of the model, and `page.complete = true` with a non-null continuation token is rejected. TEST_MATRIX now names the Issue #5 contract tests and explicitly leaves collection-side FR-005 completion for later authenticated workstreams. Operator checkout validation on exact implementation head `bc2a6870fba813ada37589d1451777fa375ff081` passed 14 tests total (6 FR-001 regressions + 8 FR-005), `git diff --check` returned 0, and the worktree was clean/synchronized; because this documentation-only evidence update moves the PR head, one final exact-head revalidation remains before human Ready consideration. No X API, OAuth, private-data read, persistence, external write, pricing, or unofficial fallback behavior is introduced. See Issue #5 and PR #6.

### FR-001 URL parsing

- Began the first post-spec implementation slice under Issue #3: strict local extraction of numeric post IDs from the accepted HTTPS X/Twitter status URL families. The implementation uses only Python standard-library URL parsing, rejects foreign/lookalike hosts, non-HTTPS schemes, userinfo, explicit ports, malformed/non-numeric status paths, and extra path segments, while ignoring query/fragment data for ID extraction. Added FR-001 acceptance/adversarial unit tests including a socket-connect guard proving invalid-input handling remains local. No X API, OAuth, private-data, persistence, or external-write behavior is introduced. Local test evidence is still required before the slice is treated as validated.

### x-context bootstrap

- Independent review found that the authenticated bookmark/like contract did not mechanically bind provider target identity to the currently authenticated user. SPEC-0001/TEST_MATRIX now require authenticated-subject derivation/verification, fail-closed same-subject enforcement before collection access, no arbitrary target-user CLI argument, `subject_mismatch`, minimal subject provenance in canonical collection output, and exclusion of opaque continuation tokens from diagnostics/evidence. No additional MAJOR specification defect was identified after remediation. See Review-0002 and Issue #1.
- Adversarial review of SPEC-0000/SPEC-0001 exposed two material MVP gaps and one provenance gap: collection commands had no explicit continuation contract or bound against implicit fetch-all behavior, usage/cost observability was non-normative and lacked a stable usage-blocked error, and canonical output lacked retrieval time. SPEC-0001/TEST_MATRIX now require one-page bookmark/like reads, explicit continuation tokens, default 25 / product cap 100, no P0 `--all`, normative non-secret usage diagnostics, a stable `usage_blocked` category, and UTC `retrieved_at`. Exact X prices and Owned Read economics remain external facts rather than hard-coded product constants. See Review-0001 and Issue #1.
- Added SPEC-0000 as a product-scope/capability map so the user's broader read-only X context goal remains explicit above the narrow MVP. P0 remains arbitrary post read, bookmarks, and likes; P1 preserves candidate reads for own posts, mentions, followers/following, list relationships, blocks, and mutes; P2/P3 preserve knowledge-ingestion and AI-context directions. Capabilities in SPEC-0000 are candidates rather than implementation authorization, and write operations/unofficial fallback remain outside the intended direction unless a later product decision explicitly changes that boundary. See Issue #1 and SPEC-0000.
- Established the initial spec-driven MVP boundary before product implementation: arbitrary X post read, authenticated bookmarks, and authenticated liked-post reads through the official X API only. Added canonical JSON/error/CLI contracts, requirement-to-test traceability, explicit fail-closed behavior with no scraping/internal-GraphQL/browser-cookie fallback, read-only authorization boundaries, private-activity handling, and project risk/authority metadata. No product code or X write authority is introduced by this change. See Issue #1, SPEC-0001, ADR-0003, and ADR-0004.

### Baseline

- Initial project scaffold from oimus AI Development Starter v0.5.
- Hardened the template policy workflow after the first real template-generation smoke: checkout credentials are no longer persisted, PR policy checks validate the actual proposed head instead of GitHub's synthetic merge commit, generated-repo setup failures now give state-aware next steps, and observed GitHub branch-protection/ruleset limits are recorded. See Issue #3.
- Separated starter regressions into `starter_tests/` after the first `wacaf-room-watcher` adoption exposed a namespace collision with generated-project tests. Generated projects can now use `tests/` without discovering canonical-template regression assumptions; baseline policy and regression coverage are unchanged. See Issue #5.
- Added a distinct post-merge local closeout gate after the first real Starter project exposed that GitHub merge state does not establish local checkout readiness. A non-destructive verifier now refreshes the canonical remote and requires canonical branch + clean worktree + no in-progress Git operation + exact local/remote HEAD match before local closeout is claimed. Destructive cleanup remains a separate decision. See Issue #8.
- Corrected the closeout gate after the first horizontal rollout exposed a common linked-worktree blind spot: a PR may run in a topic worktree while canonical `main` remains checked out elsewhere. Topic-worktree closeout now verifies the exact GitHub-confirmed PR head and the task worktree's cleanliness while separately proving the canonical worktree is clean and synchronized; topic worktrees need not be forced onto `main` or deleted. See Issue #10.
- Added fail-closed post-merge safe cleanup as a separate protected effect after verification. The cleanup planner performs its own authenticated GitHub PR read, defaults to dry-run, revalidates before `--execute`, uses normal worktree removal and exact-lease optional remote deletion, supports linked and single-checkout layouts, leaves remote deletion off by default, and distinguishes pre-effect `BLOCKED` from post-effect `INCOMPLETE`. L2 adversarial review successively exposed non-atomic local-ref deletion and remote-tracking cleanup races, so v1 was deliberately narrowed: local topic branches are never auto-deleted, stale remote-tracking refs are retained, and unreadable/malformed ref snapshots fail closed rather than becoming empty sets. The existing verifier remains non-destructive. See Issue #12 and ADR-0001.
- Corrected the first real post-merge qualification defect where the documented cleanup command generated `scripts/__pycache__/` while importing its sibling helper and then blocked on its own ignored residue. The cleanup entry point now disables bytecode writes before local imports; pre-existing ignored files remain blocking and no cleanup authority is broadened. See Issue #14.
- Added authoritative repository-wide branch **audit** after a real `life-dashboard` cleanup exposed partial prior deletion, misleading native stderr rendering, stale deletion assumptions, closed-unmerged branches requiring successor review, and a no-PR long-lived branch that had to be retained. Independent review of the first executor design exposed unresolved host-binding, branch-incarnation, push-destination, TOCTOU, and post-effect-state gaps; per the anti-loop rule the destructive path was removed rather than patched again. The helper now pins authenticated reads to `github.com`, emits inventory plus human-review evidence, and has no remote mutation capability. A separately authorized destructive executor, if still needed, is isolated to Issue #22. Existing one-PR local closeout/worktree cleanup authority remains unchanged. See Issue #20 and PR #21.

## Unreleased — Issue #62

- Add separate synthetic-only Google Desktop OAuth/drive.file REST backend,
  DPAPI Google store, app-created private sandbox and exact-ID registry.
- Reuse publisher/connector diff, receipts, tombstones and CURRENT-last with
  app-visible pagination and persistent ambiguous-effect stop.
- Document first-auth approval gate, Testing lifetime/recovery and optional
  PC-off/Meowth testing. Live Google qualification remains pending.
