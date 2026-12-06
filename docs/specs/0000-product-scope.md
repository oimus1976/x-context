# SPEC-0000 — x-context Product Scope and Capability Map

- **Status:** Proposed
- **Date recorded:** 2026-09-09
- **Related:** Issue #1, SPEC-0001
- **Scope:** Product direction and capability boundaries; this document does not authorize implementation by itself

## 1. Product intent

x-context's long-term goal is to help AI continuously discover, collect, organize, update, and reuse source-grounded knowledge from SNS and other permitted information sources, including both followed topics and previously unknown useful information. The current implementation is a narrow, inspectable, read-only personal X context reader: it obtains X data through supported interfaces, normalizes it, and makes it usable by local tools and AI-assisted analysis without granting product-level mutation authority.

The product is broader than SPEC-0001. SPEC-0001 is the first implementation slice, not the full target capability set.

## 2. Durable product principles

1. **Read-only by product design.** x-context does not expose X mutation operations as part of the intended product direction.
2. **Official X API is the default authority boundary.** Unofficial scraping, browser-cookie reuse, internal GraphQL, or browser automation are not equivalent substitutes and require an explicit specification/ADR change before any future consideration.
3. **User activity data is private context.** Bookmarks, likes, follows, lists, blocks, mutes, and similar relationship/activity data are treated as sensitive even when referenced posts or accounts are public.
4. **Personal-context reads are subject-explicit.** Capabilities described as the authenticated user's own data must preserve which authenticated subject the data belongs to; broader arbitrary-user targeting is a separate capability decision, not an implementation convenience.
5. **Canonical normalized output precedes integrations.** Consumers such as ChatGPT, other AI tools, Obsidian, Markdown exporters, or agents should depend on x-context's normalized contract rather than provider-specific payloads.
6. **Scope is staged.** A capability appearing in this map is not implementation authorization. Each implementation slice requires its own accepted requirements, acceptance criteria, tests, and work item.
7. **External platform facts remain external facts.** Endpoint availability, scopes, pricing, owned-read treatment, rate limits, and policy constraints must be verified against current X documentation when a capability is promoted into an implementation specification.

## 3. Capability map

### P0 — Initial usable reader

Defined by SPEC-0001.

- Read an arbitrary supported X post URL.
- Read the authenticated user's bookmarks.
- Read the authenticated user's liked posts.
- Normalize results into canonical JSON.
- Expose a stable CLI/error contract.
- Preserve read-only, official-API-only, fail-closed behavior.
- Bind authenticated collection reads to the current authenticated subject rather than accepting arbitrary target users.

**Why Likes are included in P0:** Likes provide a second authenticated-user activity collection with semantics different from bookmarks. Supporting both in the first slice tests whether the canonical model and privacy boundary work across more than one owned/read-only activity endpoint without yet expanding into relationship graphs or synchronization features.

This P0 choice is provisional product prioritization, not a claim that Likes are more important than every P1 capability. The owner may reprioritize before implementation of FR-004 without changing the overall product intent.

### P1 — Broader personal X context

Candidate read-only capabilities identified during discovery:

- authenticated user's own posts;
- mentions of the authenticated user;
- followers;
- following;
- owned lists;
- followed lists;
- list memberships;
- pinned lists;
- blocks;
- mutes.

For each P1 capability, a future implementation specification must verify current official endpoint availability, authorization scopes, pricing/usage semantics, pagination/completeness behavior, subject/target identity semantics, and privacy implications before implementation.

SPEC-0012 is that kind of document for one later bounded list read or user feed. It does not choose the source and does not authorize implementation. Its endpoint, authorization scope, page size, and price are marked to be re-checked.

P1 does **not** imply that all listed capabilities should be synchronized or persisted. One-shot read/return behavior remains the safer default until persistence is separately specified.

### P2 — Knowledge-ingestion outputs

Candidate capabilities after the core read model is stable:

