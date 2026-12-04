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
