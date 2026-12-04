# #7958: makemigrations adding Enum / JSON-list / JSON-dict default columns to a table with an existing row. Usage: mig_run.sh <venv>
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; Q=$SB/apps/upgrade/q; v=$1
A=$Q/run/mig-$v; rm -rf $A; mkdir -p $Q/run; cp -r $Q/mig $A; cd $A
export REFLEX_TELEMETRY_ENABLED=false QA_EXPECT_VENV=$v
cp mig/mig_v1.py mig/mig.py
$SB/envs/$v/bin/reflex db init > db_init.log 2>&1; echo "db init rc=$?"
$SB/envs/$v/bin/reflex db makemigrations --message v1 > mk1.log 2>&1; echo "makemigrations v1 rc=$?"
$SB/envs/$v/bin/reflex db migrate > m1.log 2>&1; echo "migrate v1 rc=$?"
/usr/bin/python3 -I $Q/sq.py reflex.db "insert into item(name) values('old')"
cp mig/mig_v2.py mig/mig.py; rm -rf mig/__pycache__
$SB/envs/$v/bin/reflex db makemigrations --message v2 > mk2.log 2>&1; echo "makemigrations v2 rc=$?"; grep -iE 'error|warn|Traceback' mk2.log | cut -c1-300 | head -8
f=$(ls alembic/versions/*v2*.py 2>/dev/null); [ -n "$f" ] && grep -E 'add_column|server_default' $f | sed 's/^ */  rev: /'
$SB/envs/$v/bin/reflex db migrate > m2.log 2>&1; echo "migrate v2 rc=$?"; grep -iE 'error|warn|Traceback' m2.log | cut -c1-300 | head -8
/usr/bin/python3 -I $Q/sq.py reflex.db "select * from item"
