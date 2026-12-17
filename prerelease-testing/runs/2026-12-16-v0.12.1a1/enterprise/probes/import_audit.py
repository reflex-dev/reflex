"""Resolve every reflex/reflex_base/reflex_components* name the installed reflex-enterprise imports or reads off a module alias.

usage: <venv>/bin/python -I import_audit.py <venv-name>   (run from a neutral cwd)
"""
import ast, importlib, os, sys, pathlib, inspect
import reflex
assert f"/envs/{sys.argv[1]}/" in reflex.__file__, reflex.__file__
import reflex_enterprise
root = pathlib.Path(reflex_enterprise.__file__).parent
PFX = ("reflex", "reflex_base", "reflex_components")
def is_rx(m): return m and (m == "reflex" or m.split(".")[0] in ("reflex", "reflex_base") or m.startswith("reflex_components"))
bad, ok = [], 0
for f in sorted(root.rglob("*.py")):
    tree = ast.parse(f.read_text())
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and is_rx(node.module) and node.level == 0:
            try:
                mod = importlib.import_module(node.module)
            except Exception as e:
                bad.append(f"{f.relative_to(root)}:{node.lineno} import {node.module}: {e!r}"); continue
            for a in node.names:
                if a.name == "*": continue
                if hasattr(mod, a.name):
                    ok += 1; aliases[a.asname or a.name] = getattr(mod, a.name)
                else:
                    try:
                        aliases[a.asname or a.name] = importlib.import_module(f"{node.module}.{a.name}"); ok += 1
                    except Exception as e:
                        bad.append(f"{f.relative_to(root)}:{node.lineno} from {node.module} import {a.name}: missing ({e!r})")
        elif isinstance(node, ast.Import):
            for a in node.names:
                if is_rx(a.name):
                    try:
                        m = importlib.import_module(a.name); ok += 1
                        aliases[a.asname or a.name.split(".")[0]] = m if a.asname else importlib.import_module(a.name.split(".")[0])
                    except Exception as e:
                        bad.append(f"{f.relative_to(root)}:{node.lineno} import {a.name}: {e!r}")
    # attribute reads off module aliases (one level, e.g. _rx_state._resolve_delta, rx.foo)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
            obj = aliases[node.value.id]
            if inspect.ismodule(obj) or inspect.isclass(obj):
                if isinstance(getattr(node, "ctx", None), ast.Store): continue
                if not hasattr(obj, node.attr):
                    bad.append(f"{f.relative_to(root)}:{node.lineno} {node.value.id}.{node.attr}: missing on {getattr(obj,'__name__',obj)}")
                else: ok += 1
print(f"resolved={ok} missing={len(bad)}")
for b in bad: print("MISSING", b)
