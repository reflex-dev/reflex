#!/usr/bin/env bash
# Rerun of the a1 `upgrade` cluster sequences against 0.12.1a2 (base 0.12.0 -> uv -U in place -> dev -> prod -> cold).
export SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
export W=$SB/rv/smoke/upgrade NEW=a2 PREV=prev VENV_PREFIX=rv-smoke-up FP=4220 BP=9220 PP=4221
cd $SB
for app in ${APPS:-upload nba local-component reflexle}; do
  echo "######## $app $(date +%T)"; bash $W/up/bin/seq_app.sh $app
done
[ "${DV:-1}" = 1 ] && { echo "######## dv $(date +%T)"; bash $W/up/bin/seq_db.sh data_visualisation dv; }
echo "######## all done $(date +%T)"
