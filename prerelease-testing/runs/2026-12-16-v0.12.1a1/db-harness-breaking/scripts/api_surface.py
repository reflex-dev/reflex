"""Dump public names of every importable reflex/reflex_base/reflex_components_* module to JSON."""
import os, sys, json, pkgutil, importlib, warnings
import reflex
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in reflex.__file__, reflex.__file__
warnings.simplefilter("ignore")
out = {}
errors = {}
roots = ["reflex", "reflex_base"] + sorted(m.name for m in pkgutil.iter_modules() if m.name.startswith("reflex_components"))
SKIP = (".templates", "__main__", ".reflex.", "pyi_generator")
for root in roots:
    try:
        pkg = importlib.import_module(root)
    except Exception as e:
        errors[root] = repr(e); continue
    names = [root]
    if hasattr(pkg, "__path__"):
        names += [m.name for m in pkgutil.walk_packages(pkg.__path__, root + ".", onerror=lambda n: None)]
    for name in names:
        if any(s in name for s in SKIP) or any(p.startswith("_") for p in name.split(".")[1:]):
            continue
        try:
            mod = importlib.import_module(name)
        except BaseException as e:
            errors[name] = repr(e)[:200]; continue
        try:
            d = dir(mod)
        except Exception as e:
            errors[name] = "dir:" + repr(e)[:200]; continue
        out[name] = sorted(n for n in d if not n.startswith("_"))
json.dump({"modules": out, "errors": errors}, open(sys.argv[1], "w"), indent=0)
print(len(out), "modules", len(errors), "errors")
