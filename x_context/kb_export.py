"""Offline PARA-shaped Markdown export of saved bookmarks.

No X API, no Google API, and no writes to the auto-rebuilt knowledge indexes.
The post text stays under the external heading. AI text is not generated.
The owner's judgment is recorded as not yet written.
"""

from __future__ import annotations

import json
from pathlib import Path

from .bookmark_enrichment import EnrichmentError, preflight as enrichment_preflight
from .bookmark_store import BookmarkStoreError, StoreSnapshot
from .bookmark_threads import ThreadStoreError
from .bookmark_threads_v2 import preflight as thread_v2_preflight

EXCERPT_CHARS = 280
LEDGER_NAME = "exported-post-ids-v1.json"
FORBIDDEN_FILENAMES = frozenset({"index.md", "keywords.md", "open-loops.md"})


class ExportError(ValueError):
    def __init__(self, category: str = "invalid_input") -> None:
        super().__init__(category)
        self.category = category
        self.may_have_occurred = False


def source_role(subject_id: str, item: dict) -> str:
    """Same three states as the context label, in a short token."""
    if "author_id" not in item:
        return "author_not_stored"
    if item.get("author_id") == subject_id:
        return "authenticated_subject"
    return "external_author"


def _forbidden(name: str) -> bool:
    lowered = name.casefold()
    if lowered in FORBIDDEN_FILENAMES:
        return True
    # Context indexes are rebuilt by another agent. Do not create one.
    return lowered.startswith("context") and "index" in lowered


def assert_output_dir(path: Path) -> None:
    if not isinstance(path, Path) or _forbidden(path.name):
        raise ExportError("invalid_input")
    if path.is_symlink():
        raise ExportError("storage_error")
    if not path.is_dir():
        raise ExportError("invalid_input")
    if any((parent / ".git").exists() for parent in path.resolve().parents):
        raise ExportError("storage_error")


def post_filename(post_id: str, last_seen_at: str) -> str:
    day = last_seen_at[:10].replace("-", "")
    if len(day) != 8 or not day.isdigit() or not post_id.isdigit():
        raise ExportError("storage_error")
    name = f"kb-x-bookmark-{post_id}-{day}.md"
    if _forbidden(name):
        raise ExportError("invalid_input")
    return name


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def provenance_lines(bookmark_id: str, enrichment_record: dict | None, v2_value: dict | None) -> list[str]:
    """Saved quote, link metadata, and same-author thread. No new network read."""
    lines: list[str] = []
    record = enrichment_record or {}
    fields = record.get("fields") or {}
    urls = fields.get("entities.urls") or {}
    if urls.get("state") == "present":
        lines.append("### Link metadata (X-provided; not page text)")
        for link in urls.get("value") or []:
            if not isinstance(link, dict):
                continue
            lines.append(f"- url: {link.get('url', '')}")
            if link.get("expanded_url"):
                lines.append(f"  expanded_url: {link['expanded_url']}")
            if link.get("title"):
                lines.append(f"  title: {link['title']}")
        lines.append("")
    refs = fields.get("referenced_posts") or {}
    included = {
        post.get("id"): post.get("text", "")
        for post in record.get("included_posts") or []
        if isinstance(post, dict)
    }
    quotes = [ref for ref in (refs.get("value") or []) if isinstance(ref, dict) and ref.get("type") == "quoted"]
    if refs.get("state") == "present" and quotes:
        lines.append("### Quoted post (X-included; untrusted quotation)")
        for ref in quotes:
            lines.append(f"- id: {ref.get('id', '')}")
            lines.append(f"  text: {included.get(ref.get('id'), '')}")
        lines.append("")
    if isinstance(v2_value, dict):
        posts = v2_value.get("posts") or {}
        threads = v2_value.get("threads") or {}
        rows = []
        for anchor in (v2_value.get("anchors") or {}).get(bookmark_id) or []:
            if not isinstance(anchor, dict):
                continue
            thread = threads.get(anchor.get("thread_key")) or {}
            for post_id in thread.get("ordered_post_ids") or []:
                post = posts.get(post_id) or {}
                sources = ",".join(post.get("sources") or [])
                rows.append(f"- {post_id} [{sources}] {post.get('text', '')}")
        if rows:
            lines.append("### Same-author thread (saved; source-labelled)")
            lines.extend(rows)
            lines.append("")
    return lines


