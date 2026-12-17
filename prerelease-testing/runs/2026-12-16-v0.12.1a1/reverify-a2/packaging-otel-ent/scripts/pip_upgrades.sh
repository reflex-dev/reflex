#!/usr/bin/env bash
# FINDING-002 rerun: stock pip upgrade from a 0.12.0 venv (0.12.0-era leaves) to the a2 train.
set -u; E=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa/envs; PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12
show() { $E/$1/bin/python -m pip list 2>/dev/null | grep -iE '^(reflex|reflex-base|reflex-components-(core|radix|sonner|dataeditor|plotly)|reflex-hosting-cli) ' | tr -s ' ' | paste -sd ';' -; }
base() { rm -rf $E/$1; $PY -m venv $E/$1; $E/$1/bin/python -m pip install -q -U pip >/dev/null 2>&1; $E/$1/bin/python -m pip install -q 'reflex==0.12.0' >/dev/null 2>&1; echo "[$1] before: $(show $1)"; }
n=rv-pkg-pipupg; base $n
$E/$n/bin/python -m pip install -q -U --pre reflex > /dev/null 2>$E/../rv/pkgotelent/out/$n.err; echo "[$n] pip install -U --pre reflex rc=$?"; echo "[$n] after:  $(show $n)"; $E/$n/bin/python -m pip check | tail -1
n=rv-pkg-pippin; base $n
$E/$n/bin/python -m pip install -q --pre reflex==0.12.1a2 > /dev/null 2>$E/../rv/pkgotelent/out/$n.err; echo "[$n] pip install --pre reflex==0.12.1a2 rc=$?"; echo "[$n] after:  $(show $n)"; $E/$n/bin/python -m pip check | tail -1
n=rv-pkg-pipa1; rm -rf $E/$n; $PY -m venv $E/$n; $E/$n/bin/python -m pip install -q -U pip >/dev/null 2>&1; $E/$n/bin/python -m pip install -q --pre reflex==0.12.1a1 >/dev/null 2>&1; echo "[$n] before (a1 graph): $(show $n)"
$E/$n/bin/python -m pip install -q -U --pre reflex > /dev/null 2>$E/../rv/pkgotelent/out/$n.err; echo "[$n] pip install -U --pre reflex rc=$?"; echo "[$n] after:  $(show $n)"
$E/$n/bin/python -m pip install -q -U --pre --upgrade-strategy eager reflex > /dev/null 2>&1; echo "[$n] + --upgrade-strategy eager: $(show $n)"
