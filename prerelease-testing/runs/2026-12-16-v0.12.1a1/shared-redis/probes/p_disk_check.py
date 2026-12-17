"""Check: load every state file in REFLEX_STATES_WORKDIR; report per file ok/corrupt and the gens, plus temp files."""
import os, pickle, sys, json
from pathlib import Path
import diskmod
import reflex as rx
from reflex.istate.manager.disk import StateManagerDisk
d = Path(os.environ["REFLEX_STATES_WORKDIR"])
res = {"pkl": 0, "ok": 0, "corrupt": [], "empty": 0, "tmp": 0, "gens": {}}
mgr = StateManagerDisk()
tok = rx.BaseStateToken(ident="disk-token-1", cls=diskmod.Big)
for p in sorted(d.iterdir()):
    if p.suffix == ".tmp":
        res["tmp"] += 1
        continue
    if p.suffix != ".pkl":
        continue
    res["pkl"] += 1
    if p.stat().st_size == 0:
        res["empty"] += 1
    try:
        with p.open("rb") as f:
            st = tok.deserialize(fp=f)
        res["ok"] += 1
        res["gens"][type(st).__name__] = getattr(st, "gen", None)
        if type(st).__name__ == "Big":
            assert len(st.blob) in (0, int(os.environ.get("SIZE", "400000"))) and (not st.blob or st.blob[0].startswith(f"{st.gen:08d}")), "blob/gen mismatch"
    except Exception as e:
        res["corrupt"].append(f"{p.name} size={p.stat().st_size} {type(e).__name__}: {str(e)[:60]}")
print(json.dumps(res))
