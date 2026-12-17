"""Compare two d_urls.py JSON outputs button by button. usage: cmp.py a.json b.json"""
import json, sys, re
a, b = (json.load(open(f)) for f in sys.argv[1:3])
def norm(v):
    s = json.dumps(v, sort_keys=True)
    return re.sub(r"blob:[^\"]+", "blob:<id>", s)
for k in a:
    ra, rb = a[k], b.get(k, {})
    diffs = [f for f in ("event", "downloads", "url_after", "console", "bad", "cs", "clipboard", "toast", "uploaded", "body", "driver_error", "upload_resp", "seen") if norm(ra.get(f)) != norm(rb.get(f))]
    print(("SAME " if not diffs else "DIFF ") + k)
    for f in diffs:
        print(f"   {f}:\n     A: {norm(ra.get(f))[:700]}\n     B: {norm(rb.get(f))[:700]}")
