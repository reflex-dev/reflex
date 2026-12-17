"""#8272: first deprecation after importlib.invalidate_caches() with a zip on sys.path (Python 3.13+).

usage: zip_deprecate_probe.py <workdir>
"""
import importlib, os, sys, zipfile, warnings
from pathlib import Path

work = Path(sys.argv[1]); work.mkdir(parents=True, exist_ok=True)
z = work / "launcher.zip"
with zipfile.ZipFile(z, "w") as f:
    f.writestr("zipped_helper.py", "X = 1\n")
sys.path.append(str(z))
import zipped_helper  # noqa: F401  (zipimport caches the archive directory)
from reflex_base.utils import console
import reflex_base
print(sys.version.split()[0], reflex_base.__file__.split("/envs/")[1].split("/")[0], "granian" in sys.modules)
import granian  # noqa: F401  (as reflex.testing does since #6932; else prev refills the cache by chance)
importlib.invalidate_caches()
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    for i in range(2):
        try:
            console.deprecate(feature_name=f"QAFeature{i}", reason="probe", deprecation_version="0.12.1", removal_version="1.0")
            print(f"deprecate#{i}: OK")
        except Exception as e:
            print(f"deprecate#{i}: RAISED {type(e).__name__}: {e}")
# deleted archive variant
z.unlink(); importlib.invalidate_caches()
try:
    console.deprecate(feature_name="QAFeatureDeleted", reason="probe", deprecation_version="0.12.1", removal_version="1.0")
    print("deprecate after zip deleted: OK")
except Exception as e:
    print(f"deprecate after zip deleted: RAISED {type(e).__name__}: {e}")
