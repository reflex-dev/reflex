#!/bin/bash
# usage: start_app.sh <app> <tag>   (re)starts one app with its fixed settings
S=@S@
a=$1; tag=${2:-run}; K=$(cat $S/secret.txt); N=$S/new/.venv/bin/reflex; O=$S/prev/.venv/bin/reflex
cd $S/apps/$a || exit 1
export QA_LOG=$S/apps/$a/qa.log QA_LOGHANDLER=1
unset REFLEX_API_URL REFLEX_DEPLOY_URL
[ -n "$TTL" ] && export REFLEX_SESSION_TOKEN_TTL=$TTL
[ -n "$RI" ] && export REFLEX_SESSION_TOKEN_REFRESH_INTERVAL=$RI
case $a in
  sqa_dev)   (nohup $N run --frontend-port 3311 --backend-port 8311 > run_$tag.log 2>&1 &) ;;
  sqa_prod)  (REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/0 nohup $N run --env prod --backend-port 8312 > run_$tag.log 2>&1 &) ;;
  sqa_old)   (REFLEX_REDIS_URL=redis://localhost:6391/1 nohup $O run --env prod --backend-port 8313 --frontend-port 8313 > run_$tag.log 2>&1 &) ;;
  sqa_tls12) (REFLEX_API_URL=https://localhost REFLEX_DEPLOY_URL=https://localhost REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/2 nohup $N run --env prod --backend-port 8314 > run_$tag.log 2>&1 &) ;;
  sqa_tls11) (REFLEX_API_URL=https://@LAN@ REFLEX_DEPLOY_URL=https://@LAN@ REFLEX_REDIS_URL=redis://localhost:6391/3 nohup $O run --env prod --backend-port 8315 --frontend-port 8315 > run_$tag.log 2>&1 &) ;;
  sqa_tlsna) (REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/4 nohup ${BIN:-$N} run --env prod --backend-port 8316 > run_$tag.log 2>&1 &) ;;
  sqa_cmp)   (REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/5 nohup $N run --env prod --backend-only --backend-port 8317 > run_$tag.log 2>&1 &) ;;
  sqa_xfh)   (REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/6 REFLEX_TRUSTED_PROXY_HOPS=${HOPS:-1} nohup ${BIN:-$N} run --env prod --backend-port 8318 > run_$tag.log 2>&1 &) ;;
  sqa_feat)  (REFLEX_SECRET_KEY=$K REFLEX_REDIS_URL=redis://localhost:6391/7 nohup $N run --env prod --backend-port 8319 > run_$tag.log 2>&1 &) ;;
  sqa_featdev) (nohup $N run --frontend-port 3320 --backend-port 8320 > run_$tag.log 2>&1 &) ;;
esac
