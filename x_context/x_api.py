"""Official X API provider boundaries for read and authenticated subject resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.parse import urlencode

from .canonical import CanonicalEnvelope, CanonicalPost, Page, make_read_envelope
from .bookmark_enrichment import capture as capture_bookmark_metadata
from .bookmark_store import _timestamp

OFFICIAL_X_API_ORIGIN = "https://api.x.com"
_SINGLE_POST_PATH = "/2/tweets/{post_id}"
_SEARCH_ALL_PATH = "/2/tweets/search/all"
_SEARCH_RECENT_PATH = "/2/tweets/search/recent"
_AUTHENTICATED_USER_PATH = "/2/users/me"
_POST_DETAIL_FIELDS = "conversation_id,created_at,entities,note_post"
# OpenAPI v2.175 names the long-form field `note_post`; the data dictionary still says
# `note_tweet`. Only `note_post` is requested; either response key is accepted.
_NOTE_RESPONSE_KEYS = ("note_post", "note_tweet")
_POST_DETAIL_EXPANSIONS = "author_id,referenced_posts"
_POST_URL_KEYS = ("url", "expanded_url", "unwound_url", "display_url", "title", "description")
_REFERENCE_TYPES = frozenset(("retweeted", "quoted", "replied_to"))
_MAX_POST_TEXT_BYTES = 32768
# Long-form Posts allow up to 25,000 characters (<= 4 UTF-8 bytes each).
_MAX_NOTE_TEXT_BYTES = 102400
TEXT_SOURCES = ("note_post", "post_text", "post_text_note_invalid")
_MAX_SEARCH_QUERY_CHARS = 1024
_MAX_RECENT_SEARCH_QUERY_CHARS = 512


@dataclass(frozen=True, slots=True)
class HttpRequest:
    """Small transport-neutral request contract used by the provider."""

    method: str
    url: str = field(repr=False)
    headers: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Small transport-neutral response contract used by the provider."""

    status: int
    headers: Mapping[str, str] = field(repr=False)
    body: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class RateLimitMetadata:
    """Allow-listed, non-secret X rate-limit metadata."""

    limit: int | None = None
    remaining: int | None = None
    reset: int | None = None


@dataclass(frozen=True, slots=True)
class PostLookupResult:
    """Canonical success plus non-canonical safe diagnostics for FR-006."""

    envelope: CanonicalEnvelope
    rate_limit: RateLimitMetadata
    requests_attempted: int


@dataclass(frozen=True, slots=True)
class AuthenticatedSubject:
    """Minimum authenticated X identity needed to bind collection reads."""

    id: str
    username: str | None = None

    def __post_init__(self) -> None:
        if not _is_ascii_numeric_user_id(self.id):
            raise ValueError("subject id must be a non-empty ASCII numeric string")
        if self.username is not None and (
            not isinstance(self.username, str) or not self.username
        ):
            raise ValueError("subject username must be null or a non-empty string")


@dataclass(frozen=True, slots=True)
class SubjectResolutionResult:
    """Authenticated subject plus non-canonical safe diagnostics."""

    subject: AuthenticatedSubject
    rate_limit: RateLimitMetadata
    requests_attempted: int


class XApiError(RuntimeError):
    """Stable provider failure without raw response or credential data."""

    def __init__(
        self,
        category: str,
        *,
        status_code: int | None = None,
        rate_limit: RateLimitMetadata | None = None,
        requests_attempted: int = 0,
    ) -> None:
        super().__init__(category)
        self.category = category
        self.status_code = status_code
        self.rate_limit = RateLimitMetadata() if rate_limit is None else rate_limit
        self.requests_attempted = requests_attempted


Transport = Callable[[HttpRequest], HttpResponse]


def _is_provider_compatible_post_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 19
        and value.isascii()
        and value.isdigit()
    )


def _is_ascii_numeric_user_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and value.isascii()
        and value.isdigit()
    )


def _is_safe_bearer_token(value: object) -> bool:
    return isinstance(value, str) and bool(value) and "\r" not in value and "\n" not in value


