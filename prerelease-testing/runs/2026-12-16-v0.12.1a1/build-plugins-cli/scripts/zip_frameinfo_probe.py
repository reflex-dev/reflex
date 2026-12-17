"""#8272 direct: reflex_base.utils.log._exclude_paths_from_frame_info() right after invalidate_caches with a zip on sys.path.
usage: zip_frameinfo_probe.py <workdir>"""
import importlib, sys, zipfile
from pathlib import Path
import click, granian, socketio, typing_extensions, importlib.util, pkgutil, reflex  # noqa: F401  (everything the function imports; else it refills the zip cache by chance)
import reflex_base
from reflex_base.utils import log
work = Path(sys.argv[1]); work.mkdir(parents=True, exist_ok=True)
z = work / "launcher.zip"
with zipfile.ZipFile(z, "w") as f:
    f.writestr("zh.py", "X = 1\n")
sys.path.append(str(z)); import zh  # noqa
importlib.invalidate_caches()
print(sys.version.split()[0], reflex_base.__file__.split("/envs/")[1].split("/")[0])
try:
    roots = log._exclude_paths_from_frame_info()
    print("OK", len(roots), "roots")
except Exception as e:
    print("RAISED", type(e).__name__, e)
