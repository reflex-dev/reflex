# #8025: reflex init into a non-empty dir. Usage: init_probe.sh <venv>
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; Q=$SB/apps/upgrade/q; v=$1
export REFLEX_TELEMETRY_ENABLED=false
snap() { (cd "$1" && find . -path ./.web -prune -o -type f -print | sort | while read f; do echo "$f $(sha256sum "$f" | cut -c1-10)"; done); }
# case 1: project files already present
A=$Q/run/init-$v/c1/qinit; rm -rf $Q/run/init-$v; mkdir -p $A/assets
echo "my readme" > $A/README.md; echo "mydep==1" > $A/requirements.txt; echo "mine" > $A/.gitignore; echo "myicon" > $A/assets/favicon.ico
echo "[project]
name='mine'" > $A/pyproject.toml
snap $A > $Q/run/init-$v/c1.before
(cd $A && timeout 300 $SB/envs/$v/bin/reflex init --template blank --loglevel info > ../init.log 2>&1; echo "case1 init rc=$?")
snap $A > $Q/run/init-$v/c1.after
diff $Q/run/init-$v/c1.before $Q/run/init-$v/c1.after | grep -E '^[<>]' | sed 's/^/  /'
grep -iE 'warn|kept|exist|error' $Q/run/init-$v/c1/init.log | cut -c1-200 | head -10
# case 2: a folder named after the app already exists
A=$Q/run/init-$v/c2/qinit; mkdir -p $A/qinit; echo "keep me" > $A/qinit/notes.txt
(cd $A && timeout 300 $SB/envs/$v/bin/reflex init --template blank --loglevel info > ../init.log 2>&1; echo "case2 init rc=$?")
(cd $A && find . -path ./.web -prune -o -type f -print | sort | tr '\n' ' '); echo
tail -5 $Q/run/init-$v/c2/init.log | cut -c1-250
