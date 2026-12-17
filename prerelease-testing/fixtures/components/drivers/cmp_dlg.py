"""Compare one drive_dlg2.py run, cell by cell, with a column of the recorded matrix (expected/dlg-table-*.md).

usage: cmp_dlg.py <expected-table.md> "<column header, e.g. a2-dev no-preference>" <run.json>
Prints one DIFF line per case whose cell differs (or is missing on either side), the run's other console lines, and
RESULT <same>/<total>. Exit status 1 when anything differs.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # works under python -I too
from table_dlg2 import cell, other_console

table, column, run_path = sys.argv[1:4]
rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in open(table) if line.startswith("| ")]
header, body = rows[0], [r for r in rows[1:] if not set(r[0]) <= {"-"}]
col = header.index(column)
expected = {r[0]: r[col] for r in body}
run = json.load(open(run_path))
got = {x["case"]: cell(x) for x in run["results"]}
diffs = [(c, expected.get(c, "missing"), got.get(c, "missing")) for c in sorted(set(expected) | set(got)) if expected.get(c) != got.get(c)]
for c, e, g in diffs:
    print(f"DIFF {c}: expected {e!r}, got {g!r}")
print(f"other console: {other_console(run)}")
print(f"RESULT {run['label']} {run['motion']} vs '{column}': {len(expected) - len(diffs)}/{len(expected)} same")
sys.exit(1 if diffs else 0)
