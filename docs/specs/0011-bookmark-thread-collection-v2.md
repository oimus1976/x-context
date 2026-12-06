# SPEC-0011: Issue #80 slice — same-author thread collection (v2)

Status: implementation candidate. Not merged. Real X API access is not authorized
by this spec.
Base: `main` `a98b202713925c307c8b4cb81f29918d10172a09`.
Design source: Issue #80. The number 0009 in that issue was already used by
SPEC-0009, so this contract is SPEC-0011.
Risk: `HIGH_IMPACT` (`PRIVATE_DATA`, `CREDENTIALS`, `PLATFORM_DEPENDENT`).

## What this slice is

For one saved bookmark, collect the author's own consecutive posts in the same
conversation and show them with the bookmark. A post is on that line only when
it has the same `author_id`, the same `conversation_id`, is not a repost, and
is tied to the line by `replied_to`. Another person's reply is not collected.

The bare stage-2 command is unchanged:

```text
thread capture --post-id <id> --confirm-network-request [--max-results 10..100]
```

It still writes only `bookmark-threads-v1.json`.

The v2 command is used when any of these is present: `--search-scope`,
`--max-walkup-requests`, `--max-search-pages`, `--seed`, `--plan`.

```text
thread capture --post-id <id>
    [--search-scope auto|recent|all|none]
    [--seed auto|bookmarked|quoted|both]
    [--max-walkup-requests 0..10]
    [--max-search-pages 1..3]
    [--max-results 10..100]
    [--plan | --confirm-network-request]
```

Defaults when a v2 flag is set and another is omitted: scope `auto`, seed
`auto`, walk-up 3, search pages 1, `max-results` 20. `--plan` and
`--confirm-network-request` together are `invalid_input`. Neither one is also
`invalid_input` (no request).

## Collection

1. Resolve the seed. `auto` keeps the stage-2 rule (a saved quote, otherwise
   the bookmark). `both` requires a quote and collects each thread with its own
   walk-up and page budget. The total is therefore at most twice `1 + W + P`.
2. `GET /2/tweets/{id}` for the seed. Fields add `author_id` and
   `in_reply_to_user_id` to the stage-2 field set. Stage-2 requests do not.
3. Walk up `replied_to` while the parent is the same author and the same
   conversation, at most W extra lookups. A parent already in this response,
   in `includes`, or in the v2 file is not requested again. Another author's
   post stops the walk. W exhausted is `partial_walkup_budget`. A parent the
   API does not return is `partial_missing_parent`.
4. Search only when the resolved scope is `recent` or `all`:
   `conversation_id:<id> from:<username> to:<username> -is:retweet`,
   `sort_order=recency`, at most P pages. Full-Archive calls are at least 1.1
   seconds apart. A remaining `next_token` after P pages is `partial_truncated`.
   There is no retry.
5. `auto` is decided before any request, from a `created_at` already stored
   for the conversation root (or the target when the root is unknown) and the
   clock. A v1 thread record counts the same way `--plan` counts it. Younger
   than 7 days selects `recent`. Otherwise `all` only when
   `X_CONTEXT_FULL_ARCHIVE_SEARCH` is exactly `1`; otherwise `none`. The first
   capture of a bookmark with no stored `created_at` in v1 or v2 therefore
   does not search unless the caller passes `recent` or `all`, or sets that
   variable.
6. Recent Search of a conversation whose root is 7 days old or older, or whose
   root time is unknown, records `partial_search_window` and does not send
   `start_time`. The Markdown says the view is limited to that window.
7. `search/all` or `search/recent` returning `authorization_failed` or
   `usage_blocked` does not call the other search endpoint. The walk-up is
   saved and the command exits with that category. A `rate_limited` response
   saves nothing for the seed that was in progress and does not change an
   existing v2 file. Earlier seeds in the same `--seed both` command are kept.
8. No value is named `complete`. One search page without a gap is still
   `unverified_single_page`.

## Store

`bookmark-threads-v2.json` is a separate subject-bound file. Posts are keyed
by ID and are not removed when a later response omits them
(`latest_observation=not_returned` only after a search that actually ran).
A new non-empty `replied_to_id`, `author_id`, or `conversation_id` that
disagrees with the stored value fails closed and leaves the file unchanged.
Anchors record which bookmark pointed at which thread. The same thread shown
for a second bookmark in one `context` view is not repeated. A referenced
post is stored once per relationship (`<post id>:<relation>`), so the same
post may be a reply parent of one Post and a quote of another. A blank
`author_id` or `conversation_id` can be filled by a later lookup. A different
non-empty value is still rejected.

On the first v2 save, a valid v1 file is copied in with source `migrated_v1`.
v1 is not written. Its SHA-256 is stored. A later byte change to v1 blocks the
next v2 save. `bookmarks-v1.json`, enrichment, pages, images, and v1 threads
are not modified by a v2 save.

`context --include-saved-details` renders the v2 section when that bookmark
has a v2 anchor, and otherwise the stage-2 section. The 256 KiB combined cap
still applies without `--post-id`. With `--post-id`, the v2 section is bounded
by the records it shows.

## Estimate

`--plan` prints one JSON line per seed and performs no request. Counts use
Issue #80's formula. When the resolved scope is `none`, search pages are not
included, because those requests will not be made. Post reads are priced at
$0.005 and user reads at $0.010. Overlap is not subtracted. The figure is not
an invoice.

## Batch (`--from-saved`)

```text
thread capture --from-saved [--max-bookmarks 1..25] [--max-requests 1..100]
    [--only-missing | --refresh-partial] [--plan | --confirm-network-request]
```

Defaults: 5 bookmarks and 20 requests. `--only-missing` is the default
selection: bookmarks with neither a v1 record nor a v2 anchor. Passing both
selection flags is rejected. `--refresh-partial` selects bookmarks that
already have a v2 thread. A bookmark is not started when its worst-case
request count would pass `--max-requests`; it and the rest are `not_attempted`.
The cap is counted from those worst-case figures, so a cheap first bookmark
cannot start a later one that might exceed the cap. With `--search-scope auto`,
each seed keeps the scope reserved before the first request of that bookmark.
A lookup that reveals a newer `created_at` does not add a search the cap did
not count. Full-Archive Search keeps one 1.1-second gap across the batch, not
only inside one bookmark. A 429 stops the batch, does not retry, and keeps
bookmarks already saved. `--post-id` cannot be combined with `--from-saved`.

## Out of this slice

- `thread withdraw`.
- Replacing the stage-2 default with v2.
- Real X API calls, billing, and the owner's bookmark files.

## Acceptance map

See `docs/TEST_MATRIX.md` (Issue #80 / SPEC-0011). Tests use a fake transport
and synthetic IDs (`syn_author`, `syn_other`, small numeric IDs).
