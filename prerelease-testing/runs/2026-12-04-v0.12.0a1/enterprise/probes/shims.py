"""ENT-01/ENT-02/CLI-03 shim probe + rxe import-time warnings. Usage: <venv>/bin/python -I -W always shims.py <venvname>"""
import sys, warnings, io, contextlib
venv = sys.argv[1]
import reflex
assert f"/envs/{venv}/" in reflex.__file__, reflex.__file__
warnings.simplefilter("always")
caught = []
def show(msg, cat, fn, ln, file=None, line=None):
    caught.append(f"{cat.__name__}: {str(msg)[:300]} ({fn.split('site-packages/')[-1]}:{ln})")
warnings.showwarning = show
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    import reflex_enterprise as rxe  # noqa
    import reflex_enterprise.auth  # noqa
    import reflex_enterprise.plugins.mcp  # noqa
    import reflex_enterprise.plugins.event_handler_api  # noqa
print("import rxe warnings:", caught, "console:", buf.getvalue().strip()[:500]); caught.clear()
# ENT-01 dynamic.bundled_libraries shim
from reflex.utils import prerequisites
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    try:
        from reflex.components import dynamic
        bl = dynamic.bundled_libraries
        print("ENT-01 bundled_libraries type:", type(bl).__name__, "len", len(bl))
    except Exception as e:
        print("ENT-01 ERROR", type(e).__name__, e)
print("ENT-01 warnings:", caught, "console:", buf.getvalue().strip()[:600]); caught.clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    try:
        from reflex.page import DECORATED_PAGES
        print("ENT-02 DECORATED_PAGES type:", type(DECORATED_PAGES).__name__)
    except Exception as e:
        print("ENT-02 ERROR", type(e).__name__, e)
print("ENT-02 warnings:", caught, "console:", buf.getvalue().strip()[:600]); caught.clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    try:
        from reflex.config import get_config
        c = get_config(reload=True)
        print("CLI-03 get_config(reload=True) ->", type(c).__name__, c.app_name)
    except Exception as e:
        print("CLI-03 ERROR", type(e).__name__, e)
print("CLI-03 warnings:", caught, "console:", buf.getvalue().strip()[:600]); caught.clear()
for name in ["reflex.istate.proxy", "reflex.istate.manager.token"]:
    try:
        __import__(name); print(name, "importable")
    except Exception as e:
        print(name, "->", type(e).__name__, str(e)[:300])
