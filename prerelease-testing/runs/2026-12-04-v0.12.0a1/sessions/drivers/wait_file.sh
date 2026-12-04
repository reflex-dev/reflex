#!/usr/bin/env bash
# wait_file.sh <path> [timeout_s]
for i in $(seq 1 $(( ${2:-120} * 2 ))); do [ -e "$1" ] && exit 0; sleep 0.5; done; echo "timeout waiting $1"; exit 1
