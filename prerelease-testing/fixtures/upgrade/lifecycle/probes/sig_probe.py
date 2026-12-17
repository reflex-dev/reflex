"""Prod signal matrix (1210/F-003, #7906 forced exit): `reflex run --env prod` stopped by signals.

usage: sig_probe.py <venv> <appdir> <port> <tag> <target:group|pid> <plan> [extra env k=v ...]
plan: comma list of "<SIG>@<seconds after previous>", e.g. "INT@0,INT@0.3" or "TERM@0,TERM@3".
Starts `reflex run --env prod` in its own process group (BPC_HANG from env), waits for 200, sends the plan,
then samples for 25 s: which pids of the group remain, port bound, exit code. Kills the group at the end.
"""
import json, os, signal, socket, subprocess, sys, time, urllib.request
from pathlib import Path

venv, app, port, tag, target, plan = sys.argv[1:7]
extra = dict(kv.split("=", 1) for kv in sys.argv[7:])
port = int(port)
logdir = Path(os.environ["SIG_LOGDIR"])  # bin/sig_matrix.sh sets it
logdir.mkdir(parents=True, exist_ok=True)
log = logdir / f"sig_{tag}.log"
env = dict(os.environ, REFLEX_TELEMETRY_ENABLED="false", REFLEX_API_URL=f"http://localhost:{port}", **extra)
proc = subprocess.Popen(
    [f"{venv}/bin/reflex", "run", "--env", "prod", "--frontend-port", str(port), "--backend-port", str(port)],
    cwd=app, env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
pg = proc.pid
t0 = time.time()
while time.time() - t0 < 300:
    try:
        if urllib.request.urlopen(f"http://localhost:{port}/ping", timeout=2).status == 200:
            break
    except Exception:
        time.sleep(1)
time.sleep(2)

def group_pids():
    out = subprocess.run(["ps", "-o", "pid=,command=", "-g", str(pg)], capture_output=True, text=True).stdout
    return [l.strip()[:110] for l in out.splitlines() if l.strip()]

def bound():
    s = socket.socket(); s.settimeout(1)
    try:
        s.connect(("127.0.0.1", port)); return True
    except OSError:
        return False
    finally:
        s.close()

res = {"tag": tag, "target": target, "plan": plan, "extra": extra, "pids_before": group_pids(), "events": []}
start = time.time()
for step in plan.split(","):
    sig, delay = step.split("@")
    time.sleep(float(delay))
    signum = getattr(signal, "SIG" + sig)
    if target == "group":
        os.killpg(pg, signum)
    else:
        os.kill(pg, signum)
    res["events"].append(f"{time.time() - start:.2f}s sent SIG{sig} to {target}")
samples = {}
for t in (1, 3, 6, 10, 15, 25):
    while time.time() - start < t + (len(plan.split(",")) and 0):
        time.sleep(0.1)
    samples[t] = {"reflex_exit": proc.poll(), "group": len(group_pids()), "port_bound": bound()}
res["samples"] = samples
res["pids_after"] = group_pids()
res["exit"] = proc.poll()
# cleanup
try:
    os.killpg(pg, signal.SIGKILL)
except ProcessLookupError:
    pass
time.sleep(1)
txt = log.read_text()
res["log_tail"] = [l for l in txt.splitlines() if any(k in l for k in ("BPC lifespan", "Forced exit", "Shutting", "shutdown", "Traceback", "Error", "stopped", "Interrupt", "Abort", "Unexpected", "worker"))][-15:]
print(json.dumps(res, indent=1))
with open(logdir / "sig_results.jsonl", "a") as f:
    f.write(json.dumps(res) + "\n")
