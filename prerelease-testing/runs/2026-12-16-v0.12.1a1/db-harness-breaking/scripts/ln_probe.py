import os, tempfile, pathlib, reflex
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in reflex.__file__, reflex.__file__
from reflex.utils import path_ops
d = pathlib.Path(tempfile.mkdtemp()); (d / "src").write_text("x")
try:
    print("call:", path_ops.ln(str(d / "src"), str(d / "dst")), (d / "dst").is_symlink())
except Exception as e:
    print("call ->", type(e).__name__, e)
try:
    from reflex.utils.path_ops import ln  # noqa
    print("import ok")
except Exception as e:
    print("import ->", type(e).__name__, e)
