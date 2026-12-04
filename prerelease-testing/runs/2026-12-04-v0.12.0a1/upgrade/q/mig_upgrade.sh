# #7958 on an UPGRADED app: db init + v1 migration on 0.11.0 (prev venv), then makemigrations/migrate v2 on 0.12.0a1 (new venv).
# Usage: mig_upgrade.sh <base-venv> <up-venv>   (also used as mig_upgrade.sh new new for the fresh-0.12 control)
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; Q=$SB/apps/upgrade/q; b=$1; u=$2
A=$Q/run/migup-$b-$u; rm -rf $A; mkdir -p $Q/run; cp -r $Q/mig $A; cd $A
export REFLEX_TELEMETRY_ENABLED=false
cp mig/mig_v1.py mig/mig.py
QA_EXPECT_VENV=$b $SB/envs/$b/bin/reflex db init > db_init.log 2>&1; echo "[$b] db init rc=$?"
QA_EXPECT_VENV=$b $SB/envs/$b/bin/reflex db makemigrations --message v1 > mk1.log 2>&1; echo "[$b] makemigrations v1 rc=$?"
QA_EXPECT_VENV=$b $SB/envs/$b/bin/reflex db migrate > m1.log 2>&1; echo "[$b] migrate v1 rc=$?"
/usr/bin/python3 -I $Q/sq.py reflex.db "insert into item(name) values('old')"
sha256sum alembic/env.py | cut -c1-16 | sed 's/^/  env.py sha: /'
cp mig/mig_v2.py mig/mig.py; rm -rf mig/__pycache__
QA_EXPECT_VENV=$u $SB/envs/$u/bin/reflex db makemigrations --message v2 > mk2.log 2>&1; echo "[$u] makemigrations v2 rc=$?"; grep -v -E 'DeprecationWarning|^version|^disable_plugins|^\(rxconfig|^use database|^removed in|^\(/tmp|^s/new|^s/prev|^\)$' mk2.log | cut -c1-300 | tail -6
f=$(ls alembic/versions/*v2*.py 2>/dev/null); [ -n "$f" ] && grep -E 'add_column' $f | sed 's/^ */  rev: /'
QA_EXPECT_VENV=$u $SB/envs/$u/bin/reflex db migrate > m2.log 2>&1; echo "[$u] migrate v2 rc=$?"
/usr/bin/python3 -I $Q/sq.py reflex.db "select * from item"
sha256sum alembic/env.py | cut -c1-16 | sed 's/^/  env.py sha after: /'
