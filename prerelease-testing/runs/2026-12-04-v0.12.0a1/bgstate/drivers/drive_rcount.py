"""#7583 perf: count React component re-renders per state change via a minimal DevTools global hook.
A fiber counts as rendered in a commit when it is a component fiber (function/class/forwardRef/memo) whose object was
not in the previous commit's tree (skipped subtrees keep the same fiber objects). Dev builds only.
Usage: drive_rcount.py BASE OUT_JSON"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
OUT.parent.mkdir(parents=True, exist_ok=True)
HOOK = r"""
window.__RC = {commits: 0, rendered: 0, names: {}};
let __prev = new WeakSet();
const COMP = new Set([0, 1, 11, 14, 15]);
window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
  renderers: new Map(), supportsFiber: true, isDisabled: false,
  inject(r) { const id = this.renderers.size + 1; this.renderers.set(id, r); return id; },
  onScheduleFiberRoot() {}, onCommitFiberUnmount() {}, onPostCommitFiberRoot() {}, checkDCE() {},
  onCommitFiberRoot(id, root) {
    const seen = new WeakSet();
    const stack = [root.current];
    window.__RC.commits++;
    while (stack.length) {
      const f = stack.pop();
      seen.add(f);
      if (COMP.has(f.tag) && !__prev.has(f)) {
        window.__RC.rendered++;
        const t = f.type && (f.type.displayName || f.type.name || (f.type.type && (f.type.type.displayName || f.type.type.name)) || (f.type.render && f.type.render.name)) || ('tag' + f.tag);
        window.__RC.names[t] = (window.__RC.names[t] || 0) + 1;
      }
      if (f.child) stack.push(f.child);
      if (f.sibling) stack.push(f.sibling);
    }
    __prev = seen;
  },
};
"""
res = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = b.new_context()
    ctx.add_init_script(HOOK)
    pg = ctx.new_page()
    pg.goto(BASE + "/render")
    pg.wait_for_selector("#a", timeout=60000)
    time.sleep(3)
    res["initial"] = pg.evaluate("() => ({commits: window.__RC.commits, rendered: window.__RC.rendered})")
    for label in ["inc_b", "inc_b", "inc_a", "inc_e", "inc_d", "bump_row0", "cs_set", "nested_append"]:
        pg.evaluate("() => { window.__RC.commits = 0; window.__RC.rendered = 0; window.__RC.names = {}; }")
        pg.locator(f"#btn-{label}").dispatch_event("click")
        time.sleep(1.5)
        r = pg.evaluate("() => JSON.parse(JSON.stringify(window.__RC))")
        top = sorted(r["names"].items(), key=lambda kv: -kv[1])[:8]
        res.setdefault("steps", []).append({"action": label, "commits": r["commits"], "rendered": r["rendered"], "top": top})
        print(f"{label:14s} commits={r['commits']:3d} component_renders={r['rendered']:4d} top={top}", flush=True)
    b.close()
OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res["initial"]))
