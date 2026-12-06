# P4 first-value loop (fixtures only)

SPEC-0000 P4 asks for a small loop: collect, keep provenance, hand it to an
AI step, record what is new and what is still open, and let that change the
next selection. This command does that on a JSON fixture. It does not call X
and it does not call a paid model.

```text
python -m x_context loop-demo --fixture bookmarks.json --output <existing dir>
```

Each fixture item needs `id`, `text`, and `last_seen_at`.

What the directory then holds:

| File | Role |
| --- | --- |
| `kb-x-bookmark-*.md` | Source text under `## 【外部】`, with the usual unverified frontmatter |
| `themes.md` | Offline AI theme file. Links only |
| `findings.md` | `## 【AI】新しい所見` — hashtag themes, still unverified and unapproved |
| `uncertainties.md` | `## 【AI】未解決` — bookmarks with no theme tag |
| `next-seeds-v1.json` | Ids to collect next |
| `next/` | Second pass. Only those seed ids |

A live collection is not part of this check. The seed file is the feedback.
