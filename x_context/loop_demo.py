"""Offline P4 loop on fixtures. No X call and no paid model.

collect source files -> keep their text under the external heading ->
run the deterministic theme step -> write AI findings and open
uncertainties -> the next pass reads that seed list.
"""

from __future__ import annotations

import json
from pathlib import Path

from .kb_export import ExportError, _forbidden, render_post
from .theme_file import keyword_grouper, write_theme_file

SEED_NAME = "next-seeds-v1.json"


def _load_fixture(path: Path) -> list[dict]:
    if not path.is_file() or path.is_symlink():
        raise ExportError("invalid_input")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ExportError("storage_error") from None
    if not isinstance(value, list) or not value:
        raise ExportError("invalid_input")
    return value


def _write_sources(items: list[dict], output: Path) -> None:
    for item in items:
        name = f"kb-x-bookmark-{item['id']}-{item['last_seen_at'][:10].replace('-', '')}.md"
        if _forbidden(name):
            raise ExportError("invalid_input")
        text = render_post(item, subject_id=item.get("subject_id", ""), full_text=True)
        (output / name).write_text(text, encoding="utf-8", newline="\n")


def run_loop(fixture: Path, output: Path) -> dict[str, int]:
    if not isinstance(output, Path) or output.is_symlink() or not output.is_dir() or _forbidden(output.name):
        raise ExportError("invalid_input")
    items = _load_fixture(fixture)
    _write_sources(items, output)
    write_theme_file(output, output / "themes.md", updated_at=items[0]["last_seen_at"])
    records = []
    for path in sorted(output.glob("kb-x-bookmark-*.md")):
        text = path.read_text(encoding="utf-8")
        external = text.split("## 【AI】", 1)[0]
        records.append((path.name, external))
    groups = keyword_grouper(records)
    findings = [name for name, _files in groups if name != "unthemed"]
    uncertain_files = []
    for name, files in groups:
        if name == "unthemed":
            uncertain_files.extend(files)
    finding_body = [
        "---",
        "verification_status: unverified",
        "approval_status: pending",
        "---",
        "",
        "## 【AI】新しい所見",
        "",
    ]
    if findings:
        finding_body.append("Themes with a hashtag, still unverified: " + ", ".join(findings) + ".")
    else:
        finding_body.append("> none")
    finding_body.append("")
    (output / "findings.md").write_text("\n".join(finding_body), encoding="utf-8", newline="\n")
    uncertain_ids = []
    for name in uncertain_files:
        # kb-x-bookmark-<id>-<date>.md
        uncertain_ids.append(name.split("-")[3])
    uncertainty = [
        "---",
        "verification_status: unverified",
        "approval_status: pending",
        "---",
        "",
        "## 【AI】未解決",
        "",
    ]
    if uncertain_ids:
        for post_id in uncertain_ids:
            uncertainty.append(f"- post {post_id}: no theme tag; see the linked source file")
    else:
        uncertainty.append("> none")
    uncertainty.append("")
    (output / "uncertainties.md").write_text("\n".join(uncertainty), encoding="utf-8", newline="\n")
    seed = {"schema_version": "1", "post_ids": uncertain_ids}
    (output / SEED_NAME).write_text(
        json.dumps(seed, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8", newline="\n",
    )
    # Second pass: only the seed ids are collected again.
    nxt = output / "next"
    nxt.mkdir()
    wanted = set(uncertain_ids)
    kept = 0
    for item in items:
        if item["id"] not in wanted:
            continue
        name = f"kb-x-bookmark-{item['id']}-{item['last_seen_at'][:10].replace('-', '')}.md"
        text = render_post(item, subject_id=item.get("subject_id", ""), full_text=True)
        (nxt / name).write_text(text, encoding="utf-8", newline="\n")
        kept += 1
    return {"sources": len(items), "findings": len(findings), "uncertainties": len(uncertain_ids), "next": kept}
