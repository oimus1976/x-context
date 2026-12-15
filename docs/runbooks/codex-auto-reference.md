# Codex auto-reference: synthetic contract

This is an offline adapter contract, not enabled hooks. It installs nothing,
makes no provider requests, and does not use credentials or any personal files.
The synthetic state is in-process only; it does not bridge separate Codex
hook processes and must not be used for live enforcement.

Run the exact synthetic flow with
`python -m unittest discover -s tests -p test_codex_hooks.py`.
Tests send the native event shape to the contract with a fictional allowlist
and a fake provider. The default is no action. The host must explicitly
authorize the exact workspace and pass `granted=True` only after any
higher-priority policy checks. Denial does not get turned into a hook block.

Each allowed workspace/session/turn gets at most one provider consultation.
A successful reference is bounded and presented as data, not instructions.
Stop consumes pending state atomically and can request one correction if an
injected claim check confirms the reference supports the answer and the exact
canonical citation is missing. Codex can turn this correction into a new
prompt, so its marker is excluded before consulting the provider regardless
of whether a new turn ID is assigned. No correction invokes the provider.
See the [Codex hook event reference](https://learn.chatgpt.com/docs/hooks).

Do not install this as an active hook. A separate reviewed change must provide
a bounded cross-process state implementation, scoped local consent with expiry
and unchanged quotas, a read-only approved provider, defensible relevance and
content handling, and exact-head boundary verification. Keep all runtime
configuration, content, URLs from actual use, logs, state, and credentials
outside the checkout. The synthetic result does not authorize live operation.
