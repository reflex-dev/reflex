#!/usr/bin/env bash
# copy app source $1 (e.g. gc) into run copies $1-<tag> for each tag given (keeps each copy's .web)
W=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/guide_claims_a2
src=$1; shift
for t in "$@"; do mkdir -p $W/$src-$t; (cd $W/$src && tar cf - --exclude .web --exclude __pycache__ --exclude .states .) | (cd $W/$src-$t && tar xf -); done
