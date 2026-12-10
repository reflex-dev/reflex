#!/usr/bin/env bash
# usage: start_be.sh <venv name under $SB/envs> <label> [ENV=VAL ...]   -> prod single port 3900, 1 granian worker, no api_url/deploy_url
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/sessions_a3_verify
VENV=$1; LAB=$2; shift 2
KEY=qa-$(printf 'ab%.0s' $(seq 32))
cd $V/t/$VENV/sessapp && env -u REFLEX_API_URL -u REFLEX_DEPLOY_URL QA_VENV=/qa/envs/$VENV/ GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY "$@" \
  $SB/bin/srv_start.sh $SB/envs/$VENV $V/t/$VENV/sessapp $V/logs/ngx-$LAB.log http://localhost:3900/ -- run --env prod --frontend-port 3900 --backend-port 3900
