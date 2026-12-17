"""Print which state holds each route-arg dependency entry. cwd = app dir."""
import os, sys
sys.path.insert(0, os.getcwd())
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
__import__(os.environ.get("RT_MODULE", "rt.rt"), fromlist=["app"])
from reflex.state import State
ARGS = set(os.environ.get("RT_ARGS", "pid,qid,rid,sid,splat,tid,extra").split(","))
pending = [State]
while pending:
    st = pending.pop(); pending.extend(st.get_substates())
    for var, readers in sorted(st._var_dependencies.items()):
        if var in ARGS:
            print(f"{st.__name__}.{var} <- {sorted(r[1] for r in readers)}")
