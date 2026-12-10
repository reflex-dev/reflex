# FINDING-041 fix: PR reflex-dev/reflex#8186 (branch claude/project-thread-pm6b6t, commits 6d9387d, fd5bba1, 92ec76e)

End-to-end check, 2026-12-08: `reflex run --env prod --single-port` (port 8610) of app/ from the reflex checkout,
behind sessions_a3/drivers/tls_proxy3.py with QA_HOST_REWRITE=1 on https://127.0.0.40/ (Host -> 127.0.0.1:8610,
X-Forwarded-Host 127.0.0.40, X-Forwarded-Proto https). drive.js (Playwright, Chromium): count to 3, reload, upload.

| run | build | hops | /_reflex/session | count after reload | upload |
|---|---|---|---|---|---|
| result-main_h1.json | main 663fb76 | 1 | 403, 403 | 0 | 403 |
| result-fix_h1.json | PR 6d9387d | 1 | 200 | 3 | 200 |
| result-fix_h0.json | PR 6d9387d | 0 | websocket 403 (set trusted_proxy_hops warning, unchanged) | 0 | - |

Backend warnings per run: backend_warnings.txt. The commit cherry-picks cleanly onto r/pre-2026.12.04-47424220534
(touched files identical to the branch; session + app unit tests 543 passed there).

## Review round (2026-12-08, commit 92ec76e)
Review on the PR found session fixation through a fetch-set X-Forwarded-Host (wildcard CORS, pass-through proxy),
first-line-only header reads, and a trusted X-Forwarded-Proto: http downgrading an https request. Fixed: the session
exchange counts X-Forwarded-Host only with Sec-Fetch-Site: same-origin, joins repeated lines, keeps https.
result-fix2_h1.json: same proxy setup on 92ec76e, hops 1 -> session 200, count 3 after reload, upload 200.
All three commits cherry-pick cleanly onto the train; session/app/config tests 757 passed there.
