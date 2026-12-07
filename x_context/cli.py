"""CLI for read, bounded personal collections, and OAuth bootstrap."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Callable, Mapping, TextIO

from .bookmark_store import BookmarkStoreError, preflight as bookmark_preflight, save as save_bookmarks
from .bookmark_enrichment import EnrichmentError, preflight as enrichment_preflight, save as save_enrichment
from .bookmark_threads import ThreadStoreError
from .local_context import ContextViewError, render as render_local_context
from .combined_context import render as render_combined_context
from . import page_capture
from . import thread_pages
from . import image_capture
from . import bookmark_enrichment
from . import bookmark_threads
from . import bookmark_threads_v2
from . import kb_export
from . import live_run

from .credential_lifecycle import (
    Clock,
    CredentialError,
    CredentialStore,
    OAuthTransport,
    default_credential_store,
    persist_oauth_result,
    resolve_user_access_token,
)
from .oauth import OAuthConfig, OAuthError, OAuthTokenResult, acquire_user_token
from .url_parser import InvalidStatusUrl, extract_post_id
from .x_api import (
    RateLimitMetadata,
    Transport,
    XApiError,
    _is_provider_compatible_post_id,
    _is_safe_bearer_token,
    lookup_bookmarks,
    lookup_likes,
    lookup_post_with_diagnostics,
    lookup_posts,
)

_BEARER_ENV = "X_CONTEXT_BEARER_TOKEN"
_USER_TOKEN_ENV = "X_CONTEXT_USER_ACCESS_TOKEN"
_OAUTH_CLIENT_ID_ENV = "X_CONTEXT_OAUTH_CLIENT_ID"
_OAUTH_REDIRECT_URI_ENV = "X_CONTEXT_OAUTH_REDIRECT_URI"
_LOCAL_ERROR_CATEGORIES = frozenset({"invalid_input", "configuration_error", "storage_error"})
_CREDENTIAL_LOCAL_CATEGORIES = frozenset(
    {"credential_missing", "credential_expired", "credential_storage_error"}
)
OAuthAcquirer = Callable[..., OAuthTokenResult]


class _CliUsageError(ValueError):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Do not echo arbitrary argv values into diagnostics.
        raise _CliUsageError("invalid_input")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="x-context", add_help=True)
    subparsers = parser.add_subparsers(dest="command", required=True)
    read_parser = subparsers.add_parser("read", add_help=True)
    read_parser.add_argument("status_url")
    for operation in ("bookmarks", "likes", "posts"):
        collection_parser = subparsers.add_parser(operation, add_help=True, allow_abbrev=False)
        if operation == 'bookmarks':
            collection_parser.add_argument('bookmark_action', nargs='?', choices=('save',))
            collection_parser.add_argument('--enrich', action='store_true', help='only with save: store X-provided URL/media/reference metadata locally')
        collection_parser.add_argument("--max-results", type=int, default=25)
        collection_parser.add_argument("--page-token")
    page_parser = subparsers.add_parser("page", add_help=True, allow_abbrev=False)
    page_subparsers = page_parser.add_subparsers(dest="page_action", required=True)
    page_command = page_subparsers.add_parser("capture", allow_abbrev=False)
    page_command.add_argument("--post-id", required=True)
    # Legacy default 0 is applied in main(); a thread page requires it explicitly.
    page_command.add_argument("--url-index", type=int, default=None)
    page_command.add_argument("--source-post-id", default=None,
                              help="saved thread Post ID (Issue #77): capture its saved URL")
    page_command.add_argument("--confirm-network-request", action="store_true")
    # M5. Fixture loop. Registered beside image so it does not sit on a later command.
    loop_parser = subparsers.add_parser("loop-demo", add_help=True, allow_abbrev=False)
    loop_parser.add_argument("--fixture", required=True, help="JSON list of synthetic bookmarks")
    loop_parser.add_argument("--output", required=True, help="existing directory for the loop files")
    image_parser = subparsers.add_parser("image", add_help=True, allow_abbrev=False)
    image_commands = image_parser.add_subparsers(dest="image_action", required=True)
    image_command = image_commands.add_parser("capture", allow_abbrev=False)
    image_command.add_argument("--post-id", required=True)
    image_command.add_argument("--media-index", type=int, default=0)
    image_command.add_argument("--confirm-network-request", action="store_true")
    thread_parser = subparsers.add_parser("thread", add_help=True, allow_abbrev=False)
    thread_subparsers = thread_parser.add_subparsers(dest="thread_action", required=True)
    thread_command = thread_subparsers.add_parser("capture", allow_abbrev=False)
    thread_command.add_argument("--post-id", default=None)
    thread_command.add_argument("--max-results", type=int, default=bookmark_threads.DEFAULT_SEARCH_RESULTS)
    thread_command.add_argument("--confirm-network-request", action="store_true")
    # Issue #80. Omitted flags keep the stage-2 command (v1 file, one search page).
    thread_command.add_argument("--search-scope", choices=("auto", "recent", "all", "none"), default=None)
    thread_command.add_argument("--max-walkup-requests", type=int, default=None)
    thread_command.add_argument("--max-search-pages", type=int, default=None)
    thread_command.add_argument("--seed", choices=("auto", "bookmarked", "quoted", "both"), default=None)
    thread_command.add_argument("--plan", action="store_true",
                                help="print a local worst-case request and cost estimate; no network")
    thread_command.add_argument("--from-saved", action="store_true",
                                help="collect saved bookmarks that are missing a thread, up to the caps")
    thread_command.add_argument("--only-missing", action="store_true",
                                help="with --from-saved: the default selection, bookmarks with no v1 or v2 thread")
    thread_command.add_argument("--refresh-partial", action="store_true",
                                help="with --from-saved: re-collect bookmarks that already have a v2 thread")
    thread_command.add_argument("--max-bookmarks", type=int, default=None)
    thread_command.add_argument("--max-requests", type=int, default=None)
    context_parser = subparsers.add_parser("context", add_help=True, allow_abbrev=False)
    context_parser.add_argument("--max-items", type=int, default=10)
    context_parser.add_argument("--include-saved-details", action="store_true",
                                help="offline join with saved X metadata, page captures and verified images")
    context_parser.add_argument("--post-id", default=None,
                                help="only with --include-saved-details: render one saved bookmark by Post ID")
    context_parser.add_argument("--full-page-text", action="store_true",
                                help="only with --include-saved-details --post-id: show saved thread "
                                     "page text in full (offline, read-only); at most 262144 excerpt "
                                     "characters in total across pages, then source and state only")
    export_parser = subparsers.add_parser("export", add_help=True, allow_abbrev=False)
    export_parser.add_argument("--output", required=True,
                               help="existing directory for kb-x-bookmark-<id>-<YYYYMMDD>.md files")
    export_parser.add_argument("--full-text", action="store_true",
                               help="write the full saved post text; default is a 280-character excerpt")
    # M4. Offline theme file. The default grouper does not call a model.
    theme_parser = subparsers.add_parser("themes", add_help=True, allow_abbrev=False)
    theme_parser.add_argument("--input", required=True, help="directory of kb-x-bookmark-*.md files")
    theme_parser.add_argument("--output", required=True, help="new Markdown file for the AI theme list")
    auth_parser = subparsers.add_parser("auth", add_help=True, allow_abbrev=False)
    auth_subparsers = auth_parser.add_subparsers(dest="auth_command", required=True)
    auth_subparsers.add_parser("login", add_help=True, allow_abbrev=False)
    # M2. Prints the live-run plan. Does not call X unless --confirm-live-run.
    live_parser = subparsers.add_parser("live-run", add_help=True, allow_abbrev=False)
    live_parser.add_argument("--max-bookmarks", type=int, required=True)
    live_parser.add_argument("--max-requests", type=int, required=True)
    live_parser.add_argument("--output", required=True,
                             help="existing directory that would receive the PARA export")
    live_parser.add_argument("--confirm-live-run", action="store_true",
                             help="after the plan, run the bounded batch; omit to refuse")
    return parser


def _rate_limit_dict(rate_limit: RateLimitMetadata) -> dict[str, int | None]:
    return {
        "limit": rate_limit.limit,
        "remaining": rate_limit.remaining,
        "reset": rate_limit.reset,
    }


def _write_json_line(stream: TextIO, value: dict[str, object]) -> None:
    stream.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    stream.write("\n")


def _write_context_to_process_stdout(view: str) -> bool:
    """Write a ``context`` view to the process stdout as UTF-8, no BOM, LF only.

    Issue #83: a piped/redirected stdout on Windows uses the locale encoding
    (e.g. cp932) and translates LF to CRLF, so the view is encoded here and
    written to the binary layer, bypassing both. A text-only replacement
    without a binary layer (``contextlib.redirect_stdout``) keeps the previous
    text write. Returns False on any detectable failure (no stdout, encoding,
    write or flush); the caller then reports the fixed ``output_error``
    category. Bytes already written cannot be withdrawn, so partial output is
    never a valid result.
    """
    stream = sys.stdout
    buffer = getattr(stream, "buffer", None)
    if buffer is not None:
        try:
            data = memoryview(view.encode("utf-8"))
        except UnicodeError:
            # Nothing was written and the stream itself is intact.
            return False
    try:
        if buffer is None:
            stream.write(view)
            return True
        stream.flush()
        while data:
            written = buffer.write(data)
            if not written or written < 0:
                raise OSError("short write")
            data = data[written:]
        buffer.flush()
        return True
    except Exception:
        _discard_failed_stream(stream)
        return False


def _discard_failed_stream(stream: object) -> None:
    """Point a failed stream's descriptor at the null device (best effort).

    Unflushed bytes left in the failed stream would otherwise be flushed again
    at interpreter exit, printing "Exception ignored" and replacing exit code 2
    with 120. Streams without a descriptor are left as they are.
    """
    try:
        fd = stream.fileno()
        null = os.open(os.devnull, os.O_WRONLY)
    except Exception:
        return
    try:
        os.dup2(null, fd)
    except OSError:
        pass
    finally:
        os.close(null)


def _write_error(
    stream: TextIO,
    *,
    category: str,
    requests_attempted: int,
    rate_limit: RateLimitMetadata | None = None,
) -> None:
    safe_rate_limit = RateLimitMetadata() if rate_limit is None else rate_limit
    _write_json_line(
        stream,
        {
            "diagnostic": "error",
            "operation": "read",
            "error_category": category,
            "provider_requests_attempted": requests_attempted,
            "returned_item_count": 0,
            "continuation_returned": False,
            "rate_limit": _rate_limit_dict(safe_rate_limit),
        },
    )


def _auth_error(stream: TextIO, *, category: str) -> None:
    _write_json_line(
        stream,
        {
            "diagnostic": "error",
            "operation": "auth_login",
            "error_category": category,
            "credential_persisted": False,
        },
    )


def _exit_code_for_category(category: str) -> int:
    return 2 if category in _LOCAL_ERROR_CATEGORIES else 3


def _auth_exit_code(category: str) -> int:
    if category in {"invalid_input", "configuration_error", "credential_storage_error"}:
        return 2
    return 3


def _credential_cli_category(category: str) -> str:
    # Preserve the pre-lifecycle collection CLI contract for local credential
    # absence/corruption/expiry while the library retains finer categories.
    return "configuration_error" if category in _CREDENTIAL_LOCAL_CATEGORIES else category


def _collection_input_is_valid(max_results: object, page_token: object, *, min_results: int = 1) -> bool:
    if type(max_results) is not int or not min_results <= max_results <= 100:
        return False
    if page_token is not None and (
        not isinstance(page_token, str)
        or not page_token
        or any(ord(char) < 32 or ord(char) == 127 for char in page_token)
    ):
        return False
    return True


def _run_auth_login(
    *,
    environ: Mapping[str, str],
    credential_store: CredentialStore | None,
    oauth_transport: OAuthTransport | None,
    oauth_acquirer: OAuthAcquirer | None,
    clock: Clock | None,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    try:
        config = OAuthConfig(
            client_id=environ.get(_OAUTH_CLIENT_ID_ENV),
            redirect_uri=environ.get(_OAUTH_REDIRECT_URI_ENV),
        )
    except OAuthError as exc:
        _auth_error(stderr, category=exc.category)
        return _auth_exit_code(exc.category)

    lifecycle_store = credential_store
    if lifecycle_store is None:
        try:
            lifecycle_store = default_credential_store(environ)
        except CredentialError as exc:
            _auth_error(stderr, category=exc.category)
            return _auth_exit_code(exc.category)
        if lifecycle_store is None:
            _auth_error(stderr, category="configuration_error")
            return 2

    acquire = acquire_user_token if oauth_acquirer is None else oauth_acquirer
    try:
        result = acquire(
            config,
            refresh_capable=True,
            transport=oauth_transport,
        )
    except OAuthError as exc:
        _auth_error(stderr, category=exc.category)
        return _auth_exit_code(exc.category)
    except Exception:
        _auth_error(stderr, category="provider_error")
        return 3

    if not isinstance(result, OAuthTokenResult):
        _auth_error(stderr, category="provider_error")
        return 3
    if result.refresh_token is None:
        _auth_error(stderr, category="provider_error")
        return 3
    if (
        isinstance(result.expires_in, bool)
        or not isinstance(result.expires_in, int)
        or result.expires_in <= 0
    ):
        _auth_error(stderr, category="provider_error")
        return 3

    try:
        persist_oauth_result(result, store=lifecycle_store, now=clock)
    except CredentialError as exc:
        _auth_error(stderr, category=exc.category)
        return _auth_exit_code(exc.category)
    except Exception:
        _auth_error(stderr, category="credential_storage_error")
        return 2

    _write_json_line(
        stdout,
        {
            "operation": "auth_login",
            "status": "success",
            "credential_persisted": True,
            "refresh_capable": True,
        },
    )
    return 0


def _thread_v2_requested(args: argparse.Namespace) -> bool:
    """True when the caller opted into Issue #80. The bare stage-2 command stays v1."""
    return bool(
        args.plan or args.search_scope or args.seed or args.from_saved
        or args.only_missing or args.refresh_partial
        or args.max_walkup_requests is not None
        or args.max_search_pages is not None
        or args.max_bookmarks is not None
        or args.max_requests is not None
    )


