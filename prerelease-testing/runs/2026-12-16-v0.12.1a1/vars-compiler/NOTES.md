# vars-compiler — reflex 0.12.1a1 (vs 0.12.0)

All runs from `$SB/apps/vars-compiler/` (neutral dir), venvs `$SB/envs/new` (0.12.1a1) and `$SB/envs/prev` (0.12.0),
Playwright bundled Chromium from `$SB/envs/driver`, node 22.22.3 on PATH, ports 3260-3261 / 8260.
`SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`

## 1. String ops vs Python (#8136 replace, #8205 title, #8264 strip) — `strapp/`
App `strapp/strapp/strapp.py` renders 347 corpus cases (`strapp/corpus.py`: title/capitalize/upper/lower/len/reversed over
36 unicode inputs incl. ligatures, digraphs, ß, Greek iota-subscript, Georgian, final sigma, Deseret; strip/lstrip/rstrip with
no arg, "xy", emoji, "" over 13 inputs incl. every Python whitespace char, ZWNBSP, ZWSP, NEL, FS-US; replace with $-sequences,
empty search, `$` search, emoji) twice: on a literal Var (`L-`) and on a state var (`S-`), plus replace with a state-var new value
(`V-`, re-checked after an event changes the text), a JS regex search Var (`X-`) and a `str | None` var (`N-`).
Driver `drive_str.py <url> <out.json>` compares each span's textContent with Python's result.

Rerun (dev):
```
cd $SB/apps/vars-compiler/strapp && export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $PWD new-dev.log http://localhost:3260/ 400 -- run --frontend-port 3260 --backend-port 8260
$SB/envs/driver/bin/python -I drive_str.py http://localhost:3260/ new-dev.json ; $SB/bin/srv_stop.sh <PGID>
# prod: REFLEX_API_URL=http://localhost:3261 ... -- run --env prod --frontend-port 3261 --backend-port 3261
```
Results (`logs/*-dev.json`, `logs/*-prod.json`):
- new dev: **707/707 match Python**, console clean (only benign HydrateFallback/vite/devtools lines), no failed requests.
- prev dev: 104 mismatches, all the documented bugs (title of digraphs/ligatures/ß/Georgian/iota-subscript, strip of FS–US/NEL and
  ZWNBSP, replace `$$ $& $\` $'`) — fixed on new.
- regex Var search `"/(\w+)@(\w+)/g"` with `"$2 at $1"` on "alice@example bob@test": prev `example at alice test at bob`, new
  `$2 at $1 $2 at $1`; `"<$&>"`: prev `<alice@example> <bob@test>`, new `<$&> <$&>`. Documented break (#8136 news), no opt-out.
- None-able var: every op renders "" (length "0") on both, no crash.
- new prod: 26 mismatches, ALL are `\r` rendered as `\n` (prerendered HTML normalizes CR; React hydration does not patch it).
  prev prod: same CR effect (10 pure-CR rows + the 94 documented bugs). Not a regression, not a string-op bug.

## 2. Duplicate-route rejection (#7882) — `routes/`
`routes/rtapp/rtapp.py` picks a route set by `SCENARIO`; `routes/run_routes.sh <venv> <scenario...>` runs `reflex compile` per
scenario and prints rc, last error line, compiled route files. Output: `logs/routes-new.txt`, `logs/routes-prev.txt`.
Valid apps accepted on both (no false positive): `/blog/[slug]`+`/blog/new` (either order), `/a`+`/a/[id]`+`/a/[id]/edit`,
`/`+`/docs`+`/docs/intro`+`/docs/[[...splat]]`, `/`+`/[[...splat]]`+`/about`, `/`+`/Index`, `/[lang]`+`/[lang]/about`+`/[lang]/contact`,
`/foo`+`/foo__bar`+`/foo__bar/[id]`, `/shop/[cat]/x/[id]`+`/shop/[cat]/y/[slug]`, one component on `/x` `/y` `/`, `@rx.page` + add_page.
Newly rejected (rc=1, `RouteValueError: Route \`about\` conflicts with route \`About\`; routes are matched case-insensitively.`):
`/About`+`/about`, `/Item/[id]`+`/item/[id]`, `/[lang]/About`+`/[lang]/about`, `/my__page`+`/my__Page`, `/my-page`+`/My-Page`,
`/a/B/[id]`+`/a/b/[id]`. On prev (macOS, case-insensitive APFS) these compiled rc=0 but only ONE route file exists in
`.web/app/routes` (e.g. only `[About]._index.jsx`): one page was silently lost, so the new error is a correct fix, not a break.
Unchanged on both: exact dup / `/`+`/index` / trailing slash -> "Tried to add page ... same route already exists";
`/item/[id]`+`/item/[slug]` rejected on both (message reworded). Error raised from `compile_app` -> `_check_routes_conflict`, the
traceback does not point at the user's add_page line (same as prev for the dynamic-name error).
Enterprise 0.10.0 registers `/login`, `/logout`, auth callback, forbidden, MCP consent pages with plain `app.add_page`: an app page
differing only in case from those would now be refused (correctly; previously one page was unreachable).
