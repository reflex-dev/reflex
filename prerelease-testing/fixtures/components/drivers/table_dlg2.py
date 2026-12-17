"""Table of drive_dlg2.py outputs: SUBMIT|- / open|closed / W<n> (deprecation warnings) / note (on_click ran).

usage: table_dlg2.py <json> [<json> ...]
"""
import json
import sys


def cell(x):
    """One table cell for a drive_dlg2.py case result (None: the case is missing from that run)."""
    if x is None:
        return "n/a"
    s = ("SUBMIT" if x["submitted"] else "-") + "/" + ("open" if x["dialog_open_after"] else "closed")
    if any(l.startswith("click:") for l in x["log"]):
        s += "+note"
    if x.get("deprecation_warns"):
        s += f" W{x['deprecation_warns']}"
    if x["dialog_open_after"] and x.get("validation"):
        s += " (validation msg)"
    return s


def other_console(run):
    """Console lines of a run apart from the known dev noise and the expected deprecation warning."""
    return sorted({m for m in run["console"] if not any(k in m for k in ("Hey developer", "React DevTools", "DeprecationWarning: A button without a type"))})


if __name__ == "__main__":
    runs = [json.load(open(f)) for f in sys.argv[1:]]
    cols = [f"{r['label']} {r['motion']}" for r in runs]
    cases = []
    for r in runs:
        for x in r["results"]:
            if x["case"] not in cases:
                cases.append(x["case"])
    print("| case | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 1) + "|")
    for c in cases:
        row = [cell(next((x for x in r["results"] if x["case"] == c), None)) for r in runs]
        print(f"| {c} | " + " | ".join(row) + " |")
    for r in runs:
        print(f"\n{r['label']} {r['motion']} other console: {other_console(r)}")
