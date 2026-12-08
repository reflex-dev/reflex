"""#8030 dev hot-reload loop: touch the app module N times, after each reload read /gcinfo in Chromium and the RSS of the server's process group.

usage: hotreload_drive.py <frontend_url> <pgid> <app_module_path> <server_log> <out.json> [n=5]
"""
import json
import os
import subprocess
import sys
import time

assert "/envs/driver/" in sys.executable, sys.executable
from playwright.sync_api import sync_playwright

url, pgid, mod, log, out = sys.argv[1:6]
n = int(sys.argv[6]) if len(sys.argv) > 6 else 5


def group_rss():
    ps = subprocess.run(["ps", "-o", "pid=,rss=,args=", "-g", pgid], capture_output=True, text=True).stdout
    rows = []
    for line in ps.strip().splitlines():
        pid, rss, args = line.split(None, 2)
        rows.append({"pid": int(pid), "rss_MB": int(rss) // 1024, "cmd": args[:90]})
    return {"total_MB": sum(r["rss_MB"] for r in rows), "procs": rows}


def log_size():
    return os.path.getsize(log)


res = {"rounds": [], "console": []}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page()
    pg.on("console", lambda m: m.type in ("error", "warning") and res["console"].append(f"{m.type}: {m.text[:200]}"))

    def read_info(prev_pid=None, timeout=240):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                pg.goto(url + "/gcinfo", timeout=60000)
                pg.wait_for_function("document.querySelector('#gcinfo')?.textContent?.length > 2", timeout=30000)
                info = json.loads(pg.text_content("#gcinfo"))
                if prev_pid is None or info["pid"] != prev_pid:
                    return info, round(time.time() - t0, 1)
            except Exception as e:  # noqa: BLE001
                res.setdefault("errors", []).append(str(e)[:200])
            time.sleep(3)
        return None, round(time.time() - t0, 1)

    info, dt = read_info()
    res["rounds"].append({"round": 0, "gcinfo": info, "group": group_rss(), "wait_s": dt})
    # check a real page renders too
    pg.goto(url + "/p5", timeout=60000)
    pg.wait_for_selector("text=PAGE 5", timeout=60000)
    res["p5_ok"] = True
    for i in range(1, n + 1):
        prev = info["pid"] if info else None
        with open(mod, "a") as f:
            f.write(f"# touch {i}\n")
        time.sleep(5)
        info, dt = read_info(prev_pid=prev)
        time.sleep(5)  # let the frontend recompile settle
        res["rounds"].append({"round": i, "gcinfo": info, "group": group_rss(), "wait_s": dt})
        print(f"round {i}: worker={info and (info['pid'], info['rss_MB'], info['threshold'], info['freeze_count'])} group_total={res['rounds'][-1]['group']['total_MB']}MB wait={dt}s", flush=True)
    pg.goto(url + "/p7", timeout=60000)
    pg.wait_for_selector("text=PAGE 7", timeout=60000)
    res["p7_ok_after"] = True
    b.close()
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res["rounds"][0], indent=1)[:1500])
print("console:", res["console"][:10])
