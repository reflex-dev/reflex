#!/usr/bin/env bash
# packaging/pip_upgrades.sh : 1210/F-002 (PKG-05), stock pip from a previous-final environment.
# Each case builds a fresh `python -m venv` with a current pip, installs reflex==$BASE_VERSION (which brings that era's
# leaf packages), then upgrades the way a user does, and prints the reflex packages before / after plus `pip check`:
#   upg    pip install -U $PRE reflex                 (the leaves must move to the train's versions)
#   pin    pip install $PRE reflex==$NEW_VERSION
#   ctrl   pip install --pre reflex==$CTRL_VERSION    (only when CTRL_VERSION is set; positive control, e.g. 0.12.1a1)
# PRE defaults to --pre when NEW_VERSION is a pre-release. PY picks the interpreter (default python3.12).
# Venvs: $SB/envs/$VENV_PREFIX-pip-{upg,pin,ctrl}, rebuilt on every run.
set -u; . "$(dirname "$0")/../bin/env.sh"
PY=${PY:-python3.12}; E=$SB/envs; N=$VENV_PREFIX-pip
case "$NEW_VERSION" in *a*|*b*|*rc*|*dev*) : "${PRE:=--pre}";; *) : "${PRE:=}";; esac
show() { $E/$1/bin/python -m pip list 2>/dev/null | grep -iE '^(reflex|reflex-base|reflex-components-(core|radix|sonner|dataeditor|plotly)|reflex-hosting-cli) ' | tr -s ' ' | paste -sd ';' -; }
base() { rm -rf $E/$1; $PY -m venv $E/$1 && $E/$1/bin/python -m pip install -q -U pip > /dev/null 2>&1 \
  && $E/$1/bin/python -m pip install -q "reflex==$BASE_VERSION" > /dev/null 2>&1; echo "[$1] before: $(show $1)"; }
run() {  # run <venv> <pip install args...>
  local v=$1; shift
  $E/$v/bin/python -m pip install -q "$@" > /dev/null 2> $E/$v.err; echo "[$v] pip install $* rc=$?"
  echo "[$v] after:  $(show $v)"; echo "[$v] $($E/$v/bin/python -m pip check 2>&1 | tail -1)"
}
echo "base reflex==$BASE_VERSION, new $NEW_VERSION, PRE='$PRE', $($PY --version)"
base $N-upg && run $N-upg -U $PRE reflex
base $N-pin && run $N-pin $PRE "reflex==$NEW_VERSION"
[ -n "${CTRL_VERSION:-}" ] && base $N-ctrl && run $N-ctrl --pre "reflex==$CTRL_VERSION"
exit 0
