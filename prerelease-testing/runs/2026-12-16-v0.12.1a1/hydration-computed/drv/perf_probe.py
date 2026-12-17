"""cwd = perf app dir. Time import + add_page; verify tables == full recompute."""
import os, sys, time, json
sys.path.insert(0, os.getcwd())
t0 = time.perf_counter()
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
t_rx = time.perf_counter() - t0
t1 = time.perf_counter()
m = __import__("perf.perf", fromlist=["app"])
t_mod = time.perf_counter() - t1
from reflex.state import State
def tables():
    out = {}; pending = [State]
    while pending:
        st = pending.pop(); pending.extend(st.get_substates())
        out[st.get_full_name()] = ({k: sorted(map(tuple, v)) for k, v in st._var_dependencies.items()}, sorted(st._potentially_dirty_states))
    return out
inst = tables()
states = []; pending = [State]
while pending:
    st = pending.pop(); states.append(st); pending.extend(st.get_substates())
for st in states:
    st._var_dependencies = {}; st._potentially_dirty_states = set()
t2 = time.perf_counter()
for st in states:
    st._init_var_dependency_dicts()
t_full = time.perf_counter() - t2
full = tables()
# every arg{i} must have S{i-1}.c_2 (async via get_state helper) and S{i}.c_3 readers
import re
n = sum(1 for s in states if re.fullmatch(r"S\d+", s.__name__))
missing = []
for i in range(n):
    readers = set(r[1] for r in inst.get(State.get_full_name(), ({}, []))[0].get(f"arg{i}", []))
    want = {f"c{(i - 1) % n}_2", f"c{i}_3"}
    if not want <= readers:
        missing.append((f"arg{i}", sorted(want - readers)))
print(json.dumps(dict(import_reflex_s=round(t_rx, 2), import_app_s=round(t_mod, 3), add_page_s=round(m.ADD_PAGE_S, 3),
                      full_recompute_s=round(t_full, 3), installed_equals_full=inst == full, missing_links=missing[:5], n_missing=len(missing))))
