"""Group exported bookmark files into one AI-labelled theme file.

The grouper may read source text in memory. The file it writes does not
copy that text and does not copy the owner-judgment section. The default
grouper is offline and deterministic. Tests can pass another grouper.
No network and no paid model.
"""

from __future__ import annotations

from pathlib import Path
import json
import re

from .kb_export import ExportError, _forbidden

_HASHTAG = re.compile(r"#([0-9A-Za-z_]+)")


def keyword_grouper(records: list[tuple[str, str]]) -> list[tuple[str, list[str]]]:
    """Theme name is the first hashtag in the external section, else unthemed."""
    buckets: dict[str, list[str]] = {}
    for name, external_text in records:
        found = _HASHTAG.search(external_text or "")
        theme = found.group(1) if found else "unthemed"
        buckets.setdefault(theme, []).append(name)
    return [(theme, buckets[theme]) for theme in sorted(buckets)]


def _external_text(markdown: str) -> str:
    if "## 【外部】" not in markdown:
        return ""
    body = markdown.split("## 【外部】", 1)[1]
    if "## 【AI】" in body:
        body = body.split("## 【AI】", 1)[0]
    if "## 【本人】" in body:
        body = body.split("## 【本人】", 1)[0]
    return body


def render_theme_file(groups: list[tuple[str, list[str]]], *, updated_at: str) -> str:
    lines = [
        "---",
        "id: \"x-bookmark-themes\"",
        "title: \"AI themes for exported X bookmarks\"",
        "classification: \"Resources\"",
        "sources: \"exported kb-x-bookmark files\"",
        "scope: \"personal\"",
        "verification_status: unverified",
        "verification_evidence: \"\"",
        "approval_status: pending",
        "approved_by: \"\"",
        "approved_at: \"\"",
        f"updated_at: {json.dumps(updated_at, ensure_ascii=False)}",
        "version: \"1\"",
        "change_reason: \"initial theme file\"",
        "previous_version: \"\"",
        "record_state: \"active\"",
        "---",
        "",
        "## 【AI】テーマ",
        "",
        "This file is AI-labelled output. It links to source files and does not",
        "repeat the post text or the owner judgment.",
        "",
    ]
    if not groups:
        lines.append("> no_bookmarks")
        lines.append("")
    for theme, names in groups:
        lines.append(f"### {theme}")
        lines.append("")
        for name in names:
            lines.append(f"- [{name}]({name})")
        lines.append("")
    return "\n".join(lines)


def write_theme_file(
    source_dir: Path,
    output: Path,
    *,
    updated_at: str,
    grouper=keyword_grouper,
) -> dict[str, int]:
    if not isinstance(source_dir, Path) or not source_dir.is_dir() or source_dir.is_symlink():
        raise ExportError("invalid_input")
    if not isinstance(output, Path) or output.is_symlink() or _forbidden(output.name):
        raise ExportError("invalid_input")
    if output.exists():
        raise ExportError("storage_error")
    records = []
    for path in sorted(source_dir.glob("kb-x-bookmark-*.md")):
        if path.is_symlink() or _forbidden(path.name):
            raise ExportError("storage_error")
        records.append((path.name, _external_text(path.read_text(encoding="utf-8"))))
    groups = list(grouper(records))
    output.write_text(render_theme_file(groups, updated_at=updated_at), encoding="utf-8", newline="\n")
    return {"themes": len(groups), "bookmarks": len(records)}
