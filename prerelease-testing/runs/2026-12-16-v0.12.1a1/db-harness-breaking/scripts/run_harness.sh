#!/usr/bin/env bash
# usage: run_harness.sh <variant: new3.12|prev3.12|new3.13|prev3.13> [pytest -k expr]
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/db-harness-breaking; V=$1; shift
mkdir -p $W/harness_tmp; cd $W/harness_suite
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=db-harness-breaking-$V
timeout 1500 $SB/envs/db-harness-breaking-$V/bin/python -m pytest -s -p no:cacheprovider -rA test_harness.py --basetemp=$W/harness_tmp/$V "$@" > $W/logs/harness_$V.log 2>&1
echo "exit $?" >> $W/logs/harness_$V.log
