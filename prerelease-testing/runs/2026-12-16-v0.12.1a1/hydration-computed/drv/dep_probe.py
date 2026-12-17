"""Offline: import the rt app and dump, per computed var, the route args it depends on.

usage (cwd = app dir): <venv>/bin/python -I dep_probe.py <out.json>
Compares the installed tables against a full recompute (reset + _init_var_dependency_dicts on every state).
"""
import json
import os
import sys

sys.path.insert(0, os.getcwd())
import reflex as rx  # noqa: E402

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
import time  # noqa: E402

t0 = time.perf_counter()
mod = __import__(os.environ.get("RT_MODULE", "rt.rt"), fromlist=["app"])
t_import = time.perf_counter() - t0
from reflex.state import State  # noqa: E402

ARGS = os.environ.get("RT_ARGS", "pid,qid,rid,sid,splat,tid,extra").split(",")


def tables():
    out = {}
    pending = [State]
    while pending:
        st = pending.pop()
        out[st.get_full_name()] = (
            {k: sorted(map(list, v)) for k, v in st._var_dependencies.items()},
            sorted(st._potentially_dirty_states),
        )
        pending.extend(st.get_substates())
    return out


def arg_links():
    links = {}
    for st_name, (deps, _) in tables().items():
        for var, readers in deps.items():
            if var in ARGS:
                for reader_state, cvar in readers:
                    links.setdefault(f"{reader_state.split('.')[-1]}.{cvar}", []).append(var)
    return {k: sorted(set(v)) for k, v in sorted(links.items())}


installed = tables()
installed_links = arg_links()
states = []
pending = [State]
while pending:
    st = pending.pop(); states.append(st); pending.extend(st.get_substates())
for st in states:
    st._var_dependencies = {}
    st._potentially_dirty_states = set()
for st in states:
    st._init_var_dependency_dicts()
full = tables()
full_links = arg_links()
diff = {k: (installed.get(k), full.get(k)) for k in set(installed) | set(full) if installed.get(k) != full.get(k)}
res = {"import_s": round(t_import, 3), "installed_links": installed_links, "full_links": full_links,
       "installed_equals_full": not diff, "diff_states": sorted(diff)}
json.dump(res, open(sys.argv[1], "w"), indent=1)
print(json.dumps({k: res[k] for k in ("import_s", "installed_equals_full", "diff_states")}))
for k, v in installed_links.items():
    f = full_links.get(k)
    print(f"  {k}: {v}" + ("" if f == v else f"   FULL={f}"))
for k in set(full_links) - set(installed_links):
    print(f"  {k}: MISSING installed, FULL={full_links[k]}")
if os.environ.get("SHOW_DIFF"):
    for k in sorted(diff):
        a, b = diff[k]
        print("DIFF", k)
        for var in sorted(set(a[0]) | set(b[0])):
            if a[0].get(var) != b[0].get(var):
                print("   var", var, "installed=", a[0].get(var), "full=", b[0].get(var))
        if a[1] != b[1]:
            print("   pds installed=", a[1], "full=", b[1])
