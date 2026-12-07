"""Issue #80: opt-in same-author thread collection beyond one full-archive page.

Stage-2 ``thread capture`` (no new flags) still writes ``bookmark-threads-v1.json``
and is not modified here. This module is used only when the caller selects a
search scope, a walk-up budget, extra search pages, a seed, or ``--plan``.

What it adds, for one explicit saved bookmark:

- walk up ``replied_to`` for the same author and the same ``conversation_id``,
  reusing posts already in hand, and stop at another author's post;
- choose Recent Search, Full-Archive Search, or no search before any request
  when the scope is ``auto``; never call the other search endpoint after a failure;
- keep the walk-up when search is refused by entitlement or spend cap;
- merge by Post ID into ``bookmark-threads-v2.json`` without deleting posts
  and without rewriting v1 or the bookmark store.

Other people's replies are not part of the self-thread. A search or lookup
that is rate-limited does not retry and does not replace a previously saved file.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from .bookmark_enrichment import Snapshot as EnrichmentSnapshot
from .bookmark_enrichment import _unique as unique_json
from .bookmark_store import StoreSnapshot
from .bookmark_threads import (
    ThreadStoreError,
    _ARCHIVE_EPOCH,
    _first_ref,
    _is_id,
    _is_retweet,
    _valid_urls,
    _is_digits,
    _valid_username,
    build_thread_query,
    reconstruct_same_author_thread,
    select_target,
)
from .bookmark_store import _timestamp
from . import x_api
from .x_api import RateLimitMetadata, Transport, XApiError

SCHEMA_VERSION = "2"
STORE_FILENAME = "bookmark-threads-v2.json"
V1_FILENAME = "bookmark-threads-v1.json"
MAX_STORE_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_WALKUP = 3
MAX_WALKUP_REQUESTS = 10
DEFAULT_MAX_SEARCH_PAGES = 1
MAX_SEARCH_PAGES = 3
DEFAULT_MAX_BOOKMARKS = 5
MAX_BOOKMARKS = 25
DEFAULT_MAX_REQUESTS = 20
MAX_REQUESTS = 100
SEARCH_ALL_MIN_INTERVAL_SECONDS = 1.1
RECENT_WINDOW = timedelta(days=7)
FULL_ARCHIVE_SEARCH_ENV = "X_CONTEXT_FULL_ARCHIVE_SEARCH"
V2_POST_FIELDS = x_api._POST_DETAIL_FIELDS + ",author_id,in_reply_to_user_id"

_SEARCH_SCOPES = frozenset(("auto", "recent", "all", "none"))
_RESOLVED_SCOPES = frozenset(("recent", "all", "none"))
_STORED_SCOPES = _RESOLVED_SCOPES | {"migrated_v1"}
_SEED_MODES = frozenset(("auto", "bookmarked", "quoted", "both"))
_SOURCES = frozenset((
    "post_lookup", "post_lookup_includes",
    "recent_search", "recent_search_includes",
    "full_archive_search", "full_archive_search_includes",
    "migrated_v1",
))
_COMPLETENESS = (
    "partial_truncated_and_missing_parent",
    "partial_walkup_budget",
    "partial_missing_parent",
    "partial_truncated",
    "partial_search_window",
    "lookup_only_missing_search_key",
    "walkup_only",
    "unverified_single_page",
)
_SEARCH_STATES = frozenset((
    "searched", "no_results", "truncated", "not_run",
    "unavailable_entitlement", "usage_blocked",
    "skipped_missing_author_or_conversation",
))
_OBSERVATIONS = frozenset(("returned", "not_returned"))
_PRIMARY_RANK = 3
_INCLUDE_RANK = 1
# A successful search is the only observation that can say a previously saved
# post was absent. Walk-up-only and a refused search do not mean that.
_ABSENCE_STATES = frozenset(("searched", "no_results", "truncated"))


@dataclass
class CollectStats:
    """Non-secret counters for one v2 command. Post text is not stored here."""

    requests_attempted: int = 0
    walkup_requests: int = 0
    search_pages: int = 0
    search_returned_count: int = 0
    post_lookup_rate_limit: RateLimitMetadata = field(default_factory=RateLimitMetadata)
    search_all_rate_limit: RateLimitMetadata = field(default_factory=RateLimitMetadata)
    search_recent_rate_limit: RateLimitMetadata = field(default_factory=RateLimitMetadata)


@dataclass(frozen=True)
class CollectResult:
    observations: tuple[dict, ...]
    terminal_category: str | None
    stats: CollectStats


@dataclass(frozen=True)
class ThreadV2Snapshot:
    path: Path = field(repr=False)
    raw: bytes | None = field(repr=False)
    value: dict | None = field(repr=False)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _default_sleep(seconds: float) -> None:
    time.sleep(seconds)


def _default_monotonic() -> float:
    return time.monotonic()


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def full_archive_enabled(environ: dict | None) -> bool:
    """True only for the exact non-secret opt-in. Any other value is off."""
    if not environ:
        return False
    return environ.get(FULL_ARCHIVE_SEARCH_ENV) == "1"


def within_recent_window(created_at: str, now: str) -> bool:
    """True when ``created_at`` is strictly less than 7 days before ``now``.

    Issue #80's acceptance boundary is 6 days 23 hours 59 minutes (still recent)
    and 7 days 1 minute (not recent). The recent-search product window is 7 days.
    """
    return _parse_time(now) - _parse_time(created_at) < RECENT_WINDOW


def decide_search_scope(
    created_at: str | None,
    now: str,
    *,
    full_archive_enabled: bool,
) -> str:
    """Choose recent, all, or none from local facts only. Never calls the network.

    Unknown or older-than-7-days ``created_at`` uses Full-Archive Search only
    when the owner set ``X_CONTEXT_FULL_ARCHIVE_SEARCH=1``; otherwise no search.
    """
    if not _timestamp(now):
        raise ThreadStoreError("invalid_input")
    if created_at is not None and not _timestamp(created_at):
        raise ThreadStoreError("invalid_input")
    if created_at is not None and within_recent_window(created_at, now):
        return "recent"
    if full_archive_enabled:
        return "all"
    return "none"


def estimate_bookmark(
    bookmarks: StoreSnapshot,
    enrichment: EnrichmentSnapshot,
    post_id: str,
    *,
    v1_value: dict | None,
    stored_posts: dict,
    scope: str,
    seed_mode: str,
    walkup: int,
    pages: int,
    max_results: int,
    now: str,
    full_archive_enabled: bool,
) -> tuple[str, tuple[tuple[str, str, str], ...], int, tuple]:
    """Worst case for one bookmark, using the same scope rule as ``--plan``.

    Search pages are omitted when the resolved scope is ``none``. The returned
    scopes are what a batch must pass as ``resolved_scopes`` so a later lookup
    cannot add a search this count did not reserve.
    """
    subject, seeds = select_seeds(bookmarks, enrichment, post_id, seed_mode)
    need = 0
    rows = []
    for target_id, seed_role, _relation in seeds:
        created = local_created_at({"posts": stored_posts}, v1_value, target_id) if scope == "auto" else None
        resolved = (decide_search_scope(created, now, full_archive_enabled=full_archive_enabled)
                    if scope == "auto" else scope)
        estimate_pages = 0 if resolved == "none" else pages
        estimate = worst_case_estimate(walkup, estimate_pages, max_results)
        need += int(estimate["max_requests"])
        rows.append((target_id, seed_role, resolved, estimate))
    return subject, seeds, need, tuple(rows)


def worst_case_estimate(walkup: int, pages: int, max_results: int) -> dict[str, int | str]:
    """Upper bound for one seed. Overlap across requests is not subtracted.

    Posts: lookup body + up to two includes, repeated for the lookup and each
    walk-up, plus up to two includes on every search hit.
    Users: one per lookup or walk-up, plus one per search hit.
    Dollars are millidollar-exact: $0.005 per Post and $0.010 per User.
    """
    requests = 1 + walkup + pages
    posts = 3 * (1 + walkup) + 3 * max_results * pages
    users = 1 + walkup + max_results * pages
    millis = posts * 5 + users * 10
    return {
        "max_requests": requests,
        "worst_post_resources": posts,
        "worst_user_resources": users,
        "worst_usd": f"{millis // 1000}.{millis % 1000:03d}",
    }


def local_created_at(v2_value: dict | None, v1_value: dict | None, target_id: str) -> str | None:
    """Created time of the conversation root, or of the target when the root is unknown.

    v2 wins over v1. A stored post with no ``created_at`` stays unknown; it does
    not fall through to a different file.
    """
    if v2_value is not None:
        post = v2_value.get("posts", {}).get(target_id)
        if isinstance(post, dict):
            return _created_from_known(v2_value.get("posts", {}), post)
    if v1_value is None:
        return None
    items = v1_value.get("items", {})
    if not isinstance(items, dict):
        return None
    for record in items.values():
        if not isinstance(record, dict):
            continue
        for post in record.get("thread_posts", ()):
            if isinstance(post, dict) and post.get("id") == target_id:
                return _created_from_v1(record, post)
    return None


def _created_from_known(posts: dict, post: dict) -> str | None:
    conversation_id = post.get("conversation_id")
    if conversation_id and conversation_id in posts:
        root_created = posts[conversation_id].get("created_at")
        if root_created:
            return root_created
    return post.get("created_at")


def _created_from_v1(record: dict, post: dict) -> str | None:
    conversation_id = post.get("conversation_id") or record.get("conversation_id")
    if conversation_id:
        for candidate in record.get("thread_posts", ()):
            if isinstance(candidate, dict) and candidate.get("id") == conversation_id and candidate.get("created_at"):
                return candidate["created_at"]
    return post.get("created_at")


def select_saved_bookmarks(
    bookmarks: StoreSnapshot,
    v1_value: dict | None,
    v2_value: dict | None,
    *,
    refresh_partial: bool,
) -> list[str]:
    """Bookmark ids in store order.

    ``only-missing`` (the default) keeps ids with neither a v1 thread record
    nor a v2 anchor. ``refresh_partial`` keeps ids whose v2 thread has a
    non-empty ``completeness_flags`` list. Every v2 thread records at least
    one flag, so that mode selects bookmarks that already have a v2 anchor.
    """
    if not isinstance(bookmarks, StoreSnapshot) or bookmarks.value is None:
        raise ThreadStoreError("storage_error")
    v1_ids = set()
    if v1_value is not None:
        items = v1_value.get("items", {})
        if isinstance(items, dict):
            v1_ids = set(items)
    anchors = (v2_value or {}).get("anchors", {}) if isinstance(v2_value, dict) else {}
    threads = (v2_value or {}).get("threads", {}) if isinstance(v2_value, dict) else {}
    chosen: list[str] = []
    for item in bookmarks.value["items"]:
        post_id = item["id"]
        rows = anchors.get(post_id) or []
        if refresh_partial:
            flags: list[str] = []
            if isinstance(rows, list):
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    thread = threads.get(row.get("thread_key")) if isinstance(threads, dict) else None
                    if isinstance(thread, dict):
                        flags.extend(thread.get("completeness_flags") or [])
            if flags:
                chosen.append(post_id)
            continue
        if post_id not in v1_ids and not rows:
            chosen.append(post_id)
    return chosen


def select_seeds(
    bookmarks: StoreSnapshot,
    enrichment: EnrichmentSnapshot,
    post_id: str,
    seed_mode: str,
) -> tuple[str, tuple[tuple[str, str, str], ...]]:
    """Return ``(subject_id, ((target_id, seed_role, relation), ...))``.

    ``auto`` keeps the stage-2 rule: a saved quote is the seed, otherwise the
    bookmark itself. ``both`` requires a quote and collects each thread under
    its own walk-up and search budget.
    """
    if seed_mode not in _SEED_MODES:
        raise ThreadStoreError("invalid_input")
    subject, auto_target, auto_role, _auto_rel = select_target(bookmarks, enrichment, post_id)
    quoted_id = auto_target if auto_role == "quoted_post" else None
    if seed_mode == "auto":
        if quoted_id is not None:
            return subject, ((quoted_id, "quoted_post", "quoted"),)
        return subject, ((post_id, "bookmarked_post", "self"),)
    if seed_mode == "bookmarked":
        return subject, ((post_id, "bookmarked_post", "self"),)
    if seed_mode == "quoted":
        if quoted_id is None:
            raise ThreadStoreError("invalid_input")
        return subject, ((quoted_id, "quoted_post", "quoted"),)
    if quoted_id is None:
        raise ThreadStoreError("invalid_input")
    return subject, (
        (post_id, "bookmarked_post", "self"),
        (quoted_id, "quoted_post", "quoted"),
    )


def _sort_key(post: dict) -> tuple[str, int]:
    created = post.get("created_at") or ""
    return (created, int(post["id"]))


def ordered_chain(posts: dict[str, dict], author_id: str, conversation_id: str,
                  target_ids: tuple[str, ...]) -> list[str]:
    """Same-author reply chain through each target, root-ward then downward.

    A post whose parent is a different author is not entered from that parent.
    Posts already in ``posts`` stay available to the chain even when the latest
    search did not return them.
    """
    pool = {
        pid: post for pid, post in posts.items()
        if post.get("author_id") == author_id and post.get("conversation_id") == conversation_id
        and not _is_retweet(post)
    }
    children: dict[str, list[str]] = {}
    for pid, post in pool.items():
        parent = post.get("replied_to_id")
        if parent in pool and parent != pid:
            children.setdefault(parent, []).append(pid)
    for kids in children.values():
        kids.sort(key=lambda cid: _sort_key(pool[cid]))

    ordered: list[str] = []
    seen: set[str] = set()

    def walk_from(target_id: str) -> None:
        if target_id not in pool:
            return
        start = target_id
        guard: set[str] = set()
        while start not in guard:
            guard.add(start)
            parent = pool[start].get("replied_to_id")
            if parent not in pool:
                break
            start = parent
        stack = [start]
        while stack:
            pid = stack.pop()
            if pid in seen or pid not in pool:
                continue
            seen.add(pid)
            ordered.append(pid)
            stack.extend(reversed(children.get(pid, ())))

    for target_id in target_ids:
        walk_from(target_id)
    return ordered


def _representative(flags: set[str]) -> str:
    for name in _COMPLETENESS:
        if name in flags:
            return name
    return "unverified_single_page"


def _note_rate(stats: CollectStats, kind: str, rate: RateLimitMetadata) -> None:
    if kind == "post_lookup":
        stats.post_lookup_rate_limit = rate
    elif kind == "search_all":
        stats.search_all_rate_limit = rate
    else:
        stats.search_recent_rate_limit = rate


def _as_api_post(record: dict) -> dict:
    """Shape a stored v2 post like a parsed lookup result, for walk-up reuse."""
    refs = []
    if record.get("replied_to_id"):
        refs.append({"type": "replied_to", "id": record["replied_to_id"]})
    if record.get("quoted_post_id"):
        refs.append({"type": "quoted", "id": record["quoted_post_id"]})
    post = {
        "id": record["id"],
        "text": record["text"],
        "text_source": record.get("text_source") or "post_text",
        "author_id": record.get("author_id"),
        "conversation_id": record.get("conversation_id"),
        "created_at": record.get("created_at"),
        "referenced_posts": refs,
        "urls": copy.deepcopy(record.get("urls") or []),
    }
    if record.get("in_reply_to_user_id"):
        post["in_reply_to_user_id"] = record["in_reply_to_user_id"]
    return post


class _Pool:
    """Best body and the set of sources seen for one Post during one seed."""

    def __init__(self) -> None:
        self.posts: dict[str, dict] = {}
        self.sources: dict[str, set[str]] = {}
        self.rank: dict[str, int] = {}

    def add(self, post: dict, source: str | None, *, rank: int) -> None:
        pid = post["id"]
        if source:
            self.sources.setdefault(pid, set()).add(source)
        else:
            self.sources.setdefault(pid, set())
        if pid not in self.posts or rank > self.rank.get(pid, 0):
            self.posts[pid] = post
            self.rank[pid] = rank


def _lookup(post_id: str, bearer_token: str, transport: Transport | None, stats: CollectStats):
    try:
        result = x_api.lookup_post_detail(
            post_id, bearer_token=bearer_token, transport=transport, post_fields=V2_POST_FIELDS,
        )
    except XApiError as exc:
        stats.requests_attempted += exc.requests_attempted
        _note_rate(stats, "post_lookup", exc.rate_limit)
        raise
    stats.requests_attempted += result.requests_attempted
    _note_rate(stats, "post_lookup", result.rate_limit)
    return result


def _search_one(scope: str, query: str, *, bearer_token: str, max_results: int,
                start_time: str | None, token: str | None, transport: Transport | None,
                stats: CollectStats):
    common = dict(
        bearer_token=bearer_token, max_results=max_results, start_time=start_time,
        transport=transport, sort_order="recency", pagination_token=token,
        post_fields=V2_POST_FIELDS, user_fields="username",
    )
    kind = "search_all" if scope == "all" else "search_recent"
    caller = x_api.search_all_posts if scope == "all" else x_api.search_recent_posts
    try:
        result = caller(query, **common)
    except XApiError as exc:
        stats.requests_attempted += exc.requests_attempted
        stats.search_pages += exc.requests_attempted
        _note_rate(stats, kind, exc.rate_limit)
        raise
    stats.requests_attempted += result.requests_attempted
    stats.search_pages += result.requests_attempted
    stats.search_returned_count += len(result.posts)
    _note_rate(stats, kind, result.rate_limit)
    return result


def _collect_seed(
    *,
    bookmark_post_id: str,
    target_id: str,
    seed_role: str,
    relation: str,
    resolved_scope: str,
    bearer_token: str,
    max_results: int,
    max_walkup: int,
    max_pages: int,
    now: str,
    retrieved_at: str,
    stored_posts: dict,
    transport: Transport | None,
    stats: CollectStats,
    sleep,
    monotonic,
    last_search_all_at: list[float | None],
) -> tuple[dict | None, str | None]:
    """Collect one seed. A search refusal returns a walk-up observation plus a category.

    Rate limits, authentication failures and malformed search payloads propagate
    so the caller can keep earlier seeds and leave this seed unsaved.
    """
    requests_before = stats.requests_attempted
    pool = _Pool()
    for record in stored_posts.values():
        if isinstance(record, dict) and _is_id(record.get("id")):
            pool.add(_as_api_post(record), None, rank=0)
            pool.sources[record["id"]] = set(record.get("sources") or ())

    lookup_includes: list[dict] = []
    users: dict[str, str] = {}

    def absorb_lookup(result, primary_source: str) -> None:
        pool.add(result.post, primary_source, rank=_PRIMARY_RANK)
        for inc in result.included_posts:
            pool.add(inc, "post_lookup_includes", rank=_INCLUDE_RANK)
            lookup_includes.append(inc)
        users.update(result.included_users)

    target_lookup = _lookup(target_id, bearer_token, transport, stats)
    absorb_lookup(target_lookup, "post_lookup")
    target = target_lookup.post
    author_id = target.get("author_id")
    conversation_id = target.get("conversation_id")
    username = users.get(author_id) if author_id else None
    if username is not None and not _valid_username(username):
        username = None

    walkup_reason: str | None = None
    walkup_used = 0
    can_link = bool(author_id and conversation_id)
    if can_link:
        parent_id = _first_ref(target, "replied_to")
        seen = {target_id}
        while parent_id and parent_id not in seen:
            seen.add(parent_id)
            # Includes and posts already in the v2 file are reused with no request.
            if parent_id not in pool.posts:
                if walkup_used >= max_walkup:
                    walkup_reason = "budget"
                    break
                try:
                    parent_lookup = _lookup(parent_id, bearer_token, transport, stats)
                except XApiError as exc:
                    if exc.category == "resource_unavailable":
                        walkup_reason = "missing"
                        break
                    raise
                walkup_used += 1
                stats.walkup_requests += 1
                absorb_lookup(parent_lookup, "post_lookup")
            parent = pool.posts.get(parent_id)
            if parent is None:
                walkup_reason = "missing"
                break
            if (parent.get("author_id") != author_id
                    or parent.get("conversation_id") != conversation_id
                    or _is_retweet(parent)):
                break
            if pool.rank.get(parent_id, 0) == 0:
                # Reused a stored post. Keep its sources; just include it this run.
                pool.rank[parent_id] = _INCLUDE_RANK
            if parent["id"] == conversation_id or _first_ref(parent, "replied_to") is None:
                break
            parent_id = _first_ref(parent, "replied_to")

    search_posts: list[dict] = []
    search_includes: list[dict] = []
    search_users: dict[str, str] = {}
    truncated = False
    query: str | None = None
    search_state = "not_run"
    terminal: str | None = None
    scope_used = resolved_scope
    pages_used = 0

    if not can_link or username is None:
        search_state = "skipped_missing_author_or_conversation"
        scope_used = "none"
    elif resolved_scope == "none":
        search_state = "not_run"
    else:
        assert username is not None and conversation_id is not None
        query = build_thread_query(conversation_id, username)
        root_created = None
        root_post = pool.posts.get(conversation_id)
        if root_post is not None and root_post.get("created_at"):
            root_created = root_post["created_at"]
        elif target["id"] == conversation_id:
            root_created = target.get("created_at")
        start_time: str | None
        if resolved_scope == "recent":
            start_time = root_created if root_created and within_recent_window(root_created, now) else None
        else:
            start_time = root_created or _ARCHIVE_EPOCH
        token: str | None = None
        try:
            for page_index in range(max_pages):
                if resolved_scope == "all" and last_search_all_at[0] is not None:
                    wait = SEARCH_ALL_MIN_INTERVAL_SECONDS - (monotonic() - last_search_all_at[0])
                    if wait > 0:
                        sleep(wait)
                if resolved_scope == "all":
                    last_search_all_at[0] = monotonic()
                result = _search_one(
                    resolved_scope, query, bearer_token=bearer_token, max_results=max_results,
                    start_time=start_time, token=token, transport=transport, stats=stats,
                )
                pages_used += 1
                search_posts.extend(result.posts)
                search_includes.extend(result.included_posts)
                search_users.update(result.included_users)
                token = result.next_token
                if not token:
                    break
                if page_index + 1 >= max_pages:
                    truncated = True
                    break
        except XApiError as exc:
            pages_used += 1
            if exc.category == "authorization_failed":
                search_state = "unavailable_entitlement"
                terminal = exc.category
            elif exc.category == "usage_blocked":
                search_state = "usage_blocked"
                terminal = exc.category
            else:
                raise
        else:
            if truncated:
                search_state = "truncated"
            elif not search_posts:
                search_state = "no_results"
            else:
                search_state = "searched"

    users.update(search_users)
    search_source = "recent_search" if scope_used == "recent" else "full_archive_search"
    for post in search_posts:
        pool.add(post, search_source, rank=_PRIMARY_RANK)
    for inc in search_includes:
        pool.add(inc, search_source + "_includes", rank=_INCLUDE_RANK)

    def _label(pid: str) -> str:
        labels = sorted(src for src in pool.sources.get(pid, ()) if src in _SOURCES)
        return labels[0] if labels else "post_lookup"

    extra = tuple(
        (post, _label(pid))
        for pid, post in pool.posts.items()
        if pid != target_id and pool.rank.get(pid, 0) > 0
    )
    record = reconstruct_same_author_thread(
        bookmark_post_id=bookmark_post_id,
        seed_role=seed_role,
        bookmark_relation_to_target=relation,
        retrieved_at=retrieved_at,
        target_post=target,
        lookup_included_posts=tuple(lookup_includes),
        users_by_id=users,
        search_posts=tuple(search_posts),
        search_included_posts=tuple(search_includes),
        search_query=query,
        search_max_results=max_results if query else None,
        search_state="searched",
        search_truncated=truncated,
        search_posts_source=search_source,
        search_included_source=search_source + "_includes",
        lookup_included_source="post_lookup_includes",
        extra_posts=extra,
    )

    flags: set[str] = set()
    if walkup_reason == "budget":
        flags.add("partial_walkup_budget")
    # A budget stop leaves missing_parent_id set for the unfetched parent.
    # That gap is partial_walkup_budget, not a second "parent was not returned".
    if (walkup_reason == "missing"
            or record["unverified_missing_parent_ids"]
            or (record["missing_parent_id"] and walkup_reason is None)):
        flags.add("partial_missing_parent")
    if truncated:
        flags.add("partial_truncated")
    if scope_used == "recent":
        root_post = pool.posts.get(conversation_id) if conversation_id else None
        root_created = root_post.get("created_at") if root_post else None
        if not root_created or not within_recent_window(root_created, now):
            flags.add("partial_search_window")
    if search_state in ("not_run", "unavailable_entitlement", "usage_blocked"):
        flags.add("walkup_only")
    if search_state == "skipped_missing_author_or_conversation":
        flags.add("lookup_only_missing_search_key")
        flags.add("walkup_only")
    if "partial_truncated" in flags and "partial_missing_parent" in flags:
        flags.add("partial_truncated_and_missing_parent")
    if not flags:
        flags.add("unverified_single_page")

    author_username = users.get(author_id) if author_id else None
    if author_username is not None and not _valid_username(author_username):
        author_username = None
    thread_key = f"{conversation_id}:{author_id}" if conversation_id and author_id else None
    same_author_ids = {
        pid for pid, post in pool.posts.items()
        if author_id and conversation_id
        and post.get("author_id") == author_id
        and post.get("conversation_id") == conversation_id
        and not _is_retweet(post)
        and pool.rank.get(pid, 0) > 0
    }
    # The target is always part of this observation, even when the author or
    # conversation was missing and the rank filter above excluded it.
    same_author_ids.add(target_id)

    observed_posts = {}
    for pid in sorted(same_author_ids, key=int):
        post = pool.posts[pid]
        observed_posts[pid] = _observed_post(post, pool.sources.get(pid, set()), users)
    referenced = {}
    for ref in record["referenced_posts"]:
        # One post can be a reply parent of one Post and a quote of another.
        # The key keeps both edges instead of treating the second as a conflict.
        ref_key = _reference_key(ref["id"], ref["relation"])
        current = referenced.get(ref_key)
        if current is not None:
            current["from_post_ids"] = sorted(set(current["from_post_ids"]) | {ref["from_post_id"]}, key=int)
            continue
        referenced[ref_key] = {
            "id": ref["id"],
            "relation": ref["relation"],
            "from_post_ids": [ref["from_post_id"]],
            "text": ref["text"],
            "text_state": ref["text_state"],
            "text_source": ref.get("text_source"),
            "author_id": ref.get("author_id"),
            "author_username": ref.get("author_username"),
            "conversation_id": ref.get("conversation_id"),
            "created_at": ref.get("created_at"),
            "urls": copy.deepcopy(ref.get("urls") or []),
            "latest_observation": "returned" if ref["text_state"] == "recorded" else "not_returned",
        }

    missing_parent = record["missing_parent_id"]
    observation = {
        "bookmark_post_id": bookmark_post_id,
        "anchor": {
            "seed_role": seed_role,
            "bookmark_relation_to_target": relation,
            "target_post_id": target_id,
            "thread_key": thread_key,
        },
        "posts": observed_posts,
        "referenced": referenced,
        "thread_key": thread_key,
        "mark_absent": search_state in _ABSENCE_STATES,
        "thread": None if thread_key is None else {
            "conversation_id": conversation_id,
            "author_id": author_id,
            "author_username": author_username,
            "excluded_unlinked_count": record["excluded_unlinked_count"],
            "unverified_unlinked_count": record["unverified_unlinked_count"],
            "unverified_missing_parent_ids": list(record["unverified_missing_parent_ids"]),
            "missing_parent_id": missing_parent,
            "root_state": record["root_state"],
            "completeness": _representative(flags),
            "completeness_flags": sorted(flags),
            "last_collection": {
                "retrieved_at": retrieved_at,
                "search_scope_used": scope_used if scope_used in _RESOLVED_SCOPES else "none",
                "search_state": search_state,
                "search_query": query,
                "search_max_results": max_results if query else None,
                "search_pages": pages_used,
                "walkup_requests": walkup_used,
                "requests_attempted": stats.requests_attempted - requests_before,
                "search_truncated": truncated,
            },
        },
    }
    return observation, terminal


def _observed_post(post: dict, sources: set[str], users: dict[str, str]) -> dict:
    author_id = post.get("author_id")
    username = users.get(author_id) if author_id else None
    if username is not None and not _valid_username(username):
        username = None
    return {
        "id": post["id"],
        "text": post["text"],
        "text_source": post.get("text_source"),
        "author_id": author_id,
        "author_username": username,
        "conversation_id": post.get("conversation_id"),
        "created_at": post.get("created_at"),
        "replied_to_id": _first_ref(post, "replied_to"),
        "in_reply_to_user_id": post.get("in_reply_to_user_id"),
        "quoted_post_id": _first_ref(post, "quoted"),
        "urls": copy.deepcopy(post.get("urls") or []),
        "sources": sorted(src for src in sources if src in _SOURCES),
        "latest_observation": "returned",
    }


def collect(
    *,
    bookmark_post_id: str,
    seeds: tuple[tuple[str, str, str], ...],
    bearer_token: str | None,
    requested_scope: str,
    max_results: int,
    max_walkup_requests: int,
    max_search_pages: int,
    full_archive_enabled: bool,
    now: str,
    stored_posts: dict | None,
    v1_value: dict | None = None,
    transport: Transport | None = None,
    retrieved_at: str | None = None,
    sleep=None,
    monotonic=None,
    resolved_scopes: tuple[str, ...] | None = None,
    last_search_all_at: list[float | None] | None = None,
) -> CollectResult:
    """Collect every seed. Earlier seeds are kept if a later seed is rate-limited.

    ``resolved_scopes``, when set, is the scope already reserved for each seed.
    A later seed then keeps that scope even if an earlier lookup learns a
    ``created_at``. ``last_search_all_at`` is the batch's Full-Archive clock;
    one call that creates its own clock does not see the previous call.
    """
    if requested_scope not in _SEARCH_SCOPES:
        raise ThreadStoreError("invalid_input")
    if (type(max_walkup_requests) is not int or not 0 <= max_walkup_requests <= MAX_WALKUP_REQUESTS
            or type(max_search_pages) is not int or not 1 <= max_search_pages <= MAX_SEARCH_PAGES
            or type(max_results) is not int or not 10 <= max_results <= 100
            or not _timestamp(now) or not seeds):
        raise ThreadStoreError("invalid_input")
    if retrieved_at is not None and not _timestamp(retrieved_at):
        raise ThreadStoreError("invalid_input")
    stamp = utcnow() if retrieved_at is None else retrieved_at
    stats = CollectStats()
    observations: list[dict] = []
    terminal: str | None = None
    sleeper = _default_sleep if sleep is None else sleep
    clock = _default_monotonic if monotonic is None else monotonic
    if resolved_scopes is not None and (
            len(resolved_scopes) != len(seeds)
            or any(item not in _RESOLVED_SCOPES for item in resolved_scopes)):
        raise ThreadStoreError("invalid_input")
    if last_search_all_at is None:
        last_search_all_at = [None]
    elif (len(last_search_all_at) != 1
            or (last_search_all_at[0] is not None and not isinstance(last_search_all_at[0], (int, float)))):
        raise ThreadStoreError("invalid_input")
    stored = stored_posts or {}
    for seed_index, (target_id, seed_role, relation) in enumerate(seeds):
        if resolved_scopes is not None:
            resolved = resolved_scopes[seed_index]
        else:
            # Same evidence as ``--plan``: a v1 thread timestamp counts when v2
            # does not yet have this post. Otherwise the plan can promise Recent
            # Search and the capture then searches nothing.
            created = local_created_at({"posts": stored}, v1_value, target_id) if requested_scope == "auto" else None
            if requested_scope == "auto":
                resolved = decide_search_scope(created, now, full_archive_enabled=full_archive_enabled)
            else:
                resolved = requested_scope
        try:
            observation, seed_terminal = _collect_seed(
                bookmark_post_id=bookmark_post_id,
                target_id=target_id,
                seed_role=seed_role,
                relation=relation,
                resolved_scope=resolved,
                bearer_token=bearer_token or "",
                max_results=max_results,
                max_walkup=max_walkup_requests,
                max_pages=max_search_pages,
                now=now,
                retrieved_at=stamp,
                stored_posts=stored,
                transport=transport,
                stats=stats,
                sleep=sleeper,
                monotonic=clock,
                last_search_all_at=last_search_all_at,
            )
        except XApiError as exc:
            terminal = exc.category
            break
        if observation is not None:
            observations.append(observation)
            for pid, post in observation["posts"].items():
                stored = dict(stored)
                stored[pid] = post
        if seed_terminal:
            terminal = seed_terminal
            break
    return CollectResult(tuple(observations), terminal, stats)


def _reference_key(post_id: str, relation: str) -> str:
    return f"{post_id}:{relation}"


def _conflict(old: dict, new: dict, key: str) -> bool:
    return bool(old.get(key) and new.get(key) and old[key] != new[key])


def _merge_post(existing: dict | None, observed: dict, stamp: str) -> dict:
    sources = sorted(set(observed.get("sources") or ()))
    if existing is None:
        merged = copy.deepcopy(observed)
        merged["sources"] = sources
        merged["first_observed_at"] = stamp
        merged["last_observed_at"] = stamp
        merged["latest_observation"] = "returned"
        return merged
    for key in ("replied_to_id", "author_id", "conversation_id"):
        if _conflict(existing, observed, key):
            raise ThreadStoreError("storage_error")
    merged = copy.deepcopy(existing)
    for key in ("text", "text_source", "created_at", "quoted_post_id", "in_reply_to_user_id", "urls"):
        if observed.get(key) is not None:
            merged[key] = copy.deepcopy(observed[key])
    if observed.get("author_username"):
        merged["author_username"] = observed["author_username"]
    # A missing identity is not a conflict. A later lookup may learn it.
    for key in ("replied_to_id", "author_id", "conversation_id"):
        if not merged.get(key):
            merged[key] = observed.get(key)
    merged["sources"] = sorted(set(existing.get("sources") or ()) | set(sources))
    merged["first_observed_at"] = existing["first_observed_at"]
    merged["last_observed_at"] = stamp
    merged["latest_observation"] = "returned"
    return merged


def _merge_reference(existing: dict | None, observed: dict) -> dict:
    if existing is None:
        merged = copy.deepcopy(observed)
        merged["from_post_ids"] = sorted(set(observed["from_post_ids"]), key=int)
        return merged
    if existing.get("relation") != observed.get("relation"):
        raise ThreadStoreError("storage_error")
    merged = copy.deepcopy(existing)
    if observed.get("text_state") == "recorded":
        for key in ("text", "text_state", "text_source", "author_id", "author_username",
                    "conversation_id", "created_at", "urls"):
            merged[key] = copy.deepcopy(observed.get(key))
        merged["latest_observation"] = "returned"
    merged["from_post_ids"] = sorted(set(existing["from_post_ids"]) | set(observed["from_post_ids"]), key=int)
    return merged


def _import_v1(document: dict, v1_value: dict) -> None:
    for bookmark_id, record in v1_value["items"].items():
        stamp = record["retrieved_at"]
        for post in record["thread_posts"]:
            observed = {
                "id": post["id"],
                "text": post["text"],
                "text_source": post.get("text_source"),
                "author_id": post.get("author_id"),
                "author_username": post.get("author_username"),
                "conversation_id": post.get("conversation_id"),
                "created_at": post.get("created_at"),
                "replied_to_id": post.get("replied_to_id"),
                "in_reply_to_user_id": None,
                "quoted_post_id": post.get("quoted_post_id"),
                "urls": copy.deepcopy(post.get("urls") or []),
                "sources": ["migrated_v1"],
                "latest_observation": "returned",
            }
            document["posts"][post["id"]] = _merge_post(document["posts"].get(post["id"]), observed, stamp)
            if "migrated_v1" not in document["posts"][post["id"]]["sources"]:
                document["posts"][post["id"]]["sources"] = sorted(
                    set(document["posts"][post["id"]]["sources"]) | {"migrated_v1"})
        for ref in record["referenced_posts"]:
            ref_key = _reference_key(ref["id"], ref["relation"])
            document["referenced_posts"][ref_key] = _merge_reference(
                document["referenced_posts"].get(ref_key),
                {
                    "id": ref["id"],
                    "relation": ref["relation"],
                    "from_post_ids": [ref["from_post_id"]],
                    "text": ref.get("text"),
                    "text_state": ref.get("text_state"),
                    "text_source": ref.get("text_source"),
                    "author_id": ref.get("author_id"),
                    "author_username": ref.get("author_username"),
                    "conversation_id": ref.get("conversation_id"),
                    "created_at": ref.get("created_at"),
                    "urls": copy.deepcopy(ref.get("urls") or []),
                    "latest_observation": "returned" if ref.get("text_state") == "recorded" else "not_returned",
                },
            )
        conversation_id = record.get("conversation_id")
        author_id = record.get("author_id")
        thread_key = f"{conversation_id}:{author_id}" if conversation_id and author_id else None
        if thread_key and thread_key not in document["threads"]:
            document["threads"][thread_key] = {
                "conversation_id": conversation_id,
                "author_id": author_id,
                "author_username": record.get("author_username"),
                "ordered_post_ids": [post["id"] for post in record["thread_posts"]],
                "excluded_unlinked_count": record["excluded_unlinked_count"],
                "unverified_unlinked_count": record["unverified_unlinked_count"],
                "unverified_missing_parent_ids": list(record["unverified_missing_parent_ids"]),
                "missing_parent_id": record["missing_parent_id"],
                "root_state": record["root_state"],
                "completeness": record["completeness"],
                "completeness_flags": [record["completeness"]],
                "last_collection": {
                    "retrieved_at": stamp,
                    "search_scope_used": "migrated_v1",
                    "search_state": record["search_state"],
                    "search_query": record["search_query"],
                    "search_max_results": record["search_max_results"],
                    "search_pages": 0,
                    "walkup_requests": 0,
                    "requests_attempted": 0,
                    "search_truncated": record["search_truncated"],
                },
            }
        if bookmark_id not in document["anchors"]:
            document["anchors"][bookmark_id] = [{
                "seed_role": record["seed_role"],
                "bookmark_relation_to_target": record["bookmark_relation_to_target"],
                "target_post_id": record["target_post_id"],
                "thread_key": thread_key,
            }]


def _recompute_orders(document: dict, keys: set[str]) -> None:
    for key in sorted(keys):
        thread = document["threads"].get(key)
        if thread is None:
            continue
        targets = []
        for anchors in document["anchors"].values():
            for anchor in anchors:
                if anchor.get("thread_key") == key:
                    targets.append(anchor["target_post_id"])
        targets = tuple(sorted(set(targets), key=int))
        thread["ordered_post_ids"] = ordered_chain(
            document["posts"], thread["author_id"], thread["conversation_id"], targets)


def merge_observations(document: dict, observations: tuple[dict, ...], stamp: str) -> dict:
    """Merge one command's seeds into a document. Contradictory links raise."""
    merged = copy.deepcopy(document)
    touched: set[str] = set()
    anchors_by_bookmark: dict[str, list[dict]] = {}
    for observation in observations:
        for pid, observed in observation["posts"].items():
            merged["posts"][pid] = _merge_post(merged["posts"].get(pid), observed, stamp)
        for rid, ref in observation["referenced"].items():
            merged["referenced_posts"][rid] = _merge_reference(merged["referenced_posts"].get(rid), ref)
        key = observation["thread_key"]
        if key and observation["thread"] is not None:
            merged["threads"][key] = copy.deepcopy(observation["thread"])
            touched.add(key)
            if observation["mark_absent"]:
                author_id = observation["thread"]["author_id"]
                conversation_id = observation["thread"]["conversation_id"]
                returned = set(observation["posts"])
                for pid, post in merged["posts"].items():
                    if (post.get("author_id") == author_id and post.get("conversation_id") == conversation_id
                            and pid not in returned):
                        post["latest_observation"] = "not_returned"
                        post["last_observed_at"] = stamp
        anchors_by_bookmark.setdefault(observation["bookmark_post_id"], []).append(
            copy.deepcopy(observation["anchor"]))
    for bookmark_id, anchors in anchors_by_bookmark.items():
        merged["anchors"][bookmark_id] = anchors
    _recompute_orders(merged, touched)
    return merged


