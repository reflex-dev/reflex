import json, sys
labs = sys.argv[2:]
d = sys.argv[1]
data = {l: json.load(open(f"{d}/toast-{l}.json")) for l in labs}
steps = [s["step"] for s in data[labs[0]]["steps"]]
def fmt(ts, full):
    out = []
    for t in ts:
        x = f"[{t['type']}] T={t['title']!r} D={t['desc']!r}"
        if full: x += f" top={t['on_top']} parent={t['section_parent']} bg={t['bg']} color={t['color']} theme={t['theme']}"
        out.append(x)
    return "; ".join(out) or "(none)"
for st in steps:
    full = st in ("dialog", "alert", "alert-action", "light-mode", "dark-mode", "t-plain-1")
    print(f"== {st}")
    for l in labs:
        s = next(s for s in data[l]["steps"] if s["step"] == st)
        print(f"   {l:14} {fmt(s['toasts'], full)}")
for l in labs:
    print(l, "ALERTS", data[l]["alerts"])
    print(l, "CONSOLE", [c for c in data[l]["console"] if not any(k in c for k in ("Hey developer", "[vite]", "DevTools"))])
