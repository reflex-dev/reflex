"""#8138: kill -9 Redis mid-session (prod app), restart it after GAP s, watch the user's events.

usage: drive_redis_restart.py <url> <outdir> <gap_s> <label>
Redis 8198 is owned by this script (AOF on, appendfsync always, dir $RDIR); its pid file is $RPID.
"""
import asyncio, json, os, signal, subprocess, sys, time
from playwright.async_api import async_playwright

URL, OUT, GAP, LABEL = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
PORT = 8198
RDIR, RPID = os.environ["RDIR"], os.environ["RPID"]
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
events = []


def log(*a):
    msg = f"[{time.time()-T0:6.2f}] " + " ".join(str(x) for x in a)
    print(msg, flush=True)
    events.append(msg)


def start_redis():
    p = subprocess.Popen(["redis-server", "--port", str(PORT), "--bind", "127.0.0.1", "--save", "", "--appendonly", "yes",
                          "--appendfsync", "always", "--dir", RDIR], stdout=open(f"{RDIR}/redis.log", "a"), stderr=subprocess.STDOUT,
                         start_new_session=True)
    open(RPID, "w").write(str(p.pid))
    for _ in range(100):
        if subprocess.run(["redis-cli", "-p", str(PORT), "ping"], capture_output=True, text=True).stdout.strip() == "PONG":
            return p
        time.sleep(0.05)
    raise RuntimeError("redis did not come back")


def kill_redis():
    pid = int(open(RPID).read())
    os.killpg(pid, signal.SIGKILL)


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context()
        page = await ctx.new_page()
        console, failed, frames = [], [], []
        page.on("console", lambda m: console.append(f"[{time.time()-T0:6.2f}] {m.type}: {m.text}"))
        page.on("pageerror", lambda e: console.append(f"[{time.time()-T0:6.2f}] pageerror: {e}"))
        page.on("response", lambda r: r.status >= 400 and failed.append(f"{r.status} {r.url}"))
        page.on("websocket", lambda ws: (ws.on("framereceived", lambda d: frames.append((round(time.time()-T0, 2), "recv", str(d)[:300]))),
                                         ws.on("framesent", lambda d: frames.append((round(time.time()-T0, 2), "sent", str(d)[:300]))),
                                         ws.on("close", lambda _: frames.append((round(time.time()-T0, 2), "CLOSE", "")))))
        await page.goto(URL + "redis")
        await page.wait_for_selector("#rc_n")
        await asyncio.sleep(2)
        state = lambda: page.evaluate("() => [document.querySelector('#rc_n').innerText, document.querySelector('#rc_ticks').innerText, document.querySelector('#rc_bg').innerText, [...document.querySelectorAll('[data-sonner-toast]')].map(t => t.innerText.replace(/\\n/g,' ')).join(' | ')]")
        for _ in range(3):
            await page.click("#rc_inc")
            await asyncio.sleep(0.2)
        await asyncio.sleep(0.5)
        log("before:", await state())
        await page.click("#rc_bgbtn")
        await asyncio.sleep(2.0)
        log("bg running:", await state())
        kill_redis()
        t_kill = time.time()
        log("REDIS KILLED")
        clicks = 0
        while time.time() - t_kill < GAP:
            if clicks < 3:
                await page.click("#rc_inc")
                clicks += 1
                log(f"click during outage #{clicks}")
            await asyncio.sleep(min(0.7, max(0.05, GAP - (time.time() - t_kill))))
            log("  outage state:", await state())
        start_redis()
        log(f"REDIS RESTARTED (outage {time.time()-t_kill:.1f}s)")
        for i in range(16):
            await asyncio.sleep(0.5)
            if i % 2 == 1:
                log("  after restart:", await state())
        for _ in range(2):
            await page.click("#rc_inc")
            await asyncio.sleep(0.5)
        await asyncio.sleep(1.5)
        s = await state()
        log(f"FINAL: n={s[0]} (3 before + {clicks} during outage + 2 after = {3+clicks+2} if none lost) ticks={s[1]} bg={s[2]} toasts={s[3]!r}")
        # reload: does the session/state survive and work?
        await page.reload()
        await page.wait_for_selector("#rc_n")
        await asyncio.sleep(2)
        await page.click("#rc_inc")
        await asyncio.sleep(1.5)
        log("after reload + 1 click:", await state())
        await page.screenshot(path=f"{OUT}/final.png", full_page=True)
        await browser.close()
        with open(f"{OUT}/console.txt", "w") as f:
            f.write("\n".join(console) + "\n--- 4xx/5xx ---\n" + "\n".join(failed))
        with open(f"{OUT}/frames.jsonl", "w") as f:
            for fr in frames:
                f.write(json.dumps(fr) + "\n")
        with open(f"{OUT}/timeline.txt", "w") as f:
            f.write("\n".join(events) + "\n")
        log("console lines:", len(console), "4xx/5xx:", len(failed))
        for c in console:
            if "Hey developer" not in c:
                print("   ", c[:300])


asyncio.run(main())
