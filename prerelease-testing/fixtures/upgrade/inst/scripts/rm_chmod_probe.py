"""path_ops.rm on a tree whose removal fails once leaves the top dir mode 0200 (unlistable)."""
import os, stat, sys, tempfile
from pathlib import Path
import reflex
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in reflex.__file__, reflex.__file__
from reflex.utils import path_ops

root = Path(tempfile.mkdtemp(dir=sys.argv[1]))
top = root / "node_modules"; sub = top / "pkg"; sub.mkdir(parents=True); (sub / "f.js").write_text("x")
sub.chmod(0o500)  # removal of f.js fails once (like a dir being written by a live bun/vite)
try:
    path_ops.rm(top)
    print("rm: no exception")
except Exception as e:
    print("rm raised:", type(e).__name__, e)
print("top exists:", top.exists(), "mode:", oct(stat.S_IMODE(os.stat(top).st_mode)) if top.exists() else None)
try:
    os.listdir(top); print("listdir ok")
except Exception as e:
    print("listdir:", type(e).__name__)
os.chmod(top, 0o700); sub.chmod(0o700) if sub.exists() else None
import shutil; shutil.rmtree(root)
