"""Plan a bounded live thread batch without calling X.

The printed figures use the Issue #80 prices recorded on 2026-11-27
($0.005 per Post resource, $0.010 per User resource). They are a worst
case, not an invoice, and must be re-checked against current X
documentation before the owner approves a live run.
"""

from __future__ import annotations

from . import bookmark_threads_v2
from .bookmark_enrichment import Snapshot as EnrichmentSnapshot
from .bookmark_store import StoreSnapshot

PRICE_POST_USD = "0.005"
PRICE_USER_USD = "0.010"
PRICE_DATE = "2026-11-27"
PRICE_SOURCE = (
    "Issue #80 formula recorded 2026-11-27 and repeated in SPEC-0011: "
    "$0.005 per Post resource and $0.010 per User resource. "
    "Re-check current X pay-per-use documentation before a live run. "
    "Overlap is not subtracted. This is not an invoice."
)


def _millis(usd: str) -> int:
    whole, frac = usd.split(".")
    return int(whole) * 1000 + int(frac)


def _usd(millis: int) -> str:
    return f"{millis // 1000}.{millis % 1000:03d}"


def build_plan(
    bookmarks: StoreSnapshot,
    enrichment: EnrichmentSnapshot,
    *,
    v1_value: dict | None,
    v2_value: dict | None,
    max_bookmarks: int,
    max_requests: int,
    scope: str,
    seed_mode: str,
    walkup: int,
    pages: int,
    max_results: int,
    now: str,
    full_archive_enabled: bool,
    refresh_partial: bool,
    output_dir: str,
) -> dict[str, object]:
    """Same bookmark order and request cap as ``thread capture --from-saved``."""
    chosen = bookmark_threads_v2.select_saved_bookmarks(
        bookmarks, v1_value, v2_value, refresh_partial=refresh_partial,
    )[:max_bookmarks]
    stored_posts = (v2_value or {}).get("posts", {}) if isinstance(v2_value, dict) else {}
    budget = 0
    worst = 0
    started_ids: list[str] = []
    not_attempted = 0
    for index, post_id in enumerate(chosen):
        _subject, _seeds, need, rows = bookmark_threads_v2.estimate_bookmark(
            bookmarks, enrichment, post_id,
            v1_value=v1_value, stored_posts=stored_posts,
            scope=scope, seed_mode=seed_mode, walkup=walkup, pages=pages,
            max_results=max_results, now=now, full_archive_enabled=full_archive_enabled,
        )
        if budget + need > max_requests:
            not_attempted = len(chosen) - index
            break
        budget += need
        worst += sum(_millis(str(row[3]["worst_usd"])) for row in rows)
        started_ids.append(post_id)
    return {
        "diagnostic": "plan",
        "operation": "live_run",
        "bookmark_count": len(started_ids),
        "started_ids": started_ids,
        "selected_before_cap": len(chosen),
        "not_attempted": not_attempted,
        "max_bookmarks": max_bookmarks,
        "max_requests": max_requests,
        "planned_requests": budget,
        "worst_usd": _usd(worst),
        "output_dir": output_dir,
        "price_post_usd": PRICE_POST_USD,
        "price_user_usd": PRICE_USER_USD,
        "price_date": PRICE_DATE,
        "price_source": PRICE_SOURCE,
        "provider_requests_attempted": 0,
        "issue_80_closed_by_this_command": False,
    }
