"""#8085 driver: N rounds of (start child writer, kill -9 after a random delay, check files). usage: p_disk_kill.py <venv_python> <rounds>"""
import json, os, random, signal, subprocess, sys, tempfile, time
PY, ROUNDS = sys.argv[1], int(sys.argv[2])
here = os.path.dirname(os.path.abspath(__file__))
d = tempfile.mkdtemp(prefix="states-", dir=os.environ.get("WORKDIR"))
env = dict(os.environ, REFLEX_STATES_WORKDIR=d, REFLEX_TELEMETRY_ENABLED="false", PYTHONUNBUFFERED="1")
random.seed(int(os.environ.get("SEED", "1")))
summary = {"rounds": 0, "corrupt_rounds": 0, "lost_state_rounds": 0, "tmp_max": 0, "regressed_gen": 0}
last_gen = -1
for r in range(ROUNDS):
    child = subprocess.Popen([PY, os.path.join(here, "p_disk_child.py")], cwd=here, env=dict(env, START=str(last_gen + 1)), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    # wait for first write, then kill at a random point
    first = child.stdout.readline()
    time.sleep(random.uniform(0.05, 1.5))
    child.send_signal(signal.SIGKILL); child.wait()
    written = [l for l in child.stdout.read().decode().split() if l.strip()]
    out = subprocess.run([PY, os.path.join(here, "p_disk_check.py")], cwd=here, env=env, capture_output=True, text=True)
    try:
        res = json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        print("check failed", out.stdout[-500:], out.stderr[-800:]); break
    gen = res["gens"].get("Big")
    summary["rounds"] += 1
    if res["corrupt"] or res["empty"]:
        summary["corrupt_rounds"] += 1
    if gen is None:
        summary["lost_state_rounds"] += 1
    elif gen < last_gen:
        summary["regressed_gen"] += 1
    summary["tmp_max"] = max(summary["tmp_max"], res["tmp"])
    print(f"round {r:2d}: last printed write={(first.decode().strip() if not written else written[-1])} files ok={res['ok']}/{res['pkl']} empty={res['empty']} corrupt={res['corrupt'][:2]} tmp={res['tmp']} gens={res['gens']}", flush=True)
    if gen is not None:
        last_gen = gen
print("SUMMARY", json.dumps(summary), "dir", d, "files:", sorted(os.listdir(d))[:8])
