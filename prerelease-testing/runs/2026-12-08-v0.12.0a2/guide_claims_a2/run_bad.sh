#!/usr/bin/env bash
# usage: run_bad.sh <venv-name> ; compiles guideapp-bad-<venv-name> once per GC_BAD case and once with GC_DYNAMIC=1
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/guide_claims_a2
V=$1; D=$W/guideapp-bad-$V; mkdir -p $D $W/out/bad-$V
(cd $W/guideapp && tar cf - --exclude .web --exclude __pycache__ .) | (cd $D && tar xf -)
cd $D
for c in ${CASES:-none compare truth pytruth child href arg onload meta mixin kwonly dynamic}; do
  if [ $c = dynamic ]; then env_=(GC_DYNAMIC=1); elif [ $c = none ]; then env_=(); else env_=(GC_BAD=$c); fi
  env "${env_[@]}" REFLEX_TELEMETRY_ENABLED=false timeout 300 $SB/a2/envs/$V/bin/reflex compile --no-rich > $W/out/bad-$V/$c.log 2>&1
  echo "$c rc=$?"
done
