#!/usr/bin/env bash
# builds this cluster's venvs (cwd=$SB, --no-config)
set -x
cd /tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
for n in new prev upg; do
  src=$n; [ $n = upg ] && src=prev
  uv --no-config venv -q /tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/envs/guide_claims_a2-$n --python 3.12
  uv --no-config pip install -q --python /tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/envs/guide_claims_a2-$n/bin/python -r /tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/guide_claims_a2/freeze/$src.txt 'plotly>=6,<7'
done
# stock pip venv (no uv in the install path)
uv --no-config venv -q --seed /tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/envs/guide_claims_a2-pipstock --python 3.12
/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/envs/guide_claims_a2-pipstock/bin/pip install -q 'reflex==0.12.0a2'
echo DONE
