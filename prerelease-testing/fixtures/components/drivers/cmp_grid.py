"""Compare a drive_grid.py result with the recorded one (expected/grid-<version>-<mode>.json), key by key.

usage: cmp_grid.py <expected.json> <run.json>
Ignores `label` and `console`, and `moment.fromnow` (relative to today: "3 years ago" until about September 2027).
Prints one DIFF line per differing key and RESULT <same>/<total>; exit status 1 when anything differs.
"""
import json
import sys

exp, got = (json.load(open(p)) for p in sys.argv[1:3])
for d in (exp, got):
    d.pop("label", None), d.pop("console", None)
    d.get("moment", {}).pop("fromnow", None)
keys = sorted(set(exp) | set(got))
diffs = [k for k in keys if exp.get(k) != got.get(k)]
for k in diffs:
    print(f"DIFF {k}: expected {json.dumps(exp.get(k))}, got {json.dumps(got.get(k))}")
print(f"RESULT {sys.argv[2]}: {len(keys) - len(diffs)}/{len(keys)} keys same")
sys.exit(1 if diffs else 0)
