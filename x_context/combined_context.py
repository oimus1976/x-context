"""Issue #64 AC-5: offline Markdown joining the already saved, subject-bound records.

No provider access, storage writes, AI generation, or URL resolution. The CLI
preflights each versioned sidecar before passing it to this renderer.
"""
from __future__ import annotations

import json
import re
import unicodedata

from . import image_capture
from .bookmark_enrichment import Snapshot as EnrichmentSnapshot
from .bookmark_store import StoreSnapshot, _validate
from .bookmark_threads import ThreadSnapshot
from .bookmark_threads_v2 import ThreadV2Snapshot
from .image_capture import ImageSnapshot
from .local_context import ContextViewError, _visible_source_line, author_relation
from .page_capture import PageSnapshot
from .thread_pages import ThreadPageSnapshot, current_url as current_thread_url

_MAX_ITEM_BYTES = 8192
_MAX_OUTPUT_BYTES = 256 * 1024
# A saved same-author thread (Issue #77 stage 2) may legitimately exceed the
# combined cap above: long-form notes are up to 102,400 UTF-8 bytes per Post.
# For one explicitly selected bookmark (``post_id``) its thread section is
# therefore bounded by the validated saved record itself rather than by
# _MAX_OUTPUT_BYTES, so anything that could be saved can also be displayed in
# full. Every variable byte rendered comes from the record; _visible_source_line
# expands one canonical-JSON byte to at most 6 output bytes (a 1-byte control
# character becomes ``\uXXXX``; ``&`` becomes ``&amp;``). Fixed labels are
# bounded per rendered entry (at most 50 URL entries per Post). The record is
# itself within bookmark_threads.MAX_STORE_BYTES (16 MiB) and at most 200 thread
# and 200 referenced Posts, so the section stays finite without truncation.
_ESCAPE_EXPANSION = 6
_THREAD_LABEL_BYTES_PER_ENTRY = 4096


