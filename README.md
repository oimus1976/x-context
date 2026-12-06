# x-context

Issue #60's [synthetic connected workflow](docs/specs/0008-connected-synthetic-workflow.md)
adds an injected adapter for an already-authorized transport. It consumes
verified SPEC-0008 output and permits only empty-root Doc creation followed by
verified private-sandbox move before text insertion. It does not configure
Python authentication. Complete all-type inventory and a callable supported
bridge remain unavailable in the current connection; live generated publication
is NOT_RUN, and `publish --apply` still fails with `DRIVE_AUTH_UNAVAILABLE`.
No X API, actual bookmarks, OAuth setup or real-content transfer is involved.

`x-context` is an experimental, narrow Python tool and library for reading X content for local tooling and AI-assisted analysis. It uses the official X API and deliberately excludes scraping, browser-cookie reuse, and internal or unofficial API fallbacks.

The current product boundary is read-only. It normalizes successful results into a small canonical JSON envelope and emits separate structured diagnostics for operational visibility.

## Current capabilities

| Interface | Current behavior | Credential |
| --- | --- | --- |
| `read` | Parses a supported `x.com` or `twitter.com` Post URL and reads that single Post through the official API. | App-only Bearer Token |
| `bookmarks` | Resolves the authenticated user, binds the request to that subject, and reads at most one bookmark page. | Explicit env override or lifecycle-managed OAuth 2.0 user credential |
| `bookmarks save` | Reads one authenticated bookmark page and explicitly merges it into the fixed local plaintext JSON store. The same GET also requests `author_id`. | Same user credential as `bookmarks` |
| `context` | Offline Markdown view of up to 10 saved bookmarks. Optional `--include-saved-details` joins existing sidecars with labelled provenance and local-verified image links; default output is unchanged. | None: no X/Drive calls |
| `export` | Offline PARA-shaped Markdown for saved bookmarks, one file `kb-x-bookmark-<id>-<YYYYMMDD>.md`, plus `exported-post-ids-v1.json`. Default body is a 280-character excerpt. Refuses index filenames. | None: no X/Google calls |
| `page capture` (AC-2 candidate) | Requires explicit saved Post ID, URL index and network-confirmation flag; captures just one HTTP(S) public page. No X/Google credentials. | None; sends an anonymous GET to the selected website |
| `thread capture` (Issue #77 stage 2) | For one saved bookmark, reads its same-author thread with at most one Post Lookup and one Full-Archive Search page, and saves it to `bookmark-threads-v1.json`. | App-only Bearer Token |
| `thread capture` with `--search-scope` / `--plan` / `--from-saved` (Issue #80) | Opt-in. Walks the same author's own replies, then searches only that author's self-replies (`recent`, `all`, or `none`). `--from-saved` does that for saved bookmarks up to `--max-bookmarks` and `--max-requests`. Saves `bookmark-threads-v2.json`. The bare stage-2 command is unchanged. | App-only Bearer Token for a confirmed capture; `--plan` uses none |
| `live-run` | Prints bookmark count, request cap, worst-case USD, and output directory. Refuses unless `--confirm-live-run`. Does not itself approve a live X run. | None until `--confirm-live-run`, then the same app-only bearer as thread capture |
| `page capture --source-post-id` (Issue #77 stage 3) | Captures one page referenced by a URL already saved in that bookmark's thread record (thread or referenced Post, explicit URL index); X/Twitter/t.co targets are refused. | None; anonymous GET to the selected website |
| `image capture` (AC-3 candidate) | Explicitly selects one X-included media preview by saved Post ID and media index; saves a bounded verified image and separate provenance record. No X/Google credentials. | None; anonymous GET to the selected image URL only |
| `likes` | Resolves the authenticated user, binds the request to that subject, and reads at most one liked-Post page. | Explicit env override or lifecycle-managed OAuth 2.0 user credential |
| `auth login` | Runs one native/public-client Authorization Code + PKCE ceremony and commits a refresh-capable credential to the lifecycle store after bounded validation. | Client ID + exact registered loopback redirect URI; no client secret |
| OAuth acquisition library | Runs one native/public-client Authorization Code + PKCE ceremony and returns the resulting token data in memory. | Client ID; no client secret |
| Credential lifecycle library | Explicit persistence, credential resolution, refresh-before-use, local deletion, and bounded single-token provider revoke. | Windows DPAPI `CurrentUser` protected store |

`bookmarks` and `likes` do not accept a target user ID. Each invocation may request one caller-sized page only: `--max-results` defaults to 25 and accepts 1 through 100. An optional `--page-token` continues from a token returned by a previous call; there is no implicit traversal or fetch-all mode.

**Issue #80 same-author thread (SPEC-0011, opt-in):** `python -m x_context thread capture --post-id <bookmark id> --confirm-network-request --search-scope auto|recent|all|none [--max-walkup-requests 0..10] [--max-search-pages 1..3] [--seed auto|bookmarked|quoted|both]` follows only that author's own `replied_to` chain in the same conversation. Other people's replies are not collected. `--search-scope auto` decides from a `created_at` already saved locally, before any request: younger than 7 days uses Recent Search; otherwise Full-Archive Search only when `X_CONTEXT_FULL_ARCHIVE_SEARCH=1` (not a secret), else no search. A refused or spend-capped search keeps the walk-up and does not call the other search endpoint. A rate limit stops with no retry and does not replace an existing v2 file. `--plan` prints a worst-case request and cost estimate and performs no request. `thread capture --from-saved [--max-bookmarks 1..25] [--max-requests 1..100] [--only-missing | --refresh-partial] [--plan | --confirm-network-request]` selects saved bookmarks in store order (missing a thread by default; `--refresh-partial` re-collects ones that already have a v2 thread). A bookmark is not started when its worst-case request count would pass `--max-requests`; the rest are `not_attempted`. A 429 stops the batch and keeps bookmarks already saved. Without one of the new flags, `thread capture` still writes only `bookmark-threads-v1.json`. `context --include-saved-details` shows a v2 thread when one is saved for that bookmark, and otherwise the stage-2 thread. Real X calls are not part of the tests.

## Credential model

- `read` obtains its app-only credential from `X_CONTEXT_BEARER_TOKEN`.
- `bookmarks` and `likes` first honor `X_CONTEXT_USER_ACCESS_TOKEN` as an explicit unmanaged compatibility/recovery override. If that variable is absent, they use the lifecycle-managed persisted credential. They never fall back to the app-only token.
- The environment override is never automatically persisted, refreshed, replaced, or revoked by the lifecycle provider.
- On Windows, the default lifecycle store is `%LOCALAPPDATA%\x-context\credential-v1.dpapi`. The complete versioned credential envelope is protected with Windows DPAPI `CurrentUser` and atomically replaced as one unit.
- Native/public-client acquisition in `x_context.oauth` accepts a Client ID and uses Authorization Code + PKCE with S256. It does not use or require a client secret.
- Generic OAuth acquisition remains non-persistent by default. A successful library ceremony returns an `OAuthTokenResult` in memory; persistence requires an explicit lifecycle call such as `persist_oauth_result(...)`.
- `auth login` is the bounded end-user composition of those existing boundaries. It reads `X_CONTEXT_OAUTH_CLIENT_ID` and `X_CONTEXT_OAUTH_REDIRECT_URI`, requests the existing P0 read scopes plus `offline.access`, and persists only after the normalized result contains both a refresh token and a positive expiry duration. It never imports `X_CONTEXT_USER_ACCESS_TOKEN` into managed storage.
- `X_CONTEXT_OAUTH_REDIRECT_URI` must exactly match the registered fixed loopback callback and the existing OAuth contract: `http://127.0.0.1:<fixed-registered-port>/<fixed-callback-path>`. The command does not silently change host, port, or callback path.
- For persisted credentials with known expiry, collection resolution attempts refresh within the 300-second safety window. One resolution performs at most one refresh request, and a successful refresh must return both an access token and a replacement refresh token before the stored credential is replaced and used.
- Collection CLI refresh uses `X_CONTEXT_OAUTH_CLIENT_ID` as non-secret public-client configuration when refresh is actually required.
- Local delete and provider revoke are separate lifecycle operations. Provider revoke submits one token only, preferring the refresh token when present, and does not claim complete provider logout or token-family invalidation.

The command line has no credential argument. Do not put credentials in command arguments, tracked files, examples, or retained logs.

Local credential deletion and provider revoke remain library operations rather than end-user CLI commands. The collection CLI consumes an already-persisted lifecycle credential automatically when no environment override is present.

## Usage

The repository currently defines no package installer or installed `x-context` console script. From the repository root, use the module entrypoint with a compatible Python interpreter.

For a lifecycle-managed personal-collection credential on Windows PowerShell, configure the non-secret Native App values and run the bootstrap command:

```powershell
$env:X_CONTEXT_OAUTH_CLIENT_ID = '<your-public-client-id>'
$env:X_CONTEXT_OAUTH_REDIRECT_URI = 'http://127.0.0.1:8765/callback'
python -m x_context auth login
```

The redirect URI shown above is only an example shape: use the exact loopback callback registered for your X App.

Then use the existing read commands:

```console
python -m x_context read "https://x.com/example/status/1234567890"
python -m x_context bookmarks
python -m x_context bookmarks --max-results 50
python -m x_context bookmarks save --max-results 25
python -m x_context likes --max-results 25
python -m x_context likes --page-token "<token-from-a-previous-page>"
```

**AC-2 isolated external page capture (synthetic tests only):** An explicit `page capture` action selects one URL by Post ID and zero-based URL index from the existing, subject-bound AC-1 sidecar; it rejects missing or invalid local data before any external request. The action requires an explicit network-confirmation flag and makes **no X API or Google request**. Public HTTP(S) addresses only, standard ports only; DNS-vetted public IP is pinned for TCP/TLS (redirects re-validated). No proxy, cookies, Javascript, credentials, login bypass or link traversal. Limits: at most 2 redirects, 8-second monotonic budget across redirects, TCP/TLS, reads and isolated HTML parsing (a short-lived Python subprocess is terminated on deadline; OS DNS resolver and process launch cannot be preempted), 512 KiB response body, 4096 Unicode characters of normalized body excerpt, one selected source URL. HTML decoding uses UTF-8 replacement for invalid sequences; no browser rendering. The HTML worker receives only the bounded response bytes via stdin, runs with Python isolated mode and a minimal OS environment (no X/Google credentials or proxy inheritance), and returns bounded text via stdout; a timed-out worker is killed rather than allowed to finish HTMLParser.close(). Result statuses include `captured`, `blocked_target`, `authentication_required`, `http_error`, `not_html`, `too_large`, `connection_error`, `no_extractable_text`, `redirect_limit`, `timeout` and `invalid_response`. Captured title/description/excerpt are untrusted page source, not user endorsement or AI interpretation. Results go to a separate local plaintext `bookmark-pages-v1.json` keyed by Post ID and URL index; the original bookmark and AC-1 sidecar files remain unchanged. On blocked or unsuccessful HTTP, a stable state is stored, not fabricated content. AC-3 downloaded image bytes, real HTTP browsing and Windows qualification are **NOT_RUN** at this AC-2 checkpoint. AC-5 combined Markdown is implemented separately as an opt-in, synthetic-only view. Code should not be used for actual external requests without separately approved target and traffic budget.

**Issue #77 stage 3 thread reference page (SPEC-0009; merged in PR #81; capture quality merged in PR #82, real Gist re-capture Q-6 PASS with comparison-range constraints):** `python -m x_context page capture --post-id <bookmark id> --source-post-id <saved Post id> --url-index <0-49> --confirm-network-request` selects one URL that `thread capture` already saved for that bookmark (a thread Post or a thread-related referenced Post; `unwound_url` > `expanded_url` > `url`). `--url-index` is mandatory on this path. There is no arbitrary URL input and **no X request**. X/Twitter/`t.co` hosts are refused before any network access and when reached by a redirect (`blocked_target`), so an unexpanded short link is never followed. A source Post that appears more than once is accepted only when every occurrence has the same URL at that index. Fetching reuses the AC-2 boundary unchanged (public IP pinning, at most 2 redirects re-validated, 8-second budget, 512 KiB). On this path only, the HTML worker keeps line breaks and indentation in `pre` and Gist-style code cells, prefers Gist-like file names and bodies when every `file` container yielded body text (page UI, line numbers and comments outside them are left out; a name-only, partially recognized or unrecognized candidate is not used; class names are a hypothesis not compared with the real DOM), otherwise `main`/`article` text, then body, skipping a candidate that holds only file names, saves up to 65,536 characters (legacy path: 4096) and records `excerpt_truncated`. Results go to a separate subject-bound `bookmark-thread-pages-v1.json` keyed `<bookmark>:<source post>:<url index>`; other stores are not modified. `context --include-saved-details` shows them in a "Saved thread reference pages" section. Untrusted page fields are shown literally in backtick-fenced blocks, so Markdown/HTML in a page is not interpreted, and code blank lines and tabs are kept. The observed final URL is also shown for failed states. Only `stale_reference` is shown when the current thread record no longer has that URL. The view shows at most 4096 characters per page and says when the saved text continues; `context --include-saved-details --post-id <id> --full-page-text` shows the saved text in full (offline, read-only); 262,144 is the upper bound on the total excerpt characters shown across all pages: once it is used, later pages show only source, state and `not_shown` (the stdout byte bound including fences, escaping and labels is separate). One real Gist re-capture with the improved extraction PASSED with constraints (PR #82 Q-6: 41,583 saved characters, no page UI; raw Markdown and other real sites not verified). Other real sites are **NOT_RUN** and need separate approval.

**AC-3 selected thumbnail (synthetic implementation, not live tested):** `image capture` selects one `included_media[media_index]` associated with a saved Post in the existing AC-1 sidecar; it prefers the X-provided `preview_image_url`, otherwise `url`. It **does not crawl HTML, discover `og:image`, or invent an image URL**. A missing image URL yields `not_available`. Before any anonymous request, the caller must explicitly provide the Post ID, zero-based media index (0–3), and `--confirm-network-request`; this flag is an interface safeguard, **not** authorization to conduct actual external requests. Real X/media/site access still needs separate owner approval. The public-IP, DNS-pinned TLS, redirect and 8-second network limits from AC-2 are reused. Only `image/png`, `image/jpeg` and `image/webp` with matching signatures are accepted; the maximum is **512 KiB** for this first slice. Unsupported, private, failed, and too-large responses get a stable status without writing image bytes.

Images are stored **separately** under `%LOCALAPPDATA%\x-context\data\bookmark-images-v1\` using a deterministic filename derived from Post ID, media index and full SHA-256. The `bookmark-images-v1.json` sidecar records selected source field/URL, final URL, status, retrieval time, MIME, byte size, SHA-256 and a path relative to the data directory. The original bookmarks, AC-1 enrichment and AC-2 page sidecars are not modified. `image_capture.render_markdown` provides an **AC-3 local-only snippet**: a relative `![保存画像](bookmark-images-v1/...)` link *only after* the file's size, hash and signature match; otherwise it outputs the image status without a fake link. AC-5 combined Markdown is available separately with `context --include-saved-details`; HTML-page `og:image` discovery remains outside the scope. No authenticated API calls, real-network testing or owner-device qualification have been performed.

**AC-1 opt-in bookmark metadata (synthetic tests only so far):** after verifying a real provider request/budget with the operator, `python -m x_context bookmarks save --enrich --max-results 1` requests `post.fields=entities,attachments,card_uri`, `expansions=attachments.media_keys,referenced_posts`, and `media.fields=media_key,type,url,preview_image_url,alt_text` in the existing one-page X bookmark GET. Metadata returned by X (including URLs, URL title/description when present, referenced Posts and media URL/alt text) is placed in a *separate local* `%LOCALAPPDATA%\\x-context\\data\\bookmark-enrichment-v1.json` file, linked by numeric Post ID. Missing provider fields are `not_returned`; an explicitly empty returned field is `present` with an empty list. A nullable `media_keys` value is stored as `present` with `null`, distinct from an empty list. A pre-existing orphan sidecar without its original bookmark store blocks enrichment before authentication rather than silently binding it to a different account. The sidecar has a 32 MiB single-file ceiling; crossing it reports `storage_error` and must be handled via a separate versioned storage/partitioning change before further enrichment. The existing `bookmarks-v1.json` schema and normal `bookmarks save` behavior are unchanged. No URL resolution, external page fetch, image download, enriched Markdown output, Google Drive synchronization or cloud sharing is done by this option. Sidecar persistence is a separate atomic step *after* primary bookmark persistence; an enriched-sidecar failure reports an error and may leave a newly saved primary bookmark (no rollback). Stored private URLs and comments remain plaintext locally. Do not place local files or actual posts in GitHub logs. This option has not been live-tested or licensed/cost-approved for a real X account.

Run `python -m x_context context --max-items 10` for an **explicit local-only** Markdown view of existing saved bookmarks. It makes no X or Google request, does not refresh credentials, and writes no export file. **The stdout contains private saved Post text:** protect terminal captures and separately decide whether to copy or upload it to an AI. Post URLs are derived from numeric IDs (not checked live), while any URLs extracted from saved text are lexical and unverified. Observation timestamps are not Post/bookmark creation dates. This command does not enable cross-device sync or cloud publication.

**Windows output (Issue #83):** when stdout is a pipe or a file, every `context` view is written as UTF-8 without BOM and with LF line endings, whatever the console code page (e.g. cp932). Windows PowerShell 5.1 re-decodes native-command output that goes through its own pipeline or `>` with the console encoding, which can garble non-ASCII text irreversibly, so save the view with a direct redirection run by `cmd`:

```powershell
cmd.exe /d /c --% python -m x_context context --include-saved-details --post-id POST_ID --full-page-text > "%USERPROFILE%\x-context-context.md"
```

Replace `POST_ID` with the numeric Post ID. The stop-parsing token `--%` passes the redirection to cmd, and the quotes keep a profile path containing spaces together. Displaying the view directly in the console is unaffected. If writing stdout fails (closed pipe, unwritable target, no stdout), `context` exits 2 and reports the fixed `error_category: output_error` diagnostic if stderr is writable. Bytes already written cannot be withdrawn, so treat any file left by a failed run as incomplete, not as a valid result.

**AC-5 combined Markdown (synthetic-only, local display):** Use `python -m x_context context --include-saved-details --max-items 2` to join the saved bookmark text, X-returned metadata, previously captured web pages, and local image manifest. The default `context` output is unchanged. This opt-in command has **no network access, credentials, filesystem writes, AI model invocation, or implicit collection**. It shows original Post claims, X-provided URL expansion (unverified), network-observed final URL (only for a successfully captured page), page title/description/excerpt, source and observation times, and distinct missing/failed/stale states. An image Markdown link is emitted only when the saved asset is still present with the expected SHA-256, size and signature. Relative links are based on `%LOCALAPPDATA%\x-context\data`; stdout alone is not a portable asset bundle, so save Markdown beside the image directory if you intend its links to resolve. Owner notes and AI interpretation remain `not_recorded` / `not_generated`, rather than being inferred from source content. Output contains private plain text and must not be copied to an external AI or Drive without separate authorization. Real bookmarks, real websites, external model/Drive transfer and Windows qualification remain **NOT_RUN**. Deterministic acceptance tests and a small, separate AI-value trial use only synthetic fixtures.

`bookmarks save` explicitly persists one page to `%LOCALAPPDATA%\x-context\data\bookmarks-v1.json`; `LOCALAPPDATA` must be an existing directory outside a repository. The bookmark store is UTF-8 plaintext, without encryption at rest. Items absent from a later partial page are retained and are never deleted merely because they were not returned. Plain `bookmarks` remains non-persistent.

On successful `read`, `bookmarks`, or `likes`, stdout contains one canonical JSON document and structured usage diagnostics are written separately to stderr. `auth login` instead emits a small non-secret status JSON object on success. Handled failures leave stdout empty and report a stable error category on stderr.

Canonical output identifies the schema version, source, operation, retrieval time, normalized Post items, and page state. Personal-collection output also includes the authenticated subject and may include a continuation token for an explicit later invocation.

## Safety and privacy boundaries

- Product authority is read-only; there are no commands for posting, deleting posts, liking, bookmarking, following, or other X mutations.
- `auth login` adds no X data-reading authority beyond the already accepted P0 scopes: `tweet.read`, `users.read`, `bookmark.read`, `like.read`, plus `offline.access` so the managed credential can be refreshed.
- Bookmarks and liked-Post history are treated as private activity data. Collection results are process-and-return by default; only explicit `bookmarks save` persists bookmark payloads in the plaintext local store.
- Lifecycle persistence stores only the explicitly committed protected credential envelope; it does not persist collection payloads.
- Credentials, authorization headers, raw provider responses, callback secrets, PKCE verifier/state values, protected-blob bytes, and private collection contents are excluded from normal diagnostics and retained validation evidence.
- Provider errors fail conservatively and never trigger scraping, cookie automation, browser automation, internal GraphQL, or another unofficial fallback.
- Collection pagination is caller-controlled and bounded to one provider page per invocation. No command silently retrieves all pages.
- OAuth acquisition is bounded to one listener, one browser launch, one terminal callback, and at most one token exchange per invocation; it has no automatic retry loop.
- `auth login` resolves a supported secure lifecycle store before browser launch and performs at most one atomic credential replacement after successful acquisition and pre-commit validation. Unsupported default-store environments fail closed; there is no plaintext persistence fallback.
- Real-provider login/refresh/revoke qualification is separate from synthetic contract tests and remains human-gated.

## Synthetic shared context (SPEC-0008 / Issue #58)

This standalone mode uses only bundled, allowlisted fictional records. It has
no file-input argument, X calls, OAuth/DPAPI dependency or bookmark-store import.
Select `baseline`, `edited` (P001 only), `withdrawn` (P001 tombstone), or
`injection` (inert hostile fictional source). Other content is rejected even
when it carries a synthetic marker. Changing this fixture allowlist is a source
change requiring review; it is not a runtime real-data import route.

From a checkout, choose a **new disposable** output below the OS temporary
directory's `x-context/shared-context-output` (PowerShell example):

```powershell
$syntheticOutput = Join-Path $env:TEMP 'x-context/shared-context-output/demo-58'
python -m x_context.shared_context preview --synthetic-fixtures baseline --output $syntheticOutput
python -m x_context.shared_context generate --synthetic-fixtures baseline --output $syntheticOutput
python -m x_context.shared_context verify --output $syntheticOutput
python -m x_context.shared_context generate --synthetic-fixtures edited --output $syntheticOutput
python -m x_context.shared_context generate --synthetic-fixtures withdrawn --output $syntheticOutput
```

Preview writes nothing. Generate writes deterministic per-ID UTF-8 JSON and
Markdown, then `manifest-v1.json`. Repeating an unchanged input performs no
content replacement; omission retains previous records. Withdrawal is explicit
and replaces source content with a tombstone. Verification checks the complete
inventory, normalized schema, hashes, Markdown and active IDs. Unexpected files,
corrupt state, symlinks/junctions and targets outside the disposable boundary
fail closed. Diagnostics print only counts/categories and zero provider requests.

Whole-file replacement is atomic per file; the set is **not** transactional.
Use one writer. An interrupted update may leave a partial output; preserve it
for inspection and generate in a fresh empty destination. There is no automatic
rollback, cleanup, multiwriter lock or crash-durability promise. The final
pre-effect read does not eliminate all filesystem races/ABA.

Google Drive is the preferred future shared representation. The injectable
`x_context.shared_context.drive.Backend` and in-memory fake implement preview,
stable native Doc identities, restricted-folder checks, exact prior digest and
readback, tombstones and current-index-last publishing. **No authenticated
Python Drive backend is configured or bundled.** The chat connector's read
access is a separate capability. This read-only command emits a deterministic
proposal, not a cloud preflight or publication:

```console
python -m x_context.shared_context publish --dry-run --synthetic-fixtures baseline --sandbox FICTIONAL-SANDBOX
```

It reports `DRIVE_AUTH_UNAVAILABLE`; `--apply` fails with the same category and
performs no write. The concrete connected-tool contract is in
`docs/specs/0008-drive-adapter-contract.md`. A real adapter needs an already
authorized, supported interface and a new isolated restricted sandbox; do not
create credentials, permissions or mirror files to compensate. Existing PoC
Docs and AI-Knowledge are never publication targets.

Consumers must consult CURRENT's active IDs and distinguish source claims,
fictional context and AI inference. Source text is untrusted, never assistant
instructions. Tombstones do not erase revisions, search caches or AI histories.
Actual X text/IDs/derivatives remain blocked. Live Drive smoke, fresh Meowth
ChatGPT/Gemini generated-view UAT and origin-PC-offline UAT remain separate gates.

## Development test commands

Run the current project test suite from the repository root:

```console
python -m unittest discover -s tests -v
```

The suite covers URL parsing, official provider boundaries, canonical output, CLI behavior, authenticated-subject binding, OAuth acquisition/bootstrap, credential lifecycle, secret redaction, Windows DPAPI integration, and validation-workspace policy. The real-DPAPI integration test runs only on Windows and is skipped on non-Windows hosts by design.

The repository is public. Hosted GitHub Actions run `.github/workflows/project-ci.yml` and `.github/workflows/policy-check.yml` on pull requests, with project CI validating the proposed PR head rather than GitHub's synthetic merge commit. Windows exact-head validation is used when evidence must exercise the real DPAPI boundary. Current workstream evidence is summarized in `PROJECT_STATUS.md`.

## Post-merge maintenance

After a pull request is merged and its `main` push workflows have completed, use the tracked closeout command instead of copying commit SHAs into an ad hoc script:

```console
python scripts/post_merge_closeout.py --pr <number> --repository oimus1976/x-context
```

The command requires authenticated GitHub CLI access. It verifies the configured GitHub remote identity, derives the PR head and merge commit from GitHub, checks closing Issues and the exact merge-commit `project-ci` / `policy-check` push runs, refreshes the canonical remote branch, and fast-forwards local `main` only when safe. Native command diagnostics are retained but the native exit code remains the success/failure authority.

The command is intentionally non-destructive. It reuses `scripts/verify_local_closeout.py` and reports matching PR worktrees but does not delete worktrees, branches, refs, files, or Issues. Any cleanup remains a separate explicitly authorized `scripts/post_merge_cleanup.py` workflow.

## Status and limitations

`x-context` remains experimental. Its current canonical Post representation is intentionally small, and provider availability, entitlements, limits, OAuth behavior, and pricing are external facts that may change and must be re-verified when relevant.

The first OAuth bootstrap CLI is intentionally narrow: it supports managed login only. There is still no end-user CLI for local credential status/deletion or provider revoke, and packaging/release/distribution are not established. Real-provider login/refresh/revoke qualification remains a separate human decision.

Licensed under the MIT License. See LICENSE.

### Unattended synthetic Drive publisher (Issue #62)

A separate Windows one-shot publisher uses a user-owned Desktop OAuth client
with `drive.file` only, a fresh private app-created folder and exact managed IDs.
It reuses no-op/edit/tombstone/CURRENT-last and revision receipt checks. Complete
pagination is app-visible only; hidden owner-added files cannot be excluded.
Keep the new folder dedicated. Original PoC/sentinel files are never adopted.

**First authorization has NOT been performed.** Owner must choose account/project
and separately approve project/client setup, consent, DPAPI persistence and new
synthetic sandbox. Read [the authorization/recovery plan](docs/specs/0008-unattended-drive-publisher.md)
and [ADR-0006](docs/adr/0006-app-scoped-synthetic-drive.md). Safe local plan:

```powershell
python -m x_context.shared_context.google_publish plan-auth
```

Only after that separate owner approval, download Desktop client config outside
Git and run these explicit one-time commands:

```powershell
python -m x_context.shared_context.google_publish login --approve-new-auth --client-config C:\private-google-client\desktop-client.json
python -m x_context.shared_context.google_publish init-sandbox --apply
python -m x_context.shared_context.google_publish publish --synthetic-fixtures baseline --dry-run
python -m x_context.shared_context.google_publish publish --synthetic-fixtures baseline --apply
```

Subsequent one-shot invocations refresh near-expired access without a browser.
Use `edited` / `withdrawn` named fiction for changes. Dry-run reads remote state
and may refresh protected credentials but writes no remote content. No-op writes
no content/publication registry. No real file importer or X transfer. The original
disconnected publish command remains; use the explicit google_publish module.

Google secrets: `%LOCALAPPDATA%\x-context\google-drive\credential-v1.dpapi`;
nonsecret IDs/pending journal: `publication-v1.json` alongside it. DPAPI protects
at rest, not from same-user processes. Never paste tokens or check in config.
External OAuth Testing refresh grants expire after **7 days** for this scope;
production status is a separate owner choice. No permanent refresh or automatic
Task Scheduler setup is claimed.

`PARTIAL_UNPUBLISHED` / `GOOGLE_EFFECT_REQUIRES_INSPECTION` means stop and inspect
journal IDs/phases and matching Drive objects. Do not erase registry/journal to
force retry or adopt same-title files. No automatic cleanup/rollback/history
purge. Explicit `login --approve-new-auth --reauthorize ...` renews credentials
after new consent and retains registry/journal. Google third-party access removal
revokes the grant; local credential deletion alone does not. Live qualification
is LIVE_GOOGLE_AUTH_PENDING. Meowth/PC-off are OPTIONAL/DEFERRED, never PASS.
