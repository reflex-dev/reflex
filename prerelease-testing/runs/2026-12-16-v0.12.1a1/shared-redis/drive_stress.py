"""#8224 stress: A toggles link/unlink while B adds items and C edits the substate, all on one room.
usage: drive_stress.py <url> <outdir> <label>. Invariants at the end: A's private values intact, the room holds
exactly B's items and C's last note, no private marker of A in B/C frames (or of B/C in A's)."""
import asyncio, json, os, sys, time
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "drive_shared.py")).read()
src = src.split("async def main():")[0].replace("URL, OUT = sys.argv[1], sys.argv[2]", "URL, OUT = sys.argv[1], sys.argv[2]")
exec(compile(src, "drive_shared_head", "exec"))
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        cl = {}
        for n in "ABC":
            ctx = await browser.new_context(); page = await ctx.new_page(); cl[n] = Client(n, ctx, page)
        A, B, C = cl["A"], cl["B"], cl["C"]
        room = f"stress-{LABEL}-{int(time.time())}"
        for c in (A, B, C):
            await c.page.goto(URL); await c.expect("load", "linked", "no", timeout=60)
            await c.do("set_title", f"{c.name}-PRIVTITLE"); await c.expect("t", "title", f"{c.name}-PRIVTITLE")
            await c.do("set_note", f"{c.name}-PRIVNOTE"); await c.expect("n", "note", f"{c.name}-PRIVNOTE")
            await c.do("add_item", f"{c.name}-PRIVITEM"); await c.expect("i", "items", f"{c.name}-PRIVITEM")
        await B.do("link", room); await B.expect("B linked", "linked", "yes")
        await C.do("link", room); await C.expect("C linked", "linked", "yes")
        async def toggler():
            for i in range(8):
                await A.do("link", room); await asyncio.sleep(0.15)
                await A.do("unlink"); await asyncio.sleep(0.15)
        async def adder():
            for i in range(20):
                await B.do("add_item", f"B{i:02d}"); await asyncio.sleep(0.08)
        async def noter():
            for i in range(20):
                await C.do("set_note", f"CN{i:02d}"); await asyncio.sleep(0.08)
        await asyncio.gather(toggler(), adder(), noter())
        want_items = ",".join(f"B{i:02d}" for i in range(20))
        await A.expect("A ends unlinked", "linked", "no", timeout=15)
        await A.expect("A private title intact", "title", "A-PRIVTITLE")
        await A.expect("A private note intact", "note", "A-PRIVNOTE")
        await A.expect("A private items intact", "items", "A-PRIVITEM")
        await B.expect("room items = B's 20", "items", want_items, timeout=15)
        await C.expect("C sees room items", "items", want_items, timeout=15)
        await B.expect("room note = C's last", "note", "CN19", timeout=15)
        await B.expect("room title untouched", "title", "default-title")
        await A.page.reload(); await A.expect("A reload unlinked", "linked", "no", timeout=20)
        await A.expect("A reload private note", "note", "A-PRIVNOTE")
        await A.do("link", room)
        await A.expect("A relink sees room items", "items", want_items)
        await A.expect("A relink sees note", "note", "CN19")
        await A.do("unlink"); await A.expect("A unlink again private items", "items", "A-PRIVITEM")
        markers = {n: [f"{n}-PRIVTITLE", f"{n}-PRIVNOTE", f"{n}-PRIVITEM"] for n in "ABC"}
        for c in (A, B, C):
            leaks = [(m, pl[:300]) for d, ts, pl in c.frames if d == "recv" for o, ms in markers.items() if o != c.name for m in ms if m in pl]
            results.append({"check": "privacy", "client": c.name, "sel": "frames", "want": 0, "got": len(leaks), "ok": not leaks, "leaks": leaks[:5]})
            log("privacy", c.name, len(leaks), leaks[:2])
            with open(f"{OUT}/console-{c.name}.txt", "w") as f:
                f.write("\n".join(c.console) + "\n--- failed/4xx ---\n" + "\n".join(c.failed))
        await browser.close()
    json.dump(results, open(f"{OUT}/results.json", "w"), indent=1)
    log(f"SUMMARY {LABEL}: {sum(r['ok'] for r in results)}/{len(results)} pass")
    for r in results:
        if not r["ok"]:
            log("  FAILED:", r["client"], r["check"], "want", repr(r["want"]), "got", repr(r["got"])[:300])

asyncio.run(main())
