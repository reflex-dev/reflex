# forms_upload cluster — reflex 0.12.0a1 vs 0.11.0 (2026-12-04)

Scope: #7540 (form data by name only), radix #7724/#7859/#6876/#8047/#7931, #8090 UploadPlugin,
#7364/#7362 session-checked + buffered uploads, re-verify CMP-01 and EVT-02.

Paths: `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`,
work dir `$SB/apps/forms_upload/`, artifacts here (`DEST`). Venvs: `$SB/envs/new` (0.12.0a1),
`$SB/envs/prev` (0.11.0), `$SB/envs/driver` (playwright). Ports: FE 3220-3239, BE 8220-8239.
Servers started with `$SB/bin/srv_start.sh <venv> <appdir> <log> <url> -- <reflex args>`,
stopped with `$SB/bin/srv_stop.sh <pgid>`. Browser commands need
`NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1` on the client side only.

## 1. Form zoo (app `formzoo/`, driver `drive_formzoo.py`)

App: four forms with the same controls (prefix a_ dict handler, b_ unannotated + reset_on_submit,
c_ `rx.form.FormData` handler, plus a TypedDict form). Each handler stores
`json.dumps({"handler", "type", "data"})` in `FS.got` (rendered in `<pre id=got>`).
Controls: id-only / id==name / name-only / id!=name / name+other-control-with-id-equal-to-name,
rx.input, rx.text_area, rx.select, rx.checkbox, rx.switch, rx.radio_group, rx.slider (1 and 2 thumbs),
rx.el.input/textarea/select, rx.form.field+control(as_child), rx.foreach (name and id from loop var),
hidden inputs, disabled id-only input.

Rerun (same app source copied to `formzoo_prev/` for the baseline so each has its own .web):
```
cd $SB/apps/forms_upload
$SB/bin/srv_start.sh $SB/envs/new $PWD/formzoo $PWD/formzoo_new_dev.log http://localhost:3220/ -- run --frontend-port 3220 --backend-port 8220
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python drive_formzoo.py http://localhost:3220/ fz_new_dev.json fz_new_dev
$SB/bin/srv_stop.sh <PGID>
# same with $SB/envs/prev and formzoo_prev -> fz_prev_dev.json
```

### Results (dev) — PASS, every diff explained by a changelog line
Full diff: `formzoo_results/fz_diff_dev.txt`; raw payloads `fz_new_dev.json`, `fz_prev_dev.json`.
- every id-only control (rx.input, text_area, checkbox, switch, radio_group, slider, rx.el.input/textarea/select,
  type=hidden) is absent in 0.12 (present in 0.11; checkbox/switch were `True` there) -> #7540 "id no longer adds a field".
- id != name (`id="a_idx", name="a_namex"`): 0.11 submitted BOTH keys; 0.12 only `a_namex` -> #7540.
- `a_dup`: 0.11 `v_dup_by_id` (id replaced the named value), 0.12 `v_dup_by_name` -> core #7540 "no longer replaces".
- two-thumb slider `a_range[]`: dict/unannotated 0.11 `"80"` -> 0.12 `["20","80"]`; FormData `items` `"80"`, getlist
  `["20","80"]` on both -> base #7540.
- disabled id-only input: 0.11 submitted `"v_dis"` (via refs), 0.12 drops it; no warning in either (0.12 skips disabled by design).
- TypedDict (total=False) id-only `td_num`: 0.11 `"7"`, 0.12 absent, compile warning names it.
- radix `rx.select(id=...)` without name: NOT submitted in either version and NOT warned about in either (consistent).
- `rx.foreach` id-only controls (dynamic id): not submitted in either, no warning in either (warning is static-id only).
- reset_on_submit works in both. No browser console errors, no 4xx/5xx.

Compile warnings: 0.12 warns exactly the same 34 controls 0.11 deprecation-warned (11 per zoo form + `td_num`). Exact 0.12 text:
`Warning: The form control with id 'a_id_only_input' has no `name`, so its value is not included in the form data. Set `name='a_id_only_input'` to submit it; a checkbox or switch then submits 'on' or nothing rather than True or False, so read it as a `bool` field of a TypedDict to get a bool.`
No runtime warning (browser console or server log) when an id-only field is dropped at submit; the compile warning is the only signal.