def _header(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if isinstance(key, str) and key.lower() == target and isinstance(value, str):
            return value
    return None


def _safe_int_header(headers: Mapping[str, str], name: str) -> int | None:
    value = _header(headers, name)
    if value is None or not value.isascii() or not value.isdigit():
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _rate_limit_metadata(headers: Mapping[str, str]) -> RateLimitMetadata:
    return RateLimitMetadata(
        limit=_safe_int_header(headers, "x-rate-limit-limit"),
        remaining=_safe_int_header(headers, "x-rate-limit-remaining"),
        reset=_safe_int_header(headers, "x-rate-limit-reset"),
    )


def _json_object(body: bytes) -> dict[str, object] | None:
    try:
        decoded = body.decode("utf-8")
        value = json.loads(decoded)
    except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _problem_slug(payload: dict[str, object] | None) -> str | None:
    if payload is None:
        return None
    problem_type = payload.get("type")
    if not isinstance(problem_type, str) or not problem_type:
        return None
    return problem_type.rstrip("/").rsplit("/", 1)[-1].lower()


def _provider_failure_category(response: HttpResponse, *, allow_resource_unavailable: bool) -> str:
    payload = _json_object(response.body)
    slug = _problem_slug(payload)

    if response.status == 401:
        return "authentication_failed"
    if response.status == 403:
        return "authorization_failed"
    if allow_resource_unavailable and response.status == 404:
        return "resource_unavailable"
    if response.status == 429 and slug == "rate-limit-exceeded":
        return "rate_limited"
    if slug == "usage-capped":
        return "usage_blocked"
    return "provider_error"


def _raise_for_provider_failure(response: HttpResponse) -> None:
    raise XApiError(
        _provider_failure_category(response, allow_resource_unavailable=True),
        status_code=response.status,
        rate_limit=_rate_limit_metadata(response.headers),
        requests_attempted=1,
    )


def _raise_for_authenticated_user_failure(response: HttpResponse) -> None:
    raise XApiError(
        _provider_failure_category(response, allow_resource_unavailable=False),
        status_code=response.status,
        rate_limit=_rate_limit_metadata(response.headers),
        requests_attempted=1,
    )


def _urllib_transport(request: HttpRequest) -> HttpResponse:
    urllib_request = Request(
        request.url,
        method=request.method,
        headers=dict(request.headers),
    )
    try:
        with urlopen(urllib_request, timeout=30) as provider_response:
            return HttpResponse(
                status=provider_response.getcode(),
                headers=dict(provider_response.headers.items()),
                body=provider_response.read(),
            )
    except HTTPError as exc:
        return HttpResponse(
            status=exc.code,
            headers={} if exc.headers is None else dict(exc.headers.items()),
            body=exc.read(),
        )
    except URLError:
        raise OSError("X API transport failed") from None


def lookup_post_with_diagnostics(
    post_id: str,
    *,
    bearer_token: str | None,
    transport: Transport | None = None,
) -> PostLookupResult:
    """Fetch one Post and retain only allow-listed success diagnostics."""

    if not _is_provider_compatible_post_id(post_id):
        raise XApiError("invalid_input")
    if not _is_safe_bearer_token(bearer_token):
        raise XApiError("configuration_error")

    request = HttpRequest(
        method="GET",
        url=f"{OFFICIAL_X_API_ORIGIN}{_SINGLE_POST_PATH.format(post_id=post_id)}",
        headers={
            "Authorization": f"Bearer {bearer_token}",
            "Accept": "application/json",
        },
    )

    selected_transport = _urllib_transport if transport is None else transport
    try:
        provider_response = selected_transport(request)
    except Exception:
        raise XApiError("provider_error", requests_attempted=1) from None

    if not isinstance(provider_response, HttpResponse):
        raise XApiError("provider_error", requests_attempted=1)
    if provider_response.status != 200:
        _raise_for_provider_failure(provider_response)

    payload = _json_object(provider_response.body)
    if payload is None:
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    data = payload.get("data")
    if not isinstance(data, dict):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    provider_id = data.get("id")
    text = data.get("text")
    if not isinstance(provider_id, str) or not _is_provider_compatible_post_id(provider_id):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )
    if provider_id != post_id:
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )
    if not isinstance(text, str):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    envelope = make_read_envelope([CanonicalPost(id=provider_id, text=text)])
    return PostLookupResult(
        envelope=envelope,
        rate_limit=_rate_limit_metadata(provider_response.headers),
        requests_attempted=1,
    )


def lookup_post(
    post_id: str,
    *,
    bearer_token: str | None,
    transport: Transport | None = None,
) -> CanonicalEnvelope:
    """Fetch one Post through the official X API and normalize id/text only."""

    return lookup_post_with_diagnostics(
        post_id,
        bearer_token=bearer_token,
        transport=transport,
    ).envelope


