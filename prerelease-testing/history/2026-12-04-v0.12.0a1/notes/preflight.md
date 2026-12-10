# Preflight (orchestrator) — 0.12.0a1

Rerun from a neutral directory with `SB` set (see ../CAMPAIGN_STATE.md).

| check | command | result |
|---|---|---|
| publish | `uv run --script .claude/skills/prerelease-test/scripts/check_release_versions.py --ref v0.12.0a1` (from /home/user/reflex) | 21/21 OK |
| venvs | `NEW_VERSION=0.12.0a1 PREV_VERSION=0.11.0 ENT_SPEC='reflex-enterprise[mcp]==0.9.14' bootstrap_envs.sh $SB --enterprise` | new/prev/new-ent/prev-ent resolved as expected (prev all 0.11.0-era finals) |
| wheel sources | `check_wheel_sources.py --repo /home/user/reflex --base v0.11.0 --ref v0.12.0a1 --site-packages $SB/envs/new/lib/python3.12/site-packages` | 124 changed files identical. The script reports FAIL only because it does not know that `packages/reflex-frontend/src` ships as `reflex_base/.templates/web` (#7794): the 25 "DELETED AT TAG, STILL INSTALLED" files are the moved templates. A manual compare of all 28 `reflex-frontend/src` files against the installed `.templates/web` found 0 differences and no extra files. Script gap, not a release defect. |
| pyi audit | `check_release_versions.py --ref v0.12.0a1 --specs > specs.txt && xargs audit_pyi.py --manifest-ref v0.12.0a1 < specs.txt` | PASS, 122 stubs, wheel == sdist |
| sdist rebuild | `$SB/bin/sdist_build.sh $SB` (own UV_CACHE_DIR) | core 35 vs 36: `core/upload.pyi` is missing from a wheel built from the core sdist; radix 65/65, plotly 1/1, sonner 1/1 |
| py.typed (#7710) | `ls site-packages/<pkg>/py.typed` | present in all 14 packages |
| Requires-Dist | PyPI JSON | `reflex-base==0.12.0a1`, `components-core>=0.12.0a1`, but radix `>=0.11.0`, sonner `>=0.10.0`, plotly `>=0.10.0`, dataeditor `>=0.10.1`, code `>=0.11.0` |
| pip graphs | `$SB/bin/pip_paths.sh $SB` | stock `pip install reflex==0.12.0a1` and `pip install -U reflex==0.12.0a1` over 0.11.0 both keep radix 0.11.0, sonner 0.10.0, plotly 0.10.0, dataeditor 0.10.1, code 0.11.0 (see pip-resolved-graphs.txt). The upgrade venv also keeps `httpx` 0.29.0 from 0.11. |
| smoke | `reflex init --template blank`; `reflex run` dev 3050/8050 and `--env prod` 3051; `drive_app.py` | dev clean, prod clean (smoke-dev.json, smoke-prod.json) |
