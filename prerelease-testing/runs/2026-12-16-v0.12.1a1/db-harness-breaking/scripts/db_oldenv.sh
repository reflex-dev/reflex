#!/usr/bin/env bash
# env.py written by 0.12.0 `reflex db init`, then makemigrations under 0.12.1a1
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/db-harness-breaking; D=$W/run_oldenv
export REFLEX_TELEMETRY_ENABLED=false
rm -rf $D; cp -r $W/tmpl/dbapp $D; cd $D
step(){ echo; echo "### $*"; "$@" 2>&1 | grep -v -E "^(Warning: .reflex_base.plugins|default, but not|add it to the|this plugin, add|DeprecationWarning|use database ORM|removed in 1.0|\(/private|3179c17e|\.12/site)"; echo "[exit ${PIPESTATUS[0]}]"; }
step $SB/envs/prev/bin/reflex db init
step $SB/envs/prev/bin/reflex db migrate
cp alembic/env.py env.py.0120
cp dbapp/models_v2_notnull.py dbapp/models.py
step $SB/envs/new/bin/reflex db makemigrations --message notnull
cmp alembic/env.py env.py.0120 && echo "env.py untouched by new"; ls alembic
step $SB/envs/new/bin/reflex db status
