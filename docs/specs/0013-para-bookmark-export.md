# SPEC-0013: Offline PARA-shaped bookmark export

- **Status:** Implementation candidate
- **Date recorded:** 2026-12-06
- **Related:** ADR-0007, SPEC-0007, gap-analysis item 3
- **Risk:** `HIGH_IMPACT` (`PRIVATE_DATA`). No network.

## Command

```text
x-context export --output <existing-directory> [--full-text]
```

Reads `bookmarks-v1.json` only. No X API, no Google API, no credential load.

## Files

Each new bookmark becomes:

```text
kb-x-bookmark-<post id>-<YYYYMMDD>.md
```

`YYYYMMDD` is the date of `last_seen_at` (observation time, not Post time).
The post id keeps two posts on the same day from colliding.

`exported-post-ids-v1.json` in that directory lists exported Post ids.
A second run skips those ids and does not rewrite their Markdown.

## Frontmatter

`id`, `title`, `classification` (`0_Inbox`), `sources` (ID-derived status URL),
`scope` (`personal`), `verification_status: unverified`, `verification_evidence`,
`approval_status: pending`, `approved_by`, `approved_at`, `updated_at`,
`version`, `change_reason`, `previous_version`, `record_state`.

## Body

Three headings, in this order:

- `## 【外部】投稿の内容（投稿者の主張・未検証）` — the saved post text, or the first 280 characters unless `--full-text`
- `## 【AI】解釈` — `not_generated`
- `## 【本人】判断：未記録` — `未記録`

A line `Author relation:` is `author_not_stored`, `authenticated_subject`, or
`external_author` when `author_id` is present on the item. This command does
not invent an owner judgment or an AI summary.

When a sidecar is already on disk, the external section also lists, still
above `## 【AI】解釈`:

- link metadata from `bookmark-enrichment-v1.json` (`url`, `expanded_url`, `title`);
- a quoted post's id and included text;
- the saved same-author thread from `bookmark-threads-v2.json`, each post with its source label.

No page is fetched. The AI heading stays `not_generated`. The owner heading stays `未記録`.

## Refusals

The output directory and every written name are refused when the name is
`INDEX.md`, `keywords.md`, `open-loops.md` (any case), or a Context index
(name starts with `context` and contains `index`). The directory must already
exist, must not be a symlink, and must not sit inside a Git repository.
A missing bookmark store fails before any export file is created.