### TypedDict with a required field filled only by an id-only control (`scripts/td_required_idonly.py`)
`cd $SB && $SB/envs/new/bin/python -I $SB/apps/forms_upload/scripts/td_required_idonly.py new` (and `prev`).
- 0.11: deprecation warning, form created.
- 0.12: `EventHandlerValueError: Form field mismatch for on_submit handler `S.submit`` ... `Fields missing from the form: - "email"` ...
  `Hint: Add controls with matching static `name` values, or make the TypedDict fields optional.` -> a 0.11 app in that
  shape now fails at compile (expected from #7540; the hint is generic: it does not say the control has `id="email"` but no name).

## 2. Upload app (`upapp/`, drivers `drive_upload.py` / `up.sh`, `sec_upload.py`)
Pages: `/` (no upload), `/up` (rx.upload id=u1, buffered handler, chunked background handler `rx.UploadChunkIterator`,
cancel button), `/custom` (no rx.upload: a plain `<input type=file>` whose onChange fills `filesById["custom"]`,
button sends `rx.upload_files("custom")`). `upapp/flags.py: HAS_RX_UPLOAD` toggles the `/up` page.
`rxconfig.py` reads `UPMODE` = implicit (default) | explicit (`plugins=[UploadPlugin()]`) | disabled (`disable_plugins=[UploadPlugin]`).
Helper `cpapp.sh <src> <dst>` copies app source without .web/uploads/caches.

Rerun (dev):
```
cd $SB/apps/forms_upload
$SB/bin/srv_start.sh $SB/envs/new $PWD/upapp $PWD/upapp_new_dev.log http://localhost:3222/ -- run --frontend-port 3222 --backend-port 8222
./up.sh http://localhost:3222 /up btn_buf new_dev_btn_buf files/a.bin "files/üñí cødé.txt"
./up.sh http://localhost:3222 /up btn_chunk new_dev_btn_chunk files/a.bin "files/üñí cødé.txt"
./up.sh http://localhost:3222 /custom btn_custom new_dev_custom files/a.bin
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python sec_upload.py http://localhost:3222 http://localhost:8222 out/sec_new_dev.json
```
### Results (dev, implicit)
- PASS 0.12 and 0.11: buffered + chunked upload from /up (FE 3222, BE 8222 cross-origin), unicode filename, progress=1.
  0.12 sends the `__Host-reflex_session_<hash>` cookie (HttpOnly, SameSite=None) on the cross-origin `/_upload` POST.
- 0.12 `/custom` (implicit mode, no rx.upload on /custom but rx.upload exists on /up) works: endpoint served app-wide.
- PASS session check (0.12): raw httpx POST /_upload with A's token + A's cookie -> 200; A's token + B's cookie -> 403
  `The session does not authorize this client token.`; no cookie -> 403; unknown token -> 403. 0.11: all 200
  (no session concept; unknown token even creates fresh state and streams its full initial delta). Expected (#7364).
- CMP-01 re-verify: FIXED (still). `../evil.txt`->`evil.txt`, `/etc/abs.txt`->`abs.txt`, `..`,`...`,`....`,`.`,`/`->`upload`,
  `ünï/../../x.txt`->`x.txt`, `..\..\win.txt`->`win.txt`, `C:\Windows\win.ini`->`win.ini`, NUL->`%00nul.txt`, spaces kept;
  every file lands inside `uploaded_files/buf`. Identical on 0.11.
- ANOMALY (pre-existing, same on 0.11): a multipart part with `filename=""` -> HTTP 500 + full traceback in the server log,
  `UploadValueError: Uploaded file is not an UploadFile.hello` (message runs the part's content into the text). 0.12 needs a
  valid session for this; 0.11 allowed it with any token.

### UploadPlugin deployment shapes (0.12 vs 0.11) — all PASS
Probe: `curl --noproxy '*' -X POST localhost:<BE>/_upload` -> 400 (missing headers) = served, 404 = not served.
- D1 export + FRESH backend copy (separate frontend hosting / docker multi-stage):
  ```
  ./cpapp.sh upapp dep12_builder && cd dep12_builder && REFLEX_API_URL=http://localhost:8224 $SB/envs/new/bin/reflex export --frontend-only
  mkdir ../dep12_static && cd ../dep12_static && unzip -q ../dep12_builder/frontend.zip
  setsid $SB/envs/driver/bin/python -m http.server 3224 --bind 127.0.0.1 -d $PWD &      # static frontend
  cd .. && ./cpapp.sh upapp dep12_runtime        # no .web at all
  REFLEX_DEPLOY_URL=http://localhost:3224 REFLEX_API_URL=http://localhost:8224 $SB/bin/srv_start.sh $SB/envs/new $PWD/dep12_runtime dep12_runtime.log http://localhost:8224/ping -- run --env prod --backend-only --backend-port 8224
  ./up.sh http://localhost:3224 /up/ btn_buf dep12_buf files/a.bin   # also btn_chunk, and /custom/ btn_custom
  ```
  0.12: `/_upload` served (fresh start evaluates every page, writes `.web/backend/upload_is_used`), browser buffered 200,
  chunked 202, /custom 200, session cookie sent. 0.11 identical (dep11_*).
  Side note: without `REFLEX_DEPLOY_URL` the prod backend rejects the static frontend's websocket (403) with a clear,
  actionable warning ("Rejected an event websocket from origin 'http://localhost:3224': in prod mode the backend accepts
  only its own origin ... set REFLEX_DEPLOY_URL on the backend ... or add it to cors_allowed_origins").
- D2 backend-only in the export dir (stateful_pages.json = [] so only the marker can tell): served, upload 200.
- Hot reload (dev) removing the only rx.upload (`hr12/`, flip `upapp/flags.py` HAS_RX_UPLOAD): marker removed in ~2 s,
  `/_upload` -> 404, /custom upload shows a sonner toast `Upload failed.` / `The server rejected the upload (404): Not Found`
  (+ console `log: Upload error: HTTP error! status: 404`). Re-adding -> served again, upload 200. 0.11 (`hr11/`): kept
  serving after removal (the stale-marker bug #8090 fixes); 0.11 fresh custom-only app -> 404 with NO toast (console log only).
  => 0.12 is an improvement.
- UPMODE=explicit (`plugins=[UploadPlugin()]`) + custom-only app: served, /custom upload 200.
- UPMODE=disabled + rx.upload: `reflex compile` exit 1, `ConfigError: rx.upload needs the upload endpoint, /_upload, but
  UploadPlugin is in disable_plugins. Remove the rx.upload call, or remove UploadPlugin from disable_plugins.`
  `Happened while evaluating page 'up'` — exact doc text. `rx.get_upload_url` same text with its name; `rx.get_upload_dir`
  works. Same with the deprecated string form `disable_plugins=["reflex.plugins.UploadPlugin"]` and with the plugin in
  both lists (`scripts/upload_api_disabled.py`, run from an upapp copy with UPMODE set).
- UPMODE=both + custom-only (dev): never served (404), toast as above.

### Prod (single port 3226, `prod12/` copy of upapp) — PASS
```
./cpapp.sh upapp prod12
REFLEX_API_URL=http://localhost:3226 $SB/bin/srv_start.sh $SB/envs/new $PWD/prod12 prod12.log http://localhost:3226/ -- run --env prod --frontend-port 3226 --backend-port 3226
./up.sh http://localhost:3226 /up btn_buf prod12_btn_buf files/a.bin "files/üñí cødé.txt"   # btn_chunk, /custom btn_custom
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python sec_upload.py http://localhost:3226 http://localhost:3226 out/sec_new_prod.json
NO_PROXY=... $SB/envs/driver/bin/python cancel_two.py http://localhost:3226 btn_buf out/cancel_prod12_btn_buf.json out/cancel_prod12_btn_buf files/big40.bin files/a.bin   # also btn_chunk
NO_PROXY=... $SB/envs/driver/bin/python cleared_cookie.py http://localhost:3226 out/cleared_prod12.json out/cleared_prod12
```
(`files/big40.bin` = `head -c 40000000 /dev/urandom`.)
- buffered 200 / chunked 202 / custom 200 with session cookie; session matrix identical to dev (own cookie 200, other
  session's cookie 403, no cookie 403, unknown token 403); hostile filenames identical to dev (CMP-01 fixed; `filename=""` 500).
- Cancel mid-upload (CDP upload throttle 2 MB/s, cancel at ~14 %) for buffered AND chunked handlers while client B bumps a
  counter 5x and uploads: A's XHR aborted (`log: Upload error: Upload aborted`, no toast), A status untouched; B count=5 and
  its upload 200; A afterwards uploads and bumps normally. Server log: nothing (no traceback, no warning). #7362 OK.
- Clearing the browser's cookies mid-session, then uploading: `/_upload` 403 and toast `Upload failed.` /
  `Your session has expired. Reload the page and try again.`; the websocket keeps working (counter still increments).
- `REFLEX_SESSION_TOKEN_MODE=warn`: all four raw POSTs 200; log prints `DeprecationWarning: State access without an
  authorized session has been deprecated in version 0.12.0. Pass the requesting session when accessing client state. Trusted
  server-side work may explicitly use SessionToken.SYSTEM. REFLEX_SESSION_TOKEN_MODE=enforce rejects this access. ...`
  (twice for 3 unauthorized uploads; caller location reported as starlette/routing.py:62 and starlette/responses.py:255 —
  not useful to find the caller). `off`: all 200, no warning.
- EVT-02 re-verify (`evt02_client_error.py ws://localhost:3226 http://localhost:3226`, server with `--loglevel debug`):
  FIXED (still). `["client_error"]`, `[...,null]`, `[...,"x"]` -> `Debug: Ignoring malformed client_error payload from SID ...`,
  no traceback. Observation: a raw socket with no cookie and no auth is handed a `new_token` and a `session_token`, and its
  dict payload `{"message":"m"}` is logged at error level as `[Reflex Frontend Exception] [SID: ...] unknown: m`
  (rate-limited per SID/window by design).

## 3. Radix form changes on a real page (app `radixform/`, driver `drive_radixform.py`) — all PASS (improvements)
```
$SB/bin/srv_start.sh $SB/envs/new $PWD/radixform radixform_new_dev.log http://localhost:3220/ -- run --frontend-port 3220 --backend-port 8220
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python drive_radixform.py http://localhost:3220/ out/rf_new_dev.json out/rf_new_dev
# 0.11: ./cpapp.sh radixform radixform_prev; RF_SKIP=ctrl,dialog (those sections do not compile on 0.11, see below)
```
- #7859: `rx.form.control(rx.text_area|rx.el.input|rx.el.textarea|rx.el.select|rx.input)` without as_child inside a named
  `rx.form.field`: renders one control each (no nested inputs), submits `f_ta`, `f_elin`, `f_elta`, `f_elsel`, `f_in`
  under the field name; a control's own `name` wins over the field's (`own_name`). 0.11: `TypeError: Only Radix
  TextFieldRoot and DebounceInput are allowed as children of FormControl`.
- #7724 (`scripts/formfield_idonly_warn.py`): id-only control inside a named field + TypedDict handler requiring the
  field name: 0.12 creates the form, no warning; 0.11 `Form field mismatch ... Fields missing from the form: - "email"`.
- #6876: `rx.input(type="hidden")`, `rx.input(hidden=True)`, `hidden=State.var`, `type=State.var`: wrapper
  `.rt-TextFieldRoot` display none / height 0 in 0.12 (32 px empty bar in 0.11); toggling state shows them (32 px flex).
  `rx.input(hidden=True, display="block")` keeps a 32 px empty bar in 0.12 (documented: "A display you set on the input still wins").
- #8047: primitive dialog with a sibling `rx.text` in the root, trigger nested in `rx.box`, content without portal:
  compiles, opens, shows title/desc, closes. 0.11: `ValueError: The component `DialogTrigger` can only be a child of the
  components: `DialogRoot`. Got `Box` instead.` Console in 0.12: React "<button> cannot be a descendant of <button>" —
  caused by my `pdialog.trigger(rx.button(...))` without `as_child` (usage, not a reflex bug).
- #7931: `rx.avatar(src=..., alt="Alice avatar")`: `<img class="rt-AvatarImage" alt="Alice avatar">` in 0.12; no alt in 0.11.

## 4. Form edge cases (app `formextra/`, drivers `drive_formextra.py`, `probe_bigfile_form.py`)
Two forms (dict / FormData handler) with: a NAMED `rx.el.input(type="file", name="d_doc")`, an `rx.upload` inside the form,
three checkboxes sharing `name="d_tags"`, `name="d_multi[]"` x2, `name="d_single[]"` x1, `rx.el.select(multiple=True)`.
```
$SB/bin/srv_start.sh $SB/envs/new $PWD/formextra formextra_new_dev.log http://localhost:3220/ -- run --frontend-port 3220 --backend-port 8220
NO_PROXY=... $SB/envs/driver/bin/python drive_formextra.py http://localhost:3220/ out/fx_new_dev.json files/a.bin
NO_PROXY=... $SB/envs/driver/bin/python probe_bigfile_form.py http://localhost:3220/ out/bigfile_form_new.json files/big3.bin files/a.bin
# baseline: ./cpapp.sh formextra formextra_prev, same with $SB/envs/prev
```
(`files/a.bin` = 1000 random bytes, `files/big3.bin` = `head -c 3000000 /dev/urandom`.)
- repeated names / `[]` names / multi-select: dict `d_tags` "t3" (last) in both; `d_multi[]` 0.11 "m2" -> 0.12 ["m1","m2"],
  `d_single[]` "s1" -> ["s1"] (base #7540, explained); FormData getlist has all values in both. rx.upload inside a form adds no field.
- **ISSUE (regression, undocumented)**: the named file input. 0.11 `form_data["d_doc"] == "C:\\fakepath\\a.bin"` (a str, both
  handler kinds). 0.12 `form_data["d_doc"]` is the file's raw `bytes` (Socket.IO binary attachment over the event websocket;
  file name and content type lost) — not in any changelog line, and `docs/library/forms/upload.md` says "A form's on_submit
  event never includes uploaded file data". With a 3 MB file the submit is silently dropped on 0.12: handler never runs,
  no console message, nothing in the server log even at `--loglevel debug`; the websocket is closed and reopened on the next
  send (engine.io maxPayload 1 MB), and the next small submit goes through. 0.11 with the same 3 MB file: handler runs
  (`count` 1, fakepath string).
- Form zoo in prod (`--env prod`, single port 3221): payloads identical to dev, same 34 compile warnings, only console
  entry is the favicon 404.
- id-only controls hidden inside `@rx.memo` / `rx.ComponentState` / `rx.cond` (`formmemo/`, `drive_formmemo.py`): 0.11
  submitted cs/cond/plain id-only controls (not the memo one) and deprecation-warned those three; 0.12 drops them and warns
  the same three. The id-only control inside `@rx.memo` is neither warned nor submitted on either version (consistent).
  Each warning is printed twice in the dev log on both versions.

## 5. Upload handler errors (`err12/`, `err11/` = upapp with `btn_raise` / `btn_chunk_early`)
- buffered handler raising `ValueError`: 500, toast `An error occurred.` / `ValueError: boom from upload handler` /
  `See logs for details.`, traceback in log — same on 0.11.
- chunked handler returning before consuming: 400 `{"detail":"Upload handler returned before consuming all upload
  chunks."}`; 0.12 shows a toast `Upload failed.` / `The server rejected the upload (400): {"detail":...}`; 0.11 showed
  nothing (improvement).
- Cross-host api_url (page at http://localhost:3222, `REFLEX_API_URL=http://127.0.0.1:8222`, `xsite12/`): upload 200 with the
  cookie set on 127.0.0.1, also with Chromium `--test-third-party-cookie-phaseout` (could not get Chromium to block it here;
  real third-party-cookie blocking across sites is NOT covered).

## 6. Prod + Redis + 3 granian workers, no REFLEX_SECRET_KEY (`redis12/`) — PASS
```
setsid redis-server --port 8239 --save '' --appendonly no &
REFLEX_REDIS_URL=redis://localhost:8239 GRANIAN_WORKERS=3 REFLEX_API_URL=http://localhost:3227 $SB/bin/srv_start.sh $SB/envs/new $PWD/redis12 redis12.log http://localhost:3227/ -- run --env prod --frontend-port 3227 --backend-port 3227
NO_PROXY=... $SB/envs/driver/bin/python many_uploads.py http://localhost:3227 12
```
3 worker processes; 12 alternating buffered/chunked uploads from ONE tab: all 200/202, no toast, nothing in the log. (The
temporary key is shared by the forked workers.) Plus 3 buffered + 2 chunked uploads from fresh tabs: all OK.

## 7. Plugin lifecycle hooks (`hookapp/` with `hookplug.py`, writes `hooks.log`) — PASS, matches docs/api-reference/plugins.md
| command | pre_compile | post_frontend_compile | post_compile |
|---|---|---|---|
| `reflex compile --dry` | yes | no | no |
| `reflex compile` | yes | yes | no |
| `reflex export --frontend-only` | yes | yes | no |
| `reflex export --backend-only` | no | no | no |
| `reflex run` (dev) | yes | yes (main proc) | yes (backend proc) |
| dev hot reload (touch app) | yes | yes | yes (same proc) |
| `reflex run --env prod --backend-only` | no | no | yes |
| `reflex run --env prod` | yes | yes | yes |
`post_frontend_compile`/`post_compile` receive `app=`; `pre_compile` gets add_modify_task/add_save_task/radix_themes_plugin/unevaluated_pages.

## 8. rx.upload reachable only via @rx.memo or an app wrap, fresh backend-only start (`wrapapp/`, env WRAP_MODE)
```
./cpapp.sh wrapapp wrap_wrap_new
WRAP_MODE=wrap REFLEX_API_URL=http://localhost:8225 $SB/bin/srv_start.sh $SB/envs/new $PWD/wrap_wrap_new wrap_wrap_new.log http://localhost:8225/ping -- run --env prod --backend-only --backend-port 8225
curl --noproxy '*' -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8225/_upload
```
| mode | 0.12 | 0.11 |
|---|---|---|
| memo (`@rx.memo` returning rx.upload, used on the page) | served (400) | served (400) |
| wrap (`rx.App(extra_app_wraps={(45,"UploadWrap"): lambda s: rx.fragment(rx.upload(...))})`) | NOT served (404) | NOT served (404) |
ANOMALY (pre-existing, both versions): a backend started on a fresh copy without the frontend compile's
`.web/backend/upload_is_used` (e.g. a Docker runtime stage that does not copy `.web`) does not serve `/_upload` when the
only rx.upload lives in an app wrap; uploads then fail. 0.12's documented fix is `plugins=[rx.plugins.UploadPlugin()]`.
- Control (`probe_bigtext_form.py http://localhost:3220/` against formextra / formextra_prev): a 2 MB value in a plain text
  input is ALSO silently dropped on both 0.11 and 0.12 (websocket closes, handler never runs, no message) — the >1 MB
  silent drop itself is pre-existing; what is new in 0.12 is that a named file input now puts the file's bytes into the
  event, so any file above ~1 MB triggers it (and smaller ones arrive as nameless `bytes` instead of a str).
- Edge uploads (0.12 dev, `edge12/`): 0-byte file buffered (200, 0 bytes) and chunked (202); 50 files in one buffered and one
  chunked upload: all 50 received. No traceback.

## Reproducing from this directory
Everything above ran from `$SB/apps/forms_upload/`. To rebuild that tree from the artifacts:
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa   # any scratch dir; scripts hardcode this path in up.sh
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/forms_upload
mkdir -p $SB/apps/forms_upload/scripts $SB/apps/forms_upload/out $SB/apps/forms_upload/files
cp -r $DEST/apps/* $SB/apps/forms_upload/
cp $DEST/scripts/*.py $DEST/scripts/*.sh $SB/apps/forms_upload/
cp $DEST/scripts/td_required_idonly.py $DEST/scripts/formfield_idonly_warn.py $DEST/scripts/upload_api_disabled.py $SB/apps/forms_upload/scripts/
cd $SB/apps/forms_upload && head -c 1000 /dev/urandom > files/a.bin && head -c 3000000 /dev/urandom > files/big3.bin && head -c 40000000 /dev/urandom > files/big40.bin && printf hello > "files/üñí cødé.txt"
```
Then copy an app per version with `./cpapp.sh <app> <app>_prev` and run the commands in each section.
Results JSON in `results/`, payload diff in `formzoo_results/`, toast screenshots in `shots/`, trimmed logs in `logs/`.

## Summary
- ISSUE (medium, regression): a NAMED `<input type="file">` inside a form now submits the file's raw bytes over the event
  websocket (0.11: the "C:\fakepath\..." string); files above ~1 MB make the submit vanish silently. Undocumented; the upload
  docs say on_submit never includes file data. (§4)
- ISSUE (low, pre-existing): multipart part with `filename=""` -> 500 + traceback `UploadValueError: Uploaded file is not an UploadFile.hello`. (§2)
- ISSUE (low, pre-existing): rx.upload only inside an app wrap -> fresh backend-only start does not serve `/_upload`. (§8)
- Everything else in the cluster behaves as the changelog/docs say, and several 0.11 gaps are fixed (stale /_upload after
  removing uploads, silent 404/400 upload failures now toast, radix form.control children, hidden-input bar, primitive
  dialog structure, avatar alt). CMP-01 and EVT-02 still fixed.

## VERIFICATION (independent)
Verifier work dir: `$SB/apps/verify_forms_upload/` (fresh copies of the apps, own `.web`, own processes).
Ports FE 3960 / BE 8960-8961 only. Every server was stopped by process group; `.web` dirs deleted afterwards.
Evidence: `verify/` (JSON results, the new variant app `verify/fxnoid/`, the drivers `drive_fxnoid.py` and
`empty_filename_variants.py`, and trimmed tracebacks).

Setup:
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; V=$SB/apps/verify_forms_upload
mkdir -p $V/out $V/files; cp -r $DEST/apps/{formextra,upapp,wrapapp} $V/; cp $DEST/scripts/*.py $DEST/scripts/*.sh $V/
cd $V && head -c 1000 /dev/urandom > files/a.bin && head -c 3000000 /dev/urandom > files/big3.bin
./cpapp.sh formextra formextra_prev; ./cpapp.sh upapp upapp_prev
```
(`NOPX` below = `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1`.)

### ISSUE 0 (named file input sends raw bytes; >1 MB submit vanishes): REPRODUCED, but NOT a regression. Verdict: reclassified (low)
```
$SB/bin/srv_start.sh $SB/envs/new $V/formextra $V/formextra_new_dev.log http://localhost:3960/ -- run --frontend-port 3960 --backend-port 8960 --loglevel debug
NOPX $SB/envs/driver/bin/python $V/drive_formextra.py http://localhost:3960/ $V/out/fx_new_dev.json $V/files/a.bin       # d_doc/f_doc = <bytes>
NOPX $SB/envs/driver/bin/python $V/probe_bigfile_form.py http://localhost:3960/ $V/out/bigfile_form_new.json $V/files/big3.bin $V/files/a.bin  # count_after_big 0, ws close+reopen at 17.5s
# same two commands on $SB/envs/prev with formextra_prev: d_doc "C:\\fakepath\\a.bin", 3 MB submit counted (1)
```
So far identical to the reporter. The refutation test: the reporter's file input has `id` == `name`
(`rx.el.input(type="file", name="d_doc", id="d_doc")`). In 0.11, `getFormData($form, refValues)` replaced the entry of a
name equal to a control's id with that control's ref `.value` (the fakepath string). A file input with only a `name`
had no such override. New variant app `verify/fxnoid` (form n: `rx.el.input(type="file", name="n_doc")` with NO id;
form i: id == name), driver `verify/drive_fxnoid.py` (small file to n, small to i, 3 MB to n, small to n):
```
./cpapp.sh fxnoid fxnoid_prev
$SB/bin/srv_start.sh $SB/envs/prev $V/fxnoid_prev $V/fxnoid_prev_dev.log http://localhost:3960/ -- run --frontend-port 3960 --backend-port 8960 --loglevel debug
NOPX $SB/envs/driver/bin/python $V/drive_fxnoid.py http://localhost:3960/ $V/out/fxnoid_prev_dev.json $V/files/a.bin $V/files/big3.bin
# then $SB/envs/new with $V/fxnoid -> out/fxnoid_new_dev.json
```
| step | 0.11.0 | 0.12.0a1 |
|---|---|---|
| name-only file input, 1000 B | `n_doc` = `<bytes len=1000>` (count 1) | `<bytes len=1000>` (count 1) |
| id == name file input, 1000 B | `i_doc` = `"C:\\fakepath\\a.bin"` | `<bytes len=1000>` |
| name-only file input, 3 MB | handler never runs (count stays 2), ws closes and reopens, nothing in the log | same |
| name-only, 1000 B again | count 3 | count 3 |
- 0.11 ALREADY sends the raw bytes of a name-only file input over the event websocket (Socket.IO binary attachment;
  0.11's own `encodeFormDataArgs` comment says "its binary attachment handling (a form with a file input)"), and ALREADY
  silently drops the >1 MB submit. The only 0.12 change is the id == name shape, which is exactly the documented
  reflex-components-core #7540 line: "a control's `id` no longer adds a field, **and no longer replaces the value
  submitted under a `name` equal to it**". The fakepath string the reporter's 0.11 baseline got came from that ref override.
- `docs/library/forms/upload.md:464` ("A form's on_submit event never includes uploaded file data") is identical in 0.11
  and is about `rx.upload` inside a form (whose input has no name and adds no field; still true), not a raw named file input.
- What remains genuine, pre-existing on 0.11: (a) a submit whose payload exceeds engine.io's `max_http_buffer_size`
  (1,000,000 B: `reflex_base/constants/base.py:355`, passed at `reflex/app.py:1148`, override
  `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE`) is dropped with no client error, no console message and no server log, and the
  websocket is closed; reporter's own control shows the same for 2 MB of text; (b) a named file input delivers nameless
  `bytes` (no filename, no content type). Possible docs gap: the #7540 changelog/upgrade note could say that a file input
  with id == name now delivers bytes instead of the fakepath string.

### ISSUE 1 (empty filename -> 500): REPRODUCED, pre-existing, but the trigger is mis-described. Verdict: narrowed (low)
```
$SB/bin/srv_start.sh $SB/envs/new $V/upapp $V/upapp_new_dev.log http://localhost:3960/ -- run --frontend-port 3960 --backend-port 8960
NOPX $SB/envs/driver/bin/python $V/sec_upload.py http://localhost:3960 http://localhost:8960 $V/out/sec_new_dev.json   # hostile '' -> 500
NOPX $SB/envs/driver/bin/python $V/empty_filename_variants.py http://localhost:3960 http://localhost:8960 $V/out/empty_variants_new_dev.json
# same on $SB/envs/prev with upapp_prev -> out/empty_variants_prev_dev.json
```
| multipart part sent (valid token + session cookie) | 0.12 | 0.11 |
|---|---|---|
| httpx `files=[('files', ('', b'hello'))]` | 500 | 500 |
| raw `Content-Disposition: form-data; name="files"; filename=""` | **200** (handler gets `f.name=None`) | 200 |
| raw `Content-Disposition: form-data; name="files"` (no filename param) | 500 | 500 |
| raw `filename="x.txt"` (control) | 200 | 200 |
httpx OMITS the filename parameter when it is empty (`sent_disposition` in the JSON is `form-data; name="files"`), so
the part is a plain text form field. An explicit empty filename is accepted. The real trigger is a non-file form field
named `files`; Starlette returns it as `str`, and `_create_upload_event` raises `UploadValueError("Uploaded file is not an
UploadFile." + str(file))` (reflex-components-core `core/_upload.py:664-666`), which nothing maps to a 4xx, so the
client gets 500 and the log a full traceback whose message ends with the field's content (up to Starlette's 1 MB part
limit). No browser sends this; it needs a valid session on 0.12. Identical on 0.11.

### ISSUE 2 (rx.upload only in an app wrap, fresh backend-only start -> /_upload 404): CONFIRMED (low, pre-existing)
```
./cpapp.sh wrapapp wrap_wrap_new   # also wrap_memo_new, wrap_wrap_prev, wrap_memo_prev
WRAP_MODE=wrap REFLEX_API_URL=http://localhost:8961 $SB/bin/srv_start.sh $SB/envs/new $V/wrap_wrap_new $V/wrap_wrap_new.log http://localhost:8961/ping -- run --env prod --backend-only --backend-port 8961
curl --noproxy '*' -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8961/_upload
```
| fresh copy, `--env prod --backend-only` | 0.12 | 0.11 |
|---|---|---|
| WRAP_MODE=wrap | 404, `.web/backend` has no `upload_is_used` | 404 |
| WRAP_MODE=memo | 400 (served), marker written | 400 |
| WRAP_MODE=wrap, `reflex compile` (frontend compile) | `upload_is_used` written | — |
Scope: only a backend start that has neither a frontend compile nor the compiled `.web/backend/upload_is_used`. A
normal `reflex run`/`compile`/`export` marks it. The code knows this: `UploadPlugin.post_frontend_compile` docstring
(reflex-components-core `plugin.py:84-92`; serving gate at `plugin.py:116`) says a start that evaluates only pages "cannot see an rx.upload ... in an app
wrap, so post_compile then goes by this marker". The repo's own `docker-example/app-platform-backend/` hits exactly this
shape (`.dockerignore` excludes `.web`; CMD `reflex run --env prod --backend-only`), so an app whose only `rx.upload`
lives in an app wrap (or other non-page component tree) gets 404 uploads there. Workaround: `plugins=[rx.plugins.UploadPlugin()]`.
docs/api-reference/plugins.md does not mention this case.
