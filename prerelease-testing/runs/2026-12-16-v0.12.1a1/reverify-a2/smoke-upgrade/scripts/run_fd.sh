#!/usr/bin/env bash
export SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
export W=$SB/rv/smoke/upgrade NEW=a2 PREV=prev VENV_PREFIX=rv-smoke-up FP=4220 BP=9220
cd $SB && bash $W/up/bin/build_base_venvs.sh fd:form-designer && bash $W/up/bin/seq_fd.sh && bash $W/up/bin/fd_newfull.sh