def _v2_rates(stats: bookmark_threads_v2.CollectStats) -> dict[str, dict[str, int | None]]:
    return {
        "post_lookup": _rate_limit_dict(stats.post_lookup_rate_limit),
        "search_all": _rate_limit_dict(stats.search_all_rate_limit),
        "search_recent": _rate_limit_dict(stats.search_recent_rate_limit),
    }


def _run_thread_capture_from_saved(
    *,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    transport: Transport | None,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Issue #80 batch: saved bookmarks, hard request cap, no retry on 429."""

    def emit(payload: dict[str, object], category: str | None = None) -> int:
        _write_json_line(stderr if category else stdout, payload)
        if category is None:
            return 0
        return _exit_code_for_category(category)

    scope = args.search_scope or "auto"
    seed_mode = args.seed or "auto"
    walkup = bookmark_threads_v2.DEFAULT_MAX_WALKUP if args.max_walkup_requests is None else args.max_walkup_requests
    pages = bookmark_threads_v2.DEFAULT_MAX_SEARCH_PAGES if args.max_search_pages is None else args.max_search_pages
    max_bookmarks = (bookmark_threads_v2.DEFAULT_MAX_BOOKMARKS
                     if args.max_bookmarks is None else args.max_bookmarks)
    max_requests = (bookmark_threads_v2.DEFAULT_MAX_REQUESTS
                    if args.max_requests is None else args.max_requests)
    if (not args.from_saved or args.post_id is not None
            or args.thread_action != "capture"
            or type(args.max_results) is not int
            or not bookmark_threads.MIN_SEARCH_RESULTS <= args.max_results <= bookmark_threads.MAX_SEARCH_RESULTS
            or scope not in ("auto", "recent", "all", "none")
            or seed_mode not in ("auto", "bookmarked", "quoted", "both")
            or type(walkup) is not int or not 0 <= walkup <= bookmark_threads_v2.MAX_WALKUP_REQUESTS
            or type(pages) is not int or not 1 <= pages <= bookmark_threads_v2.MAX_SEARCH_PAGES
            or type(max_bookmarks) is not int or not 1 <= max_bookmarks <= bookmark_threads_v2.MAX_BOOKMARKS
            or type(max_requests) is not int or not 1 <= max_requests <= bookmark_threads_v2.MAX_REQUESTS
            or (args.only_missing and args.refresh_partial)
            or (args.plan and args.confirm_network_request)
            or not args.plan and not args.confirm_network_request):
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "invalid_input", "provider_requests_attempted": 0,
            "saved": 0, "not_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
        }, "invalid_input")

    try:
        store = bookmark_preflight(environ)
        if store.value is None:
            raise BookmarkStoreError("storage_error")
        extras = bookmark_enrichment.preflight(store)
        v1_snapshot = bookmark_threads.preflight(store)
        v2_snapshot = bookmark_threads_v2.preflight(store)
        chosen = bookmark_threads_v2.select_saved_bookmarks(
            store, v1_snapshot.value, v2_snapshot.value, refresh_partial=args.refresh_partial,
        )[:max_bookmarks]
    except (BookmarkStoreError, EnrichmentError, ThreadStoreError) as exc:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": exc.category, "provider_requests_attempted": 0,
            "saved": 0, "not_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
        }, exc.category)
    except Exception:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "storage_error", "provider_requests_attempted": 0,
            "saved": 0, "not_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
        }, "storage_error")

    now = bookmark_threads_v2.utcnow()
    archive = bookmark_threads_v2.full_archive_enabled(dict(environ))
    bearer_token = environ.get(_BEARER_ENV)
    if not args.plan and not _is_safe_bearer_token(bearer_token):
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "configuration_error", "provider_requests_attempted": 0,
            "saved": 0, "not_attempted": len(chosen),
            "persistence_attempted": False, "persistence_succeeded": False,
        }, "configuration_error")

    requests_used = 0
    budget_used = 0
    saved = 0
    not_attempted = 0
    stopped: str | None = None
    # One clock for the whole batch. Each collect() would otherwise forget the
    # previous bookmark's Full-Archive search and skip the 1.1s gap.
    archive_pacing: list[float | None] = [None]
    for index, post_id in enumerate(chosen):
        stored_posts = (v2_snapshot.value or {}).get("posts", {})
        try:
            _subject, seeds, need, plan_rows = bookmark_threads_v2.estimate_bookmark(
                store, extras, post_id,
                v1_value=v1_snapshot.value, stored_posts=stored_posts,
                scope=scope, seed_mode=seed_mode, walkup=walkup, pages=pages,
                max_results=args.max_results, now=now, full_archive_enabled=archive,
            )
        except ThreadStoreError as exc:
            return emit({
                "diagnostic": "error", "operation": "thread", "schema_version": "2",
                "error_category": exc.category, "provider_requests_attempted": requests_used,
                "saved": saved, "not_attempted": len(chosen) - index,
                "persistence_attempted": False, "persistence_succeeded": False,
            }, exc.category)
        # Hold the cap against the worst case, not the requests already sent,
        # so a cheap first bookmark cannot start a later one that might exceed it.
        if budget_used + need > max_requests:
            not_attempted += len(chosen) - index
            break
        budget_used += need
        if args.plan:
            for target_id, seed_role, resolved, estimate in plan_rows:
                _write_json_line(stdout, {
                    "diagnostic": "plan", "operation": "thread", "schema_version": "2",
                    "bookmark_post_id": post_id, "seed_role": seed_role,
                    "target_post_id": target_id, "search_scope": resolved,
                    "provider_requests_attempted": 0, **estimate,
                })
            continue
        result = bookmark_threads_v2.collect(
            bookmark_post_id=post_id,
            seeds=seeds,
            bearer_token=bearer_token,
            requested_scope=scope,
            max_results=args.max_results,
            max_walkup_requests=walkup,
            max_search_pages=pages,
            full_archive_enabled=archive,
            now=now,
            stored_posts=stored_posts,
            v1_value=v1_snapshot.value,
            transport=transport,
            retrieved_at=now,
            # The scopes reserved above. A lookup must not upgrade a later seed
            # and spend a search the cap did not count.
            resolved_scopes=tuple(row[2] for row in plan_rows),
            last_search_all_at=archive_pacing,
        )
        requests_used += result.stats.requests_attempted
        if requests_used > max_requests:
            # The pre-check uses the worst case, so this is a defensive stop.
            not_attempted += len(chosen) - index
            stopped = "invalid_input"
            break
        if result.observations:
            try:
                document = bookmark_threads_v2.apply_observations(
                    v2_snapshot, v1_snapshot.value, v1_snapshot.raw,
                    subject_id=_subject, observations=result.observations, retrieved_at=now,
                )
                bookmark_threads_v2.save(v2_snapshot, document)
                saved += 1
                v2_snapshot = bookmark_threads_v2.preflight(store)
            except ThreadStoreError as exc:
                return emit({
                    "diagnostic": "error", "operation": "thread", "schema_version": "2",
                    "error_category": exc.category,
                    "provider_requests_attempted": requests_used,
                    "saved": saved, "not_attempted": len(chosen) - index - 1,
                    "persistence_attempted": True, "persistence_succeeded": False,
                    "persistence_may_have_occurred": exc.may_have_occurred,
                    "rate_limits": _v2_rates(result.stats),
                }, exc.category)
        if result.terminal_category:
            stopped = result.terminal_category
            not_attempted += len(chosen) - index - 1
            break
    if args.plan and stopped is None:
        _write_json_line(stderr, {
            "diagnostic": "usage", "operation": "thread", "schema_version": "2",
            "provider_requests_attempted": 0, "saved": 0, "not_attempted": not_attempted,
            "planned_requests": budget_used,
        })
        return 0
    if stopped:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": stopped, "provider_requests_attempted": requests_used,
            "saved": saved, "not_attempted": not_attempted,
            "persistence_attempted": saved > 0, "persistence_succeeded": saved > 0,
            "persistence_may_have_occurred": False,
        }, stopped)
    _write_json_line(stdout, {
        "operation": "thread", "schema_version": "2", "from_saved": True,
        "saved": saved, "not_attempted": not_attempted, "persistence_succeeded": True,
    })
    _write_json_line(stderr, {
        "diagnostic": "usage", "operation": "thread", "schema_version": "2",
        "provider_requests_attempted": requests_used,
        "saved": saved, "not_attempted": not_attempted,
        "persistence_attempted": True, "persistence_succeeded": True,
    })
    return 0


