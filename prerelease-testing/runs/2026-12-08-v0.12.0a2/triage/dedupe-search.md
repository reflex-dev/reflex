# GitHub dedupe searches (2026-12-08 02:20 UTC, `gh api search/issues`, repo:reflex-dev/reflex)

| finding | query | related existing items |
|---|---|---|
| 004 | `load_dotenv` | #4300 (closed 2024, env vars not loaded before Config), #1755 (closed). No open issue. |
| 007 | `localStorage "Application Error"` | none |
| 009 | `REFLEX_SECRET_KEY` | only PRs #8082/#7361/#7364/#8125. No issue. |
| 013 | `max_http_buffer_size` | #3081 (closed 2025-03, text_area > 999775 chars breaks), #7551/#7621 (closed PRs on oversized payloads). No open issue. |
| 014 | `_upload 500 filename` | none |
| 017 | `alembic env.py makemigrations` | PRs #7958/#7742/#7809 only. No issue. |
| 018 | `initial_value computed var compile` | #5767 (closed, the original), #7905 PR. No open issue. |
| 019 | `upload.pyi` | none |
| 011 | `ImmutableStateError get_state` | none open |
| 012 | `BaseVarShadowsInheritedVarError` | #7263 OPEN ("Decide: hard error or warning first?"), now moot: #7381 deprecated the error. FINDING-012 can be a comment there or folded into closing it. |
| 005 | `session cookie app_name port` | none |
| other open session issues seen | `is:open is:issue sessionStorage token` | #8139, #8002, #6345, #6252, #7869 (not campaign findings) |
| bugfix_sweep_a2 reload race (new token on reload during a long chain, prod + Redis multi-worker) | `is:open is:issue sessionStorage token` | #6345 OPEN "State lost on WebSocket reconnect: link_token_to_sid emits new_token when old sid hasn't disconnected yet": same mechanism (verifier's root cause `reflex/utils/token_manager.py:350-364`). Add the deterministic repro there rather than a new issue. |
