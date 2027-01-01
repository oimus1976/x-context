# ADR-0009 — Who collects the owner's bookmarks

- **Status:** Approved by the owner in chat; repository authority once a human merges this record
- **Date recorded:** 2026-12-27
- **Decision owner:** repository owner
- **Related:** ADR-0005, ADR-0007, ADR-0008, SPEC-0001, SPEC-0007, SPEC-0008 §6, PR #100

## Context

Two agents read the same bookmarks. Grok Bot, an assistant outside this
repository, saves originals to a private Drive folder, with threads, quoted
posts, and long text. From 2026-12-23 a scheduled task on the owner's PC,
`x-context-bookmarks-daily`, also read one page of at most 100 bookmarks a day,
text and IDs only. ADR-0007 blocks that kind of unattended collection, and no
approval had been recorded here.

On 2026-12-26 the owner first chose to record the task as an exception. On
2026-12-27, after the roles were discussed with Grok Bot, the owner chose Grok
Bot as the only collector and asked to stop the daily read once x-context could
read the originals.

## Decision

| Work | Owner of the work |
| --- | --- |
| Read bookmarks from X and write the originals to Drive | Grok Bot |
| Summaries, and keeping NSFW posts out of the originals | Grok Bot |
| Offline search on the PC, citation checks, missing or duplicate IDs | x-context, from the originals |
| Fallback read when Grok Bot is stopped | x-context, only with ADR-0007's per-run approval |
| Carrying deletions, protected posts, and edits on X into saved copies | **Not assigned. Nobody does it today.** |

x-context has no standing permission to read X. ADR-0007's blocks stay in force
without an exception. This table is about collecting bookmarks. It does not
change other X reads, such as thread capture, which keep their own rules.

## State on 2026-12-27

- x-context read every original in the folder and served each one unchanged
  under its own post URL. The reader was in Draft PR #100.
- Of the posts that only x-context had, all but two were listed by Grok Bot as
  set aside on purpose. The two were posted on the day of Grok Bot's last run.
  Whether they were bookmarked after it or missed is not known. The next
  originals should contain them.
- `x-context-bookmark-sync`, a new task the owner asked for, reads the originals
  into the local copy every day at 23:00. It never reads X, so ADR-0007's block
  on unattended collection does not cover it.
- `x-context-bookmarks-daily` is disabled, not deleted. It ran between
  2026-12-23 and 2026-12-26 without a recorded approval. This ADR does not
  approve those runs after the fact.

## State on 2027-01-01

- PR #100 is merged. Its final reader checks the originals more strictly than
  the one used on 2026-12-27. An earlier strict version stopped on valid
  originals, because their text is directly followed by a link list or a quoted
  post. That was fixed before the merge.
- The owner replaced the copy that `x-context-bookmark-sync` runs with the
  merged version. One run of the task then read every original and added,
  changed, and removed nothing.
- Not checked again: whether the two posts above are in the originals, and
  whether `x-context-bookmarks-daily` is still disabled.

## Open points

- **Deletions and edits.** SPEC-0008 §6 records X's terms on this. Corrected
  originals carry over at the next sync. Older local files are never updated.
- **Automatic reference.** A setting on the owner's PC, outside this
  repository, lets Codex search the saved bookmarks by itself and receive one
  excerpt of at most 220 characters with its URL. Posts that Grok Bot set aside
  but older local files still hold can be found this way. This record states the
  fact. It does not approve or change the setting.
- **Failure notice.** A failed daily sync is written to a local status file.
  Nothing alerts the owner.
- **Cost.** Who pays for Grok Bot's X requests is not confirmed.
- **Completeness.** Grok Bot does not guarantee complete threads.

## Alternatives considered

- **Keep both collectors.** Rejected by the owner. It reads the same posts twice
  and leaves two histories to compare.
- **Make x-context the collector.** Its saved bookmarks lack threads, quoted
  posts, and long text unless each is fetched separately, and it would need a
  standing exception to ADR-0007.

## Consequences

### Positive

- One collector and one set of originals.
- The PC no longer spends X requests on a schedule.

### Negative / tradeoffs

- Collection depends on an outside agent and its usage limits. It reports a
  failed run in its own app, not here.
- A change in the originals' format stops the sync until the reader is updated.
  The last saved copy stays searchable in the meantime.

## Authority / security / recovery effects

x-context's authority is not widened. It reads a private Drive folder through
Drive for desktop and holds no Drive credential. It writes one more local file,
protected with DPAPI `CurrentUser`. Contents, retention, and recovery are in
`docs/runbooks/bookmark-originals-sync.md`.

If Grok Bot stops, saved posts stay searchable. Do not enable the old task as a
fallback: a scheduled read still needs a new owner decision.

## Evidence / validation required

Observed on the owner's PC on 2026-12-27: the sync, the check of every original,
one run of the new task, and the disabled old task. Observed there on
2027-01-01, from output the owner reported: the same sync, check, and task run
with the merged reader. Grok Bot's side is taken from its own answer in a
private chat, not verified here.

## Supersession

ADR-0007 is unchanged. ADR-0008, which is only proposed, gives the bookmark read
and the bookmark Markdown to x-context. For bookmarks, this record applies
instead. The rest of ADR-0008 is not decided here.