def resolve_authenticated_subject(
    *,
    user_access_token: str | None,
    transport: Transport | None = None,
) -> SubjectResolutionResult:
    """Resolve the current user through the official authenticated-user endpoint."""

    if not _is_safe_bearer_token(user_access_token):
        raise XApiError("configuration_error")

    request = HttpRequest(
        method="GET",
        url=f"{OFFICIAL_X_API_ORIGIN}{_AUTHENTICATED_USER_PATH}",
        headers={
            "Authorization": f"Bearer {user_access_token}",
            "Accept": "application/json",
        },
    )

    selected_transport = _urllib_transport if transport is None else transport
    try:
        provider_response = selected_transport(request)
    except Exception:
        raise XApiError("provider_error", requests_attempted=1) from None

    if not isinstance(provider_response, HttpResponse):
        raise XApiError("provider_error", requests_attempted=1)
    if provider_response.status != 200:
        _raise_for_authenticated_user_failure(provider_response)

    payload = _json_object(provider_response.body)
    if payload is None:
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    errors = payload.get("errors")
    if errors not in (None, []):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    data = payload.get("data")
    if not isinstance(data, dict):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    subject_id = data.get("id")
    username = data.get("username")
    if not _is_ascii_numeric_user_id(subject_id):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )
    if username is not None and (not isinstance(username, str) or not username):
        raise XApiError(
            "provider_error",
            status_code=provider_response.status,
            requests_attempted=1,
        )

    return SubjectResolutionResult(
        subject=AuthenticatedSubject(id=subject_id, username=username),
        rate_limit=_rate_limit_metadata(provider_response.headers),
        requests_attempted=1,
    )


def bind_collection_subject(subject: AuthenticatedSubject, target_user_id: str) -> str:
    """Fail closed unless a future collection target equals the authenticated subject."""

    if not isinstance(subject, AuthenticatedSubject):
        raise XApiError("invalid_input")
    if not _is_ascii_numeric_user_id(target_user_id):
        raise XApiError("invalid_input")
    if target_user_id != subject.id:
        raise XApiError("subject_mismatch")
    return target_user_id


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _bookmarks_transport(request: HttpRequest) -> HttpResponse:
    """No redirects/retries: each call is one attempt at the authorized endpoint."""
    req = Request(request.url, method=request.method, headers=dict(request.headers))
    try:
        with build_opener(_NoRedirect()).open(req, timeout=30) as reply:
            return HttpResponse(reply.getcode(), dict(reply.headers.items()), reply.read())
    except HTTPError as exc:
        return HttpResponse(exc.code, {} if exc.headers is None else dict(exc.headers.items()), exc.read())


@dataclass(frozen=True, slots=True)
class CollectionLookupResult:
    envelope: CanonicalEnvelope = field(repr=False)
    subject_rate_limit: RateLimitMetadata
    rate_limit: RateLimitMetadata
    requests_attempted: int
    requested_page_size: int


@dataclass(frozen=True, slots=True)
class BookmarksLookupResult(CollectionLookupResult):
    """Canonical output plus optional private, non-canonical metadata."""

    enrichment: tuple[dict, ...] = field(default_factory=tuple, repr=False)
    # Parallel to envelope items. None means this call did not ask for authors.
    # A tuple entry is None when X omitted author_id for that Post.
    author_ids: tuple[str | None, ...] | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class LikesLookupResult(CollectionLookupResult):
    """Liked-post canonical output and safe per-endpoint diagnostics."""


@dataclass(frozen=True, slots=True)
class PostsLookupResult(CollectionLookupResult):
    """Own-post canonical output and safe per-endpoint diagnostics."""


def lookup_bookmarks(
    *, user_access_token: str | None, max_results: int = 25,
    page_token: str | None = None, transport: Transport | None = None,
    include_context: bool = False, include_author: bool = False,
) -> BookmarksLookupResult:
    """Resolve the user, bind the target, and fetch exactly one bookmark page."""
    return _lookup_collection("bookmarks", user_access_token=user_access_token,
                              max_results=max_results, page_token=page_token, transport=transport,
                              include_context=include_context, include_author=include_author)


def lookup_likes(
    *, user_access_token: str | None, max_results: int = 25,
    page_token: str | None = None, transport: Transport | None = None,
) -> LikesLookupResult:
    """Resolve the user, bind the target, and fetch exactly one liked-post page."""
    return _lookup_collection("likes", user_access_token=user_access_token,
                              max_results=max_results, page_token=page_token, transport=transport)


def lookup_posts(
    *, user_access_token: str | None, max_results: int = 25,
    page_token: str | None = None, transport: Transport | None = None,
) -> PostsLookupResult:
    """Resolve the user, bind the target, and fetch one own-post page."""
    return _lookup_collection("posts", user_access_token=user_access_token,
                              max_results=max_results, page_token=page_token, transport=transport)


