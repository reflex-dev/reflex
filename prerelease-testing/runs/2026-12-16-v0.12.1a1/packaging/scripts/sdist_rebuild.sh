#!/usr/bin/env bash
# usage: sdist_rebuild.sh <mode: uv-allow|uv-default|pip-pre> ; rebuilds each changed sdist in a throwaway venv+cache, counts .pyi vs wheel
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/packaging; MODE=$1; cd $SB
for spec in reflex-components-core:0.12.1a1:reflex_components_core reflex-components-radix:0.12.1a1:reflex_components_radix reflex-components-sonner:0.10.2a1:reflex_components_sonner reflex-components-dataeditor:0.10.3a1:reflex_components_dataeditor reflex-components-plotly:0.11.1a1:reflex_components_plotly reflex-base:0.12.1a1:reflex_base; do
  IFS=: read pkg ver mod <<<"$spec"
  V=$W/tmp/sdist-$MODE-$pkg; CACHE=$W/tmp/uvcache-$MODE-$pkg; rm -rf $V $CACHE
  uv --no-config venv -q --python 3.12 $V
  case $MODE in
    uv-allow) UV_CACHE_DIR=$CACHE uv --no-config pip install -q --python $V/bin/python --prerelease=allow --no-binary $pkg "$pkg==$ver" > $W/logs/sdist-$MODE-$pkg.log 2>&1 ;;
    uv-default) UV_CACHE_DIR=$CACHE uv --no-config pip install -q --python $V/bin/python --no-binary $pkg "$pkg==$ver" > $W/logs/sdist-$MODE-$pkg.log 2>&1 ;;
    pip-pre) UV_CACHE_DIR=$CACHE uv --no-config pip install -q --python $V/bin/python pip >/dev/null 2>&1; PIP_CACHE_DIR=$CACHE/pip $V/bin/python -m pip install -q --pre --no-binary $pkg "$pkg==$ver" > $W/logs/sdist-$MODE-$pkg.log 2>&1 ;;
  esac
  rc=$?
  SP=$(echo $V/lib/python3.*/site-packages)
  n=$(find $SP/$mod -name '*.pyi' 2>/dev/null | wc -l | tr -d ' ')
  nfiles=$(find $SP/$mod -type f -not -name '*.pyc' 2>/dev/null | wc -l | tr -d ' ')
  wn=$(unzip -l $W/dl/${mod}-${ver}-py3-none-any.whl | grep -c '\.pyi$')
  wfiles=$(unzip -Z1 $W/dl/${mod}-${ver}-py3-none-any.whl | grep "^$mod/" | grep -vc '/$')
  echo "$MODE $pkg==$ver rc=$rc built_pyi=$n wheel_pyi=$wn built_files=$nfiles wheel_files=$wfiles installed_ver=$($V/bin/python -I -c "import importlib.metadata as m;print(m.version('$pkg'))")"
  (cd $SP && find $mod -type f -not -name '*.pyc' | sort) > $W/tmp/files-$MODE-$pkg.txt
  unzip -Z1 $W/dl/${mod}-${ver}-py3-none-any.whl | grep "^$mod/" | grep -v '/$' | sort > $W/tmp/files-wheel-$pkg.txt
  diff $W/tmp/files-wheel-$pkg.txt $W/tmp/files-$MODE-$pkg.txt > $W/tmp/files-diff-$MODE-$pkg.txt && echo "  file list identical" || { echo "  file list DIFF:"; head -20 $W/tmp/files-diff-$MODE-$pkg.txt; }
done