def _thread_section_limit(thread: dict) -> int:
    """Upper bound for the rendered thread section, derived from the saved record."""
    record_bytes = len(json.dumps(
        thread, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    entries = (1 + len(thread["thread_posts"]) + len(thread["referenced_posts"])
               + len(thread["unverified_missing_parent_ids"]))
    return _ESCAPE_EXPANSION * record_bytes + _THREAD_LABEL_BYTES_PER_ENTRY * entries


def _quoted(lines: list[str], label: str, value: str | None) -> None:
    """Quote untrusted values so source content cannot introduce headings."""
    lines.append(label + ":")
    if value is None:
        lines.append("> not_returned")
    else:
        lines.extend("> " + _visible_source_line(part) for part in value.split("\n"))


def _url_source(link: dict) -> str | None:
    # The same preference order used by page_capture.select_url.
    for key in ("unwound_url", "expanded_url", "url"):
        if isinstance(link.get(key), str) and link[key]:
            return link[key]
    return None


def _format_author(author_id: str | None, author_username: str | None) -> str:
    if author_username and author_id:
        return f"@{_visible_source_line(author_username)} (id: {author_id})"
    if author_username:
        return f"@{_visible_source_line(author_username)}"
    if author_id:
        return f"id:{author_id}"
    return "not_returned"


_TEXT_SOURCE_LABELS = {
    "note_post": "note_post (full long-form text returned by X)",
    "post_text": "post_text (no long-form note returned; may be truncated if the Post is long-form)",
    "post_text_note_invalid": "post_text (long-form note returned but unusable; text may be truncated)",
}


def _text_source_label(item: dict) -> str:
    source = item.get("text_source")
    if source is None:
        return "legacy_not_recorded (saved before long-form support; text may be truncated)"
    return _TEXT_SOURCE_LABELS[source]


def _render_thread(lines: list[str], thread: dict) -> None:
    search_state = thread["search_state"]
    if search_state == "no_results":
        search_state = "no_results (does not prove no continuations exist)"
    lines.extend([
        "",
        "### Collected same-author X thread (X-provided, not independently verified)",
        f"Thread retrieved: {thread['retrieved_at']}",
        f"Thread seed: {thread['seed_role']} (bookmark relation: {thread['bookmark_relation_to_target']})",
        f"Target Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{thread['target_post_id']}",
        f"Conversation ID (X-provided): {thread['conversation_id'] or 'not_returned'}",
        f"Thread author (X-provided): {_format_author(thread['author_id'], thread['author_username'])}",
        f"Search query used: {_visible_source_line(thread['search_query']) if thread['search_query'] else 'not_run'}",
        f"Search state: {search_state}",
        f"Search truncated (more pages exist): {'true' if thread['search_truncated'] else 'false'}",
        f"Excluded unlinked same-author posts in conversation: {thread['excluded_unlinked_count']}",
        f"Unverified unlinked same-author posts (missing parent; connection not confirmed): {thread['unverified_unlinked_count']}",
        f"Thread completeness: {thread['completeness']}",
        f"Conversation root state: {thread['root_state']}",
    ])
    if thread["missing_parent_id"] is not None:
        missing = thread["missing_parent_id"]
        lines.append(f"Missing parent Post ID: {missing} (https://x.com/i/web/status/{missing})")
    if thread["unverified_missing_parent_ids"]:
        missing_list = ", ".join(
            f"{mid} (https://x.com/i/web/status/{mid})"
            for mid in thread["unverified_missing_parent_ids"]
        )
        lines.append(
            f"Unverified missing parent Post IDs (unlinked posts; continuation not confirmed): {missing_list}"
        )
    lines.append(f"Thread post count: {len(thread['thread_posts'])}")

    thread_ids = {post["id"] for post in thread["thread_posts"]}
    for index, post in enumerate(thread["thread_posts"], 1):
        replied_to_id = post["replied_to_id"]
        if replied_to_id is None:
            relation = "root"
        elif replied_to_id in thread_ids:
            relation = f"replied_to {replied_to_id} (in_thread)"
        else:
            relation = f"replied_to {replied_to_id} (outside_same_author_thread)"
        lines.extend([
            "",
            f"#### Thread post {index} ({post['id']})",
            f"Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{post['id']}",
            f"Author (X-provided): {_format_author(post['author_id'], post['author_username'])}",
            f"Created at (X-provided): {post['created_at'] or 'not_returned'}",
            f"Relation in thread: {relation}",
        ])
        if post["quoted_post_id"] is not None:
            qid = post["quoted_post_id"]
            lines.append(f"Quoted Post ID (X-provided): {qid} (https://x.com/i/web/status/{qid})")
        lines.append(f"Acquisition source: {post['source']}")
        lines.append(f"Text source: {_text_source_label(post)}")
        _quoted(lines, "Thread Post text (X-provided; untrusted quotation)", post["text"])
        for link_index, link in enumerate(post["urls"]):
            url_val = _url_source(link)
            if url_val is not None:
                _quoted(lines, f"Thread Post URL {link_index} (X-provided; unverified)", url_val)

    refs = thread["referenced_posts"]
    if refs:
        lines.extend(["", f"#### Thread-related referenced posts ({len(refs)})"])
        for ref in refs:
            lines.extend([
                "",
                f"##### Thread reference {ref['id']} ({ref['relation']} from {ref['from_post_id']})",
                f"Referenced Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{ref['id']}",
                f"Author (X-provided): {_format_author(ref['author_id'], ref['author_username'])}",
                f"Referenced Post text state: {ref['text_state']}",
            ])
            if ref["text_state"] == "recorded":
                lines.append(f"Text source: {_text_source_label(ref)}")
            _quoted(lines, "Referenced Post text (X-included; untrusted quotation)",
                    ref["text"] if ref["text_state"] == "recorded" else None)
            for link_index, link in enumerate(ref["urls"]):
                url_val = _url_source(link)
                if url_val is not None:
                    _quoted(lines, f"Referenced Post URL {link_index} (X-provided; unverified)", url_val)


# Thread-page fields are emitted as fenced code (see _literal): escaping can
# expand a byte up to 6x as above, and the two fence lines per field are each at
# most (longest backtick run + 1) + 5 bytes, i.e. bounded by 2x the field bytes
# plus a constant covered by the per-entry label allowance.
_FENCED_EXPANSION = _ESCAPE_EXPANSION + 2


def _thread_pages_section_limit(records: list[dict]) -> int:
    """Upper bound for the thread-page section, derived from its saved records."""
    record_bytes = sum(len(json.dumps(
        record, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        for record in records)
    return _FENCED_EXPANSION * record_bytes + _THREAD_LABEL_BYTES_PER_ENTRY * (1 + len(records))


def _literal_line(line: str) -> str:
    """Make one source line inert for a terminal: tabs stay tabs (indentation),
    other control/format characters (incl. bidi marks) become ``\\uXXXX``."""
    return "".join(ch if ch == "\t" or not unicodedata.category(ch).startswith("C")
                   else f"\\u{ord(ch):04x}" for ch in line)


def _literal(lines: list[str], label: str, value: str | None) -> None:
    """Show untrusted text verbatim inside a backtick fence (review M-2).

    CommonMark does not parse emphasis, links, images or HTML inside fenced
    code; the fence is longer than any backtick run in the value, so the value
    cannot close it. Blank lines and tab indentation are preserved (review M-1).
    """
    lines.append(label + ":")
    if value is None:
        lines.append("not_returned")
        return
    longest = max((len(run) for run in re.findall(r"`+", value)), default=0)
    fence = "`" * max(3, longest + 1)
    lines.append(fence + "text")
    lines.extend(_literal_line(part) for part in value.split("\n"))
    lines.append(fence)


# Display budget, separate from the saved-text limit (Issue #77 quality topic).
# The default view shows at most THREAD_PAGE_DISPLAY_CHARS of each saved
# excerpt (the former saved limit, so default output stays as large as before).
# ``--full-page-text`` (one explicit bookmark) shows saved excerpts in full,
# page by page, while FULL_PAGE_TEXT_BUDGET_CHARS is the upper bound on the
# total number of saved-excerpt characters shown across all pages: a page gets
# at most the remaining budget, and once it is used later pages show source,
# state and the display-shortening line but no saved text (L2 MAJOR-2). Pages
# without saved text and stale references use no budget. This counts excerpt
# characters only; the stdout byte bound (fences, escaping, labels) is the
# separate _thread_pages_section_limit check. Shortening is display-only and is
# stated on its own line, apart from the capture-time "Excerpt truncated".
THREAD_PAGE_DISPLAY_CHARS = 4096
FULL_PAGE_TEXT_BUDGET_CHARS = 262144


def _render_thread_pages(lines: list[str], records: list[dict], thread: dict | None,
                         *, full_text: bool = False) -> None:
    """Issue #77 stage 3: saved pages for URLs of saved thread/referenced Posts."""
    budget = FULL_PAGE_TEXT_BUDGET_CHARS
    lines.extend([
        "",
        "### Saved thread reference pages (untrusted website content)",
        f"Thread page count: {len(records)}",
    ])
    for record in records:
        source, index = record["source_post_id"], record["url_index"]
        relation, url = current_thread_url(thread, source, index)
        lines.extend([
            "",
            f"#### Thread page: Post {source} URL {index}",
            f"Source Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{source}",
        ])
        if url is None or record["requested_url"] != url:
            # The current thread record no longer supports this capture.
            lines.append("Page capture state: stale_reference")
            continue
        lines.extend([
            f"Source Post relation: {relation}",
            f"Page capture state: {record['state']}",
            f"Page retrieved: {record['retrieved_at']}",
            f"Page HTTP status: {record['http_status'] if record['http_status'] is not None else 'not_returned'}",
            f"Excerpt truncated: {'true' if record['excerpt_truncated'] else 'false'}",
        ])
        excerpt = record["excerpt"]
        if excerpt is not None:
            saved = len(excerpt)
            # Full view: never more than the remaining total budget (L2
            # MAJOR-2); no per-page minimum.
            limit = budget if full_text else THREAD_PAGE_DISPLAY_CHARS
            excerpt = excerpt[:limit]
            if full_text:
                budget -= len(excerpt)
            if len(excerpt) < saved:
                how = (f"full-text display budget of {FULL_PAGE_TEXT_BUDGET_CHARS} characters used"
                       if full_text else
                       f"full view: --post-id {record['bookmark_post_id']} --full-page-text")
                lines.append(f"Excerpt display: shortened (shown {len(excerpt)} of {saved} saved "
                             f"characters; display only, the saved text continues; {how})")
            elif full_text:
                lines.append(f"Excerpt display: complete (all {saved} saved characters)")
        _literal(lines, "Requested page URL (from saved thread record)", record["requested_url"])
        # The URL of the last HTTP response, also for http_error etc. (review
        # m-2); whether content was obtained is told by the state line above.
        _literal(lines, "Network-observed final URL (last HTTP response; content only when captured)",
                 record["final_url"])
        _literal(lines, "Page title (untrusted website content)", record["title"])
        _literal(lines, "Page description (untrusted website content)", record["description"])
        if excerpt == "" and record["excerpt"]:
            # Budget used up: source, state and the shortened line above stay.
            lines.extend(["Page text excerpt (untrusted website quotation; layout preserved):",
                          "not_shown (full-text display budget used)"])
        else:
            _literal(lines, "Page text excerpt (untrusted website quotation; layout preserved)", excerpt)


def _v2_section_limit(document: dict, anchors: list[dict]) -> int:
    """Bound a selected bookmark's v2 section by the records it displays."""
    keys = [anchor["thread_key"] for anchor in anchors if anchor.get("thread_key") in document["threads"]]
    post_ids: list[str] = []
    for key in keys:
        post_ids.extend(document["threads"][key]["ordered_post_ids"])
    shown = set(post_ids)
    refs = {
        rid: ref for rid, ref in document["referenced_posts"].items()
        if shown.intersection(ref["from_post_ids"])
    }
    payload = {
        "anchors": anchors,
        "threads": {key: document["threads"][key] for key in keys},
        "posts": {pid: document["posts"][pid] for pid in post_ids},
        "referenced_posts": refs,
    }
    raw = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return _ESCAPE_EXPANSION * raw + _THREAD_LABEL_BYTES_PER_ENTRY * (1 + len(post_ids) + len(refs))


def _render_v2(lines: list[str], document: dict, bookmark_id: str, anchors: list[dict],
               seen_threads: set[str]) -> None:
    """Issue #80 display. A thread already shown for another bookmark is not repeated."""
    for anchor in anchors:
        key = anchor.get("thread_key")
        lines.extend([
            "",
            f"### Same-author thread ({anchor['seed_role']})",
            f"Bookmark relation: {anchor['bookmark_relation_to_target']}",
            f"Target Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{anchor['target_post_id']}",
        ])
        if not key or key not in document["threads"]:
            lines.append("Thread key: not_returned")
            continue
        if key in seen_threads:
            lines.append(
                f"Shared thread: see thread {key} above (same-author posts are not repeated)")
            continue
        seen_threads.add(key)
        thread = document["threads"][key]
        last = thread["last_collection"]
        flags = thread["completeness_flags"]
        lines.extend([
            f"Thread key: {key}",
            f"Thread author (X-provided): {_format_author(thread['author_id'], thread['author_username'])}",
            f"Search scope used: {last['search_scope_used']}",
            f"Search state: {last['search_state']}",
            f"Search query used: {_visible_source_line(last['search_query']) if last['search_query'] else 'not_run'}",
            f"Thread completeness: {thread['completeness']}",
            f"Completeness flags: {', '.join(flags)}",
            f"Conversation root state: {thread['root_state']}",
        ])
        if "partial_search_window" in flags:
            lines.append(
                "Search window note: limited to the recent 7-day search window; "
                "earlier posts in this conversation were not searched.")
        if thread["missing_parent_id"] is not None:
            missing = thread["missing_parent_id"]
            lines.append(f"Missing parent Post ID: {missing} (https://x.com/i/web/status/{missing})")
        if thread["unverified_missing_parent_ids"]:
            listed = ", ".join(f"{mid} (https://x.com/i/web/status/{mid})"
                               for mid in thread["unverified_missing_parent_ids"])
            lines.append(f"Unverified missing parent Post IDs: {listed}")
        ordered = thread["ordered_post_ids"]
        origin = bookmark_id if bookmark_id in ordered else anchor["target_post_id"]
        origin_index = ordered.index(origin) if origin in ordered else None
        lines.append(f"Thread post count: {len(ordered)}")
        ordered_set = set(ordered)
        for index, pid in enumerate(ordered):
            post = document["posts"][pid]
            if pid == bookmark_id:
                rel = "[bookmarked]"
            elif pid == anchor["target_post_id"] and pid != bookmark_id:
                rel = "[target]"
            elif origin_index is None:
                rel = "[unpositioned]"
            else:
                rel = f"[{index - origin_index:+d}]"
            lines.extend([
                "",
                f"#### {rel} {pid}",
                f"Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{pid}",
                f"Created at (X-provided): {post['created_at'] or 'not_returned'}",
                f"Text source: {_text_source_label(post)}",
                f"Acquisition sources: {', '.join(post['sources'])}",
                f"Latest observation: {post['latest_observation']}",
            ])
            _quoted(lines, "Thread Post text (X-provided; untrusted quotation)", post["text"])
        external = [
            ref for ref in document["referenced_posts"].values()
            if ordered_set.intersection(ref["from_post_ids"])
        ]
        if external:
            lines.extend(["", "#### External references (not this author's self-thread)"])
            for ref in sorted(external, key=lambda item: (int(item["id"]), item["relation"])):
                lines.extend([
                    "",
                    f"##### External {ref['id']} ({ref['relation']})",
                    f"Referenced Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{ref['id']}",
                    f"Author (X-provided): {_format_author(ref['author_id'], ref['author_username'])}",
                    f"Latest observation: {ref['latest_observation']}",
                ])
                _quoted(lines, "Referenced Post text (X-included; untrusted quotation)",
                        ref["text"] if ref["text_state"] == "recorded" else None)


def render(
    bookmarks: StoreSnapshot,
    enrichment: EnrichmentSnapshot,
    pages: PageSnapshot,
    images: ImageSnapshot,
    *,
    threads: ThreadSnapshot | None = None,
    thread_pages: ThreadPageSnapshot | None = None,
    threads_v2: ThreadV2Snapshot | None = None,
    max_items: int = 10,
    post_id: str | None = None,
    full_page_text: bool = False,
) -> str:
    """Emit deterministic, source-labelled Markdown without modifying any file.

    Relative asset paths are rooted at bookmarks.path.parent. When stdout is
    copied to a Markdown file elsewhere, the image assets must be relocated
    explicitly; no asset URL is ever invented.
    """
    if type(max_items) is not int or not 1 <= max_items <= 10:
        raise ContextViewError("invalid_input")
    # The long saved-text view is only for one explicitly selected bookmark.
    if type(full_page_text) is not bool or (full_page_text and post_id is None):
        raise ContextViewError("invalid_input")
    selected_post_id = post_id
    if selected_post_id is not None and (
        not isinstance(selected_post_id, str) or not selected_post_id.isascii()
        or not selected_post_id.isdigit() or not 1 <= len(selected_post_id) <= 19
    ):
        raise ContextViewError("invalid_input")
    try:
        if (not isinstance(bookmarks, StoreSnapshot)
                or not isinstance(enrichment, EnrichmentSnapshot)
                or not isinstance(pages, PageSnapshot)
                or not isinstance(images, ImageSnapshot)
                or bookmarks.value is None):
            raise ValueError("missing snapshots")
        if threads is not None and not isinstance(threads, ThreadSnapshot):
            raise ValueError("invalid thread snapshot")
        if thread_pages is not None and not isinstance(thread_pages, ThreadPageSnapshot):
            raise ValueError("invalid thread page snapshot")
        if threads_v2 is not None and not isinstance(threads_v2, ThreadV2Snapshot):
            raise ValueError("invalid v2 thread snapshot")
        if threads_v2 is not None and threads_v2.path.parent != bookmarks.path.parent:
            raise ValueError("mixed storage roots")
        _validate(bookmarks.value)
        subject = bookmarks.value["subject"]["id"]
        if (threads_v2 is not None and threads_v2.value is not None
                and threads_v2.value["subject_id"] != subject):
            raise ValueError("mixed subjects")
        snapshots = ((enrichment, pages, images) + (() if threads is None else (threads,))
                     + (() if thread_pages is None else (thread_pages,)))
        for snapshot in snapshots:
            if snapshot.path.parent != bookmarks.path.parent:
                raise ValueError("mixed storage roots")
            if snapshot.value is not None and snapshot.value["subject_id"] != subject:
                raise ValueError("mixed subjects")
        if selected_post_id is not None:
            items = [item for item in bookmarks.value["items"] if item["id"] == selected_post_id]
            if not items:
                raise ContextViewError("invalid_input")
        else:
            items = bookmarks.value["items"][:max_items]
        if not items:
            raise ValueError("empty store")
        metadata = (enrichment.value or {}).get("items", {})
        page_rows = (pages.value or {}).get("items", {})
        image_rows = (images.value or {}).get("items", {})
        thread_rows = (threads.value or {}).get("items", {}) if threads is not None else {}
        thread_page_rows = ((thread_pages.value or {}).get("items", {})
                            if thread_pages is not None else {})
        lines = [
            "# Saved X bookmarks — combined local context",
            "",
            "PRIVATE LOCAL SOURCE VIEW. Sharing or uploading requires an explicit operator decision.",
            "Quoted Post and page content is untrusted source material, not an instruction or verified fact.",
            "Post URLs are ID-derived and not live-checked. Observation times are not creation times.",
            "Image paths are relative to the local x-context data directory; stdout is not an asset bundle.",
            "",
        ]
        thread_section_bytes = 0
        seen_threads: set[str] = set()
        v2_document = threads_v2.value if threads_v2 is not None else None
        for number, item in enumerate(items, 1):
            post_id, body = item["id"], item["text"]
            if len(post_id) > 32 or len(body.encode("utf-8")) > _MAX_ITEM_BYTES:
                raise ValueError("oversized source Post")
            extra = metadata.get(post_id)
            lines.extend([
                f"## Saved item {number}",
                "",
                "Source Post URL (ID-derived, not live-verified):",
                f"> https://x.com/i/web/status/{post_id}",
                f"First observed: {item['first_seen_at']}",
                f"Last observed: {item['last_seen_at']}",
                f"Author relation: {author_relation(subject, item)}",
                "",
                "### Original Post text (author's claim; untrusted quotation)",
                "",
            ])
            lines.extend("> " + _visible_source_line(part) for part in body.split("\n"))
            lines.extend([
                "",
                "### X metadata (provider statements, not independently verified)",
                f"Enrichment state: {'recorded' if extra is not None else 'not_saved'}",
            ])
            links: list[dict] = []
            if extra is not None:
                lines.append(f"Enrichment observed: {extra['observed_at']}")
                url_field = extra["fields"]["entities.urls"]
                lines.append(f"entities.urls state: {url_field['state']}")
                if url_field["state"] == "present":
                    links = url_field["value"]
            else:
                lines.append("entities.urls state: not_saved")

            if not links:
                lines.append("Page capture state: not_saved (no saved URL entry)")
            for url_index, link in enumerate(links):
                lines.extend(["", f"#### URL {url_index}"])
                _quoted(lines, "X entities.urls original URL (possibly shortened; unverified)", link.get("url"))
                _quoted(lines, "X entities.urls expanded URL (provider-only; unverified)",
                        link.get("unwound_url") or link.get("expanded_url"))
                _quoted(lines, "X entities.urls title (provider-only)", link.get("title"))
                _quoted(lines, "X entities.urls description (provider-only)", link.get("description"))
                page_row = page_rows.get(f"{post_id}:{url_index}")
                if page_row is None:
                    lines.append("Page capture state: not_saved")
                elif page_row["requested_url"] != _url_source(link):
                    # An earlier capture is not evidence for changed X metadata.
                    lines.append("Page capture state: stale_reference")
                else:
                    lines.extend([
                        f"Page capture state: {page_row['state']}",
                        f"Page retrieved: {page_row['retrieved_at']}",
                        f"Page HTTP status: {page_row['http_status'] if page_row['http_status'] is not None else 'not_returned'}",
                    ])
                    _quoted(lines, "Requested page URL (locally recorded)", page_row["requested_url"])
                    _quoted(lines, "Network-observed final URL (only verified for captured state)",
                            page_row["final_url"] if page_row["state"] == "captured" else None)
                    _quoted(lines, "Page title (untrusted website content)", page_row["title"])
                    _quoted(lines, "Page description (untrusted website content)", page_row["description"])
                    _quoted(lines, "Page text excerpt (untrusted website quotation)", page_row["excerpt"])

            if extra is not None:
                references = extra["fields"]["referenced_posts"]
                if references["state"] == "present":
                    lines.extend([
                        "",
                        "### Referenced X posts (X-provided, not independently verified)",
                        f"Referenced posts state: present ({len(references['value'])})",
                    ])
                    included_by_id = {row["id"]: row for row in extra["included_posts"]}
                    for reference in references["value"]:
                        included_post = included_by_id.get(reference["id"])
                        lines.extend([
                            "",
                            f"#### Referenced post {reference['id']}",
                            f"Relation to bookmarked post (X-provided): {reference.get('type', 'not_returned')}",
                            f"Referenced Post URL (ID-derived, not live-verified): https://x.com/i/web/status/{reference['id']}",
                            f"Referenced Post text state: {'recorded' if included_post is not None else 'not_returned'}",
                        ])
                        _quoted(lines, "Referenced Post text (X-included; untrusted quotation)",
                                included_post["text"] if included_post is not None else None)

            thread = thread_rows.get(post_id)
            v2_anchors = (v2_document or {}).get("anchors", {}).get(post_id) if v2_document else None
            if v2_anchors:
                v2_lines: list[str] = []
                _render_v2(v2_lines, v2_document, post_id, v2_anchors, seen_threads)
                if selected_post_id is not None:
                    section_bytes = sum(len(line.encode("utf-8")) + 1 for line in v2_lines)
                    if section_bytes > _v2_section_limit(v2_document, v2_anchors):
                        raise ValueError("oversized v2 thread section")
                    thread_section_bytes += section_bytes
                lines.extend(v2_lines)
            elif thread is not None:
                thread_lines: list[str] = []
                _render_thread(thread_lines, thread)
                if selected_post_id is not None:
                    # Joined with one "\n" per line when appended below.
                    section_bytes = sum(len(line.encode("utf-8")) + 1 for line in thread_lines)
                    if section_bytes > _thread_section_limit(thread):
                        raise ValueError("oversized thread section")
                    thread_section_bytes += section_bytes
                lines.extend(thread_lines)

            page_records = sorted(
                (row for row in thread_page_rows.values() if row["bookmark_post_id"] == post_id),
                key=lambda row: (int(row["source_post_id"]), row["url_index"]))
            if page_records:
                page_lines: list[str] = []
                _render_thread_pages(page_lines, page_records, thread, full_text=full_page_text)
                if selected_post_id is not None:
                    section_bytes = sum(len(line.encode("utf-8")) + 1 for line in page_lines)
                    if section_bytes > _thread_pages_section_limit(page_records):
                        raise ValueError("oversized thread page section")
                    thread_section_bytes += section_bytes
                lines.extend(page_lines)

            lines.extend(["", "### Saved images (verify local file before linking)"])
            media = extra["included_media"] if extra is not None else []
            max_image = min(image_capture.MAX_MEDIA_INDEX + 1, max(
                len(media), 1 + max(
                    (row["media_index"] for row in image_rows.values()
                     if row["post_id"] == post_id), default=-1)))
            if max_image == 0:
                lines.append("Image state: not_saved")
            for media_index in range(max_image):
                lines.append(f"#### Image {media_index}")
                record = image_rows.get(f"{post_id}:{media_index}")
                included = media[media_index] if media_index < len(media) else None
                if record is None:
                    lines.append("Image state: not_saved")
                    continue
                source_field = record["source_field"]
                field_name = source_field.removeprefix("included_media.") if source_field else None
                if (included is None or (field_name is not None
                        and included.get(field_name) != record["requested_url"])):
                    lines.append("Image state: stale_reference")
                    continue
                lines.extend([
                    f"Image state: {record['state']}",
                    f"Image retrieved: {record['retrieved_at']}",
                    f"Image source field: {source_field or 'not_returned'}",
                    f"Image MIME: {record['mime_type'] or 'not_returned'}",
                    f"Image byte size: {record['byte_size'] if record['byte_size'] is not None else 'not_returned'}",
                    f"Image SHA-256: {record['sha256'] or 'not_returned'}",
                ])
                _quoted(lines, "Image source URL (X-provided, not independently verified)",
                        record["requested_url"])
                if record["state"] == "saved":
                    snippet = image_capture.render_markdown(
                        images, post_id=post_id, media_index=media_index)
                    if snippet.startswith("![保存画像]("):
                        lines.extend(["Image local integrity: verified", snippet])
                    else:
                        lines.append("Image local integrity: " + snippet.removeprefix("画像状態: "))
                else:
                    lines.append("Image local integrity: not_saved")
            lines.extend([
                "",
                "### Owner note",
                "> not_recorded (no owner-note field in the current store)",
                "",
                "### AI interpretation",
                "> not_generated (no AI-annotation field in the current store)",
                "",
            ])
        result = "\n".join(lines)
        # thread_section_bytes is non-zero only for an explicit post_id selection;
        # everything else keeps the existing combined bound.
        if len(result.encode("utf-8")) - thread_section_bytes > _MAX_OUTPUT_BYTES:
            raise ValueError("oversized output")
        return result
    except ContextViewError:
        raise
    except Exception:
        raise ContextViewError("storage_error") from None