def _lookup_collection(
    operation: str, *, user_access_token: str | None, max_results: int,
    page_token: str | None, transport: Transport | None,
    include_context: bool = False, include_author: bool = False,
) -> BookmarksLookupResult | LikesLookupResult | PostsLookupResult:
    # Closed operation mapping: callers cannot supply an endpoint or target user.
    if operation == "bookmarks":
        collection_path, result_type = "bookmarks", BookmarksLookupResult
    elif operation == "likes":
        collection_path, result_type = "liked_tweets", LikesLookupResult
    elif operation == "posts":
        collection_path, result_type = "tweets", PostsLookupResult
    else:
        raise XApiError("invalid_input")
    min_results = 5 if operation == "posts" else 1
    if type(max_results) is not int or not min_results <= max_results <= 100:
        raise XApiError("invalid_input")
    if type(include_context) is not bool or (include_context and operation != "bookmarks"):
        raise XApiError("invalid_input")
    if type(include_author) is not bool or (include_author and operation != "bookmarks"):
        raise XApiError("invalid_input")
    if page_token is not None and (
        not isinstance(page_token, str) or not page_token or any(ord(c) < 32 or ord(c) == 127 for c in page_token)
    ):
        raise XApiError("invalid_input")
    selected_transport = _bookmarks_transport if transport is None else transport
    subject_rate = RateLimitMetadata()
    subject_attempts = 0

    def subject_transport(request: HttpRequest) -> HttpResponse:
        nonlocal subject_rate, subject_attempts
        subject_attempts += 1
        reply = selected_transport(request)
        if isinstance(reply, HttpResponse):
            subject_rate = _rate_limit_metadata(reply.headers)
        return reply

    try:
        resolution = resolve_authenticated_subject(user_access_token=user_access_token, transport=subject_transport)
    except XApiError as exc:
        exc.rate_limit = subject_rate
        raise
    except Exception:
        raise XApiError("provider_error", rate_limit=subject_rate, requests_attempted=subject_attempts) from None
    try:
        target = bind_collection_subject(resolution.subject, resolution.subject.id)
    except XApiError as exc:
        exc.requests_attempted += resolution.requests_attempted
        exc.subject_rate_limit = resolution.rate_limit
        raise
    query = {"max_results": max_results}
    post_fields: list[str] = []
    if include_context:
        # Exact bookmark endpoint names (not generic tweet.fields syntax).
        # One authenticated bookmark GET; no additional expansion calls.
        post_fields.extend(("entities", "attachments", "card_uri"))
        query["expansions"] = "attachments.media_keys,referenced_posts"
        query["media.fields"] = "media_key,type,url,preview_image_url,alt_text"
    if include_author:
        # Same bookmark GET. author_id is a post field, not a second endpoint.
        post_fields.append("author_id")
    if post_fields:
        query["post.fields"] = ",".join(post_fields)
    if operation == "posts":
        query["exclude"] = "retweets"
    if page_token is not None:
        query["pagination_token"] = page_token
    attempted = resolution.requests_attempted + 1
    rate = RateLimitMetadata()
    try:
        request = HttpRequest("GET", f"{OFFICIAL_X_API_ORIGIN}/2/users/{target}/{collection_path}?{urlencode(query)}",
                              {"Authorization": f"Bearer {user_access_token}", "Accept": "application/json"})
        try:
            reply = selected_transport(request)
        except Exception:
            raise XApiError("provider_error") from None
        if not isinstance(reply, HttpResponse):
            raise XApiError("provider_error")
        rate = _rate_limit_metadata(reply.headers)
        if reply.status != 200:
            raise XApiError(_provider_failure_category(reply, allow_resource_unavailable=False), status_code=reply.status)
        payload = _json_object(reply.body)
        if payload is None or payload.get("errors") not in (None, []):
            raise XApiError("provider_error")
        meta = payload.get("meta", {})
        if not isinstance(meta, dict):
            raise XApiError("provider_error")
        data = payload.get("data", [] if type(meta.get("result_count")) is int and meta["result_count"] == 0 else None)
        if not isinstance(data, list) or len(data) > max_results:
            raise XApiError("provider_error")
        if "result_count" in meta and (type(meta["result_count"]) is not int or meta["result_count"] != len(data)):
            raise XApiError("provider_error")
        next_token = meta.get("next_token")
        if next_token is not None and (
            not isinstance(next_token, str) or not next_token
            or any(ord(c) < 32 or ord(c) == 127 for c in next_token)
        ):
            raise XApiError("provider_error")
        items = []
        enrichments = []
        author_ids: list[str | None] = []
        includes = payload.get("includes", {}) if include_context else {}
        if not isinstance(includes, dict):
            raise XApiError("provider_error")
        for post in data:
            if not isinstance(post, dict) or not _is_provider_compatible_post_id(post.get("id")) or not isinstance(post.get("text"), str):
                raise XApiError("provider_error")
            items.append(CanonicalPost(post["id"], post["text"]))
            if include_author:
                author_id = post.get("author_id")
                if author_id is not None and not _is_ascii_numeric_user_id(author_id):
                    raise XApiError("provider_error")
                author_ids.append(author_id if isinstance(author_id, str) else None)
            if include_context:
                enrichments.append(capture_bookmark_metadata(post, includes))
        envelope = CanonicalEnvelope(operation, datetime.now(timezone.utc), resolution.subject,
                                     tuple(items), Page(next_token, next_token is None))
    except Exception as exc:
        # Reconstruct only safe fields, suppressing arbitrary transport/decoder text.
        failure = XApiError(exc.category if isinstance(exc, XApiError) else "provider_error",
                            status_code=exc.status_code if isinstance(exc, XApiError) else None,
                            rate_limit=rate, requests_attempted=attempted)
        failure.subject_rate_limit = resolution.rate_limit
        raise failure from None
    if include_context or include_author:
        return BookmarksLookupResult(
            envelope, resolution.rate_limit, rate, attempted, max_results,
            enrichment=tuple(enrichments),
            author_ids=tuple(author_ids) if include_author else None,
        )
    return result_type(envelope, resolution.rate_limit, rate, attempted, max_results)


