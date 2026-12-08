"""Verifier driver: repeat the reload-during-chain scenario N times, one fresh context per run.

usage: driver/bin/python drive_qr_verify.py <base_url> <runs> [yes|no] [reloads]
Same steps as drive_queue_reload.py (bump x2, arm, reload, +3 s reload), plus: wall-clock timestamps of
each reload, and every socket.io frame that carries "new_token" (the server's duplicate-tab answer).
"""

import json
import sys
import time

from qa import launch, sync_playwright, token_of, wait_text

URL = sys.argv[1].rstrip("/")
RUNS = int(sys.argv[2])
BACKLOG = (sys.argv[3] if len(sys.argv) > 3 else "yes") == "yes"
RELOADS = int(sys.argv[4]) if len(sys.argv) > 4 else 2


def vals(pg):
    out = {}
    for k in ("ticks", "n", "pid"):
        try:
            out[k] = pg.inner_text(f"#q-{k}", timeout=1000).strip()
        except Exception:  # noqa: BLE001
            pass
    return out


summary = []
with sync_playwright() as p:
    b = launch(p)
    for run in range(RUNS):
        ctx = b.new_context()
        pg = ctx.new_page()
        frames = []

        def on_ws(ws, frames=frames):
            ws.on("framereceived", lambda f: frames.append((time.time(), ws.url[-40:], f[:160])) if isinstance(f, str) and "new_token" in f else None)

        pg.on("websocket", on_ws)
        pg.on("console", lambda m: print("   console:", m.type, m.text[:200]) if m.type in ("error",) else None)
        pg.goto(URL + "/queue")
        wait_text(pg, "#queue-heading", "queue", 60)
        time.sleep(1.5)
        pg.click("#q-bump"); pg.click("#q-bump"); time.sleep(1.5)
        t0 = token_of(pg)
        print(f"run {run}: start token={t0[:12]} {vals(pg)}")
        if BACKLOG:
            pg.click("#q-arm"); time.sleep(1)
        changed = []
        for r in range(RELOADS):
            tr = time.time()
            pg.reload(); wait_text(pg, "#queue-heading", "queue", 60); time.sleep(3)
            t = token_of(pg)
            v = vals(pg)
            print(f"run {run}: reload {r + 1} at {tr:.3f}: token={t[:12]} {v}")
            if t != t0:
                changed.append(r + 1)
                t0 = t
        for ft, u, f in frames:
            print(f"run {run}:   new_token frame at {ft:.3f}: {f}")
        summary.append({"run": run, "token_changed_on_reload": changed, "new_token_frames": len(frames)})
        ctx.close()
    b.close()
print("SUMMARY", json.dumps(summary))
print("RUNS_WITH_CHANGE", sum(1 for s in summary if s["token_changed_on_reload"]), "of", len(summary))
