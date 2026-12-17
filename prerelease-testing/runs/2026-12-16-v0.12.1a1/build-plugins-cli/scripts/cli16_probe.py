"""CLI-16: dev backend refuses fast while the app module is broken and after shutdown; stays bound across hot reload.

usage: cli16_probe.py <venv> <appdir> <fp> <bp> <tag>
Phases: (A) 20 Hz /ping across a hot reload (touch module) -> count refused/timeouts;
(B) append `raise RuntimeError` to the module, probe /ping (6 s timeout) at +10 s and +24 s;
(C) restore module, time until /ping 200; (D) SIGTERM the process group, probe /ping at +3 s and +8 s.
"""
import json, os, shutil, signal, socket, subprocess, sys, time
from pathlib import Path

venv, app, fp, bp, tag = sys.argv[1:6]
bp = int(bp)
mod = Path(app) / Path(app).name / f"{Path(app).name}.py"
good = mod.read_text()
log = Path(os.environ["W"]) / "logs" / f"cli16_{tag}.log"
env = dict(os.environ, REFLEX_TELEMETRY_ENABLED="false")
proc = subprocess.Popen([f"{venv}/bin/reflex", "run", "--frontend-port", fp, "--backend-port", str(bp), "--loglevel", "debug"],
                        cwd=app, env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)

def ping(timeout=6.0):
    t = time.time()
    s = socket.socket(); s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", bp))
        s.sendall(b"GET /ping HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        data = s.recv(64)
        r = data.split(b"\r\n")[0].decode() if data else "EMPTY_REPLY"
    except ConnectionRefusedError:
        r = "CONNECTION_REFUSED"
    except socket.timeout:
        r = f"TIMEOUT_NO_REPLY_{timeout:.0f}s"
    except OSError as e:
        r = f"OSERROR_{e.errno}"
    finally:
        s.close()
    return r, round(time.time() - t, 2)

res = {"tag": tag}
t0 = time.time()
while time.time() - t0 < 400:
    if ping(2)[0].endswith("200 OK"):
        break
    time.sleep(1)
res["up_after_s"] = round(time.time() - t0, 1)
time.sleep(3)
# (A) hot reload
stats = {"ok": 0, "refused": 0, "other": [], "max_s": 0}
mod.write_text(good + "\n# touch\n")
end = time.time() + 12
while time.time() < end:
    r, d = ping(3)
    stats["max_s"] = max(stats["max_s"], d)
    if r.endswith("200 OK"): stats["ok"] += 1
    elif r == "CONNECTION_REFUSED": stats["refused"] += 1
    else: stats["other"].append(r)
    time.sleep(0.05)
res["A_hot_reload_pings"] = stats
mod.write_text(good)
time.sleep(6)
# (B) broken module
mod.write_text(good + "\nraise RuntimeError('cli16 broken module')\n")
tb = time.time()
for at in (10, 24):
    while time.time() - tb < at: time.sleep(0.2)
    res[f"B_broken_+{at}s"] = ping(6)
# (C) fix
mod.write_text(good)
tc = time.time(); r = None
while time.time() - tc < 60:
    r = ping(3)
    if r[0].endswith("200 OK"): break
    time.sleep(0.5)
res["C_fixed"] = {"result": r, "after_s": round(time.time() - tc, 1)}
# (D) shutdown
os.killpg(proc.pid, signal.SIGTERM); td = time.time()
for at in (3, 8):
    while time.time() - td < at: time.sleep(0.2)
    res[f"D_after_sigterm_+{at}s"] = ping(6)
res["D_exit"] = proc.poll()
try: os.killpg(proc.pid, signal.SIGKILL)
except ProcessLookupError: pass
mod.write_text(good)
print(json.dumps(res))
with open(Path(os.environ["W"]) / "logs" / "cli16_results.jsonl", "a") as f: f.write(json.dumps(res) + "\n")