@dataclass(frozen=True, slots=True)
class PostDetailResult:
    """Single detailed Post lookup plus non-canonical safe diagnostics."""

    post: dict = field(repr=False)
    included_posts: tuple[dict, ...] = field(repr=False)
    included_users: Mapping[str, str] = field(repr=False)
    rate_limit: RateLimitMetadata
    requests_attempted: int


@dataclass(frozen=True, slots=True)
class PostSearchResult:
    """One page of Full-Archive or Recent Search plus non-canonical safe diagnostics."""

    posts: tuple[dict, ...] = field(repr=False)
    included_posts: tuple[dict, ...] = field(repr=False)
    included_users: Mapping[str, str] = field(repr=False)
    truncated: bool
    rate_limit: RateLimitMetadata
    requests_attempted: int
    # Continuation for a caller that has its own page budget. Stage-2 search
    # does not read this; ``truncated`` stays the one-page signal.
    next_token: str | None = None


def _has_control_chars(value: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in value)


def _parse_post_urls(entities: object) -> list[dict]:
    if entities is None:
        return []
    if not isinstance(entities, dict):
        raise XApiError("provider_error")
    raw_urls = entities.get("urls")
    if raw_urls is None:
        return []
    if not isinstance(raw_urls, list) or len(raw_urls) > 50:
        raise XApiError("provider_error")
    urls: list[dict] = []
    for entry in raw_urls:
        if not isinstance(entry, dict):
            raise XApiError("provider_error")
        item: dict[str, str] = {}
        for key in _POST_URL_KEYS:
            if key in entry and entry[key] is not None:
                val = entry[key]
                if not isinstance(val, str) or len(val.encode("utf-8")) > 4096:
                    raise XApiError("provider_error")
                item[key] = val
        urls.append(item)
    return urls


def _parse_post_references(post: dict) -> list[dict]:
    ref_field = "referenced_posts" if "referenced_posts" in post else "referenced_tweets"
    if ref_field not in post or post[ref_field] is None:
        return []
    raw_refs = post[ref_field]
    if not isinstance(raw_refs, list) or len(raw_refs) > 20:
        raise XApiError("provider_error")
    refs: list[dict] = []
    seen_ids: set[str] = set()
    for item in raw_refs:
        if not isinstance(item, dict) or not _is_provider_compatible_post_id(item.get("id")):
            raise XApiError("provider_error")
        ref_id = item["id"]
        if ref_id in seen_ids:
            raise XApiError("provider_error")
        seen_ids.add(ref_id)
        entry: dict[str, str] = {"id": ref_id}
        if "type" in item and item["type"] is not None:
            if item["type"] not in _REFERENCE_TYPES:
                raise XApiError("provider_error")
            entry["type"] = item["type"]
        refs.append(entry)
    return refs


