#!/usr/bin/env bash
# Run every rxe v0.9.15 demo (dev 3609/8609; ag_grid via ag_demo.sh dev 3607/8607) on <SBROOT>/envs/<venv> with the fixture drivers.
# Usage: demos_run.sh <SBROOT> <venv> <label> [demos...]
export SB=$1 WORK=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/downstream_a2/fx; V=$2; L=$3; shift 3
for d in ${*:-dnd flow mantine map highcharts tickets ag_grid}; do
  echo "=== $d"
  if [ $d = ag_grid ]; then bash /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/grid/bin/ag_demo.sh $V dev $L 2>&1 | tail -12; else bash /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/grid/bin/demo.sh $V $d dev $L 2>&1 | tail -8; fi
done
