"""Merge dlg driver JSON outputs into a markdown comparison table."""
import json, sys, glob, os
d = sys.argv[1]
cols = [("prev","dev","no-preference"),("new","dev","no-preference"),("prev","dev","reduce"),("new","dev","reduce"),("new","prod","no-preference"),("new","prod","reduce")]
data = {}
order = []
for lab, mode, mot in cols:
    for f in glob.glob(f"{d}/dlg-{lab}-{mode}-*{mot}.json"):
        for r in json.load(open(f))["results"]:
            if r["case"] not in order: order.append(r["case"])
            subs = [x for x in r["log"] if x.startswith("submit")]
            cell = ("SUBMIT" if subs else "-") + ("/open" if r["dialog_open_after"] else "/closed")
            if r.get("validation"): cell += " (validation msg)"
            data[(r["case"], lab, mode, mot)] = cell
print("| case | " + " | ".join(f"{l} {m} {mo}" for l,m,mo in cols) + " |")
print("|---" * (len(cols)+1) + "|")
for c in order:
    cells = [data.get((c,)+k, "n/a") for k in cols]
    flag = " **CHANGED**" if cells[0] != cells[1] else ""
    print(f"| {c}{flag} | " + " | ".join(cells) + " |")
