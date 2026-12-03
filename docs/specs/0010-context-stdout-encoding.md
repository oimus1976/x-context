# SPEC-0010: `context` real-stdout encoding on Windows (Issue #83)

Status: Draft implementation, synthetic evidence only.
Base: `main` `048c144aca93ce22472d8c96491b557998bd82f3` (PR #82 merged).
Requirement and AC source: Issue #83.
Risk facets/level: `PRIVATE_DATA` (the view is private saved text),
`PLATFORM_DEPENDENT` (Windows console code page and shell behavior); the
project default `HIGH_IMPACT` is kept.

## Problem

On a Japanese Windows installation a piped or redirected stdout uses the
locale encoding (cp932). The `context` header contains U+2014, so every
`context` view (plain, combined, `--post-id`, `--full-page-text`) raised
`UnicodeEncodeError` with a traceback and exit 1, regardless of the saved data.
With a UTF-8 workaround the text layer still translated LF to CRLF. Windows
PowerShell 5.1 additionally re-decodes native-command output in its own
pipeline with `[Console]::OutputEncoding`, which garbles UTF-8 irreversibly
under cp932. Existing tests injected `StringIO`, so the real stdout path was
untested.

## Contract

1. When `cli.main` is called without an injected `stdout` (the process
   stdout), a successful `context` view is encoded as UTF-8 without BOM and
   written with LF line endings to the binary layer of `sys.stdout`, bypassing
   the text layer's encoding and newline translation. The bytes equal the
   rendered view encoded as UTF-8.
2. An explicitly injected `stdout` is written as before; its encoding and
   newline settings are not changed. A text-only `sys.stdout` replacement
   without a binary layer (for example `contextlib.redirect_stdout`) also keeps
   the previous text write.
3. The renderers, store formats, store contents and the output contracts of
   other commands (`read`, `bookmarks`, `likes`, `posts`, `page`, `image`,
   `thread`, `auth`) are unchanged. No `--output-file` option is added.
4. Detectable output failures — no stdout, an unencodable view, a text-layer
   flush, binary write or flush failure — end with exit 2 and, if stderr
   is writable, the existing stderr JSON diagnostic:
   `{"diagnostic":"error","operation":"context","error_category":"output_error","provider_requests_attempted":0}`.
   No saved data and no exception text is included.
5. After a process-output failure, the failed stdout descriptor is pointed
   at the null device (best effort). The stderr diagnostic is written and
   flushed. If that fails, the failed process stderr descriptor is also pointed
   at the null device. Sharing a closed pipe therefore keeps exit 2 without a
   traceback or an exit-time "Exception ignored" message.
6. Bytes already written before a failure cannot be withdrawn. Partial output
   of a failed run is never a valid result.
7. No store write, credential access, network request or X API request.

## Operator procedure (Windows PowerShell 5.1)

Save a view with a direct redirection run by `cmd`, so PowerShell does not
re-decode the bytes:

```powershell
cmd.exe /d /c --% python -m x_context context --include-saved-details --post-id POST_ID --full-page-text > "%USERPROFILE%\x-context-context.md"
```

Replace `POST_ID` with the numeric Post ID. The stop-parsing token `--%` passes the redirection to cmd.
Quote the destination so it also works when the user profile path contains spaces.

A PowerShell pipeline (`| Out-File`) or `>` still depends on
`[Console]::OutputEncoding` and is not the standard procedure.

## Acceptance criteria and evidence map

| AC | Requirement | Evidence |
|---|---|---|
| AC-1 | cp932 subprocess, pipe and file redirect exit 0 | `test_AC1_AC4_pipe_and_file_succeed_for_all_four_paths` (`PYTHONIOENCODING=cp932`) |
| AC-2 | UTF-8, no BOM, LF only; bytes equal the rendered view in UTF-8 | same test; `test_AC2_AC3_utf8_without_bom_lf_only_and_characters_kept`; `test_AC2_real_stdout_bytes_bypass_text_layer_encoding_and_newline` |
| AC-3 | Japanese, box drawing, emoji, em dash, tab, cp932-specific characters kept | `test_AC2_AC3_utf8_without_bom_lf_only_and_characters_kept` |
| AC-4 | plain, combined, `--post-id`, `--full-page-text` | `test_AC1_AC4_pipe_and_file_succeed_for_all_four_paths` |
| AC-5 | injected stdout, rendered content and other commands unchanged | `test_AC5_injected_stdout_keeps_its_own_encoding_and_newline`, `test_AC5_text_only_stdout_replacement_keeps_text_write`, `test_AC5_read_command_real_stdout_contract_unchanged`; existing suite |
| AC-6 | synthetic output failures: diagnostic, exit code, flush, no exit-time re-raise | `test_AC6_output_failures_use_fixed_diagnostic_and_exit_2`, `test_AC6_unencodable_view_writes_no_bytes`, `test_AC6_closed_pipe_is_diagnosed_without_exit_time_reraise`, `test_AC6_unwritable_stdout_is_diagnosed_without_exit_time_reraise`, `test_AC6_shared_closed_pipe_preserves_exit_2`, `test_AC6_stderr_write_or_flush_failure_preserves_exit_2` |
| AC-7 | store changes, credential access, network and X API all 0 | `test_AC7_no_store_change_credentials_network_or_x_api`, `test_AC7_in_process_paths_make_no_network_attempt` |
| AC-8 | Windows subprocess and PowerShell 5.1: direct console display and the documented procedure, synthetic data | manual owner-device console record in the PR; Windows-only `test_AC8_powershell_51_documented_save_with_spaces_in_userprofile` compares the saved bytes against the rendered UTF-8/LF view |