- Markdown export;
- Obsidian-compatible output and metadata;
- optional extraction of links and referenced resources;
- explicit thread/reference/quote expansion where supported by the official provider contract;
- user-controlled local persistence with defined storage, retention, deletion, and export behavior.

P2 must consume the canonical x-context model rather than introduce direct provider calls inside each exporter.

### P3 — AI-assisted context use

Candidate consumers/features after deterministic acquisition and normalization are established:

- summarization;
- classification/tagging;
- thematic retrieval across collected context;
- handing normalized X context to ChatGPT or other AI tooling;
- agent workflows that propose actions based on X context.

AI features do not inherit authority to mutate X. Any agent action outside read/analysis requires a separate product and authority decision rather than implicit scope expansion.

### P4 — Continuous discovery and knowledge renewal (future candidate)

The initial value milestone is a **small, observable loop**: acquire bounded source material, preserve provenance, provide it to an existing AI consumer, identify what was newly learned or remains uncertain, and use that feedback to inform the next discovery. Prefer demonstrating this loop over completing every optional enrichment or publishing feature first.

Future candidates, promoted only through separate accepted requirements and owner gates:

- repeatable, budget-bounded discovery of both known topics and new candidates using officially supported public-data interfaces;
- deduplication, cursors or observation checkpoints, and provenance-aware change detection;
- differentiation of source claims, AI interpretations, and user decisions, including disagreement and supersession without overwriting original evidence;
- feedback from review/use to subsequent discovery, with no presumption that AI-generated claims are verified;
- additional providers (such as Threads or YouTube) only after current access, terms, scope, costs, and privacy boundaries are verified.

Begin with the existing canonical model, local persistence, deterministic collection, and external AI tools. Do not require a bespoke crawler, always-on agent, vector database, cross-provider abstraction, or new publishing layer to demonstrate the first loop. Scheduled invocation can be assessed separately after one bounded batch is useful. No live data access, unattended execution, new platform permission, external sharing, or implementation is authorized by this capability map.

## 4. Explicit non-goals

The following are not part of the intended x-context product direction unless a future product decision explicitly supersedes this document:

- posting, deleting, liking, bookmarking, following, blocking, muting, or other X mutations;
- DM sending or other communication actions;
- silent fallback from the official API to scraping/internal GraphQL/browser-cookie access;
- treating private activity collections as ordinary public telemetry;
- allowing an AI/agent integration to gain broader X authority merely because credentials happen to permit it.

DM **reading** is not part of the current capability map and must not be inferred from the general read-only goal; it would require a separate privacy/necessity decision before even entering a future scope.

## 5. Prioritization rules

When deciding which capability moves from the map into an implementation spec, prefer:

1. measurable progress toward the smallest end-to-end discovery → knowledge → AI reuse loop;
2. low additional authority and privacy risk;
3. ability to reuse the canonical model rather than create endpoint-specific output;
4. observable and bounded API cost;
5. deterministic testing without live private payloads;
6. small vertical slices that can be reviewed independently.

Do not promote a capability merely because the API exposes it.

## 6. Relationship to SPEC-0001

SPEC-0001 is the P0 implementation contract. It intentionally excludes P1-P3 capabilities so that the first implementation remains reviewable and testable.

Therefore:

- an item being out of scope in SPEC-0001 does not mean it has been rejected from the product direction;
- an item appearing in this capability map does not mean it is authorized for implementation;
- material changes to P0 behavior are made in SPEC-0001 before tests/implementation;
- promotion of a P1/P2/P3 capability requires a new or amended implementation specification with traceable acceptance criteria.

## 7. Current evidence and uncertainty

The initial capability candidates reflect the discovery performed for Issue #1. The broader discovery and knowledge-renewal goal was reaffirmed by the owner on 2026-11-17, following the 2026-10-12 autonomous research discussion. The current X reader and Issue #64 remain bounded implementation slices, not a claim that the broader loop is implemented. This document intentionally does not freeze current X API endpoint names, prices, or entitlement rules as durable product facts. Those external facts must be re-verified when each capability is selected for implementation.