def _empty_document(subject_id: str, v1_hash: str | None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "subject_id": subject_id,
        "migrated_v1_sha256": v1_hash,
        "posts": {},
        "threads": {},
        "anchors": {},
        "referenced_posts": {},
    }


def apply_observations(
    snapshot: ThreadV2Snapshot,
    v1_snapshot_value: dict | None,
    v1_raw: bytes | None,
    *,
    subject_id: str,
    observations: tuple[dict, ...],
    retrieved_at: str,
) -> dict:
    """Build the next v2 document in memory. Does not touch the filesystem."""
    v1_hash = hashlib.sha256(v1_raw).hexdigest() if v1_raw is not None else None
    if snapshot.value is None:
        document = _empty_document(subject_id, v1_hash)
        if v1_snapshot_value is not None:
            _import_v1(document, v1_snapshot_value)
    else:
        if snapshot.value.get("migrated_v1_sha256") != v1_hash:
            raise ThreadStoreError("storage_error")
        if snapshot.value.get("subject_id") != subject_id:
            raise ThreadStoreError("subject_mismatch")
        document = copy.deepcopy(snapshot.value)
    return merge_observations(document, observations, retrieved_at)


def store_path(bookmarks: StoreSnapshot) -> Path:
    return bookmarks.path.with_name(STORE_FILENAME)


