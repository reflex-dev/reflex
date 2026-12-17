"""usage: drive_str.py <base_url> <out.json> [shot.png]; compares rendered string ops with Python."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from corpus import REPL_NEW, PyH, cases
from playwright.sync_api import sync_playwright

base, out = sys.argv[1], sys.argv[2]
shot = sys.argv[3] if len(sys.argv) > 3 else None
exp = {cid: op(inp, PyH) for cid, inp, op in cases()}
console, failed = [], []
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.on("console", lambda m: console.append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
    pg.on("requestfailed", lambda r: failed.append(f"{r.url} {r.failure}"))
    pg.on("response", lambda r: r.status >= 400 and failed.append(f"{r.status} {r.url}"))
    pg.goto(base, wait_until="networkidle")
    pg.wait_for_selector("#C-clicks", timeout=60000)
    time.sleep(2)
    got = pg.eval_on_selector_all("[data-case]", "els => els.map(e => [e.dataset.kind, e.dataset.case, e.textContent])")
    pg.click("#bump"); time.sleep(1.5)
    after = pg.eval_on_selector_all("[data-kind=V]", "els => els.map(e => [e.dataset.case, e.textContent])")
    clicks = pg.text_content("#C-clicks")
    if shot: pg.screenshot(path=shot, full_page=False)
    ua = pg.evaluate("navigator.userAgent")
    b.close()
res = {"ua": ua, "console": console, "failed": failed, "mismatch": [], "n": 0, "other": {}, "clicks": clicks}
for kind, cid, text in got:
    if kind in ("L", "S"):
        res["n"] += 1
        if text != exp[cid]:
            res["mismatch"].append({"kind": kind, "case": cid, "input": next(c[1] for c in cases() if c[0] == cid), "python": exp[cid], "browser": text})
    elif kind == "V":
        j = int(cid.removeprefix("replvar"))
        e = "a {p} b {p} c".replace("{p}", REPL_NEW[j])
        res["n"] += 1
        if text != e:
            res["mismatch"].append({"kind": kind, "case": cid, "python": e, "browser": text})
    else:
        res["other"][cid] = text
for cid, text in after:
    j = int(cid.removeprefix("replvar"))
    e = "a {p} b {p} c1".replace("{p}", REPL_NEW[j])
    if text != e:
        res["mismatch"].append({"kind": "V-after-click", "case": cid, "python": e, "browser": text})
json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)
print(f"checked={res['n']} mismatches={len(res['mismatch'])} clicks={clicks} console={len(console)} failed={len(failed)}")
for m in res["mismatch"]:
    print(" ", json.dumps(m, ensure_ascii=True))
print("other:", json.dumps(res["other"], ensure_ascii=True))
for c in console: print("  console:", c[:300])
for f in failed: print("  failed:", f[:300])
