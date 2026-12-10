# forms_upload — reflex 0.12.0a1 vs 0.11.0

CLUSTER: forms_upload
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/forms_upload/ (NOTES.md has every command)

SUMMARY: I ran the name-only form data change, the radix form fixes, UploadPlugin and session-checked uploads end to end in Chromium, in dev and prod, and compared each with 0.11.0. Every difference in form payloads is explained by a #7540 changelog line, and the compile warning names the same 34 controls 0.11 warned about. UploadPlugin serves `/_upload` in every deployment shape I tried (fresh-copy backend-only behind a static export, backend-only after export, hot reload removing and re-adding the upload, explicit, disabled, Redis with 3 workers). Session checks return 403 as documented. CMP-01 and EVT-02 are still fixed. One regression: a form with a named `<input type=file>` now sends the file's raw bytes over the event websocket, and a submit with a file over about 1 MB is silently dropped.

## TESTS
- [pass] formzoo dev payload diff 0.11->0.12 (dict / unannotated+reset_on_submit / FormData / TypedDict): every changed key is explained by #7540 (id-only fields gone, id!=name no longer adds the id key, id no longer replaces a same-named value, `range[]`/`multi[]` become lists in dict handlers). FormData getlist is unchanged.
- [pass] compile warning: 0.12 warns about the same 34 static id-only controls that 0.11 deprecation-warned. Exact text: `The form control with id 'a_id_only_input' has no `name`, so its value is not included in the form data. Set `name='a_id_only_input'` to submit it; a checkbox or switch then submits 'on' or nothing rather than True or False, so read it as a `bool` field of a TypedDict to get a bool.`
- [anomaly] no runtime warning (browser console or server) when an id-only field is dropped at submit. Consistent on both versions: radix `rx.select(id=...)` without a name, and an id-only input inside `@rx.memo`, are neither warned about nor submitted.
- [pass] formzoo prod: payloads identical to dev, same 34 warnings.
- [anomaly] TypedDict handler whose required field comes only from an id-only control: 0.12 fails to compile with `Form field mismatch` (expected from #7540). The hint is generic and does not point at the `id=` control.
- [pass] id-only controls in ComponentState / rx.cond: dropped and warned, as with plain controls.
- [fail] a named `<input type=file>` in a form: 0.11 submits the "C:\\fakepath\\..." string; 0.12 submits the raw file bytes (no name, no content type). With a 3 MB file the submit is silently dropped. This is regression ISSUE 1.
- [pass] repeated names, `name[]` lists and multi-select: dict handlers get lists for `[]` names (base #7540), FormData getlist has every value, and an rx.upload inside a form adds no field.
- [pass] dev uploads (FE and BE on different ports): buffered 200, chunked 202, unicode file name, `/custom` (`rx.upload_files` with no `rx.upload` on that page) 200. The HttpOnly `__Host-` cookie is sent on the cross-origin POST.
- [pass] session matrix (dev and prod): own cookie 200; another session's cookie, no cookie, or an unknown token all 403 `The session does not authorize this client token.`. 0.11 returned 200 for all four.
- [pass] CMP-01 hostile file names (`../`, absolute, `..`/`...`/`.`/`/`, unicode traversal, backslashes, `C:\\`, NUL, spaces) all land inside the upload dir, in dev and prod, on both versions.
- [anomaly] a multipart part with `filename=""` returns 500 plus a traceback (`UploadValueError: Uploaded file is not an UploadFile.hello`). Same on 0.11. This is ISSUE 2.
- [pass] deployment D1: `reflex export --frontend-only` served statically, plus `reflex run --env prod --backend-only` on a fresh copy with no .web. `/_upload` is served and browser buffered, chunked and custom uploads work. 0.11 behaves the same. (Without `REFLEX_DEPLOY_URL` the backend rejects the static frontend's websocket with a clear warning.)
- [pass] deployment D2: backend-only in the export directory serves `/_upload` from the marker.
- [pass] dev hot reload removing the only rx.upload: the marker is deleted, `/_upload` returns 404, and the user sees a toast `Upload failed. The server rejected the upload (404): Not Found`. Re-adding the upload serves it again. 0.11 kept serving (the stale-marker bug), and its 404 showed no toast.
- [pass] UPMODE explicit with a custom-only app: served. Disabled (class or deprecated string form): exact documented ConfigError for rx.upload and rx.get_upload_url, and get_upload_dir still works. Plugin in both plugins and disable_plugins: never served, 404 toast.
- [pass] prod cancel mid-upload (buffered and chunked) while a second client bumps a counter and uploads: A aborts cleanly, B is unaffected, A recovers, and the server log is clean (#7362).
- [pass] cookies cleared mid-session, then an upload: 403 and a toast `Your session has expired. Reload the page and try again.`. The websocket keeps working.
- [anomaly] REFLEX_SESSION_TOKEN_MODE=warn: uploads 200, but the DeprecationWarning's caller location is `starlette/routing.py:62`, which does not help find the caller. Mode `off`: 200, no warning.
- [pass] EVT-02: payload-less, null and string client_error events are ignored at debug level with no traceback. A raw socket with no cookie is given a new token, and its dict payload is logged as `[Reflex Frontend Exception]` (rate-limited by design).
- [pass] prod, Redis and 3 granian workers with no REFLEX_SECRET_KEY: 12 alternating uploads from one tab all succeed.
- [pass] Plugin.post_frontend_compile / post_compile run at the points the plugins docs describe (compile, compile --dry, export front/back, dev, hot reload, prod, backend-only).
- [anomaly] rx.upload only inside `extra_app_wraps`: a fresh-copy backend-only start does not serve `/_upload` (404) on 0.12 or 0.11. This is ISSUE 3. @rx.memo-only uploads are served.
- [pass] radix #7859 (text_area, el.input/textarea/select and input as form.control children without as_child), #7724 (field-named control: no warning, fills the TypedDict field), #6876 (hidden-input wrapper height 0, follows state), #8047 (primitive dialog with siblings, nested trigger, no portal), #7931 (avatar `alt` reaches the img). 0.11 failed or lacked each one.
- [pass] upload handler errors: a raising handler gives 500 and the usual error toast (same on 0.11). A chunked handler that returns early gives 400 and now shows a toast (0.11 showed none).
- [pass] edge uploads: 0-byte file and 50 files, buffered and chunked.

## REVERIFIED
- CMP-01: fixed. Every hostile file name is saved inside the upload dir in 0.12 dev and prod (and 0.11).
- EVT-02: fixed. `["client_error"]` gives `Debug: Ignoring malformed client_error payload from SID ...` with no traceback.

## ISSUES
1. TITLE: Named file input in a form now submits the file's raw bytes over the websocket; files over ~1 MB make the submit silently disappear
   SEVERITY: medium | REGRESSION: yes
   REPRO: Rebuild the work tree as in "Reproducing from this directory" in NOTES.md. Then:
   `$SB/bin/srv_start.sh $SB/envs/new $SB/apps/forms_upload/formextra formextra.log http://localhost:3220/ -- run --frontend-port 3220 --backend-port 8220`
   Then run `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python drive_formextra.py http://localhost:3220/ out/fx_new_dev.json files/a.bin`; `form_data["d_doc"]` is `bytes`.
   Then run `probe_bigfile_form.py http://localhost:3220/ out/bigfile_form_new.json files/big3.bin files/a.bin`: count stays 0 after the 3 MB submit.
   Repeat with `$SB/envs/prev` on a copy (`formextra_prev`): `"C:\\fakepath\\a.bin"`, and the 3 MB submit runs the handler.
   EVIDENCE: results/fx_new_dev.json, fx_prev_dev.json, bigfile_form_new_dbg.json, bigfile_form_prev.json; logs/bigfile_form.txt. The server log is silent even at --loglevel debug. No changelog line covers this, and docs/library/forms/upload.md says "A form's on_submit event never includes uploaded file data". The >1 MB silent drop itself is pre-existing (a 2 MB text value is also dropped on 0.11, see probe_bigtext_form.py); what is new is that file inputs now hit it.
2. TITLE: Multipart upload part with an empty filename returns 500 plus a server traceback
   SEVERITY: low | REGRESSION: no
   REPRO: Run upapp (dev or prod). Run `sec_upload.py <fe> <be> out.json`; its last hostile name is "", and it posts with a valid session.
   EVIDENCE: logs/empty_filename_500_prod12.txt `UploadValueError: Uploaded file is not an UploadFile.hello`. 0.11 is identical.
3. TITLE: rx.upload only inside an app wrap: a fresh backend-only start does not serve /_upload
   SEVERITY: low | REGRESSION: no
   REPRO: `cpapp.sh wrapapp wrap_wrap_new`, then `WRAP_MODE=wrap REFLEX_API_URL=http://localhost:8225 srv_start.sh $SB/envs/new ... -- run --env prod --backend-only --backend-port 8225`, then `curl -X POST localhost:8225/_upload` returns 404 (0.11 also 404). The workaround is `plugins=[rx.plugins.UploadPlugin()]`.
   EVIDENCE: NOTES.md §8.

NOT_COVERED: Real third-party-cookie blocking for a cross-site api_url: Chromium with `--test-third-party-cookie-phaseout` still sent the cookie between localhost and 127.0.0.1, so I could not reproduce blocking here. Safari/Firefox not tested. Reverse proxy without `/_reflex/session` is left to the sessions cluster. #6876 hidden inputs changed by a script were not tested. Queued-upload cancel during the session cookie exchange (#7363) was not provoked.
