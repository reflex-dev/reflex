"""Timed session scenarios: python3 scen.py <safari|firefox> <scenario> [args].

renew <app> <outer-url> <secs>    cross-site ticker iframe kept open past a short session TTL
restart <app> <port> <url> <framed>  backend stopped for 8 s and started again while a ticker page is open
hotreload                         dev app edited while a ticker page is open (hot reload)
bfcache <url>                     leave the page and come back with history.back()
"""

import json
import subprocess
import sys
import time

from drv import S, Browser, log_slice, mark, summarize


def ticks(b, framed):
    try:
        if framed:
            b.top()
            b.frame(0)
        return b.state()
    finally:
        if framed:
            b.top()


def wait_up(port, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", f"http://127.0.0.1:{port}/ping"], capture_output=True, text=True)
        if r.stdout == "200":
            return True
        time.sleep(0.5)
    return False


def main():
    kind, scen = sys.argv[1], sys.argv[2]
    args = sys.argv[3:]
    timeline = []
    b = Browser(kind, f"scen_{scen}")
    tag = f"{kind} scen-{scen}-{int(time.time())}"

    def note(what, framed=False):
        st = ticks(b, framed)
        timeline.append((time.strftime("%H:%M:%S"), what, {k: st.get(k) for k in ("count", "ticks", "uploads", "toast", "error")}))
        print(timeline[-1], flush=True)

    try:
        if scen == "renew":
            app, url, secs = args[0], args[1], int(args[2])
            mark(app, f"{tag} START")
            b.get(url)
            for i in range(secs // 10):
                time.sleep(10)
                note(f"t+{(i + 1) * 10}s", True)
        elif scen == "restart":
            app, port, url, framed = args[0], args[1], args[2], args[3] == "1"
            mark(app, f"{tag} START")
            b.get(url)
            time.sleep(10)
            note("before stop", framed)
            subprocess.run([f"{S}/stop_app.sh", port])
            mark(app, f"{tag} DOWN")
            note("down", framed)
            time.sleep(8)
            subprocess.run([f"{S}/start_app.sh", app, f"restart{int(time.time())}"])
            up = wait_up(port)
            mark(app, f"{tag} UP {up}")
            note(f"backend up={up}", framed)
            time.sleep(12)
            note("12s after up", framed)
        elif scen == "hotreload":
            app = "sqa_dev"
            mark(app, f"{tag} START")
            b.get("http://localhost:3311/?watch=2000&beacon=hot")
            time.sleep(8)
            note("before edit")
            with open(f"{S}/apps/sqa_dev/sqa_dev/sqa_dev.py", "a") as f:
                f.write(f"\n# hot reload {time.time()}\n")
            mark(app, f"{tag} EDIT")
            time.sleep(20)
            note("20s after edit")
        elif scen == "bfcache":
            app, url = args[0], args[1]
            mark(app, f"{tag} START")
            b.get(url)
            time.sleep(4)
            note("before leaving")
            time.sleep(12)
            note("after back")
        time.sleep(1)
    finally:
        b.quit()
    mark(app, f"{tag} END")
    lines = log_slice(app, f"{tag} START", f"{tag} END")
    srv = summarize(lines)
    toks = sorted({ln.split("tok=")[1].split()[0] for ln in lines if "tok=" in ln})
    sess = [ln.split(" REQ ")[1][:160] for ln in lines if "/_reflex/session" in ln]
    res = {"browser": kind, "scenario": scen, "args": args, "timeline": timeline, "server": srv, "tokens": toks, "session_reqs": sess}
    print(json.dumps(res), flush=True)
    with open(f"{S}/results_scen.jsonl", "a") as f:
        f.write(json.dumps(res) + "\n")


if __name__ == "__main__":
    main()
