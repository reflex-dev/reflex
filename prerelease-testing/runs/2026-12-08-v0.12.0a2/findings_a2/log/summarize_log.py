"""Summarize one logging run dir: terminal lines per marker/level, JSON key sets, user log files.

usage: python3 -I summarize_log.py <run_dir>
"""
import collections
import json
import pathlib
import re
import sys

d = pathlib.Path(sys.argv[1])
term = (d / "terminal.log").read_text(errors="replace").splitlines()
print(f"== {d}")
print("  drive:", (d / "drive.txt").read_text().strip().replace("\n", " | ")[:400])
markers = collections.Counter()
for line in term:
    for m in re.findall(r"(MYAPP-\w+|RXPLUG-\w+)", line):
        markers[m] += 1
print("  terminal markers:", dict(sorted(markers.items())))
prefixes = collections.Counter(m.group(1) for line in term if (m := re.match(r"^(Debug|Info|Warning|Error|Success|DeprecationWarning|Critical):", line)))
print("  terminal level prefixes:", dict(prefixes))
js, non = [], []
for line in term:
    s = line.strip()
    if s.startswith("{"):
        try:
            js.append(json.loads(s))
            continue
        except ValueError:
            pass
    if s:
        non.append(s)
if js:
    keys = collections.defaultdict(set)
    levels = collections.Counter()
    for r in js:
        keys[r.get("logger")].add(tuple(sorted(r)))
        levels[r.get("level")] += 1
    print(f"  json lines: {len(js)}, non-json lines: {len(non)}; levels {dict(levels)}")
    for lg, ks in sorted(keys.items(), key=lambda kv: str(kv[0])):
        for k in ks:
            print(f"    logger={lg}: keys={list(k)}")
    for r in js:
        if "RXPLUG" in r.get("message", ""):
            print("    sample RXPLUG record:", json.dumps(r)[:400])
            break
    for r in js:
        if "MYAPP" in r.get("message", ""):
            print("    sample MYAPP record in reflex json stream:", json.dumps(r)[:300])
            break
    if non:
        print("    first non-json lines:", non[:4])
for f in ("myapp.log", "user_reflex.log", "root.log", "user_reflex_cfg.log"):
    p = d / f
    if not p.exists():
        print(f"  {f}: MISSING")
        continue
    lines = p.read_text(errors="replace").splitlines()
    c = collections.Counter()
    lv = collections.Counter()
    for line in lines:
        parts = line.split(" ", 3)
        if len(parts) >= 3:
            lv[(parts[1].split(".")[0], parts[2])] += 1
        for m in re.findall(r"(MYAPP-\w+|RXPLUG-\w+)", line):
            c[m] += 1
    print(f"  {f}: {len(lines)} lines; markers {dict(sorted(c.items()))}; (logger-root, level) {dict(sorted(lv.items()))}")
