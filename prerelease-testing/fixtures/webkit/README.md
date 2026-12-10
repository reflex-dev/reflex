# webkit: Safari and Firefox session matrix (runs on a Mac)

The harness of the 0.12.0a2-a4 Safari / Firefox passes, as run on 0.12.0a4 (2026-12-08). It drives real Safari
(`safaridriver`) and Firefox (Marionette, a throwaway profile per case) against sessions apps served plain HTTP,
behind Caddy over HTTPS, in same-site and cross-site iframes, and behind a Host-rewriting proxy. Chromium cannot stand in
for it: cookie partitioning and storage policies are the browsers' own (HYD-17, SESS-10, the FINDING-027 cases).

**Not re-run on the 0.12.0 final**: it needs a Mac. The expected results below are the a4 results; nothing in the
session path changed between a4 and the final except #8186's follow-ups, which the Chromium gate in `../sessions/` covers.

Re-verifies (see `../REGISTRY.md`, re-verify row 25): HYD-17, SESS-10, SESS-16 (X cases), FINDING-027 (I1 / I2 stay the
known failures), #8183 / #8185 in both browsers (`feat.py`).

## Files

| file | what |
|---|---|
| `harness/sqa_template.py` | the app module: counter, uploads, ticker, `?auto=2` (load, upload, reload twice), `?watch=2000`, `?bf=1`, a beacon to `beacon_server.py`, and a wrapper on `SessionMiddleware.__call__` that logs which session cookie each `/_reflex/session`, `/_event` and `/_upload` request carried (`HOST` = the `__Host-` cookie, `PLAIN` = `reflex_session_<hash>`) to `QA_LOG` |
| `harness/feat_page.py` | the `/feat` page of the a4 features (#8185 sanitizing, #8183 script urls); appended to the module for `sqa_feat` / `sqa_featdev` |
| `harness/start_app.sh`, `stop_app.sh`, `up.sh` | start one app with its fixed settings / stop by backend port / start Redis 6391, the beacon (9399), the embed server (9400), every app and Caddy |
| `harness/Caddyfile` | `tls internal` sites: `https://localhost` (tls12), `https://127.0.0.1` (tlsna), `https://@MACHOST@` (production-compose shape: static export + `--backend-only`), `https://@LAN@` (Host-rewriting proxy, `header_up Host {upstream_hostport}`), and the outer pages on `:9443` |
| `harness/embed/`, `harness/embed_https/` | outer pages for the plain-HTTP iframes (9400) and the HTTPS iframes (9443) |
| `harness/drv.py`, `wd.py`, `user.js` | browser sessions (safaridriver W3C client, Firefox Marionette + profile prefs) and server-log analysis |
| `harness/matrix.py` | the session matrix: `python3 matrix.py <safari\|firefox> <group,...> [ids]`, groups `http iframe https noapi xfh` (C1-C3 are in `noapi`) |
| `harness/scen.py` | timed scenarios: `renew` (cross-site ticker iframe past a short TTL; start the app with `TTL=40 RI=10`), `restart` (backend down 8 s), `hotreload`, `bfcache` |
| `harness/feat.py` | the #8183 / #8185 checks: `python3 feat.py <safari\|firefox> <dev\|prod>` |
| `harness/toast.py`, `mn.py`, `beacon_server.py` | screenshot of the FINDING-027 toast, helpers, the beacon collector |
| `localize.sh` | copies `harness/` into a scratch dir and fills in `@S@`, `@LAN@`, `@MACHOST@` |

## Setup (on the Mac)

```bash
S=/private/tmp/sqa                                  # any absolute scratch dir
bash localize.sh $S "$(ipconfig getifaddr en0)" "$(scutil --get LocalHostName).local"
uv venv $S/new/.venv --python 3.13 && uv pip install --python $S/new/.venv/bin/python 'reflex==<NEW>' redis
uv venv $S/prev/.venv --python 3.13 && uv pip install --python $S/prev/.venv/bin/python 'reflex==<PREV>' redis
python3 -c 'import secrets; print("qa-" + secrets.token_hex(32))' > $S/secret.txt
# apps: sqa_dev sqa_prod sqa_tls12 sqa_tlsna sqa_cmp sqa_xfh sqa_feat sqa_featdev on new, sqa_old sqa_tls11 on prev
for a in sqa_dev sqa_prod sqa_old sqa_tls12 sqa_tls11 sqa_tlsna sqa_cmp sqa_xfh sqa_feat sqa_featdev; do
  v=new; case $a in sqa_old|sqa_tls11) v=prev;; esac
  mkdir -p $S/apps/$a && (cd $S/apps/$a && $S/$v/.venv/bin/reflex init --template blank --name $a)
  cp $S/sqa_template.py $S/apps/$a/$a/$a.py
  case $a in sqa_feat|sqa_featdev) cat $S/feat_page.py >> $S/apps/$a/$a/$a.py;; esac
done
(cd $S/apps/sqa_cmp && $S/new/.venv/bin/reflex export --frontend-only --no-zip && cp -R .web/build/client static)
```

The apps setup above is reconstructed from the reports and the scripts (`start_app.sh` reads `$S/apps/<app>` and the
two venvs; the Caddyfile serves `$S/apps/sqa_cmp/static`); the a2-a4 runs did the same by hand. Ports: dev 3311/8311,
prod 8312 (Redis, 8 workers), old 8313, tls12 8314, tls11 8315, tlsna 8316, cmp 8317, xfh 8318, feat 8319,
featdev 3320/8320, Redis 6391, beacon 9399, embed 9400, outer HTTPS pages 9443.

Safari: enable *Develop > Allow Remote Automation* once and run `safaridriver -p 4444` (each case is a new WebDriver
session, so each starts with an empty jar; nothing touches your own Safari windows). Firefox: the harness launches
`/Applications/Firefox.app` headless with a new profile per case and deletes it afterwards. Caddy's local CA must be
trusted for `tls internal` (`caddy trust` once).

## Run

```bash
cd $S && ./up.sh run1                      # Redis, beacon, embed server, every app, Caddy; waits for all 9 ports
python3 matrix.py safari http,iframe,https,noapi,xfh
python3 matrix.py firefox http,iframe,https,noapi,xfh
python3 feat.py safari prod; python3 feat.py safari dev; python3 feat.py firefox prod; python3 feat.py firefox dev
python3 scen.py safari renew sqa_xfh https://127.0.0.1:9443/xwxfh.html 70   # also: restart, hotreload, bfcache (usage in scen.py)
```

Control runs: `HOPS=0 ./start_app.sh sqa_xfh` (the websocket must be refused with the `trusted_proxy_hops` hint) and
`BIN=<older reflex> ./start_app.sh sqa_xfh` (a build without #8186 fails X1/X2 with session 403).

## Expected (0.12.0a4, Safari 26.6.2 / Firefox 159 on macOS 26.6.2)

From `../../history/2026-12-08-v0.12.0a4/webkit/SAFARI_FIREFOX_REPORT.md`:

| # | case | Safari | Firefox |
|---|---|---|---|
| P1-P6 | dev and prod on `http://` localhost, 127.0.0.1, LAN IP | PASS | PASS |
| P7-P8 | previous final, prod, localhost and LAN | PASS | PASS |
| I1 | plain-HTTP cross-site iframe, app on `localhost` | FAIL (FINDING-027, known) | PASS |
| I2 | plain-HTTP cross-site iframe, app on the LAN IP | FAIL (FINDING-027, known) | FAIL (FINDING-027, known) |
| I3-I4 | previous final in the same iframes | PASS | PASS |
| H1-H3 | `api_url` set behind Caddy: first party, cross-site iframe, same-site iframe | PASS | PASS |
| N1-N3 | no `api_url`, single port behind Caddy | PASS | PASS |
| C1-C3 | no `api_url`, production-compose shape | PASS | PASS |
| X1-X3 | Host-rewriting proxy + `X-Forwarded-Host`, `trusted_proxy_hops=1` | PASS | PASS |

A pass is `count 3` and `uploads 3` on the page with no toast, and on_load 1, 2, 3 on one client token with 3 uploads
returning 200 in the server log. Cookie pattern: Safari keeps only the plain cookie over plain HTTP (even on
localhost); Firefox keeps both on loopback and only the plain cookie on the LAN IP; over HTTPS both keep only the
`__Host-` cookie, partitioned in a cross-site frame. `feat.py`: 14/14 in each browser and mode. Timed scenarios: all
PASS; Firefox's back/forward cache does a fresh load with state kept (0.11.0 the same).

Not covered by the harness: Safari "Block all cookies" (FINDING-007), `rx.download` on iOS (#7853).