def _run_live_run(
    *,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    transport: Transport | None,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """Print the live-run plan. Collect only when --confirm-live-run is set."""
    walkup = bookmark_threads_v2.DEFAULT_MAX_WALKUP
    pages = bookmark_threads_v2.DEFAULT_MAX_SEARCH_PAGES
    max_results = bookmark_threads.DEFAULT_SEARCH_RESULTS
    if (type(args.max_bookmarks) is not int
            or not 1 <= args.max_bookmarks <= bookmark_threads_v2.MAX_BOOKMARKS
            or type(args.max_requests) is not int
            or not 1 <= args.max_requests <= bookmark_threads_v2.MAX_REQUESTS
            or not isinstance(args.output, str) or not args.output):
        _write_json_line(stderr, {
            "diagnostic": "error", "operation": "live_run",
            "error_category": "invalid_input", "provider_requests_attempted": 0,
        })
        return 2
    try:
        kb_export.assert_output_dir(Path(args.output))
        store = bookmark_preflight(environ)
        if store.value is None:
            raise BookmarkStoreError("storage_error")
        extras = bookmark_enrichment.preflight(store)
        v1_snapshot = bookmark_threads.preflight(store)
        v2_snapshot = bookmark_threads_v2.preflight(store)
        plan = live_run.build_plan(
            store, extras,
            v1_value=v1_snapshot.value, v2_value=v2_snapshot.value,
            max_bookmarks=args.max_bookmarks, max_requests=args.max_requests,
            scope="auto", seed_mode="auto", walkup=walkup, pages=pages,
            max_results=max_results, now=bookmark_threads_v2.utcnow(),
            full_archive_enabled=bookmark_threads_v2.full_archive_enabled(dict(environ)),
            refresh_partial=False, output_dir=str(Path(args.output)),
        )
    except (BookmarkStoreError, EnrichmentError, ThreadStoreError, kb_export.ExportError) as exc:
        _write_json_line(stderr, {
            "diagnostic": "error", "operation": "live_run",
            "error_category": exc.category, "provider_requests_attempted": 0,
        })
        return _exit_code_for_category(exc.category)
    except Exception:
        _write_json_line(stderr, {
            "diagnostic": "error", "operation": "live_run",
            "error_category": "storage_error", "provider_requests_attempted": 0,
        })
        return 2
    _write_json_line(stdout, plan)
    if not args.confirm_live_run:
        _write_json_line(stderr, {
            "diagnostic": "error", "operation": "live_run",
            "error_category": "confirm_required", "provider_requests_attempted": 0,
            "refused": True,
        })
        return 2
    batch = argparse.Namespace(
        command="thread", thread_action="capture", post_id=None,
        max_results=max_results, confirm_network_request=True, plan=False,
        search_scope="auto", max_walkup_requests=walkup, max_search_pages=pages,
        seed="auto", from_saved=True, only_missing=True, refresh_partial=False,
        max_bookmarks=args.max_bookmarks, max_requests=args.max_requests,
    )
    code = _run_thread_capture_from_saved(
        args=batch, environ=environ, transport=transport, stdout=stdout, stderr=stderr,
    )
    if code != 0:
        return code
    try:
        counts = kb_export.export_store(
            store, Path(args.output), full_text=False,
            only_ids=frozenset(plan["started_ids"]),
        )
    except (BookmarkStoreError, kb_export.ExportError) as exc:
        _write_json_line(stderr, {
            "diagnostic": "error", "operation": "live_run",
            "error_category": exc.category, "provider_requests_attempted": 0,
        })
        return _exit_code_for_category(exc.category)
    _write_json_line(stdout, {
        "operation": "live_run", "exported": counts["exported"],
        "skipped": counts["skipped"], "output_dir": plan["output_dir"],
    })
    return 0


def _run_thread_capture_v2(
    *,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    transport: Transport | None,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """One bookmark, same-author chain, bounded walk-up and search. No implicit retry."""
    if (args.from_saved or args.only_missing or args.refresh_partial
            or args.max_bookmarks is not None or args.max_requests is not None):
        return _run_thread_capture_from_saved(
            args=args, environ=environ, transport=transport, stdout=stdout, stderr=stderr,
        )

    def emit(payload: dict[str, object], category: str | None = None) -> int:
        _write_json_line(stderr if category else stdout, payload)
        if category is None:
            return 0
        return _exit_code_for_category(category)

    scope = args.search_scope or "auto"
    seed_mode = args.seed or "auto"
    walkup = bookmark_threads_v2.DEFAULT_MAX_WALKUP if args.max_walkup_requests is None else args.max_walkup_requests
    pages = bookmark_threads_v2.DEFAULT_MAX_SEARCH_PAGES if args.max_search_pages is None else args.max_search_pages
    if (args.thread_action != "capture"
            or not _is_provider_compatible_post_id(args.post_id)
            or type(args.max_results) is not int
            or not bookmark_threads.MIN_SEARCH_RESULTS <= args.max_results <= bookmark_threads.MAX_SEARCH_RESULTS
            or scope not in ("auto", "recent", "all", "none")
            or seed_mode not in ("auto", "bookmarked", "quoted", "both")
            or type(walkup) is not int or not 0 <= walkup <= bookmark_threads_v2.MAX_WALKUP_REQUESTS
            or type(pages) is not int or not 1 <= pages <= bookmark_threads_v2.MAX_SEARCH_PAGES
            or (args.plan and args.confirm_network_request)
            or not args.plan and not args.confirm_network_request):
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "invalid_input", "provider_requests_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
            "persistence_may_have_occurred": False,
        }, "invalid_input")

    try:
        store = bookmark_preflight(environ)
        if store.value is None:
            raise BookmarkStoreError("storage_error")
        extras = bookmark_enrichment.preflight(store)
        subject, seeds = bookmark_threads_v2.select_seeds(store, extras, args.post_id, seed_mode)
        v1_snapshot = bookmark_threads.preflight(store)
        v2_snapshot = bookmark_threads_v2.preflight(store)
    except (BookmarkStoreError, EnrichmentError, ThreadStoreError) as exc:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": exc.category, "provider_requests_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
            "persistence_may_have_occurred": False,
        }, exc.category)
    except Exception:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "storage_error", "provider_requests_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
            "persistence_may_have_occurred": False,
        }, "storage_error")

    now = bookmark_threads_v2.utcnow()
    archive = bookmark_threads_v2.full_archive_enabled(dict(environ))
    stored_posts = (v2_snapshot.value or {}).get("posts", {})
    if args.plan:
        for target_id, seed_role, _relation in seeds:
            created = None
            if scope == "auto":
                created = bookmark_threads_v2.local_created_at(
                    v2_snapshot.value, v1_snapshot.value, target_id)
            resolved = (bookmark_threads_v2.decide_search_scope(
                created, now, full_archive_enabled=archive) if scope == "auto" else scope)
            estimate_pages = 0 if resolved == "none" else pages
            estimate = bookmark_threads_v2.worst_case_estimate(walkup, estimate_pages, args.max_results)
            _write_json_line(stdout, {
                "diagnostic": "plan", "operation": "thread", "schema_version": "2",
                "bookmark_post_id": args.post_id, "seed_role": seed_role,
                "target_post_id": target_id, "search_scope": resolved,
                "provider_requests_attempted": 0, **estimate,
            })
        return 0

    bearer_token = environ.get(_BEARER_ENV)
    if not _is_safe_bearer_token(bearer_token):
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": "configuration_error", "provider_requests_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
            "persistence_may_have_occurred": False,
        }, "configuration_error")

    try:
        result = bookmark_threads_v2.collect(
            bookmark_post_id=args.post_id,
            seeds=seeds,
            bearer_token=bearer_token,
            requested_scope=scope,
            max_results=args.max_results,
            max_walkup_requests=walkup,
            max_search_pages=pages,
            full_archive_enabled=archive,
            now=now,
            stored_posts=stored_posts,
            v1_value=v1_snapshot.value,
            transport=transport,
            retrieved_at=now,
        )
    except ThreadStoreError as exc:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": exc.category, "provider_requests_attempted": 0,
            "persistence_attempted": False, "persistence_succeeded": False,
            "persistence_may_have_occurred": False,
        }, exc.category)

    saved = False
    if result.observations:
        try:
            document = bookmark_threads_v2.apply_observations(
                v2_snapshot, v1_snapshot.value, v1_snapshot.raw,
                subject_id=subject, observations=result.observations, retrieved_at=now,
            )
            bookmark_threads_v2.save(v2_snapshot, document)
            saved = True
        except ThreadStoreError as exc:
            return emit({
                "diagnostic": "error", "operation": "thread", "schema_version": "2",
                "error_category": exc.category,
                "provider_requests_attempted": result.stats.requests_attempted,
                "persistence_attempted": True, "persistence_succeeded": False,
                "persistence_may_have_occurred": exc.may_have_occurred,
                "rate_limits": _v2_rates(result.stats),
            }, exc.category)

    if result.terminal_category:
        return emit({
            "diagnostic": "error", "operation": "thread", "schema_version": "2",
            "error_category": result.terminal_category,
            "provider_requests_attempted": result.stats.requests_attempted,
            "walkup_requests": result.stats.walkup_requests,
            "search_pages": result.stats.search_pages,
            "persistence_attempted": saved, "persistence_succeeded": saved,
            "persistence_may_have_occurred": False,
            "rate_limits": _v2_rates(result.stats),
        }, result.terminal_category)

    _write_json_line(stdout, {
        "operation": "thread", "schema_version": "2",
        "bookmark_post_id": args.post_id, "persistence_succeeded": True,
        "seeds": [{
            "seed_role": obs["anchor"]["seed_role"],
            "target_post_id": obs["anchor"]["target_post_id"],
            "thread_key": obs["thread_key"],
            "completeness": None if obs["thread"] is None else obs["thread"]["completeness"],
            "completeness_flags": [] if obs["thread"] is None else obs["thread"]["completeness_flags"],
            "search_scope_used": None if obs["thread"] is None else obs["thread"]["last_collection"]["search_scope_used"],
            "search_state": None if obs["thread"] is None else obs["thread"]["last_collection"]["search_state"],
        } for obs in result.observations],
    })
    _write_json_line(stderr, {
        "diagnostic": "usage", "operation": "thread", "schema_version": "2",
        "provider_requests_attempted": result.stats.requests_attempted,
        "walkup_requests": result.stats.walkup_requests,
        "search_pages": result.stats.search_pages,
        "search_returned_count": result.stats.search_returned_count,
        "rate_limits": _v2_rates(result.stats),
        "persistence_attempted": True, "persistence_succeeded": True,
    })
    return 0


