"""EVT-04 re-verify: N browser contexts each start a bg progress loop (5 deltas) + 5 concurrent bg counters (100).
usage: drive_evt04.py <url> <n> <out.json>"""
import asyncio, json, sys, time
from playwright.async_api import async_playwright
URL, N, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pages, cons = [], []
        for i in range(N):
            ctx = await b.new_context(); pg = await ctx.new_page()
            pg.on("console", lambda m, i=i: m.type in ("error", "warning") and cons.append(f"{i} {m.type}: {m.text}"))
            await pg.goto(URL + "evt/"); await pg.wait_for_selector("#ev_start"); pages.append(pg)
        await asyncio.sleep(1.5)
        t0 = time.time()
        await asyncio.gather(*(pg.click("#ev_start") for pg in pages))
        res = []
        for i, pg in enumerate(pages):
            ok = False
            while time.time() - t0 < 20:
                pr, ct = await pg.inner_text("#ev_progress"), await pg.inner_text("#ev_counter")
                if pr == "5" and ct == "100":
                    ok = True; break
                await asyncio.sleep(0.1)
            res.append({"tab": i, "ok": ok, "progress": pr, "counter": ct, "pids": await pg.inner_text("#ev_pids"), "t": round(time.time() - t0, 2)})
        await b.close()
    summ = {"ok": sum(r["ok"] for r in res), "n": N, "tabs": res, "console": cons, "distinct_worker_pids": sorted({p for r in res for p in r["pids"].split(",") if p})}
    json.dump(summ, open(OUT, "w"), indent=1)
    print(json.dumps(summ)[:1500])

asyncio.run(main())
