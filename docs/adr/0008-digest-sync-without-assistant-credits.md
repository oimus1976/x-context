# ADR-0008: Move digest file sync off assistant credits

- **Status:** Proposed. Not a live schedule and not a credential.
- **Date:** 2026-12-06
- **Related:** ADR-0007, SPEC-0013, Issues #60, #62, #65, PR #69

## Context

Three assistant routines write Markdown into Google Drive `AI-Knowledge`:

| Routine | When (JST) | Drive place |
| --- | --- | --- |
| Weekly bookmarks digest | Sunday 21:00 | `0_Inbox` |
| Weekly AI news | Friday 20:00 | `Resources` |
| Daily AI-dev digest | 08:00 | `Resources` |

Each run spends the owner's assistant usage even when the work is "read local files and upload Markdown". x-context can already write the bookmark files locally (`export`, `themes`, `loop-demo`). Uploading those files does not require an assistant.

## Decision

Split the work:

| Step | Who |
| --- | --- |
| Read X, within an approved count, cap, and cost | `x-context live-run` after a separate owner approval. Cost is the X pay-per-use figure in that plan ($0.005/Post and $0.010/User as recorded 2026-11-27; re-check before use). |
| Write bookmark Markdown and the offline theme file | x-context. No assistant credit. |
| Prose summaries, the weekly AI-news narrative, and the daily AI-dev narrative | Still an assistant or another model the owner chooses. This repo does not call one. |
| Copy a finished local directory to Drive | A script or `rclone`, with the token outside the repo. |

`scripts/drive_digest_sync.py --plan` prints the `rclone copy` the owner would run. It does not call Google, does not read a token into the output, and has no `--apply`. Nothing in this change installs cron or a GitHub Actions schedule.

## Owner setup (not performed here)

1. Install `rclone` on the machine that already holds the export directory.
2. Create an rclone remote named `ai-knowledge` with either a user OAuth token or a service-account JSON. Keep that file outside this repository. Do not commit it and do not put it in a workflow file.
3. Confirm the remote folders `AI-Knowledge/0_Inbox` and `AI-Knowledge/Resources` exist.
4. Run `python scripts/drive_digest_sync.py --plan --source <export dir> --dest 0_Inbox` and read the printed command. The source path is quoted for a POSIX shell, so a space in the directory stays one argument.
5. If the command is right, run that `rclone copy` by hand once.
6. Only after that hand run, add a cron entry the owner writes themselves. Suggested clocks, not installed by this repo:

```cron
0 21 * * 0  TZ=Asia/Tokyo  rclone copy <bookmark-export> ai-knowledge:AI-Knowledge/0_Inbox
0 20 * * 5  TZ=Asia/Tokyo  rclone copy <ai-news-dir> ai-knowledge:AI-Knowledge/Resources
0 8 * * *   TZ=Asia/Tokyo  rclone copy <ai-dev-dir> ai-knowledge:AI-Knowledge/Resources
```

The Friday and daily copies still need the assistant (or another model) to create the Markdown first. The Sunday bookmark copy can use x-context output alone if a prose digest is not required.

GitHub Actions is a possible later host. It would spend Actions minutes and would need the rclone config as a secret the owner creates in GitHub. This change does not add a workflow.

## Cost

- Drive upload of files x-context already wrote: no X API request and no assistant credit.
- X API cost stays on the collection step, not on the upload. Use the `live-run` plan for the worst case.
- Local cron: no new hosting bill.
- GitHub Actions, if the owner adds it later: Actions minutes only. Still no X request unless the workflow also runs collection.
- Assistant credits remain only for the narrative digests (AI news, AI-dev, and any bookmark prose beyond the exported files and the offline theme file).

## Issues and PR #69

| Item | Recommendation | Why |
| --- | --- | --- |
| #60 | Do not use it for these digests. Close it only if the owner has dropped the synthetic Drive sandbox. | #60 publishes synthetic `shared_context` into a sandbox and forbids real bookmark text. The three routines are real digests. |
| #62 | Do not retarget it at real bookmarks. Supersede it for this digest problem. | #62 is unattended synthetic publication. Pointing it at real bookmark Markdown would cross the synthetic boundary. |
| #65 | Leave open until the owner finishes or abandons the 2026-10-18 recovery reconciliation. | It is a one-time registry repair, not a scheduler. |
| PR #69 | Leave open as the read-only caller for #65. Do not treat it as the digest uploader. | It reads Drive to reconcile that incident. It does not copy digest files, and it is still unmerged. |

## Consequences

INDEX.md, keywords.md, open-loops.md, and the Context indexes stay untouched by x-context and by this script. The script plans a copy of a directory the owner names. It does not decide which files inside that directory are safe.
