"""/mount (#8242), /filtered (EVT-06), /co (#8276). FP, TAG, EVLOCK_OUT."""
import json, os, time
from drv import *

TAG = os.environ.get("TAG", "new")
NOLOCKS = "Object.defineProperty(Navigator.prototype, 'locks', { get: () => undefined, configurable: true });"
MLOG = os.path.join(os.environ["EVLOCK_OUT"], "mount.log")
res = {}


def mlines(n0=0):
    return [json.loads(l) for l in open(MLOG).read().splitlines()][n0:] if os.path.exists(MLOG) else []


with sync_playwright() as p:
    b = launch(p)
    rec = Rec()

    def two_tabs(label, nolocks, rounds=6):
        """Cold context (no cookie), two tabs opened at the same instant; each must show its own mount and load."""
        rows = []
        for r in range(rounds):
            ctx = b.new_context()
            if nolocks:
                ctx.add_init_script(NOLOCKS)
            n0 = len(mlines())
            pgs = [ctx.new_page() for _ in range(2)]
            for i, pg in enumerate(pgs):
                rec.attach(pg, f"{label}{r}.{i}")
            # start both navigations without waiting for either
            for pg in pgs:
                pg.evaluate("u => { window.location.href = u; }", BASE + "/mount")
            time.sleep(4.5)
            row = {"locks_present": [pg.evaluate("() => typeof navigator.locks") for pg in pgs]}
            row["mounts"] = [txt(pg, "#mounts") for pg in pgs]
            row["loads"] = [txt(pg, "#loads") for pg in pgs]
            toks = [txt(pg, "#tok") for pg in pgs]
            row["distinct_tokens"] = len(set(toks)) == 2 and all(toks)
            for pg in pgs:
                pg.click("#poke")
            time.sleep(0.8)
            row["poke"] = [txt(pg, "#note") for pg in pgs]
            srv = mlines(n0)
            row["server_mounted_events"] = sum(1 for l in srv if l["what"] == "mounted")
            row["server_tokens_mounted"] = len({l["tok"] for l in srv if l["what"] == "mounted"})
            row["ok"] = row["mounts"] == ["1", "1"] and row["loads"] == ["1", "1"]
            rows.append(row)
            ctx.close()
        return {"all_ok": all(r["ok"] for r in rows), "rows": rows}

    res["two cold tabs, Web Locks present"] = two_tabs("L", False, rounds=4)
    res["two cold tabs, navigator.locks removed"] = two_tabs("N", True, rounds=8)

    # EVT-06
    ctx = b.new_context(); page = ctx.new_page(); rec.attach(page, "filtered")
    page.goto(BASE + "/filtered"); wait_hydrated(page)
    f = {"initial secret (withheld)": txt(page, "#secret")}
    page.click("#tick"); page.wait_for_timeout(500)
    f["after tick (still withheld)"] = [txt(page, "#ticks"), txt(page, "#secret")]
    page.click("#open"); page.wait_for_timeout(700)
    f["after open_gate (must be secret-1)"] = [txt(page, "#gate"), txt(page, "#secret")]
    page.click("#close"); page.wait_for_timeout(400); page.click("#tick"); page.click("#tick"); page.wait_for_timeout(500)
    f["closed, 2 more ticks (secret stays secret-1)"] = [txt(page, "#ticks"), txt(page, "#secret")]
    page.click("#open"); page.wait_for_timeout(700)
    f["reopen (must be secret-3)"] = txt(page, "#secret")
    res["EVT-06"] = f
    ctx.close()

    # #8276
    ctx = b.new_context(); page = ctx.new_page(); rec.attach(page, "co")
    page.goto(BASE + "/co"); wait_hydrated(page)

    def co():
        return [txt(page, "#n"), txt(page, "#a"), txt(page, "#b"), txt(page, "#c"), txt(page, "#msg")]

    c = {"initial": co()}
    for btn in ["forgot_return", "forgot_yield", "bump", "arm", "bump", "disarm", "do_repr", "set7", "bump", "forgot_return", "bump"]:
        page.click(f"#{btn}"); page.wait_for_timeout(700)
        c.setdefault("steps", []).append((btn, co(), page.evaluate("() => [...document.querySelectorAll('[data-sonner-toast]')].map(t => t.innerText.slice(0, 80))")))
    res["co"] = c
    ctx.close()
    res["_capture"] = rec.summary()
    b.close()
out(f"misc-{TAG}.json", res)
for k, v in res.items():
    print(k, "=>", json.dumps(v)[:1500])
