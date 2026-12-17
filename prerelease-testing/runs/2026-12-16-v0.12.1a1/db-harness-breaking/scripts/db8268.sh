#!/usr/bin/env bash
# usage: db8268.sh <venv-name> <workdir>   — runs the #8268 sequence in a fresh copy of tmpl/dbapp
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/db-harness-breaking; E=$1; D=$2
export REFLEX_TELEMETRY_ENABLED=false PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
rm -rf $D; cp -r $W/tmpl/dbapp $D; cd $D
R=$SB/envs/$E/bin/reflex
step(){ echo; echo "### $*"; "$@"; echo "[exit $?]"; }
step $R db init
step $R db makemigrations --message v1
step $R db migrate
$SB/envs/$E/bin/python -I -c "import sqlite3; c=sqlite3.connect('reflex.db'); c.execute(\"insert into item(name) values ('Alpha')\"); c.commit(); print(c.execute('select * from item').fetchall())"
cp dbapp/models_v2_notnull.py dbapp/models.py
step $R db makemigrations --message notnull
ls alembic/versions
cp dbapp/models_v2_nullable.py dbapp/models.py
step $R db makemigrations --message nullable
step $R db migrate
$SB/envs/$E/bin/python -I -c "import sqlite3; c=sqlite3.connect('reflex.db'); c.execute(\"insert into item(name) values ('Beta')\"); c.commit(); print(c.execute('select * from item').fetchall())"
ls alembic/versions
