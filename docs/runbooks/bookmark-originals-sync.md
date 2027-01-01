# Runbook — search the bookmark originals offline

Grok Bot reads the owner's bookmarks from X and writes the originals,
`x-bookmarks-raw-YYYYMMDD.md`, to a private Drive folder. x-context reads that
folder through Drive for desktop. These scripts never read X.

PowerShell 7.5 or later is required. Windows PowerShell 5.1 does not work.

| Command | Effect |
| --- | --- |
| `BookmarkLocal.ps1 sync -Source <folder>` | Read every original and replace the local copy. Prints counts only. |
| `BookmarkLocal.ps1 stats` | Counts of saved posts |
| `BookmarkLocal.ps1 verify` | Check that each original is served unchanged under its own URL |
| `BookmarkLocal.ps1 search <text>` / `get <post id>` | Print matching posts. The text is untrusted. |

## What sync accepts

- The front matter says `source_type: "external"` and `ai_generated: false`, and
  every file names the same account. That account is also the `username` in
  `bookmarks-v1.json`. If that file has no `username`, sync stops.
- Each `## ブックマーク N` record has one post ID, a URL with that ID, and quoted
  text without a break. An empty line, the next field (also a link list such as `- name（a → b）:`), a quoted post that starts with its `- 投稿者:` line, or `---` ends the text. The IDs equal the file's own `## 原本取込ID（N件）` list, in order.
- A split set has every part from 1 to the total it declares, each once. A
  `part` item must read `part: N/M`. Spaces after it are ignored.
- No front matter item above, and no ID, URL, or text field of a record, appears
  twice. Spaces do not hide an item: one that is there but not in its exact form
  stops the sync, and so does such a record heading. Quoted post text is never
  read as an item.
- The code block in the ID list holds only IDs, and sections other than records
  hold no quoted text.

Anything else stops the sync and keeps the previous copy. The error names the
file and the rule, not the post.

A post that was saved before and is no longer in the originals also stops the
sync. Check the folder first. If the removal is intended, add `-AllowRemoval`.

Only the bookmarked post is read. Threads and quoted posts stay in the
originals and cannot be searched yet.

## Daily sync

On the owner's PC the task `x-context-bookmark-sync` runs
`Sync-BookmarkOriginals.ps1` every day at 23:00, or at the next chance if the PC
was off. It needs the owner to be signed in and Drive for desktop to be running.
It never reads X. Grok Bot's weekly run starts at about 21:00 on Sunday.

The script finds PowerShell 7.5 or later on each run and writes one line to
`%LOCALAPPDATA%\x-context\bookmark-sync-status.txt`: the time, then `OK` with
counts or `FAILED` with the reason. Nothing else announces a failure, so look
there first. A failed run keeps the previous copy and is tried again the next
day.

| To do | Command in Windows PowerShell |
| --- | --- |
| See the last result | `Get-Content "$env:LOCALAPPDATA\x-context\bookmark-sync-status.txt"` |
| Run now | `Start-ScheduledTask x-context-bookmark-sync` |
| Stop | `Disable-ScheduledTask x-context-bookmark-sync` |

The task runs a copy in `%LOCALAPPDATA%\x-context\reference-v1`. Changing this
repository does not change that copy.

## Local file

`%LOCALAPPDATA%\x-context\data\bookmark-originals-v1.dpapi` holds the account
name, post IDs, and text, protected with DPAPI `CurrentUser`. Each sync rebuilds
it from the originals, so corrections carry over. It is kept until the owner
deletes it. If it was deleted, run `sync` again.

If it is damaged, `sync` stops and keeps it. To rebuild it:

1. Check that the originals folder is complete. Without a readable saved copy,
   `sync` cannot tell that a post is missing.
2. Rename the damaged file, for example to `bookmark-originals-v1.damaged`. Do
   not delete it yet.
3. Run `sync`, then `verify`, and check that the count is what you expect.
4. Delete the renamed file when the result is right.

If the account in this file and the one in `bookmarks-v1.json` differ, every
command stops instead of mixing two accounts. This also happens after the X
account is renamed. Check which one is right before you delete anything.

Older local files (`bookmarks-full-index-v1.dpapi`, `bookmarks-v1.json`,
`bookmark-delta-v1.dpapi`) are read and never changed. A post deleted from X
stays in them.

## Tests

`Test-BookmarkLocal.ps1` and `Test-BookmarkEvidence.ps1` use synthetic data in a
temporary folder. CI does not run them.
