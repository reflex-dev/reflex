#!/usr/bin/env bash
# one simulated release-from-prerelease wave in the throwaway clone: plan, materialize, commit, tag what was released
set -e
cd "$1"
out=$(uv run reflex-release plan --action release-from-prerelease 2>/dev/null)
rel=$(printf '%s\n' "$out" | sed -n 's/^releases=//p')
printf '%s\n' "$out" | grep -E '^\| `|^- ' || true
[ "$rel" = "[]" ] && { echo "nothing to release"; exit 0; }
uv run reflex-release materialize --action release-from-prerelease --releases "$rel" 2>&1 | grep -v UV_NATIVE | tail -5
git add -A && git -c user.name=sim -c user.email=sim@example.invalid commit -qm "sim wave" 
python3 -c 'import json,sys; [print(r["tag"]) for r in json.loads(sys.argv[1])]' "$rel" | while read t; do git tag "$t"; done
