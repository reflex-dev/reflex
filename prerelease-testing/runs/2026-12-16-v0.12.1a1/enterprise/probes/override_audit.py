"""List every reflex/reflex_base method that reflex-enterprise overrides (subclass) or monkeypatches, with its base signature.
usage: <venv>/bin/python -I override_audit.py <venv> > out.json ; diff the two venvs' outputs."""
import importlib, inspect, json, pkgutil, sys, ast, pathlib
import reflex
assert f"/envs/{sys.argv[1]}/" in reflex.__file__
import reflex_enterprise
from reflex_enterprise.plugins.auth import AuthPlugin
AuthPlugin()
out = {}
for m in pkgutil.walk_packages(reflex_enterprise.__path__, "reflex_enterprise."):
    if ".testing" in m.name: continue
    try: mod = importlib.import_module(m.name)
    except Exception as e: out[f"IMPORT {m.name}"] = repr(e)[:100]; continue
    for name, cls in vars(mod).items():
        if not inspect.isclass(cls) or not cls.__module__.startswith("reflex_enterprise"): continue
        for attr, val in vars(cls).items():
            if attr.startswith("__") and attr not in ("__init__", "__call__", "__init_subclass__"): continue
            for base in cls.__mro__[1:]:
                if base.__module__.split(".")[0] in ("reflex", "reflex_base") or base.__module__.startswith("reflex_components"):
                    if attr in vars(base):
                        b = vars(base)[attr]
                        f = getattr(b, "__func__", b)
                        try: sig = str(inspect.signature(f))
                        except Exception: sig = type(b).__name__
                        out[f"{cls.__module__}.{name}.{attr} <- {base.__module__}.{base.__name__}"] = sig
                        break
# monkeypatch sites: assignments whose target is an attribute of a reflex object
root = pathlib.Path(reflex_enterprise.__file__).parent
for f in root.rglob("*.py"):
    for node in ast.walk(ast.parse(f.read_text())):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id in ("_rx_state", "BaseState", "State", "rx", "reflex", "App", "owner", "cls"):
                    out[f"PATCH {f.relative_to(root)}:{node.lineno} {t.value.id}.{t.attr}"] = ""
print(json.dumps(out, indent=0, sort_keys=True))
