"""compare two drive_guideapp JSON outputs; prints differing leaf values. usage: cmp.py a.json b.json"""
import json, sys
a, b = (json.load(open(f))["pages"] for f in sys.argv[1:3])
skip = {"console", "http_errors"}
def walk(x, y, path):
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y)):
            if k in skip: continue
            walk(x.get(k), y.get(k), path + [k])
    elif x != y:
        print("/".join(map(str, path)), "|", json.dumps(x, ensure_ascii=False)[:200], "|", json.dumps(y, ensure_ascii=False)[:200])
walk(a, b, [])
