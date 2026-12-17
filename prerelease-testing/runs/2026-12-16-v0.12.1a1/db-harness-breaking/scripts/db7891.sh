#!/usr/bin/env bash
# custom (hand-edited) env.py failing, across script_location spellings and cwd spellings
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/db-harness-breaking; E=$1
export REFLEX_TELEMETRY_ENABLED=false
for loc in '%(here)s/alembic' 'alembic' './alembic'; do
 for kind in runtime syntax; do
  for cwdform in private tmp; do
  D=$W/run7891_$E; rm -rf $D; cp -r $W/tmpl/dbapp $D
  cd $D; $SB/envs/$E/bin/reflex db init >/dev/null 2>&1
  sed -i '' "s|^script_location = .*|script_location = $loc|" alembic.ini
  if [ $kind = runtime ]; then
    printf '"""hand edited"""\nraise RuntimeError("boom from custom env")\n' > alembic/env.py
  else
    printf '"""hand edited"""\ndef broken(:\n' > alembic/env.py
  fi
  [ $cwdform = tmp ] && cd "${D#/private}"
  echo "=== $E loc=$loc kind=$kind cwd=$(pwd | cut -c1-12)"
  for cmd in makemigrations migrate; do
    out=$($SB/envs/$E/bin/reflex db $cmd 2>&1); rc=$?
    echo "--- db $cmd [exit $rc] lines=$(echo "$out" | wc -l | tr -d ' ') traceback=$(echo "$out" | grep -c 'Traceback')"
    echo "$out" | grep -v -E "^(Warning: .reflex_base.plugins|default, but not|add it to the|this plugin, add|DeprecationWarning|use database ORM|removed in 1.0|\(/private|3179c17e|\.12/site|3\.12/site|  )" | head -6
  done
  done
 done
done
