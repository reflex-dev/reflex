"""Drive sharedapp with 3 browser contexts (A, B linked to a room; C never linked).

usage: drive_shared.py <url> <outdir> [label]
Checks substate sync, yields, bg tasks, unlink privacy; records ws frames per client and
greps every received frame for the other clients' private markers.
"""
import asyncio, json, os, sys, time
from playwright.async_api import async_playwright

URL, OUT = sys.argv[1], sys.argv[2]
LABEL = sys.argv[3] if len(sys.argv) > 3 else "run"
os.makedirs(OUT, exist_ok=True)
results = []
T = float(os.environ.get("CHECK_TIMEOUT", "6"))


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


class Client:
    def __init__(self, name, ctx, page):
        self.name, self.ctx, self.page = name, ctx, page
        self.frames, self.console, self.failed = [], [], []
        page.on("websocket", self._on_ws)
        page.on("console", lambda m: self.console.append(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: self.console.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: self.failed.append(f"{r.url} {r.failure}"))
        page.on("response", lambda r: r.status >= 400 and self.failed.append(f"{r.status} {r.url}"))

    def _on_ws(self, ws):
        ws.on("framereceived", lambda p: self.frames.append(("recv", time.time(), p if isinstance(p, str) else repr(p))))
        ws.on("framesent", lambda p: self.frames.append(("sent", time.time(), p if isinstance(p, str) else repr(p))))

    def recv_since(self, t0):
        return [f for f in self.frames if f[0] == "recv" and f[1] >= t0 and "delta" in f[2]]

    async def do(self, action, v=""):
        await self.page.fill(f"#in_{action}", v)
        await self.page.click(f"#btn_{action}")

    async def text(self, sel):
        if sel == "items":
            return ",".join(await self.page.locator("#items .item").all_inner_texts())
        return (await self.page.inner_text(f"#{sel}")).strip()

    async def expect(self, check, sel, want, timeout=T):
        deadline = time.time() + timeout
        got = None
        while time.time() < deadline:
            try:
                got = await self.text(sel)
            except Exception as e:  # noqa
                got = f"<err {e}>"
            if got == want:
                break
            await asyncio.sleep(0.1)
        ok = got == want
        results.append({"check": check, "client": self.name, "sel": sel, "want": want, "got": got, "ok": ok})
        log(("PASS" if ok else "FAIL"), self.name, check, sel, repr(want), "" if ok else f"got={got!r}")
        return ok

    async def expect_stays(self, check, sel, want, dur=2.0):
        t_end = time.time() + dur
        bad = None
        while time.time() < t_end:
            got = await self.text(sel)
            if got != want:
                bad = got
                break
            await asyncio.sleep(0.1)
        ok = bad is None
        results.append({"check": check, "client": self.name, "sel": sel, "want": want, "got": bad or want, "ok": ok})
        log(("PASS" if ok else "FAIL"), self.name, check, sel, "stays", repr(want), "" if ok else f"changed to {bad!r}")
        return ok


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        cl = {}
        for n in "ABC":
            ctx = await browser.new_context()
            page = await ctx.new_page()
            cl[n] = Client(n, ctx, page)
        A, B, C = cl["A"], cl["B"], cl["C"]
        room = f"room-{LABEL}-{int(time.time())}"
        for c in (A, B, C):
            await c.page.goto(URL)
            await c.expect("load", "linked", "no", timeout=60)
        # private values per client
        for c in (A, B, C):
            await c.do("set_title", f"{c.name}-PRIVTITLE")
            await c.expect("private title", "title", f"{c.name}-PRIVTITLE")
            await c.do("set_note", f"{c.name}-PRIVNOTE")
            await c.expect("private note", "note", f"{c.name}-PRIVNOTE")
            await c.do("set_secret", f"{c.name}-SECRET")
            await c.expect("secret", "secret", f"{c.name}-SECRET")
            await c.do("set_backend", f"{c.name}-PRIVBACKEND")
            await c.expect("private backend", "backend_view", f"bk:{c.name}-PRIVBACKEND")
            await c.do("add_item", f"{c.name}-PRIVITEM")
            await c.expect("private item", "items", f"{c.name}-PRIVITEM")
            await c.do("inc")
            await c.expect("private counter", "counter", "1")
        log("worker pids:", {c.name: await c.text("pid") for c in (A, B, C)})
        results.append({"check": "info: worker pid per client", "client": "*", "sel": "pid", "want": "", "got": {c.name: await c.text("pid") for c in (A, B, C)}, "ok": True})
        # A links: fresh room -> default values, substate included
        await A.do("link", room)
        await A.expect("A linked", "linked", "yes")
        await A.expect("A link shows room title", "title", "default-title")
        await A.expect("A link shows room substate note", "note", "default-note")
        await A.expect("A link shows room substate note_upper", "note_upper", "DEFAULT-NOTE")
        await A.expect("A link shows room counter", "counter", "0")
        await A.expect("A link shows room items", "items", "")
        await A.expect("A link shows room backend view", "backend_view", "bk:")
        await A.expect("A private CV view after link", "view", "A-SECRET|default-note|0")
        await A.expect("A private CV title_view after link", "title_view", "T:default-title")
        await A.do("set_title", "S-T1")
        await A.expect("A shared title", "title", "S-T1")
        await A.do("set_note", "S-N1")
        await A.expect("A shared note", "note", "S-N1")
        await A.do("add_item", "S-I1")
        await A.expect("A shared item", "items", "S-I1")
        # B links
        await B.do("link", room)
        await B.expect("B linked", "linked", "yes")
        await B.expect("B sees shared title", "title", "S-T1")
        await B.expect("B sees shared substate note", "note", "S-N1")
        await B.expect("B sees shared note_upper", "note_upper", "S-N1")
        await B.expect("B sees shared items", "items", "S-I1")
        await B.expect("B sees shared counter", "counter", "0")
        await B.expect("B private CV view", "view", "B-SECRET|S-N1|0")
        await B.expect("B private CV title_view", "title_view", "T:S-T1")
        # substate sync B -> A
        await B.do("set_note", "S-N2")
        await B.expect("B note", "note", "S-N2")
        await A.expect("A gets substate note from B", "note", "S-N2")
        await A.expect("A gets substate note_upper from B", "note_upper", "S-N2")
        await A.expect("A private CV view recomputed", "view", "A-SECRET|S-N2|0")
        await B.do("inc")
        await A.expect("A gets substate counter from B", "counter", "1")
        await A.do("inc")
        await B.expect("B gets substate counter from A", "counter", "2")
        # private-state handler writing the substate (via get_state)
        await A.do("set_note_via_priv", "S-N3")
        await B.expect("B gets note written via A's Priv.get_state", "note", "S-N3")
        # base shared var sync A -> B
        await A.do("set_title", "S-T2")
        await B.expect("B gets title", "title", "S-T2")
        await B.expect("B title_view recomputed", "title_view", "T:S-T2")
        # no-op event on linked client: B's frames
        t0 = time.time()
        await A.do("set_secret", "A-SECRET2")
        await A.expect("A secret2", "secret", "A-SECRET2")
        await asyncio.sleep(1.0)
        nb = B.recv_since(t0)
        results.append({"check": "no fan-out for event changing no shared var", "client": "B", "sel": "frames", "want": 0, "got": len(nb), "ok": len(nb) == 0, "frames": [f[2][:300] for f in nb]})
        log("B frames after A private-only event:", len(nb), [f[2][:200] for f in nb])
        # yield mid handler
        await A.do("yield_then", "Y")
        await A.expect("A sees pre-yield item live", "items", "S-I1,Y-pre", timeout=0.9)
        await B.expect("B sees post-yield title", "title", "Y-post")
        await B.expect("B sees pre-yield item", "items", "S-I1,Y-pre")
        await A.expect("A post-yield", "title", "Y-post")
        # background task from B
        await B.do("bg_add", "3")
        await A.expect("A sees bg items", "items", "S-I1,Y-pre,bg0,bg1,bg2", timeout=10)
        await B.expect("B sees bg items", "items", "S-I1,Y-pre,bg0,bg1,bg2", timeout=10)
        # page navigation while linked
        await B.page.click("#to_page2")
        await B.expect("B page2 note", "note", "S-N3")
        await A.do("set_note", "S-N4")
        await B.expect("B page2 gets note", "note", "S-N4")
        await B.page.click("#to_home")
        await B.expect("B home again title", "title", "Y-post")
        # reload B while linked
        await B.page.reload()
        await B.expect("B after reload linked", "linked", "yes", timeout=20)
        await B.expect("B after reload note", "note", "S-N4")
        await B.expect("B after reload view", "view", "B-SECRET|S-N4|2")
        # A unlinks: A's own private values come back in this event
        t_unlink = time.time()
        await A.do("unlink")
        await A.expect("A unlinked", "linked", "no")
        await A.expect("A private title back", "title", "A-PRIVTITLE")
        await A.expect("A private note back", "note", "A-PRIVNOTE")
        await A.expect("A private note_upper back", "note_upper", "A-PRIVNOTE")
        await A.expect("A private items back", "items", "A-PRIVITEM")
        await A.expect("A private counter back", "counter", "1")
        await A.expect("A private backend back", "backend_view", "bk:A-PRIVBACKEND")
        await A.expect("A view back", "view", "A-SECRET2|A-PRIVNOTE|1")
        await A.expect("A title_view back", "title_view", "T:A-PRIVTITLE")
        await B.expect_stays("B unaffected by A unlink (title)", "title", "Y-post", 1.5)
        await B.expect("B unaffected by A unlink (note)", "note", "S-N4")
        # A private change does not reach B, B change does not reach A
        await A.do("set_note", "A-PRIVNOTE-2")
        await A.expect("A private note 2", "note", "A-PRIVNOTE-2")
        await B.expect_stays("B keeps shared note", "note", "S-N4", 1.5)
        await B.do("set_note", "S-N5")
        await A.expect_stays("A keeps private note", "note", "A-PRIVNOTE-2", 1.5)
        # mod_then_unlink by B: B's write before unlink reaches... nobody else linked now; relink A first
        await A.do("link", room)
        await A.expect("A relinked note", "note", "S-N5")
        await A.expect("A relinked title", "title", "Y-post")
        await B.do("mod_then_unlink", "S-T-LAST")
        await B.expect("B mod_then_unlink -> private title", "title", "B-PRIVTITLE")
        await B.expect("B mod_then_unlink -> private note", "note", "B-PRIVNOTE")
        await A.expect("A gets write made before B's unlink", "title", "S-T-LAST")
        # A unlink_then_mod: write after unlink lands privately
        await A.do("unlink_then_mod", "A-AFTER-UNLINK")
        await A.expect("A unlink_then_mod title", "title", "A-AFTER-UNLINK")
        await A.expect("A unlink_then_mod note kept", "note", "A-PRIVNOTE-2")
        # relink B and check the room did not take A's post-unlink write
        await B.do("link", room)
        await B.expect("room title not clobbered by A post-unlink write", "title", "S-T-LAST")
        await B.expect("room note", "note", "S-N5")
        # A reload: private values persist
        await A.page.reload()
        await A.expect("A reload unlinked", "linked", "no", timeout=20)
        await A.expect("A reload private title", "title", "A-AFTER-UNLINK")
        await A.expect("A reload private note", "note", "A-PRIVNOTE-2")
        # C not linked yet
        await C.expect("C title private", "title", "C-PRIVTITLE")
        await C.expect("C note private", "note", "C-PRIVNOTE")
        await C.expect("C items private", "items", "C-PRIVITEM")
        # room switch: A links R1 (with B), then links R2 without unlinking
        room2 = room + "-two"
        await A.do("link", room)
        await A.expect("A relink R1 title", "title", "S-T-LAST")
        await A.do("link", room2)
        await A.expect("A switched to R2 title", "title", "default-title")
        await A.expect("A switched to R2 note", "note", "default-note")
        await A.expect("A switched to R2 items", "items", "")
        await A.do("set_note", "R2-NOTE")
        await B.expect_stays("B (R1) does not get R2 note", "note", "S-N5", 1.5)
        await B.do("set_note", "S-N6")
        await A.expect_stays("A (R2) does not get R1 note", "note", "R2-NOTE", 1.5)
        await C.do("link", room2)
        await C.expect("C linked R2 note", "note", "R2-NOTE")
        await A.do("unlink")
        await A.expect("A unlink from R2 -> private title", "title", "A-AFTER-UNLINK")
        await A.expect("A unlink from R2 -> private note", "note", "A-PRIVNOTE-2")
        await C.do("set_title", "R2-T")
        await A.expect_stays("A (unlinked) does not get R2 title", "title", "A-AFTER-UNLINK", 1.5)
        await B.expect("B still R1", "title", "S-T-LAST")
        await C.do("unlink")
        await C.expect("C unlink -> private title", "title", "C-PRIVTITLE")
        await C.expect("C unlink -> private note", "note", "C-PRIVNOTE")
        await C.expect("C unlink -> private items", "items", "C-PRIVITEM")
        await asyncio.sleep(1)
        for c in (A, B, C):
            await c.page.screenshot(path=f"{OUT}/{c.name}.png", full_page=True)
        # privacy: no other client's private marker in any received frame
        markers = {n: [f"{n}-PRIVTITLE", f"{n}-PRIVNOTE", f"{n}-SECRET", f"{n}-PRIVBACKEND", f"{n}-PRIVITEM", f"{n}-AFTER-UNLINK"] for n in "ABC"}
        for c in (A, B, C):
            leaks = []
            for d, ts, payload in c.frames:
                if d != "recv":
                    continue
                for other, ms in markers.items():
                    if other == c.name:
                        continue
                    for m in ms:
                        if m in payload:
                            leaks.append((m, payload[:400]))
            results.append({"check": "privacy: no other client's private marker in received ws frames", "client": c.name, "sel": "frames", "want": 0, "got": len(leaks), "ok": not leaks, "leaks": leaks[:10]})
            log("privacy", c.name, "leaks:", len(leaks), leaks[:3])
            # backend var never sent to any browser
            bk = [p[:300] for d, ts, p in c.frames if d == "recv" and "_backend_secret" in p]
            results.append({"check": "backend var name never sent", "client": c.name, "sel": "frames", "want": 0, "got": len(bk), "ok": not bk})
        for c in (A, B, C):
            with open(f"{OUT}/frames-{c.name}.jsonl", "w") as f:
                for fr in c.frames:
                    f.write(json.dumps(fr) + "\n")
            with open(f"{OUT}/console-{c.name}.txt", "w") as f:
                f.write("\n".join(c.console) + "\n--- failed/4xx ---\n" + "\n".join(c.failed))
        await browser.close()
    n_ok = sum(r["ok"] for r in results)
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(results, f, indent=1)
    log(f"SUMMARY {LABEL}: {n_ok}/{len(results)} pass")
    for r in results:
        if not r["ok"]:
            log("  FAILED:", r["client"], r["check"], "want", repr(r["want"]), "got", repr(r["got"])[:300])


asyncio.run(main())