def _parse_detail_post(obj: object) -> dict:
    if not isinstance(obj, dict):
        raise XApiError("provider_error")
    post_id = obj.get("id")
    text = obj.get("text")
    if not _is_provider_compatible_post_id(post_id):
        raise XApiError("provider_error")
    if not isinstance(text, str) or len(text.encode("utf-8")) > _MAX_POST_TEXT_BYTES:
        raise XApiError("provider_error")
    author_id = obj.get("author_id")
    if author_id is not None and not _is_ascii_numeric_user_id(author_id):
        raise XApiError("provider_error")
    conversation_id = obj.get("conversation_id")
    if conversation_id is not None and not _is_provider_compatible_post_id(conversation_id):
        raise XApiError("provider_error")
    created_at = obj.get("created_at")
    if created_at is not None and not _timestamp(created_at):
        raise XApiError("provider_error")
    reply_user = obj.get("in_reply_to_user_id")
    if reply_user is not None and not _is_ascii_numeric_user_id(reply_user):
        raise XApiError("provider_error")
    urls = _parse_post_urls(obj.get("entities"))
    text_source = "post_text"
    note = _parse_note(obj)
    if note is _INVALID_NOTE:
        text_source = "post_text_note_invalid"
    elif note is not None:
        note_text, note_urls = note
        text = note_text
        text_source = "note_post"
        urls = _merge_urls(urls, note_urls)
    parsed = {
        "id": post_id,
        "text": text,
        "text_source": text_source,
        "author_id": author_id,
        "conversation_id": conversation_id,
        "created_at": created_at,
        "referenced_posts": _parse_post_references(obj),
        "urls": urls,
    }
    # Absent on stage-2 responses. Adding the key only when X sent it keeps
    # saved v1 records, which copy a fixed field set, unchanged.
    if reply_user is not None:
        parsed["in_reply_to_user_id"] = reply_user
    return parsed


_INVALID_NOTE = object()


def _parse_note(obj: dict) -> object:
    """Return (text, urls) for a usable long-form note, None if absent, or _INVALID_NOTE.

    A malformed optional note never replaces the always-present ``text``; the
    fallback is recorded as ``post_text_note_invalid`` instead of failing the Post.
    """
    present = [key for key in _NOTE_RESPONSE_KEYS if key in obj and obj[key] is not None]
    if not present:
        return None
    if len(present) > 1:
        return _INVALID_NOTE
    note = obj[present[0]]
    if not isinstance(note, dict):
        return _INVALID_NOTE
    note_text = note.get("text")
    if (not isinstance(note_text, str) or not note_text.strip()
            or len(note_text.encode("utf-8")) > _MAX_NOTE_TEXT_BYTES):
        return _INVALID_NOTE
    try:
        note_urls = _parse_post_urls(note.get("entities"))
    except XApiError:
        return _INVALID_NOTE
    return note_text, note_urls


def _merge_urls(base: list[dict], extra: list[dict]) -> list[dict]:
    """Keep normal-entity URLs (richer fields) and append note-only URLs once."""
    merged = list(base)
    seen = {(entry.get("url"), entry.get("expanded_url")) for entry in base}
    for entry in extra:
        key = (entry.get("url"), entry.get("expanded_url"))
        if key in seen or len(merged) >= 50:
            continue
        seen.add(key)
        merged.append(entry)
    return merged


def _parse_included_users(includes: dict) -> dict[str, str]:
    raw_users = includes.get("users", [])
    if raw_users is None:
        return {}
    if not isinstance(raw_users, list) or len(raw_users) > 500:
        raise XApiError("provider_error")
    users: dict[str, str] = {}
    for user in raw_users:
        if not isinstance(user, dict):
            raise XApiError("provider_error")
        uid = user.get("id")
        username = user.get("username")
        if not _is_ascii_numeric_user_id(uid):
            raise XApiError("provider_error")
        if not isinstance(username, str) or not username or len(username) > 50 or _has_control_chars(username):
            raise XApiError("provider_error")
        if uid in users:
            raise XApiError("provider_error")
        users[uid] = username
    return users


def _parse_included_posts(includes: dict) -> tuple[dict, ...]:
    if "posts" in includes and includes["posts"] is not None:
        raw_posts = includes["posts"]
    elif "tweets" in includes and includes["tweets"] is not None:
        raw_posts = includes["tweets"]
    else:
        return ()
    if not isinstance(raw_posts, list) or len(raw_posts) > 500:
        raise XApiError("provider_error")
    posts: list[dict] = []
    seen_ids: set[str] = set()
    for obj in raw_posts:
        parsed = _parse_detail_post(obj)
        if parsed["id"] in seen_ids:
            raise XApiError("provider_error")
        seen_ids.add(parsed["id"])
        posts.append(parsed)
    return tuple(posts)


