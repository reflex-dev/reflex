#!/bin/bash
# usage: compile_seeds.sh <venv> <seed>...  -> snapshots .web (minus node_modules etc) into snap/<venv>-<seed>
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
V=$1; shift; cd "$(dirname "$0")"
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$V
for s in "$@"; do
  PYTHONHASHSEED=$s $SB/envs/$V/bin/reflex compile --no-rich > log-$V-$s.txt 2>&1; echo "$V seed=$s rc=$?"
  rm -rf snap/$V-$s; mkdir -p snap/$V-$s
  rsync -a --exclude node_modules --exclude 'bun.lock*' --exclude package-lock.json --exclude '.react-router' --exclude build --exclude reflex.install_frontend_packages.cached --exclude '*.cached' .web/ snap/$V-$s/
done
