#!/usr/bin/env bash
# packaging/postcss_check.sh [venv ...]   (default $NEW): 1210/F-008 (#8317 / #8331).
# `reflex init --template blank` in $W/packaging/postcss-<venv>, one dev start (init does not install node_modules;
# FP/BP 3823/8823) and stop, then: the postcss pin in .web/package.json, the top-level node_modules/postcss, vite's
# version and the postcss range it requires, a nested vite/node_modules/postcss, every postcss copy, and whether
# .web/bun.lock has a "vite/postcss" entry. One postcss copy and no nested one is the pass.
set -u; . "$(dirname "$0")/../bin/env.sh"; BIN=$(cd "$UPG_ROOT/../bin" && pwd)
FP=${FP:-3823}; BP=${BP:-8823}
for V in ${@:-$NEW}; do
  A=$W/packaging/postcss-$V; rm -rf $A; mkdir -p $A
  (cd $A && $SB/envs/$V/bin/reflex init --template blank > $W/packaging/postcss-$V-init.log 2>&1) || { echo "[$V] init failed"; tail -5 $W/packaging/postcss-$V-init.log; continue; }
  out=$($BIN/srv_start.sh $SB/envs/$V $A $W/packaging/postcss-$V-dev.log http://localhost:$FP/ 400 -- run --frontend-port $FP --backend-port $BP)
  PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "[$V] $(echo "$out" | tail -1)"; $BIN/srv_stop.sh $PG > /dev/null
  $DPY -I - $A <<'PY' | sed "s/^/[$V] /"
import json, pathlib, sys
w = pathlib.Path(sys.argv[1]) / ".web"
nm = w / "node_modules"
ver = lambda d: json.loads((d / "package.json").read_text())["version"] if (d / "package.json").exists() else None
pkg = json.loads((w / "package.json").read_text())
print("package.json postcss:", {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}.get("postcss"))
print("node_modules/postcss:", ver(nm / "postcss"))
vite = json.loads((nm / "vite" / "package.json").read_text())
print("node_modules/vite:", vite["version"], "requires postcss", vite.get("dependencies", {}).get("postcss"))
print("node_modules/vite/node_modules/postcss:", ver(nm / "vite" / "node_modules" / "postcss"))
copies = sorted(str(p.parent.relative_to(nm)) for p in nm.rglob("package.json") if p.parent.name == "postcss" and p.parent.parent.name == "node_modules")
print("postcss copies:", len(copies), copies)
lock = w / "bun.lock"
print("bun.lock has a \"vite/postcss\" entry:", '"vite/postcss"' in lock.read_text() if lock.exists() else "no bun.lock")
PY
  rm -rf $A/.web
done