def _parse_includes(payload: dict) -> tuple[tuple[dict, ...], dict[str, str]]:
    includes = payload.get("includes", {})
    if includes is None:
        includes = {}
    if not isinstance(includes, dict):
        raise XApiError("provider_error")
    return _parse_included_posts(includes), _parse_included_users(includes)


def lookup_post_detail(
    post_id: str,
    *,
    bearer_token: str | None,
    transport: Transport | None = None,
    post_fields: str | None = None,
) -> PostDetailResult:
    """Fetch one Post with author/conversation/reference metadata for thread collection.

    ``post_fields`` defaults to the stage-2 field set. Callers that pass another
    set must keep it free of control characters; the stage-2 request URL is
    unchanged when the argument is omitted.
    """
    fields = _POST_DETAIL_FIELDS if post_fields is None else post_fields
    if not _is_provider_compatible_post_id(post_id):
        raise XApiError("invalid_input")
    if (not isinstance(fields, str) or not fields or len(fields) > 300
            or _has_control_chars(fields)):
        raise XApiError("invalid_input")
    if not _is_safe_bearer_token(bearer_token):
        raise XApiError("configuration_error")
    query = urlencode({
        "post.fields": fields,
        "expansions": _POST_DETAIL_EXPANSIONS,
        "user.fields": "username",
    })
    request = HttpRequest(
        method="GET",
        url=f"{OFFICIAL_X_API_ORIGIN}{_SINGLE_POST_PATH.format(post_id=post_id)}?{query}",
        headers={
            "Authorization": f"Bearer {bearer_token}",
            "Accept": "application/json",
        },
    )
    selected_transport = _bookmarks_transport if transport is None else transport
    try:
        reply = selected_transport(request)
    except Exception:
        raise XApiError("provider_error", requests_attempted=1) from None
    if not isinstance(reply, HttpResponse):
        raise XApiError("provider_error", requests_attempted=1)
    rate = _rate_limit_metadata(reply.headers)
    if reply.status != 200:
        _raise_for_provider_failure(reply)
    try:
        payload = _json_object(reply.body)
        if payload is None or not isinstance(payload.get("data"), dict):
            raise XApiError("provider_error")
        post = _parse_detail_post(payload["data"])
        if post["id"] != post_id:
            raise XApiError("provider_error")
        included_posts, included_users = _parse_includes(payload)
    except XApiError as exc:
        raise XApiError(exc.category, status_code=reply.status, rate_limit=rate, requests_attempted=1) from None
    return PostDetailResult(
        post=post,
        included_posts=included_posts,
        included_users=included_users,
        rate_limit=rate,
        requests_attempted=1,
    )


def search_all_posts(
    query: str,
    *,
    bearer_token: str | None,
    max_results: int = 20,
    start_time: str | None = None,
    transport: Transport | None = None,
    sort_order: str | None = None,
    pagination_token: str | None = None,
    post_fields: str | None = None,
    user_fields: str | None = None,
) -> PostSearchResult:
    """Run one bounded Full-Archive Search page.

    Optional arguments are omitted from the query when unset, so the stage-2
    request (no sort, no page token, no extra fields) keeps its URL.
    Pagination is not followed here; the caller decides whether another page
    is within its own budget.
    """
    return _search_posts(
        _SEARCH_ALL_PATH,
        query,
        max_query_chars=_MAX_SEARCH_QUERY_CHARS,
        bearer_token=bearer_token,
        max_results=max_results,
        start_time=start_time,
        transport=transport,
        sort_order=sort_order,
        pagination_token=pagination_token,
        post_fields=post_fields,
        user_fields=user_fields,
    )


def search_recent_posts(
    query: str,
    *,
    bearer_token: str | None,
    max_results: int = 20,
    start_time: str | None = None,
    transport: Transport | None = None,
    sort_order: str | None = None,
    pagination_token: str | None = None,
    post_fields: str | None = None,
    user_fields: str | None = None,
) -> PostSearchResult:
    """Run one bounded Recent Search page (about the last 7 days).

    This does not fall back to Full-Archive Search. The recent-search query
    limit is 512 characters.
    """
    return _search_posts(
        _SEARCH_RECENT_PATH,
        query,
        max_query_chars=_MAX_RECENT_SEARCH_QUERY_CHARS,
        bearer_token=bearer_token,
        max_results=max_results,
        start_time=start_time,
        transport=transport,
        sort_order=sort_order,
        pagination_token=pagination_token,
        post_fields=post_fields,
        user_fields=user_fields,
    )


