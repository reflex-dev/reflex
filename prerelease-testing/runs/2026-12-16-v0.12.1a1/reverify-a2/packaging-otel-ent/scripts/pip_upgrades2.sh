#!/usr/bin/env bash
# a1 positive control + informational case (venv already holds radix 0.12.1a1)
set -u; E=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa/envs; PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12
show() { $E/$1/bin/python -m pip list 2>/dev/null | grep -iE '^(reflex|reflex-base|reflex-components-(core|radix|sonner|dataeditor|plotly)) ' | tr -s ' ' | paste -sd ';' -; }
n=rv-pkg-ctrl-a1; rm -rf $E/$n; $PY -m venv $E/$n; $E/$n/bin/python -m pip install -q -U pip >/dev/null 2>&1; $E/$n/bin/python -m pip install -q 'reflex==0.12.0' >/dev/null 2>&1; echo "[$n] before: $(show $n)"
$E/$n/bin/python -m pip install -q --pre reflex==0.12.1a1 >/dev/null 2>&1; echo "[$n] pip install --pre reflex==0.12.1a1 (a1 control) rc=$?: $(show $n)"
n=rv-pkg-radixa1; rm -rf $E/$n; $PY -m venv $E/$n; $E/$n/bin/python -m pip install -q -U pip >/dev/null 2>&1; $E/$n/bin/python -m pip install -q --pre reflex==0.12.1a1 reflex-components-radix==0.12.1a1 reflex-base==0.12.1a1 >/dev/null 2>&1; echo "[$n] before: $(show $n)"
$E/$n/bin/python -m pip install -q -U --pre reflex >/dev/null 2>&1; echo "[$n] pip install -U --pre reflex: $(show $n)"
n=rv-pkg-radixa1-uv; rm -rf $E/$n; cd $E/..; uv --no-config venv -q --python 3.12 $E/$n; uv --no-config pip install -q --python $E/$n/bin/python --prerelease=allow reflex==0.12.1a1 reflex-components-radix==0.12.1a1 reflex-base==0.12.1a1 >/dev/null 2>&1
uv --no-config pip install -q --python $E/$n/bin/python --prerelease=allow -U reflex >/dev/null 2>&1; echo "[$n] uv pip install -U --prerelease=allow reflex: $(uv --no-config pip list --python $E/$n/bin/python 2>/dev/null | grep -E '^reflex(-base|-components-radix)? ' | tr -s ' ' | paste -sd ';' -)"
