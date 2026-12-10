#!/usr/bin/env bash
# Realistic upgrade paths to 0.12.0a5 with stock pip (default only-if-needed strategy).
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa
pick='^reflex(-base|-components-core|-components-markdown|-components-radix|-components-plotly|-components-gridjs)?=='
run() { local name=$1 seed=$2 up=$3; d=$SB/envs/up5-$name; rm -rf "${d:?}"; python3 -m venv $d && $d/bin/pip -q --no-cache-dir install -U pip
  $d/bin/pip -q --no-cache-dir install $seed 2>&1 | grep -v "^\[notice\]"
  local before=$($d/bin/pip freeze | grep -E "$pick" | tr '\n' ' ')
  $d/bin/pip -q --no-cache-dir install $up 2>&1 | grep -v "^\[notice\]"
  echo "## $name"; echo "  seed:   $seed"; echo "  before: $before"; echo "  cmd:    pip install $up"; echo "  after:  $($d/bin/pip freeze | grep -E "$pick" | tr '\n' ' ')"; echo "  check:  $($d/bin/pip check 2>&1 | tail -1)"; }
run a4-real "reflex==0.12.0a4 reflex-base==0.12.0a4 reflex-components-core==0.12.0a2 reflex-components-markdown==0.10.1a2" "-U reflex==0.12.0a5"
run a3-real "reflex==0.12.0a3 reflex-base==0.12.0a3 reflex-components-core==0.12.0a1 reflex-components-markdown==0.10.1a1" "-U reflex==0.12.0a5"
run a3-real-pre "reflex==0.12.0a3 reflex-base==0.12.0a3 reflex-components-core==0.12.0a1 reflex-components-markdown==0.10.1a1" "-U --pre reflex"
run a3-real-eager "reflex==0.12.0a3 reflex-base==0.12.0a3 reflex-components-core==0.12.0a1 reflex-components-markdown==0.10.1a1" "-U --upgrade-strategy eager reflex==0.12.0a5"
run v011-pre "reflex==0.11.0" "-U --pre reflex"
run v011-plain "reflex==0.11.0" "-U reflex"