def _run_thread_capture(
    *,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    transport: Transport | None,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    empty_rates = {
        "post_lookup": _rate_limit_dict(RateLimitMetadata()),
        "search_all": _rate_limit_dict(RateLimitMetadata()),
    }

    def emit_error(
        category: str,
        *,
        attempted: int = 0,
        persistence_attempted: bool = False,
        persistence_may_have_occurred: bool = False,
        rates: dict[str, dict[str, int | None]] | None = None,
    ) -> int:
        _write_json_line(stderr, {
            "diagnostic": "error",
            "operation": "thread",
            "error_category": category,
            "provider_requests_attempted": attempted,
            "persistence_attempted": persistence_attempted,
            "persistence_succeeded": False,
            "persistence_may_have_occurred": persistence_may_have_occurred,
            "rate_limits": empty_rates if rates is None else rates,
        })
        return _exit_code_for_category(category)

    if _thread_v2_requested(args):
        return _run_thread_capture_v2(
            args=args, environ=environ, transport=transport, stdout=stdout, stderr=stderr,
        )

    if (args.thread_action != "capture"
            or not args.confirm_network_request
            or not _is_provider_compatible_post_id(args.post_id)
            or type(args.max_results) is not int
            or not bookmark_threads.MIN_SEARCH_RESULTS <= args.max_results <= bookmark_threads.MAX_SEARCH_RESULTS):
        return emit_error("invalid_input")

    try:
        store = bookmark_preflight(environ)
        if store.value is None:
            raise BookmarkStoreError("storage_error")
        extras = bookmark_enrichment.preflight(store)
        subject, target_post_id, seed_role, bookmark_relation = bookmark_threads.select_target(
            store, extras, args.post_id
        )
        thread_snapshot = bookmark_threads.preflight(store)
    except (BookmarkStoreError, EnrichmentError, ThreadStoreError) as exc:
        return emit_error(exc.category)
    except Exception:
        return emit_error("storage_error")

    bearer_token = environ.get(_BEARER_ENV)
    if not _is_safe_bearer_token(bearer_token):
        return emit_error("configuration_error")

    try:
        result = bookmark_threads.collect_thread(
            bookmark_post_id=args.post_id,
            target_post_id=target_post_id,
            seed_role=seed_role,
            bookmark_relation_to_target=bookmark_relation,
            bearer_token=bearer_token,
            max_results=args.max_results,
            transport=transport,
        )
    except XApiError as exc:
        lookup_rate = exc.post_lookup_rate_limit if hasattr(exc, "post_lookup_rate_limit") else exc.rate_limit
        search_rate = exc.rate_limit if hasattr(exc, "post_lookup_rate_limit") else RateLimitMetadata()
        return emit_error(
            exc.category,
            attempted=exc.requests_attempted,
            rates={
                "post_lookup": _rate_limit_dict(lookup_rate),
                "search_all": _rate_limit_dict(search_rate),
            },
        )

    rates = {
        "post_lookup": _rate_limit_dict(result.post_lookup_rate_limit),
        "search_all": _rate_limit_dict(result.search_rate_limit),
    }
    try:
        bookmark_threads.save(thread_snapshot, subject_id=subject, record=result.record)
    except ThreadStoreError as exc:
        return emit_error(
            exc.category,
            attempted=result.requests_attempted,
            persistence_attempted=True,
            persistence_may_have_occurred=exc.may_have_occurred,
            rates=rates,
        )

    _write_json_line(stdout, {
        "operation": "thread",
        "bookmark_post_id": args.post_id,
        "target_post_id": target_post_id,
        "seed_role": seed_role,
        "search_state": result.record["search_state"],
        "search_truncated": result.record["search_truncated"],
        "completeness": result.record["completeness"],
        "thread_post_count": len(result.record["thread_posts"]),
        "referenced_post_count": len(result.record["referenced_posts"]),
        "persistence_succeeded": True,
    })
    _write_json_line(stderr, {
        "diagnostic": "usage",
        "operation": "thread",
        "provider_requests_attempted": result.requests_attempted,
        "returned_post_count": len(result.record["thread_posts"]),
        "search_returned_count": result.search_returned_count,
        "search_max_results": args.max_results,
        "search_truncated": result.record["search_truncated"],
        "rate_limits": rates,
        "persistence_attempted": True,
        "persistence_succeeded": True,
    })
    return 0


def _run_thread_page_capture(*, args, environ: Mapping[str, str], stdout: TextIO,
                             stderr: TextIO) -> int:
    """Issue #77 stage 3: one URL saved in a thread record; no X request."""
    attempted = 0
    if (args.page_action != "capture" or not args.confirm_network_request
            or not _is_provider_compatible_post_id(args.post_id)
            or not _is_provider_compatible_post_id(args.source_post_id)
            or type(args.url_index) is not int
            or not 0 <= args.url_index <= thread_pages.MAX_URL_INDEX):
        category = "invalid_input"
    else:
        try:
            store = bookmark_preflight(environ)
            threads = bookmark_threads.preflight(store)
            subject, url = thread_pages.select_url(
                store, threads, args.post_id, args.source_post_id, args.url_index)
            snapshot = thread_pages.preflight(store)
            result = page_capture.capture_one(
                url, at=page_capture.utcnow(), deny_x_hosts=True, technical=True)
            # A target blocked before connecting makes no external request.
            attempted = 0 if result["state"] == "blocked_target" and result["final_url"] is None else None
            thread_pages.save(snapshot, subject_id=subject, bookmark_post_id=args.post_id,
                              source_post_id=args.source_post_id, url_index=args.url_index,
                              result=result)
        except (BookmarkStoreError, ThreadStoreError, page_capture.PageCaptureError) as exc:
            category = exc.category
        except Exception:
            category = "storage_error"
        else:
            _write_json_line(stdout, {
                "operation": "page", "post_id": args.post_id,
                "source_post_id": args.source_post_id, "url_index": args.url_index,
                "state": result["state"], "http_status": result["http_status"],
                "excerpt_truncated": result["excerpt_truncated"],
                "persistence_succeeded": True,
            })
            return 0
    _write_json_line(stderr, {
        "diagnostic": "error", "operation": "page", "error_category": category,
        "external_requests_attempted": attempted,
    })
    return 2


def main(
    argv: list[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    credential_store: CredentialStore | None = None,
    oauth_transport: OAuthTransport | None = None,
    oauth_acquirer: OAuthAcquirer | None = None,
    clock: Clock | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run an x-context command and return its process exit code."""

    selected_argv = sys.argv[1:] if argv is None else argv
    selected_environ = os.environ if environ is None else environ
    selected_stdout = sys.stdout if stdout is None else stdout
    selected_stderr = sys.stderr if stderr is None else stderr

    parser = _build_parser()
    try:
        args = parser.parse_args(selected_argv)
    except _CliUsageError:
        if selected_argv and selected_argv[0] in ("bookmarks", "likes", "posts"):
            _collection_diagnostic(selected_stderr, operation=selected_argv[0], error=XApiError("invalid_input"))
            return 2
        if selected_argv and selected_argv[0] == "page":
            _write_json_line(selected_stderr, {"diagnostic":"error","operation":"page","error_category":"invalid_input","external_requests_attempted":0})
            return 2
        if selected_argv and selected_argv[0] == "context":
            _write_json_line(selected_stderr, {
                "diagnostic": "error", "operation": "context",
                "error_category": "invalid_input", "provider_requests_attempted": 0,
            })
            return 2
        if selected_argv and selected_argv[0] == "thread":
            _write_json_line(selected_stderr, {
                "diagnostic": "error", "operation": "thread",
                "error_category": "invalid_input", "provider_requests_attempted": 0,
            })
            return 2
        if selected_argv and selected_argv[0] == "auth":
            _auth_error(selected_stderr, category="invalid_input")
            return 2
        _write_error(
            selected_stderr,
            category="invalid_input",
            requests_attempted=0,
        )
        return 2

    if args.command == "page" and args.source_post_id is not None:
        return _run_thread_page_capture(args=args, environ=selected_environ,
                                        stdout=selected_stdout, stderr=selected_stderr)

    if args.command == "page":
        if args.url_index is None:
            args.url_index = 0
        # Explicit one-Post/one-URL operation, no X credentials or requests.
        if (args.page_action != "capture" or not args.confirm_network_request
                or not isinstance(args.post_id, str) or not args.post_id.isascii()
                or not args.post_id.isdigit() or not 1 <= len(args.post_id) <= 19
                or type(args.url_index) is not int or not 0 <= args.url_index <= 19):
            category = "invalid_input"
            attempted = 0
        else:
            attempted = 0
            try:
                store = bookmark_preflight(selected_environ)
                extras = bookmark_enrichment.preflight(store)
                subject, url = page_capture.select_url(store, extras, args.post_id, args.url_index)
                snapshot = page_capture.preflight(store, extras)
                result = page_capture.capture_one(url, at=page_capture.utcnow())
                # Some terminal result states make no external request.
                attempted = 0 if result["state"] == "blocked_target" else None
                page_capture.save(snapshot, subject_id=subject, post_id=args.post_id,
                                  url_index=args.url_index, result=result)
            except (BookmarkStoreError, EnrichmentError, page_capture.PageCaptureError) as exc:
                category = exc.category
            except Exception:
                category = "storage_error"
            else:
                _write_json_line(selected_stdout, {
                    "operation": "page", "post_id": args.post_id, "url_index": args.url_index,
                    "state": result["state"], "http_status": result["http_status"],
                    "persistence_succeeded": True,
                })
                return 0
        _write_json_line(selected_stderr, {
            "diagnostic": "error", "operation": "page", "error_category": category,
            "external_requests_attempted": attempted,
        })
        return 2

    if args.command == "loop-demo":
        from . import loop_demo
        try:
            counts = loop_demo.run_loop(Path(args.fixture), Path(args.output))
        except kb_export.ExportError as exc:
            _write_json_line(selected_stderr, {
                "diagnostic": "error", "operation": "loop_demo",
                "error_category": exc.category, "provider_requests_attempted": 0,
            })
            return 2
        _write_json_line(selected_stdout, {
            "operation": "loop_demo", **counts, "provider_requests_attempted": 0,
        })
        return 0

    if args.command == "image":
        # One explicitly selected X-included-media URL; never resolve X tokens.
        if (args.image_action != "capture" or not args.confirm_network_request
                or not isinstance(args.post_id, str) or not args.post_id.isascii()
                or not args.post_id.isdigit() or not 1 <= len(args.post_id) <= 19
                or type(args.media_index) is not int
                or not 0 <= args.media_index <= image_capture.MAX_MEDIA_INDEX):
            category = "invalid_input"
            attempted = 0
        else:
            attempted = 0
            try:
                store = bookmark_preflight(selected_environ)
                extras = bookmark_enrichment.preflight(store)
                subject, url, field = image_capture.select_image(
                    store, extras, args.post_id, args.media_index)
                snapshot = image_capture.preflight(store, extras)
                result, content = image_capture.capture_one(
                    url, at=page_capture.utcnow())
                attempted = 0 if result["state"] in ("not_available", "blocked_target") else None
                image_capture.save(
                    snapshot, subject_id=subject, post_id=args.post_id,
                    media_index=args.media_index, source_field=field,
                    result=result, image=content)
            except (BookmarkStoreError, EnrichmentError, image_capture.ImageCaptureError) as exc:
                category = exc.category
            except Exception:
                category = "storage_error"
            else:
                _write_json_line(selected_stdout, {
                    "operation": "image", "post_id": args.post_id,
                    "media_index": args.media_index,
                    "state": result["state"],
                    "http_status": result["http_status"],
                    "persistence_succeeded": True,
                })
                return 0
        _write_json_line(selected_stderr, {
            "diagnostic": "error", "operation": "image",
            "error_category": category, "external_requests_attempted": attempted,
        })
        return 2

    if args.command == "live-run":
        return _run_live_run(
            args=args, environ=selected_environ, transport=transport,
            stdout=selected_stdout, stderr=selected_stderr,
        )

    if args.command == "thread":
        return _run_thread_capture(
            args=args,
            environ=selected_environ,
            transport=transport,
            stdout=selected_stdout,
            stderr=selected_stderr,
        )

    if args.command == "themes":
        from . import theme_file
        try:
            counts = theme_file.write_theme_file(
                Path(args.input), Path(args.output),
                updated_at=bookmark_threads_v2.utcnow(),
            )
        except kb_export.ExportError as exc:
            _write_json_line(selected_stderr, {
                "diagnostic": "error", "operation": "themes",
                "error_category": exc.category, "provider_requests_attempted": 0,
            })
            return 2
        _write_json_line(selected_stdout, {
            "operation": "themes", "themes": counts["themes"],
            "bookmarks": counts["bookmarks"], "provider_requests_attempted": 0,
        })
        return 0

    if args.command == "export":
        # Offline files only. No X API, no Google API, no credential load.
        try:
            snapshot = bookmark_preflight(selected_environ)
            counts = kb_export.export_store(
                snapshot, Path(args.output), full_text=args.full_text)
        except BookmarkStoreError as exc:
            category = exc.category
        except kb_export.ExportError as exc:
            category = exc.category
        except Exception:
            category = "storage_error"
        else:
            _write_json_line(selected_stdout, {
                "operation": "export", "exported": counts["exported"],
                "skipped": counts["skipped"], "full_text": args.full_text,
            })
            return 0
        _write_json_line(selected_stderr, {
            "diagnostic": "error", "operation": "export",
            "error_category": category, "provider_requests_attempted": 0,
        })
        return 2

    if args.command == "context":
        # Explicit local-only display: no credentials, provider request or write.
        if (type(args.max_items) is not int or not 1 <= args.max_items <= 10
                or (args.post_id is not None and (
                    not args.include_saved_details or not _is_provider_compatible_post_id(args.post_id)
                ))
                or (args.full_page_text and (not args.include_saved_details or args.post_id is None))):
            category = "invalid_input"
        else:
            try:
                snapshot = bookmark_preflight(selected_environ)
                if snapshot.value is None:
                    raise BookmarkStoreError("storage_error")
                if args.include_saved_details:
                    metadata = enrichment_preflight(snapshot)
                    if metadata.value is None:
                        # Orphan page/image manifests cannot be treated as
                        # belonging to an unspecified enrichment record.
                        page_path = snapshot.path.with_name("bookmark-pages-v1.json")
                        image_path = snapshot.path.with_name("bookmark-images-v1.json")
                        if any(p.exists() or p.is_symlink() for p in (page_path, image_path)):
                            raise ContextViewError("storage_error")
                        pages = page_capture.PageSnapshot(page_path, None, None)
                        images = image_capture.ImageSnapshot(image_path, None, None)
                    else:
                        pages = page_capture.preflight(snapshot, metadata)
                        images = image_capture.preflight(snapshot, metadata)
                    threads = bookmark_threads.preflight(snapshot)
                    threads_v2 = bookmark_threads_v2.preflight(snapshot)
                    # Read independently of the enrichment/AC-2 page sidecars.
                    saved_thread_pages = thread_pages.preflight(snapshot)
                    view = render_combined_context(
                        snapshot, metadata, pages, images,
                        threads=threads, thread_pages=saved_thread_pages,
                        threads_v2=threads_v2,
                        max_items=args.max_items, post_id=args.post_id,
                        full_page_text=args.full_page_text)
                else:
                    view = render_local_context(snapshot.value, max_items=args.max_items)
            except (BookmarkStoreError, EnrichmentError, page_capture.PageCaptureError,
                    image_capture.ImageCaptureError, ThreadStoreError, ContextViewError) as exc:
                category = exc.category
            except Exception:
                category = "storage_error"
            else:
                if stdout is not None:
                    # An explicitly injected stream keeps its own encoding and
                    # newline settings (Issue #83 AC-5).
                    selected_stdout.write(view)
                    return 0
                if _write_context_to_process_stdout(view):
                    return 0
                category = "output_error"
        try:
            _write_json_line(selected_stderr, {
                "diagnostic": "error", "operation": "context",
                "error_category": category, "provider_requests_attempted": 0,
            })
            if category == "output_error":
                selected_stderr.flush()
        except Exception:
            if category != "output_error":
                raise
            # stderr may point to the same failed destination as stdout.
            # Prevent its buffered bytes from being retried at interpreter exit.
            if stderr is None:
                _discard_failed_stream(selected_stderr)
        return 2

    if args.command == "auth":
        if args.auth_command != "login":
            _auth_error(selected_stderr, category="invalid_input")
            return 2
        return _run_auth_login(
            environ=selected_environ,
            credential_store=credential_store,
            oauth_transport=oauth_transport,
            oauth_acquirer=oauth_acquirer,
            clock=clock,
            stdout=selected_stdout,
            stderr=selected_stderr,
        )

    if args.command in ("bookmarks", "likes", "posts"):
        min_results = 5 if args.command == "posts" else 1
        if not _collection_input_is_valid(args.max_results, args.page_token, min_results=min_results):
            _collection_diagnostic(
                selected_stderr,
                operation=args.command,
                error=XApiError("invalid_input"),
                page_size=args.max_results if type(args.max_results) is int and min_results <= args.max_results <= 100 else None,
                credential_source=None,
                refresh_attempted=False,
                credential_requests_attempted=0,
            )
            return 2

        if args.command == "bookmarks" and args.enrich and args.bookmark_action != "save":
            _collection_diagnostic(selected_stderr, operation="bookmarks", error=XApiError("invalid_input"))
            return 2
        bookmark_snapshot = None
        enrichment_snapshot = None
        if args.command == 'bookmarks' and args.bookmark_action == 'save':
            try:
                bookmark_snapshot = bookmark_preflight(selected_environ)
                if args.enrich:
                    enrichment_snapshot = enrichment_preflight(bookmark_snapshot)
            except (BookmarkStoreError, EnrichmentError) as exc:
                _collection_diagnostic(
                    selected_stderr, operation=args.command, error=XApiError(exc.category),
                    page_size=args.max_results,
                    storage={'persistence_attempted': False, 'persistence_succeeded': False,
                             'persistence_may_have_occurred': False},
                )
                return _exit_code_for_category(exc.category)

        lifecycle_store = credential_store
        try:
            if _USER_TOKEN_ENV not in selected_environ and lifecycle_store is None:
                lifecycle_store = default_credential_store(selected_environ)
                if lifecycle_store is None:
                    raise CredentialError("credential_missing")
            resolution = resolve_user_access_token(
                environ=selected_environ,
                store=lifecycle_store,  # env override path does not touch the store
                client_id=selected_environ.get(_OAUTH_CLIENT_ID_ENV),
                transport=oauth_transport,
                now=clock,
            )
        except CredentialError as exc:
            category = _credential_cli_category(exc.category)
            credential_requests = 1 if exc.refresh_attempted or exc.revoke_attempted else 0
            _collection_diagnostic(
                selected_stderr,
                operation=args.command,
                # No X content request has occurred; credential attempts are
                # added once by the shared collection diagnostic below.
                error=XApiError(category),
                page_size=args.max_results if min_results <= args.max_results <= 100 else None,
                credential_source=None,
                refresh_attempted=exc.refresh_attempted,
                credential_requests_attempted=credential_requests,
            )
            return _exit_code_for_category(category)

        lookup = {"bookmarks": lookup_bookmarks, "likes": lookup_likes, "posts": lookup_posts}[args.command]
        credential_requests = 1 if resolution.refresh_attempted else 0
        try:
            lookup_kwargs = {}
            if args.command == 'bookmarks' and args.bookmark_action == 'save':
                lookup_kwargs['include_author'] = True
            if enrichment_snapshot is not None:
                lookup_kwargs['include_context'] = True
            result = lookup(
                user_access_token=resolution.access_token,
                max_results=args.max_results,
                page_token=args.page_token,
                transport=transport,
                **lookup_kwargs,
            )
        except XApiError as exc:
            _collection_diagnostic(
                selected_stderr,
                operation=args.command,
                error=exc,
                page_size=args.max_results if min_results <= args.max_results <= 100 else None,
                credential_source=resolution.source,
                refresh_attempted=resolution.refresh_attempted,
                credential_requests_attempted=credential_requests,
            )
            return _exit_code_for_category(exc.category)
        storage = None
        if bookmark_snapshot is not None:
            try:
                counts = save_bookmarks(
                    bookmark_snapshot, result.envelope,
                    author_ids=getattr(result, 'author_ids', None),
                )
                if enrichment_snapshot is not None:
                    detail = result.envelope.to_dict()
                    save_enrichment(enrichment_snapshot, result.enrichment,
                                    subject_id=detail['subject']['id'], observed_at=detail['retrieved_at'])
                storage = {'persistence_attempted': True, 'persistence_succeeded': True, **counts}
            except (BookmarkStoreError, EnrichmentError) as exc:
                _collection_diagnostic(
                    selected_stderr, operation=args.command, result=result,
                    error=XApiError(exc.category, requests_attempted=result.requests_attempted),
                    page_size=result.requested_page_size, credential_source=resolution.source,
                    refresh_attempted=resolution.refresh_attempted,
                    credential_requests_attempted=credential_requests,
                    storage={'persistence_attempted': True, 'persistence_succeeded': False,
                             'persistence_may_have_occurred': exc.may_have_occurred or isinstance(exc, EnrichmentError)},
                )
                return _exit_code_for_category(exc.category)
        selected_stdout.write(result.envelope.to_json() + "\n")
        _collection_diagnostic(
            selected_stderr,
            operation=args.command,
            result=result,
            page_size=result.requested_page_size,
            credential_source=resolution.source,
            refresh_attempted=resolution.refresh_attempted,
            credential_requests_attempted=credential_requests,
            storage=storage,
        )
        return 0

    if args.command != "read":
        _write_error(
            selected_stderr,
            category="invalid_input",
            requests_attempted=0,
        )
        return 2

    try:
        post_id = extract_post_id(args.status_url)
    except InvalidStatusUrl:
        _write_error(
            selected_stderr,
            category="invalid_input",
            requests_attempted=0,
        )
        return 2

    bearer_token = selected_environ.get(_BEARER_ENV)
    try:
        result = lookup_post_with_diagnostics(
            post_id,
            bearer_token=bearer_token,
            transport=transport,
        )
    except XApiError as exc:
        _write_error(
            selected_stderr,
            category=exc.category,
            requests_attempted=exc.requests_attempted,
            rate_limit=exc.rate_limit,
        )
        return _exit_code_for_category(exc.category)

    selected_stdout.write(result.envelope.to_json())
    selected_stdout.write("\n")
    _write_json_line(
        selected_stderr,
        {
            "diagnostic": "usage",
            "operation": "read",
            "provider_requests_attempted": result.requests_attempted,
            "returned_item_count": len(result.envelope.items),
            "continuation_returned": result.envelope.page.next_token is not None,
            "rate_limit": _rate_limit_dict(result.rate_limit),
        },
    )
    return 0


def _collection_diagnostic(
    stream,
    *,
    operation,
    result=None,
    error=None,
    page_size=None,
    credential_source=None,
    refresh_attempted=False,
    credential_requests_attempted=0,
    storage=None,
):
    """Per-endpoint rates are distinct budgets, never added together."""
    subject_rate = RateLimitMetadata()
    collection_rate = RateLimitMetadata()
    if result is not None:
        subject_rate, collection_rate = result.subject_rate_limit, result.rate_limit
    elif error is not None:
        if hasattr(error, "subject_rate_limit"):
            subject_rate, collection_rate = error.subject_rate_limit, error.rate_limit
        else:
            subject_rate = error.rate_limit
    base_requests = error.requests_attempted if error is not None else result.requests_attempted
    value = {
        "diagnostic": "error" if error is not None else "usage",
        "operation": operation,
        "provider_requests_attempted": base_requests + credential_requests_attempted,
        "credential_provider_requests_attempted": credential_requests_attempted,
        "credential_source": credential_source,
        "credential_refresh_attempted": bool(refresh_attempted),
        "returned_item_count": 0 if error is not None else len(result.envelope.items),
        "requested_page_size": page_size,
        "continuation_returned": False if error is not None else result.envelope.page.next_token is not None,
        "rate_limits": {"subject": _rate_limit_dict(subject_rate), operation: _rate_limit_dict(collection_rate)},
    }
    if error is not None:
        value["error_category"] = error.category
    if storage is not None:
        value.update(storage)
    _write_json_line(stream, value)
