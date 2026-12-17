"""#8085 positive control: kill -9 the writer the moment the Big .pkl is seen truncated/partial (size < full).
usage: p_disk_window.py <venv_python> <rounds>   (on an atomic writer the target is never partial: kill after 3 s)"""
import json, os, signal, subprocess, sys, tempfile, time
PY, ROUNDS = sys.argv[1], int(sys.argv[2])
here = os.path.dirname(os.path.abspath(__file__))
summary = {"rounds": 0, "killed_mid_write": 0, "corrupt_after": 0, "state_lost": 0, "tmp_left": 0}
for r in range(ROUNDS):
    d = tempfile.mkdtemp(prefix="win-", dir=os.environ.get("WORKDIR"))
    env = dict(os.environ, REFLEX_STATES_WORKDIR=d, REFLEX_TELEMETRY_ENABLED="false", PYTHONUNBUFFERED="1")
    child = subprocess.Popen([PY, os.path.join(here, "p_disk_child.py")], cwd=here, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    child.stdout.readline()  # first full write done
    full = max(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d) if f.endswith(".pkl"))
    big = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".pkl") and os.path.getsize(os.path.join(d, f)) == full][0]
    t0, hit = time.time(), False
    while time.time() - t0 < 3:
        try:
            if os.path.getsize(big) < full:
                child.send_signal(signal.SIGKILL); hit = True; break
        except FileNotFoundError:
            pass
    if not hit:
        child.send_signal(signal.SIGKILL)
    child.wait()
    out = subprocess.run([PY, os.path.join(here, "p_disk_check.py")], cwd=here, env=env, capture_output=True, text=True)
    res = json.loads(out.stdout.strip().splitlines()[-1])
    summary["rounds"] += 1; summary["killed_mid_write"] += hit
    summary["corrupt_after"] += bool(res["corrupt"] or res["empty"]); summary["state_lost"] += res["gens"].get("Big") is None
    summary["tmp_left"] += res["tmp"]
    print(f"round {r}: killed_on_partial_target={hit} ok={res['ok']}/{res['pkl']} empty={res['empty']} corrupt={res['corrupt'][:1]} tmp={res['tmp']} gens={res['gens']}", flush=True)
print("SUMMARY", json.dumps(summary))