def preflight(bookmarks: StoreSnapshot) -> ThreadV2Snapshot:
    """Validate optional bookmark-threads-v2.json against the bookmark subject."""
    try:
        if not isinstance(bookmarks, StoreSnapshot) or bookmarks.value is None:
            raise ValueError("missing bookmarks")
        subject = bookmarks.value["subject"]["id"]
        path = store_path(bookmarks)
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("unsafe thread store")
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_STORE_BYTES + 1)
        except FileNotFoundError:
            return ThreadV2Snapshot(path, None, None)
        if len(raw) > MAX_STORE_BYTES:
            raise ValueError("store too large")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json)
        if not _valid_document(value) or value["subject_id"] != subject:
            raise ValueError("bad store")
        return ThreadV2Snapshot(path, raw, value)
    except ThreadStoreError:
        raise
    except Exception:
        raise ThreadStoreError() from None


def save(snapshot: ThreadV2Snapshot, document: dict) -> None:
    """Atomically replace the v2 file. Other stores are not opened for write."""
    tmp = None
    fd = None
    replaced = False
    try:
        if not isinstance(snapshot, ThreadV2Snapshot) or not _valid_document(document):
            raise ValueError("invalid save arguments")
        if snapshot.value is not None and snapshot.value["subject_id"] != document["subject_id"]:
            raise ThreadStoreError("subject_mismatch")
        raw = (json.dumps(document, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        if len(raw) > MAX_STORE_BYTES:
            raise ValueError("store too large")
        snapshot.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".bookmark-threads-v2-", suffix=".tmp", dir=snapshot.path.parent)
        tmp = Path(name)
        with os.fdopen(fd, "wb") as stream:
            fd = None
            if stream.write(raw) != len(raw):
                raise OSError("short write")
            stream.flush()
            os.fsync(stream.fileno())
        if tmp.read_bytes() != raw:
            raise ValueError("temp mismatch")
        if (snapshot.path.read_bytes() if snapshot.path.exists() else None) != snapshot.raw:
            raise ValueError("changed store")
        os.replace(tmp, snapshot.path)
        replaced = True
        if snapshot.path.read_bytes() != raw:
            raise OSError("post-write mismatch")
    except ThreadStoreError:
        raise
    except Exception:
        raise ThreadStoreError(may_have_occurred=replaced) from None
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def _valid_text(text: object, text_source: object) -> bool:
    if text_source is not None and text_source not in x_api.TEXT_SOURCES:
        return False
    limit = x_api._MAX_NOTE_TEXT_BYTES if text_source == "note_post" else x_api._MAX_POST_TEXT_BYTES
    return isinstance(text, str) and bool(text) and len(text.encode("utf-8")) <= limit


def _valid_post(post: object) -> bool:
    keys = {
        "id", "text", "text_source", "author_id", "author_username", "conversation_id",
        "created_at", "replied_to_id", "in_reply_to_user_id", "quoted_post_id", "urls",
        "first_observed_at", "last_observed_at", "sources", "latest_observation",
    }
    if not isinstance(post, dict) or set(post) != keys:
        return False
    if not _is_id(post["id"]) or not _valid_text(post["text"], post["text_source"]):
        return False
    if post["author_id"] is not None and not _is_digits(post["author_id"]):
        return False
    if post["author_username"] is not None and not _valid_username(post["author_username"]):
        return False
    for key in ("conversation_id", "replied_to_id", "quoted_post_id"):
        if post[key] is not None and not _is_id(post[key]):
            return False
    if post["in_reply_to_user_id"] is not None and not _is_digits(post["in_reply_to_user_id"]):
        return False
    if post["created_at"] is not None and not _timestamp(post["created_at"]):
        return False
    if not _timestamp(post["first_observed_at"]) or not _timestamp(post["last_observed_at"]):
        return False
    if post["latest_observation"] not in _OBSERVATIONS:
        return False
    sources = post["sources"]
    if not isinstance(sources, list) or not sources or sources != sorted(sources):
        return False
    if any(src not in _SOURCES for src in sources) or len(set(sources)) != len(sources):
        return False
    return _valid_urls(post["urls"])


def _valid_thread(thread: object, posts: dict) -> bool:
    keys = {
        "conversation_id", "author_id", "author_username", "ordered_post_ids",
        "excluded_unlinked_count", "unverified_unlinked_count", "unverified_missing_parent_ids",
        "missing_parent_id", "root_state", "completeness", "completeness_flags", "last_collection",
    }
    if not isinstance(thread, dict) or set(thread) != keys:
        return False
    if not _is_id(thread["conversation_id"]) or not _is_digits(thread["author_id"]):
        return False
    if thread["author_username"] is not None and not _valid_username(thread["author_username"]):
        return False
    ordered = thread["ordered_post_ids"]
    if (not isinstance(ordered, list) or not ordered or len(ordered) > 500
            or len(set(ordered)) != len(ordered)):
        return False
    if any(not _is_id(pid) or pid not in posts for pid in ordered):
        return False
    for name in ("excluded_unlinked_count", "unverified_unlinked_count"):
        if type(thread[name]) is not int or thread[name] < 0:
            return False
    missing = thread["unverified_missing_parent_ids"]
    if (not isinstance(missing, list) or len(missing) > 200
            or any(not _is_id(mid) for mid in missing) or len(set(missing)) != len(missing)):
        return False
    if thread["missing_parent_id"] is not None and not _is_id(thread["missing_parent_id"]):
        return False
    if thread["root_state"] not in ("in_thread", "external_referenced", "not_returned", "unknown"):
        return False
    if thread["completeness"] not in _COMPLETENESS:
        return False
    flags = thread["completeness_flags"]
    if (not isinstance(flags, list) or not flags or flags != sorted(flags)
            or any(flag not in _COMPLETENESS for flag in flags)
            or thread["completeness"] not in flags):
        return False
    last = thread["last_collection"]
    last_keys = {
        "retrieved_at", "search_scope_used", "search_state", "search_query",
        "search_max_results", "search_pages", "walkup_requests", "requests_attempted",
        "search_truncated",
    }
    if not isinstance(last, dict) or set(last) != last_keys:
        return False
    if not _timestamp(last["retrieved_at"]) or last["search_scope_used"] not in _STORED_SCOPES:
        return False
    if last["search_state"] not in _SEARCH_STATES or type(last["search_truncated"]) is not bool:
        return False
    if last["search_query"] is not None and (
        not isinstance(last["search_query"], str) or not last["search_query"]
        or len(last["search_query"]) > 1024
    ):
        return False
    if last["search_max_results"] is not None and (
        type(last["search_max_results"]) is not int or not 10 <= last["search_max_results"] <= 100
    ):
        return False
    for name in ("search_pages", "walkup_requests", "requests_attempted"):
        if type(last[name]) is not int or last[name] < 0:
            return False
    return True


def _valid_anchor(anchor: object, threads: dict) -> bool:
    keys = {"seed_role", "bookmark_relation_to_target", "target_post_id", "thread_key"}
    if not isinstance(anchor, dict) or set(anchor) != keys:
        return False
    if anchor["seed_role"] not in ("bookmarked_post", "quoted_post"):
        return False
    if anchor["bookmark_relation_to_target"] not in ("self", "quoted"):
        return False
    if not _is_id(anchor["target_post_id"]):
        return False
    if anchor["thread_key"] is None:
        return True
    return isinstance(anchor["thread_key"], str) and anchor["thread_key"] in threads


def _valid_reference(ref: object) -> bool:
    keys = {
        "id", "relation", "from_post_ids", "text", "text_state", "text_source",
        "author_id", "author_username", "conversation_id", "created_at", "urls",
        "latest_observation",
    }
    if not isinstance(ref, dict) or set(ref) != keys:
        return False
    if not _is_id(ref["id"]) or ref["relation"] not in ("quoted", "replied_to"):
        return False
    if ref["text_state"] not in ("recorded", "not_returned"):
        return False
    if ref["latest_observation"] not in _OBSERVATIONS:
        return False
    ids = ref["from_post_ids"]
    if not isinstance(ids, list) or not ids or any(not _is_id(pid) for pid in ids) or ids != sorted(ids, key=int):
        return False
    if ref["text_state"] == "recorded":
        if not _valid_text(ref["text"], ref["text_source"]):
            return False
    elif ref["text"] is not None:
        return False
    if ref["author_id"] is not None and not _is_digits(ref["author_id"]):
        return False
    if ref["author_username"] is not None and not _valid_username(ref["author_username"]):
        return False
    if ref["conversation_id"] is not None and not _is_id(ref["conversation_id"]):
        return False
    if ref["created_at"] is not None and not _timestamp(ref["created_at"]):
        return False
    return _valid_urls(ref["urls"])


def _valid_document(value: object) -> bool:
    keys = {
        "schema_version", "subject_id", "migrated_v1_sha256",
        "posts", "threads", "anchors", "referenced_posts",
    }
    if not isinstance(value, dict) or set(value) != keys:
        return False
    if value["schema_version"] != SCHEMA_VERSION or not str(value["subject_id"]).isdigit():
        return False
    digest = value["migrated_v1_sha256"]
    if digest is not None and (not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)):
        return False
    posts = value["posts"]
    threads = value["threads"]
    anchors = value["anchors"]
    refs = value["referenced_posts"]
    if (not isinstance(posts, dict) or not isinstance(threads, dict)
            or not isinstance(anchors, dict) or not isinstance(refs, dict)):
        return False
    if len(posts) > 2000 or len(threads) > 500 or len(anchors) > 500 or len(refs) > 2000:
        return False
    for key, post in posts.items():
        if key != post.get("id") if isinstance(post, dict) else True:
            return False
        if not _valid_post(post):
            return False
    for key, thread in threads.items():
        if not isinstance(thread, dict) or key != f"{thread.get('conversation_id')}:{thread.get('author_id')}":
            return False
        if not _valid_thread(thread, posts):
            return False
    for key, rows in anchors.items():
        if not _is_id(key) or not isinstance(rows, list) or not rows or len(rows) > 4:
            return False
        if any(not _valid_anchor(row, threads) for row in rows):
            return False
    for key, ref in refs.items():
        if (not isinstance(ref, dict) or key != _reference_key(str(ref.get("id")), str(ref.get("relation")))
                or not _valid_reference(ref)):
            return False
    return True