def _search_posts(
    path: str,
    query: str,
    *,
    max_query_chars: int,
    bearer_token: str | None,
    max_results: int,
    start_time: str | None,
    transport: Transport | None,
    sort_order: str | None,
    pagination_token: str | None,
    post_fields: str | None,
    user_fields: str | None,
) -> PostSearchResult:
    fields = _POST_DETAIL_FIELDS if post_fields is None else post_fields
    if (not isinstance(query, str) or not query.strip()
            or len(query) > max_query_chars or _has_control_chars(query)):
        raise XApiError("invalid_input")
    if type(max_results) is not int or not 10 <= max_results <= 100:
        raise XApiError("invalid_input")
    if start_time is not None and not _timestamp(start_time):
        raise XApiError("invalid_input")
    if sort_order is not None and sort_order != "recency":
        raise XApiError("invalid_input")
    if pagination_token is not None and (
        not isinstance(pagination_token, str) or not pagination_token
        or len(pagination_token) > 512 or _has_control_chars(pagination_token)
    ):
        raise XApiError("invalid_input")
    if (not isinstance(fields, str) or not fields or len(fields) > 300
            or _has_control_chars(fields)):
        raise XApiError("invalid_input")
    if user_fields is not None and (
        not isinstance(user_fields, str) or not user_fields or len(user_fields) > 100
        or _has_control_chars(user_fields)
    ):
        raise XApiError("invalid_input")
    if not _is_safe_bearer_token(bearer_token):
        raise XApiError("configuration_error")
    # Insertion order is the stage-2 query order. Extra keys are appended only
    # when the caller set them.
    params: dict[str, object] = {
        "query": query,
        "max_results": max_results,
        "post.fields": fields,
        "expansions": _POST_DETAIL_EXPANSIONS,
    }
    if user_fields is not None:
        params["user.fields"] = user_fields
    if start_time is not None:
        params["start_time"] = start_time
    if sort_order is not None:
        params["sort_order"] = sort_order
    if pagination_token is not None:
        params["next_token"] = pagination_token
    request = HttpRequest(
        method="GET",
        url=f"{OFFICIAL_X_API_ORIGIN}{path}?{urlencode(params)}",
        headers={
            "Authorization": f"Bearer {bearer_token}",
            "Accept": "application/json",
        },
    )
    selected_transport = _bookmarks_transport if transport is None else transport
    try:
        reply = selected_transport(request)
    except Exception:
        raise XApiError("provider_error", requests_attempted=1) from None
    if not isinstance(reply, HttpResponse):
        raise XApiError("provider_error", requests_attempted=1)
    rate = _rate_limit_metadata(reply.headers)
    if reply.status != 200:
        raise XApiError(
            _provider_failure_category(reply, allow_resource_unavailable=False),
            status_code=reply.status,
            rate_limit=rate,
            requests_attempted=1,
        )
    try:
        payload = _json_object(reply.body)
        if payload is None:
            raise XApiError("provider_error")
        meta = payload.get("meta", {})
        if not isinstance(meta, dict):
            raise XApiError("provider_error")
        if "data" in payload and payload["data"] is not None:
            data = payload["data"]
        elif type(meta.get("result_count")) is int and meta["result_count"] == 0:
            data = []
        else:
            raise XApiError("provider_error")
        if not isinstance(data, list) or len(data) > max_results:
            raise XApiError("provider_error")
        if "result_count" in meta and (
            type(meta["result_count"]) is not int or meta["result_count"] != len(data)
        ):
            raise XApiError("provider_error")
        next_token = meta.get("next_token")
        if next_token is not None and (
            not isinstance(next_token, str) or not next_token or _has_control_chars(next_token)
        ):
            raise XApiError("provider_error")
        posts: list[dict] = []
        seen_ids: set[str] = set()
        for obj in data:
            parsed = _parse_detail_post(obj)
            if parsed["id"] in seen_ids:
                raise XApiError("provider_error")
            seen_ids.add(parsed["id"])
            posts.append(parsed)
        included_posts, included_users = _parse_includes(payload)
    except XApiError as exc:
        raise XApiError(exc.category, status_code=reply.status, rate_limit=rate, requests_attempted=1) from None
    return PostSearchResult(
        posts=tuple(posts),
        included_posts=included_posts,
        included_users=included_users,
        truncated=next_token is not None,
        rate_limit=rate,
        requests_attempted=1,
        next_token=next_token if isinstance(next_token, str) else None,
    )
