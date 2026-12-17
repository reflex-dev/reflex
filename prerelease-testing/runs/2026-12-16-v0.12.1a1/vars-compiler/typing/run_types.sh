#!/bin/bash
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
cd "$(dirname "$0")"
for v in vars-compiler-new vars-compiler-prev; do
  $SB/envs/$v/bin/pyright --pythonpath $SB/envs/$v/bin/python sample.py > pyright-$v.txt 2>&1; echo "$v pyright: $(tail -1 pyright-$v.txt)"
  $SB/envs/$v/bin/python -I -m mypy --no-incremental --cache-dir /dev/null --python-executable $SB/envs/$v/bin/python sample.py > mypy-$v.txt 2>&1; echo "$v mypy: $(tail -1 mypy-$v.txt)"
done