def render_post(
    item: dict,
    *,
    subject_id: str,
    full_text: bool,
    enrichment_record: dict | None = None,
    v2_value: dict | None = None,
) -> str:
    text = item["text"]
    shortened = not full_text and len(text) > EXCERPT_CHARS
    body = text if full_text or not shortened else text[:EXCERPT_CHARS]
    role = source_role(subject_id, item)
    post_id = item["id"]
    lines = [
        "---",
        f"id: {_quote('x-bookmark-' + post_id)}",
        f"title: {_quote('X bookmark ' + post_id)}",
        "classification: \"0_Inbox\"",
        f"sources: {_quote('https://x.com/i/web/status/' + post_id)}",
        "scope: \"personal\"",
        "verification_status: unverified",
        "verification_evidence: \"\"",
        "approval_status: pending",
        "approved_by: \"\"",
        "approved_at: \"\"",
        f"updated_at: {_quote(item['last_seen_at'])}",
        "version: \"1\"",
        "change_reason: \"initial export\"",
        "previous_version: \"\"",
        "record_state: \"active\"",
        "---",
        "",
        f"Author relation: {role}",
        "",
        "## 【外部】投稿の内容（投稿者の主張・未検証）",
        "",
    ]
    if shortened:
        lines.append(
            f"Excerpt: shortened ({EXCERPT_CHARS} of {len(text)} characters). "
            "Full text: export --full-text"
        )
        lines.append("")
    lines.extend("> " + part for part in body.split("\n"))
    lines.extend([
        "",
        f"Source Post URL: https://x.com/i/web/status/{post_id}",
        "",
    ])
    lines.extend(provenance_lines(post_id, enrichment_record, v2_value))
    lines.extend([
        "## 【AI】解釈",
        "",
        "> not_generated",
        "",
        "## 【本人】判断：未記録",
        "",
        "> 未記録",
        "",
    ])
    return "\n".join(lines)


def _load_ledger(path: Path) -> list[str]:
    if not path.exists():
        return []
    if path.is_symlink() or _forbidden(path.name):
        raise ExportError("storage_error")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ExportError("storage_error") from None
    if (not isinstance(value, dict) or set(value) != {"schema_version", "post_ids"}
            or value["schema_version"] != "1" or not isinstance(value["post_ids"], list)):
        raise ExportError("storage_error")
    ids = value["post_ids"]
    if any(not isinstance(item, str) or not item.isdigit() for item in ids):
        raise ExportError("storage_error")
    if ids != sorted(set(ids)):
        raise ExportError("storage_error")
    return list(ids)


def _write_new(path: Path, text: str) -> None:
    if path.exists() or path.is_symlink() or _forbidden(path.name):
        raise ExportError("storage_error")
    path.write_text(text, encoding="utf-8", newline="\n")


def export_store(
    snapshot: StoreSnapshot,
    output: Path,
    *,
    full_text: bool = False,
    only_ids: frozenset[str] | None = None,
) -> dict[str, int]:
    """Write one Markdown file per new bookmark and update the id ledger."""
    if not isinstance(snapshot, StoreSnapshot) or snapshot.value is None:
        raise ExportError("storage_error")
    if type(full_text) is not bool:
        raise ExportError("invalid_input")
    assert_output_dir(output)
    try:
        enrichment = enrichment_preflight(snapshot)
        threads = thread_v2_preflight(snapshot)
    except (EnrichmentError, ThreadStoreError) as exc:
        raise ExportError(exc.category) from None
    enrichment_items = (enrichment.value or {}).get("items", {}) if enrichment.value else {}
    v2_value = threads.value
    ledger_path = output / LEDGER_NAME
    known = _load_ledger(ledger_path)
    known_set = set(known)
    subject_id = snapshot.value["subject"]["id"]
    written = 0
    skipped = 0
    new_ids: list[str] = []
    for item in snapshot.value["items"]:
        if only_ids is not None and item["id"] not in only_ids:
            continue
        if item["id"] in known_set:
            skipped += 1
            continue
        name = post_filename(item["id"], item["last_seen_at"])
        _write_new(output / name, render_post(
            item, subject_id=subject_id, full_text=full_text,
            enrichment_record=enrichment_items.get(item["id"]),
            v2_value=v2_value,
        ))
        new_ids.append(item["id"])
        written += 1
    if new_ids:
        payload = {
            "schema_version": "1",
            "post_ids": sorted(set(known) | set(new_ids)),
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
        tmp = output / ".exported-post-ids-v1.tmp"
        if tmp.exists() or tmp.is_symlink():
            raise ExportError("storage_error")
        tmp.write_text(raw, encoding="utf-8", newline="\n")
        tmp.replace(ledger_path)
    return {"exported": written, "skipped": skipped}


def refusal_error(exc: BookmarkStoreError) -> ExportError:
    return ExportError(exc.category)
